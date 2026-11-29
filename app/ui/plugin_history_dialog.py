# -*- coding: utf-8 -*-
"""「📋 更新记录」批次弹窗 + 一键回滚（0.8.42 T03）

结构（设计 §4.2-3）：
  · QTreeWidget 顶层 = 批次（{ts} · {动作中文} · {n} 个插件）；
    子项 = 每插件 旧commit → 新commit + 结果徽标 + 「回滚」按钮；
  · 回滚可用性：old 非空 **且** 与当前 git_repo_info().commit 不同；
    否则禁用 + tooltip「无可用历史 commit」（非 git/旧值为空）或「当前已是该版本」；
  · 回滚 = 确认框（含「回滚后暂勿点更新（会把版本拉回最新）」）
    → CheckoutWorker(dir, old)（内部 fetch+checkout，sha 直接可用）
    → 成功后记 action="rollback" 批次（old=回滚前当前, new=回滚目标）
      → 因此可再滚回去；
  · 回滚 fetch 失败 → 弹警告、**不记批次**（§4.2 边界表）。
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from app import instance as inst_lib
from app.i18n import T
from app.plugin_update_history import begin_batch, finish_batch, load, record_plugin

# 批次动作 / 结果 → 中文（仅展示；动态拼接不入 i18n 词表，逐词 T() §9.1）
_ACTION_ZH = {
    "update_all": "更新全部",
    "update": "更新",
    "rollback": "回滚",
    "switch_version": "切换版本",
}
_RESULT_ZH = {
    "ok": "已更新",
    "up_to_date": "已是最新",
    "fail": "失败",
    "rolled_back": "已回滚",
    "switched": "已切换",
}


class UpdateHistoryDialog(QDialog):
    """批次树弹窗；on_rollback(ok, msg, name) 回调主窗/插件页刷新提示"""

    def __init__(self, inst_id: str, on_rollback=None, parent=None):
        super().__init__(parent)
        self.inst_id = str(inst_id or "")
        self.on_rollback = on_rollback
        self._worker = None
        self.setWindowTitle(T("更新记录"))
        self.resize(780, 480)
        lay = QVBoxLayout(self)
        tip = QLabel(T("按实例记录最近 20 批更新/切换；回滚到旧提交后可再滚回去。"))
        tip.setStyleSheet("color:#7d8797;")
        tip.setWordWrap(True)
        lay.addWidget(tip)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels([
            T("插件 / 批次"), T("旧 → 新"), T("结果"), T("操作")])
        self.tree.setRootIsDecorated(True)
        lay.addWidget(self.tree, 1)
        row = QHBoxLayout()
        row.addStretch()
        self._b_close = QPushButton(T("关闭"))
        self._b_close.clicked.connect(self.accept)
        row.addWidget(self._b_close)
        lay.addLayout(row)
        self.load_batches()

    # ---------- 渲染 ----------
    def load_batches(self) -> None:
        self.tree.clear()
        batches = load(self.inst_id)
        if not batches:
            self.tree.addTopLevelItem(
                QTreeWidgetItem([T("暂无更新记录"), "", "", ""]))
            return
        for b in batches:
            action = str(b.get("action") or "")
            plugins = [p for p in (b.get("plugins") or [])
                       if isinstance(p, dict)]
            title = "%s · %s · %d 个插件" % (
                str(b.get("ts") or ""), T(_ACTION_ZH.get(action, action)),
                len(plugins))
            top = QTreeWidgetItem([title, "", "", ""])
            self.tree.addTopLevelItem(top)
            for p in plugins:
                self._add_plugin_item(top, p)
            top.setExpanded(True)
        for i in range(self.tree.columnCount()):
            self.tree.resizeColumnToContents(i)

    def _add_plugin_item(self, top: QTreeWidgetItem, p: dict) -> None:
        old = str(p.get("old") or "")
        new = str(p.get("new") or "")
        result = str(p.get("result") or "")
        name = str(p.get("name") or "")
        pair = ""
        if old or new:
            pair = "%s → %s" % (old[:8] or "?", new[:8] or "?")
        child = QTreeWidgetItem([name, pair, T(_RESULT_ZH.get(result, result)), ""])
        child.setData(0, Qt.UserRole, p)
        top.addChild(child)

        btn = QPushButton(T("回滚"))
        btn.setFixedHeight(22)
        cur = ""
        if old:
            try:
                cur = inst_lib.git_repo_info(str(p.get("dir") or "")).get("commit", "")
            except Exception:       # noqa: BLE001
                cur = ""
        if not old or not cur:
            btn.setEnabled(False)
            btn.setToolTip(T("无可用历史 commit"))
        elif old == cur:
            btn.setEnabled(False)
            btn.setToolTip(T("当前已是该版本"))
        else:
            btn.setToolTip(T("回滚到该插件本次更新前的提交"))
            btn.clicked.connect(
                lambda _c=False, pp=p: self._rollback(pp))
        self.tree.setItemWidget(child, 3, btn)

    # ---------- 回滚 ----------
    def _busy(self) -> bool:
        w = self._worker
        return w is not None and w.isRunning()

    def _guard_busy(self) -> bool:
        """worker 运行中禁止关窗（QThread 不能随窗销毁）；返回 True = 已拦截"""
        if self._busy():
            QMessageBox.information(self, T("提示"),
                                    T("正在执行上一个操作，请稍候"))
            return True
        return False

    def _rollback(self, p: dict) -> None:
        old = str(p.get("old") or "")
        if not old or self._guard_busy():
            return
        name = str(p.get("name") or "")
        try:
            cur = inst_lib.git_repo_info(str(p.get("dir") or "")).get("commit", "")
        except Exception:           # noqa: BLE001
            cur = ""
        if cur and cur == old:
            QMessageBox.information(self, T("回滚"), T("当前已是该版本"))
            return
        ans = QMessageBox.question(
            self, T("回滚"),
            f"{name} : {old[:8]}\n\n"
            + T("回滚后暂勿点更新（会把版本拉回最新）"),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ans != QMessageBox.Yes:
            return
        # 运行期导入：plugins_page 在打开本弹窗时才加载，避免模块级循环 import
        from app.ui.pages.plugins_page import CheckoutWorker
        w = CheckoutWorker(str(p.get("dir") or ""), old)
        w.sig_done.connect(lambda ok, msg, pp=p, prev=cur:
                           self._on_rolled_back(ok, msg, pp, prev))
        self._worker = w
        self._b_close.setEnabled(False)
        w.start()

    def _on_rolled_back(self, ok: bool, msg: str, p: dict, prev_commit: str) -> None:
        self._b_close.setEnabled(True)
        name = str(p.get("name") or "")
        if not ok:
            # fetch/checkout 失败（断网/gc 掉的目标）→ 只警告，不记批次
            QMessageBox.warning(self, T("回滚失败"), str(msg or "")[:400])
            self._notify(False, str(msg or ""), name)
            return
        # 记账：rollback 批次（old=回滚前当前, new=回滚目标）→ 可再滚回去
        try:
            batch = begin_batch(self.inst_id, "rollback")
            record_plugin(batch, name, str(p.get("dir") or ""),
                          prev_commit, str(p.get("branch") or ""),
                          str(p.get("old") or ""), "rolled_back")
            finish_batch(self.inst_id, batch)
        except Exception:           # noqa: BLE001
            pass
        self.load_batches()
        self._notify(True, "", name)

    def _notify(self, ok: bool, msg: str, name: str) -> None:
        if callable(self.on_rollback):
            try:
                self.on_rollback(ok, msg, name)
            except Exception:       # noqa: BLE001
                pass

    # ---------- 关窗守卫（worker 运行中不许关） ----------
    def accept(self) -> None:
        if self._guard_busy():
            return
        super().accept()

    def reject(self) -> None:
        if self._guard_busy():
            return
        super().reject()

    def closeEvent(self, event) -> None:
        if self._guard_busy():
            event.ignore()
            return
        super().closeEvent(event)
