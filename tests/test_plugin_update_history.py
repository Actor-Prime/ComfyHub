# -*- coding: utf-8 -*-
"""T03 插件更新历史回归（纯模块 + UpdateAllWorker 记账 + 弹窗渲染；零环境要求）

覆盖（设计 §7-T03 验收）：
1. begin/record/finish 批次骨架与字段（含 result 归一）
2. update_history.json 落盘：新在前、按实例分组隔离、每实例 ≤20 批裁剪
3. 文件损坏/非 dict → 当空自愈，不阻断；写失败不抛（仅 log_exc）
4. UpdateAllWorker 记账（桩 git）：旧/新 commit、ok/up_to_date/fail、
   单插件 action=update、inst_id 空不记账
5. UpdateHistoryDialog 渲染：批次树、回滚按钮三态（可用/已在该版本/无历史）
6. 接线：工具栏按钮、⚠ 悬停提示、切版本暂勿更新提示、switch_version 记账

用法：APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen python tests/test_plugin_update_history.py
"""
import json
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from _qa_exit import clean_exit      # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS  " if cond else "FAIL  ") + name
          + (f"  [{detail}]" if detail and not cond else ""))


# ---- 历史文件隔离到临时目录（绝不碰真实 %APPDATA%） ----
import app.plugin_update_history as puh    # noqa: E402

TMP = tempfile.mkdtemp(prefix="puh_test_")
HIST = os.path.join(TMP, "update_history.json")
puh.path = lambda inst_id="": HIST

# ------------------------------------------------ 1. 批次骨架与字段
b = puh.begin_batch("inst_a", "update_all")
check("1a 骨架 id/ts/action/plugins",
      b["id"].startswith("b_") and b["ts"] and b["action"] == "update_all"
      and b["plugins"] == [], b)
check("1b 非法 action 回落 update",
      puh.begin_batch("inst_a", "hack;drop")["action"] == "update")
check("1c 不同批次 id 唯一",
      puh.begin_batch("inst_a", "update")["id"] != b["id"])

puh.record_plugin(b, "Plug", "F:/x/plug", "aaa1111", "main", "bbb2222", "ok")
puh.record_plugin(b, "坏插件", "F:/x/bad", "", "", "", "fail")
puh.record_plugin(b, "怪结果", "F:/x/w", "c1", "main", "c2", "weird-result")
check("2a 字段齐全",
      b["plugins"][0] == {"name": "Plug", "dir": "F:/x/plug", "branch": "main",
                          "old": "aaa1111", "new": "bbb2222", "result": "ok"},
      b["plugins"][0])
check("2b 空值兜底空串", b["plugins"][1]["old"] == ""
      and b["plugins"][1]["new"] == "")
check("2c 非法 result 归一 fail",
      b["plugins"][2]["result"] == "fail", b["plugins"][2]["result"])

# ------------------------------------------------ 3. 落盘 / 分组 / 裁剪
puh.finish_batch("inst_a", b)
check("3a 文件已写盘", os.path.isfile(HIST))
with open(HIST, encoding="utf-8") as f:
    disk = json.load(f)
check("3b schema version/instances",
      disk.get("version") == 1 and isinstance(disk.get("instances"), dict))
check("3c load 返回该批次", puh.load("inst_a")
      and puh.load("inst_a")[0]["id"] == b["id"])
check("3d 其它实例不受影响", puh.load("inst_b") == [])

b_b = puh.begin_batch("inst_b", "rollback")
puh.finish_batch("inst_b", b_b)
check("3e 实例分组隔离",
      len(puh.load("inst_a")) == 1 and len(puh.load("inst_b")) == 1
      and puh.load("inst_b")[0]["id"] == b_b["id"])

# 新在前 + 20 批裁剪（发 25 批）
for i in range(25):
    nb = puh.begin_batch("inst_a", "update")
    nb["mark"] = i
    puh.finish_batch("inst_a", nb)
lst = puh.load("inst_a")
check("3f 每实例保留 ≤20 批", len(lst) == 20, len(lst))
check("3g 新在前（mark=24 在头部）", lst[0].get("mark") == 24,
      lst[0].get("mark"))
check("3h 先进先出（旧批次被淘汰）",
      all(isinstance(x.get("mark"), int) and x["mark"] >= 5 for x in lst),
      [x.get("mark") for x in lst])

# ------------------------------------------------ 4. 损坏自愈 / 写失败
with open(HIST, "w", encoding="utf-8") as f:
    f.write("{ not json !!!")
