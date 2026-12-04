# -*- coding: utf-8 -*-
"""未保存修改拦截回归（2026-12 客户反馈「改了设置没点保存就关窗，改动没了」）

覆盖：
  A. 改动清单窗渲染：confirm_changes 仍然只有「取消 / 保存」两个按钮；
     ask_changes 多了「放弃修改」，且只有「确认保存」是默认 + accent。
  B. ask_changes 三态 save / discard / cancel；confirm_changes 仍返回 bool。
  C. 主窗拦截：切页（cancel 留在原页）、退出（save 落盘 / discard 回滚 / cancel 不关）、
     最小化到托盘**不拦**、「记住我的选择」固化后退出不拦。
  D. 设置页 save_pending 校验失败 → 返回原因 + 字段标红 + 配置不变。
  E. ComfyUI 页切实例前拦截：cancel 保留用户输入，discard 回滚，save 写回旧实例。
  F. 启动模式页切换模式前拦截：cancel 保留输入，discard 回滚到 profile.json。
  H. 三态 + 写盘失败（2026-12 QA）：
       · 第二层「保存确认框」点取消 → 留在原地、状态栏不报失败（不是 fail）
       · save_config 抛 OSError → 异常不逃出 closeEvent、窗口不关、状态栏给原因、
         配置回滚（不留半成品）、改动还在
       · 页面 save_pending 自己抛异常 → 主窗兜住，同样不关窗
  I. AI 配置库镜像键合并：改一次模型名只算 1 项（不是 3/6 项），
     而 `_save` 的保存确认框仍列全量。
  J. 实例页写盘失败 → 字段回滚、改动仍在。

用法：.venv_build/Scripts/python.exe tests/test_unsaved_guard.py
"""
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TMP = tempfile.mkdtemp(prefix="ch_unsaved_")
os.environ["APPDATA"] = os.path.join(_TMP, "AppData", "Roaming")
os.makedirs(os.environ["APPDATA"], exist_ok=True)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from _qa_exit import clean_exit      # noqa: E402

from PySide6.QtWidgets import (      # noqa: E402
    QApplication, QMessageBox, QPushButton,
)

app = QApplication([])

# 无人值守：所有消息框静默放行（拦截框另有专门的桩，见 patch_ask）
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.warning = staticmethod(lambda *a, **k: None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL'}  {name}"
          + (f"  [{detail}]" if detail and not cond else ""))


def pump(sec=0.3):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.02)


from app.ui import changes_dialog as cd        # noqa: E402

CHANGES = [("主题", "dark", "light"), ("关闭按钮行为", "ask", "close")]


# ---------------------------------------------------------------- A. 渲染
def _build_texts(**kw):
    dlg = cd._build_changes_dialog(None, "测试", CHANGES, kw.pop("save_label", "保存"),
                                   "以下是标题：", "以下是说明文字。", **kw)
    return dlg, [b.text() for b in dlg.findChildren(QPushButton)]


dlg, texts = _build_texts()
check("A1 confirm 框只有取消/保存（没有放弃修改）",
      "放弃修改" not in texts and "取消" in texts and "保存" in texts, texts)

dlg2, texts2 = _build_texts(save_label="确认保存", with_discard=True)
check("A2 ask 框三按钮齐全",
      "确认保存" in texts2 and "放弃修改" in texts2 and "取消" in texts2, texts2)
_b_ok = next(b for b in dlg2.findChildren(QPushButton) if b.text() == "确认保存")
_b_no = next(b for b in dlg2.findChildren(QPushButton) if b.text() == "放弃修改")
check("A3 确认保存=默认按钮+accent",
      _b_ok.isDefault() and bool(_b_ok.property("accent")), _b_ok.property("accent"))
check("A4 放弃修改=非默认非 accent",
      not _b_no.isDefault() and not bool(_b_no.property("accent")))


