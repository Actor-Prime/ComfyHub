# -*- coding: utf-8 -*-
"""AI 模型配置库（0.8.47 客户需求）

背景
    设置页原来只有**一套**扁平配置（ai_base_url / ai_api_key / ai_model / ...），
    想换家服务商就得把地址、Key、模型名整套重填。客户手上常有 3~4 个 Key
    （包月套餐、按量付费、备用站），来回切一次就要背一遍地址，非常痛苦。

关键取舍：**配置库 + 回填**，不动下游
    settings["ai_profiles"] = [Profile, ...]   用户保存过的模型
    settings["ai_active"]   = "ap_xxxxxxxx"    当前生效那条
    切换/保存时把生效那条**回填**到原来的扁平键（ai_provider / ai_base_url /
    ai_api_key / ai_model / ai_think / ai_max_tokens），于是
    ai_assist / ai_agent / ai_models 一行都不用改（它们只读扁平键），
    老用户的单套配置也能无缝迁移成「列表里只有一条」。

Profile
    {id, name, provider, base_url, api_key, model, think, max_tokens,
     caps, created_at}
      name     显示名（默认取模型名，可改）
      provider ai_providers 的 id；"custom" = 自定义端点
      caps     {"tools": True|False|None, "vision": True|False|None, ...}
               **None = 没测出来**（网络/鉴权失败），不等于不支持 —— 判定文案
               必须区分这两种，否则用户会以为好好的模型不能识图。

能力要求（客户原话：「接入的模型必须要求能调用 MCP 和识图的」）
    工具调用（MCP 的底座）与识图两项做成**实测**：各发一条极短请求看是否 400。
    实测比查表靠谱（同名模型在不同托管站能力不同），代价是添加模型时多 2 次
    小请求（每次 <20 token）。测不出来就标「未验证」，不拦保存。
"""
import json
import time
import uuid

from app import ai_assist

# 1×1 透明 PNG（识图探针用；越小越省，1 像素足够让服务端判定「这是图片输入」）
_TINY_PNG = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
    "YPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")

THINK_VALUES = ("off", "normal", "deep")

# 探针请求里的工具定义：只求「服务端认不认 tools 字段」，不求真被调用
_PROBE_TOOL = {
    "type": "function",
    "function": {
        "name": "get_current_time",
        "description": "Return the current time in ISO 8601 format.",
        "parameters": {"type": "object", "properties": {}},
    },
}

# 400 的报错正文里出现这些词 → 判「确实不支持」（而不是网络问题）
_TOOL_HINTS = ("tool", "function", "tool_choice", "tools")
_VISION_HINTS = ("image", "vision", "multimodal", "image_url", "content type")


def new_id() -> str:
    return "ap_" + uuid.uuid4().hex[:8]


# ---------------------------------------------------------------- 归一 / 读写

