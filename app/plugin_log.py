# -*- coding: utf-8 -*-
"""从 ComfyUI 启动日志里找「插件加载失败，缺哪个模块」（2026-11-14）

为什么要有：插件缺依赖时 ComfyUI 只在启动日志里打几行，用户在界面里
完全看不到 —— 症状表现为「节点不见了」「一提交工作流就 HTTP 400
Exception when validating node: '78:70'」，没人会把这两件事联系起来。
2026-11-14 的现场就是这样：XB_ToolBox 缺 cv2 → 子图里 XB 节点没注册 →
整个 prompt 校验失败，排查耗时很久。

真实日志四种形态（抓自 aki 整合包，带时间戳前缀）：
    Cannot import F:\\...\\custom_nodes\\ComfyUI-GGUF module for custom nodes:
        No module named 'gguf'
    Error loading F:\\...\\custom_nodes\\ComfyUI-RMBG\\py\\AILab_Segment.py:
        No module named 'segment_anything'
       0.6 seconds (IMPORT FAILED): F:\\...\\custom_nodes\\ComfyUI-LTXVideo
    🚨 [XB-BOX] FATAL ERROR: XB_ToolBox Loading Failed!
    ❌ Error Detail: No module named 'cv2'          ← 插件自己 catch 后打印，
                                                       IMPORT FAILED 里看不到它
必须排除的噪声（插件做可选后端探测时会打）：
    Found comfy_kitchen backend ascend: {... 'No module named torch_npu' ...}
    No OpenGL_accelerate module loaded: No module named 'OpenGL_accelerate'

所以判定规则是「按事件归因」而不是「见 No module named 就当缺包」：
只有落在失败行（Cannot import / Error loading / IMPORT FAILED / FATAL ERROR）
上、或能双向就近归属到某个 custom_nodes 目录的模块缺失才算数。
"""
import re

# ComfyUI 的启动输出带 ANSI 颜色码（`\x1b[1m\x1b[33m[WARNING]\x1b[0m ...`），
# 不剥掉的话 `^\s*\[WARNING\]` 这类锚点全都对不上 —— 2026-12-03 的误报就是
# 这么来的：`_self_name` 认不出「WanVideoWrapper WARNING:」，只能靠就近归属，
# 于是 onnx 被算到了后面刚启动的 comfyui_controlnet_aux 头上。
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

_CANNOT = re.compile(r"Cannot import\s+(.+?)\s+module for custom nodes", re.I)
_IMPORT_FAILED = re.compile(r"(?:\(IMPORT FAILED\)|IMPORT FAILED:)", re.I)
_NO_MODULE = re.compile(r"No module named\s+['\"]?([A-Za-z0-9_.\-]+)['\"]?")
# 目录名的字符集要排掉右方括号/逗号/冒号等：插件启动时打的是
#   `<插件] | INFO -> Using ort providers: ['CUDAExecutionProvider', ...]>`
# 旧正则 `[^\\/\s\"']+` 会把 `comfyui_controlnet_aux]` 连方括号一起当目录名。
_CUSTOM_NODES = re.compile(
    r"custom_nodes[\\/]+([^\\/\s\"'\[\](),;:#]+)", re.I)
# 「文件不存在」型失败（2026-11-22）：目录在、但 __init__.py 没有 →
# 不是缺包，是插件目录装坏了，补依赖永远修不好，必须分开判。
_MISSING_FILE = re.compile(r"No such file or directory:\s*['\"]([^'\"]+)['\"]", re.I)
# 失败事件关键词（有它才说明这一行/这一块真的出事了）
_FAIL_WORD = re.compile(r"Cannot import|Error loading|IMPORT FAILED|"
                        r"FATAL ERROR|Loading Failed|加载失败|ImportError", re.I)