# ---------------------------------------------------------------- B. 三态
def run_with_click(click_text, ask=True, save_label="确认保存"):
    """替换成「自动点某个按钮」的 exec，不走真模态循环"""
    orig = cd._build_changes_dialog

    def _build(*a, **kw):
        dlg = orig(*a, **kw)

        def _exec():
            for b in dlg.findChildren(QPushButton):
                if b.text() == click_text:
                    b.click()
                    break
            return dlg.result()

        dlg.exec = _exec
        return dlg

    cd._build_changes_dialog = _build
    try:
        if ask:
            return cd.ask_changes(None, "测试", CHANGES, save_label)
        return cd.confirm_changes(None, "测试", CHANGES, save_label)
    finally:
        cd._build_changes_dialog = orig


check("B1 ask→确认保存 返回 save", run_with_click("确认保存") == "save")
check("B2 ask→放弃修改 返回 discard", run_with_click("放弃修改") == "discard")
check("B3 ask→取消 返回 cancel", run_with_click("取消") == "cancel")
check("B4 confirm→保存 返回 True",
      run_with_click("保存", ask=False, save_label="保存") is True)
check("B5 confirm→取消 返回 False",
      run_with_click("取消", ask=False, save_label="保存") is False)


# ---------------------------------------------------------------- C. 主窗
_ASK = {"n": 0, "act": "cancel"}


def patch_ask(act):
    """把拦截框换成「直接给结论」的桩，并数一下它被叫了几次"""
    def _stub(parent, title, changes, save_label="保存", tip=None):
        _ASK["n"] += 1
        _ASK["last"] = list(changes)
        return act
    cd.ask_changes = _stub


def patch_confirm(value):
    cd.confirm_changes = lambda *a, **k: value


from app.ui.main_window import MainWindow    # noqa: E402
from app.ui.nav import NAV                   # noqa: E402
from PySide6.QtGui import QCloseEvent        # noqa: E402

win = MainWindow()
win.show()
pump(0.3)
win.procs.stop_all = lambda: None
win._stop_watchers = lambda: None
_hidden = []
win._hide_to_tray = lambda: _hidden.append("tray")
try:
    win.settings_page.card_local.shutdown = lambda: None
except Exception:
    pass

sp = win.settings_page
win.goto(NAV.SETTINGS)
pump(0.3)
check("C0 初始不脏", not sp.is_dirty(), sp.unsaved_items())

_old_theme = str((win.cfg.get("settings") or {}).get("theme") or "")
_idx = next((i for i in range(sp.cb_theme.count())
             if sp.cb_theme.itemData(i) != sp.cb_theme.currentData()), -1)
sp.cb_theme.setCurrentIndex(_idx)
pump(0.35)          # 防抖 200ms 后底栏才更新
check("C1 改一项 → 判脏", sp.is_dirty(), sp.unsaved_items())
check("C2 底栏显示「● 1 项修改未保存」",
      "1" in sp.lb_saved.text() and "未保存" in sp.lb_saved.text(),
      sp.lb_saved.text())

# ---- 切页：cancel 留在原页，控件值不变 ----
_ask_n0 = _ASK["n"]
patch_ask("cancel")
win.nav.setCurrentRow(NAV.HOME)
pump(0.1)
check("C3 切页被拦（导航退回原页）",
      win.nav.currentRow() == NAV.SETTINGS
      and win.stack.currentWidget() is sp, win.nav.currentRow())
check("C4 切页被拦时控件值不变",
      sp.cb_theme.currentData() != _old_theme, sp.cb_theme.currentData())
check("C5 切页拦截确实弹了框", _ASK["n"] == _ask_n0 + 1)

# ---- 退出：cancel 不关窗 ----
ce = QCloseEvent()
win.closeEvent(ce)
check("C6 退出 cancel → 不关窗", not ce.isAccepted())

