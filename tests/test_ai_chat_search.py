# -*- coding: utf-8 -*-
"""AI 页会话检索回归（2026-11-13）

需求：会话多了找不回来——列表只显示标题前 24 字。补搜索框（标题 + 首条消息 +
工作台设定）和「仅当前实例」筛选。

关键行为：
  · 搜索只重渲染，不重复读磁盘（list_chats 要遍历所有 json）
  · 打字时**不能改变 self._chat_id**，否则用户一输入就被强制切会话
  · 「仅当前实例」只排除明确绑到别的实例的对话；没绑定的照常显示

用法：cd F:/ComfyHub && .venv_build/Scripts/python tests/test_ai_chat_search.py
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TMP = tempfile.mkdtemp(prefix="ch_search_")
os.environ["COMFYHUB_CHAT_DIR"] = os.path.join(_TMP, "chats")
os.environ["COMFYHUB_SKILL_DIR"] = os.path.join(_TMP, "skills")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from app import ai_chat_store  # noqa: E402
from app.ui.pages.ai_page import AiPage  # noqa: E402

PASS, FAIL = 0, 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  " + name)
    else:
        FAIL += 1
        print(" FAIL " + name + ("  ← " + str(detail) if detail else ""))


INST_A = {"id": "i1", "name": "实例甲", "port": 8188,
          "comfyui_path": "F:/A", "python_path": ""}
INST_B = {"id": "i2", "name": "实例乙", "port": 8189,
          "comfyui_path": "F:/B", "python_path": ""}


class _MW:
    def __init__(self):
        self.cfg = {"instances": [INST_A, INST_B], "settings": {}}

    def current_inst(self):
        return INST_A


def main():
    # 三个会话：分别绑定 A / 绑定 B / 不绑定
    ai_chat_store.save("c1", [{"role": "user", "content": "生成赛博朋克城市夜景"},
                              {"role": "assistant", "content": "好的"}],
                       profile={"inst_id": "i1"})
    ai_chat_store.save("c2", [{"role": "user", "content": "帮我看看下载失败的日志"},
                              {"role": "assistant", "content": "收到"}],
                       profile={"inst_id": "i2", "workflow": "写实出图"})
    ai_chat_store.save("c3", [{"role": "user", "content": "调色板偏黄怎么改"},
                              {"role": "assistant", "content": "改白平衡"}])

    page = AiPage({"_MW": 1}, _MW())
    page.resize(1200, 800)
    page.show()
    app.processEvents()

    print("== A. 基础渲染 ==")
    page.ed_chat_search.clear()
    page.ck_chat_only_cur.setChecked(False)
    page._reload_chat_list()
    app.processEvents()
    check("三个会话都列出", page.lst_chat.count() == 3, page.lst_chat.count())
    check("列表缓存已填充", len(page._chats_all) == 3, len(page._chats_all))
    items = [page.lst_chat.item(i) for i in range(page.lst_chat.count())]
    tips = " ".join(it.toolTip() for it in items)
    check("tooltip 带首条消息（标题只有 24 字）", "下载失败的日志" in tips, tips[:120])

    print("== B. 关键词搜索 ==")
    page.ed_chat_search.setText("赛博")
    app.processEvents()
    check("标题命中 → 1 条", page.lst_chat.count() == 1, page.lst_chat.count())
    check("命中的是 c1",
          page.lst_chat.item(0).data(0x0100) == "c1",
          page.lst_chat.item(0).data(0x0100))

    page.ed_chat_search.setText("日志")
    app.processEvents()
    check("首条消息命中 → 1 条", page.lst_chat.count() == 1, page.lst_chat.count())

    page.ed_chat_search.setText("写实出图")
    app.processEvents()
    check("工作流设定也能搜到", page.lst_chat.count() == 1, page.lst_chat.count())

    page.ed_chat_search.setText("一定不存在的词")
    app.processEvents()
    check("无命中 → 0 条", page.lst_chat.count() == 0, page.lst_chat.count())

    print("== C. 搜索期间不能偷偷切会话 ==")
    page._chat_id = "c3"
    page.ed_chat_search.setText("赛博")     # c3 不匹配，会被过滤掉
    app.processEvents()
    check("当前会话被过滤掉但不改 _chat_id", page._chat_id == "c3", page._chat_id)

    print("== D. 仅当前实例 ==")
    page.ed_chat_search.clear()
    page.ck_chat_only_cur.setChecked(True)
    app.processEvents()
    ids = [page.lst_chat.item(i).data(0x0100)
           for i in range(page.lst_chat.count())]
    check("排除绑到别的实例的会话（c2 绑定 i2）", "c2" not in ids, ids)
    check("绑当前实例的保留（c1）", "c1" in ids, ids)
    check("没设实例的仍显示（c3）", "c3" in ids, ids)
    check("总数 2", len(ids) == 2, ids)

    page.ck_chat_only_cur.setChecked(False)
    app.processEvents()
    check("取消勾选恢复 3 条", page.lst_chat.count() == 3, page.lst_chat.count())

    print("== E. 搜索不反复读磁盘 ==")
    calls = {"n": 0}
    _orig = ai_chat_store.list_chats

    def counting():
        calls["n"] += 1
        return _orig()

    ai_chat_store.list_chats = counting
    try:
        page.ed_chat_search.setText("赛")
        page.ed_chat_search.setText("赛博")
        page.ed_chat_search.setText("赛博朋")
        app.processEvents()
        check("连续输入 3 次不触发读盘", calls["n"] == 0, calls["n"])
        page._reload_chat_list()
        check("_reload_chat_list 才读一次盘", calls["n"] == 1, calls["n"])
    finally:
        ai_chat_store.list_chats = _orig

    page.close()
    print("\nPASS %d / FAIL %d" % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
