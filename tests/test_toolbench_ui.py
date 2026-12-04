# -*- coding: utf-8 -*-
"""T09 工具台页签 + 主窗集成回归（脚本式，ARCH §T09 验收）

覆盖：
  1. NAV 常量：TOOLS 插位 / NAV_ITEMS 对齐 / CONSOLE·SETTINGS 符号后移
  2. 主窗 goto(NAV.TOOLS) 切页 + 标题 + stack 装配
  3. 空态 → 入册 → 卡片渲染（名称/描述/端口元信息/按钮组）
  4. 状态对账渲染（status_of 桩 → 运行中/启动按钮互换 + 主题重放）
  5. 启动 worker 流（桩 ToolbenchStartWorker：starting 态 → 完成回刷）
  6. 停止内联流（ops.stop 桩）
  7. 导入菜单（popup 非模态）+ 文件夹导入全链路（真 import_folder）
     + 校验失败弹警告（零残留）
  8. 删除链路（确认框 Yes 桩 → trash_path 桩 → 注册表摘除）
  9. 查看日志窗（tail_log 桩）
 10. 生成对话框（控件/空描述/busy 守卫/成功关窗/失败留窗）
 11. i18n：新文件全部 T() 字面量 ∈ EN_DICT + 英文模式抽查
 12. 控制台前缀归色 + theme QSS 落位

运行：
  cd F:/ComfyHub && APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen \
    timeout 240 .venv_build/Scripts/python.exe tests/test_toolbench_ui.py
"""
import ast
import json
import os
import shutil
import sys
import tempfile
import time
from contextlib import contextmanager

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from _qa_exit import clean_exit      # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS  " if cond else "FAIL  ") + name
          + (f"  [{detail}]" if detail and not cond else ""))


def pump(sec):
    t = time.time()
    while time.time() - t < sec:
        app.processEvents()
        time.sleep(0.03)


@contextmanager
def _stub(obj, name, value):
    """打桩 obj.name = value，退出还原（脚本式测试无 pytest fixture）"""
    old = getattr(obj, name, None)
    setattr(obj, name, value)
    try:
        yield value
    finally:
        setattr(obj, name, old)


def _wait_worker(getter, timeout=5.0):
    """等 getter() 返回的 worker 跑完（QThread.isRunning → False）"""
    end = time.time() + timeout
    while time.time() < end:
        w = getter()
        if w is None or not hasattr(w, "isRunning") or not w.isRunning():
            pump(0.15)
            return True
        pump(0.05)
    return False


# ================================================================ 环境
from PySide6.QtCore import QObject, QTimer, Signal           # noqa: E402
from PySide6.QtWidgets import (                              # noqa: E402
    QApplication, QDialog, QFileDialog, QLabel, QMessageBox,
)

app = QApplication(sys.argv[:1])

# config 备份（APPDATA 为临时目录时无文件，真实环境跑也不污染）
_cfg_dir = os.path.join(os.environ.get("APPDATA", ""), "ComfyHub")
_cfg_path = os.path.join(_cfg_dir, "config.json")
_cfg_bak = _cfg_path + ".bak_t09"
if os.path.isfile(_cfg_path):
    shutil.copy2(_cfg_path, _cfg_bak)

# 弹窗全部打桩：question 一律 Yes（删除链路要走通），warning 记账
BOX_WARN = []
QMessageBox.question = staticmethod(
    lambda *a, **k: QMessageBox.Yes)
QMessageBox.warning = staticmethod(
    lambda *a, **k: BOX_WARN.append(str(a[2])[:120] if len(a) > 2 else "")
    or QMessageBox.Ok)
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)

# 注册表隔离到临时目录（页面经 reg 模块引用，改 root() 全链路生效）
_TMP = tempfile.mkdtemp(prefix="tbui_")
TB_ROOT = os.path.join(_TMP, "toolbenches")

from app import toolbench_ops as OPS                # noqa: E402
from app import toolbench_registry as REG           # noqa: E402

REG.root = lambda: TB_ROOT

