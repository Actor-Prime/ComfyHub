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
  K. 真实鼠标点击导航 + 真实模态框（不打桩 ask_changes）：2026-12 客户反馈的
     「点工具台→取消后左侧高亮停在工具台」只有真 press/release 才复现，老的
     C3 用 setCurrentRow 走不到这条路径。K1 取消（本 Bug 验收点，current /
     selection / stack 三者都要回设置页）、K2 放弃修改、K3 确认保存（含第二层
     「保存并继续」）、K4 延迟窗口里连点两个目标只弹 1 个框、K5 程序内 goto
     与点导航同一条延迟通道（返回时仍停原页、pump 一轮才生效；源页脏时同样
     被 1 个框拦住）。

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


# ================================================================ K. 真实鼠标点击导航 + 真实模态框
# 2026-12 客户反馈的「取消后左侧高亮停在工具台」，只有**真点鼠标**才复现：
# QListWidget 在 mousePress 里就把 current 改掉，selection 要等 mouseRelease 才跟上。
# 上面 C3 用 setCurrentRow 直接改 current，走不到「press → 模态框 → 取消 → release
# 覆盖」这条路径，所以这个 Bug 从老用例里漏了过去（这是本节存在的全部理由）。
#
# 本节两条铁律：
#   1. 必须走 QTest.mouseClick（真 press/release），不能 figure 成 setCurrentRow；
#   2. 必须用**真**的 ask_changes / confirm_changes（不打桩）：模态框跑在 exec()
#      的嵌套事件循环里，靠 QTimer 轮询 activeModalWidget() 去找按钮点掉；
#      handler 里绝不写阻塞式 pump 死循环 —— 那会和嵌套循环互相卡死。
#      点击器同时充当兜底：任何没排到按钮的框一律按「取消」/reject 关掉，
#      所以即使产品代码弹出意外框，pump() 也不会被永久卡住。
print("\n=== K. 真实鼠标点击导航 + 真实模态框")

import importlib                                     # noqa: E402
from PySide6.QtCore import Qt, QTimer                # noqa: E402
from PySide6.QtTest import QTest                     # noqa: E402
from PySide6.QtWidgets import QDialog                # noqa: E402

# C~J 节把 ask_changes / confirm_changes 换成了桩，这里必须还原成真实现
# ⚠ 注意：reload 之后 C~J 打的桩**全部失效**（cd.ask_changes / confirm_changes /
# _build_changes_dialog 都换成了真函数）。本节要的就是真模态框；但将来若有人在
# K 节**之后**再加依赖打桩的用例，必须自己重新 patch_ask(...) / patch_confirm(...)，
# 别指望前面 C~J 的桩还在 —— 否则会弹出真模态框，把用例挂死。
cd = importlib.reload(cd)
check("K0a 已还原真实的 changes_dialog（不是桩）",
      getattr(cd.ask_changes, "__name__", "") == "ask_changes"
      and getattr(cd.confirm_changes, "__name__", "") == "confirm_changes",
      (getattr(cd.ask_changes, "__name__", "?"),
       getattr(cd.confirm_changes, "__name__", "?")))

_MODAL = {"queue": [], "log": [], "alive": False}


def _click_modal(dlg):
    """按「期望队列」点掉一个模态框；没排到就按「取消」/reject —— 绝不放它卡住事件循环"""
    want = _MODAL["queue"].pop(0) if _MODAL["queue"] else ""
    btns = {b.text(): b for b in dlg.findChildren(QPushButton)}
    if want and want in btns:
        _MODAL["log"].append((dlg.windowTitle(), want))
        btns[want].click()
        return
    for alt in ("取消", "关闭", "确定"):
        if alt in btns:
            _MODAL["log"].append((dlg.windowTitle(), "!" + alt))
            btns[alt].click()
            return
    _MODAL["log"].append((dlg.windowTitle(), "!reject"))
    dlg.reject()