check("4a 损坏 → load 当空", puh.load("inst_a") == [])
nb = puh.begin_batch("inst_c", "update")
puh.finish_batch("inst_c", nb)          # 损坏后照常重建，不抛
check("4b 损坏后 finish_batch 正常重建",
      puh.load("inst_c")[0]["id"] == nb["id"])
with open(HIST, "w", encoding="utf-8") as f:
    json.dump([1, 2, 3], f)             # 合法 JSON 但不是 dict
check("4c 非 dict 结构当空", puh.load("inst_c") == [])

# 写失败：把路径指到「文件里的子目录」→ makedirs 必败，finish_batch 不许抛
BLOCKER = os.path.join(TMP, "blocker")
with open(BLOCKER, "w", encoding="utf-8") as f:
    f.write("x")
real_path = puh.path
puh.path = lambda inst_id="": os.path.join(BLOCKER, "sub", "h.json")
raised = False
try:
    puh.finish_batch("inst_w", puh.begin_batch("inst_w", "update"))
except Exception:                       # noqa: BLE001
    raised = True
puh.path = real_path
check("4d 写失败不抛（仅 log_exc）", not raised)

# prune 显式裁剪
for i in range(8):
    puh.finish_batch("inst_p", puh.begin_batch("inst_p", "update"))
puh.prune("inst_p", keep=3)
check("4e prune 裁到 keep", len(puh.load("inst_p")) == 3,
      len(puh.load("inst_p")))

# ------------------------------------------------ 5. UpdateAllWorker 记账（桩 git）
from PySide6.QtWidgets import QApplication     # noqa: E402

app = QApplication.instance() or QApplication([])

import app.instance as inst_lib                # noqa: E402
from app.ui.pages.plugins_page import UpdateAllWorker   # noqa: E402

_REAL_INFO = inst_lib.git_repo_info
_REAL_PULL = inst_lib.git_pull_dir

# 每个假仓库：git_repo_info 两次调用（pull 前/后）返回递增 commit
_PLAN = {
    "r1": {"commits": ["old1", "new1"], "pull": (True, "Updating a1..a2")},
    "r2": {"commits": ["old2", "new2"], "pull": (False, "网络错误")},
    "r3": {"commits": ["same3", "same3"], "pull": (True, "已是最新")},
}
_state = {}


def _fake_info(repo):
    st = _state.setdefault(repo, {"n": 0})
    i = min(st["n"], len(_PLAN[repo]["commits"]) - 1)
    st["n"] += 1
    return {"branch": "main", "commit": _PLAN[repo]["commits"][i],
            "date": "2026-12-08"}


def _fake_pull(repo):
    return _PLAN[repo]["pull"]


inst_lib.git_repo_info = _fake_info
inst_lib.git_pull_dir = _fake_pull
try:
    _state.clear()
    w = UpdateAllWorker([("Plug1", "r1"), ("Plug2", "r2"), ("Plug3", "r3")],
                        "inst_w")
    w.run()                              # 同步跑，不 start()（避开事件循环）
    lst = puh.load("inst_w")
    check("5a 更新批次已入册", len(lst) == 1, len(lst))
    batch = lst[0] if lst else {}
    check("5b 多插件 action=update_all", batch.get("action") == "update_all",
          batch.get("action"))
    plugs = {p["name"]: p for p in batch.get("plugins", [])}
    check("5c ok：旧/新 commit 抓全",
          plugs.get("Plug1", {}).get("old") == "old1"
          and plugs.get("Plug1", {}).get("new") == "new1"
          and plugs.get("Plug1", {}).get("result") == "ok",
          plugs.get("Plug1"))
    check("5d fail：result=fail 且 new 置空",
          plugs.get("Plug2", {}).get("result") == "fail"
          and plugs.get("Plug2", {}).get("new") == "",
          plugs.get("Plug2"))
    check("5e 已是最新 → up_to_date",
          plugs.get("Plug3", {}).get("result") == "up_to_date",
          plugs.get("Plug3"))

    _state.clear()
    w2 = UpdateAllWorker([("Plug1", "r1")], "inst_w2")
    w2.run()
    check("5f 单插件 action=update",
          puh.load("inst_w2")[0].get("action") == "update",
          puh.load("inst_w2")[0].get("action") if puh.load("inst_w2") else None)

    _state.clear()
    before = len(puh.load("inst_w"))
    w3 = UpdateAllWorker([("Plug1", "r1")], "")   # 空 inst_id 不记账
    w3.run()
    check("5g inst_id 空 → 不记账", len(puh.load("inst_w")) == before)
finally:
    inst_lib.git_repo_info = _REAL_INFO
    inst_lib.git_pull_dir = _REAL_PULL

