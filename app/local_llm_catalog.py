# -*- coding: utf-8 -*-
"""本地模型清单动态化：从 git 仓库拉取最新配置（链接 + 介绍）

2026-12-02 用户需求：设置页下拉里的模型清单不要写死在代码里——「能不能
写成动态的？去 git 上面获取我最新配置的链接和介绍」。改
configs/local_llm_models.json 并推送即生效，不用发版。

分工：
    configs/local_llm_models.json   git 权威源（schema=1，随仓库走）
    app/local_llm.py 的 MODELS      离线兜底（发布时的快照，结构必须同样合法）
    本模块                          拉取 + 校验 + 缓存 + 热替换
    local_llm_card                  启动 6 秒后触发一次，收到后重建下拉

可靠性（与 plugin_store 同款多源 + 缓存模式）：
    · 源顺序：用户 gh_proxy → Gitee raw（国内直连）→ GitHub raw → gh-proxy /
      ghproxy 反代 raw；每源 1×12s 快速轮换，单源失败自动接下一个；
    · 12 小时缓存 <数据根>/cache/local_llm_models.json：卡片构造时先同步读
      缓存（不联网、不卡 UI），过期才由后台线程拉；
    · 全源失败 → 过期缓存 → 内置清单，逐级回退，**任何失败都不会把用户
      已见的下拉清空**；
    · 校验从严（validate）：远端推错内容整份拒绝——宁可不更新，也不给用户
      下错链接 / 写错 size（size 错会导致下载按钮永久禁用，见 local_llm
      2026-11-17 的事故注释）。
"""
import json
import os
import re
import ssl
import time
import urllib.request

# git 权威源（gitee raw 会 302 到 CDN，urllib 默认跟随；实测 200）
GITEE_RAW = ("https://gitee.com/ActorPrime/ComfyHub/raw/master/"
             "configs/local_llm_models.json")
GITHUB_RAW = ("https://raw.githubusercontent.com/Actor-Prime/ComfyHub/master/"
              "configs/local_llm_models.json")

SOURCES = [
    ("gitee", GITEE_RAW),
    ("github", GITHUB_RAW),
    ("gh-proxy", "https://gh-proxy.com/" + GITHUB_RAW),
    ("ghproxy", "https://ghproxy.net/" + GITHUB_RAW),
]

CACHE_TTL = 12 * 3600          # 12 小时（与 plugin_store 一致）
_FETCH_TIMEOUT = 12            # 每源 1×12s 快速轮换，不拖启动

SCHEMA = 1
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_MIN_SIZE = 1_000_000          # ≥1MB：拦「把 GB 数当字节写」这类单位错误
_MAX_SIZE = 1024 ** 4          # ≤1TB：拦位数写多
_MAX_MODELS = 50               # 拦把别的数组贴进来的手滑


def cache_path() -> str:
    from app.paths import data_root
    d = os.path.join(data_root(), "cache")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "local_llm_models.json")


def _ssl_ctx():
    ctx = ssl.create_default_context()
    # 部分镜像/反代证书链不全，这里放宽（仅拉公开清单，无敏感数据）
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _sources() -> list:
    """源顺序：用户配置的 GitHub 代理优先，再公共多源轮换。

    与 plugin_store._sources 同款：gh_proxy 拼 raw 直链（用户在
    「系统设置」里配的自建反代走这里，公共源挂了也有兜底）。
    """
    srcs = []
    try:
        from app import config as _cfg
        gp = ((_cfg.load_config().get("settings") or {}).get("gh_proxy") or "").strip()
        if gp:
            if not gp.endswith("/"):
                gp += "/"
            srcs.append(("用户代理(%s)" % gp, gp + GITHUB_RAW))
    except Exception:
        pass
    return srcs + list(SOURCES)


# ---------------------------------------------------------------- 校验
def _check_urls(mid: str, key: str, urls) -> None:
    if not isinstance(urls, list) or not urls:
        raise ValueError("%s：%s 必须是非空数组" % (mid, key))
    for u in urls:
        if not isinstance(u, str) or not (
                u.startswith("https://") or u.startswith("http://")):
            raise ValueError("%s：%s 含非法地址 %r" % (mid, key, u))


def _check_size(mid: str, key: str, size) -> None:
    if isinstance(size, bool) or not isinstance(size, int):
        raise ValueError("%s：%s 必须是整数字节数" % (mid, key))
    if not (_MIN_SIZE <= size <= _MAX_SIZE):
        raise ValueError("%s：%s=%s 超出 %d~%d 字节范围"
                         % (mid, key, size, _MIN_SIZE, _MAX_SIZE))


def _check_gguf(mid: str, key: str, f) -> None:
    if not isinstance(f, str) or not f.lower().endswith(".gguf"):
        raise ValueError("%s：%s 必须是 .gguf 文件名" % (mid, key))