# 明确的可选组件探测（看到就整行跳过）
# 2026-11-22 补中文形态：XB-llama 打的是
#   「[XB-llama] llama-cpp-python 未安装（本地模型不可用，其余节点正常）：No module named 'llama_cpp'」
# 插件自己都把「其余节点正常」写出来了，旧正则只认英文，于是这句被算成
# 「minimax-h3 缺 llama_cpp」，横幅还把两件事缝成一条错误诊断。
_NOISE = re.compile(r"comfy_kitchen backend|module loaded:|"
                    r"is not installed:|optional|will be skipped|skipping|"
                    r"falling back|using fallback|"
                    r"本地模型不可用|其余节点正常|不影响其余|"
                    r"可选(?:依赖|组件|后端|功能)", re.I)

_NEAR_BACK = 2       # 往回最多找多少行（2026-11-22：30 → 2，见 _nearby_plugin）
_NEAR_FWD = 8        # 往后最多找多少行
# 「Import times」汇总段的行（`0.0 seconds: <path>`）：相邻但有插件名，
# 往里找会把 traceback 错绑到相邻插件上，所以向后查找要跳过它们
_SECONDS = re.compile(r"\bseconds?\b\s*[:(]", re.I)

# --------------------------------------------------------------- 软失败（2026-12-03）
# 客户现场：横幅报「2 个插件加载失败（ComfyUI-KJNodes、comfyui_controlnet_aux），
# 缺 onnx、sageattention、triton · 可一键补装」，实际两个插件都**加载成功**：
#   [WARNING] KJNodes: PatchTritonVAE node could not be imported.
#             PatchTritonVAE will be unavailable.          ← 插件自己 try/except
#   [WARNING] Warning: Could not load sageattention: No module named 'sageattention'
#   [WARNING] WanVideoWrapper WARNING: FantasyPortrait nodes not available:
#             No module named 'onnx'
# 三句都是「某个节点/可选加速后端没启用」，其余节点照常注册；而且这三个包
# 根本不在插件 requirements.txt 里，推「一键补装」等于给一个点了没用的按钮。
# 所以「整插件挂了」和「插件活着但有节点没启用」必须分开：后者只进 partial，
# 不上横幅、不推补装（横幅里出现补装按钮，用户就会去点，然后什么都没发生）。
_SOFT = re.compile(r"could not be imported|will be unavailable|"
                   r"nodes? (?:is |are )?not available|will not be available|"
                   r"could not load [A-Za-z0-9_.\-]+", re.I)
# 真失败锚点：命中就说明是整插件挂了，软判定让位（先判硬，再判软）
_HARD = re.compile(r"Cannot import|Error loading|IMPORT FAILED|"
                   r"FATAL ERROR|Loading Failed|加载失败", re.I)
# 软声明的后续块长什么样：Traceback / File "..." / 缩进代码行 / 异常行
_TB = re.compile(r"^\s*(?:Traceback \(most recent call last\)|File \"|"
                 r"The above exception|During handling|"
                 r"[\w.]*(?:Error|Exception)\b|No module named|[\^~]{3,})", re.I)
# 新事件行（[INFO]/[WARNING] 级别标签或 Import times 汇总行）＝ 软块到此为止
_EVENT = re.compile(r"^\s*\[(?:DEBUG|INFO|WARNING|ERROR|CRITICAL)\]|"
                    r"^\s*\d+\.\d+ seconds?\b", re.I)
# 正常启动信息行：出现在别的插件名下时，说明「就近归属」找过头了
# （controlnet_aux 启动会连打三行 `<路径] | INFO -> Using ...`，
#  于是 WanVideoWrapper 的 onnx 警告被算到它头上）
_OKLINE = re.compile(r"\|\s*INFO\s*->|->\s*Using\b|Loaded \d+ .*nodes|"
                     r"nodes? (?:is |are )?ready|已就绪", re.I)
_SOFT_FWD = 30       # 软声明后面最多吞多少行 traceback
_NAME_HEAD = re.compile(r"^\s*(?:\[(?:WARNING|INFO|ERROR)\]\s*)?"
                        r"([A-Za-z][A-Za-z0-9_.\-]{2,})"
                        r"(?:\s+WARNING)?\s*:")

# 这些扩展名说明「文件真的缺了」而不是「缺包」
_FILE_SUFFIX = (".py", ".pyc", ".dll", ".pyd", ".so", ".json", ".yaml", ".yml")


