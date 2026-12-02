# -*- coding: utf-8 -*-
"""本地模型卡片（可选组件 UI）

2026-11-15 用户需求：本地 LLM 做成「选装」，别占安装包体积、别默认吃性能。
本卡片负责三件事：
    1) 组件安装（llama-server，24 MB，sha256 校验）
    2) 模型下载（清单实算 ~1.8~30.7 GB，hf-mirror 断点续传）
    3) 启停服务，并把「本地模型」填进上面的 AI 服务商三项

状态机不做显式枚举——每次 refresh() 按磁盘现状重算，避免状态不同步
（图标/进度这类"先显示再刷新"的坑在 2026-11-08 踩过）。
"""
import os
import math
import threading
import time

from PySide6.QtCore import (
    QEvent, QPointF, QRectF, QSize, Qt, QThread, QTimer, Signal,
)
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QComboBox, QGroupBox, QHBoxLayout, QLabel, QMessageBox, QProgressBar,
    QPushButton, QVBoxLayout, QWidget,
)

from app import local_llm
from app import local_llm_catalog
from app.dl_control import DownloadControl
from app.i18n import T
from app.ui import theme


def _mb(n: int) -> str:
    # 1MB 以下给 KB：暂停提示里显示「已保存 0.0 MB」会让人以为断点是空的
    if n < 1048576:
        return "%.0f KB" % (n / 1024.0)
    return "%.1f MB" % (n / 1048576.0) if n < 1073741824 else "%.2f GB" % (n / 1073741824.0)


def _refresh_icon(color: str, size: int = 16) -> QIcon:
    """画一枚环形箭头当「刷新清单」图标（2026-12-02 客户截图：按钮是个空方块）

    根因有两层，必须一起修：
      1) 全局 QSS 的 `QPushButton { padding: 7px 15px }` 会把 30px 宽的按钮
         内容区挤成 0 —— 和 theme.py 里 2026-11-07 那次「刷新键显示不全」
         是同一个坑，所以按钮要挂 objectName("IconBtn") 清零 padding；
      2) 原本文案是字符「⟳」(U+27F3)，这个码位很挑字体，缺字时就是一格
         空白（客户端截图红框里正是空白）。改用 QPainter 画圆弧 + 箭头，
         任何字体环境都画得出来。
    """
    dpr = 2
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.scale(dpr, dpr)
    pen = QPen(QColor(color))
    pen.setWidthF(1.8)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    r = QRectF(2.4, 2.4, size - 4.8, size - 4.8)
    p.drawArc(r, 320 * 16, -262 * 16)      # 顺时针扫一圈，缺口留给箭头
    # 箭头落在弧的终点（58°），指向顺时针前进方向；尺寸按 16px 图标调过，
    # 太小会糊成一个点（实测 3px 的三角在 150% 缩放下就是像素噪点）
    th = math.radians(58)
    cx, cy, rad = r.center().x(), r.center().y(), r.width() / 2.0
    tipx, tipy = cx + rad * math.cos(th), cy - rad * math.sin(th)
    tx, ty = math.sin(th), math.cos(th)                 # 切线方向
    nx, ny = math.cos(th), -math.sin(th)                # 法线
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawPolygon(QPolygonF([
        QPointF(tipx + tx * 5.2, tipy + ty * 5.2),
        QPointF(tipx + nx * 3.9, tipy + ny * 3.9),
        QPointF(tipx - nx * 3.9, tipy - ny * 3.9),
    ]))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return QIcon(pm)


