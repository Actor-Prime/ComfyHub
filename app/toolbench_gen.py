# -*- coding: utf-8 -*-
"""工具台 AI 生成管线（0.8.42 T08，纯 Python 无 Qt，可被脚本测试直测）

一句话描述 → AI 单次对话出三件套 JSON → 五级解析容错 → staging 五道结构校验
→ 原子改名入册（设计 §4.5.4，决策②③）：

  · AI 通道复用 settings 的 ai_enabled/ai_base_url/ai_api_key/ai_model
    （与 AI 助手同链路），底层 ai_assist._post_chat（:303，思维链截断自动
    加倍重试）；ai_enabled 未开 → 人话提示去设置页开启，不静默降级；
  · 解析五级（手册 §6.2）：①去围栏 json.loads → ②首个 {…} 末个 } 再 loads
    → ③正则提字段 → ④逐文件 ``` 围栏提取 → ⑤报错并把 raw 存
    .gen_logs/<ts>.txt；
  · 半成品回滚（决策③）：staging 写齐后跑 reg.validate_generated 五道，
    任一 fatal → rmtree(staging)、不入册、结构化错误 + raw 留档；
    全过 → os.replace(staging, toolbenches/<id>) 原子改名 →
    registry.add(source="generated")（入册失败反删目录，两处一致）。
"""
import json
import os
import re
import time
import uuid

from app import ai_assist
from app import process as _proc
from app import toolbench_registry as reg

# AI 请求参数：代码生成输出量大，给足额度（_post_chat 截断会自动加倍重试）
_ASK_TIMEOUT = 300
_ASK_MAX_TOKENS = 8000
# 生成台的候选端口段（手册 §10.1 示例 8770；避开注册表已占 + 实际监听）
_PORT_RANGE = range(8770, 8791)

_FILE_KEYS = ("config.json", "app.py", "web/index.html")


class GenParseError(Exception):
    """AI 输出五级解析全部失败（调用方负责 raw 留档）"""


class GenValidationError(Exception):
    """五道结构校验 fatal 失败；.problems = 结构化错误列表"""

    def __init__(self, problems):
        self.problems = [str(p) for p in (problems or [])]
        super().__init__("；".join(self.problems) or "结构校验失败")


# ============================ 提示词 ============================

