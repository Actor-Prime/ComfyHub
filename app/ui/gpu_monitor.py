# -*- coding: utf-8 -*-
"""显卡监控栏（0.8.42 T02）：贴任务栏上方的无边框置顶小条

设计要点（docs/ARCH_v0.8.42_toolbench.md §4.1）：
  · Qt.Tool 不占任务栏按钮、不进 Alt-Tab；Frameless + Translucent 无边框半透明；
    WindowDoesNotAcceptFocus + WA_ShowWithoutActivating 双保险不抢焦点。
  · 定位只认 availableGeometry()（已扣除任务栏），窗口右下角对齐可用区右下角。
  · 数据复用 sysinfo.gpu_vram_usage() 的 3s 缓存 —— 与工作台显卡卡共享，
    nvidia-smi 最多 3s spawn 一次，不会双倍拉起。
  · 停靠屏记 settings.gpu_monitor_screen（QScreen.name()）；空/失效回落主窗所在屏。
  · 左键双击收起/展开（收起只留百分比小片）；右键菜单：退出监控 / 打开 ComfyHub。
  · 退出监控 = 关窗 + gpu_monitor_enabled=False 落盘（防下次启动又出现）。
"""
from PySide6.QtCore import QPoint, QRect, QSize, QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QWidget

from app.config import save_config
from app.i18n import T
from app.sysinfo import gpu_vram_usage


def dock_pos(avail: QRect, size: QSize) -> QPoint:
    """窗口右下角对齐可用区右下角（纯函数，便于离屏测试注入几何）

    QRect.right()/bottom() 是「左+宽-1 / 上+高-1」（含端点），
    所以 x = right - w + 1 才能让窗口右边缘正好压在可用区右边缘上。
    """
    return QPoint(avail.right() - size.width() + 1,
                  avail.bottom() - size.height() + 1)


def _gb(mb: float) -> str:
    """MB → GB 字符串：整值省 .0（2.0 → "2"），非整保留 1 位（1.5）"""
    try:
        return f"{round(float(mb) / 1024.0, 1):g}"
    except (TypeError, ValueError):
        return "—"


def format_status(data: dict) -> str:
    """gpu_vram_usage() 返回 → 单行文案；空 dict（无 N 卡/查询失败）→ 占位

    动态百分比/数值不入 i18n 词表（惯例），静态片段逐词 T()（§9.1）。
    """
    if not data:
        return "GPU — · 显存 —"
    gpu = float(data.get("gpu_percent", 0.0) or 0.0)
    return (f"{T('GPU 使用率')} {gpu:.0f}% · "
            f"{T('显存')} {_gb(data.get('used_mb', 0.0))}"
            f"/{_gb(data.get('total_mb', 0.0))} GB")


class GpuMonitor(QWidget):
    """贴边显卡小条：主窗只负责装配/销毁，互不耦合（§0 结论 2）"""

    def __init__(self, mainwin, cfg: dict):
        # 顶层 Tool 窗不挂 parent：避免随主窗几何/层级约束，生命周期由主窗引用管理
        super().__init__(None)
        self.mainwin = mainwin
        self.cfg = cfg
        self._collapsed = False
        self._data = {}
        self.setObjectName("GpuMonitor")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                            | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        # QSS 圆角需要：裸 QWidget 默认不走样式表背景绘制
        self.setAttribute(Qt.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 6, 12, 6)
        self.lb = QLabel()
        self.lb.setObjectName("GpuMonitorLabel")
        lay.addWidget(self.lb)
        self._render()
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._poll)
        self._timer.start()

    # ---------- 停靠屏 ----------
    def _resolve_screen(self):
        """设置里记的屏存在 → 用它；否则回落主窗所在屏（被拔掉的场景）"""
        st = self.cfg.get("settings") or {}
        want = str(st.get("gpu_monitor_screen") or "")
        if want:
            for s in QGuiApplication.screens():
                if s.name() == want:
                    return s
        mw = self.mainwin
        if mw is not None:
            try:
                s = mw.screen()
                if s is not None:
                    return s
            except Exception:       # noqa: BLE001
                pass
        return QGuiApplication.primaryScreen()

    def screen_name(self) -> str:
        s = self._resolve_screen()
        return s.name() if s is not None else ""

    # ---------- 定位与尺寸 ----------
    def _reposition(self) -> None:
        s = self._resolve_screen()
        if s is None:
            return
        self.move(dock_pos(s.availableGeometry(), self.size()))

    def show_dock(self) -> None:
        """贴角 + 显示（WA_ShowWithoutActivating 保证不抢焦点）+ 立即刷一拍"""
        self.adjustSize()
        self._reposition()
        self.show()
        self._poll()

    # ---------- 数据刷新 ----------
    def _poll(self) -> None:
        try:
            data = gpu_vram_usage() or {}
        except Exception:           # noqa: BLE001
            data = {}
        self._data = data
        self._render()

    def _render(self) -> None:
        if self._collapsed:
            if self._data:
                self.lb.setText(f"{float(self._data.get('gpu_percent', 0.0) or 0.0):.0f}%")
            else:
                self.lb.setText("—")
        else:
            self.lb.setText(format_status(self._data))
        # 无卡时给 tooltip 说明（有数据时清空，避免旧提示残留）
        self.setToolTip("" if self._data
                        else T("未检测到 NVIDIA 显卡或查询失败"))
        # 文案宽度会变（收起/展开、位数变化）→ 重新贴角保持右下对齐
        self.adjustSize()
        self._reposition()

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = bool(collapsed)
        m = 8 if self._collapsed else 12
        self.layout().setContentsMargins(m, 6, m, 6)
        self._render()

    # ---------- 交互 ----------
    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.set_collapsed(not self._collapsed)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.RightButton:
            self._ctx_menu(event.globalPos())
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _build_menu(self) -> QMenu:
        """右键菜单（拆出来便于测试直接检查 action 文案，不进模态 exec）"""
        menu = QMenu(self)
        menu.addAction(T("退出监控"))
        menu.addAction(T("打开 ComfyHub"))
        return menu

    def _ctx_menu(self, pos) -> None:
        menu = self._build_menu()
        chosen = menu.exec(pos)
        if chosen is None:
            return
        text = chosen.text()
        if text == T("退出监控"):
            self._quit_monitor()
        elif text == T("打开 ComfyHub"):
            self._open_main()

    def _quit_monitor(self) -> None:
        """退出监控：关窗 + 开关落盘（防下次启动又出现）+ 清主窗引用"""
        st = self.cfg.setdefault("settings", {})
        st["gpu_monitor_enabled"] = False
        try:
            save_config(self.cfg)
        except Exception:           # noqa: BLE001
            pass
        mw = self.mainwin
        if mw is not None and hasattr(mw, "_gpu_monitor"):
            mw._gpu_monitor = None
        self.close()

    def _open_main(self) -> None:
        mw = self.mainwin
        if mw is None:
            return
        try:
            mw.showNormal()
            mw.raise_()
            mw.activateWindow()
        except Exception:           # noqa: BLE001
            pass

    def close(self) -> bool:
        """显式停表再关：Tool 窗生命周期由主窗管理，定时器不能漏"""
        try:
            self._timer.stop()
        except Exception:           # noqa: BLE001
            pass
        return super().close()