# ---- 退出：save → 落盘 + 关窗 ----
patch_ask("save")
patch_confirm(True)
ce = QCloseEvent()
win.closeEvent(ce)
check("C7 退出 save → 关窗", ce.isAccepted())
check("C8 退出 save → 主题已落盘",
      str((win.cfg.get("settings") or {}).get("theme") or "") == sp.cb_theme.currentData(),
      win.cfg.get("settings", {}).get("theme"))
check("C9 保存后不再脏", not sp.is_dirty(), sp.unsaved_items())

# ---- 退出：discard → 回滚控件 + 配置不变 ----
_prev_theme = str((win.cfg.get("settings") or {}).get("theme") or "")
_idx2 = next((i for i in range(sp.cb_theme.count())
              if sp.cb_theme.itemData(i) != sp.cb_theme.currentData()), -1)
sp.cb_theme.setCurrentIndex(_idx2)
pump(0.3)
check("C10 discard 前确实脏", sp.is_dirty())
patch_ask("discard")
ce = QCloseEvent()
win.closeEvent(ce)
check("C11 退出 discard → 关窗", ce.isAccepted())
check("C12 退出 discard → 控件回滚到 cfg 值",
      sp.cb_theme.currentData() == _prev_theme,
      f"{sp.cb_theme.currentData()} vs {_prev_theme}")
check("C13 退出 discard → 配置没被写",
      str((win.cfg.get("settings") or {}).get("theme") or "") == _prev_theme)
check("C14 discard 后不再脏、底栏不挂未保存",
      not sp.is_dirty() and "未保存" not in sp.lb_saved.text(), sp.lb_saved.text())

# ---- 最小化到托盘：不拦 ----
_idx3 = next((i for i in range(sp.cb_theme.count())
              if sp.cb_theme.itemData(i) != sp.cb_theme.currentData()), -1)
sp.cb_theme.setCurrentIndex(_idx3)
pump(0.3)
win.cfg.setdefault("settings", {})["close_behavior"] = "minimize"
_n_before = _ASK["n"]
_hidden.clear()
ce = QCloseEvent()
win.closeEvent(ce)
check("C15 最小化到托盘不弹未保存框", _ASK["n"] == _n_before, _ASK["n"] - _n_before)
check("C16 最小化到托盘照旧收进托盘", _hidden == ["tray"], _hidden)
check("C17 最小化后改动仍在（不丢）", sp.is_dirty())

# ---- 记住我的选择：退出跳过未保存检查 ----
win.cfg["settings"]["close_behavior"] = "close"
win.cfg["settings"]["close_remembered"] = True
_n_before = _ASK["n"]
ce = QCloseEvent()
win.closeEvent(ce)
check("C18 记住后退出不再弹未保存框", _ASK["n"] == _n_before, _ASK["n"] - _n_before)
check("C19 记住后退出直接关窗", ce.isAccepted())
win.cfg["settings"]["close_remembered"] = False

# ---- 设置页手动改下拉 → 清掉记住标记 ----
sp._on_close_behavior_changed()
check("C20 手动改下拉清掉记住标记",
      win.cfg["settings"].get("close_remembered") is False)

# ---- D. save_pending 校验失败 ----
sp.revert_pending()
pump(0.1)
_old_tools = str((win.cfg.get("settings") or {}).get("tools_dir") or "")
sp.ed_tools.setText("relative/dir")
_dstate, why = sp.save_pending()
check("D1 相对路径 → 保存失败并给出原因",
      _dstate == "fail" and "绝对路径" in str(why), (_dstate, why))
check("D2 失败字段标红",
      ("e8635a" in sp.ed_tools.styleSheet()
       or "cf4436" in sp.ed_tools.styleSheet()),   # 浅色主题会把 #e8635a 映射成 #cf4436
      sp.ed_tools.styleSheet())
check("D3 失败时不落盘",
      str((win.cfg.get("settings") or {}).get("tools_dir") or "") == _old_tools)
sp.revert_pending()

