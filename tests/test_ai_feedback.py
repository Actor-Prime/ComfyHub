# -*- coding: utf-8 -*-
"""AI 页「等待反馈」与「本地模型状态」（2026-11-16 用户反馈）

用户原话：
    「使用本地模型，启动完成后，输入对话没有显示任何内容，
      也不知道什么时候加载完成模型」

实测结论：事件流本身是正常的（0.6B / 876 tokens，8.7 秒就流式吐完整回答）。
真正的问题是 **等待期间界面上什么都看不见**：
    · 占位只有一行 12px 灰字「思考中… 0.0s」，本地首轮 30~60 秒，等于没有
    · 占位插入后用的是立即 setValue（无效），常常停在视口外
    · 点「停止」后事件全部丢弃，只剩一句 11px 灰字，看起来就是「什么都没发生」
    · worker 若冒出未捕获异常会被 QThread 吞掉，界面同样一片空白

这份测试守：
    A. 顶部能看到 AI 服务状态（本地是否就绪 / 用的什么模型）
    B. 等待占位分级给预期（<12s / 12~40s / 40~90s / >90s）
    C. 点停止后消息流里留痕
    D. run_agent 抛异常时必须变成可见错误，不能静默

用法：.venv_build/Scripts/python.exe tests/test_ai_feedback.py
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

import app.ui.pages.ai_page as ai_page_mod  # noqa: E402
from app.ui.pages.ai_page import AiPage  # noqa: E402
from app import local_llm  # noqa: E402


class _FakeWin:
    def __init__(self, cfg=None):
        self.cfg = cfg or {}

    def current_inst(self):
        return {"id": "t1", "name": "T", "port": 8188,
                "comfyui_path": r"F:\Fake\ComfyUI"}


def pump(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.01)


def make_page(settings):
    cfg = {"settings": settings}
    page = AiPage(cfg, _FakeWin(cfg))
    page.resize(900, 700)
    page.show()
    pump(0.15)
    return page


BASE = {"ai_enabled": True, "ai_base_url": "http://127.0.0.1:8089/v1",
        "ai_api_key": "local", "ai_model": "qwen3-vl-2b", "ai_provider": "local"}

print("== A. 顶部 AI 服务状态 ==")
page = make_page(dict(BASE))
page.refresh_ai_state()
check("本地未启动时提示去设置页启动",
      "未启动" in page.lb_ai.text(), page.lb_ai.text())

class _FakeProc:
    def poll(self):
        return None

local_llm.SERVER.proc = _FakeProc()
local_llm.SERVER.port = 8089
local_llm.SERVER.info = {"name": "Qwen3-VL-2B（看图 + 工具）", "ctx": 8192,
                         "model_id": "qwen3-vl-2b", "source": "server"}
page.refresh_ai_state()
check("本地就绪时显示模型名", "Qwen3-VL-2B" in page.lb_ai.text(), page.lb_ai.text())
check("同时显示上下文", "8192" in page.lb_ai.text(), page.lb_ai.text())
check("就绪用绿点", "#4cd47c" in page.lb_ai_dot.styleSheet(),
      page.lb_ai_dot.styleSheet())

local_llm.SERVER.proc = None
local_llm.SERVER.info = {}
page.refresh_ai_state()
check("停掉后回到未启动", "未启动" in page.lb_ai.text(), page.lb_ai.text())
check("未启动用红点", "#e8635a" in page.lb_ai_dot.styleSheet(),
      page.lb_ai_dot.styleSheet())

# 云端服务商
page2 = make_page({"ai_enabled": True, "ai_base_url": "https://api.example.com/v1",
                   "ai_api_key": "k", "ai_model": "mimo-v2.6-flash"})
page2.refresh_ai_state()
check("云端显示模型名", "云端" in page2.lb_ai.text()
      and "mimo-v2.6-flash" in page2.lb_ai.text(), page2.lb_ai.text())

# 未启用
page3 = make_page({"ai_enabled": False})
page3.refresh_ai_state()
check("未启用有明确提示", "未启用" in page3.lb_ai.text(), page3.lb_ai.text())

print("== B. 等待占位分级 ==")
page._think_start()
pump(0.1)
check("占位已插入", page._think_lb is not None)
check("首行是「正在请求模型…」", "正在请求模型" in page._think_lb.text(),
      page._think_lb.text())
check("带副说明行", page._think_sub is not None
      and page._think_sub.text() != "")

# 手动把起点往前挪，验证各阶段文案（不真等 40 秒）
page._think_t0 = time.time() - 20
page._think_tick()
check("12~40s 提示本地 CPU 较慢", "30~60" in page._think_sub.text(),
      page._think_sub.text())
check("主行累计秒数", "20s" in page._think_lb.text(), page._think_lb.text())

page._think_t0 = time.time() - 50
page._think_tick()
check("40~90s 提到启动实例可能要 1~3 分钟",
      "1~3" in page._think_sub.text(), page._think_sub.text())

page._think_t0 = time.time() - 100
page._think_tick()
# 2026-11-16 清单里已移除 0.6B，文案不再点名型号；断言按语义（建议换模型）
check(">90s 建议换个更小的模型",
      ("模型" in page._think_sub.text()
       and ("换" in page._think_sub.text() or "设置" in page._think_sub.text())),
      page._think_sub.text())

page._think_stop()
check("停止占位后控件被清掉",
      page._think_lb is None and page._think_sub is None)

print("== C. 停止后留痕 ==")
class _DeadWorker:
    abandoned = False
    stop_flag = __import__("threading").Event()

    def isFinished(self):
        return False

page._worker = _DeadWorker()
page._stop()
pump(0.1)
texts = []
for i in range(page.flow.count()):
    w = page.flow.itemAt(i).widget()
    if w is not None:
        for lb in w.findChildren(type(page.lb_inst)):
            texts.append(lb.text())
joined = " ".join(texts)
check("消息流里出现「已停止」", "已停止" in joined, joined[-120:])
check("提示可以重发", "重发" in joined)

print("== D. run_agent 抛异常要变成可见错误 ==")
_orig = ai_page_mod.ai_agent.run_agent


def _boom(*a, **k):
    raise RuntimeError("模拟底层炸了")


ai_page_mod.ai_agent.run_agent = _boom
try:
    w = ai_page_mod._AgentWorker({"settings": {}}, {}, "hi", [])
    got = []
    w.sig_event.connect(lambda ev: got.append(ev))
    w.sig_done.connect(lambda: got.append({"kind": "__done__"}))
    w.run()                                   # 同步跑，避开事件循环
    kinds = [e.get("kind") for e in got]
    check("异常被转成 error 事件", "error" in kinds, kinds)
    err = next((e for e in got if e.get("kind") == "error"), {})
    check("错误里有原始类型", "RuntimeError" in str(err.get("raw")), err.get("raw"))
    check("仍然发了 done（按钮能复原）", "__done__" in kinds, kinds)
finally:
    ai_page_mod.ai_agent.run_agent = _orig

for p in (page, page2, page3):
    p.close()
pump(0.1)

print()
if FAILED:
    print("FAILED %d 项：%s" % (len(FAILED), ", ".join(FAILED)))
    sys.exit(1)
print("全部通过")