def plugin_of(text: str) -> str:
    """从一段日志里的路径取出插件目录名（取不到返回空串）"""
    m = _CUSTOM_NODES.search(_ANSI.sub("", text or ""))
    return m.group(1).strip().strip("\"'") if m else ""


def _nearby_plugin(idx: int, at: dict, skip: set, lines=None) -> str:
    """就近找插件归属：先往后（traceback 通常紧跟在后），再往前

    2026-11-22 收紧（原来「往前回扫 30 行、见名字就认」）：
    插件自己 catch 住异常再打一行模块名时，那一行本身可能不含路径，回扫 30 行
    会把它挂到**上一个**插件的失败行上。现场就是 XB-llama 的
    「llama_cpp 未安装」被算到了 minimax-h3 名下，横幅因此说
    「minimax-h3 缺 llama_cpp」——方向全错，一键补装也修不好。

    现在的规矩：
      · 往后：traceback 紧跟失败行，允许跨几行；但碰到汇总行（seconds:）就当边界；
        若目标行自己也是失败行，说明那是另一个事件，不认；
      · 往前：只认紧邻 ≤2 行，且那行本身**不含失败词**（含了就说明它是别人的失败行）；
      · 都不满足 → 返回空串 = 归属不明，比挂错名字强。
    """
    for d in range(1, _NEAR_FWD + 1):
        j = idx + d
        if j in skip:
            break
        if j not in at:
            continue
        if lines is not None and j in at and _FAIL_WORD.search(lines[j] or ""):
            break
        # 正常启动信息（别的插件加载成功的自述）不是归属，撞到就收手
        if lines is not None and _OKLINE.search(lines[j] or ""):
            break
        return at[j]
    for d in range(1, _NEAR_BACK + 1):
        j = idx - d
        if j in skip:
            break
        if j not in at:
            continue
        if lines is not None and _FAIL_WORD.search(lines[j] or ""):
            break          # 那是上一个插件自己的失败行，不是我的归属
        return at[j]
    return ""


def _self_name(text: str) -> str:
    """从日志行里取插件自报的名字（`KJNodes: ...` / `WanVideoWrapper WARNING: ...`）

    只用于软失败：软声明行往往不带路径，而退一步靠「就近」容易串到别的插件，
    插件自己打的 logger 前缀反而更可信（2026-12-03：onnx 被算到 controlnet_aux）。
    """
    m = _NAME_HEAD.match(_strip_ts(_ANSI.sub("", text or "")))
    if not m:
        return ""
    name = m.group(1).strip()
    return "" if name.lower() in ("warning", "error", "info", "traceback") else name


# 控制台里落盘的日志行前面还有 `[22:13:21] [inst_2a9c1a57] ` 这样的前缀，
# 空白行甚至只剩前缀本身。软块判定要能跨过它们（2026-12-03：整段 traceback 被
# 一条「只有时间戳的空行」截断，后半段的 ImportError 又被算成整插件失败）。
_TS_PREFIX = re.compile(r"^(?:\[\d\d:\d\d:\d\d\] ?)?(?:\[inst_[0-9a-f]+\] ?)?", re.I)


def _strip_ts(text: str) -> str:
    return _TS_PREFIX.sub("", text or "")


def _soft_block(i: int, texts) -> tuple:
    """软声明行 i 及其 traceback 块的结束下标（含）

    块内所有行都不参与「插件加载失败」记账 —— 否则 traceback 里那句
    `No module named 'triton'` 仍会被算成 KJNodes 缺 triton，软判定等于没做。
    """
    end = i
    for j in range(i + 1, min(len(texts), i + _SOFT_FWD + 1)):
        ln = _strip_ts(texts[j])
        if not ln.strip():
            continue                      # traceback 中间常夹空行
        if _EVENT.match(ln) or _SECONDS.search(ln):
            break
        if _TB.match(ln) or ln[:1].isspace():
            end = j
            continue
        break
    return end


