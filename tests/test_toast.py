# -*- coding: utf-8 -*-
"""消息提示条 toast（2026-11-16 用户反馈：报错该用提示框，别塞在说明文字里）

守这些点：
    A. 位置：贴窗口底部居中；窗口缩放后跟着重新居中
    B. 不挡鼠标（WA_TransparentForMouseEvents），否则会吃掉按钮点击
    C. 单例：连续两条只留最新的一条（旧的立刻隐藏）
    D. 长文本换行且不超出窗口宽度
    E. 到时自动消失
    F. 接入：设置页「测试接口」失败 → 状态行变短句 + 弹出提示条

用法：.venv_build/Scripts/python.exe tests/test_toast.py
"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FAILED = []


def check(name, ok, detail=""):
    if ok:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s   %s" % (name, detail))
        FAILED.append(name)


from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

app = QApplication.instance() or QApplication([])

import app.ui.toast as toast_mod  # noqa: E402
from app.ui.toast import show_toast  # noqa: E402


def pump(sec=0.15):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.01)


print("== A. 位置：底部居中 ==")
win = QWidget()
win.resize(1000, 700)
win.show()
pump(0.1)
t1 = show_toast(win, "连接被拒绝，检查接口地址和端口。", level="error")
pump(0.15)
check("提示条已显示", t1.isVisible() is True)
bottom_gap = win.height() - (t1.y() + t1.height())
check("距底部约 28px", 20 <= bottom_gap <= 40, bottom_gap)
mid_off = abs((t1.x() + t1.width() // 2) - win.width() // 2)
check("水平居中", mid_off <= 12, "偏移 %d px" % mid_off)

print("== B. 不吃鼠标事件 ==")
check("鼠标穿透", bool(t1.testAttribute(Qt.WA_TransparentForMouseEvents)))

print("== C. 同一时刻只留最新一条 ==")
t2 = show_toast(win, "第二条提示，应该顶掉前一条。", level="ok")
pump(0.15)
check("新提示可见", t2.isVisible() is True)
check("旧提示被隐藏/回收",
      (not t1.isVisible()) or t2 is not t1)
check("模块记录的是最新一条", toast_mod._ACTIVE is t2)

print("== D. 长文本换行不超宽 ==")
long_text = ("拉取模型列表失败：连接被拒绝，目标端口没开"
             "（WinError 10061 由于目标计算机积极拒绝，无法连接。）。"
             "检查接口地址和端口。" * 2)
t3 = show_toast(win, long_text, level="error")
pump(0.15)
check("宽度不超过窗口", t3.width() <= win.width() - 16,
      "%d vs %d" % (t3.width(), win.width()))
check("高度超过单行（确实换行了）", t3.height() > 34, t3.height())

print("== E. 窗口缩放后重新居中 ==")
win.resize(700, 520)
pump(0.2)
mid_off2 = abs((t3.x() + t3.width() // 2) - win.width() // 2)
check("缩放后仍居中", mid_off2 <= 12, "偏移 %d px" % mid_off2)
bottom_gap2 = win.height() - (t3.y() + t3.height())
check("缩放后仍在底部", 20 <= bottom_gap2 <= 40, bottom_gap2)

print("== F. 到时间自动消失 ==")
check("最短停留不会被设成 0（防一闪而过）",
      show_toast(win, "x", ms=1)._ms >= 1200)
pump(0.1)
t4 = show_toast(win, "短提示", level="info", ms=200)
pump(0.05)
check("先出现", t4.isVisible() is True)
pump(1.8)                     # 1200ms 下限 + 200ms 淡出，留足余量
gone = True
try:
    gone = (not t4.isVisible())
except RuntimeError:
    gone = True               # 已被 deleteLater 回收
check("超时后消失", gone)

print("== G. 接入「添加模型」弹窗失败分支 ==")
# 0.8.47：AI 接入的测试按钮搬进了「添加模型」弹窗，但「长报错不进表单、
# 改走浮层提示条」这条 2026-11-16 的用户要求必须继续成立
import app.ui.pages.settings_page as sp_mod  # noqa: E402
from app.ui.ai_model_dialog import AiModelDialog  # noqa: E402


class _FakeWin(QWidget):
    cfg = {"settings": {}}

    def current_inst(self):
        return {}

page = sp_mod.SettingsPage({"settings": {}}, _FakeWin())
page.resize(900, 700)
page.show()
pump(0.1)
dlg = AiModelDialog(page, {"base_url": "https://x.test/v1", "api_key": "k",
                           "model": "m1"})
dlg.show()
pump(0.1)
dlg._on_test_done({"ok": False, "models": [], "model": "", "latency_ms": 0,
                   "reply": "", "msg": "拉取模型列表失败：连接被拒绝。"})
pump(0.2)
check("状态行只说一句短的", dlg.lb_msg.text() == "连接失败（详情见提示）",
      dlg.lb_msg.text())
check("长报错不再塞进状态行",
      "WinError" not in dlg.lb_msg.text()
      and "连接被拒绝" not in dlg.lb_msg.text())
check("弹出了提示条", toast_mod._ACTIVE is not None
      and toast_mod._ACTIVE.isVisible())

# 成功分支：状态行直接写结论（不用弹提示条）
dlg._on_test_done({"ok": True, "models": ["m1"], "model": "m1",
                   "latency_ms": 120, "reply": "你好",
                   "msg": "连接正常：1 个模型，用时 0.1s"})
pump(0.1)
check("成功时状态行仍写详情", "连接正常" in dlg.lb_msg.text(),
      dlg.lb_msg.text())
dlg.close()
page.close()
win.close()
pump(0.1)

print()
if FAILED:
    print("FAILED %d 项：%s" % (len(FAILED), ", ".join(FAILED)))
    sys.exit(1)
print("全部通过")