def _modal_tick():
    """轮询当前模态框（跑在 exec() 的嵌套事件循环里，点完立刻返回，不做阻塞等待）"""
    if not _MODAL["alive"]:
        return
    try:
        dlg = QApplication.activeModalWidget()
        if isinstance(dlg, QDialog):
            _click_modal(dlg)
    finally:
        if _MODAL["alive"]:
            QTimer.singleShot(25, _modal_tick)


def expect_modals(*texts):
    """声明本轮点导航时期望看到的框（按出现顺序给出要点的按钮文本）"""
    _MODAL["queue"] = list(texts)
    _MODAL["log"] = []


def modal_log():
    return list(_MODAL["log"])


def wait_modal(n=1, sec=4.0):
    """等最多 sec 秒到「见过的模态框 ≥ n 个」，再把后续的切页/落盘跑完

    超时**不**死等：到点就返回，由调用方按 log 判失败并打诊断。
    """
    t0 = time.time()
    while time.time() - t0 < sec and len(_MODAL["log"]) < n:
        app.processEvents()
        time.sleep(0.02)
    pump(0.2)          # 收尾：让 exec() 的嵌套循环退出、_flush_nav 里的切页跑完
    return list(_MODAL["log"])


def diag(msg=""):
    """超时/异常时的现场取证：框在哪、按钮有哪些、导航与内容区各停在哪"""
    dlg = QApplication.activeModalWidget()
    btns = [b.text() for b in dlg.findChildren(QPushButton)] if dlg is not None else []
    print(f"     诊断{('：' + msg) if msg else ''} 模态框={dlg.windowTitle() if dlg else None}"
          f" 按钮={btns} nav.currentRow={win.nav.currentRow()}"
          f" 设置项选中={win.nav.item(NAV.SETTINGS).isSelected()}"
          f" 工具台选中={win.nav.item(NAV.TOOLS).isSelected()}"
          f" stack={win.stack.currentIndex()}"
          f" _nav_pending={getattr(win, '_nav_pending', '?')}")


def click_nav(row):
    """用真实 mousePress/mouseRelease 点左侧导航项（本 Bug 的复现前提）"""
    item = win.nav.item(row)
    rect = win.nav.visualItemRect(item)
    if rect.isEmpty():                 # 还没布局出来：先滚到可见再取一次
        win.nav.scrollToItem(item)
        app.processEvents()
        rect = win.nav.visualItemRect(item)
    QTest.mouseClick(win.nav.viewport(), Qt.LeftButton, Qt.NoModifier, rect.center())
    return rect


def make_dirty():
    """把主题切到另一个值 → 制造一个「必存」的改动（等防抖刷完底栏）"""
    idx = next((i for i in range(sp.cb_theme.count())
                if sp.cb_theme.itemData(i) != sp.cb_theme.currentData()), -1)
    sp.cb_theme.setCurrentIndex(idx)
    pump(0.35)
    return sp.cb_theme.currentData()


def back_to_settings():
    """回到设置页并清干净（每个 K 用例的统一起点）"""
    win._nav_guard_off = False          # 前面用例别把 guard 留成 True
    win.goto(NAV.SETTINGS)
    pump(0.4)
    sp.revert_pending()
    pump(0.2)


_MODAL["alive"] = True
QTimer.singleShot(25, _modal_tick)

back_to_settings()
check("K0b 起点：内容区与导航都在设置页",
      win.stack.currentIndex() == NAV.SETTINGS
      and win.nav.currentRow() == NAV.SETTINGS
      and win.nav.item(NAV.SETTINGS).isSelected(), diag())

# ---- K1 取消：本 Bug 的验收点（高亮必须跟着内容回设置页）----
_cfg_theme = str((win.cfg.get("settings") or {}).get("theme") or "")
_theme_k1 = make_dirty()
check("K1.0 制造脏状态", sp.is_dirty(), sp.unsaved_items())
expect_modals("取消")
_rect = click_nav(NAV.TOOLS)
if _rect.isEmpty():
    diag("导航项没布局出来，mouseClick 打空")