# 手册要点内嵌（章节号见注释；常量避免每次生成重复拼接）
# 《AI 工作台搭建手册》tmp_ai_workbench_manual.txt
_SYSTEM_PROMPT = """\
你是「AI 工作台」的代码生成器。根据用户的一句话描述，生成一个完整可运行的\
「工具台」（toolbench：stdlib 单进程后端 + 单文件前端）。严格遵守以下规范：

【§2 四层架构】
人 ←→ 单页前端（单文件 / 零构建 / 无框架）
          ↕ JSON over HTTP
    单进程后端（Python stdlib http.server 手写路由）
          ↕                        ↕
    AI 网关（本地小模型或云 API）   工具适配层 adapter
                                        ↕
                                重型工具（ComfyUI / FFmpeg / TTS …）

【§2 三条硬规矩（违反任一条必返工）】
1. 前端里不许出现任何工具内部名称：不许有 KSampler、node 452、clip_type 这种\
字眼；前端只认「工作流 ID」和「槽位名」。
2. 后端里不许出现任何界面文案：后端只返回结构化数据（{ok:...}），措辞全部\
在前端。
3. 适配层是唯一知道「工具长什么样」的地方：节点 id、字段位置、必填约束、\
固定指令全部关在 adapter 里。

【§7 API 契约（9 个端点，app.py 必须按此实现）】
GET  /api/status   → {ok, llm:{ok,model}, tool:{ok,url,queue}}   顶部三灯
POST /api/analyze  入 {image}          → {intent:{…}, suggestions:[]}
POST /api/compose  入 {intent, note}   → {blocks:[]}
POST /api/revise   入 {blocks, note, target} → {blocks:[]}
POST /api/polish   入 {blocks}         → {blocks:[]}
POST /api/suggest  入 {blocks}         → {suggestions:[]}
POST /api/generate 入 {prompt,width,height,steps,cfg,seed,seed_mode} → {id, seed}
GET  /api/task?id= → {status,msg,elapsed,meta,err}   轮询 1.5s 一次
GET  /api/versions → {versions:[]}
统一响应约定：成功 {ok:true, …}；失败 {ok:false, error:"人话原因"}。
长任务一律「提交返回 id + 轮询」（1.5s 一次，进度封顶 94%），不要长连接/SSE。
其中 /api/status、/api/generate、/api/task、/api/versions 是关键端点（缺一\
不可）；其余 5 个端点可按功能裁剪，缺失不影响生成通过。

【§10.1 config.json 外置一切可变项】
形如 {"host":"0.0.0.0","port":8770,"token":"…","llm":{"base","key","model",\
"timeout_sec"},"tool":{"url","timeout_sec"},"<tool>_params":{…}}。
模型名、地址、密钥、参数全在 config.json，代码零硬编码；port 必须是
1-65535 的整数、host 必填字符串。

【运行环境约束】
- 后端：Python 3.10+ 标准库单进程（http.server，手写 if path == "/api/xxx" \
路由），零第三方依赖、零 pip 安装；
- 前端：单个 web/index.html（>1KB），零构建、无框架、无 CDN 等外部依赖；
- 日志必须写 data/app.log（宿主用 pythonw 启动，没有 stdout）；
- 宿主启动器先探活 /api/status、已在跑就不重启（坑 #13）——你无需实现\
启动器，但 /api/status 必须立即返回。

【输出格式（唯一允许的输出）】
只输出一个 JSON 对象（可以包在 ```json 围栏里），不要任何解释文字：
{"name":"工具台名（不超过 12 字）","desc":"一句话功能描述",
 "files":{"config.json":"…完整内容…","app.py":"…完整内容…",
          "web/index.html":"…完整内容…"}}
三个文件内容必须完整（不得省略、不得用 … 或「同上」占位），app.py 必须能\
直接 compile 通过。"""


def build_system_prompt() -> str:
    """system prompt（手册 §2/§7/§10.1/§11 要点内嵌，常量见 _SYSTEM_PROMPT）"""
    return _SYSTEM_PROMPT


def build_user(desc: str, port: int, inst: "dict | None" = None) -> str:
    """user prompt = 一句话描述 + 建议端口 + 依赖实例信息（可选）"""
    lines = ["请为下面这个需求生成完整工具台代码：",
             str(desc or "").strip() or "（未填写描述）",
             "",
             "建议端口：%d（config.json 的 port 用这个值）" % int(port)]
    if inst:
        name = str(inst.get("name") or inst.get("id") or "未命名实例")
        url = ""
        try:
            from app.api_base import api_base
            url = api_base(inst)
        except Exception:               # noqa: BLE001 - 拿不到地址就只给名称
            url = ""
        lines += ["", "依赖的 ComfyUI 实例：",
                  "- 名称：%s" % name]
        if url:
            lines.append("- API 地址：%s" % url)
        lines.append("（tool.url 由宿主启动时自动注入，config.json 保留 "
                     "tool 键即可）")
    lines += ["", "输出只给一个 JSON 对象（格式见系统说明）。"]
    return "\n".join(lines)


# ============================ AI 调用 + 五级解析 ============================