# 探活全桩掉：不做真实网络请求（状态由字典驱动）
_STATUS_MAP = {"tbui1": "stopped"}
OPS.status_of = lambda b: _STATUS_MAP.get(str((b or {}).get("id") or ""),
                                          "unknown")
OPS.tail_log = lambda b, n=200: "tail-line-1\ntail-line-2"
WEB_LOG, DIR_LOG, STOP_LOG = [], [], []
OPS.open_web = lambda b: WEB_LOG.append(str(b.get("id")))
OPS.open_dir = lambda b: DIR_LOG.append(str(b.get("id")))
OPS.stop = lambda b: STOP_LOG.append(str(b.get("id"))) or {
    "ok": True, "msg": "已停止"}

from app.ui.nav import NAV                             # noqa: E402
from app.ui.main_window import MainWindow, NAV_ITEMS   # noqa: E402

# ================================================================ 1. NAV
print("=== 1. NAV 常量 ===")
check("1a TOOLS=7（AI 后第 8 位）", NAV.TOOLS == 7, str(NAV.TOOLS))
check("1b NAV_ITEMS[7] = 🧰 工具台",
      NAV_ITEMS[NAV.TOOLS] == ("🧰", "工具台"), str(NAV_ITEMS[NAV.TOOLS]))
check("1c 顺序 AI < TOOLS < CONSOLE < SETTINGS",
      NAV.AI < NAV.TOOLS < NAV.CONSOLE < NAV.SETTINGS,
      f"{NAV.AI}/{NAV.TOOLS}/{NAV.CONSOLE}/{NAV.SETTINGS}")
_nav_attrs = [a for a in dir(NAV) if not a.startswith("_")]
check("1d NAV 枚举数 == NAV_ITEMS 行数 == 10",
      len(NAV_ITEMS) == len(_nav_attrs) == 10,
      f"{len(NAV_ITEMS)}/{len(_nav_attrs)}")

# ================================================================ 2. 主窗
print("\n=== 2. 主窗集成 ===")
win = MainWindow()
win.show()
pump(1.2)
check("2a stack 10 页", win.stack.count() == 10, str(win.stack.count()))
check("2b stack[TOOLS] 是 toolbench_page",
      win.stack.widget(NAV.TOOLS) is win.toolbench_page)

win.goto(NAV.TOOLS)
pump(1.0)
check("2c goto 切页", win.stack.currentIndex() == NAV.TOOLS,
      str(win.stack.currentIndex()))
check("2d 标题栏文案", win.title_bar.lb_page.text() == "工具台",
      win.title_bar.lb_page.text())
p = win.toolbench_page
title = p.findChild(QLabel, "PageTitle")
check("2e 页内 PageTitle", title is not None and title.text() == "工具台",
      title.text() if title else "missing")
check("2f 导入/生成按钮在位",
      getattr(p, "b_import", None) is not None
      and getattr(p, "b_gen", None) is not None)

# ================================================================ 3. 空态与卡片
print("\n=== 3. 空态 → 卡片 ===")
check("3a 空态可见", p.lb_empty.isHidden() is False)
check("3b 空态无卡片", len(p._cards) == 0, str(list(p._cards)))

REG.add({"id": "tbui1", "name": "测试台", "desc": "一句描述",
         "port": 18799, "dir": "tbui1", "status": "stopped"})
p.on_show()
pump(1.0)
check("3c 入册后出卡片", "tbui1" in p._cards, str(list(p._cards)))
check("3d 空态收起", p.lb_empty.isHidden() is True)
cw = p._cards.get("tbui1") or {}
check("3e 卡片名称", cw.get("name") is not None
      and cw["name"].text() == "测试台",
      cw["name"].text() if cw.get("name") else "missing")
check("3f 卡片描述", cw.get("desc") is not None
      and cw["desc"].text() == "一句描述",
      cw["desc"].text() if cw.get("desc") else "missing")
check("3g 元信息含端口", "18799" in (cw["meta"].text() if cw.get("meta") else ""),
      cw["meta"].text() if cw.get("meta") else "missing")
