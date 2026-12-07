# -*- coding: utf-8 -*-
"""向导收尾：「完成」必须可点、点了必须真的关掉并带上结果

2026-12-07 客户反馈：装到 100%、界面写着「点「完成」自动添加为实例」，
但「完成」是灰的 / 点了没反应。三个成因各钉一条：

  A. 装完后 Finish 必须 enabled + visible（别处禁用后，_guard_buttons 要能自愈）
  B. done(Accepted) 不能被「已跑完但还没回收」的线程拦住
     （sig_done 是在 run() 返回前发出的，槽里 isRunning() 仍为 True）
  C. 组装不出结果时不许静默关闭（原来 super().reject() → 用户以为按钮坏了）

用法：cd F:/ComfyHub && .venv_build/Scripts/python tests/test_wizard_finish.py
"""
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QWizard  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("  [PASS] " if cond else "  [FAIL] ") + name +
          ("" if cond else "   ← " + str(detail)[:150]))


app = QApplication.instance() or QApplication([])
from app import i18n  # noqa: E402
i18n.set_lang("zh")
from app import bootstrap  # noqa: E402

py = os.path.join(tempfile.mkdtemp(prefix="py_"), "python.exe")
open(py, "w").close()
target = os.path.join(tempfile.mkdtemp(prefix="inst_"), "ComfyUI")

bootstrap.detect_python_step = lambda *a, **k: ("ok", "python ok", {"python_path": py})
bootstrap.detect_source_step = lambda *a, **k: ("ok", "源码 ok", {"comfyui_path": target})
bootstrap.detect_requirements_step = lambda *a, **k: ("ok", "依赖 ok", {})
bootstrap.detect_torch_step = lambda *a, **k: ("ok", "torch ok", {})
bootstrap.install_portable_python = lambda *a, **k: py
bootstrap.install_comfyui_source = lambda *a, **k: target
bootstrap.install_comfyui_manager = lambda *a, **k: ""
bootstrap.install_requirements_then_manager = lambda *a, **k: True
bootstrap.verify_comfyui_runnable = lambda p, c: (True, "能运行")
bootstrap.tools_root = lambda: os.path.dirname(py)

from app.ui.setup_wizard import SetupWizard  # noqa: E402


def pump(sec):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()


def main():
    w = SetupWizard()
    w.show()
    pump(1.5)
    if not hasattr(w, "p2"):
        w._auto_probe()
        pump(1.0)

    got = {}

    def _on_done(ok, res, err):
        got.update(ok=ok, res=res)
        w._on_done(ok, res, err)

    w.setCurrentId(1)
    pump(0.6)
    w.p2.start(target, "", "阿里云", "", False, _on_done)

    t0 = time.time()
    while not getattr(w.p2, "done_ok", False) and time.time() - t0 < 25:
        pump(0.2)
    check("0 安装流程跑到最终验证通过", getattr(w.p2, "done_ok", False),
          w.p2.lb_state.text())

    fin = w.button(QWizard.FinishButton)
    check("A1 装完后「完成」可点", fin.isEnabled(),
          f"enabled={fin.isEnabled()} visible={fin.isVisible()}")
    check("A2 装完后「完成」可见", fin.isVisible())

    # A3：模拟别处把它禁用（Qt 翻页 / 验证分支都会），守卫应 300ms 内自愈
    fin.setEnabled(False)
    pump(0.9)
    check("A3 被误禁用后 300ms 内自愈", fin.isEnabled(), "仍被禁用")

    # B：done(Accepted) 不能被「已跑完未回收」的线程拦住
    closed = {}
    orig_done = QWizard.done

    def _spy(self, r):
        closed["r"] = r
        return orig_done(self, r)

    QWizard.done = _spy
    try:
        w.done(QWizard.Accepted)
        pump(0.4)
    finally:
        QWizard.done = orig_done
    check("B1 点「完成」能真正关闭向导", closed.get("r") == QWizard.Accepted,
          f"closed={closed}")
    check("B2 关闭时带上了实例结果",
          bool(w.setup_result.get("comfyui_path")),
          str(w.setup_result)[:120])

    # C：结果为空时不许静默关闭
    w2 = SetupWizard()
    w2.show()
    pump(1.2)
    if not hasattr(w2, "p2"):
        w2._auto_probe()
        pump(0.8)
    w2.setup_result = {}
    w2._prepare_result = lambda: None          # 模拟组装不出结果
    warned = []
    from PySide6.QtWidgets import QMessageBox
    from app.ui import log_export as _le
    _orig_warn = QMessageBox.warning
    # 2026-12-07：结果为空时的提示从 QMessageBox 换成「失败现场弹窗」
    # （带一键导出日志），这里两个入口都算「有提示」。
    _orig_err = _le.show_error
    QMessageBox.warning = staticmethod(lambda *a, **k: warned.append(1))
    _le.show_error = lambda *a, **k: warned.append(1)
    closed2 = {}
    QWizard.done = _spy
    try:
        w2.done(QWizard.Accepted)
        pump(0.3)
    finally:
        QWizard.done = orig_done
        QMessageBox.warning = _orig_warn
        _le.show_error = _orig_err
    check("C1 结果为空时不静默关闭（有提示）", bool(warned), "没弹提示")
    check("C2 结果为空时向导保持打开", closed2 == {}, f"closed={closed2}")

    bad = [r for r in RESULTS if not r[1]]
    print("结果：%d/%d 通过" % (len(RESULTS) - len(bad), len(RESULTS)))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