# ------------------------------------------------ 6. 弹窗渲染（三态回滚按钮）
from app.ui.plugin_history_dialog import (   # noqa: E402
    UpdateHistoryDialog, _ACTION_ZH, _RESULT_ZH)

check("6a 动作表齐全",
      set(_ACTION_ZH) == {"update_all", "update", "rollback", "switch_version"},
      _ACTION_ZH)
check("6b 结果表齐全",
      set(_RESULT_ZH) == {"ok", "up_to_date", "fail", "rolled_back",
                          "switched"}, _RESULT_ZH)

# 造历史：三插件分别对应「可回滚 / 已在该版本 / 无历史」
puh.path = lambda inst_id="": os.path.join(TMP, "dlg_hist.json")
hist_batch = puh.begin_batch("inst_d", "update_all")
puh.record_plugin(hist_batch, "可回滚", "d1", "aaaa111", "main", "bbbb222", "ok")
puh.record_plugin(hist_batch, "已在该版本", "d2", "cccc333", "main", "dddd444", "ok")
puh.record_plugin(hist_batch, "无历史", "d3", "", "", "", "fail")
puh.finish_batch("inst_d", hist_batch)

_info_calls = {"d1": "current1", "d2": "cccc333", "d3": ""}
inst_lib.git_repo_info = lambda repo: {
    "branch": "main", "commit": _info_calls.get(repo, ""), "date": ""}
try:
    dlg = UpdateHistoryDialog("inst_d")
    tops = [dlg.tree.topLevelItem(i)
            for i in range(dlg.tree.topLevelItemCount())]
    check("6c 批次顶层一行", len(tops) == 1, len(tops))
    check("6d 顶层标题含动作中文",
          tops and "更新全部" in tops[0].text(0), tops[0].text(0) if tops else "")
    children = [tops[0].child(i) for i in range(tops[0].childCount())]
    check("6e 三个插件子项", len(children) == 3, len(children))
    btns = [dlg.tree.itemWidget(c, 3) for c in children]
    check("6f 可回滚 → 按钮可用", btns[0] is not None and btns[0].isEnabled())
    check("6g 已在该版本 → 禁用+提示",
          btns[1] is not None and not btns[1].isEnabled()
          and btns[1].toolTip() == "当前已是该版本",
          btns[1].toolTip() if btns[1] else None)
    check("6h 无历史 → 禁用+提示",
          btns[2] is not None and not btns[2].isEnabled()
          and btns[2].toolTip() == "无可用历史 commit",
          btns[2].toolTip() if btns[2] else None)
    check("6i 结果徽标中文", children[0].text(2) == "已更新",
          children[0].text(2))
    check("6j 旧→新 列", children[0].text(1) == "aaaa111 → bbbb222",
          children[0].text(1))
    dlg.close()
finally:
    inst_lib.git_repo_info = _REAL_INFO
    puh.path = lambda inst_id="": HIST

# ------------------------------------------------ 7. 接线（源码级）
import inspect                           # noqa: E402
from app.ui.pages import plugins_page as pg    # noqa: E402

src = inspect.getsource(pg)
check("7a 工具栏「📋 更新记录」按钮", "📋 更新记录" in src)
check("7b ⚠ 悬停补回滚提示",
      "若刚更新过，可到「📋 更新记录」回滚最近一次更新" in src)
check("7c 切版本暂勿更新提示",
      "切换后暂勿点更新（会把版本拉回最新）" in src)
check("7d switch_version 记账", '"switch_version"' in src)
check("7e _update_all 传 inst_id", 'UpdateAllWorker(repos, str(inst.get("id") or ""))' in src)

from app.i18n_en import EN_DICT          # noqa: E402
for key in ("📋 更新记录", "更新记录", "回滚", "回滚失败",
            "回滚后暂勿点更新（会把版本拉回最新）",
            "切换后暂勿点更新（会把版本拉回最新）",
            "若刚更新过，可到「📋 更新记录」回滚最近一次更新",
            "无可用历史 commit", "当前已是该版本", "已是最新"):
    check(f"7f i18n 键「{key}」", key in EN_DICT)

# ------------------------------------------------ 收尾
shutil.rmtree(TMP, ignore_errors=True)
bad = [n for n, ok, _ in RESULTS if not ok]
print()
print("test_plugin_update_history：%d/%d 通过"
      % (len(RESULTS) - len(bad), len(RESULTS)))
if bad:
    print("FAILED:")
    for n in bad:
        print("  - " + n)
clean_exit(1 if bad else 0)