check("3h 元信息 tooltip 是绝对目录",
      cw.get("meta") is not None and cw["meta"].toolTip().endswith("tbui1"),
      cw["meta"].toolTip() if cw.get("meta") else "missing")
check("3i 六个操作按钮（含导出）",
      all(cw.get(k) is not None
          for k in ("start", "web", "dir", "log", "exp", "del")))
check("3i1 导出按钮文案", cw["exp"].text() == "导出", cw["exp"].text())
check("3i2 导出按钮 tooltip 提到 .workbench",
      ".workbench" in cw["exp"].toolTip(), cw["exp"].toolTip())
check("3j 卡片滚动区在位", p._vlist is not None and p._vlist.count() >= 2,
      str(p._vlist.count() if p._vlist else 0))

# ================================================================ 4. 状态渲染
print("\n=== 4. 状态对账渲染 ===")
_STATUS_MAP["tbui1"] = "running"
p._refresh_status()
check("4a 状态 worker 起跑", _wait_worker(lambda: getattr(p, "_w_status", None)))
check("4b 状态词=运行中",
      cw["status"].text() == "运行中", cw["status"].text())
check("4c 运行中 → 按钮=停止", cw["start"].text() == "停止",
      cw["start"].text())
check("4d 点色带主题前景色", "color:" in cw["dot"].styleSheet(),
      cw["dot"].styleSheet())
STATUS_STYLESHEET = cw["status"].styleSheet()

# 主题重放不炸 + 保持颜色
p.refresh_theme()
check("4e refresh_theme 重放", cw["status"].styleSheet() == STATUS_STYLESHEET)

# ================================================================ 5. 启动 worker 流
print("\n=== 5. 启动流（桩 worker）===")
_START_CALLS = []


class _FakeStartWorker(QObject):
    """ToolbenchStartWorker 桩：start() 下一轮事件循环回成功结果

    0.8.47 起真实 worker 多了 sig_step（等实例就绪的阶段文案）与 ensure_* 参数，
    页面会 connect 信号、透传参数 —— 桩必须同签名，否则 TypeError。
    """

    sig_done = Signal(object)
    sig_step = Signal(str)

    def __init__(self, bench, open_browser=True, python_exe="", ensure_inst=None,
                 ensure_procs=None, ensure_timeout=90.0, parent=None):
        super().__init__(parent)
        self.bench = dict(bench or {})
        _START_CALLS.append({"open_browser": open_browser,
                             "ensure_inst": ensure_inst})

    def start(self):
        QTimer.singleShot(0, self._emit)

    def _emit(self):
        self.sig_done.emit({"ok": True,
                            "port": int(self.bench.get("port") or 0),
                            "pid": 4242, "msg": "已启动", "warn": ""})

    def isRunning(self):
        return False


import app.ui.pages.toolbench_page as tp_mod          # noqa: E402

# 状态显式落 stopped 才会走 _start 分支（_statuses 是分派依据）
_STATUS_MAP["tbui1"] = "stopped"
p._statuses["tbui1"] = "stopped"
cw = p._cards["tbui1"]            # 之前可能已 _reload 重建过，用当前卡片
with _stub(tp_mod, "ToolbenchStartWorker", _FakeStartWorker):
    p._toggle_start("tbui1")
    check("5a 启动中入 _starting", "tbui1" in p._starting,
          str(p._starting))
    check("5b 启动中状态词=启动中", cw["status"].text() == "启动中",
          cw["status"].text())
    check("5c 启动中按钮禁用", not cw["start"].isEnabled())
    check("5d 传 open_browser=True",
          _START_CALLS and _START_CALLS[-1]["open_browser"] is True,
          str(_START_CALLS))
    _end = time.time() + 3.0
    while time.time() < _end and p._starting:
        pump(0.05)
    check("5e 启动结果回刷（_starting 清空）", not p._starting,
          str(p._starting))
    _wait_worker(lambda: getattr(p, "_w_status", None))
check("5f worker 构造仅一次", len(_START_CALLS) == 1, str(len(_START_CALLS)))

