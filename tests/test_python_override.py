# -*- coding: utf-8 -*-
"""运行环境展示 + 指定解释器通道回归（0.8.59）

背景（客户诉求）：
  ① 「我装的到底是哪个 Python、哪个 torch」看不到 —— 环境管理页只讲「能跑/不能跑」，
     不讲版本；客户截图问「我这个 torch 是 ROCm 版吗」时只能远程看日志。
  ② 高级用户想换解释器，只能重跑一遍安装向导。

本版只做「只读展示 + 指定解释器」，**不做**一键切换 Python 版本
（换版本等于重建整个环境，回归成本远超收益）。

覆盖：
1. env_probe.torch_meta：便携布局 / venv 布局 / 未装 torch，三种后端（rocm/cuda/cpu）
2. env_probe.python_version：真实解释器起得来、路径无效返回空
3. config：python_exe 默认空、非 str 归一、首尾空白去掉
4. 设置页：三行文案随配置变化、指定/清除写配置、指定不存在的解释器会回落
5. 向导：设置页指定过的解释器成为默认选项并被预选

用法：python tests/test_python_override.py
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL'}  {name}"
          + (f"  [{detail}]" if detail and not cond else ""))


def fake_py(root, version_py=None, venv=False):
    """造一个假解释器目录；version_py 为 None 表示没装 torch"""
    base = os.path.join(root, "Scripts") if venv else root
    os.makedirs(base, exist_ok=True)
    exe = os.path.join(base, "python.exe")
    with open(exe, "w") as f:
        f.write("")
    if version_py is not None:
        td = os.path.join(root, "Lib", "site-packages", "torch")
        os.makedirs(td, exist_ok=True)
        with open(os.path.join(td, "version.py"), "w", encoding="utf-8") as f:
            f.write(version_py)
    return exe


from app import env_probe  # noqa: E402

# -------------------------------------------------- 1. torch_meta
ROCM_V = '__version__ = "2.13.0+rocm10.0.0"\ncuda = None\nhip = "7.17.26434"\n'
CUDA_V = '__version__ = "2.10.0+cu130"\ncuda = "13.0"\nhip = None\n'
CPU_V = '__version__ = "2.10.0"\ncuda = None\nhip = None\n'

tmp = tempfile.mkdtemp()
m = env_probe.torch_meta(fake_py(os.path.join(tmp, "a"), ROCM_V))
check("1a ROCm 构建识别为 rocm", m["backend"] == env_probe.ROCM, str(m))
check("1b ROCm 版本串完整", m["version"] == "2.13.0+rocm10.0.0", m["version"])
check("1c ROCm 的 hip 读到", m["hip"] == "7.17.26434", m["hip"])
check("1d ROCm 的 cuda 不误报", m["cuda"] == "", m["cuda"])

m = env_probe.torch_meta(fake_py(os.path.join(tmp, "b"), CUDA_V, venv=True))
check("1e venv 布局也能找到 torch", m["found"], str(m["torch_dir"]))
check("1f CUDA 构建识别为 cuda", m["backend"] == env_probe.CUDA, str(m))

m = env_probe.torch_meta(fake_py(os.path.join(tmp, "c"), CPU_V))
check("1g CPU 构建识别为 cpu", m["backend"] == env_probe.CPU, str(m))
check("1h CPU 构建 hip/cuda 都空", not m["hip"] and not m["cuda"], str(m))

m = env_probe.torch_meta(fake_py(os.path.join(tmp, "d"), None))
check("1i 没装 torch → found=False", not m["found"], str(m))
check("1j 空路径不抛异常", not env_probe.torch_meta("")["found"])
check("1k 不存在的路径不抛异常",
      not env_probe.torch_meta(os.path.join(tmp, "nope", "python.exe"))["found"])

# 2026-12-09 实测踩到：torch 2.9+ 的 version.py 改成了带类型标注的写法
# （`cuda: Optional[str] = '13.0'`），只匹配 `cuda = '...'` 会把 CUDA 版判成
# CPU 版 —— 正是客户投诉过的「明明是 CUDA 版却显示 CPU」。两种写法都要认。
ANNOT_CUDA = ("from typing import Optional\n"
              "__version__ = '2.14.1+cu130'\n"
              "cuda: Optional[str] = '13.0'\n"
              "hip: Optional[str] = None\n")
m = env_probe.torch_meta(fake_py(os.path.join(tmp, "e"), ANNOT_CUDA))
check("1l 带类型标注的 cuda 读得到", m["cuda"] == "13.0", str(m))
check("1m 带类型标注时判 cuda 而不是 cpu",
      m["backend"] == env_probe.CUDA, str(m["backend"]))

ANNOT_ROCM = ("__version__ = '2.13.0+rocm10.0.0'\n"
              "cuda: Optional[str] = None\n"
              "hip: Optional[str] = '7.17.26434'\n")
m = env_probe.torch_meta(fake_py(os.path.join(tmp, "f"), ANNOT_ROCM))
check("1n 带类型标注的 hip 读得到", m["hip"] == "7.17.26434", str(m))
check("1o 带类型标注时判 rocm", m["backend"] == env_probe.ROCM, str(m["backend"]))

# -------------------------------------------------- 2. python_version
real = sys.executable
pv = env_probe.python_version(real)
check("2a 真实解释器版本读得到", pv.count(".") == 2, pv)
check("2b 版本与当前进程一致",
      pv == "%d.%d.%d" % sys.version_info[:3], f"{pv} vs {sys.version_info[:3]}")
check("2c 无效路径返回空串", env_probe.python_version("") == "")

# -------------------------------------------------- 3. config
from app import config as cfg_mod  # noqa: E402

check("3a 默认 python_exe 为空", cfg_mod._SETTINGS_DEFAULTS.get("python_exe") == "")
c = {"settings": {"python_exe": "   F:\\x\\python.exe  "}}
cfg_mod._sanitize_settings(c)
check("3b 首尾空白被去掉", c["settings"]["python_exe"] == "F:\\x\\python.exe",
      repr(c["settings"]["python_exe"]))
c = {"settings": {"python_exe": None}}
cfg_mod._sanitize_settings(c)
check("3c None 归一成空串", c["settings"]["python_exe"] == "",
      repr(c["settings"]["python_exe"]))
c = {"settings": {}}
cfg_mod._sanitize_settings(c)
check("3d 老配置自动补键", "python_exe" in c["settings"])

# -------------------------------------------------- 4. 设置页
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

app = QApplication.instance() or QApplication([])
from app.ui.pages import settings_page as sp_mod  # noqa: E402

_saved = []
sp_mod.save_config = lambda cfg: _saved.append(1)


class FakeMain:
    def current_inst(self):
        return None


cfg = {"settings": {}}
page = sp_mod.SettingsPage(cfg, FakeMain())
check("4a 三行文案控件就位",
      all(hasattr(page, n) for n in ("lb_env_py", "lb_env_torch", "lb_env_note")))
check("4b 未指定时提示走共享便携版",
      "共享便携" in page.lb_env_note.text(), page.lb_env_note.text())

py = fake_py(os.path.join(tmp, "user"), ROCM_V)
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (py, ""))
page._pick_python_exe()
check("4c 指定后写入配置", cfg["settings"].get("python_exe") == py,
      str(cfg["settings"].get("python_exe")))
check("4d 指定后立即落盘", bool(_saved))
check("4e 展示里出现 torch 版本",
      "2.13.0+rocm10.0.0" in page.lb_env_torch.text(), page.lb_env_torch.text())
check("4f 展示里标出 ROCm", "ROCm" in page.lb_env_torch.text(),
      page.lb_env_torch.text())
check("4g 提示改成「正在使用你指定的」",
      "指定的解释器" in page.lb_env_note.text(), page.lb_env_note.text())

# 指定的解释器被删掉 → 回落到共享便携版，并明确告知
cfg["settings"]["python_exe"] = os.path.join(tmp, "gone", "python.exe")
page._refresh_env_info()
check("4h 指定失效时明确提示不存在",
      "不存在" in page.lb_env_note.text(), page.lb_env_note.text())
check("4i 指定失效时不崩、不抛", True)

page._clear_python_exe()
check("4j 清除后配置为空串", cfg["settings"].get("python_exe") == "",
      repr(cfg["settings"].get("python_exe")))
check("4k 清除后提示回到共享便携版",
      "共享便携" in page.lb_env_note.text(), page.lb_env_note.text())

# 选一个没有 torch 的解释器 → 必须问一句（不能默默把依赖装进系统 Python）
asked = []
QMessageBox.question = staticmethod(
    lambda *a, **k: (asked.append(1), QMessageBox.No)[1])
bare = fake_py(os.path.join(tmp, "bare"), None)
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (bare, ""))
page._pick_python_exe()
check("4l 裸解释器会先确认", bool(asked))
check("4m 用户选「否」就不写入", cfg["settings"].get("python_exe") == "",
      repr(cfg["settings"].get("python_exe")))

# -------------------------------------------------- 5. 向导预选
from PySide6.QtWidgets import QWizard, QWidget  # noqa: E402
from app.ui import setup_wizard as sw_mod  # noqa: E402

wcfg = {"settings": {"python_exe": py}, "instances": []}


class FakeWin(QWidget):
    """向导的 parent 必须是 QWidget（QWizard.__init__ 签名要求）"""
    cfg = wcfg

    def current_inst(self):
        return None


try:
    # 父窗口必须保持引用：SetupWizard(parent) 是 Qt 子对象，父对象被 Python
    # 回收会连带删掉向导（临时对象写法会让 wiz 变成悬空包装器）
    _win = FakeWin()
    wiz = sw_mod.SetupWizard(_win)
    idx = wiz.cb_python.findData(py)
    check("5a 向导里出现「设置」项", idx >= 0,
          str([wiz.cb_python.itemData(i) for i in range(wiz.cb_python.count())]))
    check("5b 该项被预选", wiz.cb_python.currentData() == py,
          str(wiz.cb_python.currentData()))
    check("5c 解释器路径同步填好", wiz.ed_py_path.text() == py, wiz.ed_py_path.text())
    wiz.close()
except Exception as e:      # noqa: BLE001
    check("5a 向导构建不崩", False, f"{type(e).__name__}: {e}")

# -------------------------------------------------- 汇总
ok = sum(1 for _, c, _ in RESULTS if c)
print(f"\n{ok}/{len(RESULTS)} passed")
if ok != len(RESULTS):
    print("FAILED:")
    for n, c, d in RESULTS:
        if not c:
            print("  -", n, d)
sys.exit(0 if ok == len(RESULTS) else 1)