def ask(settings: dict, desc: str, port: int, log=print,
        inst: "dict | None" = None) -> dict:
    """调 AI 一次并解析出 files。

    返回 {ok, name, desc, files, msg, raw, raw_path}：
      · AI 未开 → ok=False，msg 人话提示去设置页（不静默降级）；
      · 请求失败/输出无法解析 → ok=False，raw 留档 .gen_logs/（raw_path）；
      · 成功 → files 含已解析出的键（缺件交给五道校验去判）。
    """
    st = settings or {}
    if not ai_assist.enabled(st):
        return {"ok": False, "name": "", "desc": "", "files": {},
                "msg": "AI 未开启：请先到「设置 → AI」开启 AI 助手并配置"
                       "接口地址与密钥，再回来生成",
                "raw": "", "raw_path": ""}
    user = build_user(desc, port, inst)
    log("正在调用 AI 生成工具台代码…")
    try:
        from app import ai_models
        prof = ai_models.detect(str(st.get("ai_model") or ""),
                                str(st.get("ai_base_url") or ""))
        think = ai_models.effective_think(prof, str(st.get("ai_think") or ""))
        extra, _tip = ai_models.thinking_params(prof, think)
        raw = ai_assist._post_chat(
            st["ai_base_url"], st["ai_api_key"],
            str(st.get("ai_model") or "deepseek-chat"),
            build_system_prompt(), user,
            timeout=_ASK_TIMEOUT, max_tokens=_ASK_MAX_TOKENS, extra=extra)
    except Exception as e:              # noqa: BLE001 - 人话化后交回 UI
        try:
            why = ai_assist.describe_error(e, one_line=True)
        except Exception:               # noqa: BLE001
            why = str(e)
        return {"ok": False, "name": "", "desc": "", "files": {},
                "msg": "AI 请求失败：%s" % why, "raw": "", "raw_path": ""}
    raw = str(raw or "")
    if not raw.strip():
        return {"ok": False, "name": "", "desc": "", "files": {},
                "msg": "AI 返回为空，请重试", "raw": "", "raw_path": ""}
    try:
        data = parse_files(raw)
    except GenParseError as e:
        path = _archive_raw(raw)
        return {"ok": False, "name": "", "desc": "", "files": {},
                "msg": str(e), "raw": raw, "raw_path": path}
    log("AI 输出解析成功，开始结构校验…")
    return {"ok": True, "name": data.get("name", ""),
            "desc": data.get("desc", ""), "files": data.get("files", {}),
            "msg": "", "raw": raw, "raw_path": ""}


def _try_json(text: str):
    """json.loads → dict 或 None"""
    try:
        data = json.loads(text)
    except Exception:                   # noqa: BLE001
        return None
    return data if isinstance(data, dict) else None


def _strip_fence(text: str) -> str:
    """去掉 markdown 围栏（容忍围栏前后有杂字）"""
    t = (text or "").strip()
    m = re.match(r"^```[A-Za-z0-9_+-]*[ \t]*\r?\n(.*)\r?\n?```$", t, re.S)
    if m:
        return m.group(1).strip()
    m = re.search(r"```[A-Za-z0-9_+-]*[ \t]*\r?\n(.*?)```", t, re.S)
    if m:
        return m.group(1).strip()
    return t


def _result_from(data: dict, files: dict) -> "dict | None":
    """组装 parse 结果；files 为空 → None（继续下一级）"""
    f = {k: v for k, v in (files or {}).items()
         if k in _FILE_KEYS and isinstance(v, str) and v.strip()}
    if not f:
        return None
    data = data if isinstance(data, dict) else {}
    return {"name": str(data.get("name") or "").strip(),
            "desc": str(data.get("desc") or "").strip(),
            "files": f}


def _grab_str(text: str, key: str) -> str:
    """正则抓 "key": "…"（JSON 转义还原）；抓不到返回空串"""
    m = re.search(r'"%s"\s*:\s*("(?:[^"\\]|\\.)*")' % re.escape(key), text)
    if not m:
        return ""
    try:
        v = json.loads(m.group(1))
    except Exception:                   # noqa: BLE001
        return ""
    return v if isinstance(v, str) else ""


_FENCE_RE = re.compile(r"```[ \t]*([A-Za-z0-9_+-]*)[ \t]*\r?\n(.*?)```", re.S)