_log = wait_modal(1)
check("K1.1 真点导航确实弹出了拦截框", len(_log) == 1, _log)
check("K1.2 取消后导航 current 回到设置页",
      win.nav.currentRow() == NAV.SETTINGS, win.nav.currentRow())
check("K1.3 取消后高亮（selection）也在设置页",
      win.nav.item(NAV.SETTINGS).isSelected() is True)
check("K1.4 取消后工具台没有被选中",
      win.nav.item(NAV.TOOLS).isSelected() is False)
check("K1.5 取消后内容区仍停在设置页",
      win.stack.currentIndex() == NAV.SETTINGS, win.stack.currentIndex())
check("K1.6 取消没有把用户的改动回滚掉",
      sp.cb_theme.currentData() == _theme_k1, sp.cb_theme.currentData())
check("K1.7 取消后设置页仍判脏", sp.is_dirty(), sp.unsaved_items())

# ---- K2 放弃修改：真的切过去，设置页回滚且不脏 ----
expect_modals("放弃修改")
click_nav(NAV.TOOLS)
_log = wait_modal(1)
check("K2.1 弹了拦截框", len(_log) == 1, _log)
check("K2.2 放弃修改后切到工具台", win.stack.currentIndex() == NAV.TOOLS,
      win.stack.currentIndex())
check("K2.3 导航 current 也在工具台", win.nav.currentRow() == NAV.TOOLS,
      win.nav.currentRow())
check("K2.4 工具台是选中态（current/selection/stack 三者一致）",
      win.nav.item(NAV.TOOLS).isSelected() is True
      and win.nav.item(NAV.SETTINGS).isSelected() is False)
check("K2.5 设置页已回滚到配置值",
      str(sp.cb_theme.currentData()) == _cfg_theme,
      f"{sp.cb_theme.currentData()} vs {_cfg_theme}")
check("K2.6 设置页不再脏", not sp.is_dirty(), sp.unsaved_items())

# ---- K3 确认保存：第一层「确认保存」+ 第二层「保存并继续」，都点掉后切页 ----
back_to_settings()
_theme_k3 = make_dirty()
check("K3.0 制造脏状态", sp.is_dirty(), sp.unsaved_items())
expect_modals("确认保存", "保存并继续")
click_nav(NAV.TOOLS)
_log = wait_modal(2)
check("K3.1 两层框各弹一次（确认保存 → 保存并继续）", len(_log) == 2, _log)
check("K3.2 确认保存后切到工具台", win.stack.currentIndex() == NAV.TOOLS,
      win.stack.currentIndex())
check("K3.3 导航 current/selection 与内容区一致",
      win.nav.currentRow() == NAV.TOOLS
      and win.nav.item(NAV.TOOLS).isSelected() is True,
      (win.nav.currentRow(), win.nav.item(NAV.TOOLS).isSelected()))
check("K3.4 主题已落盘到 cfg",
      str((win.cfg.get("settings") or {}).get("theme") or "") == str(_theme_k3),
      (win.cfg.get("settings") or {}).get("theme"))
check("K3.5 保存后不再脏", not sp.is_dirty(), sp.unsaved_items())

# ---- K4 延迟窗口里连点两个目标：只弹 1 个框，落到最新目标 ----
back_to_settings()
make_dirty()
check("K4.0 制造脏状态", sp.is_dirty(), sp.unsaved_items())
expect_modals("放弃修改")
win.nav.setCurrentRow(NAV.TOOLS)      # 同一轮延迟窗口里连续两次切页请求
win.nav.setCurrentRow(NAV.CONSOLE)
_log = wait_modal(1)
check("K4.1 只弹了 1 个拦截框（不叠框）", len(_log) == 1, _log)
check("K4.2 落在最新目标（控制台）", win.stack.currentIndex() == NAV.CONSOLE,
      win.stack.currentIndex())
