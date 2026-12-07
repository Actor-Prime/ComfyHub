# -*- coding: utf-8 -*-
"""环境检测的加速后端识别（2026-12-03 客户反馈「AMD 应该是 ROCm，不是 CUDA」）

背景：客户（AMD Radeon 780M）截图里环境管理页第 4 项写着「PyTorch CUDA」，
显卡驱动项写着红字「非 N 卡，暂用 CPU 模式」，可他机器上装的恰恰是
`torch-2.10.0+rocm7.14.0a...-win_amd64.whl`。

根因：ROCm 版 torch 在 Python 侧把 HIP 伪装成 CUDA ——
`torch.cuda.is_available()` 为真、`get_device_name(0)` 返回 AMD 卡名，
只看 cuda.is_available() 就会把「ROCm 可用（AMD 卡）」写成「CUDA 可用（AMD 卡）」。
唯一可信的判据是 `torch.version.hip`（ROCm 构建才有，CUDA 构建是 None）。

改法：
  · 新增 app/env_probe.py（纯逻辑，零 Qt）：后端判定 + 标题/描述/结果文案
  · DetectWorker：probe 加 `torch.version.hip`，单行 `|` 拼接（防空行错位），
    多发 sig_backend 让页面把第 4 项标题改成「PyTorch ROCm」
  · 显卡驱动项：AMD 不再写「非 N 卡」，改按 rocm_plan 说 ROCm 现状
    （官方支持 / 家族内核兼容需实测 / 该架构不支持）
  · 修复窗口标题：AMD → 「正在修复：PyTorch ROCm」
  · ai_env 的 torch 摘要也读 version.py 的 hip=（原来 AMD 显示 CPU 版）

用法：
  APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen \
    .venv_build/Scripts/python.exe tests/test_env_backend.py
"""
import os
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TMP = tempfile.mkdtemp()
os.environ["APPDATA"] = _TMP

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name}" + (f"  ← {detail}" if detail else ""))


def section(t):
    print(f"\n[{t}]")


from app import env_probe as ep          # noqa: E402


# ---------------- [1] 后端判定 ----------------
section("1 后端判定（hip 优先）")
check("1a ROCm 版 → rocm", ep.accel_backend("7.14.0a20260611", "") == ep.ROCM)
check("1b CUDA 版 → cuda", ep.accel_backend("", "13.0") == ep.CUDA)
check("1c CPU 版 → cpu", ep.accel_backend("", "") == ep.CPU)
check("1d 两者都有（异常）按 ROCm", ep.accel_backend("7.14", "13.0") == ep.ROCM)
check("1e 空白串不算版本", ep.accel_backend("   ", "  ") == ep.CPU)
check("1f None 安全", ep.accel_backend(None, None) == ep.CPU)


# ---------------- [2] 厂商 → 默认后端 ----------------
section("2 厂商默认后端")
check("2a nvidia → cuda", ep.backend_of_vendor("nvidia") == ep.CUDA)
check("2b amd → rocm", ep.backend_of_vendor("amd") == ep.ROCM)
check("2c intel → cpu", ep.backend_of_vendor("intel") == ep.CPU)
check("2d none → cpu", ep.backend_of_vendor("none") == ep.CPU)
check("2e 大小写/None 安全", ep.backend_of_vendor(None) == ep.CPU
      and ep.backend_of_vendor("AMD") == ep.ROCM)


# ---------------- [3] 标题 / 描述 ----------------
section("3 检测项标题与说明")
check("3a ROCm 标题", ep.accel_title(ep.ROCM) == "PyTorch ROCm")
check("3b CUDA 标题", ep.accel_title(ep.CUDA) == "PyTorch CUDA")
check("3c CPU 标题不含 CUDA", "CUDA" not in ep.accel_title(ep.CPU)
      and "ROCm" not in ep.accel_title(ep.CPU))
check("3d ROCm 说明提到 HIP", "ROCm" in ep.accel_desc(ep.ROCM)
      and "CUDA" not in ep.accel_desc(ep.ROCM))
check("3e AMD 驱动说明不提 CUDA 上限", "CUDA" not in ep.driver_desc("amd")
      and "ROCm" in ep.driver_desc("amd"))
check("3f N 卡驱动说明保留 CUDA", "CUDA" in ep.driver_desc("nvidia"))


# ---------------- [4] 检测结果文案 ----------------
section("4 检测结果文案")
r = ep.accel_result("2.10.0+rocm7.14.0a20260611", "7.14.0a20260611", "",
                    "AMD Radeon 780M Graphics", True, "amd")
