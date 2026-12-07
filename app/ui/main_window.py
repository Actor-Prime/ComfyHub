# -*- coding: utf-8 -*-
"""主窗口：窄图标导航 + 全局顶栏（对标管理大师布局）"""
import os
import time as _time
import uuid

from PySide6.QtCore import QSize, Qt, QRect, QRectF, QTimer, QEvent, QItemSelectionModel
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor
from app.ui.nav import NAV
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QListWidget,
    QListWidgetItem, QStackedWidget, QLabel, QMessageBox, QComboBox,
    QPushButton, QFrame, QDialog, QApplication,
)

from app.config import load_config, save_config
from app.proc_manager import ProcManager
from app.ui.title_bar import (TitleBar, install_window_grips,
                              layout_grips, set_grips_visible)

# (emoji, 文字) —— 窄条导航：图标上、文字下
# 上溯三层：开发环境 = 项目根/app/ui -> 项目根；打包后 = _internal/app/ui -> _internal
# （assets 在 _internal/assets，spec datas=('F:/ComfyHub/assets', 'assets')）
# 只上溯两层会在打包后指向 _internal/app/assets → 托盘图标加载失败（2026-10-26 修复）
ASSETS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "assets")

NAV_ITEMS = [
    ("🏠", "工作台"),
    ("🎛️", "ComfyUI"),
    ("🧩", "插件管理"),
    ("🛡️", "环境管理"),
    ("📦", "模型库"),
    ("🧬", "工作流"),
    ("🤖", "AI 助手"),
    ("🧰", "工具台"),
    ("🖥️", "控制台"),
    ("⚙️", "系统设置"),
]


class _Backdrop(QWidget):
    """主窗背景层（2026-11-01 自定义主题）：负责画用户背景图。

    只有「自定义」主题才画图，其余主题补一层与主题一致的低色兜底，
    避免 rgba 面板叠在未绘制区域上出现花屏。图片按 cover 方式裁切铺满，
    并按面板不透明度压暗 —— 面板越透，图越暗，保证文字始终可读。
    2026-11-14 方案 A/B：resolved 由图片亮度自适应决定（偏亮图自动翻成
    浅色极性）；可选高斯模糊（设置页「背景模糊」滑杆）抹平局部明暗差。
    """

    _BLUR_CACHE = {}     # (path, blur) -> QPixmap，跨实例复用

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pix = QPixmap()
        self._alpha = 1.0
        self._resolved = "dark"
        self._blur = 0
        self._zoom = 1.0
        self._off_x = 0.0
        self._off_y = 0.0
        self._key = None

    def set_background(self, image_path: str, alpha: float, resolved: str,
                       blur: int = 0, zoom: float = 1.0,
                       off_x: float = 0.0, off_y: float = 0.0):
        self._alpha = alpha
        self._resolved = resolved
        self._blur = int(blur or 0)
        # 配置文件可能被手改出脏值：类型/范围都兜底，别让主窗起不来
        try:
            self._zoom = max(1.0, min(4.0, float(zoom)))
        except (TypeError, ValueError):
            self._zoom = 1.0
        try:
            self._off_x = max(-0.5, min(0.5, float(off_x)))
        except (TypeError, ValueError):
            self._off_x = 0.0
        try:
            self._off_y = max(-0.5, min(0.5, float(off_y)))
        except (TypeError, ValueError):
            self._off_y = 0.0
        key = (image_path or "", self._blur)
        if key != self._key:
            self._key = key
            self._pix = self._load(image_path or "", self._blur)
        self.update()

    @classmethod
    def _load(cls, path: str, blur: int) -> QPixmap:
        """加载背景图：先压到 1600px 内再模糊（大图直接糊会卡秒级）。"""
        cache = cls._BLUR_CACHE
        hit = cache.get((path, blur))
        if hit is not None:
            return hit
        pm = QPixmap(path) if (path and os.path.isfile(path)) else QPixmap()
        if not pm.isNull():
            if pm.width() > 1600 or pm.height() > 1600:
                pm = pm.scaled(1600, 1600, Qt.KeepAspectRatio,
                               Qt.SmoothTransformation)
            if blur > 0:
                pm = _blur_pixmap(pm, blur)
        cache[(path, blur)] = pm
        # 缓存只留最近 4 张，防用户狂换图撑内存
        while len(cache) > 4:
            cache.pop(next(iter(cache)))
        return pm

    def paintEvent(self, _ev):
        p = QPainter(self)
        r = self.rect()
        light = (self._resolved == "light")
        p.fillRect(r, QColor("#f7f8fa" if light else "#1e2229"))
        if self._pix.isNull():
            return
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        # 模糊的边缘会有透明羽化圈：按模糊半径把计算用的视口外扩一圈，
        # 让羽化落在窗口外，四边不会出现一圈"虚边"
        pad = self._blur * 2
        vw, vh = r.width() + pad * 2, r.height() + pad * 2
        # 与调整窗预览同一套 cover 几何（短边贴边基准 + 等比放大 + 偏移），
        # 保证用户在调整窗里摆的位置和主窗实际效果一致
        from app.ui.bg_adjust import cover_geometry
        iw, ih = self._pix.width(), self._pix.height()
        dw, dh, dx, dy = cover_geometry(vw, vh, iw, ih,
                                        self._zoom, self._off_x, self._off_y)
        p.drawPixmap(QRectF(-pad + dx, -pad + dy, dw, dh), self._pix,
                     QRectF(0, 0, iw, ih))
        # 固定轻度压暗/提亮：保证文字在花哨照片上可读，但不要压掉图片本身
        # （早期按 1-alpha 取值，面板越透图越黑，实测等于把壁纸抹掉了）
        p.fillRect(r, QColor(255, 255, 255, 36) if light else QColor(0, 0, 0, 52))


