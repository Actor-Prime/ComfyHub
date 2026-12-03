# -*- coding: utf-8 -*-
"""插件日志「软失败」回归（2026-12-03 客户误报）

现场：客户截图横幅写「2 个插件加载失败（ComfyUI-KJNodes、comfyui_controlnet_aux），
缺 onnx、sageattention、triton · 多半是插件依赖没装全，可一键补装」，
结果两个插件都**加载成功**：
  · KJNodes 只是 PatchTritonVAE 这个节点 import 失败（插件自己 try/except 后
    打了一句「node could not be imported … will be unavailable」）；
  · onnx / sageattention 是 WanVideoWrapper 的可选节点/加速后端警告，
    被「就近归属」挂到了后面刚启动的 comfyui_controlnet_aux 头上；
  · 三个包都不在插件 requirements.txt 里，点「一键补装」也补不到。

本测试锁死：
1. 真实日志（带 ANSI 色码）→ 不再报「插件加载失败」、不说「缺 xxx 可补装」
2. 插件目录名不再带右方括号（`comfyui_controlnet_aux]`）
3. 真失败（Cannot import / IMPORT FAILED / FATAL ERROR）仍然照报，不因收紧而漏
4. 软块里的 traceback（`No module named 'triton'`）不被反算成整插件失败
5. partial 只在「插件活着」时出现；与硬失败同名时让位
6. summarize_partial 的文案/截断/空值

用法：
  APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen \
    .venv_build/Scripts/python.exe tests/test_plugin_log_soft.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from _qa_exit import clean_exit      # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS  " if cond else "FAIL  ") + name
          + (f"  [{detail}]" if detail and not cond else ""))


from app.plugin_log import (analyze, summarize, summarize_partial,   # noqa: E402
                            has_deps_hint, plugin_of)

W = "\x1b[1m\x1b[33m[WARNING]\x1b[0m "      # ComfyUI 的警告行前缀（带色码）
C = "\x1b[36;20m"                            # 插件启动自述行的青色

# ------------------------------------------------ 1. 客户现场原样日志
REAL = [
    "[INFO] Found comfy_kitchen backend triton: {'available': False, "
    "'disabled': True, 'unavailable_reason': \"ImportError: No module named "
    "'triton'\", 'capabilities': []}",
    W + "KJNodes: PatchTritonVAE node could not be imported. "
        "PatchTritonVAE will be unavailable.",
    "Traceback (most recent call last):",
    '  File "F:\\ComfyUI\\custom_nodes\\ComfyUI-KJNodes\\nodes\\triton_vae.py", '
    "line 11, in <module>",
    "    import triton",
    "ModuleNotFoundError: No module named 'triton'",
    "",
    "The above exception was the direct cause of the following exception:",
    "",
    "Traceback (most recent call last):",
    '  File "F:\\ComfyUI\\custom_nodes\\ComfyUI-KJNodes\\__init__.py", line 394, '
    "in <module>",
    "    from .nodes.triton_vae import PatchTritonVAE",
    '  File "F:\\ComfyUI\\custom_nodes\\ComfyUI-KJNodes\\nodes\\triton_vae.py", '
    "line 14, in <module>",
    '    raise ImportError("PatchTritonVAE requires triton (pip install triton, '
    'or triton-windows)") from e',
    "ImportError: PatchTritonVAE requires triton (pip install triton, "
    "or triton-windows)",
    "[INFO] ### Loading: ComfyUI-Manager (V3.39.2)",
    W + "Warning: Could not load sageattention: No module named 'sageattention'",
    W + "sageattention package is not installed, sageattention will not be available",
    W + "WanVideoWrapper WARNING: FantasyPortrait nodes not available: "
        "No module named 'onnx'",
    C + "[F:\\ComfyUI\\custom_nodes\\comfyui_controlnet_aux] | INFO -> "
        "Using ckpts path: F:\\ComfyUI\\custom_nodes\\comfyui_controlnet_aux\\ckpts",
    C + "[F:\\ComfyUI\\custom_nodes\\comfyui_controlnet_aux] | INFO -> "
        "Using symlinks: False\x1b[0m",
    C + "[F:\\ComfyUI\\custom_nodes\\comfyui_controlnet_aux] | INFO -> "
        "Using ort providers: ['CUDAExecutionProvider', 'CPUExecutionProvider']",
    "DWPose: Onnxruntime with acceleration providers detected",
    "0.2 seconds: F:\\ComfyUI\\custom_nodes\\comfyui_controlnet_aux",
]
hit = analyze(REAL)
check("1a 不报插件加载失败", hit["count"] == 0, hit["plugins"])
check("1b 横幅文案为空（不弹）", summarize(hit) == "", summarize(hit))
check("1c 不推一键补装", not has_deps_hint(hit), hit["modules"])
check("1d 硬失败模块列表为空", hit["modules"] == [], hit["modules"])
check("1e controlnet_aux 不再被牵连",
      "comfyui_controlnet_aux" not in str(hit), hit)

# ------------------------------------------------ 2. 软失败落到 partial
pmap = {p["name"]: p["mods"] for p in hit["partial"]}
check("2a KJNodes 的 triton 进 partial", pmap.get("ComfyUI-KJNodes") == ["triton"],
      hit["partial"])
check("2b WanVideoWrapper 的 onnx 进 partial",
      pmap.get("WanVideoWrapper") == ["onnx"], hit["partial"])
check("2c sageattention 也记下来了",
      any("sageattention" in m for m in pmap.values()), hit["partial"])
check("2d 软失败不算 incomplete", hit["incomplete"] == [], hit["incomplete"])

# ------------------------------------------------ 3. 目录名尾巴
check("3a 目录名不带右方括号",
      plugin_of(REAL[20]) == "comfyui_controlnet_aux", plugin_of(REAL[20]))
check("3b 带 ANSI 的行也能取目录名",
      plugin_of(C + "[X:\\a\\custom_nodes\\P1] | INFO -> x") == "P1",
      plugin_of(C + "[X:\\a\\custom_nodes\\P1] | INFO -> x"))

# ------------------------------------------------ 4. 真失败不能漏
HARD = [
    W + "Cannot import F:\\ComfyUI\\custom_nodes\\ComfyUI-GGUF module for "
        "custom nodes: No module named 'gguf'",
    "[INFO] 0.9 seconds (IMPORT FAILED): F:\\ComfyUI\\custom_nodes\\BrokenOne",
]
h2 = analyze(HARD)
check("4a Cannot import 仍报", "ComfyUI-GGUF" in [p["name"] for p in h2["plugins"]],
      h2["plugins"])
check("4b 缺包仍指出 gguf", "gguf" in h2["modules"], h2["modules"])
check("4c 仍推一键补装", has_deps_hint(h2), h2["modules"])
check("4d IMPORT FAILED 归到 BrokenOne",
      "BrokenOne" in [p["name"] for p in h2["plugins"]], h2["plugins"])

# XB_ToolBox：插件自己 catch 后打 FATAL ERROR + 另一行模块名（0.8.30 现场）
XB = [
    W + "🚨 [XB-BOX] FATAL ERROR: XB_ToolBox Loading Failed!",
    "❌ Error Detail: No module named 'cv2'",
    '  File "F:\\ComfyUI\\custom_nodes\\XB_ToolBox\\__init__.py", line 90, '
    "in <module>",
    "    import cv2",
    "[INFO] 1.0 seconds: F:\\ComfyUI\\custom_nodes\\XB_ToolBox",
]
h3 = analyze(XB)
check("4e XB_ToolBox 仍被捞出来", "XB_ToolBox" in [p["name"] for p in h3["plugins"]],
      h3["plugins"])
check("4f XB_ToolBox 缺 cv2", h3["modules"] == ["cv2"], h3["modules"])

# ------------------------------------------------ 5. 软 + 硬 混合
MIX = REAL + [
    W + "Cannot import F:\\ComfyUI\\custom_nodes\\ComfyUI-GGUF module for "
        "custom nodes: No module named 'gguf'",
]
h4 = analyze(MIX)
check("5a 混合场景只报硬失败", [p["name"] for p in h4["plugins"]] == ["ComfyUI-GGUF"],
      h4["plugins"])
check("5b 硬失败模块只有 gguf", h4["modules"] == ["gguf"], h4["modules"])
check("5c partial 仍在（供 tooltip）", bool(h4["partial"]), h4["partial"])
check("5d 混合场景文案不提 onnx",
      "onnx" not in summarize(h4), summarize(h4))

# 同名既硬又软 → 只留硬失败
SAME = [
    W + "SomePlug: Extra node could not be imported. It will be unavailable.",
    "ModuleNotFoundError: No module named 'triton'",
    W + "Cannot import F:\\ComfyUI\\custom_nodes\\SomePlug module for custom "
        "nodes: No module named 'cv2'",
]
h5 = analyze(SAME)
check("5e 同名软失败让位硬失败",
      [p["name"] for p in h5["partial"]] == [], h5["partial"])

# ------------------------------------------------ 6. summarize_partial
check("6a 无 partial → 空串", summarize_partial({}) == ""
      and summarize_partial(None) == "", repr(summarize_partial({})))
s = summarize_partial(hit)
check("6b 含插件名", "ComfyUI-KJNodes" in s and "WanVideoWrapper" in s, s)
check("6c 含缺的包", "triton" in s and "onnx" in s and "sageattention" in s, s)
check("6d 明确「其余节点正常」", "其余节点正常" in s, s)
check("6e 不说「插件加载失败」", "加载失败" not in s, s)
many = {"partial": [{"name": "P%d" % i, "mods": ["m"]} for i in range(5)]}
check("6f 名字超 max_items 截断", "P0、P1、P2…）" in summarize_partial(many),
      summarize_partial(many))

# ------------------------------------------------ 7. i18n
from app.i18n_en import EN_DICT       # noqa: E402
check("7a EN_DICT 收录尾句", "其余节点正常，可不处理" in EN_DICT)
check("7b 译文非空", bool(EN_DICT.get("其余节点正常，可不处理", "").strip()),
      EN_DICT.get("其余节点正常，可不处理"))

# ------------------------------------------------ 8. 进程层端到端：不弹横幅，但要留痕
from app.proc_manager import ProcManager      # noqa: E402
pm = ProcManager()
got = []
pm.on_plugin_failed = lambda iid, h: got.append((iid, h))
for ln in REAL:
    pm.append_log("i1", ln)
h6 = pm.check_plugin_failures("i1")
check("8a 真实日志不触发横幅回调", got == [], got)
check("8b partial 仍可在返回值里查到", bool(h6.get("partial")), h6.get("partial"))
import io                                   # noqa: E402
from app.paths import data_root             # noqa: E402
try:
    alog = io.open(os.path.join(data_root(), "logs", "app.log"),
                   encoding="utf-8", errors="replace").read()
except OSError:
    alog = ""
check("8c 写进 app.log 供客服排查", "部分节点未启用" in alog, alog[-200:])

# ------------------------------------------------ 9. 控制台落盘格式（行首还带时间戳/实例 id）
# console_YYYYMMDD.log 里每行前面还有 `[22:13:21] [inst_2a9c1a57] `，
# 空白行甚至只剩前缀。软块必须能跨过它们，否则后半段 traceback 又被算成失败。
PFX = "[22:13:21] [inst_2a9c1a57] "
prefixed = []
for ln in REAL:
    prefixed.append(PFX if not ln else PFX + ln)
h7 = analyze(prefixed)
check("9a 带前缀也不报失败", h7["count"] == 0, h7["plugins"])
check("9b 带前缀 partial 仍认得出 KJNodes",
      any(p["name"] == "ComfyUI-KJNodes" and p["mods"] == ["triton"]
          for p in h7["partial"]), h7["partial"])
check("9c 带前缀仍认出自报名 WanVideoWrapper",
      any(p["name"] == "WanVideoWrapper" for p in h7["partial"]), h7["partial"])
check("9d 前缀里不含 controlnet_aux",
      "comfyui_controlnet_aux" not in str(h7), h7)

# ------------------------------------------------ 汇总
bad = [n for n, ok, _ in RESULTS if not ok]
print()
print("test_plugin_log_soft：%d/%d 通过" % (len(RESULTS) - len(bad), len(RESULTS)))
if bad:
    print("FAILED:")
    for n in bad:
        print("  - " + n)
clean_exit(1 if bad else 0)