def normalize(p: dict) -> dict:
    """补齐字段、兜底非法值；绝不抛"""
    p = dict(p or {})
    out = {
        "id": str(p.get("id") or ""),
        "name": str(p.get("name") or "").strip(),
        "provider": str(p.get("provider") or "").strip(),
        "base_url": str(p.get("base_url") or "").strip(),
        "api_key": str(p.get("api_key") or ""),
        "model": str(p.get("model") or "").strip(),
        "think": str(p.get("think") or "off"),
        "created_at": str(p.get("created_at") or ""),
    }
    # 没写供应商的（老配置迁移、外部导入的配置）按域名反查，别一律当自定义
    if not out["provider"]:
        out["provider"] = _guess_provider(out["base_url"])
    if out["think"] not in THINK_VALUES:
        out["think"] = "off"
    try:
        out["max_tokens"] = int(p.get("max_tokens") or 4000)
    except (TypeError, ValueError):
        out["max_tokens"] = 4000
    if out["max_tokens"] < 256:
        out["max_tokens"] = 256
    caps = p.get("caps")
    caps = caps if isinstance(caps, dict) else {}
    out["caps"] = {
        "tools": _tri(caps.get("tools")),
        "vision": _tri(caps.get("vision")),
        "checked_at": str(caps.get("checked_at") or ""),
    }
    if not out["name"]:
        out["name"] = out["model"] or out["id"] or "未命名模型"
    if not out["created_at"]:
        out["created_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return out


def _tri(v):
    """三态布尔：True / False / None（None=没测过/测不出来）"""
    return v if isinstance(v, bool) else None


def _guess_provider(base_url: str) -> str:
    """按域名反查供应商；认不出 / 查不了 → custom（绝不抛）"""
    if not base_url:
        return "custom"
    try:
        from app import ai_providers as _prov
        return str(_prov.match(base_url) or "custom") or "custom"
    except Exception:               # noqa: BLE001 - 猜不出来不该拦住保存
        return "custom"


def from_flat(st: dict) -> dict:
    """把扁平配置装成第一条 Profile；没有任何 AI 配置时返回 {}"""
    st = st if isinstance(st, dict) else {}
    base = str(st.get("ai_base_url") or "").strip()
    model = str(st.get("ai_model") or "").strip()
    key = str(st.get("ai_api_key") or "")
    if not (base or model or key):
        return {}
    return normalize({
        "id": new_id(),
        "name": model or base,
        # 老配置没存 ai_provider 时**不填**自定义，交给 normalize 按域名反查
        "provider": str(st.get("ai_provider") or ""),
        "base_url": base,
        "api_key": key,
        "model": model,
        "think": str(st.get("ai_think") or "off"),
        "max_tokens": st.get("ai_max_tokens") or 4000,
        "caps": st.get("ai_caps") if isinstance(st.get("ai_caps"), dict) else {},
    })


def ensure(st: dict) -> tuple:
    """保证配置库存在；老配置自动迁移成一条。

    返回 (profiles, active_id, changed)：changed=True 表示这次**新增/修好**了
    东西，调用方可以据此决定要不要落盘（本函数自身**不写盘**）。
    """
    st = st if isinstance(st, dict) else {}
    changed = False
    raw = st.get("ai_profiles")
    profs = []
    if isinstance(raw, list):
        seen = set()
        for p in raw:
            if not isinstance(p, dict):
                continue
            n = normalize(p)
            if not n["id"] or n["id"] in seen:
                n["id"] = new_id()      # 坏条目/重复 id 修掉，别让整库作废
                changed = True
            seen.add(n["id"])
            profs.append(n)
    if not profs:
        one = from_flat(st)
        if one:
            profs = [one]
            changed = True
    act = str(st.get("ai_active") or "")
    if profs and not any(p["id"] == act for p in profs):
        act = profs[0]["id"]
        changed = True
    if not profs:
        act = ""
    return profs, act, changed


def get(st: dict, pid: str) -> dict:
    profs, _act, _c = ensure(st)
    for p in profs:
        if p["id"] == pid:
            return p
    return {}


def active(st: dict) -> dict:
    profs, act, _c = ensure(st)
    for p in profs:
        if p["id"] == act:
            return p
    return profs[0] if profs else {}


def apply_active(st: dict, pid: str = "") -> dict:
    """把指定（默认当前生效）那条**回填**到扁平键；返回那条 Profile

    这是整个模块唯一与下游的接缝：ai_assist / ai_agent / ai_models 都只读
    这些扁平键，所以切换模型不需要它们配合。
    """
    st = st if isinstance(st, dict) else {}
    profs, act, _c = ensure(st)
    target = {}
    want = str(pid or act or "")
    for p in profs:
        if p["id"] == want:
            target = p
            break
    if not target:
        return {}
    st["ai_provider"] = target["provider"]
    st["ai_base_url"] = target["base_url"]
    st["ai_api_key"] = target["api_key"]
    st["ai_model"] = target["model"]
    st["ai_think"] = target["think"]
    st["ai_max_tokens"] = target["max_tokens"]
    st["ai_active"] = target["id"]
    return target


def upsert(st: dict, prof: dict) -> dict:
    """新增/更新一条，并写回 settings（**不落盘**，由调用方 save_config）"""
    st = st if isinstance(st, dict) else {}
    profs, act, _c = ensure(st)
    n = normalize(prof)
    if not n["id"]:
        n["id"] = new_id()
    profs = [p for p in profs if p["id"] != n["id"]] + [n]
    st["ai_profiles"] = profs
    if not act:
        act = n["id"]
    st["ai_active"] = act
    return n


def remove(st: dict, pid: str) -> tuple:
    """删一条；**不允许删掉最后一条**。返回 (ok, msg)"""
    st = st if isinstance(st, dict) else {}
    profs, act, _c = ensure(st)
    if len([p for p in profs if p["id"] != pid]) == 0:
        return False, "至少要保留一个模型配置"
    profs = [p for p in profs if p["id"] != pid]
    st["ai_profiles"] = profs
    if act == pid:
        act = profs[0]["id"]
        st["ai_active"] = act
        apply_active(st, act)
    return True, ""


def cap_text(caps: dict) -> str:
    """能力摘要（UI 用）：支持 / 不支持 / 未验证 三态分开说

    2026-12-06：分词走 T()。原来整串是中文拼死的，英文模式下设置页
    「能力：工具调用 支持 · 识图 支持」永远不翻（巡检抓到的就是它）。
    中文模式下 T() 恒等，`tests/test_ai_profiles.py` 的 4a 断言不受影响。
    """
    from app.i18n import T
    caps = caps if isinstance(caps, dict) else {}

    def one(v):
        if v is True:
            return T("支持")
        if v is False:
            return T("不支持")
        return T("未验证")

    return "%s %s · %s %s" % (T("工具调用"), one(caps.get("tools")),
                              T("识图"), one(caps.get("vision")))


def unsuitable(caps: dict) -> list:
    """**确认不支持**的项（None 不算）；返回 ["工具调用", "识图"] 子集"""
    caps = caps if isinstance(caps, dict) else {}
    out = []
    if caps.get("tools") is False:
        out.append("工具调用")
    if caps.get("vision") is False:
        out.append("识图")
    return out


# ---------------------------------------------------------------- 能力实测

def _classify(err: Exception, hints) -> bool:
    """把一次失败归类：命中能力关键词 → False（确实不支持）；否则 None（测不出）

    ApiError 的字段叫 status（不是 code），这里两个都认，别被某一版改名坑到。
    """
    code = getattr(err, "status", None) or getattr(err, "code", None)
    text = (str(getattr(err, "detail", "") or "") + " " + str(err)).lower()
    if code in (400, 422) and any(h in text for h in hints):
        return False
    return None


def _chat_once(base_url, api_key, model, payload, direct, timeout):
    """发一条极短 chat 请求；返回 (ok, err)"""
    url = ai_assist._v1_base(base_url) + "/chat/completions"
    body = json.dumps(payload).encode("utf-8")
    try:
        ai_assist._request(url, api_key, data=body, timeout=timeout,
                           direct=direct)
        return True, None
    except Exception as e:              # noqa: BLE001 - 探针失败不冒泡
        return False, e


def probe_caps(base_url: str, api_key: str, model: str, direct: bool = True,
               timeout: int = 25) -> dict:
    """实测两项能力：工具调用（MCP 底座）与识图。

    返回 {"tools": True/False/None, "vision": ..., "checked_at": ...,
          "detail": 人话说明}：
      True  = 服务端接受了这类请求；
      False = 明确拒绝（4xx 且报错里点名 tool/function 或 image/vision）；
      None  = 测不出来（鉴权失败、网络问题、超时）——**不等于不支持**。
    """
    out = {"tools": None, "vision": None, "checked_at": "",
           "detail": ""}
    if not (base_url and api_key and model):
        out["detail"] = "地址/Key/模型名不全，未做能力检测"
        return out
    notes = []

    # ---- ① 工具调用 ----
    p_tools = {
        "model": model,
        "messages": [{"role": "user", "content": "ping"}],
        "tools": [_PROBE_TOOL],
        "tool_choice": "auto",
        "max_tokens": 16,
        "temperature": 0,
    }
    ok, err = _chat_once(base_url, api_key, model, p_tools, direct, timeout)
    if ok:
        out["tools"] = True
    else:
        out["tools"] = _classify(err, _TOOL_HINTS)
        if out["tools"] is False:
            notes.append("该接口不接受 tools 参数")
        elif err is not None:
            notes.append("工具调用检测未完成：%s"
                         % ai_assist.describe_error(err, one_line=True))

    # ---- ② 识图 ----
    p_vision = {
        "model": model,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": "描述这张图片"},
            {"type": "image_url",
             "image_url": {"url": "data:image/png;base64," + _TINY_PNG}},
        ]}],
        "max_tokens": 16,
        "temperature": 0,
    }
    ok2, err2 = _chat_once(base_url, api_key, model, p_vision, direct, timeout)
    if ok2:
        out["vision"] = True
    else:
        out["vision"] = _classify(err2, _VISION_HINTS)
        if out["vision"] is False:
            notes.append("该接口不接受图片输入")
        elif err2 is not None:
            notes.append("识图检测未完成：%s"
                         % ai_assist.describe_error(err2, one_line=True))

    if out["tools"] is True and out["vision"] is True:
        out["detail"] = ""
    else:
        out["detail"] = "；".join(notes)
    out["checked_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return out