# ---- 底栏计数按「每个键一项」 ----
sp.ed_ghproxy.setText("https://ghproxy.net/")
sp.ed_gitproxy.setText("http://127.0.0.1:7890")
_idx4 = next((i for i in range(sp.cb_theme.count())
              if sp.cb_theme.itemData(i) != sp.cb_theme.currentData()), -1)
sp.cb_theme.setCurrentIndex(_idx4)
pump(0.35)
_n = len(sp.unsaved_changes())
check("E1 三个键 = 3 项（不合并）", _n == 3, sp.unsaved_items())
check("E2 底栏数字与项数一致",
      f" {_n} " in sp.lb_saved.text(), sp.lb_saved.text())
sp.revert_pending()
pump(0.1)
check("E3 放弃修改后底栏清零", not sp.is_dirty() and sp.lb_saved.text() == "",
      sp.lb_saved.text())


# ---------------------------------------------------------------- E. ComfyUI 切实例
class FakeProcs:
    def is_running(self, inst):
        return False

    def is_own(self, inst):
        return False

    def running_pids(self):
        return set()

    def get(self, inst):
        return None


class FakeMain:
    def __init__(self, cfg, insts):
        self.cfg = cfg
        self.insts = insts
        self.cur = insts[0]
        self.procs = FakeProcs()

    def current_inst(self):
        return self.cur

    def _sync_instances(self):
        pass


from app.ui.pages.comfyui_page import ComfyuiPage    # noqa: E402

_root = os.path.join(_TMP, "inst")
os.makedirs(os.path.join(_root, "models"), exist_ok=True)
inst_a = {"id": "ia", "name": "实例A", "comfyui_path": _root,
          "python_path": "python.exe", "port": 8188}
inst_b = {"id": "ib", "name": "实例B", "comfyui_path": _root,
          "python_path": "python.exe", "port": 8189}
cfg2 = {"instances": [inst_a, inst_b], "settings": {}}
fake = FakeMain(cfg2, [inst_a, inst_b])
page = ComfyuiPage(cfg2, fake)
pump(0.3)

page.sp_port.setValue(9999)
pump(0.35)
check("F1 改端口 → 判脏", page.is_dirty(), page.unsaved_items())
check("F2 底栏显示未保存", "未保存" in page.lb_dirty.text(), page.lb_dirty.text())

patch_ask("cancel")
fake.cur = inst_b
page.load_current()
pump(0.2)
check("F3 切实例 cancel → 表单没被重填", page.sp_port.value() == 9999, page.sp_port.value())
check("F4 切实例 cancel → 仍挂在实例A", page._loaded_inst_id == "ia", page._loaded_inst_id)

patch_ask("save")
patch_confirm(True)
fake.cur = inst_b
page.load_current()
pump(0.3)
check("F5 切实例 save → 写回实例A", int(inst_a.get("port") or 0) == 9999, inst_a.get("port"))
check("F6 切实例 save → 之后重填成实例B", page.sp_port.value() == 8189, page.sp_port.value())
check("F7 切实例 save → 不再脏", not page.is_dirty(), page.unsaved_items())

page.sp_port.setValue(7777)
pump(0.3)
patch_ask("discard")
fake.cur = inst_a
page.load_current()
pump(0.3)
check("F8 切实例 discard → 回滚成实例A的已存值", page.sp_port.value() == 9999,
      page.sp_port.value())
check("F9 实例B 未被写脏", int(inst_b.get("port") or 0) == 8189, inst_b.get("port"))


# ---------------------------------------------------------------- F. 启动模式切换
from app import profiles as PROF                # noqa: E402
from app.ui.pages.profiles_page import ProfilesPage  # noqa: E402

PROF_A = {"name": "A模式", "kernel_version": "k1", "deps_mode": "L1",
          "launch_mode": "auto", "port": 8300, "vram_mode": "自动",
          "args": "", "models_dir": "", "notes": "", "plugins": [], "workflows": []}
PROF_B = dict(PROF_A, name="B模式", port=8400)