def analyze(lines) -> dict:
    """扫描日志行 → 插件加载失败汇总

    返回：
      {"count": 插件数, "plugins": [{"name", "mods": [...]}],
       "modules": [去重模块名], "lines": [原始行，最多 8 条],
       "incomplete": [目录不完整的插件名],
       "partial": [{"name", "mods"} 软失败：插件活着、个别节点/后端没启用]}
    count=0 表示没有失败，调用方直接跳过即可；partial 不参与 count，
    也不推「一键补装」。
    """
    texts = [_ANSI.sub("", (t or "")).rstrip("\r\n") for t in (lines or [])]
    rows = list(enumerate(texts))
    # 每一行里出现的 custom_nodes 目录名（一行可能只有路径，没别的信息）
    at, summary = {}, set()
    for i, line in rows:
        name = plugin_of(line)
        if not name:
            continue
        at[i] = name
        if _SECONDS.search(line):
            summary.add(i)

    # ---------- 第一遍：软失败（插件自己 catch 掉、只有节点/后端没启用）----------
    # 先扫出来，把整块行标成「已消费」，第二遍才不会被 traceback 里的模块名
    # 反过来判成「整插件加载失败」。
    soft_used = set()
    partial = {}
    for i, line in rows:
        if not line or _NOISE.search(line):
            continue
        if _HARD.search(line) or not _SOFT.search(line):
            continue
        end = _soft_block(i, texts)
        mods = set()
        for j in range(i, end + 1):
            if _NOISE.search(texts[j]) and j != i:
                continue
            for mm in _NO_MODULE.finditer(texts[j]):
                mods.add(mm.group(1))
        name = at.get(i) or _nearby_plugin(i, at, summary, texts) \
            or _self_name(line)
        partial.setdefault(name, set()).update(mods)
        soft_used.update(range(i, end + 1))

    plugins = {}          # name -> set(mods)；名字为空串表示「归属不明」
    incomplete = set()    # 目录装坏了（缺 __init__.py 之类），不是缺包
    keeps = []
    for i, line in rows:
        if i in soft_used:
            continue
        if not line or _NOISE.search(line):
            continue
        failed = bool(_FAIL_WORD.search(line))
        mod = _NO_MODULE.search(line)
        missing_file = _MISSING_FILE.search(line)
        # 「文件不存在」优先判：目录在但文件没有 → 目录不完整，跟缺包是两回事。
        # 必须同时是失败行（Cannot import / Error loading / IMPORT FAILED）：
        # 插件在导入期找不到模型文件也长这样，那属于「缺模型」不是「目录坏了」，
        # 没有失败词就当普通日志跳过。
        if failed and missing_file and \
                missing_file.group(1).lower().endswith(_FILE_SUFFIX):
            name = at.get(i) or _nearby_plugin(i, at, summary, texts)
            plugins.setdefault(name, set())
            if name:
                incomplete.add(name)
            if len(keeps) < 8:
                keeps.append(line.strip()[:300])
            continue
        if not failed and not mod:
            continue
        name = at.get(i) or _nearby_plugin(i, at, summary, texts)
        if mod and (failed or name):
            # 能归属到某个插件 + 有模块名 → 记账。XB_ToolBox 这种插件自己
            # catch 异常再打印「❌ Error Detail: No module named 'cv2'」的，
            # import 阶段算「成功」，IMPORT FAILED 列表里根本没有它 ——
            # 只能靠就近归属把它捞出来（2026-11-14 现场的真凶就是它）。
            plugins.setdefault(name, set()).add(mod.group(1))
        elif failed and (name or _IMPORT_FAILED.search(line)):
            plugins.setdefault(name, set())      # 只知道失败了，不知道缺什么
        else:
            # 既不是失败行、也没归属：多半是可选依赖探测残留，丢弃
            continue
        if len(keeps) < 8:
            keeps.append(line.strip()[:300])

    # 目录不完整的插件不可能「缺包」——它的 mods 一律不算数，
    # 否则横幅会给一个补装按钮，点了也修不好。
    for nm in incomplete:
        if nm in plugins:
            plugins[nm] = set()

    # 硬失败优先：同一个名字已经算作「插件挂了」，就别再报一次「部分节点」
    for nm in plugins:
        partial.pop(nm, None)

    mods_all = sorted({m for v in plugins.values() for m in v})
    out_plugins = [{"name": k, "mods": sorted(v)}
                   for k, v in sorted(plugins.items(), key=lambda kv: kv[0].lower())]
    out_partial = [{"name": k, "mods": sorted(v)}
                   for k, v in sorted(partial.items(), key=lambda kv: kv[0].lower())]
    # 既没名字也没模块名 = 什么都没有，别让它变成一条空提示
    out_partial = [p for p in out_partial if p["name"] or p["mods"]]
    return {
        "count": len(out_plugins),
        "plugins": out_plugins,
        "modules": mods_all,
        "lines": keeps,
        "incomplete": sorted(incomplete),
        "partial": out_partial,
    }