def _extract_fenced_files(text: str) -> dict:
    """④ 逐文件 ``` 围栏提取：按 info 标签/内容嗅探归位三个文件"""
    files = {}
    for info, body in _FENCE_RE.findall(text or ""):
        body = body.strip("\n")
        if not body.strip():
            continue
        info = (info or "").lower()
        low = body.lstrip().lower()
        cand = ""
        if "html" in info or low.startswith(("<!doctype", "<html")):
            cand = "web/index.html"
        elif "python" in info or info == "py" or info.endswith("py"):
            cand = "app.py"
        elif "json" in info:
            cand = "config.json"
        elif low.startswith("{") and '"port"' in body:
            cand = "config.json"
        elif "/api/" in body or "def " in body or "import " in body:
            cand = "app.py"
        if cand and cand not in files:
            files[cand] = body
    return files


def parse_files(raw: str) -> dict:
    """五级解析容错（手册 §6.2 / 设计 §4.5.4）→ {name, desc, files}

      ① 去 markdown 围栏 json.loads；
      ② 截取首个 `{`…末个 `}` 再 loads；
      ③ 正则提字段（name/desc/三个文件，容忍尾逗号等小毛病）；
      ④ 逐文件 ``` 围栏提取；
      ⑤ 全失败 → 抛 GenParseError（调用方负责 raw 留档）。
    """
    text = str(raw or "").strip()
    if not text:
        raise GenParseError("AI 返回为空，无法解析")
    # ---- ① 去围栏 loads ----
    data = _try_json(_strip_fence(text))
    if data is not None:
        res = _result_from(data, data.get("files"))
        if res:
            return res
    # ---- ② 首个 { … 末个 } ----
    i, j = text.find("{"), text.rfind("}")
    if i >= 0 and j > i:
        data = _try_json(text[i:j + 1])
        if data is not None:
            res = _result_from(data, data.get("files"))
            if res:
                return res
    # ---- ③ 正则提字段 ----
    files = {k: _grab_str(text, k) for k in _FILE_KEYS}
    res = _result_from({}, files)
    if res:
        res["name"] = _grab_str(text, "name")
        res["desc"] = _grab_str(text, "desc")
        return res
    # ---- ④ 逐文件围栏 ----
    res = _result_from({}, _extract_fenced_files(text))
    if res:
        return res
    # ---- ⑤ 报错（调用方留档 raw） ----
    raise GenParseError("AI 输出无法解析为工具台代码"
                        "（可能被截断或格式不对），请重试")


# ============================ staging 五道校验 ============================

def _rmtree(path: str) -> None:
    try:
        if path and os.path.isdir(path):
            import shutil
            shutil.rmtree(path, ignore_errors=True)
    except Exception:                   # noqa: BLE001
        pass


def stage_and_validate(files: dict) -> "tuple":
    """staging 写齐三件套 → 五道结构校验（设计 §4.5.4 决策③）。

    返回 (staging_dir, warnings)；任一 fatal → rmtree(staging) 后抛
    GenValidationError（.problems 为结构化错误列表），零残留。
    """
    files = files if isinstance(files, dict) else {}
    staging = os.path.join(reg.root(), ".staging",
                           "gen_" + uuid.uuid4().hex[:8])
    try:
        os.makedirs(os.path.join(staging, "web"), exist_ok=True)
        for rel in _FILE_KEYS:
            p = os.path.join(staging, *rel.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write(str(files.get(rel) or ""))
        ok, problems = reg.validate_generated(files)
        if not ok:
            raise GenValidationError(problems)
        return staging, list(problems)      # ok 时 problems = warnings
    except BaseException:
        _rmtree(staging)                    # fatal/意外 → 回滚零残留
        raise


def _archive_raw(raw: str) -> str:
    """raw 留档 .gen_logs/<ts>_<rand>.txt（失败排查 + 「查看原始输出」）"""
    if not raw:
        return ""
    try:
        d = os.path.join(reg.root(), ".gen_logs")
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, "%s_%s.txt"
                         % (time.strftime("%Y%m%d_%H%M%S"),
                            uuid.uuid4().hex[:4]))
        with open(p, "w", encoding="utf-8") as f:
            f.write(raw)
        return p
    except Exception:                   # noqa: BLE001 - 留档失败不掩盖主错
        return ""