_STORE = {"A模式": dict(PROF_A), "B模式": dict(PROF_B)}
_saved = []
PROF.load_profile = lambda name: (dict(_STORE[name]) if name in _STORE else None)
PROF.list_profiles = lambda *a, **k: [dict(v) for v in _STORE.values()]
PROF.save_profile = lambda p, **k: _saved.append(dict(p))

ppage = ProfilesPage({"instances": [], "settings": {}}, fake)
pump(0.4)
check("G1 列表加载出 2 个模式", ppage.tb.rowCount() == 2, ppage.tb.rowCount())
ppage.tb.selectRow(0)
pump(0.2)
check("G2 表单已填 A模式", ppage.sp_port.value() == 8300, ppage.sp_port.value())

ppage.sp_port.setValue(9999)
pump(0.35)
check("G3 改端口 → 判脏", ppage.is_dirty(), ppage.unsaved_items())

patch_ask("cancel")
ppage.tb.selectRow(1)
pump(0.2)
check("G4 切换模式 cancel → 选中行退回 A模式",
      ppage._current_name() == "A模式", ppage._current_name())
check("G5 切换模式 cancel → 表单仍是用户改过的值",
      ppage.sp_port.value() == 9999, ppage.sp_port.value())

patch_ask("discard")
ppage.tb.selectRow(1)
pump(0.3)
check("G6 切换模式 discard → 重填成 B模式", ppage.sp_port.value() == 8400,
      ppage.sp_port.value())
check("G7 discard 后不脏", not ppage.is_dirty(), ppage.unsaved_items())

ppage.sp_port.setValue(8123)
pump(0.3)
_saved.clear()
patch_ask("save")
ppage.tb.selectRow(0)
pump(0.3)
check("G8 切换模式 save → 写回 A模式", any(p.get("port") == 8123 for p in _saved), _saved)
check("G9 切换模式 save → 重填成 B模式", ppage.sp_port.value() == 8300, ppage.sp_port.value())


# ================================================================ H. 三态 + 写盘失败
# 2026-12 QA 抓到的三件事都在这一节：
#   · 「第二层保存确认框点取消」被当成保存失败（P2）
#   · save_config 抛 OSError 时异常冲出 closeEvent → 窗口照关、改动丢失（P1）
#   · save_pending 自己抛异常时的兜底（P1 的另一半）
print("\n=== H. 三态 + 写盘失败（P1/P2）")

import app.ui.pages.settings_page as SP_MOD        # noqa: E402
import app.ui.pages.comfyui_page as CM_MOD         # noqa: E402


def kick_dirty(page_obj, combo):
    """把下拉切到另一个值，制造一个「必存」的改动（并等防抖刷底栏）"""
    idx = next((i for i in range(combo.count())
                if combo.itemData(i) != combo.currentData()), -1)
    combo.setCurrentIndex(idx)
    pump(0.3)
    return combo.currentData()


def boom(*_a, **_k):
    raise OSError(28, "磁盘已满")


# ---- H1~H4：第二层「保存确认框」点取消 = 不是失败 ----
try: page.revert_pending()          # 先把别的页清干净（closeEvent 的 scope=all）
except Exception:                   # noqa: BLE001
    pass
try: ppage.revert_pending()
except Exception:                   # noqa: BLE001
    pass
sp.revert_pending()
pump(0.2)

_theme_new = kick_dirty(sp, sp.cb_theme)
check("H1 制造脏状态", sp.is_dirty(), sp.unsaved_items())
win.statusBar().clearMessage()
patch_ask("save")                   # 第一层：确认保存
patch_confirm(False)                # 第二层：保存确认框点「取消」
ce = QCloseEvent()
win.closeEvent(ce)
check("H2 第二层取消 → 不关窗", not ce.isAccepted())
check("H3 第二层取消 → 状态栏不报「保存失败」",
      "保存失败" not in win.statusBar().currentMessage(),
      win.statusBar().currentMessage())
