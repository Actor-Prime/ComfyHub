# -*- coding: utf-8 -*-
"""退出收尾回归（2026-12-06 客户报「关窗闪退」）

现象（2026-12-05 22:37 实测）：
  Windows 事件日志  ComfyHub.exe / Qt6Core.dll / 0xc0000409
  crash.log 同一秒   QThread: Destroyed while thread '' is still running

根因：closeEvent 只收 `_stop_watchers`（任务监听线程），各页的队列型 worker
（模型库/插件的 `_ListWorker`、备份快照的 `_RunTask`、环境检测的 `DetectWorker`）
没人管 —— 用户点了刷新/创建备份后马上关窗，QThread 对象随窗口析构时线程还在跑，
Qt 直接 abort。

修法：closeEvent 末尾 `_drain_workers()`：
  requestInterruption → quit()（事件循环型） → stop()（本项目 worker 约定）
  → 共用一个总 deadline 等待 → 仍不退的才 terminate 兜底并记日志。

覆盖：
  A. 三类线程（有 stop / 只认 quit / 顽固无 stop）都能被收掉，且耗时有上限；
  B. 没有存活线程时返回 0，幂等；
  C. closeEvent 走到收尾并 accept，`_closing` 置位；
  D. 收尾阶段不抛异常（哪怕线程对象已被销毁）。

用法：.venv_build/Scripts/python.exe tests/test_exit_threads.py
"""
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TMP = tempfile.mkdtemp(prefix="ch_exit_threads_")
os.environ["APPDATA"] = os.path.join(_TMP, "AppData", "Roaming")
os.makedirs(os.environ["APPDATA"], exist_ok=True)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from _qa_exit import clean_exit          # noqa: E402

from PySide6.QtCore import QThread       # noqa: E402
from PySide6.QtGui import QCloseEvent    # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox   # noqa: E402

app = QApplication([])
# 无人值守：任何弹框都按「取消/否」处理，测试不许被模态卡住
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.warning = staticmethod(lambda *a, **k: None)

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL'}  {name}"
          + (f"  [{detail}]" if detail and not cond else ""))


def pump(sec=0.25):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.01)


# ---------------------------------------------------------------- 三类线程
class StopThread(QThread):
    """本项目 worker 的约定：有 stop()，被调用后自己退出"""
    def __init__(self):
        super().__init__()
        self._stop = False
        self.stopped_by_call = False

    def stop(self):
        self.stopped_by_call = True
        self._stop = True

    def run(self):
        while not self._stop:
            self.msleep(10)


class EventLoopThread(QThread):
    """事件循环型（moveToThread 模式）：quit() 能让它退出"""
    def run(self):
        self.exec()


class StubbornThread(QThread):
    """顽固线程：没有 stop()、也没有事件循环，只能 terminate 兜底"""
    def run(self):
        while True:
            self.msleep(10)


from app.ui.main_window import MainWindow      # noqa: E402

win = MainWindow()
win.show()
pump(0.5)
win.procs.stop_all = lambda: None
win._hide_to_tray = lambda: None
try:
    win.settings_page.card_local.shutdown = lambda: None
except Exception:                       # noqa: BLE001
    pass
# 关窗走直通路径，别让「关闭方式框」参与
win.cfg.setdefault("settings", {})["close_behavior"] = "close"
win._quit_direct = True
check("A0 _closing 初始为 False", win._closing is False)

# 先清场：把 MainWindow 自带的 watcher/检测线程收掉，拿到干净基线
_c0 = win._drain_workers(wait_ms=1500)
pump(0.2)
check("A1 清场后无存活线程（基线）",
      not [w for w in app.findChildren(QThread) if w.isRunning()],
      str(_c0))

# ---- A. 三类线程一起收
ths = [StopThread(), EventLoopThread(), StubbornThread()]
for t in ths:
    t.start()
pump(0.3)
check("A2 三个线程都已启动", all(t.isRunning() for t in ths),
      str([t.isRunning() for t in ths]))

t0 = time.monotonic()
n = win._drain_workers(wait_ms=1200)
elapsed = time.monotonic() - t0
check("A3 识别到 3 个存活线程", n == 3, str(n))
check("A4 全部已停止", not any(t.isRunning() for t in ths),
      str([t.isRunning() for t in ths]))
check("A5 有 stop() 的线程是被 stop 收掉的（不是被 terminate）",
      ths[0].stopped_by_call is True)
check("A6 耗时有上限（<4s，不被多个线程拖成 N 倍）", elapsed < 4.0, f"{elapsed:.2f}s")
check("A7 收完再查没有存活线程",
      not [w for w in app.findChildren(QThread) if w.isRunning()])

# ---- B. 幂等
check("B1 没有线程时返回 0", win._drain_workers(wait_ms=200) == 0)

# ---- C. closeEvent 走完整收尾
_stop_called = {"n": 0}
_orig_stop_watchers = win._stop_watchers


def _spy_stop_watchers():
    _stop_called["n"] += 1
    _orig_stop_watchers()


win._stop_watchers = _spy_stop_watchers
t_late = StubbornThread()          # 关窗那一刻还有一个顽固线程在跑
t_late.start()
pump(0.2)
ce = QCloseEvent()
win.closeEvent(ce)
pump(0.2)
check("C1 closeEvent 被接受", ce.isAccepted() is True)
check("C2 closeEvent 里调了 _stop_watchers", _stop_called["n"] == 1,
      str(_stop_called["n"]))
check("C3 关窗时残留的线程已被收掉", not t_late.isRunning())
check("C4 _closing 已置位", win._closing is True)

# ---- D. 收尾不许抛异常
try:
    win._drain_workers(wait_ms=100)
    check("D1 _drain_workers 在窗口关闭后可安全重入", True)
except Exception as e:                  # noqa: BLE001
    check("D1 _drain_workers 在窗口关闭后可安全重入", False, repr(e))

ok = sum(1 for _n, c, _d in RESULTS if c)
print("=" * 58)
print(f"退出收尾回归：{ok}/{len(RESULTS)} 通过")
for _n, c, _d in RESULTS:
    if not c:
        print(f"  ❌ {_n}  [{_d}]")
clean_exit(0 if ok == len(RESULTS) else 1)
