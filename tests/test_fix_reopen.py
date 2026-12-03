# -*- coding: utf-8 -*-
"""「后台运行」之后还能把修复窗口找回来（2026-12-03 客户反馈）

客户原话：「设置成后台之后，没办法再打开这个窗口，怎么解决」。
截图里是 608MB 的 ROCm torch 下载到 8%，点了右下角「后台运行」——
窗口关闭，之后没有任何入口能再看进度，用户只能干等或强退。

改法：
  · 「后台运行」/ 右上角 X 只是 hide，不销毁（日志、阶段、百分比都留着）
  · 环境检测页顶部常驻「修复进度」入口：修中显示 `⏳ 修复进度 45%`，
    完成变 `✅ 修复完成`（绿）、失败变 `❌ 修复失败`（红），点一下就把窗口叫回来
  · 收起窗口时弹一条提示，当场告诉用户入口在哪（不让人自己猜）
  · 修复期间再点「修复」→ 只把窗口叫回来，绝不起第二个 pip（会装坏环境）
  · 修复期间点「采集检测」→ 不并发探测（会读到半装状态），提示装完自动重测
  · 完成时窗口在后台 → 主窗可见走底部 toast，主窗缩到托盘走托盘气泡

用法：
  APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen \
    .venv_build/Scripts/python.exe tests/test_fix_reopen.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["APPDATA"] = tempfile.mkdtemp()

PASS = 0
FAIL = 0


def pump(sec=0.35):
    """跑一小段事件循环：worker 的 signal 是排队到主线程的，不 pump 收不到"""
    import time
    t = time.time()
    while time.time() - t < sec:
        app.processEvents()
        time.sleep(0.01)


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


from PySide6.QtCore import QObject, Signal                # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox   # noqa: E402

QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.warning = staticmethod(lambda *a, **k: None)

app = QApplication.instance() or QApplication([])

from app.ui.pages import env_page as epg                  # noqa: E402
from app.ui.pages.env_page import EnvPage, FixWorker      # noqa: E402
from app.ui import toast as toast_mod                     # noqa: E402


class FakeMain:
    """EnvPage 只用到 current_inst() 与 _notify()"""
    procs = None

    def __init__(self, inst):
        self._inst = inst
        self.notices = []

    def current_inst(self):
        return self._inst

    def _notify(self, title, msg, err=False):
        self.notices.append((title, msg, err))


class FakeDetect(QObject):
    """只用来数「有没有被创建」——修复中不该新建检测线程"""
    sig_item = Signal(int, str, bool)
    sig_backend = Signal(str)
    sig_done = Signal()
    created = 0

    def __init__(self, inst):
        super().__init__()
        FakeDetect.created += 1

    def start(self):
        pass

    def isRunning(self):
        return False


def last_toast():
    t = toast_mod._ACTIVE
    if t is None:
        return ""
    try:
        return str(getattr(t, "_text", ""))
    except Exception:                           # noqa: BLE001
        return ""


# ---------------- 准备 ----------------
inst = {"name": "夹具实例", "python_path": sys.executable}
main = FakeMain(inst)
page = EnvPage(None, main)
page.resize(1200, 800)
page.show()      # isVisible() 需要父链可见；offscreen 下照样能算

state = {"runs": 0, "detect": 0}


def fake_run(self):
    """真安装会卸装 torch（破坏现场）——只发一行日志，停住不复位 _fixing"""
    state["runs"] += 1
    self.sig_log.emit("测试：修复开始")
    self.sig_progress.emit(8, "下载 torch")


def fake_detect(self):
    state["detect"] += 1


_orig_run, _orig_detect = FixWorker.run, EnvPage._run_detect
FixWorker.run = fake_run
EnvPage._run_detect = fake_detect

try:
    # ---------------- [1] 修复开始就有入口 ----------------
    section("1 修复开始即出现入口")
    check("1a 初始没有「修复进度」按钮", not page.b_fixview.isVisible())
    page.fix_btns[3].setVisible(True)
    page.fix_btns[3].click()
    pump()
    dlg = getattr(page, "_fix_dlg", None)
    check("1b 点修复建出进度窗", dlg is not None and dlg.isVisible())
    check("1c 入口按钮出现", page.b_fixview.isVisible())
    check("1d 入口文案标修复中", "修复" in page.b_fixview.text()
          and "⏳" in page.b_fixview.text(), page.b_fixview.text())
    check("1e 修复标记置位", page._fixing is True)

    page._on_fix_progress(42, "下载 torch")
    check("1f 入口显示真实百分比", "42" in page.b_fixview.text(), page.b_fixview.text())

    # ---------------- [2] 后台运行 = 收起，不是销毁 ----------------
    section("2 后台运行后还能打开")
    dlg.b_close.click()
    check("2a 点后台运行后窗口隐藏", not dlg.isVisible())
    check("2b 窗口对象还在（没被销毁）", getattr(page, "_fix_dlg", None) is dlg)
    check("2c 入口按钮还在且可见", page.b_fixview.isVisible())
    check("2d 收起时当场提示去哪找", "修复进度" in last_toast(), last_toast())
    check("2e 日志没丢", "测试：修复开始" in dlg.log.toPlainText(),
          dlg.log.toPlainText()[:60])

    page._show_fix_dlg()
    check("2f 点入口能重新打开", dlg.isVisible())
    check("2g 修复仍在进行", page._fixing is True)

    # 右上角 X 走的是同一条 hide 路径
    dlg.close()
    check("2h 点 X 也只是隐藏", not dlg.isVisible() and page._fix_dlg is dlg)
    page._show_fix_dlg()

    # ---------------- [3] 修复中不重复起线程 ----------------
    section("3 修复中重复点击不并发")
    before = page._fix_dlg
    # 按钮在 _start_fix 里被 setEnabled(False)，这里强行恢复——模拟“另一个
    # 修复入口再次发起”（不恢复的话 click() 根本不发信号，测不到 _fixing 早退）
    page.fix_btns[3].setVisible(True)
    page.fix_btns[3].setEnabled(True)
    page.fix_btns[3].click()
    check("3a 不新建进度窗", page._fix_dlg is before)
    check("3b 只跑了一个 worker", state["runs"] == 1, str(state["runs"]))
    check("3c 顺带把窗口叫回来", before.isVisible())

    # ---------------- [4] 修复中不许并发检测 ----------------
    section("4 修复中不并发检测")
    FakeDetect.created = 0
    _saved_detect_cls = epg.DetectWorker
    epg.DetectWorker = FakeDetect
    try:
        EnvPage._run_detect = _orig_detect     # 恢复真实现，只看它会不会早退
        page._run_detect()
    finally:
        epg.DetectWorker = _saved_detect_cls
        EnvPage._run_detect = fake_detect
    check("4a 没新建检测线程", FakeDetect.created == 0, str(FakeDetect.created))
    check("4b 提示装完自动重测", "重新检测" in last_toast(), last_toast())

    # ---------------- [5] 完成态留在入口上 ----------------
    section("5 完成 / 失败态可回看")
    page._on_fix_done(3, True, "torch rocm-gfx1100")
    check("5a 修复标记复位", page._fixing is False)
    check("5b 入口变「修复完成」", "完成" in page.b_fixview.text(),
          page.b_fixview.text())
    check("5c 绿色成功样式", page.b_fixview.property("success") is True)
    check("5d 完成后仍能点开日志", page._show_fix_dlg() is None
          and page._fix_dlg.isVisible())

    # 完成时窗口在后台 → 弹提示（这里窗口是可见的，先收起来）
    dlg2 = page._fix_dlg
    state["runs"] = 0
    page.fix_btns[3].setVisible(True)
    page.fix_btns[3].click()
    pump()
    check("5e 第二轮新建了窗口", page._fix_dlg is not dlg2 and state["runs"] == 1)
    page._fix_dlg.hide()            # 用户又把窗口收到后台
    page._on_fix_done(3, False, "磁盘空间不足")
    check("5f 失败态红色", "失败" in page.b_fixview.text()
          and page.b_fixview.property("danger") is True, page.b_fixview.text())
    check("5g 后台完成会提示", ("磁盘空间不足" in last_toast()
                                or "修复失败" in last_toast()), last_toast())

    # 主窗不可见（缩到托盘）→ 走托盘气泡而不是页面 toast
    page.hide()
    main.notices.clear()
    state["runs"] = 0
    page.fix_btns[3].setVisible(True)
    page.fix_btns[3].click()
    pump()
    page._fix_dlg.hide()
    page._on_fix_done(3, True, "done")
    check("5h 主窗不可见时走托盘通知", len(main.notices) >= 1, str(main.notices))
finally:
    FixWorker.run = _orig_run
    EnvPage._run_detect = _orig_detect

print(f"\n结果：PASS {PASS} / FAIL {FAIL}")
sys.exit(1 if FAIL else 0)