check("H4 第二层取消 → 改动还在", sp.is_dirty() and sp.cb_theme.currentData() == _theme_new)
_state, _why = sp.save_pending()    # 直接调，看返回语义
check("H5 save_pending 第二层取消 → (cancel, 已取消保存)",
      _state == "cancel" and "取消" in str(_why), (_state, _why))

# ---- H6~H10：写盘失败（P1）----
_orig_sp_save = SP_MOD.save_config
_cfg_theme_before = str((win.cfg.get("settings") or {}).get("theme") or "")
SP_MOD.save_config = boom
try:
    patch_ask("save")
    patch_confirm(True)
    win.statusBar().clearMessage()
    ce = QCloseEvent()
    _escaped = None
    try:
        win.closeEvent(ce)
    except Exception as e:          # noqa: BLE001 - 这里绝不该抛
        _escaped = e
    check("H6 写盘异常的异常没逃出 closeEvent", _escaped is None, repr(_escaped))
    check("H7 写盘失败 → 窗口没关（不静默丢改动）", not ce.isAccepted())
    _msg = win.statusBar().currentMessage()
    # 打这一行是给「P1 写盘失败」留证据：状态栏到底说了什么，别只看断言
    print("     状态栏（写盘失败）：" + _msg)
    check("H8 状态栏给出去处", ("保存失败" in _msg) and ("写入配置失败" in _msg), _msg)
    check("H9 配置未变（内存已回滚，没留半成品）",
          str((win.cfg.get("settings") or {}).get("theme") or "") == _cfg_theme_before,
          (win.cfg.get("settings") or {}).get("theme"))
    check("H10 改动还在（控件仍是新值 + 仍判脏）",
          sp.cb_theme.currentData() == _theme_new and sp.is_dirty(),
          (sp.cb_theme.currentData(), sp.unsaved_items()))
    _state2, _why2 = sp.save_pending()      # 直接调，看返回语义
    check("H11 save_pending 写盘失败 → (fail, 写入配置失败：…)",
          _state2 == "fail" and "写入配置失败" in str(_why2), (_state2, _why2))
finally:
    SP_MOD.save_config = _orig_sp_save

# ---- H12：页面自己抛异常（P1 的另一半：main_window 兜底）----
_orig_pending = sp.save_pending
sp.save_pending = lambda: (_ for _ in ()).throw(RuntimeError("页面内部炸了"))
try:
    patch_ask("save")
    win.statusBar().clearMessage()
    ce = QCloseEvent()
    _escaped2 = None
    try:
        win.closeEvent(ce)
    except Exception as e:          # noqa: BLE001
        _escaped2 = e
    check("H12 save_pending 抛异常 → 不逃出 closeEvent", _escaped2 is None, repr(_escaped2))
    check("H13 save_pending 抛异常 → 仍不关窗", not ce.isAccepted())
    check("H14 save_pending 抛异常 → 状态栏报「保存时出错」",
          "保存时出错" in win.statusBar().currentMessage(),
          win.statusBar().currentMessage())
finally:
    sp.save_pending = _orig_pending

sp.revert_pending()
pump(0.15)
check("H15 收尾回滚后不脏", not sp.is_dirty(), sp.unsaved_items())

# ---- I. AI 镜像键合并（P2：同一份数据只算 1 项）----
print("\n=== I. AI 配置库镜像键合并（P2）")
_SET = win.cfg.setdefault("settings", {})
_PROF1 = {"id": "ap1", "name": "DeepSeek", "provider": "deepseek",
          "base_url": "https://api.deepseek.com", "api_key": "sk-test",
          "model": "deepseek-chat", "think": "mid", "max_tokens": 2048}
_SET["ai_profiles"] = [dict(_PROF1)]
_SET["ai_active"] = "ap1"
sp.revert_pending()                 # 控件/内存与配置对齐，基线重算
pump(0.2)
check("I0 对齐后不脏", not sp.is_dirty(), sp.unsaved_items())