def has_deps_hint(hit: dict) -> bool:
    """是否明确指向「缺依赖」（有模块名）——只有这种才推荐一键补装

    单纯 IMPORT FAILED 却解析不出模块名，也可能是插件代码跟内核不兼容，
    这时推「补装」会误导用户，所以分开处理。目录不完整（缺 __init__.py）
    已经由 analyze 把 mods 清空，因此这里天然不会推补装。
    """
    return bool((hit or {}).get("modules"))


def signature(hit: dict) -> str:
    """去重指纹：同一实例同一批失败只提示一次"""
    hit = hit or {}
    return "|".join(sorted(p["name"] for p in hit.get("plugins") or [])) \
        + "#" + ",".join(hit.get("modules") or []) \
        + "@" + ",".join(hit.get("incomplete") or [])


def summarize_partial(hit: dict, max_items: int = 3) -> str:
    """软失败的一句话（只进日志/tooltip，不上横幅）

    「2 个插件的部分节点未启用（ComfyUI-KJNodes、WanVideoWrapper），
      缺 onnx、sageattention、triton · 其余节点正常」

    这类缺失（triton / sageattention / onnx）在 ComfyUI 生态里是常态，
    插件自己都打了「will be unavailable」——天天弹横幅只会训练用户无视它。
    """
    hit = hit or {}
    rows = hit.get("partial") or []
    if not rows:
        return ""
    names = [p.get("name") for p in rows if p.get("name")]
    mods = sorted({m for p in rows for m in (p.get("mods") or [])})
    head = ("%d 个插件的部分节点未启用（%s）"
            % (len(names) or len(rows), "、".join(names[:max_items]))
            if names else "有插件部分节点未启用")
    if len(names) > max_items:
        head = head[:-1] + "…）"
    if mods:
        head += "，缺 %s%s" % ("、".join(mods[:max_items]),
                              "…" if len(mods) > max_items else "")
    return head + "　·　其余节点正常，可不处理"


def summarize(hit: dict, max_plugins: int = 3, max_mods: int = 3) -> str:
    """一句话文案，例如：
    「6 个插件加载失败（ComfyUI-GGUF、ComfyUI-Impact-Pack…），缺 cv2、gguf」
    「1 个插件加载失败（minimax-h3）· 插件目录不完整，需重装插件」
    """
    hit = hit or {}
    plugins = [p["name"] for p in hit.get("plugins") or [] if p["name"]]
    mods = hit.get("modules") or []
    broken = [n for n in (hit.get("incomplete") or []) if n]
    if not plugins and not mods:
        return ""
    head = ("%d 个插件加载失败（%s%s）"
            % (len(plugins), "、".join(plugins[:max_plugins]),
               "…" if len(plugins) > max_plugins else "")
            if plugins else "有插件加载失败")
    if mods:
        head += "，缺 %s%s" % ("、".join(mods[:max_mods]),
                              "…" if len(mods) > max_mods else "")
    if broken:
        # 这句必须出现：目录缺 __init__.py 时补依赖是死路，得让用户去重装。
        # 追加句（分号后）是静态整句片段，已单独入 i18n_en EN_DICT（0.8.42）；
        # 动态前半句按惯例不入表。
        head += ("　·　%s 目录不完整（缺 __init__.py），需重装插件；"
                 "若该目录是从 GitHub 克隆的模型仓库而非插件，请直接删除，重装无效"
                 % "、".join(broken[:max_plugins]))
    return head