class _RefreshBtn(QPushButton):
    """「刷新清单」按钮：图标颜色必须跟着主题走

    2026-12-03 实测：QIcon 是把颜色**画进 pixmap** 的，而主窗的构造顺序是
    「先建页面 → 再 apply_theme」（main_window.py:358 建页面、434 才上主题）。
    所以构造时拿到的是默认深色口径的浅灰箭头，切到浅色主题后就是浅灰压浅底
    ——看着仍然是个空按钮（客户 12-02 报的空方块就是这么来的，只修 padding
    和字体字符还不够）。

    做法：QSS 重新应用时 Qt 会给控件发 StyleChange/PaletteChange，这时候按
    「当前」主题色重画一次图标。比在每个主题切换调用点手动刷新可靠。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("IconBtn")      # 清零 padding，否则图标被裁
        self.setFixedSize(30, 28)
        self.setIconSize(QSize(16, 16))
        self.setCursor(Qt.PointingHandCursor)
        self._repaint_icon()

    def _repaint_icon(self):
        self.setIcon(_refresh_icon(theme.fg("#dbe3ee")))

    def changeEvent(self, e):
        if e.type() in (QEvent.StyleChange, QEvent.PaletteChange):
            self._repaint_icon()
        super().changeEvent(e)


def pending_model_switch(want: str, loaded: str, running: bool,
                         want_ready: bool) -> bool:
    """运行中「下拉选的模型」是否与「正在加载的模型」不一致（= 待切换）

    抽成纯函数是为了能单测——它决定按钮是「停止本地服务」还是「应用并重启」，
    判错会让用户点一下就把服务停了却没重启，或者以为切了其实没切。

    2026-11-19 用户反馈（客户疑问）：「启动后能直接切模型吗？还是要先保存再重启？」
    原实现里切下拉只 refresh()，服务照跑旧模型、界面也无任何提示，很容易误解。
    现在：有差异且新模型已就绪 → 按钮变「应用并重启」，一次点击完成停+启。
    新模型没下载则不算待切换（重启也没用），由界面另外提示先下载。
    """
    if not running:
        return False
    w = str(want or "").strip()
    c = str(loaded or "").strip()
    if not w or not c or w == c:
        return False
    return bool(want_ready)


def _backend_hint(vision=None) -> str:
    """说明文案：必须按本机实际会走的后端写，否则是误导（2026-11-19）

    老文案一律写「纯 CPU 运行，不占用显存」，但 AMD / Intel 机器现在会装
    Vulkan 包跑在显卡上——继续写「纯 CPU」就是骗人。核显又必须说清它仍走
    CPU 推理（-ngl 0），否则用户会以为装完就变快。

    **刻意写成整句分支，不用字符串拼接**：i18n 是查表翻译，把两段 T()
    拼起来的整句在英文包里查不到，会漏译（tests/i18n_leftover.py 直接报）。
    vision 传 None 表示还没选模型（此时不追加看图说明）。
    """
    backend = local_llm.detect_backend()
    igpu = False
    if backend == "vulkan":
        try:
            from app.bootstrap import detect_gpu
            igpu = bool(getattr(detect_gpu(), "is_igpu", False))
        except Exception:
            igpu = False

    if vision is None:
        if backend != "vulkan":
            return T("可选组件：不进安装包，按需下载。纯 CPU 运行，"
                     "不占用显存，出图时互不影响。")
        if igpu:
            return T("可选组件：不进安装包，按需下载。检测到核显，按 CPU 推理运行"
                     "（核显 GPU 卸载实测更慢，不启用）。")
        return T("可选组件：不进安装包，按需下载。将用 Vulkan 后端在显卡上推理，"
                 "占用少量显存；若与出图冲突可切回 CPU。")

    if backend != "vulkan":
        return (T("启动后为纯 CPU 推理，不占用显存；可看图、可调用工具。")
                if vision else
                T("启动后为纯 CPU 推理，不占用显存；该模型只能对话与调工具，不能看图。"))
    if igpu:
        return (T("启动后按 CPU 推理（核显不启用 GPU 卸载）；可看图、可调用工具。")
                if vision else
                T("启动后按 CPU 推理（核显不启用 GPU 卸载）；该模型只能对话与调工具，"
                  "不能看图。"))
    return (T("启动后用 Vulkan 后端在显卡上推理；可看图、可调用工具。")
            if vision else
            T("启动后用 Vulkan 后端在显卡上推理；该模型只能对话与调工具，不能看图。"))


class _FetchWorker(QThread):
    """下载二进制或模型（下载器本身是阻塞的，必须离开 UI 线程）

    2026-12-02：多了 control —— 「暂停」「取消」把它 stop() 掉，下载器逐块
    检查后自己关句柄退出（协作式）。不 terminate()：强杀会留下半块写入的
    .part，续传时 sha 校验必失败、又得从 0 重来。
    """

    sig_done = Signal(bool, str)

    def __init__(self, kind: str, mid: str = "", control=None, parent=None):
        super().__init__(parent)
        self._kind = kind
        self._mid = mid
        self._control = control

    def _halted(self) -> bool:
        try:
            return bool(self._control is not None and self._control.stopped())
        except Exception:
            return False

    def run(self):
        try:
            if self._kind == "bin":
                ok = local_llm.download_binary(log=lambda *_: None,
                                               control=self._control)
                self.sig_done.emit(ok, "" if (ok or self._halted())
                                   else "组件下载失败，检查网络后重试")
            else:
                ok = local_llm.download_model(self._mid, log=lambda *_: None,
                                              control=self._control)
                self.sig_done.emit(ok, "" if (ok or self._halted())
                                   else "模型下载失败，检查网络后重试")
        except Exception as e:                     # 线程里异常必须自己咽掉
            self.sig_done.emit(False, str(e))


class _ServerWorker(QThread):
    """启动要等 /health 就绪（最多 90s），同样不能占 UI 线程"""

    sig_done = Signal(bool, str)

    def __init__(self, mid: str, port: int = 0, ctx: int = 0, parent=None):
        super().__init__(parent)
        self._mid = mid
        self._port = port
        self._ctx = ctx

    def run(self):
        try:
            ok = local_llm.SERVER.start(self._mid,
                                        ctx=self._ctx or local_llm.DEFAULT_CTX,
                                        port=self._port, log=lambda *_: None)
            # 文案必须诚实：这里最常见的失败是进程崩溃退出，而不是"端口被占"
            # （端口冲突时组件自己会顺延，压根不会走到这里）。确切原因看控制台日志。
            self.sig_done.emit(ok, "" if ok else "启动失败：进程异常退出，详情见「控制台」日志")
        except Exception as e:
            self.sig_done.emit(False, str(e))


class _ProbeWorker(QThread):
    """后台读 /props（会发 HTTP，最多 2.5s，绝不能放 UI 线程）

    用途：程序重启后服务还在跑、或 info 因异常为空时，补一次「实际加载了什么」。
    """

    sig_done = Signal()

    def run(self):
        try:
            local_llm.SERVER.info = local_llm.SERVER.loaded()
        except Exception:
            pass
        self.sig_done.emit()


class LocalLlmCard(QGroupBox):
    """本地模型（可选组件）"""

    sig_apply = Signal(str, str, str)     # provider_id, base_url, model_id
    # git 清单后台拉取完成（True=清单有变化、下拉已需重建）。从 daemon 线程
    # emit 是安全的：AutoConnection 跨线程自动走队列投递回 UI 线程。
    sig_catalog = Signal(bool)

    def __init__(self, cfg: dict, parent=None):
        super().__init__(T("本地模型（可选组件）"), parent)
        self.cfg = cfg
        self._worker = None
        self._kind = ""
        self._mid_dl = ""
        self._ctl = None                  # 本次下载的暂停/取消信号（app/dl_control）
        self._probe = None                # 后台读 /props 的线程
        self._probe_tried = 0             # 连续失败上限，防死循环探测
        self._dead = False                # shutdown 后置真：拦定时器/线程回投
        self._cat_thread = None           # 清单拉取 daemon 线程
        self._cat_manual = False          # 本次拉取是用户点「刷新清单」触发的
        self._cat_meta = {}               # 上次 load() 的 meta（source/count）
        self._pending = False             # 运行中改了模型选择、尚未重启生效
        self._dl_t0 = 0.0                 # 本次下载的起算时间（0 字节时给提示用）
        self._timer = QTimer(self)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self._tick)

        v = QVBoxLayout(self)
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(8)

        # ---- 第一行：状态 + 主操作 ----
        row = QHBoxLayout()
        row.setSpacing(8)
        self.lb_state = QLabel("—")
        row.addWidget(self.lb_state)
        # 动态值（体积/端口/地址）单独成控件：i18n 是「控件文本精确匹配词表」，
        # 把数字拼进句子会让键每次都变，英文模式下永远退回中文（项目 i18n 铁律）
        self.lb_detail = QLabel("")
        self.lb_detail.setWordWrap(True)
        self.lb_detail.setStyleSheet("color:%s; font-size:11px;" % theme.fg("#6c7a8c"))
        row.addWidget(self.lb_detail, 1)
        self.b_install = QPushButton(T("安装组件"))
        self.b_install.clicked.connect(self._on_install)
        row.addWidget(self.b_install)
        v.addLayout(row)

        # ---- 当前加载（2026-11-16 用户需求：启动后要能看出「实际在用哪个模型」）----
        # 数据来源是 llama-server 的 /props 自报，不是我们启动时传的参数——
        # 下拉框可以随便切，只有这份代表「正在跑的那个」。
        self.w_loaded = QWidget()
        row_l = QHBoxLayout(self.w_loaded)
        row_l.setContentsMargins(0, 0, 0, 0)
        row_l.setSpacing(6)
        self.lb_loaded_cap = QLabel(T("当前加载"))
        self.lb_loaded_cap.setStyleSheet(
            "color:%s; font-size:11px;" % theme.fg("#6c7a8c"))
        row_l.addWidget(self.lb_loaded_cap)
        self.lb_loaded = QLabel("")
        self.lb_loaded.setTextInteractionFlags(Qt.TextSelectableByMouse)
        row_l.addWidget(self.lb_loaded)
        self.lb_loaded_meta = QLabel("")
        self.lb_loaded_meta.setStyleSheet(
            "color:%s; font-size:11px;" % theme.fg("#6c7a8c"))
        row_l.addWidget(self.lb_loaded_meta)
        row_l.addStretch(1)
        self.w_loaded.hide()
        v.addWidget(self.w_loaded)

        # ---- 进度条（下载中才显示）----
        self.bar = QProgressBar()
        self.bar.setTextVisible(True)
        self.bar.setFixedHeight(16)
        self.bar.hide()
        v.addWidget(self.bar)

        # ---- 第二行：模型选择 + 下载 ----
        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.cb_model = QComboBox()
        # 先同步吃缓存（不联网、不卡构造）：上次拉到的 git 清单立即生效；
        # 缓存缺失/损坏时 apply_cache 返回 False，保持内置清单不动。
        try:
            local_llm_catalog.apply_cache()
        except Exception:
            pass
        saved = str((cfg.get("settings") or {}).get("local_llm_model") or "")
        self._fill_models(saved)
        self.cb_model.currentIndexChanged.connect(lambda *_: self.refresh())
        row2.addWidget(self.cb_model, 1)
        # 手动刷新清单（2026-12-02 客户反馈「模型没更新到」）：自动拉取有 12h
        # 缓存，用户推了新配置或想让新模型立刻出现时不能干等，给个显式入口。
        # 图标是画出来的，见 _refresh_icon 的注释（字符「⟳」在客户机上显示成空白）；
        # 颜色随主题重画，见 _RefreshBtn 的注释（构造时主题还没应用）
        self.b_reload = _RefreshBtn()
        self.b_reload.setToolTip(T("立即从 git 重新拉取模型清单"))
        self.b_reload.setAccessibleName(T("刷新清单"))
        self.b_reload.clicked.connect(self._on_reload_catalog)
        row2.addWidget(self.b_reload)
        self.b_model = QPushButton(T("下载模型"))
        self.b_model.clicked.connect(self._on_download_model)
        row2.addWidget(self.b_model)
        # 暂停 / 取消（2026-12-02 客户：「开始下载之后不能停止」）
        # 只在下载中或存在残留时出现，平时不占版面。
        self.b_pause = QPushButton(T("暂停"))
        self.b_pause.setToolTip(T("暂停下载：已下载的部分保留，之后可继续（断点续传）"))
        self.b_pause.clicked.connect(self._on_pause)
        row2.addWidget(self.b_pause)
        self.b_cancel = QPushButton(T("取消"))
        self.b_cancel.setToolTip(T("取消下载，并清理已下载的临时文件"))
        self.b_cancel.clicked.connect(self._on_cancel)
        row2.addWidget(self.b_cancel)
        self.b_pause.hide()
        self.b_cancel.hide()
        v.addLayout(row2)

        # ---- 第三行：启停 + 移除 ----
        row3 = QHBoxLayout()
        row3.setSpacing(8)
        self.b_server = QPushButton(T("启动本地服务"))
        self.b_server.clicked.connect(self._on_toggle_server)
        row3.addWidget(self.b_server)
        self.b_apply = QPushButton(T("设为当前 AI 服务商"))
        self.b_apply.clicked.connect(self._on_apply)
        self.b_apply.hide()
        row3.addWidget(self.b_apply)
        row3.addStretch(1)
        # 清单换过之后，旧模型文件会留在 models 目录里白占空间（0.6B 那份 378 MB）。
        # 有孤儿才显示，点一下清掉。
        self.b_orphan = QPushButton(T("清理残留模型"))
        self.b_orphan.setToolTip(T("删除已不在模型清单里的权重文件"))
        self.b_orphan.clicked.connect(self._on_cleanup_orphans)
        row3.addWidget(self.b_orphan)
        self.b_remove = QPushButton(T("移除组件"))
        self.b_remove.clicked.connect(self._on_remove)
        row3.addWidget(self.b_remove)
        v.addLayout(row3)

        self.lb_hint = QLabel("")
        self.lb_hint.setWordWrap(True)
        self.lb_hint.setStyleSheet("color:%s; font-size:11px;" % theme.fg("#6c7a8c"))
        v.addWidget(self.lb_hint)

        self.refresh()

        # ---- git 清单后台刷新（构造 6 秒后触发一次，不抢启动带宽）----
        # 分工见 local_llm_catalog 模块头：构造时已同步吃缓存，这里只负责
        # 「缓存过期/首次运行」时联网拉新；拉到且内容有变才重建下拉。
        self._cat_timer = QTimer(self)
        self._cat_timer.setSingleShot(True)
        self._cat_timer.setInterval(6000)
        self._cat_timer.timeout.connect(self._start_catalog_fetch)
        self.sig_catalog.connect(self._on_catalog_done)
        self._cat_timer.start()

    # ------------------------------------------------------------ 清单热更新
    def _fill_models(self, prefer: str = ""):
        """按（可能刚热替换过的）local_llm.MODELS 重建模型下拉。

        构造与「git 清单拉到新配置」共用同一段填充逻辑——两条路径的
        回退规则必须一致，否则热更新后选中项行为会和首次启动不一样。
        prefer：优先保留的选中 id（构造时是配置里存的，热更新时是当前项）；
        它已不在清单里就回退到「磁盘上已下载的那个」，再回退第一项。
        重建期间 blockSignals：逐项 addItem 会连发 currentIndexChanged，
        每次都 refresh() 纯浪费且状态会闪。
        """
        self.cb_model.blockSignals(True)
        self.cb_model.clear()
        for m in local_llm.MODELS:
            self.cb_model.addItem(T(m["name"]), m["id"])
            i = self.cb_model.count() - 1
            self.cb_model.setItemData(
                i, "%s · %s" % (m["note"], _mb(local_llm.model_total(m["id"]))),
                Qt.ToolTipRole)
        idx = self.cb_model.findData(str(prefer or "")) if prefer else -1
        if idx < 0:
            # 清单变化后 prefer 可能指向已移除的模型。以前一律回落到列表
            # 第一项（还要再下 1.1 GB），现在优先选磁盘上已经有的那个。
            idx = next((i for i in range(self.cb_model.count())
                        if local_llm.has_model(self.cb_model.itemData(i))), 0)
        if self.cb_model.count():
            self.cb_model.setCurrentIndex(
                idx if 0 <= idx < self.cb_model.count() else 0)
        self.cb_model.blockSignals(False)

    def _start_catalog_fetch(self, force: bool = False):
        """daemon 线程拉 git 清单（多源轮换最坏 4 源×12s，绝不能占 UI 线程）。

        force=True 跳过「12h 缓存还新鲜」的短路直接回源——给「我刚推了清单，
        想让客户立刻看到」留口子（2026-12-02 客户反馈「模型没更新到」）。
        load() 永不抛错永不返回空；apply() 内容没变返回 False——两种情况
        都不需要动 UI。线程里只碰 local_llm / catalog 这些纯 Python 对象，
        回 UI 线程靠 sig_catalog 队列投递。
        """
        if self._dead or self._cat_thread is not None:
            return
        self._cat_manual = bool(force)

        def _go():
            changed = False
            meta = {}
            try:
                models, meta = local_llm_catalog.load(
                    force=force, log=lambda *_: None)
                changed = local_llm_catalog.apply(models)
            except Exception:
                changed = False
                meta = {}
            self._cat_meta = meta or {}
            if not self._dead:
                try:
                    self.sig_catalog.emit(bool(changed))
                except RuntimeError:
                    pass        # 卡片已被销毁，无人接收，丢弃即可

        self._cat_thread = threading.Thread(
            target=_go, daemon=True, name="llm-catalog")
        self._cat_thread.start()

    def _on_reload_catalog(self):
        """「刷新清单」：点一下就回源，不等 12h 缓存（按钮期间禁用防连点）"""
        if self._cat_thread is not None:
            return
        try:
            self.b_reload.setEnabled(False)
            self.lb_hint.setText(T("正在从 git 拉取模型清单…"))
        except RuntimeError:
            return
        self._start_catalog_fetch(force=True)

    def _on_catalog_done(self, changed: bool):
        self._cat_thread = None
        manual = self._cat_manual
        self._cat_manual = False
        if self._dead:
            return
        if changed:
            try:
                keep = self.cb_model.currentData() or ""
                self._fill_models(keep)     # 保留用户当前选中，没了按规则回退
                self.refresh()
            except RuntimeError:
                return
        if not manual:
            return
        # 手动刷新的结果一定要回话：用户点了按钮却「什么都没变」会以为坏了
        try:
            self.b_reload.setEnabled(True)
            src = str((self._cat_meta or {}).get("source") or "")
            n = len(local_llm.MODELS)
            if src in ("cache", "stale-cache", "builtin"):
                self.lb_hint.setText(
                    T("⚠ 清单拉取失败（网络或镜像不可用），当前仍是 %d 个模型的本地清单")
                    % n)
            elif changed:
                self.lb_hint.setText(T("✅ 清单已更新，共 %d 个模型") % n)
            else:
                self.lb_hint.setText(T("清单已是最新，共 %d 个模型") % n)
            QTimer.singleShot(6000, self._restore_hint)
        except RuntimeError:
            pass

    def _restore_hint(self):
        """手动刷新的提示挂 6 秒后回到常规提示（refresh 会重算）"""
        if self._dead:
            return
        try:
            self.refresh()
        except RuntimeError:
            pass

    # ------------------------------------------------------------ 状态渲染
    def _render_loaded(self, running: bool):
        """「当前加载」那一行：模型名 + 上下文 + 量化类型

        数据来自 SERVER.info（服务端 /props 自报）。拿不到就先写「读取中…」
        并在**后台线程**补一次——这个请求最长 2.5 秒，放 UI 线程会卡界面。
        """
        if not running:
            self.w_loaded.hide()
            self._probe_tried = 0
            return
        info = local_llm.SERVER.info or {}
        self.w_loaded.show()
        if not info:
            self.lb_loaded.setText(
                T("读取中…") if self._probe_tried < 3 else T("（服务无响应）"))
            self.lb_loaded_meta.setText("")
            self._probe_async()
            return
        self.lb_loaded.setText(str(info.get("name") or T("（未知模型）")))
        bits = []
        if info.get("ctx"):
            bits.append(T("上下文 %s") % info["ctx"])
        if info.get("ftype"):
            bits.append(str(info["ftype"]))
        if info.get("vision"):
            bits.append(T("可看图"))
        self.lb_loaded_meta.setText(" · ".join(bits))
        self.lb_loaded.setToolTip(str(info.get("path") or ""))

    def _probe_async(self):
        if self._probe is not None or self._probe_tried >= 3:
            return
        self._probe_tried += 1
        self._probe = _ProbeWorker(self)
        self._probe.sig_done.connect(self._on_probe_done)
        self._probe.start()

    def _on_probe_done(self):
        if self._probe is not None:
            self._probe.wait(1000)
            self._probe = None
        self.refresh()

    def refresh(self):
        installed = local_llm.is_installed()
        running = local_llm.SERVER.running
        # 两个模型身份必须分开（2026-11-19）：
        #   loaded_mid = 正在跑的（「当前加载」行以此为准，绝不跟着下拉变，否则骗人）
        #   sel_mid    = 下拉选中的（「下载模型」按钮与重启目标看它）
        # 以前只有一个 mid（运行中就等于 loaded），于是运行中切到「尚未下载」的模型时，
        # 下载按钮仍显示「模型已就绪」且点不动——客户那个困惑的直接来源。
        loaded_mid = ((local_llm.SERVER.model_id
                       or (local_llm.SERVER.info or {}).get("model_id"))
                      if running else "") or ""
        sel_mid = self.cb_model.currentData() or ""
        sel_ok = installed and bool(sel_mid) and local_llm.has_model(sel_mid)
        # 待切换：运行中且下拉与当前加载不一致，且新模型已就绪
        pending = pending_model_switch(sel_mid, loaded_mid, running, sel_ok)
        self._pending = pending
        busy = self._worker is not None
        # 有断点（.part）且还没下完 = 「继续下载」状态。软件闪退/关机留下的
        # .part 也走这里，所以重启后用户看到的是「继续下载」而不是从零开始。
        can_resume = bool(installed and sel_mid and not sel_ok
                          and self._partial_of(sel_mid) > 0)
        self._render_loaded(running)

        # 只剩一个模型时（2026-11-16 起清单里只有 VL-2B）别让下拉可点：
        # 只有一项还弹出列表，用户会以为漏加载了。文本仍可见，只是选不动。
        self.cb_model.setEnabled(installed and not busy
                                 and self.cb_model.count() > 1)
        self.b_install.setVisible(not installed)
        self.b_install.setEnabled(not busy)
        bin_part = self._partial_of("") if not installed else 0
        self.b_install.setText(T("继续安装") if bin_part > 0 else T("安装组件"))
        # 下载按钮按「下拉选中的」算：运行中也能为下一次切换提前下载
        self.b_model.setVisible(installed)
        self.b_model.setEnabled(installed and not sel_ok and not busy)
        self.b_model.setText(
            T("模型已就绪") if sel_ok else
            (T("下载中…") if (busy and self._kind == "model") else
             (T("继续下载") if can_resume else T("下载模型"))))
        # 暂停/取消：下载中或存在残留时才出现（平时不占版面）
        halted = bool(self._ctl is not None and self._ctl.stopped())
        self.b_pause.setVisible(busy)
        self.b_pause.setEnabled(busy and not halted)
        self.b_pause.setText(T("暂停"))
        self.b_cancel.setVisible(busy or can_resume or bin_part > 0)
        self.b_cancel.setEnabled((not busy) or not halted)
        self.b_server.setVisible(installed)
        self.b_server.setEnabled((sel_ok and not busy) or running)
        # 运行中切了模型 → 一键「应用并重启」，用户不用自己按「停止」再「启动」
        self.b_server.setText(
            T("应用并重启（约 15 秒）") if pending else
            (T("停止本地服务") if running else T("启动本地服务")))
        self.b_apply.setVisible(running)
        self.b_remove.setVisible(installed and not busy)
        self.b_remove.setEnabled(not running and not busy)
        orph = local_llm.orphans() if installed else []
        self.b_orphan.setVisible(bool(orph) and not busy)
        self.b_orphan.setToolTip(
            T("删除已不在模型清单里的权重文件：%s")
            % "、".join("%s（%s）" % (o["file"], _mb(o["size"])) for o in orph)
            if orph else "")

        if not installed:
            self.lb_state.setText(T("未安装"))
            _lo, _hi = local_llm.model_size_range()
            self.lb_detail.setText("%s + %.1f~%.1f GB"
                                   % (_mb(local_llm.active_bin()["size"]),
                                      _lo / 1073741824.0, _hi / 1073741824.0))
            if busy:
                self.lb_hint.setText(
                    T("下载中…可点「暂停」（断点保留）或「取消」（清掉临时文件）。"))
            elif bin_part > 0:
                self.lb_hint.setText(
                    T("组件上次没下完（已保存 %s），点「继续安装」接着下。")
                    % _mb(bin_part))
            else:
                self.lb_hint.setText(_backend_hint())
        elif running:
            # 运行中优先展示运行态：否则「切到未下载的模型」会被下面的
            # 「组件已就绪」分支盖掉，用户看不到服务其实还在跑。
            self.lb_state.setText(T("本地服务运行中"))
            # 地址后面补上「实际跑在哪」——GPU 名来自启动日志，比探测值可信
            gpu = getattr(local_llm.SERVER, "gpu_name", "")
            self.lb_detail.setText("%s  ·  %s"
                                   % (local_llm.SERVER.base_url.replace("/v1", ""),
                                      gpu or T("CPU 推理")))
            info = local_llm.SERVER.info or {}
            vision = bool(info.get("vision")) or bool(
                local_llm.get_model(loaded_mid or sel_mid).get("vision"))
            ctx_now = int(info.get("ctx") or 0)
            if pending:
                # 用户切了下拉但还没重启：这是本轮新增的最关键提示。
                # 注意说「上方」不是「右侧」——按钮在下拉框下面一行，提示在最底部。
                self.lb_hint.setText(
                    T("已选择「%s」，点上方「应用并重启」生效（当前仍在用「%s」）。")
                    % (local_llm.get_model(sel_mid)["name"],
                       local_llm.get_model(loaded_mid)["name"]))
            elif sel_mid and not sel_ok:
                # 切到了还没下载的模型：重启也没用，得先下载
                self.lb_hint.setText(
                    T("已选择「%s」，但它还没下载，先点「下载模型」再重启服务。")
                    % local_llm.get_model(sel_mid)["name"])
            elif ctx_now and ctx_now < 8000:
                # 内存不够时 start() 会自动退回小上下文，这时 400 会复发，
                # 必须让用户知道是「降级了」而不是「又出 bug 了」
                self.lb_hint.setText(
                    T("上下文只有 %s（内存不足已自动降级），长对话仍可能被拒（400）；"
                      "关掉其他程序后重启服务可恢复 8192。") % ctx_now)
            else:
                self.lb_hint.setText(
                    T("点「设为当前 AI 服务商」把地址填进上方表单，再点页面底部保存。")
                    if vision else
                    T("当前模型不支持看图，附图片会被忽略；需要看截图请换 Qwen3-VL-2B。"))
        elif not sel_ok:
            self.lb_state.setText(T("组件已就绪"))
            self.lb_detail.setText("%s" % _mb(local_llm.model_total(sel_mid)))
            got = self._partial_of(sel_mid)
            if busy:
                self.lb_hint.setText(
                    T("下载中…可点「暂停」（断点保留）或「取消」（清掉临时文件）。"))
            elif got > 0:
                # 用户手动暂停、软件闪退、关机断电都落在这里：.part 还在，
                # 点「继续下载」按 Range 续传（已在下载器里做了 2026-11-09 的
                # 「绝不烧断点」保护，这里只负责把话说清楚）
                self.lb_hint.setText(
                    T("上次没下完，已保存 %s。点「继续下载」从断点接着下；"
                      "不想要了就点「取消」清掉临时文件。") % _mb(got))
            else:
                self.lb_hint.setText(
                    T("请选择并下载一个模型，模型从 hf-mirror 下载，支持断点续传。"))
        else:
            self.lb_state.setText(T("配置完成 · 未启动"))
            self.lb_detail.setText("127.0.0.1:%d" % local_llm.DEFAULT_PORT)
            vision = bool(local_llm.get_model(sel_mid).get("vision"))
            self.lb_hint.setText(_backend_hint(vision))

    # ------------------------------------------------------------ 操作
    def _partial_of(self, mid: str) -> int:
        """已落盘但未完成的字节（mid 为空 = 组件包）

        进度条的 progress_of 会把「已就绪的正式文件」也算进去，所以在判断
        「有没有断点可续」时必须先排除已完成的——否则 100% 的模型也会挂出
        「继续下载」按钮。
        """
        try:
            if mid:
                if local_llm.has_model(mid):
                    return 0
                return int(local_llm.model_progress(mid))
            if local_llm.is_installed():
                return 0
            return int(local_llm.progress_of(local_llm.bin_pkg_path()))
        except Exception:
            return 0

    def _purge_partials(self, kind: str, mid: str) -> int:
        """删掉某次下载的临时文件（取消语义），返回释放字节

        只删 .part，绝不碰正式文件：取消的语义是「不要这次下载」，不是
        「把已下好的模型删了」。
        """
        paths = []
        if kind == "model" and mid:
            try:
                paths.append(local_llm.partial_path(local_llm.model_file(mid)))
                mm = local_llm.mmproj_file(mid)
                if mm:
                    paths.append(local_llm.partial_path(mm))
            except Exception:
                paths = []
        elif kind == "bin":
            try:
                paths = [local_llm.partial_path(local_llm.bin_pkg_path())]
            except Exception:
                paths = []
        freed = 0
        for p in paths:
            try:
                if p and os.path.isfile(p):
                    freed += os.path.getsize(p)
                    os.remove(p)
            except OSError:
                pass
        return freed

    def _start_fetch(self, kind: str, mid: str = ""):
        if self._worker is not None:
            return
        self._kind = kind
        self._mid_dl = mid
        self._ctl = DownloadControl()      # 每次下载一个新信号，别串台
        self._dl_t0 = time.time()          # 用于「还没收到首包」的提示判定
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.bar.show()
        self.bar.setFormat(T("下载中 %p%"))
        self._worker = _FetchWorker(kind, mid, self._ctl, self)
        self._worker.sig_done.connect(self._on_fetch_done)
        self._worker.start()
        self._timer.start()
        self.refresh()

    def _on_install(self):
        self._start_fetch("bin")

    def _on_download_model(self):
        self._start_fetch("model", self.cb_model.currentData())

    def _on_pause(self):
        """暂停：只发信号，不动文件。断点由下载器整理成可续传的连续前缀"""
        if self._worker is None or self._ctl is None:
            return
        self._ctl.stop("pause")
        self.b_pause.setEnabled(False)
        self.b_cancel.setEnabled(False)
        self.lb_hint.setText(T("正在暂停…"))

    def _on_cancel(self):
        """取消：下载中=叫停并清残留；空闲中=直接清上次的残留"""
        if self._worker is not None and self._ctl is not None:
            self._ctl.stop("cancel")
            self.b_pause.setEnabled(False)
            self.b_cancel.setEnabled(False)
            self.lb_hint.setText(T("正在取消…"))
            return
        # 空闲态：先问再删——可能是好几个 GB，删了就得从头下
        mid = self.cb_model.currentData() or ""
        got = self._partial_of(mid)
        if got <= 0:
            self.refresh()
            return
        r = QMessageBox.question(
            self, "ComfyHub",
            T("删除未完成的下载（%s）？已下载的部分会清空，下次从头下载。") % _mb(got),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        freed = self._purge_partials("model" if mid else "bin", mid)
        self.refresh()
        self.lb_hint.setText(T("已清理未完成的下载（%s）") % _mb(freed))

    def _on_fetch_done(self, ok: bool, msg: str):
        self._timer.stop()
        self.bar.hide()
        ctl = self._ctl
        kind, mid = self._kind, self._mid_dl
        self._ctl = None
        if self._worker is not None:
            self._worker.wait(1000)
            self._worker = None
        self._kind = ""
        self._mid_dl = ""
        # 叫停和失败必须分开：叫停时 msg 是空的（见 _FetchWorker），
        # 如果照旧弹「⚠ 下载失败」用户会以为出错了
        stopped = bool(ctl is not None and ctl.stopped())
        reason = getattr(ctl, "reason", "") if stopped else ""
        if not ok and reason == "cancel":
            freed = self._purge_partials(kind, mid)
            self.refresh()
            self.lb_hint.setText(T("已取消下载，临时文件已清理（%s）") % _mb(freed))
            return
        if not ok and reason == "pause":
            self.refresh()
            got = self._partial_of(mid if kind == "model" else "")
            self.lb_hint.setText(
                T("已暂停，断点已保存 %s。点「继续下载」接着下；"
                  "软件关掉或闪退后重新打开也是从这里续传。") % _mb(got))
            return
        self.refresh()
        if not ok:
            self.lb_hint.setText("⚠ " + (msg or T("下载失败")))

    def _tick(self):
        """进度条：轮询 .part 体积（下载器没有回调，轮询最省事也最稳）"""
        if self._kind == "bin":
            total = int(local_llm.active_bin()["size"])
            got = local_llm.progress_of(local_llm.bin_pkg_path())
        elif self._kind == "model" and self._mid_dl:
            # 视觉模型是「权重 + mmproj」两个文件，进度按合计算
            total = local_llm.model_total(self._mid_dl)
            got = local_llm.model_progress(self._mid_dl)
        else:
            return
        if total > 0:
            self.bar.setValue(min(1000, int(got * 1000 / total)))
            # 0 字节时别只给「0%」——用户会以为程序卡死（2026-11-19 反馈
            # 「组件卡在下载，一直显示 0M」）。下载器在换源/等首包，不是没反应。
            if got <= 0 and self._dl_t0 and (time.time() - self._dl_t0) > 6:
                self.bar.setFormat(T("正在连接下载源…"))
            else:
                self.bar.setFormat("%s / %s  (%%p%%)" % (_mb(got), _mb(total)))

    def _on_toggle_server(self):
        # 运行中且下拉换了模型 → 一键「应用并重启」：停掉旧模型后继续走启动流程。
        # 只有「没换模型」时才是纯粹停止。
        if local_llm.SERVER.running:
            if not getattr(self, "_pending", False):
                local_llm.SERVER.stop()
                self.refresh()
                return
            local_llm.SERVER.stop()
            self.refresh()
        mid = self.cb_model.currentData()
        self.b_server.setEnabled(False)
        self.lb_state.setText(T("正在启动（首次加载模型约 10~30 秒）…"))
        # 上下文长度可配（settings.local_llm_ctx）；默认 8192 是为了不再撞
        # 「4605 tokens exceeds 4096」这个 400。内存不够会自动降到 4096。
        try:
            ctx = int((self.cfg.get("settings") or {}).get("local_llm_ctx")
                      or local_llm.DEFAULT_CTX)
        except (TypeError, ValueError):
            ctx = local_llm.DEFAULT_CTX
        self._probe_tried = 0
        self._worker = _ServerWorker(mid, 0, ctx, self)
        self._worker.sig_done.connect(self._on_server_done)
        self._worker.start()

    def _on_server_done(self, ok: bool, msg: str):
        if self._worker:
            self._worker.wait(1000)
        self._worker = None
        self.refresh()
        if not ok:
            self.lb_hint.setText("⚠ " + (msg or T("启动失败")))
            return
        self._on_apply()

    def _on_apply(self):
        mid = local_llm.SERVER.model_id or (self.cb_model.currentData() or "")
        self.sig_apply.emit("local", local_llm.SERVER.base_url, mid)

    def _on_cleanup_orphans(self):
        from PySide6.QtWidgets import QMessageBox
        orph = local_llm.orphans()
        if not orph:
            self.refresh()
            return
        total = sum(int(o.get("size") or 0) for o in orph)
        listing = "\n".join("· %s（%s）" % (o["file"], _mb(o["size"])) for o in orph)
        r = QMessageBox.question(
            self, "ComfyHub",
            T("这些权重已不在模型清单里，删掉可释放 %s：\n\n%s\n\n确认删除？")
            % (_mb(total), listing),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        n, freed = local_llm.remove_orphans()
        self.refresh()
        self.lb_hint.setText(T("已清理 %d 个文件，释放 %s") % (n, _mb(freed)))

    def _on_remove(self):
        from PySide6.QtWidgets import QMessageBox
        sz = local_llm.dir_size(local_llm.install_root())
        r = QMessageBox.question(
            self, "ComfyHub",
            T("确定删除本地模型组件？将释放约 %s，已下载的模型会一并删除。") % _mb(sz),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        local_llm.SERVER.stop()
        local_llm.remove_installed()
        self.refresh()

    # ------------------------------------------------------------ 生命周期
    def stop_server(self):
        local_llm.SERVER.stop()

    def shutdown(self):
        """页面销毁/程序退出：停服务、停线程、停定时器"""
        self._dead = True                # 先立闸：拦掉清单线程的回投
        self._timer.stop()
        cat_timer = getattr(self, "_cat_timer", None)
        if cat_timer is not None:
            cat_timer.stop()
        if self._worker is not None:
            # 退出前先叫停（pause 语义）：下载器会把 .part 整理成可续传的前缀
            # 再退出，用户下次打开就是「继续下载」。直接 wait 会让 GB 级下载
            # 卡在 socket 超时上，关窗要等十几秒。
            if self._ctl is not None:
                try:
                    self._ctl.stop("pause")
                except Exception:
                    pass
            self._worker.wait(3000)
            self._worker = None
        if self._probe is not None:
            self._probe.wait(3000)
            self._probe = None
        # 清单线程是 daemon 且只做「拉 JSON + 换绑」，退出时最多再等 1s；
        # 没等到也不强杀——它不碰 UI，进程退出会顺带收掉。
        if self._cat_thread is not None:
            self._cat_thread.join(1.0)
            self._cat_thread = None
        local_llm.SERVER.stop()
