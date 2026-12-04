# -*- coding: utf-8 -*-
"""工具台注册表 + 导入校验（0.8.42 T06，纯 Python 无 Qt，可被脚本测试直测）

文件态 schema（设计 §3.3②）：<数据根>/toolbenches/registry.json

    {"version": 1, "benches": [Bench, ...]}

    Bench = {id(tb_xxxxxxxx), name, desc, dir(相对 toolbenches/ 的目录名),
             source(generated|imported), port, depends_inst,
             created_at(ISO8601), pid(0=未记录), status}

    status ∈ starting | running | stopped | error | unknown
    （status 是声明值，真实状态以 /api/status 探活为准——手册 §10.4）

关键约定（设计 §4.5.2/4.5.3/4.5.4）：
  · 注册表是列表的**唯一真相源**；工具台自己的 config.json 是其运行时配置，
    ComfyHub 只在启动前注入 tool.url，不接管其余键；
  · 写盘 = tmp + os.replace 原子写；registry 损坏 → 当空处理（自愈重建）；
    **add/update/remove 写失败会抛**（T08 靠它做「入册失败反删目录回滚」）；
  · 导入校验失败 → 抛 ValueError(原因)，**不产生任何目录/注册项**；
  · 生成中的半成品只进 .staging/，不进 registry、不被列表扫描；
  · zip 导入带 zip-slip 防护：拒绝 `..` 条目与绝对路径（拒绝整个 zip）。
"""
import json
import os
import re
import shutil
import time
import uuid
import zipfile

from app.paths import data_root
# 2026-12 客户反馈：英文界面下导入工作台包失败的弹窗还是中文。这个模块的
# `validate_dir()` 短句会被上层原样拼进 PackError / ValueError 再弹给用户，
# 而 UI 层拿到的是 `str(e)`（已经拼好的成品），再 `T()` 也查不到表。
# 所以**在产生文案的地方翻**（validate_dir 的 return / 各 raise 点）。
from app.i18n import T

# Bench.status 合法值（schema §3.3②）
STATUS_VALUES = ("starting", "running", "stopped", "error", "unknown")

# validate_generated 的关键端点（手册 §7 九端点；缺 fatal 的直接判失败）
FATAL_ENDPOINTS = ("/api/status", "/api/generate", "/api/task", "/api/versions")
# 其余 5 个端点缺失只记 warning（设计 §4.5.4 第 4 道）
WARN_ENDPOINTS = ("/api/analyze", "/api/compose", "/api/revise",
                  "/api/polish", "/api/suggest")
# 前端违禁词软检查（手册 §2 硬规矩 1：前端不许出现工具内部名）
_FORBIDDEN_WORDS = ("KSampler", "clip_type")
_NODE_ID_RE = re.compile(r"node\s+\d+", re.I)


# ============================ 路径与注册表读写 ============================

def root() -> str:
    """工具台存储根：<数据根>/toolbenches/

    测试打桩本函数即可隔离到临时目录（内部所有调用都经它取路径）。
    """
    return os.path.join(data_root(), "toolbenches")


def _registry_path() -> str:
    return os.path.join(root(), "registry.json")