check("K4.3 current/selection/stack 三者一致",
      win.nav.currentRow() == NAV.CONSOLE
      and win.nav.item(NAV.CONSOLE).isSelected() is True
      and win.nav.item(NAV.TOOLS).isSelected() is False,
      (win.nav.currentRow(), win.nav.item(NAV.CONSOLE).isSelected(),
       win.nav.item(NAV.TOOLS).isSelected()))

# ---- K5 程序内跳页 goto：与用户点导航走**同一条延迟通道**
# 定稿口径（2026-12，主理人裁定方案 a）：goto == nav.setCurrentRow，拦截与切页都推到
# 下一轮事件循环，所以
#   (1) goto 返回时 stack **仍是原页**（这就是「延迟一帧」的定义性断言，K5.1）；
#   (2) 源页面脏时 goto 照样被 1 个拦截框拦住，点取消就留在原页（K5.6~K5.9）；
#   (3) 唯一同步通道是 _nav_guard_off（取消回退 _select_nav_silently /
#       保存失败跳回 _goto_unsaved_page）。
# 为什么不做「按事件来源区分」：修复前的老 _on_nav 本来也会拦 goto，5 个调用点都是
# 「跳过去、下一轮才用目标页」，延迟反而把可能的模态框挪出了点击回调的同步栈。
back_to_settings()
check("K5.0 起点干净（不脏就不该有框）", not sp.is_dirty(), sp.unsaved_items())
expect_modals()
win.goto(NAV.HOME)
check("K5.1 goto 返回后（不 pump）内容区**仍停在原页** —— 走的是延迟通道，没同步切页",
      win.stack.currentIndex() == NAV.SETTINGS, win.stack.currentIndex())
check("K5.2 goto 返回时也不弹框（拦截推到下一轮事件循环）",
      len(modal_log()) == 0, modal_log())
pump(0.5)
check("K5.3 goto + 一轮事件循环后内容区到首页",
      win.stack.currentIndex() == NAV.HOME, win.stack.currentIndex())
check("K5.4 导航 current / selection 与内容区一致",
      win.nav.currentRow() == NAV.HOME
      and win.nav.item(NAV.HOME).isSelected() is True
      and win.nav.item(NAV.SETTINGS).isSelected() is False,
      (win.nav.currentRow(), win.nav.item(NAV.HOME).isSelected()))
check("K5.5 页面不脏，goto 全程没弹拦截框", len(modal_log()) == 0, modal_log())

# goto 在源页面脏时同样被拦：点取消 → 留在原页，三处一致且改动不丢
back_to_settings()
_theme_k5 = make_dirty()
check("K5.6 制造脏状态", sp.is_dirty(), sp.unsaved_items())
expect_modals("取消")
win.goto(NAV.HOME)
_log = wait_modal(1)
check("K5.7 脏时 goto 也会弹 1 个拦截框", len(_log) == 1, _log)
check("K5.8 点取消 → 内容区留在设置页",
      win.stack.currentIndex() == NAV.SETTINGS, win.stack.currentIndex())
check("K5.9 current / selection 也在设置页",
      win.nav.currentRow() == NAV.SETTINGS
      and win.nav.item(NAV.SETTINGS).isSelected() is True
      and win.nav.item(NAV.HOME).isSelected() is False,
      (win.nav.currentRow(), win.nav.item(NAV.SETTINGS).isSelected(),
       win.nav.item(NAV.HOME).isSelected()))
check("K5.10 取消后改动还在、仍判脏",
      sp.cb_theme.currentData() == _theme_k5 and sp.is_dirty(), sp.unsaved_items())
sp.revert_pending()
pump(0.2)

_MODAL["alive"] = False               # 收工：停掉点击器，后面不再碰模态框

print()
_total = len(RESULTS)
_bad = [r for r in RESULTS if not r[1]]
print("=" * 60)
print(f"未保存拦截回归：{_total - len(_bad)}/{_total} 通过")
for nm, _ok, det in _bad:
    print(f"  FAIL {nm}  [{det}]")
sys.stdout.flush()
clean_exit(1 if _bad else 0)
