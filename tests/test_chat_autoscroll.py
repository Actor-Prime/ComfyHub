# -*- coding: utf-8 -*-
"""聊天区自动滚动（2026-11-15 用户报障：「按回车之后应该跳到最下面」）

根因不是没写滚动，而是「滚得太早」：气泡 addWidget 之后 QScrollArea 的
几何还没重算，setValue(maximum()) 拿到的 maximum 还是旧值，视觉上就是
纹丝不动，正文直接插在视口外。

修复要点（这套断言就是守它们）：
1. 发送 = 明确意图 → 无条件贴底，不管用户当前在哪
2. 普通内容追加（流式 delta / 工具卡 / 图片）→ 只在原本就在底部时才跟
3. 用户自己一动手（滚轮/拖滑块）→ 立刻停止跟随，绝不抢
4. 程序滚动不能被误判成用户滚动（否则贴底会自我解除）

用法：.venv_build/Scripts/python.exe tests/test_chat_autoscroll.py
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


# 会话存档隔离：别把测试内容写进用户真实对话
import app.ai_chat_store as _store  # noqa: E402

_store.load_all = lambda *a, **k: []
_store.save = lambda *a, **k: None
_store.delete = lambda *a, **k: None

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import app.ui.pages.ai_page as ai_page_mod  # noqa: E402
from app.ui.pages.ai_page import AiPage  # noqa: E402


class _FakeSig:
    def connect(self, *a, **k):
        pass


class _FakeWorker:
    """不发请求的 worker 桩：只验证「发送后有没有贴底」这一条链路"""

    def __init__(self, *a, **k):
        import threading
        self.sig_event = _FakeSig()
        self.sig_done = _FakeSig()
        self.stop_flag = threading.Event()
        self.abandoned = False

    def start(self):
        pass

    def isFinished(self):
        return True


class _FakeWin:
    def __init__(self):
        self.cfg = {}

    def current_inst(self):
        return {"id": "t1", "name": "T", "port": 8188,
                "comfyui_path": r"F:\Fake\ComfyUI"}


def pump(sec=0.35):
    """跑事件循环：布局激活 + QTimer.singleShot + rangeChanged 都在这里发生"""
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.01)


def make_page():
    page = AiPage({}, _FakeWin())
    page.resize(900, 700)
    page.show()
    # 塞满内容让它必须滚动（几十条气泡）
    for i in range(24):
        page._ai_card("第 %d 条历史消息，用来把内容撑到需要滚动。" % i)
    pump(0.5)
    return page


print("== A. 内容确实溢出了（否则后面的断言都是假绿）==")
page = make_page()
sb = page.scroll.verticalScrollBar()
check("滚动条有可滚动范围", sb.maximum() > 100, "max=%d" % sb.maximum())

print("== B. 发送 = 无条件贴底 ==")
sb.setValue(0)
pump(0.05)
check("先滚到顶部", sb.value() == 0, sb.value())
page._pin_bottom(1500)                  # 等价于 _send() 里那一句
pump(0.3)
check("发送后到最底部", sb.value() == sb.maximum(),
      "value=%d max=%d" % (sb.value(), sb.maximum()))

print("== C. 用户在中间时，追加内容不打扰 ==")
mid = max(1, sb.maximum() // 2)
sb.setValue(mid)
pump(0.05)
page._follow_bottom()
pump(0.2)
check("追加内容不把用户拽回底部", sb.value() == mid,
      "value=%d 期望 %d" % (sb.value(), mid))

print("== D. 用户在底部时，追加内容跟着走 ==")
sb.setValue(sb.maximum())
pump(0.05)
before = sb.maximum()
page._ai_card("新来的一条消息，内容变长后应该继续贴着底部显示。")
pump(0.4)
check("内容变长", sb.maximum() > before, "max %d → %d" % (before, sb.maximum()))
check("仍贴着底部", sb.maximum() - sb.value() <= 2,
      "value=%d max=%d" % (sb.value(), sb.maximum()))

print("== E. 用户手动滚动 → 立刻解除跟随 ==")
page._pin_bottom(3000)                  # 进入贴底窗口期
pump(0.2)
sb.setValue(0)                          # 模拟用户滚轮上翻
pump(0.05)
check("用户一动就解除贴底", page._pin_until == 0.0, page._pin_until)
page._on_scroll_range(0, sb.maximum())  # 万一还有 rangeChanged 在排队
pump(0.1)
check("解除后不会被拽回底部", sb.value() == 0, sb.value())

print("== F. 程序滚动不被当成用户滚动 ==")
# 先离开底部并进入贴底窗口期，再用**程序**滚动：value 真的变了、valueChanged
# 也真的发了，此时如果被误判成用户滚动，_pin_until 会被清零（后续就不跟了）
sb.setValue(max(1, sb.maximum() // 3))
pump(0.05)
page._pin_bottom(3000)
pump(0.1)
check("窗口期已开启", page._pin_until > 0, page._pin_until)
page._scroll_bottom()
pump(0.1)
check("程序滚到底", sb.value() == sb.maximum(),
      "value=%d max=%d" % (sb.value(), sb.maximum()))
check("程序滚动不会自我解除", page._pin_until > 0, page._pin_until)

print("== G. 发送链路端到端（_send 真跑，worker 打桩）==")
_orig = ai_page_mod._AgentWorker
ai_page_mod._AgentWorker = _FakeWorker
try:
    sb.setValue(0)
    pump(0.05)
    page.ed.setPlainText("帮我看看实例状态")
    page._send()
    pump(0.6)
    check("回车/点发送后滑到底部", sb.maximum() - sb.value() <= 2,
          "value=%d max=%d" % (sb.value(), sb.maximum()))
    check("用户那句话进了历史", page._history and
          page._history[-1]["content"] == "帮我看看实例状态", page._history[-1:])
finally:
    ai_page_mod._AgentWorker = _orig

print("== H. 切会话仍然停在最新一条（旧行为不能坏）==")
page._pin_bottom(800)
pump(0.2)
sb.setValue(0)
pump(0.05)
page._pin_bottom(800)
pump(0.3)
check("切会话贴底", sb.maximum() - sb.value() <= 2,
      "value=%d max=%d" % (sb.value(), sb.maximum()))

page.close()
pump(0.1)

print()
if FAILED:
    print("FAILED %d 项：%s" % (len(FAILED), ", ".join(FAILED)))
    sys.exit(1)
print("全部通过")