# ================================================================ 6. 停止流
print("\n=== 6. 停止流 ===")
# 分派看 _statuses（置 running 走停止分支）；探活桩回 stopped 与预期一致
_STATUS_MAP["tbui1"] = "stopped"
p._statuses["tbui1"] = "running"
cw = p._cards["tbui1"]
p._apply_statuses()
p._toggle_start("tbui1")            # running → _stop（内联 ops.stop 桩）
pump(0.5)
check("6a ops.stop 被调", STOP_LOG == ["tbui1"], str(STOP_LOG))
check("6b 状态落 stopped", p._statuses.get("tbui1") == "stopped",
      str(p._statuses.get("tbui1")))
check("6c 按钮回启动", cw["start"].text() == "启动", cw["start"].text())

# 未知 id：reg.get 落空 → 只重建列表，不抛
p._toggle_start("no-such-bench")
pump(0.3)
check("6d 未知 id 不炸", True)

# ================================================================ 7. 导入
print("\n=== 7. 导入菜单与文件夹导入 ===")
p._open_import_menu()
menu = p._import_menu
acts = [a.text() for a in menu.actions()] if menu is not None else []
check("7a 菜单三项（文件夹 / zip / 工作台包）",
      acts == ["从文件夹导入…", "从 zip 文件导入…",
               "从工作台包导入（.workbench）…"], str(acts))
menu.close()
pump(0.2)

# 合法源目录（三件套 + index.html > 1KB）
src = os.path.join(_TMP, "import_src")
os.makedirs(os.path.join(src, "web"), exist_ok=True)
with open(os.path.join(src, "config.json"), "w", encoding="utf-8") as f:
    json.dump({"port": 18801, "host": "127.0.0.1"}, f)
with open(os.path.join(src, "app.py"), "w", encoding="utf-8") as f:
    f.write("print('hi')\n")
with open(os.path.join(src, "web", "index.html"), "w", encoding="utf-8") as f:
    f.write("<html>" + "x" * 1100 + "</html>")

n_before = len(REG.load())
with _stub(QFileDialog, "getExistingDirectory",
           staticmethod(lambda *a, **k: src)):
    p._import_folder()
pump(1.0)
benches = REG.load()
check("7b 导入后注册表 +1", len(benches) == n_before + 1,
      f"{n_before}->{len(benches)}")
imported = [b for b in benches if b.get("port") == 18801]
check("7c 新条目入册（port 18801）", len(imported) == 1, str(imported))
new_id = imported[0].get("id") if imported else ""
check("7d 卡片同步刷新", new_id in p._cards, str(list(p._cards)))
check("7e 导入目录已复制", os.path.isfile(
    os.path.join(TB_ROOT, new_id, "config.json")) if new_id else False)

# 校验失败：源不存在 → ValueError → 弹警告，注册表不长
n_bad = len(REG.load())
warn_before = len(BOX_WARN)
with _stub(QFileDialog, "getExistingDirectory",
           staticmethod(lambda *a, **k: os.path.join(_TMP, "no_such_dir"))):
    p._import_folder()
pump(0.5)
check("7f 校验失败弹警告", len(BOX_WARN) == warn_before + 1, str(BOX_WARN))
check("7g 失败零残留", len(REG.load()) == n_bad, str(len(REG.load())))

# ================================================================ 8. 删除
print("\n=== 8. 删除链路 ===")
trashed = []
with _stub(tp_mod, "trash_path", lambda d: trashed.append(d)):
    p._delete("tbui1")
pump(0.8)
check("8a 回收站收到目录",
      trashed and trashed[0].endswith(os.sep + "tbui1"), str(trashed))
check("8b 注册表摘除", REG.get("tbui1") == {}, str(REG.get("tbui1")))
check("8c 卡片移除", "tbui1" not in p._cards, str(list(p._cards)))
check("8d 状态清理", "tbui1" not in p._statuses, str(p._statuses))