check("4a ROCm 可用", r == "ROCm 7.14.0a20260611 可用（AMD Radeon 780M Graphics）", r)
check("4b ROCm 文案里没有 CUDA", "CUDA" not in r, r)
r = ep.accel_result("2.10.0+rocm7.14", "7.14.0", "", "", False, "amd")
check("4c ROCm 装了但不可用", "ROCm" in r and "不可用" in r, r)
r = ep.accel_result("2.9.1+cu130", "", "13.0", "RTX 4090", True, "nvidia")
check("4d CUDA 可用", r == "CUDA 13.0 可用（RTX 4090）", r)
r = ep.accel_result("2.15.0+cpu", "", "", "", False, "amd")
check("4e CPU 版 + AMD 卡要指向 ROCm", "CPU 版" in r and "ROCm" in r, r)
r = ep.accel_result("2.15.0+cpu", "", "", "", False, "nvidia")
check("4f CPU 版 + N 卡不提 ROCm", "ROCm" not in r and "CPU 版" in r, r)
check("4g 版本号缺失不抛异常", isinstance(ep.accel_result("", "", "", "", False), str))
check("4h accel_ok 只认 GPU 可用", ep.accel_ok(True) and not ep.accel_ok(False))


# ---------------- [5] 显卡驱动状态 ----------------
section("5 显卡驱动状态")


def gpu(vendor, arch="", rocm_ok=False, driver=0, name="", vram=0, tv="cpu"):
    return SimpleNamespace(vendor=vendor, arch=arch, rocm_ok=rocm_ok, driver=driver,
                           name=name, vram_mb=vram, torch_variant=tv)


t, ok = ep.driver_status(gpu("nvidia", driver=580, tv="cu130", name="RTX 4090"))
check("5a N 卡驱动足够新 → 绿", ok and "cu130" in t, t)
t, ok = ep.driver_status(gpu("nvidia", driver=520, tv="cu126"))
check("5b N 卡驱动过旧 → 红", not ok and "520" in t, t)
t, ok = ep.driver_status(gpu("amd", arch="gfx1100", rocm_ok=True))
check("5c AMD 官方支持 → 绿且写 ROCm", ok and "官方支持" in t and "ROCm" in t, t)
t, ok = ep.driver_status(gpu("amd", arch="gfx1103", rocm_ok=False))
# 2026-12-08：780M 改用官方 device-gfx1103 原生包，不再是 gfx1100 家族冒充
check("5d 780M 原生 device 包 → 绿且说明需实测",
      ok and "ROCm" in t and "gfx1103" in t and "实测" in t, t)
check("5e 不再出现「非 N 卡」", "非 N 卡" not in t, t)
t, ok = ep.driver_status(gpu("amd", arch="gfx1030", rocm_ok=False))
check("5f RDNA2 → 红，如实说不支持", (not ok) and "不支持" in t and "ROCm" in t, t)
t, ok = ep.driver_status(gpu("amd", arch="", rocm_ok=False))
check("5g AMD 认不出架构 → 红，不承诺 ROCm", not ok and "未识别" in t, t)
t, ok = ep.driver_status(gpu("intel"))
check("5h Intel → 红，提 DML", not ok and "DirectML" in t, t)
t, ok = ep.driver_status(None)
check("5i 无卡对象安全", not ok and isinstance(t, str) and t, t)


# ---------------- [6] 真实 780M 链路（bootstrap 的 gfx 表） ----------------
section("6 780M 全链路")
from app.bootstrap import GpuInfo, amd_arch_of, rocm_plan   # noqa: E402
arch, official = amd_arch_of("AMD Radeon 780M Graphics")
check("6a 780M 认成 gfx1103", arch == "gfx1103", arch)
check("6b 不在 Windows 官方列表", official is False)
g = GpuInfo(vendor="amd", name="AMD Radeon 780M Graphics", vram_mb=512,
            arch=arch, rocm_ok=official, is_igpu=True)
plan = rocm_plan(g)
check("6c 有原生 device 方案", bool(plan) and plan.get("arch") == "gfx1103", plan)
t, ok = ep.driver_status(g)
check("6d 驱动项给绿 + ROCm 可试", ok and "ROCm" in t, t)
check("6e 后端预置为 rocm", ep.backend_of_vendor(g.vendor) == ep.ROCM)
check("6f 标题为 PyTorch ROCm", ep.accel_title(ep.ROCM) == "PyTorch ROCm")
t, _ = ep.driver_status(GpuInfo(vendor="amd", name="AMD Radeon RX 7900 XTX",
                               vram_mb=24576, arch="gfx1100", rocm_ok=True))
check("6g 7900XTX 官方支持", "官方支持" in t, t)


