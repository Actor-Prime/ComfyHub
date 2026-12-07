# -*- coding: utf-8 -*-
"""下载状态条（常驻控件，修复窗口与一键安装向导共用）

2026-12-06 客户反馈（两处截图）：修复窗口 / 一键安装向导里「看不出是不是在下载」。
排查后根因不在下载逻辑，而在**显示方式**：

  1. pip 自己的下载（正常路径下最耗时的一段：CPU 版 torch 126 MB、CUDA 版
     2.5 GB、ROCm 版 640 MB+）只被写进顶部**一行文字**，紧接着任何一句普通
     输出就把它顶掉；日志区里只剩 `Downloading xxx.whl (126.7 MB)` 这种
     一次性行 —— 没有百分比，也没有速度。
  2. 终端风格的 `████░░` 条只有在等宽字体里才连续；顶部那行用的是 UI 字体，
     块字符会渲染成方框（2026-12-03 因此把条剥掉了），于是「命令行那种进度条」
     在界面上消失。

所以这里做成**常驻控件**：文件名 / 已下·总量 / 百分比 / 速度 / ETA 一直可见，
进度用 QProgressBar（与字体字形无关），数值仍由 app/dl_progress.py 算。

用法：
    strip = DownloadStrip()
    strip.set_download("torch-2.15.0-cp313", 32.5, 120.9, 27, 0.03)
    strip.set_waiting()          # 有动作但此刻没在传字节（安装/校验/解压）
    strip.set_done()             # 收尾（可再 set_idle 隐藏）
"""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QWidget, QLabel, QProgressBar, QVBoxLayout, QHBoxLayout

from app import dl_progress
from app.i18n import T