def _blur_pixmap(pm: QPixmap, radius: int) -> QPixmap:
    """高斯模糊（QGraphicsBlurEffect 场景渲染），radius 0~24px。"""
    from PySide6.QtWidgets import (QGraphicsScene, QGraphicsPixmapItem,
                                   QGraphicsBlurEffect)
    scene = QGraphicsScene()
    item = QGraphicsPixmapItem(pm)
    eff = QGraphicsBlurEffect()
    eff.setBlurRadius(radius)
    eff.setBlurHints(QGraphicsBlurEffect.QualityHint)
    item.setGraphicsEffect(eff)
    scene.addItem(item)
    out = QPixmap(pm.size())
    out.fill(Qt.transparent)
    p = QPainter(out)
    scene.render(p, QRectF(out.rect()))
    p.end()
    return out


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ComfyHub — ComfyUI 多实例管理器")
        self.resize(1180, 780)
        # 最小可压缩尺寸（2026-11-08 用户要求「最好有个最小的压缩像素，避免压缩太多
        # UI 显示错误」）：
        #   · 宽 1280 —— 导航 88 + 内容 1192；实例设置页行「标签 220 + 控件 700」仍余
        #     142px，控件不会被压到 min 300、下拉框也不会顶到卡片边。
        #     取 1280 而不是 1320/1360：1280 是 720p 屏的满宽，任何常见屏都放得下，
        #     再大会在某些笔记本上顶出屏幕右边。
        #   · 高 720 —— 导航项高由 _fit_nav() 按可用高度自适应（10 项在 720 高
        #     下自动收到 ~56px，不出滚动条）；再高会顶出 1366×768 笔记本的可用
        #     高度（扣任务栏约 728）。
        #   · 屏幕本身不够大时（小屏/高分屏缩放）自动降下限，绝不让窗口顶出屏幕。
        _mw, _mh = 1280, 720
        try:
            from PySide6.QtWidgets import QApplication
            _scr = QApplication.primaryScreen().availableGeometry()
            if _scr.width() - 40 < _mw:
                _mw = max(1024, _scr.width() - 40)
            if _scr.height() - 80 < _mh:
                _mh = max(640, _scr.height() - 80)
        except Exception:
            pass
        self.setMinimumSize(_mw, _mh)
        # 无边框窗口（2026-11-14）：系统标题栏 + 应用顶栏两层横条叠着被用户
        # 嫌「显得很廉价」（参考 ComfyUI 管理大师的融合效果）。转 Frameless
        # 后 TitleBar 一条栏同时当标题栏和工具栏，内容区从它下面直接开始。
        self.setWindowFlag(Qt.FramelessWindowHint, True)
        self.setWindowIcon(QIcon(os.path.join(ASSETS_DIR, "icon.ico")))
        self.cfg = load_config()
        # 旧配置里的明文密钥 → 启动时就加密落盘（2026-11-06，一次性迁移）
        if self.cfg.pop("_migrate_key", False):
            try:
                from app.config import save_config
                save_config(self.cfg)
            except Exception:
                pass
        self.procs = ProcManager()
        # 隧道（2026-12-01，0.8.40 T06）：管理器 + 回调桥，必须在建页之前就绪 ——
        # 「🛠 远程运维」页签构造时会读 tunnel_manager 决定按钮是否可点。
        from app import tunnel as _tunnel
        from app.workers import TunnelBridge as _TunnelBridge
        self.tunnel_manager = _tunnel.TunnelManager()
        self.tunnel_bridge = _TunnelBridge()
        self.tunnel_bridge.sig_state.connect(self._on_tunnel_state)
        self.tunnel_bridge.sig_log.connect(self._on_tunnel_log)
        self._tunnel_worker = None
        self._insecure_shown = set()    # 本会话已提示过明文告警的实例 id（D3 只提示一次）
        self._quit_direct = False    # 托盘「退出」直通标志（防被关闭行为「最小化」分支截胡）
        self._nav_row = 0            # 上一次停在哪一页（切页拦截要据此退回）
        self._nav_guard_off = False  # 主窗自己跳页时关掉切页拦截（不然会自己拦自己）
        self._nav_pending = None     # 已收到、还没处理的切页请求行（延迟到下一轮事件循环）
        self._nav_flushing = False   # 延迟处理已排队/正在执行（防重入，也防叠第二个拦截框）
        self._closing = False        # 正在退出（worker 回调别再来改界面/弹框）
        self._gpu_monitor = None     # 显卡监控栏（0.8.42 T02）：Tool 顶层窗，退出必须显式关

        central = _Backdrop()
        central.setObjectName("Backdrop")   # QSS 里 #Backdrop 需透明（自定义主题露图片）
        self._backdrop = central
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------- 左：窄导航条 ----------
        side = QWidget()
        side.setObjectName("NavRail")
        side.setFixedWidth(88)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 10)
        sv.setSpacing(4)
        logo_box = QWidget()
        lv = QVBoxLayout(logo_box)
        lv.setContentsMargins(0, 8, 0, 4)
        lv.setSpacing(2)
        icon_label = QLabel()
        # 侧边栏 logo 用 logo.png（256×256）——QPixmap 直接载 icon.ico 只会拿到
        # 16×16 最小帧，放大到 40×40 会发糊（2026-10-30 用户反馈）；ico 留给
        # 窗口/托盘图标（QIcon 会按尺寸挑最合适的帧，不受影响）
        icon_pixmap = QPixmap(os.path.join(ASSETS_DIR, "logo.png"))
        if icon_pixmap.isNull():
            icon_pixmap = QPixmap(os.path.join(ASSETS_DIR, "icon.ico"))
        if not icon_pixmap.isNull():
            # 按 devicePixelRatio 渲染，高 DPI 缩放下保持清晰
            dpr = self.devicePixelRatioF() or 1.0
            pm = icon_pixmap.scaled(int(40 * dpr), int(40 * dpr),
                                    Qt.KeepAspectRatio, Qt.SmoothTransformation)
            pm.setDevicePixelRatio(dpr)
            icon_label.setPixmap(pm)
        icon_label.setAlignment(Qt.AlignCenter)
        lv.addWidget(icon_label)
        logo = QLabel("ComfyHub")
        logo.setObjectName("NavLogo")
        logo.setAlignment(Qt.AlignCenter)
        lv.addWidget(logo)
        logo_box.setStyleSheet("background: transparent;")
        sv.addWidget(logo_box)
        sv.addSpacing(6)

        self.nav = QListWidget()
        self.nav.setViewMode(QListWidget.IconMode)
        self.nav.setFlow(QListWidget.TopToBottom)
        self.nav.setWrapping(False)
        self.nav.setUniformItemSizes(True)
        self.nav.setSpacing(4)
        # 侧边栏导航绝不能拖（2026-11-08 用户报障：按钮能被拖走/拖乱）——
        # QListWidget 在 IconMode 下默认就是 DragDrop + movement=Free，得显式关掉，
        # 否则按一下拖一下，导航项就被拽出原位
        self.nav.setDragDropMode(QListWidget.NoDragDrop)
        self.nav.setDragEnabled(False)
        self.nav.setAcceptDrops(False)
        self.nav.setDropIndicatorShown(False)
        self.nav.setMovement(QListWidget.Static)
        # 竖排导航永远不需要横向滚动（2026-12-02）：项宽 76 + QSS border 偶尔
        # 撑出 2px 就会冒水平滚动条，吃掉 12px 高度 → 垂直方向反而溢出，形成
        # 「横向溢出→纵向溢出」的连锁（客户小屏复现时 scrollMax 从 0 变 16）。
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        for icon, text in NAV_ITEMS:
            item = QListWidgetItem(f"{icon}\n{text}")
            # 2026-11-08：56 → 64，图标与文字留出呼吸感；宽度跟着侧栏走
            # 第 2 版：段间距已由 QSS margin 5px + spacing 4 撑开，项高回落到 62，
            # 9 项总高不变但每块更紧凑、间隙更清楚
            item.setSizeHint(QSize(76, 62))
            item.setTextAlignment(Qt.AlignHCenter | Qt.AlignVCenter)
            # 只剩「可选中」：去掉 ItemIsDragEnabled，双保险
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.nav.addItem(item)
        self.nav.currentRowChanged.connect(self._on_nav)
        sv.addWidget(self.nav, 1)
        from app.config import APP_VERSION
        self.lb_ver = QLabel(f"v{APP_VERSION}")
        self.lb_ver.setStyleSheet("color:#5a636f; font-size:10px;")
        self.lb_ver.setAlignment(Qt.AlignCenter)
        sv.addWidget(self.lb_ver)
        root.addWidget(side)
        # 首帧布局落定后再按实际可用高度拟合项高（2026-12-02）
        QTimer.singleShot(0, self._fit_nav)

        # ---------- 右：自绘标题栏 + 内容（2026-11-14 第 3 版）----------
        # 顶栏布局保持旧形态（页面标题 | 实例切换 | ＋添加 ComfyUI），只是：
        # ① 窗口 Frameless，去掉系统标题栏（左上角 logo + 窗口标题文字），
        #    行尾补最小化/最大化/关闭；② 底色透明，与内容区完全一致，去分隔线。
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)

        self.title_bar = TitleBar(self)
        tb = self.title_bar.host
        self.lb_inst_cap = QLabel("当前实例")
        self.lb_inst_cap.setStyleSheet("color:#7d8797; background:transparent;")
        tb.addWidget(self.lb_inst_cap)
        self.cb_inst = QComboBox()
        self.cb_inst.setMinimumWidth(190)
        self.cb_inst.setFixedHeight(30)
        self.cb_inst.currentIndexChanged.connect(self._on_inst_changed)
        tb.addWidget(self.cb_inst)
        b_setup = QPushButton("＋ 添加 ComfyUI")
        b_setup.setProperty("accent", True)
        b_setup.setFixedHeight(30)
        # 0.8.40：点它弹两项菜单（新建本机实例 / 添加远程实例）。
        # 不用 setMenu()：那会在按钮上多画一个下拉箭头，外观就变了。
        b_setup.clicked.connect(self._open_add_menu)
        tb.addWidget(b_setup)
        self.b_setup = b_setup
        right.addWidget(self.title_bar)

        # 无边框窗口的边缘缩放热区（装完先摆一次位，之后 resizeEvent 跟随）
        install_window_grips(self)

        # 更新提示条（2026-11-04）：非模态，任何页面都可见
        from app.ui.update_banner import UpdateBanner
        self.update_banner = UpdateBanner(self)
        self.update_banner.sig_update.connect(self._on_update_clicked)
        self.update_banner.sig_skip.connect(self._on_skip_version)
        right.addWidget(self.update_banner)
        self._update_info = None
        self._check_worker = None

        # 插件加载失败提示条（2026-11-14）：ComfyUI 只在日志里报插件 import
        # 失败，界面一片正常，最后表现为「工作流提交 400」。这条把日志翻成人话。
        from app.ui.plugin_banner import PluginBanner
        self.plugin_banner = PluginBanner(self)
        self.plugin_banner.sig_fix.connect(self._on_deps_fix_clicked)
        right.addWidget(self.plugin_banner)
        self._deps_inst = ""        # 横幅当前对应的实例 id

        # http 明文告警条（2026-12-01，0.8.40）：连接成功时给一条不打断的提示（PRD D3）
        from app.ui.remote_banner import RemoteBanner
        self.remote_banner = RemoteBanner(self)
        right.addWidget(self.remote_banner)

        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        root.addLayout(right, 1)

        # ---------- 页面 ----------
        from app.ui.pages.home_page import HomePage
        from app.ui.pages.comfyui_page import ComfyuiPage
        from app.ui.pages.plugins_page import PluginsPage
        from app.ui.pages.env_page import EnvPage
        from app.ui.pages.models_page import ModelsPage
        from app.ui.pages.workflow_page import WorkflowPage
        from app.ui.pages.ai_page import AiPage
        from app.ui.pages.toolbench_page import ToolbenchPage
        from app.ui.pages.console_page import ConsolePage
        from app.ui.pages.settings_page import SettingsPage

        self.home_page = HomePage(self.cfg, self)
        self.comfyui_page = ComfyuiPage(self.cfg, self)
        self.plugins_page = PluginsPage(self.cfg, self)
        self.env_page = EnvPage(self.cfg, self)
        self.models_page = ModelsPage(self.cfg, self)
        self.workflow_page = WorkflowPage(self.cfg, self)
        self.ai_page = AiPage(self.cfg, self)
        self.toolbench_page = ToolbenchPage(self.cfg, self)
        self.console_page = ConsolePage(self.cfg, self)
        self.settings_page = SettingsPage(self.cfg, self)

        for w in (self.home_page, self.comfyui_page, self.plugins_page,
                  self.env_page, self.models_page, self.workflow_page,
                  self.ai_page, self.toolbench_page, self.console_page,
                  self.settings_page):
            self.stack.addWidget(w)

        # AI 触发的模型下载：状态栏提示一句去哪看进度
        # （2026-11-12 用户反馈「AI 帮忙下载不知道下载进度」）
        try:
            self.models_page.dl_center.sig_ai_queued.connect(self._on_ai_download)
        except Exception:
            pass

        # 表格行高统一 32px：QSS item 有 4px padding，默认行高会把字上下裁掉
        # （2026-10-27 插件页报障「字体显示不全」）；扫全部页面，新表自动覆盖
        from app.ui.theme import fit_all_tables
        fit_all_tables(self)

        # 插件加载失败 → 顶部提示条（进程层解析日志，UI 层只负责展示）
        self.procs.on_plugin_failed = self._on_plugin_failed

        # 自动清理远程产物（0.8.40 T07）：纯逻辑模块只留一个回调位，
        # 「控制台记一行 + 单次释放 ≥500MB 弹 toast」由主窗实现（PRD 5.5.3）
        try:
            from app import remote_cleanup
            remote_cleanup.set_reporter(self._on_auto_clean)
        except Exception:                   # noqa: BLE001
            pass

        self._init_tray()
        self._init_task_watch()
        self._init_heartbeat()

        self._sync_instances()
        self.nav.setCurrentRow(0)
        self._init_orphan_check()

        # 版本检查：每次启动（用户定 2026-11-04），延迟 6s 避开启动高峰
        from PySide6.QtCore import QTimer as _QT
        _QT.singleShot(6000, lambda: self.check_updates(manual=False))

        # 更新内容弹窗（2026-11-15）：低版本升级后的首次启动，展示 git Release
        # 简介（随包 docs/RELEASE_v*.md，在线兜底）。1.2s 错开启动高峰；
        # 同版本/降级/首装不弹，失败静默，绝不影响主窗使用。
        _QT.singleShot(1200, self._maybe_show_whats_new)

        # 延迟提醒（2026-11-12 用户需求）：启动满 1 小时后若仍有新版本，主动提醒一次；
        # 用 60s tick 的轻量判断（只在内存里算时间，联网仍受 update_last_check 节流）
        self._update_started = _time.time()
        self._update_reminded = set()     # 本会话已提醒过的版本
        self._reminder_open = False       # 防模态期间 tick 重入
        self._update_mode = ""
        self._update_timer = QTimer(self)
        self._update_timer.setInterval(60 * 1000)
        self._update_timer.timeout.connect(self._update_tick)
        self._update_timer.start()
        # 延后到期立刻弹（2026-11-13 用户要求）：不计在 60s tick 里等，
        # 单次定时器精确到期；跨重启靠 update_snooze_until 恢复倒计时。
        self._snooze_timer = QTimer(self)
        self._snooze_timer.setSingleShot(True)
        self._snooze_timer.timeout.connect(self._on_snooze_due)
        self._force_remind = False        # 到期触发时绕过「启动满 1 小时」判断
        _QT.singleShot(800, self._arm_snooze)

        # ---------- 主题与语言（2026-11-01）----------
        self._apply_theme()
        self.settings_page.sig_saved.connect(self._apply_theme)   # 设置页保存后实时重绘
        # 显卡监控栏（0.8.42 T02）：保存后即时创建/销毁；启动时按设置建一次
        self.settings_page.sig_saved.connect(self._sync_gpu_monitor)
        self._sync_gpu_monitor()
        self._init_theme_watch()
        self._apply_dwm_chrome()
        from app.i18n import apply_language
        apply_language(self, str((self.cfg.get("settings") or {}).get("lang", "zh")))

        # 兜底（2026-11-12 用户报障「圆角缺失/框边缘缺失」）：
        # 卡片类控件若漏设 WA_StyledBackground，QSS 就只画直边不裁圆角。
        # 启动扫一遍 + 每次切页扫当前页（覆盖懒加载/动态创建的卡片）。
        from app.ui.theme import polish_styled_bg
        polish_styled_bg(self)
        self.stack.currentChanged.connect(
            lambda _idx: polish_styled_bg(self.stack.currentWidget()))

        # 缺模型拦截（2026-12-06）：ComfyUI 网页报 Value not in list 时，
        # 从日志识别缺文件并给一键下载。跨线程用 Signal 回到 UI 线程
        # （feed 在日志读取线程里跑，直接弹窗会崩）。
        from PySide6.QtCore import QObject, Signal as _Sig

        class _MissingBridge(QObject):
            hit = _Sig(object)

        self._missing_bridge = _MissingBridge(self)
        self._missing_bridge.hit.connect(self._on_missing_models)
        try:
            from app import missing_watch
            missing_watch.set_notifier(self._missing_bridge.hit.emit)
        except Exception:
            pass

    # ---------- 缺模型 ----------
    def _on_missing_models(self, items):
        """收到「缺模型」可下载项 → 弹一键下载框（找不到实例就只在控制台留档）"""
        try:
            inst = self.current_inst()
            if not inst or not inst.get("comfyui_path"):
                return
            models_root = os.path.join(inst["comfyui_path"], "models")
            from app.ui.missing_model_dialog import ask_and_download
            if ask_and_download(items, models_root, self):
                return
        except Exception:
            pass
        # 弹不出来（没实例/目录不存在）→ 至少让用户在控制台看到是哪几个文件
        try:
            for it in items or []:
                self.console_page.append_line(
                    "[缺模型] %s → models/%s" % (it.get("file"),
                                                it.get("subdir") or "?"))
        except Exception:
            pass

    # ---------- 主题 ----------
    def _sync_gpu_monitor(self):
        """按 settings.gpu_monitor_enabled 创建/销毁显卡监控栏（0.8.42 T02）

        首次启用且停靠屏未记过 → 写入主窗所在屏名并落盘（此后固定；
        设计 §11-1：无换屏 UI）。收进托盘不关（用户收托盘时仍想看 GPU），
        只有真正退出才在 closeEvent / 托盘退出两处显式关（双保险）。
        """
        st = self.cfg.setdefault("settings", {})
        enabled = bool(st.get("gpu_monitor_enabled"))
        mon = getattr(self, "_gpu_monitor", None)
        if not enabled:
            if mon is not None:
                mon.close()
                self._gpu_monitor = None
            return
        if mon is None:
            if not str(st.get("gpu_monitor_screen") or ""):
                try:
                    st["gpu_monitor_screen"] = self.screen().name()
                    from app.config import save_config
                    save_config(self.cfg)
                except Exception:               # noqa: BLE001
                    pass
            from app.ui.gpu_monitor import GpuMonitor
            mon = GpuMonitor(self, self.cfg)
            self._gpu_monitor = mon
            mon.show_dock()
        else:
            mon.show_dock()     # 设置保存后重贴（可能换了屏/主题）

    def _apply_theme(self):
        """应用主题 QSS + 同步背景层；自定义模式才传图片路径"""
        from PySide6.QtWidgets import QApplication
        from app.ui.theme import apply_theme
        info = apply_theme(QApplication.instance(), self.cfg)
        self._backdrop.set_background(
            info["bg_image"] if info["mode"] == "custom" else "",
            info["alpha"], info["resolved"], info.get("blur", 0),
            info.get("bg_zoom", 1.0), info.get("bg_off_x", 0.0),
            info.get("bg_off_y", 0.0))
        # 自定义主题下滚动视口会用自己的不透明底把背景图涂掉（palette autoFill），
        # 这里按模式统一关/开；其余主题保持 Qt 原行为不变。
        from PySide6.QtWidgets import QAbstractScrollArea
        custom = info["mode"] == "custom"
        for sa in self.findChildren(QAbstractScrollArea):
            sa.viewport().setAutoFillBackground(not custom)
        # 页面自己决定要不要加"底板"压住背景图（AI 页在自定义背景下会看不清）
        for w in self.findChildren(QWidget):
            fn = getattr(w, "refresh_backdrop", None)
            if callable(fn):
                try:
                    fn(info)
                except Exception:
                    pass
            # 运行期着色的页面（控制台日志按级别上色）QSS 重染摸不到，
            # 由页面自己实现 refresh_theme() 重放（2026-11-14）
            ft = getattr(w, "refresh_theme", None)
            if callable(ft):
                try:
                    ft()
                except Exception:
                    pass
        # 其余页面统一加底板（2026-11-06）：custom 主题把聊天区等容器强制透明，
        # 没有底板的页面元素会浮在背景图上。
        # 2026-11-07 用户要求：底板透明度必须与左侧栏一致（theme.page_scrim_rgba），
        # 不能比左栏实——否则自定义背景图就失去意义了。
        if custom:
            from app.ui.theme import page_scrim_rgba
            # 2026-11-14 方案 A：偏亮背景图自动翻浅色极性，页面底板同步换浅色
            scrim = page_scrim_rgba(
                float(info.get("alpha") or 0.72),
                light=bool(info.get("custom_light")))
        for page in (self.home_page, self.comfyui_page, self.plugins_page,
                     self.env_page, self.models_page, self.workflow_page,
                     self.toolbench_page, self.console_page, self.settings_page):
            if custom:
                page.setObjectName("PageScrim")
                page.setAttribute(Qt.WA_StyledBackground, True)
                page.setStyleSheet(f"QWidget#PageScrim{{background:{scrim};}}")
            else:
                page.setAttribute(Qt.WA_StyledBackground, False)
                page.setStyleSheet("")
        # 表头/单元格对齐统一（QSS 管不到 QHeaderView 的 text-align，只能代码设）
        try:
            from app.ui.theme import polish_tables
            polish_tables(self)
        except Exception:
            from app.log import log_exc
            log_exc("polish_tables failed")

    def _init_theme_watch(self):
        """「跟随系统」：Windows 深浅色切换后自动重绘（15s 轮询，开销可忽略）"""
        from app.ui.theme import theme_conf, resolve_mode
        self._sys_mode = resolve_mode("system")
        self._theme_timer = QTimer(self)
        self._theme_timer.setInterval(15000)

        def _tick():
            mode, _alpha, _bg = theme_conf(self.cfg)
            if mode != "system":
                return
            cur = resolve_mode("system")
            if cur != self._sys_mode:
                self._sys_mode = cur
                self._apply_theme()

        self._theme_timer.timeout.connect(_tick)
        self._theme_timer.start()

    # ---------- 运行心跳（卡死检测）----------
    def _init_heartbeat(self):
        """2 秒一次心跳：定时器跑不动 = 主线程被卡住，由 runtime_log 的
        watchdog 线程记一条 hang 事件（进诊断报告，用户报「卡死」时才有据可查）"""
        from app import runtime_log
        self._heartbeat_timer = QTimer(self)
        self._heartbeat_timer.setInterval(2000)
        self._heartbeat_timer.timeout.connect(runtime_log.beat)
        self._heartbeat_timer.start()
        runtime_log.beat()

    # ---------- 系统托盘 ----------
    def _init_tray(self):
        """最小化到任务栏托盘：托盘图标 + 显示/退出菜单"""
        from PySide6.QtWidgets import QSystemTrayIcon, QMenu
        # 双保险：ico 优先（Qt 自带 qico 插件），png 兜底
        ico_path = os.path.join(ASSETS_DIR, "icon.ico")
        png_path = os.path.join(ASSETS_DIR, "logo.png")
        icon = QIcon(ico_path)
        if icon.isNull():
            icon = QIcon(png_path)
        if icon.isNull():
            from app.log import log_exc
            log_exc(f"tray icon load failed: {ico_path} exists={os.path.isfile(ico_path)}, "
                    f"{png_path} exists={os.path.isfile(png_path)}")
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip("ComfyHub — ComfyUI 多实例管理器")
        menu = QMenu(self)
        act_show = menu.addAction("显示主窗口")
        act_show.triggered.connect(self._restore_from_tray)
        menu.addSeparator()
        act_quit = menu.addAction("退出 ComfyHub")
        act_quit.triggered.connect(self._quit_from_tray)   # 直通退出（不被「最小化」截胡）
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    # ==================== 任务完成通知 ====================
    def _init_task_watch(self):
        """统一管理：每 5 秒对齐一次"运行中实例"与"监听器"，其他页面零改动"""
        from PySide6.QtCore import QTimer
        self._watchers = {}
        self._watch_timer = QTimer(self)
        self._watch_timer.setInterval(5000)
        self._watch_timer.timeout.connect(self._sync_watchers)
        self._watch_timer.start()

    def _sync_watchers(self):
        from app.log import log_exc
        try:
            insts = self.cfg.get("instances") or []
            for inst in insts:
                iid = inst.get("id")
                running = self.procs.is_running(inst)
                has = iid in self._watchers
                want = running and bool(inst.get("notify_on_task_done", True))
                if want and not has:
                    self._ensure_watcher(inst)
                elif not want and has:
                    self._drop_watcher(iid)
        except Exception as e:
            log_exc(f"_sync_watchers: {e}")

    def _ensure_watcher(self, inst):
        from app.task_watch import TaskWatcher
        try:
            w = TaskWatcher(inst.get("name") or "实例",
                            int(inst.get("port") or 8188), self, inst=inst)
            w.sig_task_done.connect(self._on_task_done)
            w.sig_task_error.connect(self._on_task_error)
            w.start()
            self._watchers[inst["id"]] = w
        except Exception as e:
            from app.log import log_exc
            log_exc(f"watcher start failed: {e}")

    def _drop_watcher(self, iid):
        w = self._watchers.pop(iid, None)
        if w:
            try:
                w.stop()            # 非阻塞置位，线程自行退出（绝不 wait）
            except Exception:
                pass
            # QThread 运行中被销毁会崩（workers.py 三原则之①）：
            # 入墓碑持引用，线程自然结束后随主窗一起释放
            self._watcher_grave = [x for x in
                                   getattr(self, "_watcher_grave", [])
                                   if x.isRunning()]
            self._watcher_grave.append(w)

    def _stop_watchers(self):
        """退出路径收掉全部任务监听线程：先统一置停止位再逐个短暂 wait
        （已并行退出，实际等待≈一轮 HTTP 超时；运行期间绝不调用）"""
        ws = list(self._watchers.values()) + \
            list(getattr(self, "_watcher_grave", []))
        self._watchers.clear()
        for w in ws:
            try:
                w.stop()
            except Exception:
                pass
        for w in ws:
            try:
                if w.isRunning():
                    w.wait(5000)
            except Exception:
                pass

    # ---------- 退出收尾（2026-12-06 客户报「关窗闪退」）----------
    def _live_threads(self) -> list:
        """收集所有还在跑的 QThread

        **不能用 `app.findChildren(QThread)`**：本项目的 worker 几乎都是
        `_ListWorker()` / `_RunTask()` 这种无父对象创建的 QThread，不在任何
        QObject 的 children 里，findChildren 一个都找不到（这条坑是测试
        `test_exit_threads` 的 A3 抓出来的：返回 0 个、线程照旧在跑）。

        所以两路收：
          1. UI 树上的对象属性（页面把 worker 存成 `self._task` / `self._list_worker`）；
          2. `gc.get_objects()` 兜底，覆盖没挂到任何属性上的游离线程。
        已销毁的 C++ 对象访问 isRunning 会抛 RuntimeError，逐个吞掉。
        """
        from PySide6.QtCore import QObject, QThread
        seen = {}
        roots = [self] + list(self.findChildren(QObject))
        for obj in roots:
            for v in list(getattr(obj, "__dict__", {}).values()):
                if isinstance(v, QThread):
                    try:
                        if v.isRunning():
                            seen[id(v)] = v
                    except RuntimeError:
                        pass
        try:
            import gc
            for o in gc.get_objects():
                if isinstance(o, QThread):
                    try:
                        if o.isRunning():
                            seen[id(o)] = o
                    except RuntimeError:
                        pass
        except Exception:                  # noqa: BLE001 - 兜底失败不影响主流程
            pass
        return list(seen.values())

    def _drain_workers(self, wait_ms: int = 3000) -> int:
        """退出前把还在跑的 QThread 收干净

        closeEvent 原本只收 `_stop_watchers`（任务监听线程），各页的队列型 worker
        没人管：模型库/插件的 `_ListWorker`、备份快照的 `_RunTask`、环境检测的
        `DetectWorker`。用户点了「刷新列表」「创建备份」后马上关窗，QThread 对象
        随窗口析构时线程还在跑，Qt 会直接 abort —— Windows 事件日志里是
        `ComfyHub.exe / Qt6Core.dll / 0xc0000409`，同时 crash.log 有
        `QThread: Destroyed while thread '' is still running`（2026-12-05 22:37 实测）。

        顺序：requestInterruption → quit()（事件循环型线程）→ stop()（本项目
        worker 的约定方法）→ 共用一个总 deadline 等待 → 仍不退的才 terminate 兜底。
        共用 deadline 而不是每个都 wait(wait_ms)，避免 N 个线程把退出拖成 N 倍。
        返回收掉的线程数（供测试断言）。
        """
        app = QApplication.instance()
        if app is None:
            return 0
        alive = self._live_threads()
        if not alive:
            return 0
        for w in alive:
            for call in ("requestInterruption", "quit", "stop"):
                fn = getattr(w, call, None)
                if callable(fn):
                    try:
                        fn()
                    except Exception:      # noqa: BLE001 - 收尾阶段不允许抛
                        pass
        deadline = _time.monotonic() + max(0, int(wait_ms)) / 1000.0
        for w in alive:
            left = max(0, int((deadline - _time.monotonic()) * 1000))
            try:
                if w.isRunning():
                    w.wait(left)
            except Exception:              # noqa: BLE001
                pass
        forced = 0
        for w in alive:
            try:
                if w.isRunning():
                    forced += 1
                    w.terminate()
                    w.wait(500)
            except Exception:              # noqa: BLE001
                pass
        if forced:
            try:
                from app.log import log_info
                log_info("退出时 %d 个后台线程未在 %dms 内结束，已强制终止"
                         % (forced, wait_ms))
            except Exception:              # noqa: BLE001
                pass
        return len(alive)

    # ---------- 隧道（2026-12-01，0.8.40 T06）----------
    def _inst_by_id(self, iid: str):
        iid = str(iid or "")
        for i in self.cfg.get("instances") or []:
            if str(i.get("id") or "") == iid:
                return i
        return None

    def _inst_label(self, iid: str) -> str:
        inst = self._inst_by_id(iid) or {}
        return str(inst.get("name") or iid or "远端")

    def start_tunnel(self, inst: dict):
        """建隧道：`TunnelManager.start` 会阻塞到握手完成（最长 15s），
        必须放后台线程；状态/日志经 `TunnelBridge` 排队回到主线程。"""
        from app.workers import StepWorker, swap_worker
        iid = str((inst or {}).get("id") or "")
        if not iid:
            return
        mgr, bridge = self.tunnel_manager, self.tunnel_bridge
        self.console_page.append_line(
            f"[隧道 {self._inst_label(iid)}] 正在建立隧道…")
        w = StepWorker(lambda: mgr.start(dict(inst or {}),
                                         on_state=bridge.state_cb(iid),
                                         on_log=bridge.log_cb(iid)))
        w.sig_done.connect(
            lambda ok, result, err, _i=iid: self._on_tunnel_started(_i, ok, result, err))
        swap_worker(self, "_tunnel_worker", w)
        w.start()

    def _on_tunnel_started(self, iid: str, ok: bool, result, err: str):
        name = self._inst_label(iid)
        if not ok:
            self.console_page.append_line(f"[隧道 {name}] 建立失败：{str(err)[:200]}")
            self._refresh_tunnel_ui(iid)
            return
        okk, text = (result if isinstance(result, tuple) and len(result) == 2
                     else (True, ""))
        if not okk:
            # 端口占用 / SSH 失败：文案由 tunnel 给出（PRD 5.3.3 原文）
            for line in str(text or "").splitlines():
                self.console_page.append_line(f"[隧道 {name}] {line}")
        self._refresh_tunnel_ui(iid)

    def stop_tunnel(self, iid: str):
        try:
            self.tunnel_manager.stop(str(iid or ""))
        except Exception:                   # noqa: BLE001 - 断开失败也不能崩界面
            pass
        self.console_page.append_line(f"[隧道 {self._inst_label(iid)}] 隧道已断开")
        self._refresh_tunnel_ui(iid)

    def _refresh_tunnel_ui(self, iid: str):
        """隧道状态变了：清探活缓存 + 刷新状态灯 + 页签状态行"""
        inst = self._inst_by_id(iid)
        if inst is not None:
            try:
                self.procs.invalidate(inst)
            except Exception:               # noqa: BLE001
                pass
        try:
            self.comfyui_page.remote_ops.refresh_tunnel()
            self.comfyui_page._update_state()
        except Exception:                   # noqa: BLE001
            pass

    def _on_tunnel_state(self, iid: str, state: str, text: str):
        """`TunnelBridge.sig_state` 的槽（已在主线程，可以碰控件）"""
        from app import tunnel
        name = self._inst_label(iid)
        if state in (tunnel.ST_CONNECTED, tunnel.ST_FAILED, tunnel.ST_STOPPED):
            self.console_page.append_line(f"[隧道 {name}] {text}")
        self._refresh_tunnel_ui(iid)
        if state == tunnel.ST_FAILED:
            try:
                from app.ui.toast import show_toast
                show_toast(self, f"隧道 {name}：{text}", level="error")
            except Exception:               # noqa: BLE001
                pass

    def _on_tunnel_log(self, iid: str, text: str):
        line = str(text or "").strip()
        if line:
            self.console_page.append_line(f"[隧道 {self._inst_label(iid)}] {line}")

    # ---------- http 明文告警（2026-12-01，0.8.40 T06）----------
    def maybe_insecure_banner(self, inst: dict):
        """连接成功时给一条不打断的黄条（PRD D3）

        同实例同会话只出现一次；勾过「不再提示」的实例永不出现；
        判定用**生效基址**（隧道激活 → 回环 → 不告警）。
        """
        iid = str((inst or {}).get("id") or "")
        if not iid or iid in self._insecure_shown:
            return
        if bool((inst or {}).get("insecure_warn_muted")):
            return
        from app import remote_ops
        try:
            base = remote_ops.ops.insecure_reason(inst)
        except Exception:                   # noqa: BLE001 - 提示功能不能反过来添乱
            base = ""
        if not base:
            return
        self._insecure_shown.add(iid)
        try:
            self.remote_banner.show_hit(base, str((inst or {}).get("name") or ""))
        except Exception:                   # noqa: BLE001
            pass

    def restore_insecure_warn(self) -> int:
        """设置页「恢复明文告警」：清空所有实例的忽略标记，返回清掉的条数"""
        n = 0
        for inst in self.cfg.get("instances") or []:
            if inst.get("insecure_warn_muted"):
                inst["insecure_warn_muted"] = False
                n += 1
        if n:
            save_config(self.cfg)
            self._insecure_shown.clear()
        return n

    # ---------- 远程产物自动清理（2026-12-01，0.8.40 T07）----------
    def _on_auto_clean(self, res: dict):
        """自动清理完成（可能在后台线程 → 用排队方式碰控件）

        Qt 不允许跨线程 setText；这里统一走 `QTimer.singleShot(0, ...)` 回主线程。
        """
        n = int((res or {}).get("deleted") or 0)
        freed = int((res or {}).get("freed") or 0)
        if not n:
            return
        from app import remote_cleanup as rc
        line = f"自动清理：删除 {n} 个旧产物，释放 {rc.human_size(freed)}"

        def _apply():
            try:
                self.console_page.append_line(f"[ComfyHub] {line}")
                if freed >= rc.TOAST_MIN_BYTES:
                    from app.ui.toast import show_toast
                    show_toast(self, line)
            except Exception:               # noqa: BLE001
                pass

        try:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, _apply)
        except Exception:                   # noqa: BLE001
            pass

    def _notify(self, title: str, msg: str, err=False):
        try:
            from PySide6.QtWidgets import QSystemTrayIcon
            icon = (QSystemTrayIcon.Warning if err else QSystemTrayIcon.Information)
            if self.tray and self.tray.isVisible():
                self.tray.showMessage(title, msg, icon, 6000)
            else:
                self.statusBar().showMessage(f"{title} — {msg}", 8000)
        except Exception:
            pass

    def _on_ai_download(self, count: int):
        """AI 助手把模型下载丢进队列了：状态栏告诉用户进度在哪看

        注意别自动切页——用户可能正在 AI 对话里等结果，强制跳走更烦人。
        """
        from app.i18n import T
        try:
            self.statusBar().showMessage(
                T("AI 已加入下载队列") + f" ×{count} · " + T("进度见模型库右上角 ⬇"),
                8000)
        except Exception:
            pass

    def _on_task_done(self, inst_name, summary):
        self._notify(f"✅ {inst_name} 任务完成", summary)
        self.console_page.append_line(f"[任务] {inst_name}: {summary}")

    def _on_task_error(self, inst_name, err):
        self._notify(f"⚠️ {inst_name} 执行出错", err, err=True)
        self.console_page.append_line(f"[任务] {inst_name} 出错: {err}")

    def _on_tray_activated(self, reason):
        from PySide6.QtWidgets import QSystemTrayIcon
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self._restore_from_tray()

    def _restore_from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _quit_from_tray(self):
        """托盘「退出 ComfyHub」：明确要退出，不被关闭行为的「最小化」分支截胡。

        2026-11-01 用户实测：窗口收进托盘（已隐藏）后点退出没反应——
        Qt 的 quitOnLastWindowClosed 只统计「可见」窗口，关一个隐藏窗口
        不会触发应用退出，必须显式 quit() 事件循环。
        close() 返回 False 表示 closeEvent 被拦截（用户在确认框点了否），此时不退。
        """
        self._quit_direct = True
        # 显卡监控栏（0.8.42 T02）双保险之二：托盘退出也显式关，
        # 即使 closeEvent 被哪条分支截住，小条也不会漏网
        if getattr(self, "_gpu_monitor", None) is not None:
            try:
                self._gpu_monitor.close()
            except Exception:                   # noqa: BLE001
                pass
            self._gpu_monitor = None
        if self.close():
            from PySide6.QtCore import QCoreApplication
            QCoreApplication.quit()

    def _hide_to_tray(self):
        """收进托盘：直接 hide()，不经「先最小化再拦截」的中转。

        2026-11-01 用户实测：走 showMinimized → changeEvent → hide 的链路，
        窗口会先在任务栏出现（有时还残留按钮），期望是「点了最小化就直接变成小图标」。
        直接隐藏的结果是确定的：任务栏无按钮，只剩托盘图标。
        """
        self.hide()
        if getattr(self, "tray", None):
            self.tray.showMessage(
                "ComfyHub", "已最小化到托盘，点击图标恢复窗口",
                self.tray.MessageIcon.Information, 3000)

    # ---------- 实例（全局） ----------
    def current_inst(self):
        i = self.cb_inst.currentIndex()
        return self.cfg["instances"][i] if 0 <= i < len(self.cfg["instances"]) else None

    def _sync_instances(self):
        self.cb_inst.blockSignals(True)
        self.cb_inst.clear()
        for inst in self.cfg["instances"]:
            name = inst.get("name", "?")
            path = inst.get("comfyui_path") or ""
            if (inst.get("kind") or "local") == "remote":
                # 远程实例本来就没有本地目录，别打「目录不存在」的红字警告（0.8.39）
                name += "  ☁ 远程"
            elif not path or not os.path.isdir(path):
                name += "  ⚠ 目录不存在"      # 僵尸实例一眼可见，别对着它点启动
            self.cb_inst.addItem(name, userData=inst.get("id"))
        if not self.cfg["instances"]:
            # 空态占位：删除全部实例后下拉不应残留旧名称
            self.cb_inst.addItem("（无实例，点右上角添加）", userData=None)
        self.cb_inst.blockSignals(False)
        last = self.cfg.get("last_instance_id")
        ids = [i.get("id") for i in self.cfg["instances"]]
        if last in ids:
            self.cb_inst.setCurrentIndex(ids.index(last))
        elif self.cfg["instances"]:
            self.cb_inst.setCurrentIndex(0)
        else:
            self.cb_inst.setCurrentIndex(0)

    def _on_inst_changed(self, i):
        if 0 <= i < len(self.cfg["instances"]):
            self.cfg["last_instance_id"] = self.cfg["instances"][i].get("id")
            save_config(self.cfg)
            # 广播给当前可见页
            w = self.stack.currentWidget()
            if hasattr(w, "on_instance_changed"):
                w.on_instance_changed()

    # ---------- 导航 ----------
    # 2026-12 客户反馈（高亮与内容错位）：用户点左侧导航的那一瞬间，QListWidget 是
    # 在 mousePress 里就把 current 改掉的，而 selection 要等 release 才跟上。老实现
    # 直接在 currentRowChanged 的同步栈里弹**模态**拦截框：点「取消」时
    # setCurrentRow(prev) 只把 current 设回去了，press 还没返回、selection 还挂在
    # 原页；等 press 返回、release 一到，Qt 又把 selection 设成被点的那一项 ——
    # current=原页、selection=目标页。视觉高亮跟的是 selection，于是「窗口还停在
    # 设置页、左侧却亮着工具台」。
    # 修法：用户切页的请求一律先记成 pending，QTimer.singleShot(0) 推到下一轮事件
    # 循环再拦截（此时 press/release 都已收尾，setCurrentRow 能同时把 current 与
    # selection 一起设回去），绝不在鼠标事件的同步栈里开模态框。
    def _on_nav(self, row) -> None:
        """导航 currentRow 变化 → 切页（用户点导航走延迟通道，主窗自跳走同步通道）"""
        if self._nav_guard_off:
            # 主窗自己跳页（_select_nav_silently / _goto_unsaved_page）：
            # 当场生效，既不进拦截也不排队 —— 语义与改造前完全一致。
            self._nav_pending = None
            self._apply_nav_page(row)
            return
        row = int(row)
        if self._nav_pending is None and row == getattr(self, "_nav_row", row):
            # 没换页（Qt 对重复 setCurrentRow 会直接 return，正常进不来）：保持幂等
            self._apply_nav_page(row)
            return
        # 合并到最新目标：延迟窗口里又点了别的项，只认最后一次，绝不叠第二个框
        self._nav_pending = row
        if not self._nav_flushing:
            self._nav_flushing = True
            # 带 context 对象：窗口先销毁时 Qt 自动丢这个定时器，不会回调到死对象
            QTimer.singleShot(0, self, self._flush_nav)

    def _flush_nav(self) -> None:
        """延迟执行切页拦截：一轮事件循环之后再做决策（一次只处理一个请求）"""
        try:
            row = self._nav_pending
            self._nav_pending = None
            if row is None:
                return
            if row < 0:
                # current 被清空（极端情况，比如导航项被移除）：不弹框，
                # 交给 finally 里的 _resync_nav() 把导航拉回原页
                return
            prev = getattr(self, "_nav_row", row)
            if row == prev:
                self._apply_nav_page(row)       # 点了又点回原页：不用打扰用户
                return
            # 切页拦截（2026-12 客户反馈，规格 2）：只看「正在离开的那一页」——
            # 别的页控件值不会因为切页被重填，拦了只是无意义骚扰。
            if self._resolve_unsaved("nav") in ("cancel", "fail"):
                self._revert_nav(prev)          # 退回原页，控件值一个字不动
                return
            self._apply_nav_page(row)
        finally:
            # 模态框/延迟窗口里攒下的请求一律丢弃，但导航必须与内容对齐，
            # 否则又会回到「内容 A、高亮 B」的错位状态
            self._nav_pending = None
            self._nav_flushing = False
            self._resync_nav()

    def _apply_nav_page(self, row: int) -> None:
        """把导航请求落到内容区（原 _on_nav 后半段，同步/延迟两条通道共用）"""
        row = int(row)
        self._nav_row = row
        self.stack.setCurrentIndex(row)
        self.title_bar.lb_page.setText(NAV_ITEMS[row][1])
        w = self.stack.currentWidget()
        if hasattr(w, "on_show"):
            w.on_show()
        # 英文模式补扫：页面刷新会重设动态文案（按钮态、表头），切页时对齐一次
        from app import i18n
        if i18n.get_lang() != "zh":
            i18n.apply_language(self, i18n.get_lang())

    def _select_nav_silently(self, row: int) -> None:
        """把导航栏切/退回某一页（主窗自跳 + 取消切页共用，不再走一次拦截逻辑）"""
        if row is None or row < 0:
            return
        self._nav_guard_off = True
        try:
            self.nav.setCurrentRow(row)
            # QListWidget::setCurrentRow 在「current 已经是这一行」时会直接 return
            # （index == currentIndex() → return），这时 selection 可能还挂在被点的
            # 那一项上 —— 显式再钉一次，保证 current / selection / stack 三者一致
            # （本 Bug 的验收点：取消后高亮必须回到原页）
            self._pin_nav_selection(row)
        finally:
            self._nav_guard_off = False

    def _pin_nav_selection(self, row: int) -> None:
        """把 current 与 selection 一起钉到 row（双保险，出错不该影响切页）

        本 Bug 的本质就是 current 与 selection 被 mouse release 拆开过，
        回退时不能指望 QListWidget 自己帮我们同步（它的 setCurrentRow 在
        「current 已经是这一行」时会直接 return，selection 就留在错的那一行）。
        所以：显式清选 → 选中该行 → 再把 current 也按 ClearAndSelect 钉到它，
        三者同源。
        """
        try:
            item = self.nav.item(int(row))
            if item is None:
                return
            self.nav.clearSelection()
            item.setSelected(True)
            self.nav.setCurrentItem(item, QItemSelectionModel.ClearAndSelect)
        except Exception:                       # noqa: BLE001 - 纯视觉，失败不阻断
            pass

    def _nav_row_selected(self, row: int) -> bool:
        item = self.nav.item(int(row))
        return bool(item is not None and item.isSelected())

    def _revert_nav(self, row: int) -> None:
        """未保存拦截点了取消/保存失败 → 导航退回原页（current 与 selection 都要回去）"""
        if row is None or row < 0:
            return
        self._select_nav_silently(row)

    def _resync_nav(self) -> None:
        """收尾对齐：导航的 current/selection 必须与 _nav_row（内容区）一致"""
        row = getattr(self, "_nav_row", None)
        if row is None or row < 0:
            return
        if self.nav.currentRow() == int(row) and self._nav_row_selected(row):
            return
        self._select_nav_silently(row)

    # ---------- 未保存修改拦截（2026-12 客户反馈：改了设置没点保存就关窗，改动没了）----------
    def _title_of_unsaved(self, widget) -> str:
        if widget is getattr(self, "settings_page", None):
            return "系统设置"
        if widget is getattr(self, "comfyui_page", None):
            return "ComfyUI"
        return "启动模式"

    def _visible_unsaved_widget(self):
        """当前可见页里「会因重填丢改动」的那个控件（没实现三页接口就返回 None）"""
        if not hasattr(self, "stack"):
            return None
        w = self.stack.currentWidget()
        for attr in ("settings_page", "comfyui_page"):
            if w is getattr(self, attr, None):
                return w
        if w is getattr(self, "workflow_page", None):
            tabs = getattr(w, "tabs", None)
            prof = getattr(w, "profiles", None)
            # 只有停在「⚡ 启动模式」子页才拦：另一个子页不会重填它的表单
            if tabs is not None and prof is not None and tabs.currentWidget() is prof:
                return prof
        return None

    def _unsaved_pages(self, scope: str = "all") -> list:
        """[(页面标题, 页面, 改动清单)] —— 只含有未保存修改的页

        scope="nav"：只看当前可见页（切页只可能丢掉正在编辑的那一页）；
        scope="all"：退出要全查 —— 有些改动不在自己页上（工作流页里嵌的
        「启动模式」子页、设置页 AI 模型库被后台流程写入），漏查就是静默丢数据。
        """
        if scope == "nav":
            one = self._visible_unsaved_widget()
            cands = [one] if one is not None else []
        else:
            cands = [getattr(self, "settings_page", None),
                     getattr(self, "comfyui_page", None),
                     getattr(getattr(self, "workflow_page", None), "profiles", None)]
        out = []
        for w in cands:
            if w is None or not hasattr(w, "is_dirty"):
                continue
            try:
                if not w.is_dirty():
                    continue
                changes = list(w.unsaved_changes())
            except Exception:                   # noqa: BLE001 - 判脏异常不该拦住退出
                continue
            if changes:
                out.append((self._title_of_unsaved(w), w, changes))
        return out

    def _resolve_unsaved(self, scope: str = "all") -> str:
        """未保存修改的统一处理 → none / save / discard / cancel / fail

        复用现成的改动清单框（ask_changes）：第一层就是这个框，选「确认保存」后
        页面自己可能再弹一次保存确认框；选保存或放弃都视为「已同意离开」，
        调用方据此跳过关闭方式框，绝不出三层。

        `cancel` 有两种来源，语义都是「留在原地」：第一层框点了取消；或者第一层
        点了确认保存、但页面在第二层「保存确认框」里又点了取消（2026-12 QA：
        那种情况原来被误报成「保存失败」）。`fail` 才是真的没存上。
        """
        from app.i18n import T
        from app.ui.changes_dialog import ask_changes
        pages = self._unsaved_pages(scope)
        if not pages:
            return "none"
        multi = len(pages) > 1
        rows = []
        for title, _w, changes in pages:
            for label, old, new in changes:
                rows.append(((title + " · " + label) if multi else label, old, new))
        # 主窗藏在托盘（隐藏）时挂在它上面的模态框可能不被带到前台 → 用无父窗口弹框
        parent = self if self.isVisible() else None
        act = ask_changes(parent, T("有未保存的修改"), rows, T("确认保存"))
        if act == "cancel":
            return "cancel"
        if act == "discard":
            for _t, w, _c in pages:
                try:
                    if hasattr(w, "revert_pending"):
                        w.revert_pending()
                except Exception:               # noqa: BLE001 - 回滚失败也让用户走
                    pass
            return "discard"
        for title, w, _c in pages:
            # 这里必须自己兜一层异常（2026-12 QA 抓到的 P1）：页面落盘走 save_config /
            # save_profile，磁盘满、权限不足都会抛 OSError。异常一旦从这里逃出去，
            # 就冲出 closeEvent / _on_nav —— Qt 打印一行后把它吞掉，`event.accept()`
            # 保持默认真 → **窗口真的关了，改动丢了，用户零提示**。
            # 所以：任何异常一律按「保存失败」处理，绝不放过。
            try:
                state, why = w.save_pending()
            except Exception as e:          # noqa: BLE001 - 兜底，不许逃出 closeEvent
                state, why = "fail", "保存时出错：%s" % e
            if isinstance(state, bool):     # 兼容旧返回值（True/False）
                state, why = ("saved" if state else "fail"), why
            if state == "cancel":
                # 用户自己在第二层「保存确认框」点了取消 —— 不是失败。
                # 留在原地：不退出、不切页，也不在状态栏报错（他不想存而已）。
                return "cancel"
            if state == "fail":
                # 保存失败 → 阻止退出/切页，切到那一页（字段已在页内标红并写明原因）
                self._goto_unsaved_page(w)
                self.statusBar().showMessage("%s 保存失败：%s" % (title, why), 12000)
                return "fail"
        return "save"

    def _goto_unsaved_page(self, widget):
        """切到出错的那一页（主窗自己的跳转，跳过切页拦截，不然会自己拦自己）"""
        if widget is getattr(self, "settings_page", None):
            row = NAV.SETTINGS
        elif widget is getattr(self, "comfyui_page", None):
            row = NAV.COMFYUI
        else:
            row = NAV.WORKFLOW
            try:
                self.workflow_page.tabs.setCurrentWidget(widget)
            except Exception:                   # noqa: BLE001
                pass
        self._nav_guard_off = True
        try:
            self.goto(row)
        finally:
            self._nav_guard_off = False

    def goto(self, row):
        """程序内跳页：走与用户点导航同一条通道（延迟一帧 + 照旧可被拦截）

        这里不做「按事件来源区分」的复杂判断：`win.goto(...)` 的调用方都是
        「跳过去、下一轮事件循环再操作目标页」（用例也是 goto 之后 pump 再断言），
        而延迟一帧反倒把可能的模态框挪出了点击/定时器回调的同步栈。
        需要「立刻生效、且绝不弹框」的地方（保存失败跳回问题页）本来就走
        _nav_guard_off + _goto_unsaved_page，那条路仍是同步的。
        """
        self.nav.setCurrentRow(row)

    # ---------- 插件加载失败提示（2026-11-14）----------
    def _on_plugin_failed(self, iid: str, hit: dict):
        """进程层解析出「插件加载失败」→ 顶部提示条 + 状态栏一句

        不弹模态框：插件缺依赖多半不影响出图，别把用户从任务里拽出来。
        """
        from app import plugin_log
        text = plugin_log.summarize(hit)
        if not text:
            return
        # 多实例时说清是谁，别让用户以为当前实例坏了
        name = ""
        for i in (self.cfg.get("instances") or []):
            if i.get("id") == iid:
                name = i.get("name") or ""
                break
        cur = self.current_inst()
        if name and (not cur or cur.get("id") != iid):
            text = "[%s] %s" % (name, text)
        deps_hint = plugin_log.has_deps_hint(hit)
        if hit.get("incomplete") and not deps_hint:
            # 目录缺 __init__.py 这类：补依赖是死路，别给「一键补装」
            text += "　·　插件没装好（目录不完整），去依赖自检删掉后重装"
        else:
            text += ("　·　多半是插件依赖没装全，可一键补装" if deps_hint
                     else "　·　可去依赖自检看具体情况")
        # 一行塞不下所有插件，逐条进 tooltip（用户可能就关心某几个）
        tip = "\n".join(
            "%s：%s" % (p.get("name") or "（未识别出插件）",
                        "、".join(p.get("mods") or []) or "原因未解析出")
            for p in hit.get("plugins") or [])
        # 「部分节点未启用」不另开横幅，但跟着进 tooltip：用户想找那个缺少的
        # 节点时，一眼能看到是哪个包没装（2026-12-03）
        part = plugin_log.summarize_partial(hit)
        if part:
            tip = (tip + "\n\n" + part) if tip else part
        self._deps_inst = iid
        self.plugin_banner.show_hit(text, hit.get("lines") or [], deps_hint, tip)
        self.statusBar().showMessage(text, 12000)

    def _on_deps_fix_clicked(self):
        """跳「环境管理 → 依赖管理」并直接拉起插件依赖自检"""
        iid = getattr(self, "_deps_inst", "")
        # 提示的是别的实例时先切过去——否则自检扫的是当前实例，补错人
        if iid:
            for idx, i in enumerate(self.cfg.get("instances") or []):
                if i.get("id") != iid:
                    continue
                if not self.current_inst() or self.current_inst().get("id") != iid:
                    self.cb_inst.setCurrentIndex(idx)
                break
        from app.ui.nav import NAV
        self.goto(NAV.ENV)
        try:
            self.env_page.tabs.setCurrentIndex(2)      # 依赖管理
            self.env_page._plugin_deps_check()
        except Exception as e:
            self.statusBar().showMessage("打开依赖自检失败：%s" % e, 8000)
        self.plugin_banner.hide()

    # ---------- 版本更新（2026-11-04 / 延迟提醒 2026-11-12）----------
    def check_updates(self, manual: bool = False, mode: str = ""):
        """检查更新。

        mode:
          manual  —— 用户点「检查更新」，结果一律弹窗反馈
          auto    —— 启动 6 秒后的自动检查（受「启动时自动检查」开关约束）
          delayed —— 启动满 1 小时后的主动提醒检查（受「延迟提醒」开关约束）
        """
        from app import updater
        from app.ui.update_banner import CheckWorker
        st = self.cfg.get("settings") or {}
        mode = mode or ("manual" if manual else "auto")
        # 主从开关（2026-11-13）：总开关关 → 启动与每小时都不查；只关每小时 → 启动照查
        try:
            from app import update_notify
            auto_on = update_notify.master_enabled(st)
            periodic_on = update_notify.enabled(st)
        except Exception:
            auto_on = bool(st.get("update_auto_check", True))
            periodic_on = auto_on and bool(st.get("update_delayed_check", True))
        if mode == "auto" and not auto_on:
            return
        if mode == "delayed" and not periodic_on:
            return
        if self._check_worker is not None and self._check_worker.isRunning():
            return
        self._update_mode = mode
        self._update_manual = (mode == "manual")
        self._check_worker = CheckWorker(self.cfg, force=manual, parent=self)
        self._check_worker.sig_done.connect(self._on_update_checked)
        self._check_worker.start()

    def _on_update_checked(self, info: dict):
        from PySide6.QtWidgets import QMessageBox
        from app import updater
        self._check_worker = None
        force_remind = bool(getattr(self, "_force_remind", False))
        self._force_remind = False        # 用完即清，别污染后续检查
        mode = self._update_mode or ("manual" if getattr(self, "_update_manual", False)
                                     else "auto")
        manual = mode == "manual"
        if not info.get("ok"):
            if manual:
                QMessageBox.information(self, "检查更新",
                                        f"暂时无法检查更新：\n{info.get('error')}")
            return
        if not info.get("has_update"):
            self.update_banner.hide()
            self._update_info = None
            if manual:
                QMessageBox.information(self, "检查更新",
                                        f"已是最新版本 v{updater.APP_VERSION}")
            return
        self._update_info = info
        self.update_banner.show_update(info)
        if mode == "delayed":
            # 主动提醒：延后期内只更新顶部横幅、不弹窗（检查节奏独立于延后）
            # force_remind：延后到期由定时器补查的那一次，不算打扰——用户自己约的时间
            try:
                from app import update_notify
                st2 = self.cfg.get("settings") or {}
                ok = force_remind or update_notify.should_remind(
                    st2, self._update_started)
            except Exception:
                ok = True
            if ok:
                self._show_update_reminder(info)

    # ---------- 每小时检查更新（2026-11-12 建，2026-11-13 改节奏）----------
    def _update_tick(self):
        """每分钟一次的时间判断：启动满 1 小时后，**每隔 1 小时**联网查一次

        延后（snooze）只压弹窗不拦检查：用户延后 4 小时里仍每小时静默查，
        真出了新版本，顶部横幅会更新，只是不弹窗打扰。
        """
        try:
            from app import update_notify
        except Exception:
            return
        if self._reminder_open:
            return
        st = self.cfg.get("settings") or {}
        now = _time.time()
        if not update_notify.should_check(st, self._update_started, now):
            return
        # 先记账再干活：本轮无论如何只算一次，避免同一分钟反复进这里
        update_notify.mark_checked(st, now)
        try:
            save_config(self.cfg)     # 走模块级引用，测试可 patch（别在函数里重新 import）
        except Exception:
            pass
        info = self._update_info or {}
        latest = str(info.get("latest") or "")
        # 已经知道有新版本、且这个版本还没提醒过 → 直接弹，不再白跑一次网络
        if info.get("has_update") and latest and latest not in self._update_reminded:
            if update_notify.should_remind(st, self._update_started, now):
                self._show_update_reminder(info)
            return
        # 其余情况（无更新 / 这个版本已提醒过 / 延后期）继续联网，可能有更新版本
        self.check_updates(mode="delayed")

    def _show_update_reminder(self, info: dict):
        from app import update_notify
        from app.ui.update_reminder import UpdateReminderDialog
        ver = str(info.get("latest") or "")
        if not ver or ver in self._update_reminded or self._reminder_open:
            return
        self._reminder_open = True
        try:
            dlg = UpdateReminderDialog(info, self)
            dlg.exec()
            act = dlg.action
        finally:
            self._reminder_open = False
        st = self.cfg.setdefault("settings", {})
        if act == "update":
            self._on_update_clicked()
            return
        if act == "later":
            # 延后：只记时间点，**不**把这个版本记进「已提醒」——
            # 到期那次还要再弹一次（2026-11-13 用户要求）。
            until = update_notify.snooze(st, dlg.delay_hours)
            save_config(self.cfg)
            self._arm_snooze()              # 到点立刻弹，不等下一次每小时检查
            import datetime as _dt
            try:
                when = _dt.datetime.fromtimestamp(until).strftime("%m-%d %H:%M")
            except Exception:
                when = ""
            self.statusBar().showMessage(f"已延后提醒：{when}" if when else "已延后提醒",
                                         6000)
            return
        # 「不再提醒」/ 直接关窗：只在本次运行内静音这个版本，
        # 不写 update_skipped_version —— 下次启动照常弹（用户要求 2026-11-13）
        self._update_reminded.add(ver)
        if act == "never":
            self.update_banner.hide()

    # ---------- 延后到期立刻弹（2026-11-13）----------
    _SNOOZE_MS_MAX = 2_000_000_000      # QTimer 单次毫秒上限（约 23 天）

    def _arm_snooze(self):
        """把「延后到期」排进定时器：到点立刻弹，不等下一次每小时检查"""
        try:
            from app import update_notify
        except Exception:
            return
        tm = getattr(self, "_snooze_timer", None)
        if tm is None:
            return
        tm.stop()
        st = self.cfg.get("settings") or {}
        until = update_notify.snooze_until(st)
        if until <= 0:
            return
        delay_ms = int((until - _time.time()) * 1000)
        tm.start(max(0, min(delay_ms, self._SNOOZE_MS_MAX)))

    def _on_snooze_due(self):
        """延后到期：立刻弹一次，不再等每小时检查

        这一路是用户自己约的时间，所以绕过「启动满 1 小时」的限制。
        """
        try:
            from app import update_notify
        except Exception:
            return
        st = self.cfg.get("settings") or {}
        if not update_notify.enabled(st):        # 开关被关掉 → 不打扰
            return
        until = update_notify.snooze_until(st)
        now = _time.time()
        if until > now:                          # 超长延后分块续期的中间段
            self._arm_snooze()
            return
        update_notify.clear_snooze(st)
        try:
            save_config(self.cfg)
        except Exception:
            pass
        info = self._update_info or {}
        latest = str(info.get("latest") or "")
        if info.get("has_update") and latest and latest not in self._update_reminded:
            self._show_update_reminder(info)
            return
        self._force_remind = True                # 补齐查回来的结果直接弹
        self.check_updates(mode="delayed")

    def _on_update_clicked(self):
        from PySide6.QtWidgets import QDialog
        from app.ui.update_banner import UpdateDialog
        if not self._update_info:
            self.check_updates(manual=True)
            return
        if self._update_info.get("missing_asset"):
            import webbrowser
            webbrowser.open(self._update_info.get("page") or "")
            return
        dlg = UpdateDialog(self._update_info, self)
        dlg.exec()
        if dlg.need_restart:
            self._quit_for_update()

    def _on_skip_version(self):
        from app.config import save_config
        ver = (self._update_info or {}).get("latest")
        if not ver:
            return
        self.cfg.setdefault("settings", {})["update_skipped_version"] = ver
        save_config(self.cfg)
        self.update_banner.hide()
        self._update_info = None

    def _quit_for_update(self):
        """更新已就绪：保存配置并退出（安装器/更新脚本已在后台接手）"""
        from PySide6.QtWidgets import QApplication
        from app.config import save_config
        try:
            save_config(self.cfg)
        except Exception:
            pass
        self.hide()
        if getattr(self, "tray", None) is not None:
            self.tray.hide()
        QApplication.quit()

    # ---------- 兼容入口 ----------
    def refresh_sidebar(self):
        self._sync_instances()
        self.comfyui_page.load_current()

    def _open_add_menu(self, _checked: bool = False):
        """顶栏「＋ 添加 ComfyUI」的入口菜单（0.8.40）

        两项：新建本机实例（走原有安装向导，行为一字未改）/ 添加远程实例。
        `clicked` 会把 checked 传进来，所以第一个参数要吃掉它。
        菜单弹在按钮左下角正下方，观感和普通下拉一致；**不用 setMenu()**，
        否则按钮上会多出一个下拉箭头，把原有外观改掉。
        """
        from PySide6.QtWidgets import QMenu
        from app.i18n import T
        menu = QMenu(self)
        act_local = menu.addAction(T("新建本机实例…"))
        act_remote = menu.addAction(T("添加远程实例…"))
        chosen = self._pick_add_action(menu)
        if chosen is act_local:
            self._run_setup_wizard()
        elif chosen is act_remote:
            self._add_instance(kind="remote")

    def _pick_add_action(self, menu):
        """弹出入口菜单并返回被选中的 QAction（模态，取消时返回 None）

        单独成方法有两个理由：
          · 弹窗位置策略只在这一处，调整观感不必碰菜单结构；
          · 离屏测试可以只替换这一个点。**别去 patch `QMenu.exec`**：Shiboken
            解析槽函数时先查 C++ 方法表，类级赋值会被忽略，测试会直接卡在真
            模态上（已实测）。
        """
        anchor = getattr(self, "b_setup", None) or self
        return menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _add_instance(self, kind: str = "local"):
        """弹「添加实例」对话框并落盘；`kind="remote"` 时连接方式预置为远程"""
        from app.ui.dialogs import InstanceDialog
        dlg = InstanceDialog(self, default_kind=kind)
        if dlg.exec() != InstanceDialog.Accepted:
            return
        data = dlg.result_data()
        data["id"] = "inst_" + uuid.uuid4().hex[:8]
        self.cfg["instances"].append(data)
        save_config(self.cfg)
        self._sync_instances()
        self.comfyui_page.load_current()
        # 广播刷新所有页（工作台/模型库/工作流等同步新实例）
        for i in range(self.stack.count()):
            w = self.stack.widget(i)
            if w and hasattr(w, "on_instance_changed"):
                try:
                    w.on_instance_changed()
                except Exception:
                    pass
        # 工作台全量强刷（实例名/目录卡/启停按钮状态）
        try:
            self.home_page.on_show()
        except Exception:
            pass

    def _maybe_show_whats_new(self):
        """升级首启弹「更新内容」（app/whats_new.py，失败静默）。"""
        try:
            from app.whats_new import maybe_show
            maybe_show(self)
        except Exception:
            pass

    def _run_setup_wizard(self):
        from app.ui.setup_wizard import SetupWizard
        wiz = SetupWizard(self)
        if wiz.exec() != SetupWizard.Accepted or not wiz.setup_result:
            return
        res = wiz.setup_result
        data = {
            "id": "inst_" + uuid.uuid4().hex[:8],
            "name": res.get("name") or os.path.basename(res["comfyui_path"]) or "新装 ComfyUI",
            "comfyui_path": res["comfyui_path"],
            "python_path": res["python_path"],
            "port": self._next_free_port(),
            "vram_mode": "自动",
            "extra_args": "",
            "auto_open_browser": True,
        }
        self.cfg["instances"].append(data)
        save_config(self.cfg)
        self._sync_instances()
        self.comfyui_page.load_current()
        QMessageBox.information(self, "ComfyHub",
                                f"环境安装完成，已添加实例「{data['name']}」。\n"
                                f"到「ComfyUI」页点『▶ 启动』即可使用。")

    def _next_free_port(self):
        from app.process import port_in_use
        used = {int(i.get("port") or 8188) for i in self.cfg["instances"]}
        port = 8188
        while port in used or port_in_use(port):
            port += 1
        return port

    # ---------- 启动孤儿检测 ----------
    def _init_orphan_check(self):
        """启动 0.8 秒后扫一次残留：上次会话崩溃/被强杀时 closeEvent 没机会跑，
        ComfyUI 会留在后台。新启动的实例已绑 kill-on-close Job（防新增），
        这里负责清理历史残留（防已存在的）。"""
        from PySide6.QtCore import QTimer
        QTimer.singleShot(800, self._check_orphans)

    def _check_orphans(self):
        if not self.isVisible():    # 未显示（自动化测试等）不弹窗
            return
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            # 无头测试环境绝不能弹模态窗（2026-10-31 实测：测试 show() 后
            # 机器上恰好有实例在跑 → QMessageBox.question 挂死整个测试进程）
            return
        try:
            from app.process import scan_orphans, kill_tree
            orphans = scan_orphans(
                self.cfg.get("instances") or [],
                exclude_pids=self.procs.running_pids())
            if not orphans:
                return
            lines = [f"· {o['inst'].get('name') or '实例'}"
                     f"（端口 {o['inst'].get('port')}，PID {o['pid']}）"
                     for o in orphans]
            r = QMessageBox.question(
                self, "发现残留的 ComfyUI",
                "检测到以下实例正在运行，但不是本次 ComfyHub 启动的：\n\n"
                + "\n".join(lines) + "\n\n"
                "这通常是上次 ComfyHub 异常退出（崩溃/被强制结束）留下的残留。\n"
                "是否立即结束它们？若它们是你手动启动的，请选择「否」保留。",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
            if r != QMessageBox.Yes:
                return
            for o in orphans:
                kill_tree(o["pid"])
                self.console_page.append_line(
                    f"[清理] 已结束残留实例"
                    f"「{o['inst'].get('name') or '实例'}」(PID {o['pid']})")
            self._notify("残留进程已清理",
                         f"已结束 {len(orphans)} 个残留 ComfyUI")
        except Exception as e:
            from app.log import log_exc
            log_exc(f"_check_orphans: {e}")

    # ---------- 关闭 ----------
    # ---------- 无边框窗口：边缘热区跟随 / 最大化时收起热区 ----------
    # DWM 属性号（dwmapi.h）
    _DWMWA_WINDOW_CORNER_PREFERENCE = 33
    _DWMWA_BORDER_COLOR = 34
    _DWMWCP_DONOTROUND = 1
    _DWMWCP_ROUND = 2
    _DWMWA_COLOR_NONE = 0xFFFFFFFE       # 不画 1px 描边
    _DWMWA_COLOR_DEFAULT = 0xFFFFFFFF

    def _apply_dwm_chrome(self, maximized=None):
        """Win11 原生窗口外观：还原态圆角+默认边框，最大化直角+无边框

        2026-11-22 用户报障「放大之后左边栏不是在最左边」：实测最大化后窗口
        左边、顶部各留 1~2px 桌面（x=0 整列是壁纸的渐变色，x=1 起才是窗口底色）。
        旧实现只在启动时调了一次 DWMWCP_ROUND、从不改回来，最大化后既没切直角
        也没去掉 DWM 那圈 1px 描边，叠上无边框窗口自身的边框内缩就成了那条缝。
        Win10 没有这两个属性，调用静默失败保持直角（Win10 本来也没有圆角语言）。
        """
        import ctypes
        import sys as _sys
        if _sys.platform != "win32":
            return
        if maximized is None:
            maximized = self.isMaximized()
        try:
            hwnd = int(self.winId())
            corner = ctypes.c_int(self._DWMWCP_DONOTROUND if maximized
                                  else self._DWMWCP_ROUND)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, self._DWMWA_WINDOW_CORNER_PREFERENCE,
                ctypes.byref(corner), ctypes.sizeof(corner))
            border = ctypes.c_uint(self._DWMWA_COLOR_NONE if maximized
                                   else self._DWMWA_COLOR_DEFAULT)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, self._DWMWA_BORDER_COLOR,
                ctypes.byref(border), ctypes.sizeof(border))
        except Exception:
            pass

    def _snap_maximized(self):
        """最大化后把窗口贴齐屏幕工作区（补掉残留的 1~2px 缝）

        Qt 无边框窗口最大化时几何是「原尺寸 + 当前屏幕」推算出来的，换过显示器
        或缩放比不同时会算偏 1px。只修正 ≤4px 的偏差：偏差再大说明不是这个问题
        （比如用户手动摆过窗口），强行设几何反而会打架。
        """
        if not self.isMaximized() or not hasattr(self, "setGeometry"):
            return
        try:
            scr = self.screen()
            if scr is None:
                from PySide6.QtGui import QGuiApplication
                scr = QGuiApplication.primaryScreen()
            if scr is None:
                return
            want, cur = scr.availableGeometry(), self.geometry()
            diffs = [abs(cur.x() - want.x()), abs(cur.y() - want.y()),
                     abs(cur.width() - want.width()),
                     abs(cur.height() - want.height())]
            if max(diffs) == 0 or max(diffs) > 4:
                return
            self.setGeometry(want)
        except Exception:
            pass

    # ---------------- 导航项高度自适应（2026-12-02 客户反馈「左边又折叠了」）----------------
    def _fit_nav(self):
        """按导航区实际可用高度拟合项高：项数×项高+间距必须塞进 nav 视口。

        背景：v0.8.42 新增第 10 项「工具台」后，10×62+9×4=656px 超过最小窗口
        （720 高）下的 ~600px 视口 → 最后一项「系统设置」只剩图标、文字被裁，
        侧栏还冒出滚动条（用户看到的「左边折叠」）。

        第二版（150% 缩放小屏）：只压项高不够 —— QSS 装饰（margin+padding+
        border）吃掉 26px，项高压到 52 时内容区只剩 26px = 图标本身，**整列
        文字被挤没**；而且 62px 常态其实也已经在临界线以下（图标 26 + 文字行
        15 + 装饰 26 = 67），Qt 会退化成「图标在左、文字在右」再把文字省略成
        「…」——这才是客户说的「UI 还是崩了」。
        第三版：QSS 装饰压到 16px、图标 22（紧凑档 18/10），62 与 50 两档都能
        容下两行；这里只负责按可用高度在 46~62 之间取档。

        量可用高度必须用 viewport()：nav.height() 含 QSS 边框内边距，实测差
        12px，按它算会算多一项、照样溢出（第一版就栽在这，客户 548/536）。
        垂直滚动条只吃宽度不吃高度，所以 viewport 高度是稳定的。
        """
        nav = getattr(self, "nav", None)
        if nav is None or nav.count() == 0:
            return
        n = nav.count()
        avail = nav.viewport().height()
        spacing = nav.spacing()
        if avail <= 0:
            return
        # QListView 的 IconMode 布局把 spacing 也算进首尾（实测总高 =
        # n×项高 + n×spacing，不是 (n-1)），按 (n-1) 算会多塞 1 个 spacing
        # → 客户小屏上 scrollMax 从 0 变 4，滚动条照样冒出来。
        h = (avail - spacing * n) // n
        compact = h < 56
        if compact != getattr(self, "_nav_compact", None):
            self._nav_compact = compact
            nav.setProperty("compact", "true" if compact else "false")
            # 属性选择器必须 unpolish/polish 才重算 QSS（icon-size/padding 都在
            # QSS 里，不重算的话紧凑档样式不会生效）
            nav.style().unpolish(nav)
            nav.style().polish(nav)
            nav.update()
        lo, hi = (46, 55) if compact else (56, 62)
        h = max(lo, min(hi, int(h)))
        if getattr(self, "_nav_h", None) == h:
            return                      # 高度没变不重设（避免布局抖动）
        self._nav_h = h
        for i in range(n):
            it = nav.item(i)
            if it.sizeHint().height() != h:
                it.setSizeHint(QSize(76, h))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        layout_grips(self)
        self._fit_nav()
        # resizeEvent 里读到的 viewport 还是旧几何（Qt 的布局尚未跑），算出的
        # 项高会偏大一项 → 溢出 → 冒滚动条。等这一轮布局落定再复算一次。
        # 拖动窗口时 resizeEvent 高频触发，用标志合并成一次排队。
        if not getattr(self, "_fit_q", False):
            self._fit_q = True
            QTimer.singleShot(0, self._fit_nav_deferred)

    def _fit_nav_deferred(self):
        """布局落定后的复算：几何已稳定，viewport 高度才是真实可用高度。"""
        self._fit_q = False
        self._nav_h = None              # 绕过高缓存，按新几何重算
        self._fit_nav()

    def changeEvent(self, ev):
        super().changeEvent(ev)
        if ev.type() == QEvent.Type.WindowStateChange:
            # 最大化后窗口贴满工作区，边缘热区还留着会出现"缩放光标"误导
            maximized = self.isMaximized()
            set_grips_visible(self, not maximized)
            if getattr(self, "title_bar", None) is not None:
                self.title_bar._sync_max_icon()
            # 圆角/描边跟着窗口状态走（2026-11-22）
            self._apply_dwm_chrome(maximized)
            if maximized:
                # 等这一轮布局落定再量几何，否则读到的是切换中的旧矩形
                QTimer.singleShot(0, self._snap_maximized)

    def closeEvent(self, event):
        # 关闭行为（2026-10-31）：settings.close_behavior = ask / close / minimize
        #   ask      = 弹框询问（退出 / 最小化到托盘，可勾「记住我的选择」）
        #   close    = 直接退出
        #   minimize = 最小化到托盘（直接 hide 收进托盘并提示，任务栏不留按钮）
        # 托盘「退出」置 _quit_direct 直通退出路径
        st = self.cfg.setdefault("settings", {})
        behavior = str(st.get("close_behavior") or "ask")
        # 最小化到托盘不拦（2026-12 客户定稿：只拦退出与切页）—— 窗口只是收起来，
        # 控件值一个没丢，弹框只会烦人。这里必须排在未保存检查之前。
        if not self._quit_direct and behavior == "minimize":
            event.ignore()
            self._hide_to_tray()
            return
        # 未保存拦截（客户反馈「改了设置没点保存就关窗，改动没了」）：
        #   · 勾过「记住我的选择」→ 退出不再提醒；切页/页内重填拦截不受影响；
        #   · 拦截框排在「关闭方式框」之前，且选了保存或放弃就跳过关闭方式框 ——
        #     否则会变成「关闭方式框 → 未保存框 → 保存确认框」三层。
        consented = False
        if not bool(st.get("close_remembered")):
            act = self._resolve_unsaved("all")
            if act in ("cancel", "fail"):
                event.ignore()       # 取消：留在窗口；保存失败：停在出错那页等用户改
                return
            consented = act in ("save", "discard")
        if not self._quit_direct and behavior != "close" and not consented:
            from app.ui.close_dialog import CloseChoiceDialog
            dlg = CloseChoiceDialog(self)
            if dlg.exec() != QDialog.Accepted or not dlg.choice:
                event.ignore()       # 取消/关掉弹窗：留在窗口
                return
            if dlg.remembered():
                st["close_behavior"] = dlg.choice
                # close_behavior 只有 ask/close/minimize 三值，分不清「用户主动设成
                # close」与「勾记住被固化」→ 单记一个标记；用户以后在设置页手动改
                # 那个下拉时会清掉它，未保存提醒随之恢复（见 settings_page）。
                st["close_remembered"] = True
                save_config(self.cfg)
                # 设置页下拉立即跟上（不然要切一次页才刷新，用户会以为没记住）
                if hasattr(self, "settings_page"):
                    self.settings_page.on_show()
            if dlg.choice == "minimize":
                event.ignore()
                self._hide_to_tray()
                return
        # 退出路径（直接退出 / 用户选了退出 / 托盘退出）：
        # 有实例运行中 → 明确提示"关闭会一并停止实例"，确认后才退
        running = [i.get("name") or "实例" for i in self.cfg.get("instances", [])
                   if self.procs.is_running(i)]
        if running:
            names = "、".join(running)
            # 主窗口藏在托盘（隐藏）时，挂在它上面的模态框在 Windows 上
            # 可能不被带到前台 → 看起来"没反应"。此时改用无父窗口弹框，
            # 让它自己成为顶层窗口（有任务栏按钮、必到前台）。
            parent = self if self.isVisible() else None
            r = QMessageBox.question(
                parent, "⚠️ 实例正在运行",
                f"当前有 {len(running)} 个实例正在运行：\n{names}\n\n"
                "关闭 ComfyHub 会一并停止这些实例（未保存的生成任务将中断），"
                "确定要关闭吗？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r != QMessageBox.Yes:
                event.ignore()
                return
        # 显卡监控栏（0.8.42 T02）：Tool 窗不计入 quitOnLastWindowClosed，
        # 退出路径必须显式关，否则可能残留小条或反过来挡住退出（§4.1 双保险之一）
        if getattr(self, "_gpu_monitor", None) is not None:
            try:
                self._gpu_monitor.close()
            except Exception:                   # noqa: BLE001
                pass
            self._gpu_monitor = None
        self.procs.stop_all()
        # 隧道先于监听线程收掉：它是进程内转发（无线程池外泄），但必须显式关监听、
        # 清注册表覆盖，否则退出后「127.0.0.1:8189 还在 listen」会假装实例还活着。
        # 退出路径一律吞异常（PRD C5 / X4：不允许任何 traceback 露出）。
        try:
            self.tunnel_manager.stop_all()
        except Exception:                   # noqa: BLE001
            pass
        # 本地模型服务（可选组件）是独立子进程，必须显式收——否则退出后
        # llama-server 会留在后台占着端口和内存（2026-11-15 新功能）
        try:
            if hasattr(self, "settings_page") and hasattr(
                    self.settings_page, "card_local"):
                self.settings_page.card_local.shutdown()
            else:
                from app import local_llm
                local_llm.SERVER.stop()
        except Exception:
            pass
        self._stop_watchers()   # 任务监听线程统一退出（2026-11-02 线程化后必须收）
        # 队列型 worker 兜底收尾（2026-12-06 客户报「关窗闪退」：Qt6Core 0xc0000409）
        self._closing = True
        self._drain_workers()
        event.accept()
