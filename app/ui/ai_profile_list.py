# -*- coding: utf-8 -*-
"""AI 模型列表（0.8.47 客户需求）

客户给的样子：「保存已经保存过的」在上，下面再「添加模型」。
每行一条保存过的配置，点一下就切换为当前生效（换 Key 不用重填地址）。

行内信息（都来自 ai_profiles.Profile）：
  名称（缺省=模型名） · 「使用中」标记
  模型名 · 接口域名（只看域名，地址太长会把卡片撑破）
  能力摘要（支持 / 不支持 / 未验证三态；确认不支持的标红）
  右侧 编辑 / 删除
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from app import ai_profiles
from app.i18n import T
from app.ui import theme


def _short_host(url: str) -> str:
    """从地址里取域名（显示用；解析失败就原样返回前 40 字）"""
    u = str(url or "").strip()
    if not u:
        return ""
    try:
        from urllib.parse import urlparse
        host = urlparse(u).netloc
        if host:
            return host
    except Exception:               # noqa: BLE001
        pass
    return u[:40]


class AiProfileRow(QFrame):
    clicked = Signal(str)
    edit = Signal(str)
    delete = Signal(str)

    def __init__(self, prof: dict, is_active: bool, parent=None):
        super().__init__(parent)
        self.pid = str(prof.get("id") or "")
        self.setObjectName("AiProfileRow")
        self.setCursor(Qt.PointingHandCursor)
        self.setFrameShape(QFrame.NoFrame)
        self._active = bool(is_active)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 9, 10, 9)
        lay.setSpacing(10)

        left = QVBoxLayout()
        left.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(7)
        lb_name = QLabel(str(prof.get("name") or prof.get("model") or ""))
        lb_name.setStyleSheet("font-weight:600;")
        top.addWidget(lb_name)
        if is_active:
            chip = QLabel(T("使用中"))
            chip.setStyleSheet(
                "color:#4cd47c; border:1px solid #4cd47c; border-radius:7px;"
                "padding:0 6px; font-size:11px;")
            top.addWidget(chip)
        top.addStretch(1)
        left.addLayout(top)

        sub = " · ".join(x for x in (str(prof.get("model") or ""),
                                     _short_host(prof.get("base_url"))) if x)
        if sub:
            lb_sub = QLabel(sub)
            lb_sub.setStyleSheet("color:#7f8894; font-size:11px;")
            left.addWidget(lb_sub)

        caps = prof.get("caps") or {}
        bad = ai_profiles.unsuitable(caps)
        lb_cap = QLabel(T("能力：") + ai_profiles.cap_text(caps)
                        + ("  ·  " + T("不适合使用") if bad else ""))
        color = "#e8635a" if bad else ("#4cd47c" if caps.get("tools") is True
                                       and caps.get("vision") is True
                                       else "#6c7a8c")
        lb_cap.setStyleSheet("color:%s; font-size:11px;" % theme.fg(color))
        left.addWidget(lb_cap)
        lay.addLayout(left, 1)

        self.b_edit = QPushButton(T("编辑"))
        self.b_edit.setFixedHeight(26)
        self.b_edit.clicked.connect(lambda: self.edit.emit(self.pid))
        lay.addWidget(self.b_edit)
        self.b_del = QPushButton(T("删除"))
        self.b_del.setFixedHeight(26)
        self.b_del.setEnabled(self._can_delete)
        self.b_del.setToolTip("" if self._can_delete else T("至少要保留一个模型配置"))
        self.b_del.clicked.connect(lambda: self.delete.emit(self.pid))
        lay.addWidget(self.b_del)

    _can_delete = True

    def set_can_delete(self, ok: bool):
        self._can_delete = bool(ok)
        self.b_del.setEnabled(self._can_delete)

    def mousePressEvent(self, e):      # noqa: N802 - Qt 命名
        if e.button() == Qt.LeftButton:
            self.clicked.emit(self.pid)
        super().mousePressEvent(e)


class AiProfileList(QWidget):
    """配置列表容器：set_data(profs, active_id) 重建行"""

    sig_active = Signal(str)
    sig_edit = Signal(str)
    sig_delete = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._v = QVBoxLayout(self)
        self._v.setContentsMargins(0, 0, 0, 0)
        self._v.setSpacing(6)

    def set_data(self, profs: list, active_id: str):
        while self._v.count():
            it = self._v.takeAt(0)
            w = it.widget()
            if w is not None:
                # 先摘父再 deleteLater：延迟删除要等事件循环回到主循环才真正执行，
                # 期间旧行仍挂在控件树上（findChildren 会扫到、巡检/截图里看得到
                # 中英两份），切语言重建时会短暂出现「新旧两套行」。
                # 2026-12-06 实测：巡检把待删的旧行当成残留，报了两条假阳性。
                w.setParent(None)
                w.deleteLater()
        n = len(profs or [])
        for p in (profs or []):
            row = AiProfileRow(p, str(p.get("id") or "") == str(active_id), self)
            row.set_can_delete(n > 1)
            row.clicked.connect(self.sig_active)
            row.edit.connect(self.sig_edit)
            row.delete.connect(self.sig_delete)
            self._v.addWidget(row)