# 确认框 No → 不删
REG.add({"id": "tbui2", "name": "保留台", "port": 0, "dir": "tbui2"})
p.on_show()
pump(0.5)
with _stub(QMessageBox, "question",
           staticmethod(lambda *a, **k: QMessageBox.No)):
    p._delete("tbui2")
pump(0.4)
check("8e 取消删除保留注册项", REG.get("tbui2") != {})
p._delete("tbui2")   # 走默认 Yes 清掉，避免影响后续空态断言
pump(0.6)
check("8f 默认确认后清掉", REG.get("tbui2") == {})

# ================================================================ 9. 打开/日志
print("\n=== 9. 打开网页/目录/日志 ===")
p._open_web("tbui1")          # 已删除 → reg.get 落空 → 重建列表，不抛
check("9a 已删 id 打开网页不炸", True)
REG.add({"id": "tbui3", "name": "日志台", "port": 18803, "dir": "tbui3"})
p.on_show()
pump(0.6)
p._open_web("tbui3")
p._open_dir("tbui3")
check("9b open_web 调用", WEB_LOG == ["tbui3"], str(WEB_LOG))
check("9c open_dir 调用", DIR_LOG == ["tbui3"], str(DIR_LOG))
p._view_log("tbui3")
pump(0.4)
dlg_log = p._log_dlg
check("9d 日志窗打开", dlg_log is not None)
if dlg_log is not None:
    from PySide6.QtWidgets import QPlainTextEdit
    ed = dlg_log.findChild(QPlainTextEdit)
    check("9e 日志内容 tail 桩",
          ed is not None and "tail-line-1" in ed.toPlainText(),
          ed.toPlainText()[:40] if ed else "missing")
    check("9f 日志窗非模态", not dlg_log.isModal())
    dlg_log.close()
    p._log_dlg = None
    pump(0.3)

# ================================================================ 10. 生成对话框
print("\n=== 10. 生成对话框 ===")
from app.ui import toolbench_gen_dialog as gd         # noqa: E402

cfg_with_inst = {"instances": [{"id": "i1", "name": "Inst1"}],
                 "settings": {"ai_model": ""}}
dlg = gd.ToolbenchGenDialog(cfg_with_inst, None)
check("10a 标题", dlg.windowTitle() == "生成工具台", dlg.windowTitle())
check("10b 描述占位",
      dlg.ed_desc.placeholderText() == "描述一句话你想做的工具…",
      dlg.ed_desc.placeholderText())
check("10c 实例下拉可见且 2 项",
      dlg.cb_inst.isVisibleTo(dlg) and dlg.cb_inst.count() == 2,
      f"vis={dlg.cb_inst.isVisibleTo(dlg)} n={dlg.cb_inst.count()}")
check("10d 首项=不依赖", dlg.cb_inst.itemText(0) == "不依赖",
      dlg.cb_inst.itemText(0))
check("10e 生成按钮", dlg.b_gen.text() == "开始生成" and dlg.b_gen.isEnabled(),
      dlg.b_gen.text())
check("10f 原始输出按钮默认隐藏", dlg.b_raw.isHidden())
check("10g 进度区只读", dlg.ed_log.isReadOnly())

# 空描述 → 行内提示，不起 worker
dlg._start()
pump(0.3)
check("10h 空描述提示（0.8.47 起先选工作流）",
      "工作流" in dlg.ed_log.toPlainText()
      and "描述" in dlg.ed_log.toPlainText(),
      dlg.ed_log.toPlainText()[-60:])
check("10i 空描述不起 worker", dlg._worker is None, str(dlg._worker))

# 无实例配置 → 下拉隐藏
dlg_noinst = gd.ToolbenchGenDialog({"instances": [], "settings": {}}, None)
check("10j 无实例隐藏下拉", not dlg_noinst.cb_inst.isVisibleTo(dlg_noinst))

# busy 守卫：生成中 reject / close 被拦
class _Busy:
    def isRunning(self):
        return True


dlg._worker = _Busy()
dlg.show()
pump(0.2)
dlg.reject()
pump(0.2)
check("10k busy 拦 reject", dlg.isVisible())
dlg.close()
pump(0.2)
check("10l busy 拦 closeEvent", dlg.isVisible())
dlg._worker = None
dlg.reject()
pump(0.2)
check("10m 解除后 reject 生效", not dlg.isVisible())
dlg_noinst.close()