class DownloadStrip(QWidget):
    """一行文字 + 一条块状进度条；没有下载时整条隐藏，不占版面"""

    # 进度条用 0..1000 的整数刻度：百分比只有 100 格，大包下会一跳一格
    _SCALE = 1000

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DownloadStrip")
        # QWidget 子类默认不画 QSS 的 background/border —— 必须显式开
        # WA_StyledBackground，否则 #DownloadStrip 的底色/圆角/padding 全丢，
        # 文字会贴着窗口边（Qt 的坑，2026-12-06 离屏渲染时发现）。
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._running = False
        # 秒表（安装/解压阶段没有百分比可报，只能靠「已用 mm:ss」证明还活着）
        self._timer = None
        self._t0 = 0.0
        self._hint = ""
        v = QVBoxLayout(self)
        # 内边距写在布局里：QSS 的 padding 对 QWidget 的自包子布局不生效，
        # 只靠样式会变成文字贴着边框（离屏渲染核对过）。
        v.setContentsMargins(10, 6, 10, 7)
        v.setSpacing(4)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.lb_tag = QLabel(T("下载中"))
        self.lb_tag.setObjectName("DlTag")
        self.lb_name = QLabel("")
        self.lb_name.setObjectName("DlName")
        self.lb_info = QLabel("")
        self.lb_info.setObjectName("DlInfo")
        self.lb_info.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(self.lb_tag)
        row.addWidget(self.lb_name, 1)
        row.addWidget(self.lb_info)
        v.addLayout(row)

        self.pb = QProgressBar()
        # 与「一键安装」向导的总体条共用 #EnvBar 样式（用户 2026-12-06 要求
        # 「做成跟环境安装那个一样的」）：高度/圆角/颜色都由那一段 QSS 决定，
        # 这里不再单独 setFixedHeight，否则两条又会走形。
        self.pb.setObjectName("EnvBar")
        self.pb.setRange(0, self._SCALE)
        self.pb.setValue(0)
        self.pb.setTextVisible(False)
        v.addWidget(self.pb)
        self.setVisible(False)

    # ---------- 内部 ----------
    @staticmethod
    def _fmt_mb(mb):
        try:
            v = float(mb)
        except (TypeError, ValueError):
            return "0 MB"
        if v >= 1024:                       # 大包（CUDA 2.5GB）用 GB 更好读
            return f"{v / 1024:.2f} GB"
        return f"{v:.1f} MB"

    @staticmethod
    def _fmt_speed(mbps):
        """MB/s → 人读速度；<0.05 说明链路抽风，给两位小数免得显示成 0.0"""
        try:
            s = float(mbps)
        except (TypeError, ValueError):
            return ""
        if s <= 0:
            return ""
        if s < 0.05:
            return f"{s:.2f} MB/s"
        return f"{s:.1f} MB/s"

    def _set_tag(self, text):
        self.lb_tag.setText(text)

    # ---------- 秒表（安装/解压阶段的「还活着」证据） ----------
    def _stop_timer(self):
        if self._timer is not None:
            self._timer.stop()

    def _tick(self):
        import time as _t
        if not self._t0:
            return
        el = max(0, int(_t.monotonic() - self._t0))
        mm, ss = divmod(el, 60)
        parts = [p for p in (self._hint, T("已用") + " %02d:%02d" % (mm, ss)) if p]
        self.lb_info.setText(" · ".join(parts))

    # ---------- 对外 ----------
    def set_busy(self, name="", hint=""):
        """有活干但**没有百分比可报**（pip 解压写入 / 安装 / 自检）

        2026-12-07 客户现场：向导停在 `Installing collected packages: torch`，
        界面一动不动好几分钟（torch 2GB 解压写入）。pip 这一段不输出任何进度，
        只显示一个 0% 的空条等于告诉用户「卡死了」。
        这里用不确定态进度条（range 0,0，Qt 自带来回动画）+ 秒表：
        条在动、秒表在走，用户能判断「还在装」而不是「死了」。
        """
        self._running = False
        self.setVisible(True)
        self._set_tag(T("安装中"))
        self.lb_name.setText(str(name or "")[:60])
        self.pb.setRange(0, 0)          # 不确定态：Qt 自己跑循环动画
        self._hint = str(hint or "")
        import time as _t
        self._t0 = _t.monotonic()
        self._tick()
        if self._timer is None:
            self._timer = QTimer(self)
            self._timer.setInterval(1000)
            self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_download(self, name="", cur=0.0, total=0.0, pct=None,
                     speed=None, eta=None):
        """有字节在动：进度条 + 数字 + 速度 + ETA

        total<=0 表示源没给 Content-Length（chunked 镜像）——这时进度条切到
        「不确定态」（range 0,0 让 Qt 自己跑动画），只报已下和速度。
        """
        self._stop_timer()
        self._running = True
        self.setVisible(True)
        self._set_tag(T("下载中"))
        nm = dl_progress.short_name(str(name or ""), 30, 14) or "-"
        self.lb_name.setText(nm)
        if total and float(total) > 0:
            t, c = float(total), float(cur or 0.0)
            frac = max(0.0, min(1.0, c / t)) if t else 0.0
            pv = int(round(frac * self._SCALE))
            # 下完了但还没切到「安装中」的瞬间别显示 0%，直接给满格
            pct_txt = pct if pct is not None else int(round(frac * 100))
            self.pb.setRange(0, self._SCALE)
            self.pb.setValue(max(pv, 1) if frac > 0 else 0)
            parts = [f"{self._fmt_mb(c)} / {self._fmt_mb(t)}", f"{int(pct_txt)}%"]
        else:
            c = float(cur or 0.0)
            self.pb.setRange(0, 0)          # 不确定态
            parts = [self._fmt_mb(c)]
        sp = self._fmt_speed(speed)
        if sp:
            parts.append(sp)
        if eta:
            parts.append("ETA " + str(eta))
        self.lb_info.setText(" · ".join(parts))

    def set_waiting(self, text=""):
        """有动作但没在传字节（安装 / 校验 / 解压 / 等 pip 输出）

        与 set_busy 等价 —— 保留旧名，调用点不用改。
        """
        self.set_busy(text)

    def set_done(self, text=""):
        self._stop_timer()
        self._running = False
        self.pb.setRange(0, self._SCALE)
        self.pb.setValue(self._SCALE)
        self._set_tag(T("完成"))
        if text:
            self.lb_name.setText(str(text)[:60])
        self.lb_info.setText("")

    def set_paused(self):
        """暂停：条和数字原地冻住 —— 客户能看出「下到哪了，断点在这」"""
        self._stop_timer()
        self._running = False
        self.setVisible(True)
        self._set_tag(T("已暂停"))

    def set_idle(self):
        """没有可显示的东西 → 整条隐藏（不占版面，避免空白条看着像卡住）"""
        self._stop_timer()
        self._running = False
        self.setVisible(False)

    def is_running(self):
        return self._running
