# -*- coding: utf-8 -*-
"""AI 生成工具台对话框（v0.8.42 T09 / ARCH §6.5）。

一句话描述 + 可选实例 → `ToolbenchGenerateWorker` → 日志流式落到
进度区；成功发 `generated(dict)`（ToolbenchPage 收到即刷新列表）并关窗，
失败留在窗里显示原因（raw_path 存在时给「查看原始输出」按钮）。

QSS（theme.py）：``#GenProgress``。
"""
from __future__ import annotations

import os

from PySide6.QtCore import Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel,
                               QLineEdit, QPlainTextEdit, QPushButton,
                               QVBoxLayout, QWidget)

from app.i18n import T
from app.ui.toast import show_toast
from app.workers import ToolbenchGenerateWorker, swap_worker


class ToolbenchGenDialog(QDialog):
    """生成工具台对话框（生成中关闭 = 提示先停）。

    信号：
        generated(dict)：成功结果（`{"bench", "warnings"}`），由
            ToolbenchPage 接收后 `on_show()` 刷新卡片列表。
    """

    generated = Signal(object)

    def __init__(self, cfg: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(T("生成工具台"))
        self.setMinimumWidth(560)
        self.setModal(True)
        self._cfg = dict(cfg or {})
        self._worker: object | None = None      # swap_worker 坟场（同插件页）
        self._raw_path = ""                     # 最近一次失败的原始输出路径
        self._result: dict | None = None        # 成功结果（关窗时 emit）

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel(T("描述")), 0)
        self.ed_desc = QLineEdit()
        self.ed_desc.setPlaceholderText(T("描述一句话你想做的工具…"))
        self.ed_desc.setClearButtonEnabled(True)
        row1.addWidget(self.ed_desc, 1)
        root.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel(T("实例")), 0)
        self.cb_inst = QComboBox()
        # instances 是 list[dict]（config.load_config 形状），名称回退 id
        insts = [i for i in (self._cfg.get("instances") or [])
                 if isinstance(i, dict)]
        # 「不依赖」在前（0.8.39 页签约定），有实例才显示下拉，否则隐藏
        items = [T("不依赖")] + [str(i.get("name") or i.get("id") or "")
                                 for i in insts]
        self._inst_map = {str(i.get("name") or i.get("id") or ""): i
                          for i in insts}
        self.cb_inst.addItems(items)
        self.cb_inst.setProperty("i18n_items", items)   # apply_language 重放
        if not insts:
            self.cb_inst.setVisible(False)
        row2.addWidget(self.cb_inst, 1)
        root.addLayout(row2)

        self.lb_progress = QLabel(T("进度"))
        root.addWidget(self.lb_progress, 0)
        self.ed_log = QPlainTextEdit()
        self.ed_log.setObjectName("GenProgress")
        self.ed_log.setReadOnly(True)
        self.ed_log.setMaximumBlockCount(500)
        self.ed_log.setPlaceholderText(T("进度日志将在这里滚动…"))
        root.addWidget(self.ed_log, 1)

        rowb = QHBoxLayout()
        self.b_raw = QPushButton(T("查看原始输出"))
        self.b_raw.setVisible(False)
        self.b_raw.clicked.connect(self._open_raw)
        rowb.addWidget(self.b_raw, 0)
        rowb.addStretch(1)
        self.b_gen = QPushButton(T("开始生成"))
        self.b_gen.setObjectName("BtnPrimary")
        self.b_gen.clicked.connect(self._start)
        rowb.addWidget(self.b_gen, 0)
        self.b_cancel = QPushButton(T("取消"))
        self.b_cancel.clicked.connect(self.reject)
        rowb.addWidget(self.b_cancel, 0)
        root.addLayout(rowb)

    # ------------------------------------------------------------------ 生成
    def _start(self) -> None:
        """起步：校验描述 → 起生成 worker → 日志流式 append。"""
        desc = self.ed_desc.text().strip()
        if not desc:
            # 空描述：进度区提示（不弹模态；worker 里还有一道兜底）
            self.ed_desc.setProperty("error", True)
            self.ed_desc.style().unpolish(self.ed_desc)
            self.ed_desc.style().polish(self.ed_desc)
            self.ed_desc.setFocus()
            self._log(T("请先填写一句话描述"))
            return
        self.ed_desc.setProperty("error", False)
        self.ed_desc.style().unpolish(self.ed_desc)
        self.ed_desc.style().polish(self.ed_desc)
        self._raw_path = ""
        self.b_raw.setVisible(False)
        self.b_gen.setEnabled(False)
        self.ed_log.clear()
        self._log(T("开始生成…"))
        inst = None
        if self.cb_inst.isVisible():
            inst = self._inst_map.get(self.cb_inst.currentText())
        settings = dict(self._cfg.get("settings") or {})
        w = ToolbenchGenerateWorker(settings, desc, inst, parent=self)
        w.sig_log.connect(self._log)
        w.sig_done.connect(self._on_done)
        swap_worker(self, "_worker", w)
        w.start()

    def _log(self, line: str) -> None:
        """日志流 append（进度区只增不删，上限 500 行由 setMaximumBlockCount 管）。"""
        if not line:
            return
        self.ed_log.appendPlainText(str(line))

    def _on_done(self, res: dict) -> None:
        """worker 收尾：成功 → 记结果关窗；失败 → 留窗显示原因 + 原始输出。"""
        res = res if isinstance(res, dict) else {}
        ok = bool(res.get("ok"))
        msg = str(res.get("msg") or "")
        self._raw_path = str(res.get("raw_path") or "")
        if ok:
            self._result = {
                "bench": res.get("bench"),
                "warnings": list(res.get("warnings") or []),
            }
            self.accept()          # accept() → _emit via generated
            return
        # 失败：留在窗里，原因进进度区，可看原始输出
        self.b_gen.setEnabled(True)
        if msg:
            self._log(T("失败") + "：" + msg)
        for p in list(res.get("problems") or [])[:10]:
            self._log("  - " + str(p))
        self.b_raw.setVisible(bool(self._raw_path))

    def _open_raw(self) -> None:
        """查看原始输出（打开失败 toast，不打断流程）。"""
        if not self._raw_path:
            return
        try:
            os.startfile(self._raw_path)   # noqa: S606 — Windows 专用，打开留档文件
        except Exception as e:             # noqa: BLE001
            show_toast(self.window(), "%s: %s" % (T("打开失败"), e), "error")

    # ------------------------------------------------------------- busy 守卫
    def _guard_busy(self) -> bool:
        """生成中拦截（同 plugin_history_dialog._guard_busy）。"""
        if self._worker is not None:
            try:
                if self._worker.isRunning():    # type: ignore[attr-defined]
                    return True
            except Exception:                    # noqa: BLE001
                return False
        return False

    def accept(self) -> None:
        if self._guard_busy():
            show_toast(self.window(), T("正在生成中，请先停止"), "info")
            return
        if self._result is not None:
            self.generated.emit(self._result)
        super().accept()

    def reject(self) -> None:
        if self._guard_busy():
            show_toast(self.window(), T("正在生成中，请先停止"), "info")
            return
        super().reject()

    def closeEvent(self, ev: QCloseEvent) -> None:
        """Esc/标题栏 ×：生成中拦截，同插件历史对话框。"""
        if self._guard_busy():
            ev.ignore()
            show_toast(self.window(), T("正在生成中，请先停止"), "info")
            return
        ev.accept()