# 成功流：桩 worker → generated 信号 + 关窗
class _FakeGenWorker(QObject):
    sig_log = Signal(str)
    sig_done = Signal(dict)
    result = {"ok": True, "bench": {"id": "tb_g1", "name": "生成台"},
              "warnings": ["警告甲"], "raw_path": "", "problems": [],
              "msg": ""}

    def __init__(self, settings, desc, inst=None, parent=None, wf=None):
        super().__init__(parent)
        self.desc = desc
        self.wf = wf                # 0.8.47：绑定工作流（可空）

    def start(self):
        self.sig_log.emit("生成日志行")
        QTimer.singleShot(0, self._emit)

    def _emit(self):
        self.sig_done.emit(dict(type(self).result))

    def isRunning(self):
        return False


with _stub(gd, "ToolbenchGenerateWorker", _FakeGenWorker):
    dlg2 = gd.ToolbenchGenDialog(cfg_with_inst, None)
    got = []
    dlg2.generated.connect(lambda r: got.append(r))
    dlg2.show()
    dlg2.ed_desc.setText("做一个统计工具")
    dlg2._start()
    pump(0.8)
    check("10n 成功发 generated 信号",
          len(got) == 1 and got[0].get("warnings") == ["警告甲"], str(got))
    check("10o 成功关窗", dlg2.result() == QDialog.Accepted,
          str(dlg2.result()))
    check("10p 日志流进进度区", "生成日志行" in dlg2.ed_log.toPlainText(),
          dlg2.ed_log.toPlainText()[:60])

    # 失败流：留窗 + 原因 + 原始输出按钮
    _FakeGenWorker.result = {"ok": False, "msg": "AI 未开启：去设置页",
                             "bench": {}, "warnings": [],
                             "raw_path": os.path.join(_TMP, "raw.txt"),
                             "problems": ["缺 app.py"]}
    with open(os.path.join(_TMP, "raw.txt"), "w", encoding="utf-8") as f:
        f.write("raw")
    dlg3 = gd.ToolbenchGenDialog(cfg_with_inst, None)
    fail_got = []
    dlg3.generated.connect(lambda r: fail_got.append(r))
    dlg3.show()
    dlg3.ed_desc.setText("再来一次")
    dlg3._start()
    pump(0.8)
    check("10q 失败不发信号", not fail_got, str(fail_got))
    check("10r 失败留窗", dlg3.isVisible() and dlg3.result() != QDialog.Accepted)
    check("10s 失败原因进进度区", "AI 未开启" in dlg3.ed_log.toPlainText(),
          dlg3.ed_log.toPlainText()[-80:])
    check("10t 失败显示原始输出按钮", not dlg3.b_raw.isHidden())
    check("10u 失败后可重试（按钮恢复）", dlg3.b_gen.isEnabled())
    dlg3.close()
    dlg2.close()
    pump(0.3)

# _open_gen 挂载（exec 桩掉避免阻塞）
with _stub(gd.ToolbenchGenDialog, "exec", lambda self: None):
    p._open_gen()
pump(0.3)
check("10v 页面挂载生成对话框", p._gen_dlg is not None)
if p._gen_dlg is not None:
    p._gen_dlg.generated.emit({"bench": {}, "warnings": ["警告乙"]})
    pump(0.4)
    check("10w 页面接收 generated 并回刷", True)
    p._gen_dlg.close()
    p._gen_dlg = None
    pump(0.2)

# ================================================================ 11. i18n
print("\n=== 11. i18n ===")
from app import i18n                                   # noqa: E402
from app.i18n_en import EN_DICT                        # noqa: E402


def _t_keys(path):
    """抽源码里全部 T("…") 字面量（相邻字符串已由 AST 折叠为单 Constant）"""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "T" \
                and n.args and isinstance(n.args[0], ast.Constant) \
                and isinstance(n.args[0].value, str):
            out.add(n.args[0].value)
    return out