def _load_file() -> dict:
    """读全量；任何异常（不存在/损坏/非 dict）→ 当空结构，绝不抛（自愈）"""
    empty = {"version": 1, "benches": []}
    try:
        with open(_registry_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return empty
    except Exception:               # noqa: BLE001  损坏当空（自愈重建）
        return empty
    if not isinstance(data, dict):
        return empty
    benches = data.get("benches")
    if not isinstance(benches, list):
        benches = []
    return {"version": 1,
            "benches": [b for b in benches
                        if isinstance(b, dict) and b.get("id")]}


def _save_file(data: dict) -> None:
    """原子写；**失败抛 OSError** —— 调用方（T08）靠异常做目录回滚"""
    p = _registry_path()
    d = os.path.dirname(p)
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


def _normalize(b: dict) -> dict:
    """补齐/归一 Bench 字段（缺字段当空、非法值兜底，绝不抛）"""
    out = dict(b)
    bid = str(out.get("id") or "")
    out["id"] = bid
    out["name"] = str(out.get("name") or bid)
    out["desc"] = str(out.get("desc") or "")
    out["dir"] = str(out.get("dir") or bid)
    src = str(out.get("source") or "imported")
    out["source"] = "generated" if src == "generated" else "imported"
    try:
        port = int(out.get("port") or 0)
    except (TypeError, ValueError):
        port = 0
    out["port"] = port
    out["depends_inst"] = str(out.get("depends_inst") or "")
    out["created_at"] = str(out.get("created_at")
                            or time.strftime("%Y-%m-%dT%H:%M:%S"))
    try:
        out["pid"] = int(out.get("pid") or 0)
    except (TypeError, ValueError):
        out["pid"] = 0
    status = str(out.get("status") or "stopped")
    out["status"] = status if status in STATUS_VALUES else "unknown"
    return out


def load() -> list:
    """全部 Bench（坏条目跳过）；registry 损坏 → []"""
    return _load_file()["benches"]


def add(b: dict) -> None:
    """入册（同 id 覆盖）；写失败抛 OSError，供调用方回滚目录"""
    if not isinstance(b, dict) or not b.get("id"):
        raise ValueError("注册项缺少 id")
    data = _load_file()
    bid = b["id"]
    benches = [x for x in data["benches"] if x.get("id") != bid]
    benches.append(_normalize(b))
    data["benches"] = benches
    _save_file(data)


def update(bid: str, **kw) -> None:
    """按 id 合并字段并落盘；id 不存在 → 静默返回；写失败抛"""
    if not bid:
        return
    data = _load_file()
    found = False
    for b in data["benches"]:
        if b.get("id") == bid:
            b.update(kw)
            found = True
            break
    if not found:
        return
    # 合并后再整体归一（补缺字段/兜底非法值）
    data["benches"] = [_normalize(x) for x in data["benches"]]
    _save_file(data)


def remove(bid: str) -> None:
    """移除注册项（不动目录——回收站删除由调用方先做）；写失败抛"""
    if not bid:
        return
    data = _load_file()
    before = len(data["benches"])
    data["benches"] = [b for b in data["benches"] if b.get("id") != bid]
    if len(data["benches"]) != before:
        _save_file(data)


def get(bid: str) -> dict:
    """按 id 取 Bench；不存在返回 {}"""
    for b in _load_file()["benches"]:
        if b.get("id") == bid:
            return b
    return {}


def resolve_dir(bench_id: str) -> str:
    """Bench 的绝对目录路径；id 不存在 → 空串"""
    b = get(bench_id)
    if not b:
        return ""
    return os.path.join(root(), b.get("dir") or b.get("id") or "")


# ============================ 导入校验（三件套） ============================

def _read_json(path: str):
    """读 JSON 文件；失败/非 dict → None"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:               # noqa: BLE001
        return None
    return data if isinstance(data, dict) else None


def _valid_port(port) -> bool:
    return isinstance(port, int) and not isinstance(port, bool) \
        and 1 <= port <= 65535


def validate_dir(path: str) -> tuple:
    """工具台目录三件套校验（设计 §4.5.3）。

    返回 (ok, msg)：
      失败 → (False, 原因)；成功 → (True, 警告或空串)。
    1. config.json 存在且 json.loads 成功、含 int port(1-65535) 与 host；
    2. app.py 存在且 compile(src, "app.py", "exec") 成功（只编译不执行）；
    3. web/index.html 存在且 >1KB；web/ 下 html 文件数 >1 → warning。
    """
    if not os.path.isdir(path):
        return False, T("目录不存在")
    # ---- 1. config.json ----
    cfg_path = os.path.join(path, "config.json")
    if not os.path.isfile(cfg_path):
        return False, T("缺少 config.json")
    cfg = _read_json(cfg_path)
    if cfg is None:
        return False, T("config.json 解析失败")
    if not _valid_port(cfg.get("port")):
        return False, T("config.json 缺少合法的 port（1-65535）")
    if not isinstance(cfg.get("host"), str):
        return False, T("config.json 缺少 host 字段")
    # ---- 2. app.py（只编译不执行） ----
    app_path = os.path.join(path, "app.py")
    if not os.path.isfile(app_path):
        return False, T("缺少 app.py")
    try:
        with open(app_path, "r", encoding="utf-8") as f:
            src = f.read()
        compile(src, "app.py", "exec")
    except SyntaxError:
        return False, T("app.py 语法错误")
    except (OSError, UnicodeDecodeError):
        return False, T("app.py 读取失败")
    # ---- 3. web/index.html ----
    web_dir = os.path.join(path, "web")
    idx = os.path.join(web_dir, "index.html")
    if not os.path.isfile(idx):
        return False, T("缺少 web/index.html")
    try:
        if os.path.getsize(idx) <= 1024:       # >1KB
            return False, T("web/index.html 过小（需大于 1KB）")
    except OSError:
        return False, T("web/index.html 读取失败")
    # 软检查：非单文件前端（不阻断导入，只提示）
    try:
        htmls = [n for n in os.listdir(web_dir)
                 if n.lower().endswith((".html", ".htm"))]
    except OSError:
        htmls = []
    if len(htmls) > 1:
        return True, T("非单文件前端（web/ 下有多个 html 文件）")
    return True, ""


# ============================ 导入（文件夹 / zip） ============================

def _new_id() -> str:
    return "tb_" + uuid.uuid4().hex[:8]


def _cleanup(path: str) -> None:
    """尽力删除目录（清理失败不掩盖原始错误）"""
    try:
        if path and os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
    except Exception:               # noqa: BLE001
        pass


def _bench_from_dir(bid: str, content: str, source: str,
                    fallback_name: str) -> dict:
    """从目录里的 config.json 组装 Bench（config 读不到则用兜底值）"""
    cfg = _read_json(os.path.join(content, "config.json")) or {}
    name = str(cfg.get("name") or "").strip() or fallback_name or bid
    return _normalize({
        "id": bid,
        "name": name,
        "desc": str(cfg.get("desc") or ""),
        "dir": bid,
        "source": source,
        "port": cfg.get("port") if _valid_port(cfg.get("port")) else 0,
        "depends_inst": "",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "pid": 0,
        "status": "stopped",
    })


def import_folder(src: str) -> dict:
    """导入文件夹：校验 → 复制到 toolbenches/<id>/ → 入册。

    校验失败抛 ValueError(原因)，**不产生任何目录/注册项**；
    复制/入册失败回滚已建目录后重抛。
    """
    src = os.path.abspath(src)
    ok, msg = validate_dir(src)
    if not ok:
        raise ValueError(msg)
    bid = _new_id()
    fallback = os.path.basename(src.rstrip("\\/")) or bid
    bench = _bench_from_dir(bid, src, "imported", fallback)
    dest = os.path.join(root(), bid)
    os.makedirs(root(), exist_ok=True)
    try:
        shutil.copytree(src, dest)
    except Exception as e:
        _cleanup(dest)
        raise RuntimeError(T("复制目录失败：%s") % e) from e
    try:
        add(bench)
    except Exception:
        _cleanup(dest)              # 入册失败 → 反删目录，保证两处一致
        raise
    return bench


def _unsafe_zip_name(name: str) -> bool:
    """zip-slip 判定：`..` 段 / 绝对路径 / 规范化后逃出目标目录"""
    if not name:
        return True
    if name.startswith("/") or name.startswith("\\"):
        return True
    if re.match(r"^[A-Za-z]:", name):           # C: / C:\\ 绝对或盘符相对
        return True
    parts = re.split(r"[\\/]", name)
    if any(p == ".." for p in parts):
        return True
    norm = os.path.normpath(name)
    if norm.startswith("..") or os.path.isabs(norm):
        return True
    return False


def import_zip(src: str) -> dict:
    """导入 zip：zip-slip 检查 → 解压到 .staging/ → 校验 → 原子移入 → 入册。

    · 含 `..` 条目或绝对路径 → 拒绝**整个** zip，抛 ValueError("压缩包路径非法")；
    · 顶层没三件套但恰好一个子目录有 → 下钻一层（GitHub 下载 zip 的外层目录）；
    · 校验失败 → 清 staging，抛 ValueError(原因)，零残留；
    · 入册失败 → 反删已移入的目录。
    """
    staging_parent = os.path.join(root(), ".staging")
    staging = os.path.join(staging_parent, "import_" + uuid.uuid4().hex[:8])
    content = None
    dest = None
    try:
        try:
            zf = zipfile.ZipFile(src)
        except (zipfile.BadZipFile, OSError) as e:
            raise ValueError(T("不是合法的 zip 压缩包")) from e
        with zf:
            names = zf.namelist()
            for n in names:
                if _unsafe_zip_name(n):
                    raise ValueError(T("压缩包路径非法"))
            os.makedirs(staging, exist_ok=True)
            try:
                zf.extractall(staging)
            except Exception as e:
                raise ValueError(T("解压失败：%s") % e) from e
        # ---- 校验（顶层 或 单层子目录下钻） ----
        content = staging
        ok, msg = validate_dir(content)
        if not ok:
            try:
                subs = [os.path.join(content, d)
                        for d in os.listdir(content)
                        if os.path.isdir(os.path.join(content, d))]
            except OSError:
                subs = []
            if len(subs) == 1 and validate_dir(subs[0])[0]:
                content = subs[0]
                ok, msg = True, ""
        if not ok:
            raise ValueError(msg)
        # ---- 分配 id、原子移入、入册 ----
        bid = _new_id()
        zip_base = os.path.splitext(os.path.basename(src))[0]
        bench = _bench_from_dir(bid, content, "imported", zip_base)
        dest = os.path.join(root(), bid)
        os.makedirs(root(), exist_ok=True)
        try:
            shutil.move(content, dest)
            if os.path.isdir(staging):          # 下钻时清掉外层残壳
                _cleanup(staging)
        except Exception as e:
            _cleanup(dest)
            raise RuntimeError(T("移入目录失败：%s") % e) from e
        try:
            add(bench)
        except Exception:
            _cleanup(dest)                      # 入册失败 → 反删目录
            raise
        return bench
    finally:
        if os.path.isdir(staging):
            _cleanup(staging)


# ============================ 来源档案（0.8.48 版权保护） ============================

def pack_state(bench_dir: str) -> dict:
    """读工作台的来源档案 → {verify, locked, author, version, ...}（供 UI 一行显示）

    `verify` 是**导入当时**的验签结论快照（origin.json 里存的那份）：
    事后文件被改不会改这个值——那是 check_integrity 的活，两者分工明确。

    纯读，绝不抛：档案缺失（文件夹导入、0.8.47 老包）→ 全默认值。
    """
    from app import toolbench_origin as origin
    o = origin.read_origin(bench_dir)
    prov = o.get("provenance") or []
    last = prov[-1] if prov else {}
    try:
        version = int(last.get("version") or 0)
    except (TypeError, ValueError):
        version = 0
    return {
        "verify": str(o.get("verify") or "none"),
        "locked": o.get("mode") == "locked",
        "mode": str(o.get("mode") or ""),
        "author": str(last.get("author") or ""),
        "version": version,
        "source_hash": str(o.get("source_hash") or ""),
        # "signed" = 基线是作者给的；"on_import" = 导入时现算（老包）；
        # "" = 没有基线（文件夹/zip 导入，启动校验不跑）
        "baseline": str(o.get("baseline") or ""),
    }


# ============================ 生成结果五道校验 ============================

def _nonempty(v) -> bool:
    return isinstance(v, str) and bool(v.strip())


def validate_generated(files: dict) -> tuple:
    """AI 生成结果五道结构校验（设计 §4.5.4）。

    files = {"config.json": str, "app.py": str, "web/index.html": str}
    返回 (ok, problems)：
      ok=False → problems 为致命错误列表（任一 fatal 即失败，调用方回滚 staging）；
      ok=True  → problems 为警告列表（次要端点缺失 / 违禁词软检查）。

    五道：① 含三件套 → ② config.json 可解析且 port 合法 → ③ compile(app.py)
          → ④ 含 4 个 fatal 端点（其余 5 端点缺失只 warning）
          → ⑤ web/index.html 非空（fatal）+ 违禁词软检查（warning）。
    """
    files = files if isinstance(files, dict) else {}
    errors, warnings = [], []
    # ---- ① 三件套 ----
    if not _nonempty(files.get("config.json")):
        errors.append("缺少 config.json")
    if not _nonempty(files.get("app.py")):
        errors.append("缺少 app.py")
    if not _nonempty(files.get("web/index.html")):
        errors.append("缺少 web/index.html")
    if errors:
        return False, errors
    # ---- ② config.json ----
    try:
        cfg = json.loads(files["config.json"])
    except Exception:               # noqa: BLE001
        cfg = None
    if not isinstance(cfg, dict):
        errors.append("config.json 解析失败")
    elif not _valid_port(cfg.get("port")):
        errors.append("config.json 的 port 非法")
    # ---- ③ compile(app.py) ----
    app_src = files["app.py"]
    try:
        compile(app_src, "app.py", "exec")
    except SyntaxError:
        errors.append("app.py 语法错误")
    except Exception:               # noqa: BLE001
        errors.append("app.py 编译失败")
    # ---- ④ 端点契约 ----
    miss_fatal = [e for e in FATAL_ENDPOINTS if e not in app_src]
    if miss_fatal:
        errors.append("app.py 缺少关键端点：" + "、".join(miss_fatal))
    miss_warn = [e for e in WARN_ENDPOINTS if e not in app_src]
    if miss_warn:
        warnings.append("app.py 缺少次要端点：" + "、".join(miss_warn))
    # ---- ⑤ 前端非空（fatal）+ 违禁词软检查（warning） ----
    html = files["web/index.html"]
    if not html.strip():
        errors.append("web/index.html 内容为空")
    hits = [w for w in _FORBIDDEN_WORDS if w in html]
    if _NODE_ID_RE.search(html):
        hits.append("node 数字编号")
    if hits:
        warnings.append("web/index.html 疑似含工具内部名："
                        + "、".join(hits))
    if errors:
        return False, errors
    return True, warnings


# ============================ 启动前注入 tool.url ============================

def inject_tool_url(bench: dict, api_base: str) -> None:
    """把依赖实例的 api_base 写进工具台 config.json 的 tool.url（原子写）。

    这是工具台与 ComfyUI 实例**唯一**的运行期耦合点（设计 §4.5.5 步骤 3）。
    只覆盖 tool.url 一个键，其余键（timeout_sec 等）原样保留。
    目录缺失/config.json 损坏 → 抛 RuntimeError（启动流程报错中止）。
    """
    bid = (bench or {}).get("id") or ""
    d = resolve_dir(bid)
    if not d or not os.path.isdir(d):
        raise RuntimeError(T("工具台目录不存在，无法注入 tool.url"))
    cfg_path = os.path.join(d, "config.json")
    cfg = _read_json(cfg_path)
    if cfg is None:
        raise RuntimeError(T("config.json 读取失败，无法注入 tool.url"))
    tool = cfg.get("tool")
    if not isinstance(tool, dict):
        tool = {}
    tool["url"] = str(api_base or "")
    cfg["tool"] = tool
    tmp = cfg_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, cfg_path)
