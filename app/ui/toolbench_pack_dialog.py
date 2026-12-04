# -*- coding: utf-8 -*-
"""导出工作台包对话框（0.8.48 `.workbench` 版权保护；由 0.8.47 的 `.cbench` 改名）

这个对话框解决什么问题
----------------------
0.8.47 导出是一键的：点「导出」直接落文件。0.8.48 起签名必须有个**署名**，
以及两个只有作者能决定的事：

  · **作者名**（必填）—— 明文声明，真实性由签名背书。所以下面必须有一行灰字
    说清「此名称不经验证，仅作声明」，否则用户会以为软件替他核实了身份
    （设计决策 6：署名与「已验证签名」是两件事，UI 上必须分开）。
  · **模式** 锁死 / 允许衍生（设计决策 5）
  · **版本号**（预填「原版本 +1」，可改。设计决策 7）

三样一屏，不分页：导出是个高频小操作，多点两下就没人愿意填了，
而「不填作者名」会直接让签名消失。

QSS 复用全局按钮样式；非法输入用 #error 属性标红（同 ToolbenchGenDialog）。
"""
from __future__ import annotations

from PySide6.QtWidgets import (QButtonGroup, QDialog, QDialogButtonBox,
                               QHBoxLayout, QLabel, QLineEdit, QRadioButton,
                               QSpinBox, QVBoxLayout, QWidget)

from app.i18n import T

# 模式说明文案（两个单选按钮下方的灰字）
# locked 那条别写成「内容全不可改」：config.json 不在防篡改基线里（端口会顺延、
# tool.url 会被注入、host 会随用法改），说清楚边界比说得好听重要。
# 「监听地址」必须点出来：只写「端口」时，用户会默认 host 也被锁着，
# 而它恰恰是查不出来的那一个（见 toolbench_origin.NEVER_READONLY 的取舍）。
MODE_HINT = {
    "locked": "导入后代码与界面不可修改（端口、监听地址等运行时配置除外，"
              "文件加只读属性并校验哈希）",
    "derivable": "别人可以改，但改动必须留名（代价链会记下是谁改的）",
}


