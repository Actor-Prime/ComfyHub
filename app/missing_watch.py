# -*- coding: utf-8 -*-
"""ComfyUI 报「缺模型」→ 自动识别并给一键下载（2026-12-06）

客户场景（原始需求）：在 ComfyUI 自己的网页里打开工作流、点「运行」，页面报
`Value not in list: unet_name: 'xxx.safetensors' not in []`。客户不知道怎么找、
也不该去 HF 手动翻仓库 —— 这个模块负责**把这条报错接住**。

接在哪：`ProcManager.append_log()` 是 ComfyUI 输出的唯一漏斗（stdout + 落盘都在
这里过），在那儿调 `feed()`；命中后通知 UI（`set_notifier` 注册的回调）弹一键下载。

为什么要解析日志而不是读 API：
  · ComfyUI 的前端报错文本本来就只会出现在**服务端 stdout**里（`Failed to validate
    prompt for output X` / `Value not in list: ...`），前端只是把 node_errors 渲染
    出来；从 stdout 抓是唯一不用改上游、不用轮询 /history 的路子。
  · 不依赖具体输出节点 id，正则只认「字段名 + 文件名 + not in」三段。

判据尽量窄：只认下面两种形态，避免把普通日志误判成缺模型。
    Value not in list: unet_name: 'krea2_turbo_fp8_scaled.safetensors' not in []
    '"qwen_image_vae.safetensors" not in []'   （部分版本引号/措辞不同）
"""
import os
import re
import threading

# 字段名 → ComfyUI models 下的子目录（拿不准就不填，交给 model_resolve 的 path 推断）
FIELD_DIR = {
    "unet_name": "diffusion_models",
    "ckpt_name": "checkpoints",
    "clip_name": "text_encoders",
    "clip_name1": "text_encoders",
    "clip_name2": "text_encoders",
    "clip_name3": "text_encoders",
    "vae_name": "vae",
    "lora_name": "loras",
    "control_net_name": "controlnet",
    "style_model_name": "style_models",
    "upscale_model_name": "upscale_models",
    "gligen_name": "gligen",
    "hypernetwork_name": "hypernetworks",
    "model_name": "diffusion_models",
}

# `Value not in list: unet_name: 'x.safetensors' not in [...]`（字段名可能带前缀）
_RE_FIELD = re.compile(
    r"Value not in list:\s*([A-Za-z_][\w]*_name)\s*:\s*['\"]([^'\"]+)['\"]\s*not in",
    re.IGNORECASE)
# 兜底：`'x.safetensors' not in []`（无字段名时只能凭扩展名判）
_RE_BARE = re.compile(
    r"['\"]([^'\"]+\.(?:safetensors|gguf|ckpt|pt|pth|bin))['\"]\s+not in\s+\[",
    re.IGNORECASE)

_LOCK = threading.Lock()
_seen = {}            # (inst_id, filename) → True，避免同一条报错反复弹
_MAX_SEEN = 400
_notifier = None      # UI 注册的回调：fn(items) —— 在 UI 线程被调用
_pending = {}         # inst_id → {"items": [...], "timer": Thread}
# 同一份工作流的缺模型报错会在**同一时刻**连打三五行（一个节点一行）。
# 每行各弹一个框等于让用户点三次，所以攒 700ms 再一次性弹（2026-12-06 实测）。
_DEBOUNCE_SEC = 0.7


def set_notifier(fn):
    """注册 UI 回调（主窗启动时调一次；传 None 注销）"""
    global _notifier
    _notifier = fn


def reset_seen():
    """测试用：清掉去重缓存与待发缓冲"""
    with _LOCK:
        _seen.clear()
        for slot in _pending.values():
            t = slot.get("timer")
            if t is not None:
                t.cancel()
        _pending.clear()


def scan_line(line: str) -> list:
    """解析一行日志 → [{file, field, subdir}]（可能空列表，纯函数不碰网络）"""
    if not line or "not in" not in line:
        return []
    out = []
    for field, fname in _RE_FIELD.findall(line):
        out.append({"file": os.path.basename(fname),
                    "field": field.lower(),
                    "subdir": FIELD_DIR.get(field.lower(), "")})
    if not out:
        for fname in _RE_BARE.findall(line):
            out.append({"file": os.path.basename(fname),
                        "field": "", "subdir": ""})
    # 同一行里可能同时出现多个（一个工作流缺好几个）
    uniq, seen = [], set()
    for it in out:
        key = (it["file"], it["subdir"])
        if key in seen or not it["file"]:
            continue
        seen.add(key)
        uniq.append(it)
    return uniq


def resolve_items(raw: list, log=print) -> list:
    """把识别到的缺文件解析成「可下载项」；解析不到的原样带 downloadable=False

    这一步会**联网**（repack 仓库树扫描有 24h 缓存），所以只在真正命中报错时
    调一次，不放在 feed() 的热路径上。
    """
    from app import model_resolve
    out = []
    for it in raw:
        fname = it["file"]
        try:
            r = model_resolve.resolve_file(fname, online=True, log=log)
        except Exception as e:                    # noqa: BLE001
            log(f"[缺模型] 解析 {fname} 出错：{e}")
            r = None
        if not r:
            out.append({"file": fname, "subdir": it.get("subdir") or "",
                        "downloadable": False})
            continue
        out.append({
            "file": fname,
            "subdir": it.get("subdir") or r.get("subdir") or "checkpoints",
            "repo": r["repo"],
            "path": r["path"],
            "dest_name": r.get("dest_name") or os.path.basename(r["path"]),
            "size": int(r.get("size") or 0),
            "hf_url": r.get("hf_url", ""),
            "ms_url": r.get("ms_url", ""),
            "source": r.get("source", ""),
            "downloadable": True,
        })
    return out


def _flush(inst_id: str, log=print) -> None:
    """攒够时间 → 解析 + 通知 UI（一次对话框解决全部缺项）"""
    with _LOCK:
        slot = _pending.pop(inst_id, None)
        raw = list((slot or {}).get("items") or [])
    if not raw or _notifier is None:
        return
    try:
        items = resolve_items(raw, log=log)
    except Exception as e:                    # noqa: BLE001
        log(f"[缺模型] 解析线程异常：{e}")
        return
    try:
        _notifier(items)
    except Exception as e:                    # noqa: BLE001
        log(f"[缺模型] 通知 UI 失败：{e}")


def feed(inst_id: str, line: str, log=print) -> list:
    """日志漏斗调用点：命中就异步解析并通知 UI；返回本次识别到的原始项

    返回原始项（未解析）是为了让调用方/测试能断言「识别」，而不依赖网络。
    """
    raw = scan_line(line)
    if not raw:
        return []
    fresh = []
    with _LOCK:
        for it in raw:
            key = (inst_id, it["file"])
            if key in _seen:
                continue
            _seen[key] = True
            fresh.append(it)
        if len(_seen) > _MAX_SEEN:            # 简单上限，别让长跑进程无限涨
            _seen.clear()
        if not fresh:
            return []
        slot = _pending.setdefault(inst_id, {"items": [], "timer": None})
        slot["items"].extend(fresh)
        if slot.get("timer") is None:
            t = threading.Timer(_DEBOUNCE_SEC, _flush, args=(inst_id, log))
            t.daemon = True
            slot["timer"] = t
            t.start()
    return fresh