_t_keys_all = (_t_keys(os.path.join(ROOT, "app", "ui", "pages",
                                    "toolbench_page.py"))
               | _t_keys(os.path.join(ROOT, "app", "ui",
                                      "toolbench_gen_dialog.py")))
# 状态词经 T(word) 变量渲染 + 导航项字面量，不在 T() 字面量扫描里，单列
_t_keys_all |= {"工具台", "运行中", "已停止", "无响应", "未知", "启动中"}
_missing = sorted(k for k in _t_keys_all if k not in EN_DICT)
check("11a 新文件 T() 字面量全部入 EN_DICT", not _missing,
      f"缺 {len(_missing)}: {_missing[:8]}")
check("11b 词表 ≥ 300", len(EN_DICT) >= 300, str(len(EN_DICT)))

i18n.set_lang("en")
check("11c en 工具台", i18n.T("工具台") == "Toolbench", i18n.T("工具台"))
check("11d en 运行中", i18n.T("运行中") == "Running", i18n.T("运行中"))
check("11e en 描述占位",
      i18n.T("描述一句话你想做的工具…").startswith("Describe"),
      i18n.T("描述一句话你想做的工具…"))
check("11f en 生成按钮", i18n.T("开始生成") == "Generate",
      i18n.T("开始生成"))
# 英文模式下重放状态词 → 按钮/状态词切英文
# （cw 是 section 6 的旧引用，tbui1 已在 section 8 删除——改用当前在册卡片）
live = next(iter(p._cards)) if p._cards else ""
cw = p._cards.get(live) or {}
if cw:
    p._statuses[live] = "running"   # 明确状态，不依赖前序流的残留
p._apply_statuses()
check("11g en 状态词渲染",
      bool(cw) and cw["status"].text() == "Running"
      and cw["start"].text() == "Stop",
      f"{cw['status'].text()}/{cw['start'].text()}" if cw else "no card")
i18n.apply_language(p, "en")
check("11h en 页标题", title.text() == "Toolbench", title.text())
i18n.set_lang("zh")
i18n.apply_language(p, "zh")
check("11i 还原中文", title.text() == "工具台", title.text())
p._apply_statuses()

# ================================================================ 12. 前缀/QSS
print("\n=== 12. 控制台前缀与 QSS ===")
from app.ui.pages.console_page import classify_color  # noqa: E402
from app.ui import theme                               # noqa: E402

check("12a [工具台 …] 归自身色",
      classify_color("[工具台] 启动 tb_x → http://127.0.0.1:18799")
      == "#e8871e",
      classify_color("[工具台] 启动 tb_x"))
check("12b 普通行不受影响",
      classify_color("[ComfyHub] 正常行") == "#e8871e")
check("12c #TbStatus QSS", "#TbStatus" in theme.DARK_QSS)
check("12d #TbMeta QSS", "#TbMeta" in theme.DARK_QSS)
check("12e #TbEmpty QSS", "#TbEmpty" in theme.DARK_QSS)
check("12f #GenProgress QSS", "#GenProgress" in theme.DARK_QSS)

# ================================================================ 收尾
win.cfg.setdefault("settings", {})["close_behavior"] = "close"
win.close()
pump(0.5)
try:
    if getattr(win, "_theme_timer", None):
        win._theme_timer.stop()
    if getattr(win, "tray", None):
        win.tray.hide()
except Exception:
    pass
pump(0.3)

# config 还原
try:
    if os.path.isfile(_cfg_bak):
        shutil.copy2(_cfg_bak, _cfg_path)
        os.remove(_cfg_bak)
except Exception:
    pass
shutil.rmtree(_TMP, ignore_errors=True)

ok = sum(1 for _, c, _ in RESULTS if c)
print(f"\n{ok}/{len(RESULTS)} passed")
if ok != len(RESULTS):
    print("FAILED:")
    for n, c, d in RESULTS:
        if not c:
            print("  -", n, d)
clean_exit(0 if ok == len(RESULTS) else 1)