# ---------------- [7] 修复窗口标题 ----------------
section("7 修复窗口标题")
check("7a 第 4 项 AMD → PyTorch ROCm", ep.fix_title(3, ep.ROCM) == "PyTorch ROCm")
check("7b 第 4 项 N 卡 → PyTorch CUDA", ep.fix_title(3, ep.CUDA) == "PyTorch CUDA")
check("7c GIT 不受后端影响", ep.fix_title(0, ep.ROCM) == "GIT")
check("7d 未知索引兜底「环境」", ep.fix_title(9, ep.ROCM) == "环境")
check("7e 现代码不写死 CUDA", "CUDA" not in ep.fix_title(3, ep.ROCM))


# ---------------- [8] DetectWorker 解析（`|` 不错位） ----------------
section("8 检测线程解析")
from PySide6.QtWidgets import QApplication                  # noqa: E402
import app.bootstrap as bs                                  # noqa: E402
from app.ui.pages import env_page as epg                    # noqa: E402

app = QApplication.instance() or QApplication([])
_orig_detect, _orig_sub = bs.detect_gpu, epg.sub_run


class FakeR:
    returncode = 0
    stderr = ""

    def __init__(self, out):
        self.stdout = out


def run_worker(stdout_of_probe, gpu_obj):
    """同步跑一遍 DetectWorker.run()，返回 (items, backend)"""
    items, backend = {}, []
    epg.sub_run = lambda *a, **k: FakeR(stdout_of_probe)
    bs.detect_gpu = lambda: gpu_obj
    try:
        w = epg.DetectWorker({"python_path": sys.executable})
        w.sig_item.connect(lambda i, t, ok: items.__setitem__(i, (t, ok)))
        w.sig_backend.connect(backend.append)
        w.run()
    finally:
        epg.sub_run, bs.detect_gpu = _orig_sub, _orig_detect
    return items, backend


amd = gpu("amd", arch="gfx1103", rocm_ok=False, name="AMD Radeon 780M Graphics")
items, backend = run_worker(
    "2.10.0+rocm7.14.0a20260611|7.14.0a20260611||1|AMD Radeon 780M Graphics\n", amd)
check("8a 版本行解析正确", items.get(2, ("", 0))[0] == "2.10.0+rocm7.14.0a20260611",
      str(items.get(2)))
check("8b 后端判成 rocm", backend == [ep.ROCM], str(backend))
txt = items.get(3, ("", 0))[0]
check("8c 加速项写 ROCm 不写 CUDA", txt.startswith("ROCm ") and "CUDA" not in txt, txt)
check("8d 加速项含显卡名", "AMD Radeon 780M Graphics" in txt, txt)
check("8e 加速项算通过", items.get(3, ("", 0))[1] is True)
check("8f 显卡型号正确", items.get(4, ("", 0))[0] == "AMD Radeon 780M Graphics",
      str(items.get(4)))
check("8g 驱动项不再说「非 N 卡」", "非 N 卡" not in items.get(5, ("", 0))[0],
      str(items.get(5)))

# CUDA 机器：不能因为“曾经是 AMD”就写 ROCm
items, backend = run_worker("2.9.1+cu130||13.0|1|NVIDIA GeForce RTX 4090\n",
                            gpu("nvidia", driver=580, tv="cu130", name="RTX 4090"))
check("8h N 卡后端 cuda", backend == [ep.CUDA], str(backend))
check("8i N 卡文案写 CUDA", items.get(3, ("", 0))[0].startswith("CUDA 13.0"), str(items.get(3)))

# CPU 版 torch + AMD 卡：要说清楚「是 CPU 版 + 可装 ROCm」
items, backend = run_worker("2.15.0+cpu|||0|\n", amd)
check("8j CPU 版 AMD 后端 cpu", backend == [ep.CPU], str(backend))
check("8k CPU 版 AMD 提示可装 ROCm",
      "CPU 版" in items.get(3, ("", 0))[0] and "ROCm" in items.get(3, ("", 0))[0],
      str(items.get(3)))
check("8l CPU 版不算通过（要点修复）", items.get(3, ("", 1))[1] is False)

# 空输出（python 不可用）→ 未安装，不崩
items, backend = run_worker("", amd)
check("8m 空输出不崩且判未安装", items.get(2, ("", 0))[0] == "未安装", str(items.get(2)))
check("8n 空输出仍按厂商给默认后端", backend == [ep.ROCM], str(backend))


# ---------------- [9] 页面标题动态改名 ----------------
section("9 环境页标题")
from app.ui.pages.env_page import EnvPage                   # noqa: E402


class FakeMain:
    procs = None

    def current_inst(self):
        return None


