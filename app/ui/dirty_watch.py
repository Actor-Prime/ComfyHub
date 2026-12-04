# -*- coding: utf-8 -*-
"""页内脏状态防抖器（2026-12 未保存拦截）

三个页面（系统设置 / ComfyUI 实例 / 启动模式）共用：控件信号只用来「打个招呼」，
真正算几项脏由页面自己的 diff 决定 —— 程序化填值（load_current、AI 列表异步
回填）同样会触发 textChanged，只有真做一次 diff 才不会把「后台填表」误判成
「用户改了没保存」。

单独成一个模块（不塞进 changes_dialog）：那个文件里的 diff_changes /
_restart_required_keys 是纯函数、不依赖 Qt，顶部不引 PySide6。
"""
from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QLineEdit, QPlainTextEdit, QRadioButton,
    QSlider, QSpinBox, QTextEdit,
)


class DirtyWatcher(QObject):
    """把页面上所有输入控件的改动汇成一次防抖回调（默认 200ms）

    为什么要防抖：设置页有 27 个字段，算一次脏要做 `_collect_settings()`
    （构造 27 键 dict）+ diff；每敲一个字符就重算一次是白烧 CPU。这里合并成
    一次，用户看到的「● N 项修改未保存」依然是「立刻」（200ms 感知不到）。
    """

    def __init__(self, root, callback, delay: int = 200):
        super().__init__(root)
        self._cb = callback
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(int(delay))
        self._timer.timeout.connect(self._fire)
        self._hook(root)

    def _hook(self, root) -> None:
        """按控件类型挂信号；同一控件的多个信号混挂也没关系（防抖会合并）"""
        for w in root.findChildren(QLineEdit):
            w.textChanged.connect(self.poke)
        for w in root.findChildren(QPlainTextEdit):
            w.textChanged.connect(self.poke)
        for w in root.findChildren(QTextEdit):
            w.textChanged.connect(self.poke)
        for w in root.findChildren(QComboBox):
            w.currentIndexChanged.connect(self.poke)
        for w in root.findChildren(QCheckBox):
            w.toggled.connect(self.poke)
        for w in root.findChildren(QRadioButton):
            w.toggled.connect(self.poke)
        for w in root.findChildren(QSpinBox):
            w.valueChanged.connect(self.poke)
        for w in root.findChildren(QDoubleSpinBox):
            w.valueChanged.connect(self.poke)
        for w in root.findChildren(QSlider):
            w.valueChanged.connect(self.poke)

    def poke(self, *_args) -> None:
        """任何控件动了一下 → 重新计时"""
        self._timer.start()

    def _fire(self) -> None:
        try:
            self._cb()
        except Exception:                   # noqa: BLE001 - 提示类回调不许炸掉主流程
            pass

    def flush(self) -> None:
        """立刻结算一次（拦截/关窗之前调用，避免用到 200ms 前的旧状态）"""
        self._timer.stop()
        self._fire()
