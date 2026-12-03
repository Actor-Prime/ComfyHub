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
        b_del = QPushButton(T("删除"))
        b_del.clicked.connect(lambda _c=False, x=bid: self._delete(x))
        for b in (b_start, b_web, b_dir, b_log, b_del):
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

    def _start(self, bench: dict):
        """启动四步全在 worker 线程（ToolbenchStartWorker → ops.start）"""
        bid = str(bench.get("id") or "")
        if not bid or bid in self._starting:
            return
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
        w = ToolbenchStartWorker(bench, open_browser=True)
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
        act_folder.triggered.connect(lambda _c=False: self._import_folder())
        act_zip.triggered.connect(lambda _c=False: self._import_zip())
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