page = EnvPage(None, FakeMain())
check("9a 构建后 7 张卡", len(page.row_titles) == 7 and len(page.row_descs) == 7,
      f"{len(page.row_titles)}")
check("9b 默认标题不含 CUDA（未知机型）", "CUDA" not in page.row_titles[3].text(),
      page.row_titles[3].text())
page._apply_backend(ep.ROCM)
check("9c AMD → PyTorch ROCm", page.row_titles[3].text() == "PyTorch ROCm",
      page.row_titles[3].text())
check("9d 说明同步换成 ROCm", "ROCm" in page.row_descs[3].text(), page.row_descs[3].text())
check("9e 后端记下来给修复窗口用", page._backend == ep.ROCM, page._backend)
page._apply_backend(ep.CUDA)
check("9f 切回 N 卡 → PyTorch CUDA", page.row_titles[3].text() == "PyTorch CUDA",
      page.row_titles[3].text())

# _preset_titles 用真实 detect_gpu（这里打桩成 780M），进页面就该显示 ROCm
bs.detect_gpu = lambda: gpu("amd", arch="gfx1103", rocm_ok=False,
                            name="AMD Radeon 780M Graphics")
try:
    page._preset_titles()
finally:
    bs.detect_gpu = _orig_detect
check("9g 预置标题为 ROCm", page.row_titles[3].text() == "PyTorch ROCm",
      page.row_titles[3].text())
check("9h 预置驱动说明按 AMD 口径", "ROCm" in page.row_descs[5].text(),
      page.row_descs[5].text())
check("9i 预置后驱动说明不提 CUDA 上限", "CUDA 上限" not in page.row_descs[5].text(),
      page.row_descs[5].text())

# 第 4 项之外的标题不许被改（修复按钮绑的是索引）
check("9j 其它项标题不动", page.row_titles[0].text() == "GIT"
      and page.row_titles[2].text() == "PyTorch", page.row_titles[0].text())
check("9k 修复类型仍在索引 3", page._fix_kinds[3] == "torch", str(page._fix_kinds))


# ---------------- [10] ai_env 的 torch 摘要读 hip ----------------
section("10 ai_env torch 摘要")
from app import ai_env                                      # noqa: E402

tmp = tempfile.mkdtemp()
py_dir = os.path.join(tmp, "python.exe")
open(py_dir, "wb").close()
sp = os.path.join(tmp, "Lib", "site-packages", "torch")
os.makedirs(sp)
with open(os.path.join(sp, "version.py"), "w", encoding="utf-8") as f:
    f.write("__version__ = '2.10.0+rocm7.14.0a20260611'\ncuda = None\nhip = '7.14.0a20260611'\n")
txt = ai_env._torch_text(py_dir)
check("10a ROCm 版不再显示 CPU 版", "ROCm" in txt and "CPU" not in txt, txt)
with open(os.path.join(sp, "version.py"), "w", encoding="utf-8") as f:
    f.write("__version__ = '2.9.1+cu130'\ncuda = '13.0'\nhip = None\n")
txt = ai_env._torch_text(py_dir)
check("10b CUDA 版照旧", "CUDA 13.0" in txt and "ROCm" not in txt, txt)
with open(os.path.join(sp, "version.py"), "w", encoding="utf-8") as f:
    f.write("__version__ = '2.15.0+cpu'\ncuda = None\nhip = None\n")
txt = ai_env._torch_text(py_dir)
check("10c CPU 版照旧", "CPU 版" in txt and "ROCm" not in txt, txt)


# ---------------- [11] 英文词表逐字命中 ----------------
section("11 英文词表")
from app import i18n                                        # noqa: E402
from app.i18n import T                                      # noqa: E402

i18n.set_lang("en")
try:
    check("11a ROCm 标题英文不空白", T(ep.accel_title(ep.ROCM)) == "PyTorch ROCm",
          T(ep.accel_title(ep.ROCM)))
    check("11b ROCm 说明英文已翻译",
          T(ep.accel_desc(ep.ROCM)) == "Checks whether ROCm (HIP) GPU acceleration is available",
          T(ep.accel_desc(ep.ROCM)))
    check("11c AMD 驱动说明英文已翻译",
          "ROCm" in T(ep.driver_desc("amd"))
          and T(ep.driver_desc("amd")) != ep.driver_desc("amd"),
          T(ep.driver_desc("amd")))
    check("11d 通用标题英文已翻译",
          T(ep.accel_title(ep.CPU)) == "PyTorch acceleration", T(ep.accel_title(ep.CPU)))
finally:
    i18n.set_lang("zh")


print(f"\n结果：PASS {PASS} / FAIL {FAIL}")
sys.exit(1 if FAIL else 0)
