# -*- coding: utf-8 -*-
"""导出日志包的统一入口（2026-12-07）

客户原话：「你有没有办法让用户自己导出日志来检查这些问题？」

在这之前只有「设置 → 关于 → 导出日志包」一个入口，而客户真正卡住的地方是
安装向导、修复窗口、启动失败提示 —— 他在那儿根本不会想到去设置页翻。本模块
把「采上下文 + 选路径 + 后台打包 + 完成提示」做成一次调用，任何失败现场都能
挂一个按钮。

三条铁律（与 app/diag_export.py 同一套）：
  · 只在本地写文件，不联网、不上传，用户自己决定发给谁
  · 先脱敏（路径 / 密钥 / IP），复用 feedback.sanitize
  · 打包在后台线程，绝不卡 UI（几 MB 日志压缩要好几秒，卡住会被当成崩溃）
"""
import copy
import os

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit,
    QProgressDialog, QPushButton, QVBoxLayout,
)


# ---------------------------------------------------------------- 上下文采集
def _load_cfg() -> dict:
    try:
        from app.config import load_config
        return load_config()
    except Exception:
        return {}


def find_mainwin(widget):
    """从任意控件向上找主窗口（向导是 dialog、修复窗挂在页面上，都要能爬上去）

    不用 window()：QDialog.window() 返回自己，爬不到主窗；parent() 链才可靠。
    """
    seen = set()
    w = widget
    while w is not None and id(w) not in seen:
        seen.add(id(w))
        if hasattr(w, "procs") and hasattr(w, "cfg"):
            return w
        try:
            w = w.parent()
        except Exception:
            return None
    return None


def states_of(cfg: dict, procs) -> dict:
    """运行状态必须在 UI 线程算好（QProcess 状态不宜跨线程读），后台只读文件"""
    out = {}
    if not procs:
        return out
    own = getattr(procs, "is_own", None)
    running = getattr(procs, "is_running", None)
    for inst in (cfg.get("instances") or []):
        iid = inst.get("id")
        if iid is None:
            continue
        try:
            if callable(own) and own(inst):
                out[iid] = "运行中（本程序启动）"
            elif callable(running) and running(inst):
                out[iid] = "运行中（外部进程/远程）"
            else:
                out[iid] = "未运行"
        except Exception:
            out[iid] = "未知"
    return out


def context_of(widget=None, cfg=None, procs=None) -> dict:
    """打包要的四样东西：cfg（深拷贝）/ procs / 控制台行 / 各实例状态"""
    mw = find_mainwin(widget) if widget is not None else None
    if mw is None and widget is not None:
        # 页面自己存了主窗引用（SettingsPage/ConsolePage/EnvPage 都有 .mainwin），
        # 但测试或独立弹窗里 parent 链可能是断的 —— 这条兜底让 ctx 永远采得到。
        cand = getattr(widget, "mainwin", None)
        if cand is not None:
            mw = cand
    if cfg is None and mw is not None:
        cfg = getattr(mw, "cfg", None)
    if not cfg:
        cfg = _load_cfg()
    try:
        cfg = copy.deepcopy(cfg)          # 后台线程读，UI 线程随时可能改
    except Exception:
        pass
    if procs is None and mw is not None:
        procs = getattr(mw, "procs", None)
    try:
        lines = list(getattr(procs, "log_buffer", []) or [])
    except Exception:
        lines = []
    return {"cfg": cfg, "procs": procs, "lines": lines,
            "states": states_of(cfg, procs)}


# ---------------------------------------------------------------- 后台打包
class ExportWorker(QThread):
    """只读文件 + 有界扫描，全程在后台"""

    sig_done = Signal(bool, str, dict)

    def __init__(self, path, cfg, procs, lines, states=None, incident=None,
                 parent=None):
        super().__init__(parent)
        self._path = path
        self._cfg = cfg
        self._procs = procs
        self._lines = lines
        self._states = states or {}
        self._incident = incident

    def run(self):
        from app import diag_export
        try:
            info = diag_export.build_zip(
                self._path, cfg=self._cfg, procs=self._procs,
                console_lines=self._lines, states=self._states,
                incident=self._incident)
            self.sig_done.emit(True, "", info)
        except Exception as e:                       # noqa: BLE001
            self.sig_done.emit(False, f"{type(e).__name__}: {e}", {})


