# -*- coding: utf-8 -*-
"""AI 谎报实例状态 → 实测纠正（2026-11-16 用户报障）

现象：AI 在对话里说「实例已成功启动，状态为 ready，可访问 http://127.0.0.1:8188」，
但工作台底部写「未运行 · ComfyUI」、控制台一片空白、AI 页顶部也是「未启动」。

实测结论：实例**真的没跑**（8188 未监听，日志停在更早的时间）。AI 那句话是
**复述历史**——本地 2B 模型看到历史里有这条成功记录，就直接抄了一遍，根本没调工具。

提示词压不住这种行为，所以加两道代码层防线：
    A. 每轮 assistant 正文出现「已启动 / ready」这类结论时，拿**实际进程状态**对一遍，
       不一致就追加橙色警示卡（不依赖模型自觉）
    B. AI 的启停操作写进控制台，出问题时能对账

用法：.venv_build/Scripts/python.exe tests/test_state_claim.py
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


import app.ai_chat_store as _store  # noqa: E402

_store.load_all = lambda *a, **k: []
_store.save = lambda *a, **k: None
_store.delete = lambda *a, **k: None

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from app.ui.pages.ai_page import AiPage  # noqa: E402


class _Procs:
    def __init__(self, running):
        self.running = running

    def is_running(self, inst):
        return self.running


class _WinWithProcs:
    def __init__(self, running):
        self.cfg = {}
        self.procs = _Procs(running)

    def current_inst(self):
        return {"id": "t1", "name": "ComfyUI", "port": 8188,
                "comfyui_path": r"F:\Fake\ComfyUI"}


class _WinNoProcs:
    """--mcp 外挂模式没有主界面句柄：不能因此误报"""

    def __init__(self):
        self.cfg = {}

    def current_inst(self):
        return {"id": "t1", "name": "ComfyUI", "port": 8188,
                "comfyui_path": r"F:\Fake\ComfyUI"}


def pump(sec=0.12):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.01)


def warn_texts(page):
    out = []
    from PySide6.QtWidgets import QLabel
    for i in range(page.flow.count()):
        w = page.flow.itemAt(i).widget()
        if w is None:
            continue
        for lb in w.findChildren(QLabel):
            t = lb.text()
            if "与实测不符" in t:
                out.append(t)
    return out


def make(running):
    page = AiPage({}, _WinWithProcs(running))
    page.resize(800, 600)
    page.show()
    pump(0.1)
    return page


print("== A. 说「已启动」但实测没跑 → 必须纠正 ==")
page = make(False)
page._verify_state_claim("实例已成功启动，状态为 ready，可访问地址：http://127.0.0.1:8188。")
pump(0.1)
ws = warn_texts(page)
check("出现警示卡", len(ws) == 1, ws)
check("写得清楚是「并没有运行」", ws and "并没有运行" in ws[0], ws[:1])
check("让用户以工作台为准", ws and "工作台" in ws[0], ws[:1])
check("说明可能是复述历史", ws and "复述" in ws[0], ws[:1])

print("== B. 说「已启动」且实测在跑 → 不纠正 ==")
page2 = make(True)
page2._verify_state_claim("实例已成功启动，状态为 ready。")
pump(0.1)
check("不弹警示（说法属实）", warn_texts(page2) == [], warn_texts(page2))

print("== C. 普通回复不触发 ==")
page2._verify_state_claim("当前显存占用 3.2 / 12 GB，队列为空。")
pump(0.05)
check("无关内容零干扰", warn_texts(page2) == [], warn_texts(page2))

print("== D. 说「已停止」但还在跑 → 也要纠正 ==")
page3 = make(True)
page3._verify_state_claim("实例已停止，端口已释放。")
pump(0.05)
ws3 = warn_texts(page3)
check("反向也纠正", len(ws3) == 1 and "仍在运行" in ws3[0], ws3)

print("== E. 拿不到进程状态时不误报 ==")
page4 = AiPage({}, _WinNoProcs())
page4.resize(800, 600)
page4.show()
pump(0.1)
page4._verify_state_claim("实例已成功启动。")
pump(0.05)
check("没有 procs 句柄就闭嘴", warn_texts(page4) == [], warn_texts(page4))

print("== F. 经 assistant 事件链路触发（端到端）==")
page5 = make(False)
page5._on_event({"kind": "assistant", "text": "实例已启动，可以访问了。"})
pump(0.1)
ws5 = warn_texts(page5)
check("走 _on_event 也能纠正", len(ws5) == 1, ws5)
check("回复本身仍然保留",
      any("实例已启动" in (c.get("text") or "") for c in
          [{"text": m.get("content")} for m in page5._history if m["role"] == "assistant"]),
      page5._history[-1:] if page5._history else [])

print("== G. AI 启停操作写进控制台 ==")
from app import ai_tools  # noqa: E402

logs = []


class _Console:
    def append_line(self, text):
        logs.append(text)


class _ProcsCtl:
    def __init__(self):
        self.started = []

    def is_running(self, inst):
        return False

    def get(self, inst):
        outer = self

        class _P:
            def start(self, i, open_browser=False):
                outer.started.append(i.get("id"))

            def stop(self):
                pass
        return _P()

    def actual_port(self, inst):
        return 8188

    def tail(self, iid, n=10):
        return []


from PySide6.QtWidgets import QWidget  # noqa: E402


class _WinConsole(QWidget):
    """主窗口桩：QTimer.singleShot(0, ctx, fn) 要求 context 是 QObject，
    真实 MainWindow 是 QWidget，这里必须照做，否则测的是假的。"""

    def __init__(self):
        super().__init__()
        self.cfg = {}
        self.procs = _ProcsCtl()
        self.console_page = _Console()

    def current_inst(self):
        return {"id": "t1", "name": "ComfyUI", "port": 8188,
                "comfyui_path": r"F://Fake//ComfyUI"}


class _Ctx:
    mainwin = _WinConsole()

    def __init__(self):
        self.inst = {"id": "t1", "name": "ComfyUI", "port": 8188}
        self.cfg = {}

    def ok(self, **kw):
        return {"ok": True, **kw}

    def fail(self, msg):
        return {"ok": False, "error": msg}


ctx = _Ctx()
ai_tools._probe_ok = lambda port: False          # 别真等 HTTP 就绪
_t_orig = ai_tools.TOOLS
ai_tools.TOOLS = _t_orig
res = ai_tools._t_control_instance({"action": "start", "timeout_s": 30}, ctx)
pump(0.2)
check("调用了启动", ctx.mainwin.procs.started == ["t1"], ctx.mainwin.procs.started)
check("控制台留了痕", any("[AI] 启动实例" in t for t in logs), logs[:3])

page.close(); page2.close(); page3.close(); page4.close(); page5.close()
pump(0.1)

print()
if FAILED:
    print("FAILED %d 项：%s" % (len(FAILED), ", ".join(FAILED)))
    sys.exit(1)
print("全部通过")
