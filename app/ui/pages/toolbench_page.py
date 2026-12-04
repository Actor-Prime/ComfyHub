# -*- coding: utf-8 -*-
"""「🧰 工具台」页签（0.8.42 T09）

设计：ARCH_v0.8.42_toolbench.md §4.5.1 / §4.5.3-4.5.6。

卡片列表（registry 为唯一真相源）+ 状态点/状态词（status_of 对账，探活统一
在页刷新 worker 里做，0.4s 超时顺序探，不卡 UI）：
  · 启动 → ToolbenchStartWorker（手册 §10.2 四步，swap_worker 挂载，防双提交）；
  · 停止 → ops.stop 内联执行（kill_tree 很快，不值得开线程）；
  · 导入 → QMenu（**popup 非模态**——exec 会把 walk 脚本卡死在模态上，已实测
    QMenu 不进 activeModalWidget 栈、看门狗关不掉）→ QFileDialog 选文件夹/zip；
  · 生成 → ToolbenchGenDialog（成功发 generated 信号回刷列表）；
  · 删除 → 确认框列明目录 → 运行中先 stop → trash_path 回收站 → registry.remove；
  · 查看日志 → data/app.log 尾 200 行只读窗（pythonw 无 stdout，文件日志是
    唯一来源，手册 §10.4；父窗挂主窗，非模态）。

状态词/按钮文案在**显示时**过 T()（§9.1：状态词渲染时翻译，不入静态扫描），
颜色过 theme.fg()（浅色主题自动换色），refresh_theme() 重放。
控制台行前缀 `[工具台 …]` 由 console_page._SELF_PREFIX 归「自身操作」色。

0.8.48 导出/导入的变化（.workbench 版权保护；0.8.47 里叫 .cbench，导入端仍认）：
  · 导出 → 先弹 ExportPackDialog 问「作者名 / 锁死 or 允许衍生 / 版本号」，
    再选落盘位置；作者名留空则本次不签名（toolbench_pack 会退回老式包）。
  · 导入 → 预览框多两行：**署名**（明文声明）与 **验签结论**（结论）。
    两者必须分行，混在一起用户就会以为「名字写着谁就是谁」。
    验签失败要连点两次确认才放行（决策 12：有签名对不上不存在良性解释）。
  · 删除 → 先 mark_writable 再进回收站（锁死的包带只读文件，否则删不掉）。
"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFileDialog, QDialog, QFrame, QHBoxLayout, QLabel, QMenu, QMessageBox,
    QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from app import toolbench_ops as ops
from app import toolbench_registry as reg
from app.i18n import T
from app.shell import trash_path
from app.ui import theme
from app.ui.toast import show_toast
from app.workers import BgWorker, ToolbenchStartWorker, swap_worker

# 状态 → (中文词, 点色)。颜色全部取自 theme._LIGHT_MAP 既有条目（浅色可换）；
# 词在 _apply_statuses 里渲染时过 T()（动态展示文案，§9.1）
_STATUS_META = {
    "running": ("运行中", "#4cd47c"),
    "stopped": ("已停止", "#6c7a8c"),
    "error": ("无响应", "#e8635a"),
    "unknown": ("未知", "#7f8b9c"),
    "starting": ("启动中", "#e8a33d"),
}


class ToolbenchPage(QWidget):
    """工具台列表页（导航第 8 位，NAV.TOOLS）"""

    def __init__(self, cfg, mainwin):
        super().__init__()
        self.cfg = cfg
        self.mainwin = mainwin
        self._benches = []          # 最近一次 reg.load() 快照
        self._statuses = {}         # bid -> status（worker 对账结果 + 本地 starting）
        self._cards = {}            # bid -> 卡片控件字典
        self._starting = set()      # 正在启动中的 bid（防双提交）
        self._w_status = None       # 状态对账 worker（swap_worker 墓碑）
        self._w_start = None        # 启动 worker（同一时刻只允许一个）
        self._import_menu = None    # 导入菜单持引用（popup 非模态，防 GC）
        self._gen_dlg = None        # 生成对话框持引用
        self._log_dlg = None        # 日志窗持引用
        self._build()

    # ---------------------------------------------------------------- 构建
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(10)

        bar = QHBoxLayout()
        title = QLabel(T("工具台"))
        title.setObjectName("PageTitle")
        bar.addWidget(title)
        bar.addStretch()
        self.b_import = QPushButton(T("导入工具台"))
        self.b_import.clicked.connect(self._open_import_menu)
        bar.addWidget(self.b_import)
        self.b_gen = QPushButton(T("生成工具台"))
        self.b_gen.setProperty("accent", True)
        self.b_gen.clicked.connect(self._open_gen)
        bar.addWidget(self.b_gen)
        root.addLayout(bar)

        # 空态（registry 没有条目时显示）
        self.lb_empty = QLabel(
            T("还没有工具台。点「导入工具台」导入现成的，"
              "或点「生成工具台」让 AI 帮你做一个。"))
        self.lb_empty.setObjectName("TbEmpty")
        self.lb_empty.setWordWrap(True)
        root.addWidget(self.lb_empty)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self._list = QWidget()
        self._vlist = QVBoxLayout(self._list)
        self._vlist.setContentsMargins(0, 0, 0, 0)
        self._vlist.setSpacing(10)
        self._vlist.addStretch(1)          # 末尾弹簧：卡片顶对齐
        scroll.setWidget(self._list)
        root.addWidget(scroll, 1)

    # ---------------------------------------------------------------- 列表
    def on_show(self):
        """切到本页 / 外部要求刷新：重建列表 + 后台对账状态"""
        self._reload()
        self._refresh_status()

    def _reload(self):
        """从 registry 重建卡片（唯一真相源；生成/导入/删除后同样走这里）"""
        try:
            self._benches = reg.load()
        except Exception:                   # noqa: BLE001 - 列表刷新绝不炸页面
            self._benches = []
        while self._vlist.count() > 1:      # 只留末尾弹簧
            it = self._vlist.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        self._cards.clear()
        self.lb_empty.setVisible(not self._benches)
        for b in self._benches:
            bid = str(b.get("id") or "")
            if not bid:
                continue
            # 新条目先用 registry 里落盘的 status 兜底，worker 对账后再纠正
            self._statuses.setdefault(bid, str(b.get("status") or "unknown"))
            self._vlist.insertWidget(self._vlist.count() - 1, self._make_card(b))
        self._apply_statuses()

    def _make_card(self, bench: dict) -> QWidget:
        bid = str(bench.get("id") or "")
        card = QWidget()
        card.setObjectName("RowCard")
        # 不设这个 Qt 只画直边不裁圆角（QSS 背景需要 WA_StyledBackground）
        card.setAttribute(Qt.WA_StyledBackground, True)
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 12, 16, 12)
        v.setSpacing(6)

        # 行 1：状态点 + 名称 + 状态词 + 按钮组
        h1 = QHBoxLayout()
        h1.setSpacing(8)
        dot = QLabel("●")
        dot.setObjectName("TbDot")
        name = QLabel(str(bench.get("name") or bid))
        name.setObjectName("RowTitle")
        status = QLabel("")
        status.setObjectName("TbStatus")
        h1.addWidget(dot)
        h1.addWidget(name)
        h1.addWidget(status)
        h1.addStretch()

        b_start = QPushButton("")
        b_start.clicked.connect(lambda _c=False, x=bid: self._toggle_start(x))
        b_web = QPushButton(T("打开网页"))
        b_web.clicked.connect(lambda _c=False, x=bid: self._open_web(x))
        b_dir = QPushButton(T("打开目录"))
        b_dir.clicked.connect(lambda _c=False, x=bid: self._open_dir(x))
        b_log = QPushButton(T("查看日志"))
        b_log.clicked.connect(lambda _c=False, x=bid: self._view_log(x))
        b_exp = QPushButton(T("导出"))
        b_exp.setToolTip(T("打包成 .workbench 工作台包，可在别的电脑导入"
                           "（含网页界面与绑定工作流）"))
        b_exp.clicked.connect(lambda _c=False, x=bid, b=bench: self._export(x, b))
        b_del = QPushButton(T("删除"))
        b_del.clicked.connect(lambda _c=False, x=bid: self._delete(x))
        for b in (b_start, b_web, b_dir, b_log, b_exp, b_del):
            h1.addWidget(b)
        v.addLayout(h1)

        # 行 2：描述
        desc = QLabel(str(bench.get("desc") or ""))
        desc.setObjectName("RowDesc")
        desc.setWordWrap(True)
        v.addWidget(desc)

        # 行 3：端口 · 目录（整串动态拼接不入词表，只翻「端口」片段；
        # 目录写进 tooltip 给全路径，正文给相对目录名防超长撑破卡片）
        port = int(bench.get("port") or 0)
        meta = QLabel()
        meta.setObjectName("TbMeta")
        meta.setToolTip(reg.resolve_dir(bid))
        meta.setText(("%s %d · " % (T("端口"), port) if port > 0 else "")
                     + str(bench.get("dir") or bid))
        v.addWidget(meta)

        # 行 4：绑定的工作流（生成时带了才显示）。
        # 缺模型用警示色直接标在卡片上——「工具台能开但出不了图」是最费解的故障，
        # 不要等用户点开网页看着红灯猜。
        wf = bench.get("workflow") or {}
        lack = []
        if isinstance(wf, dict) and (wf.get("name") or wf.get("title")):
            lack = [str(x) for x in (wf.get("missing") or [])]
            wfname = str(wf.get("title") or wf.get("name") or "")
            txt = T("工作流") + " " + wfname
            if lack:
                txt += " · " + T("缺 %d 个模型") % len(lack)
            lb_wf = QLabel(txt)
            lb_wf.setObjectName("TbMeta")
            if lack:
                lb_wf.setStyleSheet("color:#e8a33d;")
                lb_wf.setToolTip("\n".join(
                    "%s → models/%s" % (x["file"], x.get("dir") or "?")
                    for x in (wf.get("requires") or []) if not x.get("ok", True)
                ) or "、".join(lack))
            else:
                lb_wf.setToolTip(wfname)
            v.addWidget(lb_wf)
        else:
            lb_wf = None

        self._cards[bid] = {
            "root": card, "dot": dot, "name": name, "status": status,
            "desc": desc, "meta": meta, "wf": lb_wf, "start": b_start,
            "web": b_web, "dir": b_dir, "log": b_log, "del": b_del,
            "exp": b_exp,
        }
        return card

    # ---------------------------------------------------------------- 状态
    def _refresh_status(self):
        """后台对账全部状态（status_of 含 0.4s 探活，必须离 UI 线程）"""
        benches = list(self._benches)
        if not benches:
            return

        def _probe():
            out = {}
            for b in benches:
                bid = str(b.get("id") or "")
                if not bid:
                    continue
                try:
                    out[bid] = ops.status_of(b)
                except Exception:           # noqa: BLE001 - 单条失败不影响其余
                    out[bid] = "unknown"
            return out

        w = BgWorker(_probe)
        w.sig_done.connect(self._on_status)
        swap_worker(self, "_w_status", w)
        w.start()

    def _on_status(self, res):
        if not isinstance(res, dict):
            return
        self._statuses.update(res)
        self._apply_statuses()

    def _apply_statuses(self):
        """把状态渲染到卡片（T() + theme.fg()；refresh_theme 也走这里重放）"""
        for bid, cw in self._cards.items():
            st = "starting" if bid in self._starting else \
                self._statuses.get(bid, "unknown")
            word, color = _STATUS_META.get(st, _STATUS_META["unknown"])
            fg = theme.fg(color)
            cw["dot"].setStyleSheet("color:%s; background:transparent;" % fg)
            cw["status"].setText(T(word))
            cw["status"].setStyleSheet(
                "color:%s; background:transparent; font-size:12px;" % fg)
            running = (st == "running")
            cw["start"].setText(T("停止") if running else T("启动"))
            cw["start"].setEnabled(bid not in self._starting)

    def refresh_theme(self):
        """切主题后重放状态色（点色是运行期 setStyleSheet，QSS 重染摸不到）"""
        try:
            self._apply_statuses()
        except Exception:                   # noqa: BLE001 - 主题刷新不许炸
            pass

    # ---------------------------------------------------------------- 启停
    def _toggle_start(self, bid: str):
        """卡片主按钮：运行中 → 停止；否则 → 启动"""
        if bid in self._starting:
            return
        bench = reg.get(bid)
        if not bench:
            self._reload()                  # 注册表里没了 → 列表过期，重建
            return
        if self._statuses.get(bid) == "running":
            self._stop(bench)
        else:
            self._start(bench)

    def _missing_now(self, bench: dict) -> list:
        """实时比对工作流所需模型（模型可能后来补上了，注册表里的快照会过期）"""
        wf = bench.get("workflow") or {}
        req = [r for r in (wf.get("requires") or [])
               if isinstance(r, dict) and r.get("file")]
        if not req:
            return []
        inst_id = str(bench.get("depends_inst") or "")
        inst = {}
        for i in (self.cfg.get("instances") or []):
            if isinstance(i, dict) and str(i.get("id") or "") == inst_id:
                inst = i
                break
        cp = str(inst.get("comfyui_path") or "")
        if not cp:
            return []                   # 查不了就不误报（宁可不提示也别吓人）
        try:
            from app import workflow_lib as wl
            have = wl.installed_models(cp)
        except Exception:               # noqa: BLE001
            return []
        return [r for r in req if str(r["file"]).lower() not in have]

    def _dep_inst(self, bench: dict) -> dict:
        """工具台依赖的实例（depends_inst → 配置里的实例）；没有则 {}"""
        dep = str((bench or {}).get("depends_inst") or "")
        if not dep:
            return {}
        for i in (self.cfg.get("instances") or []):
            if isinstance(i, dict) and str(i.get("id") or "") == dep:
                return i
        return {}

    def _inst_running(self, inst: dict) -> bool:
        """实例是否在跑（走 ProcManager 的缓存态，**不发 HTTP**，不卡 UI）

        缓存最多错一拍（≤2s）：真在跑却被判未运行，最多多弹一次窗，用户点
        「启动实例并继续」时 ensure_instance 会先探活、已就绪就零等待。
        """
        procs = getattr(self.mainwin, "procs", None)
        if procs is None or not inst:
            return False
        try:
            return bool(procs.is_running(inst))
        except Exception:               # noqa: BLE001 - 判不了当未运行
            return False

    def _ask_start_inst(self, bench: dict, inst: dict) -> str:
        """实例没运行时三选一（2026-12-03 客户需求）→ start / bench / cancel"""
        box = QMessageBox(self)
        box.setWindowTitle(T("实例未运行"))
        box.setIcon(QMessageBox.Warning)
        box.setText(T("工具台「%s」依赖 ComfyUI 实例「%s」，但它现在没有运行。")
                    % (bench.get("name") or "", inst.get("name") or ""))
        box.setInformativeText(
            T("直接启动工具台的话，网页能打开，但出图会全部失败。"))
        b_start = box.addButton(T("启动实例并继续"), QMessageBox.AcceptRole)
        b_bench = box.addButton(T("只启工具台"), QMessageBox.DestructiveRole)
        box.addButton(T("取消"), QMessageBox.RejectRole)
        box.setDefaultButton(b_start)
        box.exec()
        clicked = box.clickedButton()
        if clicked is b_start:
            return "start"
        if clicked is b_bench:
            return "bench"
        return "cancel"

    def _start(self, bench: dict):
        """启动四步全在 worker 线程（ToolbenchStartWorker → ops.start）"""
        bid = str(bench.get("id") or "")
        if not bid or bid in self._starting:
            return
        # ---- 0. 依赖实例是否在跑（2026-12-03）----
        # 实例没起来就启工具台，等于交付一个「网页能开、出图全失败」的东西；
        # 客户就是这么踩坑的。这里先问一句，选「启动实例并继续」时由 worker
        # 拉起实例并等 HTTP 就绪，就绪后才走后面四步。
        inst = self._dep_inst(bench)
        ensure_inst = None
        if inst and not self._inst_running(inst):
            choice = self._ask_start_inst(bench, inst)
            if choice == "cancel":
                return
            if choice == "start":
                ensure_inst = inst
            else:
                show_toast(self.window(),
                           T("已跳过启动实例：工具台能打开，但出图会失败"),
                           "info")
        # 缺模型不拦启动（页面能打开、能看参数），但必须当场说清，别让人
        # 对着「出图失败」猜是软件坏了
        miss = self._missing_now(bench)
        if miss:
            names = "、".join(str(m.get("file")) for m in miss[:3])
            show_toast(self.window(),
                       T("缺 %d 个模型：%s（工具台能打开，但出不了图）")
                       % (len(miss), names), "info")
            wf = dict((bench.get("workflow") or {}))
            wf["missing"] = [m.get("file") for m in miss]
            try:
                reg.update(bid, workflow=wf)    # 把过期快照改准，卡片同步刷新
            except Exception:                   # noqa: BLE001
                pass
            bench = reg.get(bid) or bench
        w0 = getattr(self, "_w_start", None)
        if w0 is not None and hasattr(w0, "isRunning") and w0.isRunning():
            # 同一时刻只跑一个启动（端口顺延/探活都是全局资源，别并发互踩）
            show_toast(self.window(), T("正在执行上一个操作，请稍候"), "info")
            return
        self._starting.add(bid)
        self._statuses[bid] = "starting"
        self._apply_statuses()
        w = ToolbenchStartWorker(bench, open_browser=True,
                                 ensure_inst=ensure_inst,
                                 ensure_procs=getattr(self.mainwin, "procs", None))
        w.sig_step.connect(lambda s: show_toast(self.window(), str(s), "info"))
        w.sig_done.connect(lambda res, x=bid: self._on_started(x, res))
        swap_worker(self, "_w_start", w)
        w.start()

    def _on_started(self, bid: str, res):
        """启动结果：msg/warn 来自 ops（动态人话，不入词表）→ toast + 重刷"""
        self._starting.discard(bid)
        res = res if isinstance(res, dict) else {}
        ok = bool(res.get("ok"))
        msg = str(res.get("msg") or (T("启动失败") if not ok else ""))
        warn = str(res.get("warn") or "")
        text = msg + (" · " + warn if warn else "")
        if text:
            show_toast(self.window(), text, "ok" if ok else "error")
        # 启动可能顺延了端口 / 回填了 pid → registry 已在 worker 里落盘，
        # 这里整表重建拿新值，再后台对账一次
        self._reload()
        self._refresh_status()

    def _stop(self, bench: dict):
        """停止内联执行（kill_tree 秒级，不值得开线程）"""
        bid = str(bench.get("id") or "")
        try:
            res = ops.stop(bench)
        except Exception as e:              # noqa: BLE001 - 人话报错给用户
            show_toast(self.window(), str(e)[:200], "error")
            return
        res = res if isinstance(res, dict) else {}
        ok = bool(res.get("ok"))
        msg = str(res.get("msg") or (T("已停止") if ok else T("失败")))
        show_toast(self.window(), msg, "ok" if ok else "error")
        if ok:
            self._statuses[bid] = "stopped"
        self._apply_statuses()
        self._refresh_status()

    # ---------------------------------------------------------------- 导入
    def _open_import_menu(self, _checked: bool = False):
        """「导入工具台」入口菜单：从文件夹 / 从 zip

        用 popup() 非模态而不是 exec()：exec 会阻塞点击槽，而 QMenu 不进
        activeModalWidget 栈（实测），walk 脚本的看门狗关不掉它 → 挂死。
        popup 模式下选中项自动收起，观感与 exec 一致。
        """
        menu = QMenu(self)
        act_folder = menu.addAction(T("从文件夹导入…"))
        act_zip = menu.addAction(T("从 zip 文件导入…"))
        act_pack = menu.addAction(T("从工作台包导入（.workbench）…"))
        act_folder.triggered.connect(lambda _c=False: self._import_folder())
        act_zip.triggered.connect(lambda _c=False: self._import_zip())
        act_pack.triggered.connect(lambda _c=False: self._import_pack())
        self._import_menu = menu           # 持引用防 GC（popup 非模态）
        anchor = getattr(self, "b_import", None) or self
        menu.popup(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _import_folder(self):
        src = QFileDialog.getExistingDirectory(self, T("导入工具台"))
        if not src:
            return
        self._do_import(src, is_zip=False)

    def _import_zip(self):
        src, _filter = QFileDialog.getOpenFileName(
            self, T("导入工具台"), "", "Zip (*.zip)")
        if not src:
            return
        self._do_import(src, is_zip=True)

    def _do_import(self, src: str, is_zip: bool):
        """校验三件套 → 复制/解压 → 入册；失败零残留并弹人话原因"""
        try:
            bench = reg.import_zip(src) if is_zip else reg.import_folder(src)
        except (ValueError, RuntimeError, OSError) as e:
            # 校验失败是 ValueError（零残留），复制/入册失败已各自回滚
            QMessageBox.warning(self, T("导入工具台"), str(e)[:400])
            return
        show_toast(self.window(),
                   T("导入成功") + " · " + str(bench.get("name") or ""), "ok")
        self.on_show()

    # ---------------------------------------------------------------- 工作台包
    def _import_pack(self):
        from app import toolbench_pack as pack
        # 筛选器同时列新老后缀：0.8.47 发出去的 .cbench 包必须还能选中导入
        # （用户手里那批文件不会自己改名）。判包看魔数，不看后缀。
        src, _f = QFileDialog.getOpenFileName(
            self, T("导入工作台包"), "",
            "ComfyHub %s (*%s *%s)" % (T("工作台包"), pack.EXT, pack.LEGACY_EXT))
        if not src:
            return
        self._do_import_pack(src)

    def _do_import_pack(self, src: str):
        """解密 → 校验 → 问绑定哪个实例 → 落盘入册（失败零残留）"""
        from app import cbench_identity as identity
        from app import toolbench_pack as pack
        try:
            pending = pack.PendingPack(src)
        except pack.PackError as e:
            QMessageBox.warning(self, T("导入失败"), str(e)[:400])
            return
        except Exception as e:          # noqa: BLE001 - 任何异常都要给人话
            QMessageBox.warning(self, T("导入失败"), str(e)[:400])
            return
        # 内容与签名清单不符 → 当场拒绝，别让用户连点两次确认再看见 commit 失败。
        # 签名覆盖的是文件清单，清单说文件长这样、包里却不是，没有第二种解释。
        if not pending.content_ok:
            msg = str((pending.manifest.get("verify") or {}).get("msg")
                      or T("包内容与签名清单不符"))
            pending.discard()
            QMessageBox.warning(self, T("导入失败"), msg[:400])
            return
        try:
            prev = pending.preview()
            # 密钥变更检测（设计决策 13）：**只有验签通过才记 TOFU**。
            # 验不过的包顺手记住它的公钥，等于把伪造者的钥匙登记成「这个作者的」，
            # 下次真作者发东西反而会被报「换钥」——把警告系统自己搞坏。
            key_state = "known"
            if pending.verify_state == "ok":
                try:
                    key_state = identity.remember_author(prev.get("author") or "",
                                                         prev.get("pubkey") or "")
                except Exception:       # noqa: BLE001 - 记录失败不影响导入
                    key_state = "known"
            picked = self._ask_pack_bind(prev, key_state)
            if picked is None:          # 用户取消
                pending.discard()
                return
            bench = pending.commit(picked)
        except pack.PackError as e:
            QMessageBox.warning(self, T("导入失败"), str(e)[:400])
            return
        except Exception as e:          # noqa: BLE001
            QMessageBox.warning(self, T("导入失败"), str(e)[:400])
            return
        show_toast(self.window(),
                   T("导入成功") + " · " + str(bench.get("name") or ""), "ok")
        self.on_show()

    # ---- 验签状态的显示文案（0.8.48；设计决策 4/6/12）----
    def _verify_line(self, prev: dict) -> tuple:
        """→ (文案, 颜色, 是否危险)

        三种状态各有各的说法，**不能合并成一句「签名异常」**：
        · ok   ：通过 → 绿，作者与版本一起显示
        · none ：老包/签名被摘 → 黄，只说「未经验证」，不指控任何人
        · bad  ：有签名但验不过 → 红，且不存在良性解释（决策 12）
        署名与验收结论分开显示：作者名是**明文声明**，谁都能填。
        """
        state = str((prev or {}).get("verify") or "none")
        author = str((prev or {}).get("author") or "")
        try:
            ver = int((prev or {}).get("version") or 0)
        except (TypeError, ValueError):
            ver = 0
        if state == "ok":
            return (T("🟢 已验证签名 · %s v%d") % (author or T("未署名"), ver),
                    "#4cd47c", False)
        if state == "bad":
            return (T("🔴 内容与作者签名不符，可能已被修改"), "#e8635a", True)
        return (T("🟡 来源未经验证（无签名的老包或签名已被移除）"),
                "#e8a33d", False)

    def _ask_pack_bind(self, prev: dict, key_state: str = "known"):
        """导入确认：显示包信息 + 签名状态 + 选一个本机实例绑定。

        返回 ""（暂不绑定）/ 实例 id / None（取消）。
        包里记的 depends_inst 是**源机器**的实例 id，换台电脑必然对不上，
        所以这里必须重选；不选也能导入，只是启动时会提示实例缺失。

        key_state（决策 13）：`cbench_identity.remember_author()` 的返回值，
        "changed" → 追加一行「该作者更换了签名密钥」。
        """
        from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox

        dlg = QDialog(self)
        dlg.setWindowTitle(T("导入工作台包"))
        dlg.setMinimumWidth(460)
        v = QVBoxLayout(dlg)
        v.setContentsMargins(18, 16, 18, 14)
        v.setSpacing(9)

        lb = QLabel(T("名称：") + (prev.get("name") or "—"))
        lb.setWordWrap(True)
        v.addWidget(lb)
        detail = []
        if prev.get("workflow"):
            detail.append(T("工作流：") + str(prev["workflow"])
                          + (T("（需要 %d 个模型）") % prev["requires"]
                             if prev.get("requires") else ""))
        if prev.get("files"):
            detail.append(T("文件：") + T("%d 个") % int(prev["files"]))
        if prev.get("exported_at"):
            detail.append(T("导出于：") + str(prev["exported_at"]))
        if detail:
            lb2 = QLabel("　·　".join(detail))
            lb2.setWordWrap(True)
            lb2.setStyleSheet("color:#7f8894; font-size:11px;")
            v.addWidget(lb2)

        # ---- 署名（明文声明，单独一行；与下面那行「验签结论」分开）----
        if prev.get("author"):
            try:
                ver = int(prev.get("version") or 0)
            except (TypeError, ValueError):
                ver = 0
            lb_au = QLabel(T("署名：") + str(prev["author"]) + " v%d" % ver)
            lb_au.setWordWrap(True)
            v.addWidget(lb_au)
        # ---- 验签结论（结论按状态换色；颜色走 theme.fg 兼容浅色主题）----
        text, color, danger = self._verify_line(prev)
        lb_sig = QLabel(text)
        lb_sig.setWordWrap(True)
        lb_sig.setStyleSheet("color:%s; font-size:12px;" % theme.fg(color))
        v.addWidget(lb_sig)
        if key_state == "changed":
            lb_key = QLabel(T("该作者更换了签名密钥，请确认来源"))
            lb_key.setWordWrap(True)
            lb_key.setStyleSheet("color:%s; font-size:12px;"
                                 % theme.fg("#e8a33d"))
            v.addWidget(lb_key)
        mode_now = str(prev.get("mode") or "")
        if mode_now == "locked":
            # 别写成「内容不可修改」：config.json 按设计不在基线里（port/tool.url
            # 会被顺延与注入改写，host 会随用途改），改这些是查不出来的。
            # 所以文案必须把「监听地址」也点名 —— 只写「端口」等于默认 host 被锁着，
            # 说清边界，免得用户以为这是 DRM。
            lb_lk = QLabel(T("此包为「锁死」模式：代码与界面不可修改"
                             "（端口、监听地址等运行时配置除外），被改过将无法启动"))
            lb_lk.setWordWrap(True)
            lb_lk.setStyleSheet("color:#7f8894; font-size:11px;")
            v.addWidget(lb_lk)
        elif mode_now == "derivable":
            lb_dv = QLabel(T("此包允许衍生：可以修改，改动会在你导出时记入来源链"))
            lb_dv.setWordWrap(True)
            lb_dv.setStyleSheet("color:#7f8894; font-size:11px;")
            v.addWidget(lb_dv)
        elif str(prev.get("baseline") or "") == "on_import":
            # 老包没声明能不能改 → 不替作者加锁，但会记一份"导入时的样子"，
            # 以后能核对（这句话别写成"改了会起不来"，实测确实能起）。
            lb_bl = QLabel(T("此包没有声明是否可修改：导入时会记录一份内容基线"))
            lb_bl.setWordWrap(True)
            lb_bl.setStyleSheet("color:#7f8894; font-size:11px;")
            v.addWidget(lb_bl)

        v.addWidget(QLabel(T("绑定到哪个 ComfyUI 实例？")))
        cb = QComboBox()
        cb.addItem(T("暂不绑定（导入后在卡片上再说）"), "")
        insts = [i for i in (self.cfg.get("instances") or [])
                 if isinstance(i, dict) and i.get("id")]
        for i in insts:
            cb.addItem(str(i.get("name") or i.get("id")), str(i.get("id")))
        # 同一台机器重复导入时，包里记的实例 id 可能正好对得上 → 默认选中它
        old = str(prev.get("depends_inst") or "")
        if old:
            hit = cb.findData(old)
            if hit > 0:
                cb.setCurrentIndex(hit)
        elif len(insts) == 1:
            cb.setCurrentIndex(1)       # 只有一个实例 → 默认就绑它
        v.addWidget(cb)

        lb3 = QLabel(T("工作流与网页界面都在包里，导入后点「启动」即可打开。"))
        lb3.setWordWrap(True)
        lb3.setStyleSheet("color:#7f8894; font-size:11px;")
        v.addWidget(lb3)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(T("导入"))
        bb.button(QDialogButtonBox.Cancel).setText(T("取消"))
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        v.addWidget(bb)
        if not dlg.exec():
            return None
        # 验签失败要**两次**确认（决策 12）：一次问「还要继续吗」，
        # 两次问「你知道风险吗」。有签名却对不上不存在良性解释，
        # 一次确认太容易被手指记忆点过去。
        if danger and not self._confirm_bad_pack():
            return None
        return str(cb.currentData() or "")

    def _confirm_bad_pack(self) -> bool:
        """验签失败的两次确认 → True 才放行"""
        a = QMessageBox.question(
            self, T("签名校验失败"),
            T("这个包带作者签名，但内容和签名对不上。\n"
              "可能是传输中损坏，也可能有人改过它。\n\n仍要继续导入吗？"),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if a != QMessageBox.Yes:
            return False
        b = QMessageBox.warning(
            self, T("风险确认"),
            T("导入后它的内容与作者发布的版本可能不一致。\n"
              "启动它等于运行一段来历不明的代码，确定知道风险吗？"),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return b == QMessageBox.Yes

    def _export(self, bid: str, bench: dict):
        """导出成 .workbench：先问署名/模式/版本（0.8.48）→ 再选落盘位置"""
        from app import toolbench_origin as origin
        from app import toolbench_pack as pack
        from app.ui.toolbench_pack_dialog import ExportPackDialog

        bench = bench or reg.get(bid)
        name = str((bench or {}).get("name") or bid or "toolbench")
        # 版本号预填「来源档案最后一层 +1」；模式沿用上次的（决策 5/7）
        version, mode, prev_locked = 1, "locked", False
        try:
            state = origin.read_origin(reg.resolve_dir(bid))
            prov = state.get("provenance") or []
            last = prov[-1] if prov else {}
            version = int(last.get("version") or 0) + 1
            mode = state.get("mode") or "locked"
            prev_locked = (mode == "locked")
        except Exception:                   # noqa: BLE001 - 读不到就用默认值
            version, mode, prev_locked = 1, "locked", False
        # 原包锁死 → 「允许衍生」置灰（locked 要能真的锁住传播路径）
        dlg = ExportPackDialog(self, version=max(1, version), mode=mode,
                               allow_derivable=not prev_locked)
        if not dlg.exec():
            return
        opts = dlg.values()

        safe = "".join(ch for ch in name
                       if ch not in '\\/:*?"<>|').strip() or bid
        dest, _f = QFileDialog.getSaveFileName(
            self, T("导出工作台"), safe + pack.EXT,
            "ComfyHub %s (*%s)" % (T("工作台包"), pack.EXT))
        if not dest:
            return
        res = pack.export_bench(bench, dest, author=opts.get("author") or "",
                                mode=opts.get("mode") or "locked",
                                version=opts.get("version"))
        if not res.get("ok"):
            QMessageBox.warning(self, T("导出失败"), str(res.get("msg") or ""))
            return
        msg = T("已导出 %d 个文件（%s KB）") % (
            int(res.get("files") or 0),
            max(1, int(res.get("bytes") or 0) // 1024))
        warn = str(res.get("warn") or "")
        show_toast(self.window(), msg + (" · " + warn if warn else ""), "ok")

    # ---------------------------------------------------------------- 生成
    def _open_gen(self, _checked: bool = False):
        """打开 AI 生成对话框（模态 exec：生成要盯进度，关窗有 busy 守卫）"""
        from app.ui.toolbench_gen_dialog import ToolbenchGenDialog
        if self._gen_dlg is not None:
            try:
                self._gen_dlg.close()
            except Exception:               # noqa: BLE001 - 旧窗已销毁则忽略
                pass
        dlg = ToolbenchGenDialog(self.cfg, self.window())
        dlg.generated.connect(self._on_generated)
        self._gen_dlg = dlg
        dlg.exec()

    def _on_generated(self, res):
        """生成成功：关窗信号已发 → 整表刷新；有警告则 toast 提醒"""
        self.on_show()
        res = res if isinstance(res, dict) else {}
        warns = [str(w) for w in (res.get("warnings") or []) if w]
        if warns:
            show_toast(self.window(), " · ".join(warns[:3]), "info")

    # ---------------------------------------------------------------- 管理
    def _open_web(self, bid: str):
        bench = reg.get(bid)
        if not bench:
            self._reload()
            return
        try:
            ops.open_web(bench)             # port<=0 时内部静默 no-op
        except Exception as e:              # noqa: BLE001
            show_toast(self.window(), str(e)[:200], "error")

    def _open_dir(self, bid: str):
        bench = reg.get(bid)
        if not bench:
            self._reload()
            return
        try:
            ops.open_dir(bench)
        except Exception as e:              # noqa: BLE001 - 目录缺失等人话
            QMessageBox.warning(self, T("打开目录"), str(e)[:300])

    def _view_log(self, bid: str):
        """data/app.log 尾 200 行只读窗（父窗挂主窗：非模态、不进本页子树）"""
        bench = reg.get(bid) or {"id": bid}
        text = ops.tail_log(bench, 200)
        old = self._log_dlg
        if old is not None:
            try:
                old.close()
            except Exception:               # noqa: BLE001
                pass
        dlg = QDialog(self.window())
        dlg.setWindowTitle(T("查看日志"))
        dlg.resize(760, 480)
        v = QVBoxLayout(dlg)
        ed = QPlainTextEdit()
        ed.setReadOnly(True)
        f = QFont("Consolas", 9)
        f.setStyleHint(QFont.Monospace)
        ed.setFont(f)
        ed.setPlainText(text or T("暂无日志"))
        v.addWidget(ed)
        row = QHBoxLayout()
        row.addStretch()
        b_close = QPushButton(T("关闭"))
        b_close.clicked.connect(dlg.close)
        row.addWidget(b_close)
        v.addLayout(row)
        self._log_dlg = dlg
        dlg.show()

    def _delete(self, bid: str):
        """删除：确认（列明目录）→ 运行中先停 → 回收站 → 注册表摘除"""
        if bid in self._starting:
            show_toast(self.window(), T("正在执行上一个操作，请稍候"), "info")
            return
        bench = reg.get(bid)
        if not bench:
            self._reload()                  # 已经没了 → 列表过期
            return
        d = reg.resolve_dir(bid)
        ans = QMessageBox.question(
            self, T("删除工具台"),
            T("该工具台目录将移入回收站（运行中会先停止）：") + "\n" + (d or bid),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ans != QMessageBox.Yes:
            return
        if self._statuses.get(bid) in ("running", "error"):
            try:
                ops.stop(bench)
            except Exception:               # noqa: BLE001 - 停不掉也继续删
                pass
        try:
            if d:
                # 锁死的工作台带只读文件：「移入回收站」遇到只读项会直接失败，
                # 锁死机制就变成「装了就删不掉」。删之前先把写权限放回来。
                try:
                    from app import toolbench_origin as origin
                    origin.mark_writable(d)
                except Exception:               # noqa: BLE001 - 放不开也照删
                    pass
                trash_path(d)               # 空/不存在静默返回（幂等）
        except Exception as e:              # noqa: BLE001 - 失败保留注册项
            QMessageBox.warning(self, T("删除工具台"), str(e)[:300])
            return
        try:
            reg.remove(bid)
        except Exception as e:              # noqa: BLE001
            QMessageBox.warning(self, T("删除工具台"), str(e)[:300])
            return
        self._statuses.pop(bid, None)
        show_toast(self.window(), T("已删除"), "ok")
        self.on_show()