def _pick_port() -> int:
    """生成台候选端口：8770..8790，跳过注册表已占与实际监听"""
    try:
        used = {int(b.get("port") or 0) for b in reg.load()}
    except Exception:                   # noqa: BLE001
        used = set()
    for p in _PORT_RANGE:
        if p in used:
            continue
        try:
            if not _proc.port_in_use(p):
                return p
        except Exception:               # noqa: BLE001
            return p
    return 8770                         # 全占兜底（启动时还会顺延）


# ============================ 一站式 generate ============================

def generate(settings: dict, desc: str, inst: "dict | None" = None,
             log=print) -> dict:
    """一站式：AI 检查 → ask → staging 校验 → 原子改名 → 入册。

    返回 {ok, msg, bench, warnings, raw_path, problems}：
      · ok=False 时 msg 为人话原因；raw_path 非空 → 原始输出已留档；
      · 全流程任何失败都不留目录/注册项（staging 删除、已移入的目录反删）。
    """
    desc = str(desc or "").strip()
    if not ai_assist.enabled(settings or {}):
        return {"ok": False, "msg": "AI 未开启：请先到「设置 → AI」开启 "
                                    "AI 助手并配置接口，再回来生成",
                "bench": {}, "warnings": [], "raw_path": "", "problems": []}
    if not desc:
        return {"ok": False, "msg": "请先填写一句话描述",
                "bench": {}, "warnings": [], "raw_path": "", "problems": []}
    port = _pick_port()
    asked = ask(settings, desc, port, log=log, inst=inst)
    if not asked["ok"]:
        return {"ok": False, "msg": asked["msg"], "bench": {},
                "warnings": [], "raw_path": asked.get("raw_path", ""),
                "problems": []}

    # ---- staging 五道校验（fatal → 回滚 + raw 留档） ----
    try:
        staging, warnings = stage_and_validate(asked["files"])
    except GenValidationError as e:
        raw_path = asked.get("raw_path") or _archive_raw(asked.get("raw", ""))
        return {"ok": False,
                "msg": "结构校验未通过：\n" + "\n".join(e.problems),
                "bench": {}, "warnings": [], "raw_path": raw_path,
                "problems": e.problems}
    except Exception as e:              # noqa: BLE001
        raw_path = asked.get("raw_path") or _archive_raw(asked.get("raw", ""))
        return {"ok": False, "msg": "写入暂存目录失败：%s" % e,
                "bench": {}, "warnings": [], "raw_path": raw_path,
                "problems": []}

    # ---- 原子改名 + 入册（入册失败反删目录，保证两处一致） ----
    bid = "tb_" + uuid.uuid4().hex[:8]
    dest = os.path.join(reg.root(), bid)
    try:
        os.replace(staging, dest)
    except Exception as e:              # noqa: BLE001
        _rmtree(staging)
        return {"ok": False, "msg": "落盘失败：%s" % e, "bench": {},
                "warnings": [], "raw_path": "", "problems": []}
    bench = {"id": bid,
             "name": str(asked.get("name") or "").strip() or bid,
             "desc": str(asked.get("desc") or "").strip(),
             "dir": bid, "source": "generated", "port": int(port),
             "depends_inst": str((inst or {}).get("id") or ""),
             "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
             "pid": 0, "status": "stopped"}
    try:
        reg.add(bench)
    except Exception as e:              # noqa: BLE001 - 反删目录回滚
        _rmtree(dest)
        return {"ok": False, "msg": "入册失败：%s" % e, "bench": {},
                "warnings": [], "raw_path": "", "problems": []}
    log("生成完成：「%s」已入册" % bench["name"])
    saved = reg.get(bid) or bench
    return {"ok": True, "msg": "生成成功：「%s」已入册" % bench["name"],
            "bench": saved, "warnings": warnings, "raw_path": "",
            "problems": []}