def validate(payload) -> list:
    """校验清单，返回模型数组；任何问题抛 ValueError。

    调用方约定：拉取路径按源捕获（一个源推错就跳下一个源），缓存/热替换
    路径捕获后保持现状。**只校验不改写**——返回的就是原对象。
    """
    if not isinstance(payload, dict):
        raise ValueError("顶层必须是对象")
    schema = payload.get("schema", SCHEMA)
    if schema != SCHEMA:
        # 未来 schema=2 时旧客户端整份拒收 → 回退内置，而不是错解析
        raise ValueError("不支持的 schema=%r" % (schema,))
    models = payload.get("models")
    if not isinstance(models, list) or not models:
        raise ValueError("models 必须是非空数组")
    if len(models) > _MAX_MODELS:
        raise ValueError("模型条数 %d 超过上限 %d" % (len(models), _MAX_MODELS))
    seen = set()
    for i, m in enumerate(models):
        if not isinstance(m, dict):
            raise ValueError("models[%d] 不是对象" % i)
        mid = m.get("id")
        if not isinstance(mid, str) or not _ID_RE.match(mid):
            raise ValueError("models[%d].id 非法：%r" % (i, mid))
        if mid in seen:
            raise ValueError("id 重复：%s" % mid)
        seen.add(mid)
        if not isinstance(m.get("name"), str) or not m["name"].strip():
            raise ValueError("%s：name 缺失" % mid)
        _check_gguf(mid, "file", m.get("file"))
        _check_size(mid, "size", m.get("size"))
        _check_urls(mid, "urls", m.get("urls"))
        if not isinstance(m.get("note"), str):
            # UI 悬停说明直接 m["note"]，缺了会 KeyError
            raise ValueError("%s：note 必须是字符串" % mid)
        vision = m.get("vision")
        if not isinstance(vision, bool):
            raise ValueError("%s：vision 必须是布尔" % mid)
        mm = m.get("mmproj")
        if vision and not mm:
            # 看图模型缺 mmproj = 下载完也不能看图（local_llm 头注铁律）
            raise ValueError("%s：vision=true 必须带 mmproj" % mid)
        if mm is not None:
            if not isinstance(mm, dict):
                raise ValueError("%s：mmproj 必须是对象" % mid)
            _check_gguf(mid, "mmproj.file", mm.get("file"))
            _check_size(mid, "mmproj.size", mm.get("size"))
            _check_urls(mid, "mmproj.urls", mm.get("urls"))
    return models


# ---------------------------------------------------------------- 拉取
def _fetch_one(url: str, timeout: int = _FETCH_TIMEOUT) -> list:
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 ComfyHub/0.8"})
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_ctx()) as r:
        raw = r.read()
    return validate(json.loads(raw))     # bytes 直接交给 json 探测 utf-8


def _save_cache(models: list, source: str) -> None:
    """原子写（tmp + replace）：半截文件只会被下一次 validate 拒掉"""
    cp = cache_path()
    tmp = cp + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"fetched_at": time.time(), "source": source,
                       "schema": SCHEMA, "models": models},
                      f, ensure_ascii=False)
        os.replace(tmp, cp)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass


def load(force: bool = False, log=print) -> tuple:
    """返回 (models, meta)。缓存优先 → 多源拉取 → 过期缓存 → 内置清单。

    **永不抛错、永不返回空**：下拉清单「有得用」比「一定最新」更重要。
    meta.source ∈ cache / <源名> / stale-cache / builtin。
    force=True 跳过「缓存还新鲜」的短路（联网仍会失败回退，只是不再信任
    新鲜缓存——给「我刚推了配置想立刻生效」留的口子）。
    """
    stale = None
    try:
        with open(cache_path(), "r", encoding="utf-8") as f:
            blob = json.load(f)
        models = validate(blob)
        age = time.time() - float(blob.get("fetched_at") or 0)
        if not force and age < CACHE_TTL:
            return models, {"source": "cache", "cached": True,
                            "count": len(models)}
        stale = (models, blob.get("fetched_at"))
    except Exception:
        pass

    for name, url in _sources():
        try:
            log("[清单] 从 %s 拉取模型清单…" % name)
            models = _fetch_one(url)
            _save_cache(models, name)
            log("[清单] ✅ %s：%d 个模型" % (name, len(models)))
            return models, {"source": name, "cached": False,
                            "count": len(models)}
        except Exception as e:
            log("[清单] %s 失败：%s" % (name, str(e)[:80]))
            time.sleep(0.3)

    if stale:
        log("[清单] ⚠️ 全部源失败，使用过期缓存（%d 个）" % len(stale[0]))
        return stale[0], {"source": "stale-cache", "cached": True,
                          "count": len(stale[0])}
    from app import local_llm
    log("[清单] ⚠️ 无缓存且全部源失败，使用内置清单（%d 个）"
        % len(local_llm.MODELS))
    return list(local_llm.MODELS), {"source": "builtin", "cached": False,
                                    "count": len(local_llm.MODELS)}


# ---------------------------------------------------------------- 应用
def apply(models) -> bool:
    """校验并热替换进 local_llm（MODELS + _BY_ID）。

    内容与当前一致、或校验不过 → 返回 False（调用方据此跳过 UI 重建）。
    """
    from app import local_llm
    try:
        models = validate({"schema": SCHEMA, "models": models})
    except Exception:
        return False
    try:
        new = json.dumps(models, ensure_ascii=False, sort_keys=True)
        cur = json.dumps(list(local_llm.MODELS), ensure_ascii=False,
                         sort_keys=True)
    except Exception:
        return False
    if new == cur:
        return False
    local_llm.set_models(models)
    return True


def apply_cache() -> bool:
    """同步读缓存并热替换（不联网——LocalLlmCard 构造时调用，必须快）。

    缓存缺失/损坏/校验不过 → False，保持内置清单不动。
    """
    try:
        with open(cache_path(), "r", encoding="utf-8") as f:
            models = validate(json.load(f))
    except Exception:
        return False
    return apply(models)