# ---------------------------------------------------------------- 导出作业
class _Job(QObject):
    """一次导出的全部状态：选路径 → 后台打包 → 结果提示

    挂在 QApplication 上而不是调用方控件上：失败现场弹窗是「点完就关」的，
    挂控件下会在用户关窗时连带销毁 QThread，触发
    「QThread: Destroyed while thread is still running」直接崩掉。
    """

    def __init__(self, parent, incident=None, ctx=None, ask_path=True):
        from PySide6.QtWidgets import QApplication
        super().__init__(QApplication.instance())
        self._parent = parent
        self._incident = incident
        self._ctx = ctx or context_of(parent)
        self._prog = None
        self._worker = None
        self._start(ask_path)

    def _ui_parent(self):
        """弹结果框用：原父控件可能已被销毁（弹窗关了），退回无父更安全"""
        p = self._parent
        try:
            if p is not None:
                p.objectName()          # 触碰一下 C++ 侧，已删会抛 RuntimeError
                return p
        except Exception:                # noqa: BLE001
            pass
        return None

    def _start(self, ask_path):
        from app import diag_export
        path = diag_export.default_path()
        if ask_path:
            path, _ = QFileDialog.getSaveFileName(
                self._parent, "导出日志包", path, "压缩包 (*.zip)")
            if not path:
                self.deleteLater()
                return
        if not path.lower().endswith(".zip"):
            path += ".zip"

        prog = QProgressDialog("正在收集日志…（日志较多时要几秒）", "",
                               0, 0, self._parent)
        prog.setWindowTitle("导出日志包")
        prog.setCancelButton(None)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(0)
        prog.show()
        self._prog = prog

        c = self._ctx
        self._worker = ExportWorker(path, c.get("cfg"), c.get("procs"),
                                    c.get("lines"), c.get("states"),
                                    self._incident, self)
        self._worker.sig_done.connect(self._finished)
        self._worker.start()

    def _close_prog(self):
        if self._prog is not None:
            try:
                self._prog.close()
                self._prog.deleteLater()
            except Exception:                        # noqa: BLE001
                pass
            self._prog = None

    def _finished(self, ok, err, info):
        self._close_prog()
        if not ok:
            QMessageBox.warning(self._ui_parent(), "导出失败", err or "未知错误")
            self.deleteLater()
            return
        self._show_result(info)

    def _show_result(self, info: dict):
        path = info.get("path") or ""
        n = len(info.get("files") or [])
        mb = (info.get("zip_bytes") or 0) / 1048576
        box = QMessageBox(self._ui_parent())
        box.setWindowTitle("日志包已导出")
        box.setIcon(QMessageBox.Information)
        box.setText("日志包已导出：\n" + path)
        tip = (f"共 {n} 个文件，{mb:.1f} MB。\n"
               "内容已脱敏（路径、密钥、IP 已隐藏），可直接发给开发者。")
        if info.get("warnings"):
            tip += f"\n有 {len(info['warnings'])} 项采集告警，详见包内 00_清单.txt。"
        box.setInformativeText(tip)
        b_open = box.addButton("打开所在文件夹", QMessageBox.ActionRole)
        box.addButton("好", QMessageBox.AcceptRole)
        box.exec()
        if box.clickedButton() is b_open:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(
                QUrl.fromLocalFile(os.path.dirname(os.path.abspath(path))))
        self.deleteLater()


def export_logs(parent, incident=None, ctx=None, ask_path=True):
    """任何地方都能调：弹保存框 → 后台打包 → 结果提示（立即返回，不阻塞）

    incident 是「失败现场」：哪个界面、界面报了什么、当时的参数。没有它，
    日志包就是几万行输出加一张不知道从哪来的报错。
    """
    return _Job(parent, incident=incident, ctx=ctx, ask_path=ask_path)


# ---------------------------------------------------------------- 错误现场
class ErrorDialog(QDialog):
    """失败现场弹窗：一句话结论 + 可复制的完整报错 + 一键导出日志包

    为什么不用 QMessageBox：它的详情是折叠的（客户不会点开）、按钮角色难控，
    也没法把「这一步在做什么」摆出来。客户能做的两个动作必须一眼看到：
    导出日志包，或把详情复制走。
    """

    def __init__(self, parent, title: str, summary: str, detail: str = "",
                 hint: str = "", incident=None, ctx=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(560)
        self._incident = incident or {}
        self._ctx = ctx

        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 14)
        v.setSpacing(10)

        lb_t = QLabel(summary)
        lb_t.setWordWrap(True)
        lb_t.setStyleSheet("color:#e8635a; font-size:13px; font-weight:600;")
        v.addWidget(lb_t)

        if hint:
            lb_h = QLabel(hint)
            lb_h.setWordWrap(True)
            lb_h.setStyleSheet("color:#9aa4b2;")
            v.addWidget(lb_h)

        self.ed = QPlainTextEdit()
        self.ed.setReadOnly(True)
        self.ed.setPlainText(detail or summary)
        self.ed.setMinimumHeight(150)
        self.ed.setObjectName("LogConsole")
        v.addWidget(self.ed, 1)

        lb_tip = QLabel("导出日志包会把这次的完整过程（安装日志、ComfyUI 输出、"
                        "环境与组件状态）打包，比截图有用得多；内容已脱敏，"
                        "由你自己决定发给谁。")
        lb_tip.setWordWrap(True)
        lb_tip.setStyleSheet("color:#7f8b9a; font-size:11px;")
        v.addWidget(lb_tip)

        hb = QHBoxLayout()
        self.b_log = QPushButton("导出日志包…")
        self.b_log.setProperty("accent", True)
        self.b_log.setToolTip("打包本次的完整日志与状态（已脱敏），出问题时发给我")
        self.b_log.clicked.connect(self._export)
        hb.addWidget(self.b_log)

        b_copy = QPushButton("复制详情")
        b_copy.clicked.connect(self._copy)
        hb.addWidget(b_copy)
        hb.addStretch(1)

        b_close = QPushButton("关闭")
        b_close.clicked.connect(self.close)
        hb.addWidget(b_close)
        v.addLayout(hb)
        b_close.setDefault(True)

    def _copy(self):
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(self.ed.toPlainText())

    def _export(self):
        export_logs(self, incident=self._incident, ctx=self._ctx)


def show_error(parent, title: str, summary: str, detail: str = "",
               hint: str = "", incident=None, ctx=None):
    """失败现场统一出口（非阻塞：调用方继续走自己的收尾逻辑）"""
    dlg = ErrorDialog(parent, title, summary, detail, hint, incident, ctx)
    dlg.setAttribute(Qt.WA_DeleteOnClose, True)
    dlg.show()
    dlg.raise_()
    dlg.activateWindow()
    return dlg
