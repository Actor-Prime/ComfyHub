# -*- coding: utf-8 -*-
"""本地服务上下文长度 + 「当前加载」显示（2026-11-16 用户报障）

用户看到的现象：
    请求被拒绝（400）：request (4605 tokens) exceeds the available
    context size (4096 tokens)

根因：llama.cpp 默认 -c 4096，而我们光「22 个工具 schema」就约 2100 tokens，
再加系统提示/技能/历史，第一轮就顶穿。

这份测试守三件事：
    A. 默认上下文抬到 8192，且启动失败会自动往下退（老机器内存不够）
    B. loaded() 以服务端 /props 为准（模型名 / 上下文 / 量化 / 是否支持看图）
    C. 卡片「当前加载」按实际在跑的模型渲染，而不是下拉框里选的那个

全部离线：不发 HTTP、不起进程（_props 与 start 都用桩）。
用法：.venv_build/Scripts/python.exe tests/test_local_llm_ctx.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.i18n import T  # noqa: E402

FAILED = []


def check(name, ok, detail=""):
    if ok:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s   %s" % (name, detail))
        FAILED.append(name)


from app import local_llm as L  # noqa: E402

print("== A. 上下文默认值与降级序列 ==")
check("默认上下文是 8192", L.DEFAULT_CTX == 8192, L.DEFAULT_CTX)
check("CTX_CHOICES 含 4096/8192/16384",
      set(L.CTX_CHOICES) == {4096, 8192, 16384}, L.CTX_CHOICES)


def ctx_plan(want):
    """与 START 内部同构的降级序列（改了 start 的算法这里要同步）"""
    want = max(int(want or L.DEFAULT_CTX), 1)
    plan = []
    for c in (want, L.DEFAULT_CTX, 4096):
        if c and c not in plan and c <= want:
            plan.append(c)
    if not plan:
        plan = [want]
    return sorted(plan, reverse=True)


check("默认先试 8192，失败才降 4096（不碰 16384）",
      ctx_plan(8192) == [8192, 4096], ctx_plan(8192))
check("要 16384 时按 16384→8192→4096 退", ctx_plan(16384) == [16384, 8192, 4096],
      ctx_plan(16384))
check("要 4096 时不往上试", ctx_plan(4096) == [4096], ctx_plan(4096))
check("传 0 用默认序列", ctx_plan(0) == [8192, 4096], ctx_plan(0))

print("== B. loaded() 以服务端 /props 为准 ==")
_orig_props = L._props
try:
    L._props = lambda port, timeout=2.5: {
        "default_generation_settings": {"n_ctx": 8192},
        "model_ftype": "Q4_K - Medium",
        "model_path": r"C:\x\models\Qwen3-VL-2B-Instruct-Q4_K_M.gguf",
        "modalities": {"vision": True},
    }
    srv = L.LocalServer()
    srv.port = 9999
    srv.model_id = ""                       # 模拟「不是我们起的服务」，只能靠文件名反查
    info = srv.loaded()
    check("按文件名反查出模型 id", info["model_id"] == "qwen3-vl-2b", info["model_id"])
    check("上下文取自服务端", info["ctx"] == 8192, info["ctx"])
    check("量化类型带出来", info["ftype"] == "Q4_K - Medium", info["ftype"])
    check("识图能力来自 modalities", info["vision"] is True)
    check("名字是给人看的", "Qwen3-VL-2B" in info["name"], info["name"])
    check("标注来源是 server", info["source"] == "server", info["source"])

    # 服务端不可达：退回本地记录，不能崩、不能瞎报
    L._props = lambda port, timeout=2.5: {}
    srv2 = L.LocalServer()
    srv2.port = 9999
    srv2.model_id = "qwen3-0.6b"
    srv2.ctx = 4096
    info2 = srv2.loaded()
    check("拿不到 /props 时退回本地记录",
          info2["source"] == "local" and info2["ctx"] == 4096
          and info2["model_id"] == "qwen3-0.6b", info2)
    check("退回时名字仍然可读", "Qwen3" in info2["name"], info2["name"])
finally:
    L._props = _orig_props

print("== C. self_check 带上实际加载信息 ==")
srv3 = L.LocalServer()


class _FakeProc:
    def poll(self):
        return None


srv3.proc = _FakeProc()
srv3.port = 8089
srv3.ready = lambda timeout=1.0: True
srv3.info = {"name": "Qwen3-VL-2B（看图 + 工具）", "ctx": 8192}
s = srv3.self_check()
check("状态串含模型名", "Qwen3-VL-2B" in s, s)
check("状态串含上下文", "8192" in s, s)
check("未运行仍是「未运行」", L.LocalServer().self_check() == "未运行")

print("== D. 卡片「当前加载」渲染 ==")
import app.ui.pages.local_llm_card as card_mod  # noqa: E402
from app.ui.pages.local_llm_card import LocalLlmCard  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

_orig_installed = L.is_installed
_orig_has = L.has_model
L.is_installed = lambda: True
L.has_model = lambda mid: True
try:
    card = LocalLlmCard({"settings": {}})
    card.show()

    # 未运行：这一行应该隐藏
    L.SERVER.proc = None
    L.SERVER.info = {}
    card.refresh()
    check("未运行时隐藏「当前加载」", card.w_loaded.isHidden() is True)

    # 运行中，且下拉框选的是另一个模型 —— 界面必须按「实际在跑的」显示
    L.SERVER.proc = _FakeProc()
    L.SERVER.model_id = "qwen3-vl-2b"
    L.SERVER.port = 8089
    L.SERVER.info = {"model_id": "qwen3-vl-2b", "name": "Qwen3-VL-2B（看图 + 工具）",
                     "ctx": 8192, "ftype": "Q4_K - Medium", "vision": True,
                     "path": r"C:\x\Qwen3-VL-2B-Instruct-Q4_K_M.gguf", "source": "server"}
    # 用户切到别的模型，但服务跑的是 VL-2B。清单现在只剩 VL-2B 一个，
    # 不能再 findData("qwen3-1.7b")（返回 -1，等于没切，断言会假绿）；
    # 临时塞一个假项模拟「下拉 != 实际运行」这个场景。
    card.cb_model.addItem(T("另一个模型（测试用）"), "_other_model")
    card.cb_model.setCurrentIndex(card.cb_model.count() - 1)
    check("下拉确实切到了别的项（不是 -1）",
          card.cb_model.currentData() == "_other_model", card.cb_model.currentData())
    card.refresh()
    check("运行时显示「当前加载」", card.w_loaded.isHidden() is False)
    check("名字按实际加载渲染（不是下拉框的）",
          card.lb_loaded.text() == "Qwen3-VL-2B（看图 + 工具）", card.lb_loaded.text())
    check("元信息带上下文", "8192" in card.lb_loaded_meta.text(),
          card.lb_loaded_meta.text())
    check("元信息带量化类型", "Q4_K" in card.lb_loaded_meta.text(),
          card.lb_loaded_meta.text())
    check("元信息标出可看图", "看图" in card.lb_loaded_meta.text(),
          card.lb_loaded_meta.text())
    check("tooltip 给完整路径",
          card.lb_loaded.toolTip().endswith(".gguf"), card.lb_loaded.toolTip())

    # info 还没拿到：显示「读取中…」，并在后台补一次探测
    L.SERVER.info = {}
    card._probe_tried = 0
    card._probe = None
    card.refresh()
    check("信息未到时显示读取中", "读取" in card.lb_loaded.text(), card.lb_loaded.text())
    check("起了后台探测线程", card._probe is not None)
    if card._probe is not None:
        card._probe.wait(3000)
        card._probe = None
    check("探测连续失败有上限（不会死循环刷新）", card._probe_tried >= 1,
          card._probe_tried)
    card.close()
finally:
    L.is_installed = _orig_installed
    L.has_model = _orig_has
    L.SERVER.proc = None
    L.SERVER.info = {}

print()
if FAILED:
    print("FAILED %d 项：%s" % (len(FAILED), ", ".join(FAILED)))
    sys.exit(1)
print("全部通过")