class ExportPackDialog(QDialog):
    """导出前的署名/模式/版本三问 → `values()` 返回给调用方

    用法：
        dlg = ExportPackDialog(parent, author_hint="Starmore", version=2)
        if dlg.exec():
            opts = dlg.values()     # {"author": str, "mode": str, "version": int}
    """

    def __init__(self, parent: QWidget | None = None, author_hint: str = "",
                 version: int = 1, mode: str = "locked",
                 allow_derivable: bool = True) -> None:
        super().__init__(parent)
        self.setWindowTitle(T("导出工作台包"))
        self.setMinimumWidth(460)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        # ---- 作者名（必填）----
        root.addWidget(QLabel(T("作者名") + T("（必填）")))
        self.ed_author = QLineEdit()
        self.ed_author.setPlaceholderText(T("你的名字或团队名"))
        self.ed_author.setText(str(author_hint or ""))
        self.ed_author.setClearButtonEnabled(True)
        self.ed_author.textChanged.connect(self._refresh_ok)
        root.addWidget(self.ed_author)
        lb_note = QLabel(T("此名称不经验证，仅作声明。"
                           "包里的数字签名才证明「是谁发的」。"))
        lb_note.setWordWrap(True)
        lb_note.setStyleSheet("color:#7f8894; font-size:11px;")
        root.addWidget(lb_note)

        # ---- 模式（单选）----
        lb_mode = QLabel(T("导入后"))
        root.addWidget(lb_mode)
        self.rb_locked = QRadioButton(T("锁死"))
        self.rb_derivable = QRadioButton(T("允许衍生"))
        self._group = QButtonGroup(self)
        self._group.addButton(self.rb_locked, 0)
        self._group.addButton(self.rb_derivable, 1)
        # 原包是锁死的 → 「允许衍生」不可选（设计决策 5 的传播性）：
        # 作者说了「导入后内容不可修改」，就不能被下一手改成「允许衍生」再发出去，
        # 否则 locked 只是印在包上的一句好听的话。
        self._allow_derivable = bool(allow_derivable)
        if not self._allow_derivable:
            self.rb_derivable.setEnabled(False)
            self.rb_derivable.setToolTip(T("原作者未开放二次修改"))
        (self.rb_derivable if (str(mode) == "derivable" and self._allow_derivable)
         else self.rb_locked).setChecked(True)
        row = QHBoxLayout()
        row.setSpacing(16)
        row.addWidget(self.rb_locked)
        row.addWidget(self.rb_derivable)
        row.addStretch(1)
        root.addLayout(row)
        # 说明随选中项变（两个都写死在一行会让人以为互不相关）
        self.lb_mode_hint = QLabel("")
        self.lb_mode_hint.setWordWrap(True)
        self.lb_mode_hint.setStyleSheet("color:#7f8894; font-size:11px;")
        root.addWidget(self.lb_mode_hint)
        self._group.buttonClicked.connect(lambda _b: self._refresh_mode_hint())
        self._refresh_mode_hint()

        # ---- 版本号 ----
        row2 = QHBoxLayout()
        row2.addWidget(QLabel(T("版本号")))
        self.sp_ver = QSpinBox()
        self.sp_ver.setRange(1, 9999)
        try:
            self.sp_ver.setValue(max(1, int(version)))
        except (TypeError, ValueError):
            self.sp_ver.setValue(1)
        row2.addWidget(self.sp_ver)
        row2.addWidget(QLabel(T("（默认原版本 +1，可改）")))
        row2.addStretch(1)
        root.addLayout(row2)

        lb_tail = QLabel(T("导出后可以用「导入工作台包」在别的电脑打开；"
                           "签名与文件哈希会一起进包。"))
        lb_tail.setWordWrap(True)
        lb_tail.setStyleSheet("color:#7f8894; font-size:11px;")
        root.addWidget(lb_tail)

        self.bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.bb.button(QDialogButtonBox.Ok).setText(T("导出"))
        self.bb.button(QDialogButtonBox.Cancel).setText(T("取消"))
        self.bb.accepted.connect(self.accept)
        self.bb.rejected.connect(self.reject)
        root.addWidget(self.bb)

        self._refresh_ok()
        self.ed_author.setFocus()

    # ------------------------------------------------------------ 内部
    def _refresh_mode_hint(self) -> None:
        if not self._allow_derivable:
            self.lb_mode_hint.setText(T("原作者未开放二次修改"))
            return
        key = "derivable" if self.rb_derivable.isChecked() else "locked"
        self.lb_mode_hint.setText(T(MODE_HINT[key]))

    def _refresh_ok(self) -> None:
        """作者名为空 → 禁用「导出」

        不在 accept() 里事后拦截：按钮灰着比弹窗说「你还没填名字」更省一次点击。
        """
        ok = bool(self.ed_author.text().strip())
        self.bb.button(QDialogButtonBox.Ok).setEnabled(ok)

    def values(self) -> dict:
        """{"author": str, "mode": "locked"|"derivable", "version": int}"""
        return {
            "author": self.ed_author.text().strip(),
            "mode": "derivable" if self.rb_derivable.isChecked() else "locked",
            "version": int(self.sp_ver.value()),
        }

    # ------------------------------------------------------------ 校验
    def accept(self) -> None:
        """空名字直接拦（按钮已灰，这里兜 Esc/回车等旁路）"""
        if not self.ed_author.text().strip():
            self.ed_author.setProperty("error", True)
            self.ed_author.style().unpolish(self.ed_author)
            self.ed_author.style().polish(self.ed_author)
            self.ed_author.setFocus()
            return
        self.ed_author.setProperty("error", False)
        self.ed_author.style().unpolish(self.ed_author)
        self.ed_author.style().polish(self.ed_author)
        super().accept()

    @staticmethod
    def mode_hint(mode: str) -> str:
        """给调用方复用的模式说明（卡片 tooltip 等）"""
        return T(MODE_HINT.get(str(mode or "locked"), MODE_HINT["locked"]))