# 改「生效中」那条的模型名：同一份数据会同时改动 ai_profiles + 6 个镜像键
sp._profs[0]["model"] = "deepseek-reasoner"
sp._ai_refresh()
pump(0.3)
_full = sp._dirty_pairs()           # 保存确认框用的全量口径
_labels_full = [str(p[0]) for p in _full]
_uns = sp.unsaved_changes()         # 未保存提示用的合并口径
_labels = [str(p[0]) for p in _uns]
check("I1 全量口径仍然列出镜像键（_save 的确认框不受影响）",
      set(_labels_full) >= {sp._SAVE_LABELS["ai_profiles"],
                            sp._SAVE_LABELS["ai_model"]}, _labels_full)
check("I2 未保存口径只剩 1 项（ai_profiles）",
      len(_uns) == 1 and _labels == [sp._SAVE_LABELS["ai_profiles"]], _labels)
check("I3 底栏数字与提示项数一致（不是 3 也不是 6）",
      " 1 " in sp.lb_saved.text() and "未保存" in sp.lb_saved.text(),
      sp.lb_saved.text())
check("I4 清单里没有 API Key / 模型名 / 服务商 这些镜像行",
      not any(k in _labels for k in ("API Key", "模型名", "AI 服务商", "接口地址")),
      _labels)

# 再模拟「切换生效模型」：ai_active 变了 → 只留「当前模型」一行（选择权不是镜像值）
sp._profs.append({"id": "ap2", "name": "Qwen", "provider": "dashscope",
                  "base_url": "https://dashscope.aliyuncs.com",
                  "api_key": "sk-test2", "model": "qwen-max",
                  "think": "off", "max_tokens": 4000})
sp._ai_active = "ap2"
sp._ai_refresh()
pump(0.3)
_labels2 = [str(p[0]) for p in sp.unsaved_changes()]
check("I5 切换生效模型 → 只留「配置列表 + 当前模型」两行",
      set(_labels2) == {sp._SAVE_LABELS["ai_profiles"],
                        sp._SAVE_LABELS["ai_active"]}, _labels2)
check("I6 合并后仍然判脏", sp.is_dirty(), sp.unsaved_items())
sp.revert_pending()
pump(0.15)
check("I7 回滚后不脏、底栏清零", not sp.is_dirty() and sp.lb_saved.text() == "",
      sp.lb_saved.text())

# ---- J. 实例页写盘失败：字段要回滚 ----
print("\n=== J. 实例页写盘失败回滚")
_orig_cm_save = CM_MOD.save_config
page.sp_port.setValue(9877)
pump(0.3)
check("J0 制造脏状态", page.is_dirty(), page.unsaved_items())
_port_before = int(inst_a.get("port") or 0)
CM_MOD.save_config = boom
try:
    patch_confirm(True)
    _jstate, _jwhy = page.save_pending()
finally:
    CM_MOD.save_config = _orig_cm_save
check("J1 返回 (fail, 写入配置失败：…)", _jstate == "fail" and "写入配置失败" in str(_jwhy),
      (_jstate, _jwhy))
check("J2 实例字段已回滚（没留半成品）",
      int(inst_a.get("port") or 0) == _port_before, inst_a.get("port"))
check("J3 改动还在（底栏仍会提示，且写明这次没存上）",
      page.is_dirty() and ("未保存" in page.lb_dirty.text()
                           or "保存失败" in page.lb_dirty.text()), page.lb_dirty.text())
page.revert_pending()
pump(0.15)
check("J4 回滚后不脏", not page.is_dirty(), page.unsaved_items())

print()
_total = len(RESULTS)
_bad = [r for r in RESULTS if not r[1]]
print("=" * 60)
print(f"未保存拦截回归：{_total - len(_bad)}/{_total} 通过")
for nm, _ok, det in _bad:
    print(f"  FAIL {nm}  [{det}]")
sys.stdout.flush()
clean_exit(1 if _bad else 0)
