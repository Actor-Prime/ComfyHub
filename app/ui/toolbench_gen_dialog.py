# -*- coding: utf-8 -*-
"""AI 生成工具台对话框（v0.8.42 T09 / ARCH §6.5）。

一句话描述 + 可选实例 → `ToolbenchGenerateWorker` → 日志流式落到
进度区；成功发 `generated(dict)`（ToolbenchPage 收到即刷新列表）并关窗，
失败留在窗里显示原因（raw_path 存在时给「查看原始输出」按钮）。

QSS（theme.py）：``#GenProgress``。
"""
from __future__ import annotations

import os

from PySide6.QtCore import QTimer, Signal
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
        self._wf_map: dict = {}                 # 下拉文案 -> 工作流模板（describe 结果）
        self._wf_ctx: dict | None = None        # 选中工作流的上下文（含缺失模型）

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
        else:
            # 生成工具台必须有实例（工作流在实例目录里）→ 默认选第一个实例，
            # 别默认停在「不依赖」：那样下拉会空成「还没有工作流」误导用户
            self.cb_inst.setCurrentIndex(1)
        row2.addWidget(self.cb_inst, 1)
        root.addLayout(row2)

        # ---- 工作流：生成的事实来源（节点图 + 模型清单都从这里来） ----
        row3 = QHBoxLayout()
        row3.addWidget(QLabel(T("工作流")), 0)
        self.cb_wf = QComboBox()
        self.cb_wf.setMinimumWidth(300)
        row3.addWidget(self.cb_wf, 1)
        self.b_wf_reload = QPushButton(T("刷新"))
        self.b_wf_reload.clicked.connect(self._reload_workflows)
        row3.addWidget(self.b_wf_reload, 0)
        root.addLayout(row3)

        self.lb_wf = QLabel("")
        self.lb_wf.setWordWrap(True)
        root.addWidget(self.lb_wf, 0)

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

        self.cb_inst.currentIndexChanged.connect(
            lambda _i: self._reload_workflows())
        self.cb_wf.currentIndexChanged.connect(self._on_wf_changed)
        # 扫描放到事件循环第一拍：读全部工作流要 0.1~0.5s，别卡住开窗
        QTimer.singleShot(0, self._reload_workflows)

    # ------------------------------------------------------------ 工作流
    def _current_inst(self):
        """当前选中的实例（「不依赖」→ None）"""
        if not self.cb_inst.isVisible():
            return None
        return self._inst_map.get(self.cb_inst.currentText())

    def _reload_workflows(self) -> None:
        """扫描实例里的工作流（本地 + 官方模板），填下拉并刷新缺失提示。

        工作流是生成的**事实来源**：节点图与模型清单都照它来，AI 不再臆想。
        """
        inst = self._current_inst()
        tpls = []
        if inst and str(inst.get("comfyui_path") or ""):
            path = str(inst.get("comfyui_path") or "")
            try:
                from app import workflow_lib as wl
                tpls = wl.scan(path, include_official=False)
            except Exception:           # noqa: BLE001 - 本地扫失败才真的没得选
                tpls = []
            try:                        # 官方模板（pip 包里的 668 个）单独兜底：
                from app import workflow_lib as wl   # 解析它偶尔会炸，不该连累本地
                more = wl.scan(path, include_official=True,
                               python_path=str(inst.get("python_path") or ""))
                if more:
                    tpls = more
            except Exception:           # noqa: BLE001
                pass
        self.cb_wf.blockSignals(True)
        self.cb_wf.clear()
        self._wf_map = {}
        self.cb_wf.addItem(T("不绑定工作流（不推荐）"))
        for t in tpls[:200]:            # 本地优先（scan 已排序），控制在 200 项
            label = "%s · %d 节点" % (t.get("title") or t.get("name") or "",
                                      int(t.get("node_count") or 0))
            self.cb_wf.addItem(label)
            self._wf_map[label] = t
        if self.cb_wf.count() > 1:
            self.cb_wf.setCurrentIndex(1)       # 默认选第一个工作流（推荐路径）
        self.cb_wf.blockSignals(False)
        self._on_wf_changed()

    def _on_wf_changed(self, *_a) -> None:
        """选中工作流 → 立刻算「几个节点 / 几个模型 / 缺哪些」"""
        tpl = self._wf_map.get(self.cb_wf.currentText())
        if not tpl:
            self._wf_ctx = None
            if self.cb_wf.count() <= 1:
                self.lb_wf.setText(
                    T("实例里还没有工作流：先到「工作流」页导入，再回来生成"))
                self.lb_wf.setStyleSheet("color:#9aa4b2;")
            else:
                self.lb_wf.setText(
                    T("不绑定工作流时会由 AI 自己编节点与模型，生成后多半跑不起来"))
                self.lb_wf.setStyleSheet("color:#e8a33d;")
            return
        try:
            from app import toolbench_gen as gen
            ctx = gen.workflow_context(tpl, self._current_inst())
        except Exception as e:          # noqa: BLE001
            self._wf_ctx = None
            self.lb_wf.setText("%s: %s" % (T("读取工作流失败"), e))
            return
        self._wf_ctx = ctx
        n_model = len(ctx.get("requires") or [])
        head = T("%d 个节点 · %d 个模型") % (ctx.get("node_count") or 0, n_model)
        if not ctx.get("checked"):
            self.lb_wf.setText(head + " · " + T("未核对实例里的模型"))
            self.lb_wf.setStyleSheet("color:#9aa4b2;")
            self.lb_wf.setToolTip("")
        elif ctx.get("missing"):
            lack = ctx["missing"]
            self.lb_wf.setText(head + " · " + T("缺 %d 个（悬停看清单）") % len(lack))
            self.lb_wf.setStyleSheet("color:#e8a33d;")
            # 清单过长会把这一行撑成三行，完整信息放 tooltip
            self.lb_wf.setToolTip("\n".join(
                "%s → models/%s" % (x["file"], x["dir"]) for x in lack))
        else:
            self.lb_wf.setText(head + " · " + T("模型齐全"))
            self.lb_wf.setStyleSheet("color:#4cd47c;")
            self.lb_wf.setToolTip("")

    # ------------------------------------------------------------------ 生成
    def _start(self) -> None:
        """起步：校验（工作流 或 描述）→ 起生成 worker → 日志流式 append。"""
        desc = self.ed_desc.text().strip()
        wf = self._wf_ctx if isinstance(self._wf_ctx, dict) and \
            self._wf_ctx.get("name") else None
        if not desc and not wf:
            # 空描述：进度区提示（不弹模态；worker 里还有一道兜底）
            self.ed_desc.setProperty("error", True)
            self.ed_desc.style().unpolish(self.ed_desc)
            self.ed_desc.style().polish(self.ed_desc)
            self.ed_desc.setFocus()
            self._log(T("请先选择工作流，或填写一句话描述"))
            return
        self.ed_desc.setProperty("error", False)
        self.ed_desc.style().unpolish(self.ed_desc)
        self.ed_desc.style().polish(self.ed_desc)
        self._raw_path = ""
        self.b_raw.setVisible(False)
        self.b_gen.setEnabled(False)
        self.ed_log.clear()
        self._log(T("开始生成…"))
        inst = self._current_inst()
        settings = dict(self._cfg.get("settings") or {})
        w = ToolbenchGenerateWorker(settings, desc, inst, parent=self, wf=wf)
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
