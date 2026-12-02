# -*- coding: utf-8 -*-
"""设置页：镜像源 / GitHub 代理 / 关于

2026-10-28：「高级设置」（专家模式 + 全局启动参数）按用户要求整体挪到
ComfyUI 实例设置页（comfyui_page.py 第三分区），本页只保留网络/界面/关于。
合并逻辑仍在 app/process.py build_command()（实例单独设置 > 全局）。
"""
import os

from PySide6.QtCore import Qt, Signal, QThread
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QComboBox,
    QPushButton, QGroupBox, QFormLayout, QMessageBox, QScrollArea,
    QFileDialog, QCheckBox, QSlider, QSpinBox, QDialog, QPlainTextEdit,
    QFrame, QRadioButton, QTableWidget, QTableWidgetItem, QHeaderView,
    QProgressDialog,
)

from app.config import save_config, APP_VERSION
from app.ui import theme
from app.bootstrap import PYPI_MIRRORS
from app.i18n import T
from app.ui.toast import show_toast
from app.workers import CleanupStatsWorker, CleanupWorker, swap_worker


class _AiTestWorker(QThread):
    """后台测接口：拉模型清单 + 发一条极短对话，避免同步请求卡住界面"""

    sig_done = Signal(object)

    def __init__(self, base: str, key: str, model: str, parent=None):
        super().__init__(parent)
        self._args = (base, key, model)

    def run(self):
        from app import ai_assist
        try:
            res = ai_assist.test_connection(*self._args)
        except Exception as e:      # 兜底：任何异常都变成可展示的结果
            from app import ai_assist as _as
            res = {"ok": False, "models": [], "model": "", "latency_ms": 0,
                   "reply": "", "msg": _as.describe_error(e, one_line=True)}
        self.sig_done.emit(res)


class _MirrorTestWorker(QThread):
    """后台测模型镜像端点连通性（2026-11-16）

    HTTP 请求绝不能放 UI 线程：端点不通时会卡满超时，整个设置页会像死机。
    """

    sig_done = Signal(object)

    def __init__(self, base: str, parent=None):
        super().__init__(parent)
        self._base = base

    def run(self):
        from app import mirror
        try:
            ok, msg, ms = mirror.probe(self._base)
        except Exception as e:      # 兜底：任何异常都变成可展示的结果
            ok, msg, ms = False, mirror.describe_error(e), 0
        self.sig_done.emit({"ok": ok, "msg": msg, "ms": ms})


def _mcp_state() -> tuple:
    """MCP 导出用的实例状态：(是否远程, 导出基址, 端口, 实例 dict)

    0.8.43：远程实例必须单独生成片段。第三方 comfyui-mcp 是**跑在本机**的
    stdio 服务（由 AI 客户端拉起），控制远程靠 --comfyui-url 指向远端地址；
    远程模式绝不能带 COMFYUI_CODE_PATH——那会让它误判成「本机安装」，
    去扫本机空目录，日志/模型类工具全报错。
    """
    from app.config import load_config
    from app import ai_tools
    from app import api_base as apib
    cfg = load_config()
    inst = ai_tools.current_instance(cfg) or {}
    port = int(inst.get("port") or 8188)
    # 0.8.40：导出给外部 MCP 客户端的必须是**用户保存的地址**，不能是隧道端口
    # （127.0.0.1:8189 只在 ComfyHub 进程活着时有效，粘到别的程序里必然连不上）
    base = apib.saved_api_base(inst) or f"http://127.0.0.1:{port}"
    return bool(apib.is_remote(inst)), base, port, inst


def _mcp_snippets() -> tuple:
    """生成两段 MCP 配置：①ComfyHub 自带（零依赖）②comfyui-mcp（需 node）
    返回 (comfyhub片段, comfyui-mcp片段, 实例端口)"""
    import sys as _sys
    import json as _json
    remote, base, port, inst = _mcp_state()
    exe = os.path.abspath(_sys.argv[0])
    a = _json.dumps({"comfyhub": {
        "command": exe, "args": ["mcp"]}}, ensure_ascii=False, indent=2)
    if remote:
        # 远程实例：官方推荐 npx 写法。主机非回环时 comfyui-mcp 自动进远程模式，
        # 跳过 COMFYUI_PATH 探测；装 ComfyUI 本体 / comfy-cli / 读日志 / 删模型
        # 会明确报错，生成、队列、工作流、Manager 装节点都可正常用。
        b = _json.dumps({"comfyui": {
            "command": "npx",
            "args": ["-y", "comfyui-mcp", "--comfyui-url", base]}},
            ensure_ascii=False, indent=2)
    else:
        b = _json.dumps({"comfyui": {
            "command": "node",
            "args": ["C:/path/to/node_modules/comfyui-mcp/dist/index.js"],
            "env": {"COMFYUI_URL": base,
                    "COMFYUI_CODE_PATH": inst.get("comfyui_path", "")}}},
            ensure_ascii=False, indent=2)
    return a, b, port


class _SubmitWorker(QThread):
    """后台上传诊断文本：网络请求绝不能跑在 UI 线程（会整个界面卡住）"""

    sig_done = Signal(bool, str)

    def __init__(self, report: str, contact: str, message: str, parent=None):
        super().__init__(parent)
        self._args = (report, contact, message)

    def run(self):
        from app.feedback import submit
        try:
            ok, msg = submit(*self._args)
        except Exception as e:            # submit 内部已兜底，这里再保一层
            ok, msg = False, f"{type(e).__name__}: {e}"
        self.sig_done.emit(ok, msg)


class _ExportWorker(QThread):
    """后台打包日志（2026-12-02）：只读文件 + 有界扫描，绝不占 UI 线程。

    日志多时（几个 MB 的 ComfyUI 输出 + 安装日志）压缩要几秒，放在主线程会让
    整个窗口「未响应」——用户会以为导出把软件搞崩了。"""

    sig_done = Signal(bool, str, dict)

    def __init__(self, path, cfg, procs, lines, states=None, parent=None):
        super().__init__(parent)
        self._path = path
        self._cfg = cfg
        self._procs = procs
        self._lines = lines
        self._states = states or {}

    def run(self):
        from app import diag_export
        try:
            # states 在 UI 线程算好传进来：QProcess 的运行状态不宜跨线程读
            info = diag_export.build_zip(self._path, cfg=self._cfg,
                                         procs=self._procs,
                                         console_lines=self._lines,
                                         states=self._states)
            self.sig_done.emit(True, "", info)
        except Exception as e:
            self.sig_done.emit(False, f"{type(e).__name__}: {e}", {})


class FeedbackDialog(QDialog):
    """反馈与诊断（方案A，2026-11-06）：本地生成诊断文本，用户预览/编辑后自行发出。

    铁律：不主动回传——只有用户点「匿名提交」才发送；文本默认脱敏
    （见 app/feedback.py 顶部注释），保留可编辑，用户看到什么发什么。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("反馈与诊断")
        self.resize(760, 600)
        v = QVBoxLayout(self)

        # 有提交通道时才声明“点按钮会发送”，没配好就老实说不填
        from app.feedback import endpoint
        self._can_submit = bool(endpoint())
        tip = QLabel(
            "诊断文本在本机生成并已脱敏（路径与密钥已隐藏，不含机器名/IP）。\n"
            "可直接编辑；只有点「匿名提交」才会发送，其余操作都不联网。"
            if self._can_submit else
            "诊断文本在本机生成并已脱敏（路径与密钥已隐藏，不含机器名/IP）。\n"
            "可直接编辑，然后复制或保存发给开发者；不会自动上传任何内容。")
        tip.setWordWrap(True)
        tip.setStyleSheet("color:#9aa4b2;")
        v.addWidget(tip)

        # ---- 用户自己的话（必填；和诊断报告分开，邮件里一眼能看懂）----
        lb_msg = QLabel("问题描述 / 建议")
        lb_msg.setStyleSheet("color:#c8d2de;")
        v.addWidget(lb_msg)
        self.ed_msg = QPlainTextEdit()
        self.ed_msg.setPlaceholderText(
            "请描述遇到的问题、期望的功能，或任何建议（至少 6 个字）…\n"
            "例如：启动实例后界面一直显示“未运行”，要手动刷新才正常。")
        self.ed_msg.setFixedHeight(96)
        v.addWidget(self.ed_msg)

        lb_diag = QLabel("诊断信息（自动生成，已脱敏，可编辑）")
        lb_diag.setStyleSheet("color:#c8d2de;")
        v.addWidget(lb_diag)

        self.txt = QPlainTextEdit()
        self.txt.setPlainText(self._gen())
        f = self.txt.font()
        f.setFamily("Consolas")
        self.txt.setFont(f)
        v.addWidget(self.txt, 1)

        # ---- 选填联系方式 + 匿名提交（地址未配置时整行隐藏，不打扰用户）----
        self.ed_contact = QLineEdit()
        self.ed_contact.setPlaceholderText("邮箱 / QQ（选填，方便回访，可留空完全匿名）")
        self.ed_contact.setMaxLength(120)
        v.addWidget(self.ed_contact)
        self.ed_contact.setVisible(self._can_submit)

        self.lb_state = QLabel("")
        self.lb_state.setStyleSheet("color:#5aa2ff;")
        v.addWidget(self.lb_state)

        row = QHBoxLayout()
        b_re = QPushButton("重新生成")
        b_re.clicked.connect(lambda: self.txt.setPlainText(self._gen()))
        row.addWidget(b_re)
        row.addStretch(1)
        self.b_submit = QPushButton("匿名提交")
        self.b_submit.setProperty("accent", True)
        self.b_submit.setToolTip("直接发送给开发者，无需登录；失败会自动保存到文件")
        self.b_submit.clicked.connect(self._submit)
        self.b_submit.setVisible(self._can_submit)
        row.addWidget(self.b_submit)
        b_copy = QPushButton("复制到剪贴板")
        b_copy.clicked.connect(self._copy)
        row.addWidget(b_copy)
        b_save = QPushButton("保存为文件…")
        b_save.clicked.connect(self._save)
        row.addWidget(b_save)
        b_issue = QPushButton("提交到 Gitee Issues")
        b_issue.clicked.connect(self._open_issue)
        row.addWidget(b_issue)
        v.addLayout(row)

    # ---------------------------------------------------------- 匿名提交
    def _submit(self):
        if not self._can_submit:
            return
        message = self.ed_msg.toPlainText().strip()[:2000]
        if len(message) < 6:
            self.lb_state.setText("请先填写问题描述或建议（至少 6 个字）")
            self.ed_msg.setFocus()
            return
        text = self.txt.toPlainText()
        # 单机防刷：频率/每日/每月/重复内容（按用户描述去重；状态只存哈希）
        from app.feedback import quota_check
        allowed, why = quota_check(text, key=message)
        if not allowed:
            self.lb_state.setText(why)
            return
        self.b_submit.setEnabled(False)
        self.b_submit.setText("提交中…")
        self._pending = (text, message)   # 成功后按这两个内容记账
        self._worker = _SubmitWorker(text, self.ed_contact.text().strip(), message, self)
        self._worker.sig_done.connect(self._on_submitted)
        self._worker.start()

    def _on_submitted(self, ok: bool, msg: str):
        self.b_submit.setEnabled(True)
        self.b_submit.setText("匿名提交")
        if ok:
            try:
                from app.feedback import quota_record
                report, message = getattr(self, "_pending", (self.txt.toPlainText(), ""))
                quota_record(report, key=message)
            except Exception:
                pass
            self.lb_state.setText("已提交，感谢反馈！开发者会尽快查看")
            return
        # 失败兜底：先自动落盘，落盘也失败就塞剪贴板，绝不让用户白写
        path = self._auto_save()
        if path:
            self.lb_state.setText(f"提交失败（{msg}），已自动保存到 {path}")
        else:
            self._copy()
            self.lb_state.setText(f"提交失败（{msg}），内容已复制到剪贴板")

    def _full_text(self) -> str:
        """导出/复制用：把用户描述放前面，诊断报告附在后面"""
        msg = self.ed_msg.toPlainText().strip()
        rep = self.txt.toPlainText()
        return f"{msg}\n\n{rep}" if msg else rep

    def _auto_save(self) -> str:
        import datetime as _dt
        try:
            d = os.path.join(os.path.expanduser("~"), "Desktop")
            if not os.path.isdir(d):
                d = os.path.expanduser("~")
            path = os.path.join(d, f"ComfyHub_feedback_{_dt.datetime.now():%Y%m%d_%H%M%S}.txt")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(self._full_text())
            return path
        except Exception:
            return ""

    @staticmethod
    def _gen() -> str:
        from app.feedback import collect
        try:
            return collect()
        except Exception as e:               # 收集失败也要给用户能发的东西
            import traceback
            from app.feedback import sanitize_text
            return (f"（诊断收集失败：{e}）\n\n"
                    + sanitize_text(traceback.format_exc()))

    def _copy(self):
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(self._full_text())
        self.lb_state.setText("已复制到剪贴板，可直接粘贴到 Issues / 群聊 / 邮件")

    def _save(self):
        import datetime as _dt
        default = os.path.join(
            os.path.expanduser("~"), "Desktop",
            f"ComfyHub_diag_{_dt.datetime.now():%Y%m%d_%H%M%S}.txt")
        path, _ = QFileDialog.getSaveFileName(
            self, "保存诊断文件", default, "文本文件 (*.txt)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(self._full_text())
            self.lb_state.setText(f"已保存：{path}")
        except Exception as e:
            QMessageBox.warning(self, "保存失败", str(e))

    def _open_issue(self):
        self._copy()   # 先把文本塞剪贴板，用户到页面 Ctrl+V 即可
        from app.feedback import issues_url
        SettingsPage._open_url(issues_url())
        self.lb_state.setText("已复制诊断文本，请在打开的页面粘贴（Ctrl+V）并提交")


class SettingsPage(QWidget):
    sig_saved = Signal()    # 保存完成（主窗据此实时重绘主题）

    def __init__(self, cfg, mainwin):
        super().__init__()
        self.cfg = cfg
        self.mainwin = mainwin
        st = self.cfg.setdefault("settings", {})
        self._build(st)
        # 2026-11-22 客户反馈：**首次安装后打开设置页，点一次「保存设置」会弹
        # 「本次将保存 14 处修改」（PyPI 镜像 (空)→阿里云、主题 (空)→dark …）**。
        # 原因是老 config.json 里压根没有这些键（用户从没设置过），diff 却把它们
        # 当成「空值 → 默认值」的改动。
        # 这里记一份「控件刚建好时的状态」当基线：老配置缺这个键、或存的是空值时，
        # 就用它来比较 —— 用户没动过自然就没有差异。
        self._baseline = self._collect_settings()

    def _collect_settings(self, hf_endpoint: str | None = None,
                          tools_dir: str | None = None) -> dict:
        """把控件当前状态收集成 settings 字典。

        保存（_save）和初始基线（__init__ 里的 self._baseline）共用这一份收集逻辑 ——
        基线就是「用户什么都没动时各控件的值」，用来判断哪些差异是真的。
        """
        from app import ai_providers as _prov
        from app import mirror as _mirror
        if hf_endpoint is None:
            _n = _mirror.normalize(self.ed_hf.text()) or _mirror.DEFAULT_ENDPOINT
            hf_endpoint = "" if _n == _mirror.DEFAULT_ENDPOINT else _n
        if tools_dir is None:
            tools_dir = self.ed_tools.text().strip().rstrip("\\/")
        return {
            "mirror": self.cb_mirror.currentText(),
            "gh_proxy": self.ed_ghproxy.text().strip(),
            "git_proxy": self.ed_gitproxy.text().strip(),
            "hf_endpoint": hf_endpoint,
            "tools_dir": tools_dir,
            "close_behavior": self.cb_close.currentData() or "ask",
            # 显卡监控栏（0.8.42 T02）；gpu_monitor_screen 是运行期键不收集
            # （UI 不编辑，st.update(pending) 不会覆盖它，先例 remote_output_dir）
            "gpu_monitor_enabled": bool(self.ck_gpu_mon.isChecked()),
            # 模型库顶部常显选装组件包（2026-12-03）；_save 末尾会同步模型库
            # 标题行按钮，所以保存即生效，不需要重启
            "show_comp_packs": bool(self.ck_comp_bar.isChecked()),
            "ai_enabled": self.ck_ai.isChecked(),
            "ai_provider": str(self.cb_ai_provider.currentData() or "custom"),
            "ai_base_url": self.ed_ai_base.text().strip(),
            "ai_api_key": self.ed_ai_key.text().strip(),
            # 模型名留空时用该服务商的默认候选兜底（候选为空的厂商才落到通用值）
            "ai_model": (self.cb_ai_model.currentText().strip()
                         or _prov.default_model(
                             str(self.cb_ai_provider.currentData() or "custom"))
                         or "deepseek-chat"),
            "ai_think": str(self.cb_ai_think.currentData() or "off"),
            "ai_max_tokens": int(self.sp_ai_max.value()),
            "ai_ctx_msgs": int(self.cb_ai_ctx.currentData() or 12),
            "ai_compress": str(self.cb_ai_compress.currentData() or "mid"),
            "ai_persona": self.ed_ai_persona.toPlainText().strip()[:4000],
            "ai_direct": bool(self.ck_ai_direct.isChecked()),
            "local_llm_model": (self.card_local.cb_model.currentData() or ""),
            "theme": self.cb_theme.currentData() or "dark",
            "bg_image": self._bg_value,
            "bg_zoom": round(float(self._bg_zoom), 4),
            "bg_off_x": round(float(self._bg_off_x), 4),
            "bg_off_y": round(float(self._bg_off_y), 4),
            "bg_opacity": int(self.sl_alpha.value()),
            "bg_blur": int(self.sl_blur.value()),
            "lang": self.cb_lang.currentData() or "zh",
            # 远程产物清理（2026-12-01，0.8.40 T07）
            "remote_cleanup_enabled": bool(self.ck_rc_auto.isChecked()),
            "remote_cleanup_policy": ("days" if self.rb_rc_days.isChecked()
                                      else "size"),
            "remote_cleanup_days": int(self.sp_rc_days.value()),
            "remote_cleanup_max_gb": int(self.sp_rc_gb.value()),
        }

    def _build(self, st):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        root = QVBoxLayout(body)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(16)

        t = QLabel("设置")
        t.setObjectName("PageTitle")
        root.addWidget(t)

        g1 = QGroupBox("网络")
        f1 = QFormLayout(g1)
        self.cb_mirror = QComboBox()
        self.cb_mirror.addItems(list(PYPI_MIRRORS.keys()))
        self.cb_mirror.setCurrentText(st.get("mirror", "阿里云"))
        f1.addRow("PyPI 镜像:", self.cb_mirror)
        self.ed_ghproxy = QLineEdit(st.get("gh_proxy", ""))
        self.ed_ghproxy.setPlaceholderText("留空直连；如 https://ghproxy.net/ （自动拼在 github URL 前）")
        f1.addRow("GitHub 代理:", self.ed_ghproxy)
        self.ed_gitproxy = QLineEdit(st.get("git_proxy", ""))
        self.ed_gitproxy.setPlaceholderText("git clone 专用代理（留空则同上）")
        f1.addRow("Git Clone 代理:", self.ed_gitproxy)

        # ---- 模型镜像端点（2026-11-16）----
        # 原先 HF 下载端点写死在 code 里（hf-mirror.com），用户换自建反代/公司内网
        # 镜像只能改代码重编译。这里开放成设置项，留空即用默认。
        from app import mirror as _mirror
        row_hf = QHBoxLayout()
        self.ed_hf = QLineEdit(st.get(_mirror.SETTINGS_KEY, "") or "")
        # placeholder 只写纯短语：i18n 是按整句查表，带上 %s 拼出来的地址就永远查不到
        self.ed_hf.setPlaceholderText("留空用默认镜像；可填自建反代或公司内网镜像")
        self.ed_hf.textChanged.connect(self._on_hf_edited)
        row_hf.addWidget(self.ed_hf)
        self.b_hf_test = QPushButton("测试")
        self.b_hf_test.setFixedWidth(64)
        self.b_hf_test.clicked.connect(self._test_hf)
        row_hf.addWidget(self.b_hf_test)
        b_hf_reset = QPushButton("恢复默认")
        b_hf_reset.setFixedWidth(88)
        b_hf_reset.clicked.connect(lambda: self.ed_hf.setText(""))
        row_hf.addWidget(b_hf_reset)
        f1.addRow("模型镜像端点:", row_hf)
        self.lb_hf = QLabel("")
        self.lb_hf.setWordWrap(True)
        f1.addRow("", self.lb_hf)
        self._refresh_hf_label()
        # 「恢复明文告警」（2026-12-01，0.8.40 PRD D4）：明文告警是实例级可忽略的，
        # 忽略错了得有个出口，否则用户只能手改 config.json
        row_warn = QHBoxLayout()
        self.b_restore_warn = QPushButton("恢复明文告警")
        self.b_restore_warn.setToolTip(
            "清空所有实例的「不再提示这个实例」标记，下次连接会重新提示")
        self.b_restore_warn.clicked.connect(self._restore_insecure_warn)
        row_warn.addWidget(self.b_restore_warn)
        self.lb_restore_warn = QLabel("")
        self.lb_restore_warn.setStyleSheet("color:#888; background:transparent;")
        row_warn.addWidget(self.lb_restore_warn, 1)
        f1.addRow("明文告警:", row_warn)
        root.addWidget(g1)

        # ---- 目录：共享工具（便携 Python/MinGit/torch）安装位置 ----
        g_dir = QGroupBox("目录")
        f_dir = QFormLayout(g_dir)
        row_tools = QHBoxLayout()
        self.ed_tools = QLineEdit(st.get("tools_dir", ""))
        self.ed_tools.setPlaceholderText("留空 = 默认（%APPDATA%\\ComfyHub\\tools）")
        row_tools.addWidget(self.ed_tools)
        b_browse = QPushButton("浏览…")
        b_browse.clicked.connect(self._pick_tools_dir)
        row_tools.addWidget(b_browse)
        b_reset = QPushButton("恢复默认")
        b_reset.clicked.connect(lambda: self.ed_tools.setText(""))
        row_tools.addWidget(b_reset)
        f_dir.addRow("工具目录:", row_tools)
        tip_dir = QLabel("便携 Python / MinGit / PyTorch 的安装位置，留空用默认。"
                         "修改后旧目录原样保留（不会自动搬迁），下次装机/修复生效。"
                         "⚠️ 自定义路径不在卸载器清理范围，删该目录即卸载工具。")
        tip_dir.setWordWrap(True)
        tip_dir.setStyleSheet("color:#888;")
        f_dir.addRow("", tip_dir)
        root.addWidget(g_dir)

        # ---- 远程产物（2026-12-01，0.8.40 T07 / PRD 5.5）----
        self._build_remote_group(root, st)

        # 共享外挂模型库整块已搬到「ComfyUI → 📚 共享外挂库」Tab（2026-11-08 用户要求：
        # 模型相关设置集中在 ComfyUI 页，系统设置只留网络/目录/界面/关于）

        g2 = QGroupBox("界面")
        f2 = QFormLayout(g2)
        # 语言（2026-11-01 首批中英包；页面文案在构建时翻译，切换需重启）
        self.cb_lang = QComboBox()
        self.cb_lang.addItem("简体中文", "zh")
        self.cb_lang.addItem("English (Beta · 部分界面)", "en")
        _il = self.cb_lang.findData(str(st.get("lang", "zh")))
        self.cb_lang.setCurrentIndex(_il if _il >= 0 else 0)
        f2.addRow("语言:", self.cb_lang)
        tip_lang = QLabel("保存后立即生效（表格行/日志等动态文案切页后对齐）")
        tip_lang.setStyleSheet("color:#888;")
        f2.addRow("", tip_lang)

        # 主题（2026-11-01）：深色 / 浅色 / 跟随系统 / 自定义
        self.cb_theme = QComboBox()
        self.cb_theme.addItem("深色", "dark")
        self.cb_theme.addItem("浅色", "light")
        self.cb_theme.addItem("跟随系统", "system")
        self.cb_theme.addItem("自定义（半透明 + 背景图）", "custom")
        _it = self.cb_theme.findData(str(st.get("theme", "dark")))
        self.cb_theme.setCurrentIndex(_it if _it >= 0 else 0)
        f2.addRow("主题:", self.cb_theme)
        tip_theme = QLabel("「跟随系统」读取 Windows 深浅色设置，系统切换后自动跟着变")
        tip_theme.setWordWrap(True)
        tip_theme.setStyleSheet("color:#888;")
        f2.addRow("", tip_theme)

        # 自定义两行（背景图 + 面板不透明度）：紧贴「主题」下方，只有选「自定义」才出现
        # （2026-11-01 用户要求：选了半透明就该在下面直接看到这两个选项条）
        self.box_custom = QWidget()
        fc = QFormLayout(self.box_custom)
        fc.setContentsMargins(0, 4, 0, 0)
        self._bg_value = str(st.get("bg_image", "") or "")
        # 背景图位置/缩放（2026-11-14）：选图后可拖动/滚轮调整，随图保存
        self._bg_zoom = max(1.0, min(4.0, float(st.get("bg_zoom", 1.0) or 1.0)))
        self._bg_off_x = max(-0.5, min(0.5, float(st.get("bg_off_x", 0.0) or 0.0)))
        self._bg_off_y = max(-0.5, min(0.5, float(st.get("bg_off_y", 0.0) or 0.0)))
        row_bg = QHBoxLayout()
        self.lb_bg = QLabel()
        self.lb_bg.setWordWrap(True)
        row_bg.addWidget(self.lb_bg, 1)
        btn_pick = QPushButton("选择图片…")
        btn_pick.clicked.connect(self._pick_bg)
        row_bg.addWidget(btn_pick)
        self.btn_bg_adjust = QPushButton("调整位置…")
        self.btn_bg_adjust.clicked.connect(self._adjust_bg)
        row_bg.addWidget(self.btn_bg_adjust)
        btn_clear = QPushButton("清除")
        btn_clear.clicked.connect(self._clear_bg)
        row_bg.addWidget(btn_clear)
        fc.addRow("背景图片:", row_bg)

        row_alpha = QHBoxLayout()
        self.sl_alpha = QSlider(Qt.Horizontal)
        self.sl_alpha.setRange(35, 100)          # 低于 35% 字看不清，下限夹住
        self.sl_alpha.setValue(int(st.get("bg_opacity", 72) or 72))
        self.lb_alpha = QLabel("%d%%" % self.sl_alpha.value())
        self.lb_alpha.setFixedWidth(44)
        self.sl_alpha.valueChanged.connect(
            lambda v: self.lb_alpha.setText("%d%%" % v))
        row_alpha.addWidget(self.sl_alpha, 1)
        row_alpha.addWidget(self.lb_alpha)
        fc.addRow("面板不透明度:", row_alpha)

        # 背景模糊（2026-11-14 方案 B）：抹平图片局部明暗差，深浅字都不怕花图；
        # 0 = 不模糊。和「面板不透明度」配合：先模糊再谈浓度，浓度可以开低点。
        row_blur = QHBoxLayout()
        self.sl_blur = QSlider(Qt.Horizontal)
        self.sl_blur.setRange(0, 24)
        self.sl_blur.setValue(int(st.get("bg_blur", 0) or 0))
        self.lb_blur = QLabel("%dpx" % self.sl_blur.value())
        self.lb_blur.setFixedWidth(44)
        self.sl_blur.valueChanged.connect(
            lambda v: self.lb_blur.setText("%dpx" % v))
        row_blur.addWidget(self.sl_blur, 1)
        row_blur.addWidget(self.lb_blur)
        fc.addRow("背景模糊:", row_blur)
        f2.addRow("", self.box_custom)

        # 关闭行为（2026-10-31）：与关闭询问框的「记住我的选择」共用同一设置
        self.cb_close = QComboBox()
        self.cb_close.addItem("每次询问", "ask")
        self.cb_close.addItem("直接退出程序", "close")
        self.cb_close.addItem("最小化到托盘", "minimize")
        idx_close = self.cb_close.findData(str(st.get("close_behavior", "ask")))
        self.cb_close.setCurrentIndex(idx_close if idx_close >= 0 else 0)
        f2.addRow("关闭主窗口时:", self.cb_close)
        tip_close = QLabel("「每次询问」下首次点关闭按钮会弹窗选择，"
                           "勾选『记住我的选择』后不再询问（随时可在此改回）")
        tip_close.setWordWrap(True)
        tip_close.setStyleSheet("color:#888;")
        f2.addRow("", tip_close)

        # 显卡监控栏开关（0.8.42 T02）：保存后 sig_saved 即时创建/销毁小条
        self.ck_gpu_mon = QCheckBox("显示显卡监控栏")
        self.ck_gpu_mon.setChecked(bool(st.get("gpu_monitor_enabled", False)))
        f2.addRow("", self.ck_gpu_mon)

        # 模型库顶部常显选装组件包（2026-12-03 客户反馈）：默认关 —— 模型库里只有
        # 想跑 MiniMax H3 视频才需要那 28.2GB，新用户刚装完看到大卡片容易被吓到
        # （以为软件出问题/被塞广告）。保存即生效（_save 里直接同步模型库按钮）。
        self.ck_comp_bar = QCheckBox(
            T("模型库顶部常显选装组件包（MiniMax H3 视频，28.2 GB）"))
        self.ck_comp_bar.setChecked(bool(st.get("show_comp_packs", False)))
        f2.addRow("", self.ck_comp_bar)
        root.addWidget(g2)

        # ---- 自定义主题的显隐与初值 ----
        self._refresh_bg_label()
        self.cb_theme.currentIndexChanged.connect(self._sync_custom_visible)
        self._sync_custom_visible()

        # ---- AI 接入（可选）：确定性查不到的疑难条目才调用 ----
        g_ai = QGroupBox("AI 接入（可选）")
        f_ai = QFormLayout(g_ai)
        self.ck_ai = QCheckBox("启用 AI 接入（仅确定性查不到时调用）")
        self.ck_ai.setChecked(bool(st.get("ai_enabled", False)))
        f_ai.addRow("", self.ck_ai)

        # ---- 服务商预设（2026-11-12 用户需求）----
        # 先选服务商：自动填好接口地址与候选模型；选「自定义」才手填地址。
        # 判定逻辑：存 ai_provider；旧配置没有该键 → 按 base_url 域名反查，
        # 查不到归「自定义」（保证老用户配置一字不改地显示出来）
        from app import ai_providers as _prov
        _saved_base = str(st.get("ai_base_url", "") or "")
        _pid = str(st.get("ai_provider", "") or "").strip()
        if not _pid:
            _pid = _prov.match(_saved_base)
        self.cb_ai_provider = QComboBox()
        self.cb_ai_provider.setMaxVisibleItems(24)     # 分组后条目多，一次多看几行
        # 分组渲染：国内 / 国际（含各厂海外站）/ 自定义。
        # 组标题项 data=None 且 disabled —— 否则用户能选中一个没有 base 的假项
        for _gname, _items in _prov.grouped():
            if self.cb_ai_provider.count():
                self.cb_ai_provider.insertSeparator(self.cb_ai_provider.count())
            if _gname:
                self.cb_ai_provider.addItem(f"—— {T(_gname)} ——", None)
                _it = self.cb_ai_provider.model().item(
                    self.cb_ai_provider.count() - 1)
                if _it is not None:
                    _it.setEnabled(False)      # 标题不可选
                    _f = _it.font()            # 加粗 + 强调色：分组一眼可辨
                    _f.setBold(True)
                    _it.setFont(_f)
                    _it.setForeground(QColor(theme.fg("#7aa2d0")))
            for _p in _items:
                self.cb_ai_provider.addItem(T(_p["name"]), _p["id"])
        _i_pid = self.cb_ai_provider.findData(_pid)
        self.cb_ai_provider.setCurrentIndex(_i_pid if _i_pid >= 0 else
                                            self.cb_ai_provider.count() - 1)
        self.cb_ai_provider.setToolTip(
            "选预设会自动填好接口地址与候选模型；你的服务商不在列表里就选最下面"
            "「自定义」，手动填地址")
        f_ai.addRow("服务商:", self.cb_ai_provider)
        self.lb_ai_prov_hint = QLabel("")
        self.lb_ai_prov_hint.setWordWrap(True)
        self.lb_ai_prov_hint.setStyleSheet("color:#6c7a8c; font-size:11px;")
        f_ai.addRow("", self.lb_ai_prov_hint)

        # 接口地址：预设下只读（显示实际地址，不黑盒），自定义下可编辑
        self.ed_ai_base = QLineEdit(_saved_base)
        self.ed_ai_base.setPlaceholderText(
            "OpenAI 兼容端点，如 https://api.deepseek.com/v1")
        self.ed_ai_base.setToolTip(
            "选「自定义」后可修改。预设地址来自各家官方文档，出问题请对照官网")
        f_ai.addRow("接口地址:", self.ed_ai_base)

        # API Key +「测试接口」：按钮随 Key 走（与常见 AI 客户端一致，
        # 也避免预设模式地址行只读时按钮跟着变灰）
        row_key = QHBoxLayout()
        row_key.setSpacing(8)
        self.ed_ai_key = QLineEdit(st.get("ai_api_key", ""))
        self.ed_ai_key.setEchoMode(QLineEdit.Password)
        self.ed_ai_key.setPlaceholderText("API Key（仅存本机 config.json）")
        row_key.addWidget(self.ed_ai_key, 1)
        self.b_ai_test = QPushButton("测试接口")
        self.b_ai_test.setToolTip("测连通 + 拉该 Key 可用的模型清单，并自动选中一个")
        self.b_ai_test.clicked.connect(self._test_ai)
        row_key.addWidget(self.b_ai_test)
        f_ai.addRow("API Key:", row_key)

        # 模型名：可编辑下拉 —— 预设给候选，测试后换成接口返回的真实清单
        self.cb_ai_model = QComboBox()
        self.cb_ai_model.setEditable(True)
        _cur_model = str(st.get("ai_model", "") or "")
        for _m in _prov.get(_pid)["models"]:
            self.cb_ai_model.addItem(_m)
        self.cb_ai_model.setCurrentText(_cur_model or _prov.default_model(_pid))
        if self.cb_ai_model.lineEdit():
            self.cb_ai_model.lineEdit().setPlaceholderText(
                "模型名，如 mimo-v2.6-pro / deepseek-chat")
        f_ai.addRow("模型名:", self.cb_ai_model)

        # ---- 思考强度 / 输出上限 / 上下文（2026-11-03）----
        # 参数名各家不同（thinking.type / enable_thinking / reasoning_effort），
        # 由 app/ai_models.py 按模型画像翻译，这里只给三档语义
        self.cb_ai_think = QComboBox()
        for label, val in (("关闭（最快，推荐）", "off"),
                           ("标准思考", "normal"),
                           ("深度思考", "deep")):
            self.cb_ai_think.addItem(label, val)
        _cur_think = str(st.get("ai_think", "") or "")
        _i = self.cb_ai_think.findData(_cur_think)
        self.cb_ai_think.setCurrentIndex(_i if _i >= 0 else 0)
        f_ai.addRow("思考强度:", self.cb_ai_think)

        self.sp_ai_max = QSpinBox()
        self.sp_ai_max.setRange(256, 32768)
        self.sp_ai_max.setSingleStep(256)
        self.sp_ai_max.setValue(int(st.get("ai_max_tokens") or 4000))
        self.sp_ai_max.setToolTip("单次回复的最大 token。开思考时要给足，否则正文会被思考过程挤空")
        f_ai.addRow("最大输出:", self.sp_ai_max)

        self.cb_ai_ctx = QComboBox()
        for n in (6, 12, 20, 40):
            self.cb_ai_ctx.addItem(f"最近 {n} 条消息", n)
        _cur_ctx = int(st.get("ai_ctx_msgs") or 12)
        _i = self.cb_ai_ctx.findData(_cur_ctx)
        self.cb_ai_ctx.setCurrentIndex(_i if _i >= 0 else 1)
        self.cb_ai_ctx.setToolTip("带多少历史消息进上下文。越多越慢也越贵，但多轮对话更连贯")
        f_ai.addRow("上下文:", self.cb_ai_ctx)

        # ---- 上下文压缩（2026-11-06）----
        self.cb_ai_compress = QComboBox()
        for label, val in (("关闭（只保留最近几条）", "off"),
                           ("轻度（窗口 90% 触发，保留 20% 原文）", "light"),
                           ("中度（窗口 85% 触发，保留 12% 原文，推荐）", "mid"),
                           ("激进（窗口 70% 触发，保留 6% 原文）", "strong")):
            self.cb_ai_compress.addItem(label, val)
        _cur_cp = str(st.get("ai_compress") or "mid")
        _ic = self.cb_ai_compress.findData(_cur_cp)
        self.cb_ai_compress.setCurrentIndex(_ic if _ic >= 0 else 2)
        self.cb_ai_compress.setToolTip(
            "按**模型上下文窗口**的比例判断，不是按消息条数——8k 和 128k 的模型"
            "同一个阈值没有意义。\n压缩掉的原文会另存一份，AI 能用 recall_history "
            "按关键词回查，所以档位越高越省，但细节不会真丢。")
        f_ai.addRow("上下文压缩:", self.cb_ai_compress)

        # ---- 助手设定 / 直连（2026-11-06）----
        # 默认就填好一份可用的设定（不留空），用户想改再改，改坏了能一键恢复
        from app.ai_persona import DEFAULT_PERSONA, resolve as _resolve_persona
        self.ed_ai_persona = QPlainTextEdit()
        self.ed_ai_persona.setPlainText(_resolve_persona(str(st.get("ai_persona") or "")))
        self.ed_ai_persona.setFixedHeight(118)
        self.ed_ai_persona.setToolTip(
            "这里的内容会作为系统提示词的开头（角色与偏好）。"
            "操作纪律（不许编造路径、报错要如实转述等）始终生效，不会被这里覆盖")
        _wrap_persona = QWidget()
        _pv = QVBoxLayout(_wrap_persona)
        _pv.setContentsMargins(0, 0, 0, 0)
        _pv.setSpacing(4)
        _pv.addWidget(self.ed_ai_persona)
        _pr = QHBoxLayout()
        _pr.setContentsMargins(0, 0, 0, 0)
        _b_reset_persona = QPushButton("恢复默认")
        _b_reset_persona.setStyleSheet(
            "QPushButton{background:transparent;border:none;color:#7aa2d0;}"
            "QPushButton:hover{text-decoration:underline;}")
        _b_reset_persona.setCursor(Qt.PointingHandCursor)
        _b_reset_persona.setToolTip("把助手设定改回出厂默认内容")
        _b_reset_persona.clicked.connect(
            lambda: self.ed_ai_persona.setPlainText(DEFAULT_PERSONA))
        _pr.addStretch(1)
        _pr.addWidget(_b_reset_persona)
        _pv.addLayout(_pr)
        f_ai.addRow("助手设定:", _wrap_persona)

        self.ck_ai_direct = QCheckBox("直连（不经过系统代理）")
        self.ck_ai_direct.setChecked(bool(st.get("ai_direct", True)))
        self.ck_ai_direct.setToolTip(
            "国内接口（DeepSeek/智谱/通义/MiMo 等）建议保持勾选。"
            "如果你的电脑开着全局代理且接口在境外，取消勾选改走代理")
        f_ai.addRow("", self.ck_ai_direct)

        self.lb_ai_profile = QLabel("")
        self.lb_ai_profile.setWordWrap(True)
        self.lb_ai_profile.setStyleSheet("color:#7f8894; font-size:11px;")
        f_ai.addRow("", self.lb_ai_profile)
        self.cb_ai_model.currentTextChanged.connect(self._refresh_ai_profile)
        # 服务商切换：填地址/候选模型/只读态（构造完再接线，避免初始化期乱触发）
        self.cb_ai_provider.currentIndexChanged.connect(self._on_provider_changed)
        self._apply_provider(self.cb_ai_provider.currentData() or "custom", init=True)

        # ---- 字段宽度：不再单独钉宽（第 3 版）----
        # 上一版把 7 个控件钉成 420、助手设定钉成 720，结果是「字段 420 / 文本框 720 /
        # 下方说明拉满」三种右边缘，用户看了仍觉得没对齐。现在整页统一 900 单列、
        # 所有控件 fill，右边缘由分组框决定，天然对齐。
        self._refresh_ai_profile(self.cb_ai_model.currentText())

        self.lb_ai_state = QLabel("")
        self.lb_ai_state.setWordWrap(True)
        self.lb_ai_state.setStyleSheet("color:#888;")
        f_ai.addRow("", self.lb_ai_state)
        tip_ai = QLabel(
            "用于「未识别节点 / 无直链模型」的疑难推断，结果标『🤖 待验证』"
            "需人工确认后再用。国内推荐 DeepSeek / 智谱 / 通义（均为 OpenAI 兼容"
            "接口）。不配置则完全走本地确定性识别，不影响其他功能。")
        tip_ai.setWordWrap(True)
        tip_ai.setStyleSheet("color:#888;")
        f_ai.addRow("", tip_ai)

        self.b_ai_mcp = QPushButton("外部 Agent 接入（MCP）…")
        self.b_ai_mcp.setToolTip("生成 MCP 配置片段，让 WorkBuddy / Claude 等外部 AI 客户端"
                                 "通过 MCP 协议操作 ComfyHub 管理的实例")
        self.b_ai_mcp.clicked.connect(self._open_mcp_dialog)
        f_ai.addRow("", self.b_ai_mcp)
        root.addWidget(g_ai)

        # 本地模型（可选组件）2026-11-15：
        # 独立成卡片而不是塞进上面表单——安装/下载是"动作"，不是"配置项"，
        # 混在表单里会让「保存」的语义变模糊（下载完并不需要点保存）。
        from app.ui.pages.local_llm_card import LocalLlmCard
        self.card_local = LocalLlmCard(self.cfg)
        self.card_local.sig_apply.connect(self._apply_local_provider)
        root.addWidget(self.card_local)

        # 保存按钮不再放在滚动内容里（2026-11-06 用户要求）：
        # 页面很长，滚到中间就看不到按钮了；改为页面底部常驻栏（见 _build 末尾）
        root.addSpacing(4)
        g3 = QGroupBox("关于")
        v3 = QVBoxLayout(g3)
        # 版本号必须单独成一个控件：翻译是「控件树扫描 + 词表精确匹配」，
        # 版本号并进同一段文本会让键每次都变，英文模式就只能退回中文
        # （v0.8.07 实测踩到：关于框文案升版本后不再翻译）
        lb_ver = QLabel(f"ComfyHub v{APP_VERSION}")
        lb_ver.setStyleSheet("color:#9aa4b2;")
        v3.addWidget(lb_ver)
        lb_desc = QLabel("PySide6 轻量 ComfyUI 多实例管理器（46MB 便携包）\n\n"
                         "Python 3.13 · PySide6 · MIT")
        lb_desc.setStyleSheet("color:#9aa4b2;")
        v3.addWidget(lb_desc)

        # ---- 仓库超链接（2026-11-05 用户要求把 Gitee / GitHub 放上来）----
        # 用扁平按钮而不是 QLabel 富文本 <a>：i18n 是「控件树扫描 + 词表精确
        # 匹配」且会 setText(text())，富文本 HTML 会把整段当 key 永不命中；
        # 按钮文本是纯词条，英文模式正常替换。
        from app import updater as _upd
        row_links = QHBoxLayout()
        row_links.setSpacing(14)
        for _txt, _url in (
                ("Gitee 仓库", f"https://gitee.com/{_upd.OWNER}/{_upd.REPO}"),
                ("GitHub 仓库", f"https://github.com/{_upd.GITHUB_SLUG}")):
            _b = QPushButton(_txt)
            _b.setFlat(True)
            _b.setCursor(Qt.PointingHandCursor)
            _b.setToolTip(_url)
            _b.setStyleSheet(
                "QPushButton{border:none;background:transparent;color:#5aa2ff;"
                "text-align:left;padding:0;background-color:transparent;}"
                "QPushButton:hover{color:#8cc0ff;text-decoration:underline;}")
            _b.clicked.connect(lambda _=False, u=_url: self._open_url(u))
            row_links.addWidget(_b)
        row_links.addStretch(1)
        v3.addLayout(row_links)

        # ---- 反馈与诊断（2026-11-06 方案A：本地收集+脱敏，零网络回传）----
        # ---- 导出日志包（2026-12-02 客户要求：出问题时整包发回来判断）----
        row_fb = QHBoxLayout()
        b_fb = QPushButton("反馈与诊断…")
        b_fb.clicked.connect(self._open_feedback)
        row_fb.addWidget(b_fb)
        b_log = QPushButton("导出日志包…")
        b_log.setToolTip("打包软件日志、ComfyUI 输出、插件与组件状态（已脱敏），"
                         "出问题时把这个 zip 发给开发者")
        b_log.clicked.connect(self._export_logs)
        row_fb.addWidget(b_log)
        row_fb.addStretch(1)
        v3.addLayout(row_fb)

        # ---- 版本更新（2026-11-04）----
        row_up = QHBoxLayout()
        self.b_check_upd = QPushButton("检查更新")
        self.b_check_upd.clicked.connect(self._check_updates)
        row_up.addWidget(self.b_check_upd)
        self.ck_upd_auto = QCheckBox("启动时自动检查")
        self.ck_upd_auto.setChecked(bool(st.get("update_auto_check", True)))
        self.ck_upd_auto.toggled.connect(self._save_update_prefs)
        row_up.addWidget(self.ck_upd_auto)
        # 周期检查（2026-11-12 建，2026-11-13 用户要求改成每小时一次）：
        # 长挂机也能及时知道新版本，不是只在启动那一小时查一次
        self.ck_upd_delayed = QCheckBox("每小时检查一次更新")
        self.ck_upd_delayed.setChecked(bool(st.get("update_delayed_check", True)))
        self.ck_upd_delayed.toggled.connect(self._save_update_prefs)
        row_up.addWidget(self.ck_upd_delayed)
        self._sync_update_dependent()      # 主从联动（2026-11-13）
        self.b_upd_skip = QPushButton("清除「跳过版本」")
        self.b_upd_skip.setVisible(bool(st.get("update_skipped_version")))
        self.b_upd_skip.clicked.connect(self._clear_skipped_version)
        row_up.addWidget(self.b_upd_skip)
        row_up.addStretch(1)
        v3.addLayout(row_up)

        self.lb_upd_state = QLabel("")
        self.lb_upd_state.setWordWrap(True)
        self.lb_upd_state.setStyleSheet("color:#7f8894; font-size:11px;")
        v3.addWidget(self.lb_upd_state)
        self._refresh_update_state()
        root.addWidget(g3)
        root.addStretch(1)

        # 宽屏修形（第 3 版，2026-11-08）：
        # 之前是「字段限 420 / 助手设定 720 / 说明拉满」三种宽度并存 —— 用户反馈
        # 「这些还是没有对齐」。改成**整页一条 900 的单列**：分组框、字段、说明
        # 全部 fill，右边缘自然全部对齐（900 也是表单类页面的舒适阅读宽度，
        # 2560 全屏下不会缩成中间一条）。
        try:
            self.sl_alpha.setMaximumWidth(520)
        except Exception:
            pass

        body.setMaximumWidth(1640)
        scroll.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        # ---- 底部常驻栏（不随滚动走，和 ComfyUI 实例页一致）----
        # 先来一条分隔线：内容滚到底时最后几行会贴到按钮栏上、看着像被切断
        # （2026-11-08 用户报「这边加一条分界线」）
        sep = QFrame()
        sep.setObjectName("FooterSep")
        sep.setFixedHeight(1)
        outer.addWidget(sep)
        bar = QHBoxLayout()
        bar.setContentsMargins(18, 4, 18, 12)
        self.lb_saved = QLabel("")
        self.lb_saved.setStyleSheet("color:#6f7885; font-size:11px;")
        bar.addWidget(self.lb_saved)
        bar.addStretch(1)
        self.b_save = QPushButton("保存设置")
        self.b_save.setObjectName("SaveBtn")
        self.b_save.setCursor(Qt.PointingHandCursor)
        self.b_save.setToolTip("保存本页所有设置（快捷键 Ctrl+S 也可）")
        self.b_save.clicked.connect(self._save)
        bar.addWidget(self.b_save)
        outer.addLayout(bar)

        # Ctrl+S 也能保存（tooltip 里承诺了就得有）
        try:
            from PySide6.QtGui import QKeySequence, QShortcut
            self._sc_save = QShortcut(QKeySequence("Ctrl+S"), self)
            self._sc_save.activated.connect(self._save)
        except Exception:
            pass

    # ------------------------------------------------------------ 远程产物
    def _build_remote_group(self, root, st):
        """「远程产物」分组（PRD 5.5.1）：四列表 + 自动清理控件 + 底部两按钮"""
        g = QGroupBox("远程产物")
        v = QVBoxLayout(g)
        v.setSpacing(8)

        # 灰字：`缓存在 <路径>，删的是本地副本，远端原图不受影响`
        # 含动态路径 → 走 `T()` 拼片段（控件树扫描只认静态整句），并且**整句一个
        # 可换行 QLabel**：路径长（英文句子更长）+ 三段 HBox 会把路径/后半句挤到裁字
        self.lb_rc_dir = QLabel("")
        self.lb_rc_dir.setWordWrap(True)
        self.lb_rc_dir.setStyleSheet("color:#888; background:transparent;")
        v.addWidget(self.lb_rc_dir)

        self.tb_remote = QTableWidget(0, 4)
        self.tb_remote.setHorizontalHeaderLabels(["实例", "文件数", "占用", "动作"])
        _hh = self.tb_remote.horizontalHeader()
        _hh.setSectionResizeMode(0, QHeaderView.Stretch)
        _hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        _hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        _hh.setSectionResizeMode(3, QHeaderView.Fixed)
        self.tb_remote.setColumnWidth(3, 210)
        self.tb_remote.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tb_remote.setSelectionBehavior(QTableWidget.SelectRows)
        # 行高 30：动作列里是两个 26px 的按钮，默认行高会把它们压扁/截断
        self.tb_remote.verticalHeader().setVisible(False)
        self.tb_remote.verticalHeader().setDefaultSectionSize(30)
        self.tb_remote.setMinimumHeight(96)
        v.addWidget(theme.card_table(self.tb_remote))

        # 自动清理（默认关）：策略单选 + 两个数字
        h_auto = QHBoxLayout()
        h_auto.setSpacing(8)
        self.ck_rc_auto = QCheckBox("自动清理远程产物")
        self.ck_rc_auto.setToolTip("默认关闭；开启后每次取到远端产物时检查一次（10 分钟最多一次）")
        self.rb_rc_days = QRadioButton("保留最近")
        self.sp_rc_days = QSpinBox()
        self.sp_rc_days.setRange(1, 365)
        self.lb_rc_days = QLabel("天")
        self.rb_rc_size = QRadioButton("总量不超过")
        self.sp_rc_gb = QSpinBox()
        self.sp_rc_gb.setRange(1, 500)
        self.lb_rc_gb = QLabel("GB")
        _pol = str(st.get("remote_cleanup_policy") or "days").lower()
        self.rb_rc_days.setChecked(_pol != "size")
        self.rb_rc_size.setChecked(_pol == "size")
        self.sp_rc_days.setValue(int(st.get("remote_cleanup_days") or 30))
        self.sp_rc_gb.setValue(int(st.get("remote_cleanup_max_gb") or 10))
        self.ck_rc_auto.setChecked(bool(st.get("remote_cleanup_enabled")))
        for w in (self.ck_rc_auto, self.rb_rc_days, self.sp_rc_days,
                  self.lb_rc_days, self.rb_rc_size, self.sp_rc_gb, self.lb_rc_gb):
            h_auto.addWidget(w)
        h_auto.addStretch(1)
        v.addLayout(h_auto)
        self.rb_rc_days.toggled.connect(lambda _c: self._sync_rc_policy())
        self.ck_rc_auto.toggled.connect(lambda _c: self._sync_rc_policy())
        self._sync_rc_policy()

        tip_rc = QLabel("超限时从最旧的文件开始删，跳过最近 1 小时内还在用的文件。"
                        "删除后需要时重新取图")
        tip_rc.setWordWrap(True)
        tip_rc.setStyleSheet("color:#888; background:transparent;")
        v.addWidget(tip_rc)

        h_btn = QHBoxLayout()
        self.lb_rc_state = QLabel("")
        self.lb_rc_state.setStyleSheet("color:#888; background:transparent;")
        h_btn.addWidget(self.lb_rc_state, 1)
        self.b_rc_clean_all = QPushButton("全部清空")
        self.b_rc_clean_all.clicked.connect(self._remote_clean_all)
        self.b_rc_refresh = QPushButton("重新统计")
        self.b_rc_refresh.clicked.connect(lambda: self._refresh_remote_stats(force=True))
        h_btn.addWidget(self.b_rc_clean_all)
        h_btn.addWidget(self.b_rc_refresh)
        v.addLayout(h_btn)

        self._rc_rows = []          # 表格行 ↔ 目录的映射（按钮回调要用）
        self._rc_busy = False
        self._rc_worker = None
        self._rc_clean_worker = None
        root.addWidget(g)
        self._fit_remote_table()

    def _sync_rc_policy(self):
        """只有勾了自动清理，策略控件才可编辑；策略决定哪个数字框亮"""
        on = self.ck_rc_auto.isChecked()
        days = self.rb_rc_days.isChecked()
        for w in (self.rb_rc_days, self.rb_rc_size):
            w.setEnabled(on)
        self.sp_rc_days.setEnabled(on and days)
        self.sp_rc_gb.setEnabled(on and not days)

    def _remote_root(self) -> str:
        from app import api_base
        return os.path.dirname(api_base.remote_output_dir({}, self.cfg))

    def _refresh_remote_stats(self, force: bool = False):
        """后台统计（缓存 5 分钟）；期间显示「统计中…」，界面绝不卡（PRD E1）"""
        if not hasattr(self, "tb_remote") or self._rc_busy:
            return
        self._rc_busy = True
        self.lb_rc_state.setText(T("统计中…"))
        _root = self._remote_root()
        self.lb_rc_dir.setText(T("缓存在") + " " + _root
                               + T("，删的是本地副本，远端原图不受影响"))
        self.lb_rc_dir.setToolTip(_root)
        w = CleanupStatsWorker(self.cfg.get("instances") or [], self.cfg, force=force)
        w.sig_done.connect(self._on_remote_stats)
        swap_worker(self, "_rc_worker", w)
        w.start()

    def _on_remote_stats(self, res: dict):
        self._rc_busy = False
        from app import remote_cleanup as rc
        res = res or {}
        rows = list(res.get("rows") or [])
        self._rc_rows = rows
        self.tb_remote.setRowCount(0)
        for row in rows:
            r = self.tb_remote.rowCount()
            self.tb_remote.insertRow(r)
            self.tb_remote.setItem(r, 0, QTableWidgetItem(str(row.get("name") or "")))
            if not row.get("exists"):
                # 目录不存在 → 「尚无缓存」（不是 0 B、不报错，PRD E1）
                self.tb_remote.setItem(r, 1, QTableWidgetItem(T("尚无缓存")))
                self.tb_remote.setItem(r, 2, QTableWidgetItem("—"))
            else:
                self.tb_remote.setItem(
                    r, 1, QTableWidgetItem(self._count_text(row.get("files"))))
                if row.get("error"):
                    self.tb_remote.setItem(r, 2, QTableWidgetItem(str(row["error"])))
                else:
                    self.tb_remote.setItem(
                        r, 2, QTableWidgetItem(rc.human_size(row.get("bytes"))))
            self.tb_remote.setCellWidget(r, 3, self._rc_actions(row))
        _total = res.get("total") or {}
        self.tb_remote.insertRow(self.tb_remote.rowCount())
        r = self.tb_remote.rowCount() - 1
        it = QTableWidgetItem(T("总计"))
        it.setForeground(QColor("#7fa8d9"))
        self.tb_remote.setItem(r, 0, it)
        self.tb_remote.setItem(r, 1, QTableWidgetItem(
            self._count_text(_total.get("files"))))
        self.tb_remote.setItem(r, 2, QTableWidgetItem(rc.human_size(_total.get("bytes"))))
        self.tb_remote.setItem(r, 3, QTableWidgetItem(""))
        self._fit_remote_table()
        if res.get("error"):
            self.lb_rc_state.setText(T("统计失败：") + str(res["error"]))
        else:
            self.lb_rc_state.setText(
                T("已统计") if rows else T("还没有远程实例，暂无缓存"))

    def _count_text(self, n) -> str:
        """「6 张」/「6 files」：中文量词不分单复数，英文单数把词表里的复数尾 s 去掉

        不能给单数再开一个 key —— 中文模式下 `T()` 是恒等，会把 key 本身（"张单数"）
        直接显示出来。词表只留 "张" → "files"。
        """
        from app import i18n as _i18n
        cnt = int(n or 0)
        unit = T("张")
        if _i18n.get_lang() != "zh" and cnt == 1 and unit.endswith("s"):
            unit = unit[:-1]
        return f"{cnt} {unit}"

    def _fit_remote_table(self):
        """按行数收放表格高度：3 行时不要留一大片空白，实例多了也不无限拉长"""
        rows = self.tb_remote.rowCount()
        hh = self.tb_remote.horizontalHeader().height()
        body = sum(self.tb_remote.rowHeight(r) for r in range(rows))
        h = hh + body + 2 * self.tb_remote.frameWidth() + 10
        self.tb_remote.setFixedHeight(max(96, min(320, h)))
        self.tb_remote.setVerticalScrollBarPolicy(
            Qt.ScrollBarAsNeeded if h > 320 else Qt.ScrollBarAlwaysOff)

    def _rc_actions(self, row: dict):
        """每行的「打开目录 / 清空」按钮"""
        from app import remote_cleanup as rc
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        b_open = QPushButton("打开目录")
        b_open.setFixedHeight(26)
        path = str(row.get("dir") or "")
        b_open.setEnabled(bool(path) and os.path.isdir(path))
        b_open.clicked.connect(lambda _c=False, p=path: self._open_path(p))
        b_clean = QPushButton("清空")
        b_clean.setFixedHeight(26)
        b_clean.setEnabled(bool(row.get("exists")))
        b_clean.clicked.connect(lambda _c=False, r=dict(row): self._remote_clean_one(r))
        h.addWidget(b_open)
        h.addWidget(b_clean)
        h.addStretch(1)
        return w

    def _open_path(self, path: str):
        try:
            os.startfile(path)          # noqa: S606 - Windows 资源管理器
        except Exception:               # noqa: BLE001
            QMessageBox.information(self, "ComfyHub", f"打不开目录：\n{path}")

    def _remote_clean_one(self, row: dict):
        """单个实例清空（PRD 5.5.3 逐字确认文案）"""
        from app import remote_cleanup as rc
        n = int(row.get("files") or 0)
        size = rc.human_size(row.get("bytes"))
        name = str(row.get("name") or "")
        box = QMessageBox(self)
        box.setWindowTitle("ComfyHub")
        box.setIcon(QMessageBox.Warning)
        box.setText(f"将删除本地缓存里「{name}」的 {n} 个文件（{size}）。\n"
                    "删的是 ComfyHub 的本地副本，远端原图不受影响；"
                    "下次看这张图会重新下载。\n确认删除？")
        b_ok = box.addButton("删除本地副本", QMessageBox.DestructiveRole)
        box.addButton("取消", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not b_ok:
            return
        self._start_clean(str(row.get("dir") or ""))

    def _remote_clean_all(self):
        """全部清空（含孤儿目录）：确认文案要写明文件数与总大小"""
        from app import remote_cleanup as rc
        files = sum(int(r.get("files") or 0) for r in self._rc_rows)
        size = rc.human_size(sum(int(r.get("bytes") or 0) for r in self._rc_rows))
        box = QMessageBox(self)
        box.setWindowTitle("ComfyHub")
        box.setIcon(QMessageBox.Warning)
        box.setText(f"将删除全部远程实例的本地副本：共 {files} 个文件（{size}）。\n"
                    "远端原图不受影响，下次取图会重新下载。\n确认删除？")
        b_ok = box.addButton("删除本地副本", QMessageBox.DestructiveRole)
        box.addButton("取消", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not b_ok:
            return
        self._start_clean("")

    def _start_clean(self, path: str):
        self.lb_rc_state.setText(T("正在清理…"))
        w = CleanupWorker(path, self.cfg.get("instances") or [], self.cfg)
        w.sig_done.connect(self._on_cleanup_done)
        swap_worker(self, "_rc_clean_worker", w)
        w.start()

    def _on_cleanup_done(self, res: dict):
        from app import remote_cleanup as rc
        res = res or {}
        n = int(res.get("deleted") or 0)
        freed = rc.human_size(res.get("freed"))
        skip = int(res.get("skipped") or 0)
        msg = f"已删除 {n} 个文件，释放 {freed}。"
        if skip:
            msg += f"\n{skip} 个文件正在使用，没删。关掉预览或稍后再清。"
        errs = list(res.get("errors") or [])
        if res.get("error"):
            errs.append(str(res["error"]))
        if errs:
            msg += "\n" + "\n".join(errs[:3])
        self.lb_rc_state.setText(msg.replace("\n", "  "))
        QMessageBox.information(self, "ComfyHub", msg)
        self._refresh_remote_stats(force=True)

    # ------------------------------------------------------------ 打开链接
    @staticmethod
    def _open_url(url: str):
        """用系统默认浏览器打开仓库地址"""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl(url))

    # ------------------------------------------------------------ 反馈与诊断
    def _open_feedback(self):
        FeedbackDialog(self).exec()

    # ------------------------------------------------------------ 导出日志包
    def _export_logs(self):
        """导出日志包（2026-12-02）：软件 / ComfyUI / 组件 一次打包，脱敏后交用户发出

        为什么单独做而不是并进「反馈与诊断」：那个是文本框，贴不下几 MB 的
        ComfyUI 输出；而且用户要的是「点一下、拿个 zip、发给你」，不用理解内容。
        """
        from app import diag_export
        default = diag_export.default_path()
        path, _ = QFileDialog.getSaveFileName(
            self, "导出日志包", default, "压缩包 (*.zip)")
        if not path:
            return
        if not path.lower().endswith(".zip"):
            path += ".zip"

        procs = getattr(self.mainwin, "procs", None)
        try:
            lines = list(getattr(procs, "log_buffer", []) or [])
        except Exception:
            lines = []
        try:
            import copy as _copy
            cfg = _copy.deepcopy(getattr(self, "cfg", {}) or {})
        except Exception:
            cfg = getattr(self, "cfg", {}) or {}

        # 运行状态在 UI 线程先算好（与界面显示同源），后台线程只读文件
        states = {}
        try:
            own = getattr(procs, "is_own", None)
            running = getattr(procs, "is_running", None)
            for inst in (cfg.get("instances") or []):
                iid = inst.get("id")
                if iid is None:
                    continue
                if callable(own) and own(inst):
                    states[iid] = "运行中（本程序启动）"
                elif callable(running) and running(inst):
                    states[iid] = "运行中（外部进程/远程）"
                else:
                    states[iid] = "未运行"
        except Exception:
            states = {}

        dlg = QProgressDialog("正在收集日志…（日志较多时要几秒）", "", 0, 0, self)
        dlg.setWindowTitle("导出日志包")
        dlg.setCancelButton(None)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.show()
        self._export_dlg = dlg

        self._export_worker = _ExportWorker(path, cfg, procs, lines, states, self)
        self._export_worker.sig_done.connect(self._on_exported)
        self._export_worker.start()

    def _on_exported(self, ok: bool, err: str, info: dict):
        dlg = getattr(self, "_export_dlg", None)
        if dlg is not None:
            try:
                dlg.close()
            except Exception:
                pass
        self._export_dlg = None
        if not ok:
            QMessageBox.warning(self, "导出失败", err or "未知错误")
            return

        path = info.get("path") or ""
        n = len(info.get("files") or [])
        mb = (info.get("zip_bytes") or 0) / 1048576
        box = QMessageBox(self)
        box.setWindowTitle("日志包已导出")
        box.setIcon(QMessageBox.Information)
        box.setText("日志包已导出：\n" + path)
        tip = (f"共 {n} 个文件，{mb:.1f} MB。\n"
               "内容已脱敏（路径、密钥已隐藏），可直接发给开发者。")
        if info.get("warnings"):
            tip += f"\n有 {len(info['warnings'])} 项采集告警，详见包内 00_清单.txt。"
        box.setInformativeText(tip)
        b_open = box.addButton("打开所在文件夹", QMessageBox.ActionRole)
        box.addButton("好", QMessageBox.AcceptRole)
        box.exec()
        if box.clickedButton() is b_open:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(
                QUrl.fromLocalFile(os.path.dirname(os.path.abspath(path))))

    # ------------------------------------------------------------ 模型镜像端点
    def _refresh_hf_label(self, msg: str = "", ok: bool | None = None):
        """把「当前生效端点」写到说明行；带 msg 时优先显示测试结果

        文案一律按「短语 T() + 动态值」拼开：整句含地址/耗时的话，
        i18n 整串查表永远命中不了，英文模式会一直漏译。
        """
        from app import mirror as _mirror
        if not msg:
            cur = _mirror.display()
            mark = T("（默认）") if _mirror.is_default() else ""
            pending = _mirror.normalize(self.ed_hf.text()) or _mirror.DEFAULT_ENDPOINT
            if pending == cur:
                self.lb_hf.setText("%s：%s%s" % (T("当前生效"), cur, mark))
            else:
                self.lb_hf.setText("%s：%s" % (T("保存后生效"), pending))
            self.lb_hf.setStyleSheet("color:#888;")
            return
        if ok is None:
            self.lb_hf.setStyleSheet("color:#888;")
        else:
            self.lb_hf.setStyleSheet("color:%s;" % (
                theme.fg("#4cd47c") if ok else theme.fg("#e8635a")))
        self.lb_hf.setText(msg)

    def _on_hf_edited(self, _text: str):
        # 用户改了输入就丢掉上次的测试结论，免得拿旧结果盖住新地址
        self._refresh_hf_label()

    def _test_hf(self):
        from app import mirror as _mirror
        raw = self.ed_hf.text().strip()
        ok, norm, err = _mirror.validate(raw)
        if not ok:
            self._refresh_hf_label("⚠️ %s" % T(err), ok=False)
            return
        if getattr(self, "_hf_worker", None) and self._hf_worker.isRunning():
            return          # 上一轮还没回来，别并排跑两个
        self.b_hf_test.setEnabled(False)
        self._refresh_hf_label("%s %s …" % (T("正在测试"), norm))
        w = _MirrorTestWorker(norm, self)
        w.sig_done.connect(self._on_hf_tested)
        self._hf_worker = w
        w.start()

    def _on_hf_tested(self, res):
        self.b_hf_test.setEnabled(True)
        ok = bool(res.get("ok"))
        msg = str(res.get("msg") or "")
        ms = int(res.get("ms") or 0)
        if ok:
            tail = " · %d ms" % ms if ms else ""
            self._refresh_hf_label("✅ %s%s" % (T(msg), tail), ok=True)
        else:
            self._refresh_hf_label("❌ %s" % T(msg), ok=False)

    # ------------------------------------------------------------ 保存
    def _pick_tools_dir(self):
        d = QFileDialog.getExistingDirectory(
            self, "选择工具目录", self.ed_tools.text().strip() or "")
        if d:
            self.ed_tools.setText(d)

    # 共享外挂库的 UI/保存逻辑已搬到 ComfyuiPage（Tab3「📚 共享外挂库」）

    # ---------------- 自定义主题辅助 ----------------
    def _sync_custom_visible(self):
        """只有选中「自定义」才显示底图/透明度两行，避免误导"""
        is_custom = (self.cb_theme.currentData() or "dark") == "custom"
        self.box_custom.setVisible(is_custom)

    def _refresh_bg_label(self):
        if self._bg_value and os.path.isfile(self._bg_value):
            self.lb_bg.setText(os.path.basename(self._bg_value))
        elif self._bg_value:
            self.lb_bg.setText(self._bg_value + "（文件不存在）")
        else:
            self.lb_bg.setText("（未选择，使用纯深色底）")

    def _pick_bg(self):
        """选图并复制到 %APPDATA%\\ComfyHub\\backgrounds，避免原图被移走/删除后开天窗"""
        path, _ = QFileDialog.getOpenFileName(
            self, "选择背景图片", "",
            "图片 (*.png *.jpg *.jpeg *.bmp *.webp)")
        if not path:
            return
        import shutil
        import time
        from app.paths import data_root
        dst_dir = os.path.join(data_root(), "backgrounds")
        try:
            os.makedirs(dst_dir, exist_ok=True)
            ext = os.path.splitext(path)[1].lower() or ".png"
            dst = os.path.join(dst_dir, "bg_%d%s" % (int(time.time()), ext))
            shutil.copy2(path, dst)
        except Exception as e:
            QMessageBox.warning(self, "ComfyHub", "复制图片失败：%s" % e)
            return
        self._bg_value = dst
        self._refresh_bg_label()
        # 换了新图，旧的位置/缩放作废 → 重置后直接弹调整窗让用户摆位
        self._bg_zoom, self._bg_off_x, self._bg_off_y = 1.0, 0.0, 0.0
        self._adjust_bg(first=True)

    def _adjust_bg(self, first=False):
        """弹出背景图调整窗（拖动/滚轮缩放），确认后记住位置参数。"""
        if not (self._bg_value and os.path.isfile(self._bg_value)):
            return
        from app.ui.bg_adjust import BgAdjustDialog
        dlg = BgAdjustDialog(self._bg_value, self._bg_zoom,
                             self._bg_off_x, self._bg_off_y, self)
        if dlg.exec() == QDialog.Accepted:
            self._bg_zoom, self._bg_off_x, self._bg_off_y = dlg.values()

    def _clear_bg(self):
        self._bg_value = ""
        self._bg_zoom, self._bg_off_x, self._bg_off_y = 1.0, 0.0, 0.0
        self._refresh_bg_label()

    # ------------------------------------------------------------ 显示同步
    def _restore_insecure_warn(self):
        """清空所有实例的「不再提示明文告警」（PRD D4）；主窗不在也能自己干"""
        n = 0
        try:
            n = int(self.mainwin.restore_insecure_warn())
        except Exception:                   # noqa: BLE001 - 离屏/无主窗时自己来
            for inst in self.cfg.get("instances") or []:
                if inst.get("insecure_warn_muted"):
                    inst["insecure_warn_muted"] = False
                    n += 1
            if n:
                save_config(self.cfg)
        self.lb_restore_warn.setText(
            f"已恢复 {n} 个实例的明文告警" if n
            else "所有实例都在提示明文告警，无需恢复")

    def on_show(self):
        """每次切到本页时，把「外部可能被改过的设置」同步回控件。

        场景（2026-11-01 用户反馈）：在关闭询问框勾了「记住我的选择」→ 会把
        settings.close_behavior 直接写进配置，但本页下拉是启动时读的，不刷新就会显示旧值。
        只同步这一个字段：其他字段没有外部写入方，全量重载反而会丢掉用户未保存的编辑。
        """
        st = self.cfg.setdefault("settings", {})
        idx = self.cb_close.findData(str(st.get("close_behavior", "ask")))
        if idx >= 0 and idx != self.cb_close.currentIndex():
            self.cb_close.blockSignals(True)
            self.cb_close.setCurrentIndex(idx)
            self.cb_close.blockSignals(False)
        # 显卡监控栏（0.8.42 T02）：监控栏右键「退出监控」会外部改写此键，
        # 与 close_behavior 同类，切页回来必须跟上（否则显示旧勾）
        if hasattr(self, "ck_gpu_mon"):
            want = bool(st.get("gpu_monitor_enabled", False))
            if self.ck_gpu_mon.isChecked() != want:
                self.ck_gpu_mon.setChecked(want)
        # 远程产物统计：走 5 分钟缓存，重复切页不会反复扫盘（PRD E1）
        self._refresh_remote_stats()

    # ---------------- AI 接口测试 ----------------
    # ---------- 版本更新（2026-11-04）----------
    def _refresh_update_state(self):
        from app import updater
        st = self.cfg.get("settings") or {}
        parts = ["更新源：Gitee（主）→ GitHub（备用）",
                 "运行形态：" + ("便携版" if updater.is_portable() else "安装版")]
        ts = st.get("update_last_check")
        if ts:
            import time as _t
            parts.append("上次检查：" + _t.strftime("%m-%d %H:%M", _t.localtime(float(ts))))
        skipped = st.get("update_skipped_version")
        if skipped:
            parts.append(f"已跳过版本：{skipped}")
        # 延后提醒的到期时间（动态值单独拼，别进词表）
        try:
            from app import update_notify
            _until = update_notify.snooze_until(st)
            import time as _t2
            if _until > _t2.time():
                parts.append("提醒已延后至：" +
                             _t2.strftime("%m-%d %H:%M", _t2.localtime(_until)))
        except Exception:
            pass
        self.lb_upd_state.setText("　·　".join(parts))

    def _save_update_prefs(self, *_):
        st = self.cfg.setdefault("settings", {})
        st["update_auto_check"] = bool(self.ck_upd_auto.isChecked())
        st["update_delayed_check"] = bool(self.ck_upd_delayed.isChecked())
        save_config(self.cfg)
        self._sync_update_dependent()       # 主开关一变，从属勾选框跟着可用/禁用

    def _sync_update_dependent(self):
        """主从联动：总开关关掉后，「每小时检查」变灰（值保留，重开即恢复）"""
        cb = getattr(self, "ck_upd_delayed", None)
        if cb is None:
            return
        master = bool(self.ck_upd_auto.isChecked())
        cb.setEnabled(master)
        cb.setToolTip(
            ("启动满 1 小时后，每隔 1 小时自动查一次更新；检测到新版本就弹窗提醒。\n"
             "弹窗里可选「延后提醒」（1 小时 / 4 小时 / 1 天 / 3 天 / 1 周，到点立刻再弹）"
             "或「不再提醒」——选不再提醒只在本次运行内静音，下次启动还会提示。\n"
             "这项依赖上面的「启动时自动检查」：总开关关掉，这里也一并停用。")
            if master else
            "已随「启动时自动检查」一并停用（重新勾选上面的总开关即可恢复）")

    def _clear_skipped_version(self):
        st = self.cfg.setdefault("settings", {})
        st.pop("update_skipped_version", None)
        save_config(self.cfg)
        self.b_upd_skip.setVisible(False)
        self._refresh_update_state()
        QMessageBox.information(self, "检查更新", "已清除「跳过版本」，下次检查会重新提示。")

    def _check_updates(self):
        """转到主窗的统一检查入口（避免两套逻辑）"""
        win = self.mainwin
        if hasattr(win, "check_updates"):
            win.check_updates(manual=True)
            self._refresh_update_state()

    def _on_provider_changed(self, _idx: int = 0):
        self._apply_provider(self.cb_ai_provider.currentData() or "custom")

    def _apply_local_provider(self, pid: str, base: str, model: str):
        """本地服务就绪 → 把服务商三项填进表单（仍需用户点底部保存）

        不直接写 cfg：下载/启动只是运行时动作，静默改用户配置属于越权。
        """
        i = self.cb_ai_provider.findData(pid)
        if i >= 0:
            self.cb_ai_provider.blockSignals(True)
            self.cb_ai_provider.setCurrentIndex(i)
            self.cb_ai_provider.blockSignals(False)
        if base:
            # 端口被占时组件会自动顺延，必须按实际地址回填
            self.ed_ai_base.setText(base)
            self.ed_ai_base.setCursorPosition(0)
        if model:
            j = self.cb_ai_model.findText(model)
            if j < 0:
                self.cb_ai_model.addItem(model)
                j = self.cb_ai_model.count() - 1
            self.cb_ai_model.setCurrentIndex(j)
        if not self.ed_ai_key.text().strip():
            # 本地服务不校验 Key，但 ai_assist.enabled() 要求非空 → 填占位值
            self.ed_ai_key.setText("local")
        self.ck_ai.setChecked(True)
        self.lb_ai_prov_hint.setText(
            "已填入本地模型地址与模型名，点底部「保存设置」后生效")

    def _apply_provider(self, pid: str, init: bool = False):
        """切服务商：预设 → 自动填地址 + 候选模型（地址只读灰底）；
        自定义 → 地址可编辑、不覆盖用户已填内容。

        init=True 仅构造时用：保留存档里的模型名（可能用户手填过），空才用预设默认；
        用户主动切换则直接换成新家的默认模型（旧模型名对新服务商无意义）。
        """
        from app import ai_providers as _prov
        p = _prov.get(pid)
        custom = p["id"] == _prov.CUSTOM_ID
        # ---- 接口地址 ----
        # 只读态用「虚线边框 + 次级文字色」明确「这不是能改的」，但仍可选中复制；
        # 不写 border-radius/padding，避免与主题里的输入框规格不一致（对齐铁律）
        self.ed_ai_base.setReadOnly(not custom)
        self.ed_ai_base.setStyleSheet(
            "" if custom else
            "QLineEdit{background:#14181e;color:#8b98a8;"
            "border:1px dashed #39424f;}")
        if not custom:
            if self.ed_ai_base.text().strip() != p["base"]:
                self.ed_ai_base.setText(p["base"])
            self.ed_ai_base.setCursorPosition(0)      # 长地址回显开头，别停在尾巴
        # ---- 模型候选（blockSignals 防中途触发画像刷新）----
        old_model = self.cb_ai_model.currentText().strip()
        self.cb_ai_model.blockSignals(True)
        self.cb_ai_model.clear()
        self.cb_ai_model.addItems(p["models"])
        if init:
            keep = old_model or _prov.default_model(p["id"])
        elif custom:
            keep = old_model          # 切自定义：保留手上的模型名，别清空
        else:
            keep = _prov.default_model(p["id"])
        self.cb_ai_model.setCurrentText(keep)
        self.cb_ai_model.blockSignals(False)
        # ---- 提示语（动态文本必须显式 T()，否则英文界面残留中文）----
        self.lb_ai_prov_hint.setText(T(p.get("hint", "")))
        self._refresh_ai_profile(self.cb_ai_model.currentText())

    def _refresh_ai_profile(self, model_text: str = ""):
        """按模型名/域名识别画像，给用户一句人话说明这套参数会怎么生效"""
        try:
            from app import ai_models
            prof = ai_models.detect((model_text or "").strip(),
                                    self.ed_ai_base.text().strip())
            think = str(self.cb_ai_think.currentData() or "off")
            eff_max = ai_models.max_tokens_for(prof, think, self.sp_ai_max.value())
            self.lb_ai_profile.setText(
                "模型画像：" + ai_models.describe(prof) +
                f"　·　当前生效：思考={think}，输出上限={eff_max}")
        except Exception:
            self.lb_ai_profile.setText("")

    def _test_ai(self):
        """测连通 + 拉模型清单 + 把选中模型绑定到下拉（2026-11-01）"""
        base = self.ed_ai_base.text().strip()
        key = self.ed_ai_key.text().strip()
        if not base:
            # 预设模式地址是自动填的，这里为空 = 选了「自定义」却没填
            QMessageBox.warning(self, "ComfyHub",
                                "请先填写接口地址（选一个服务商，或选「自定义」后手填）。")
            self.ed_ai_base.setFocus()
            return
        if not key:
            QMessageBox.warning(self, "ComfyHub", "请先填写 API Key。")
            self.ed_ai_key.setFocus()
            return
        if getattr(self, "_ai_worker", None) and self._ai_worker.isRunning():
            return
        self.b_ai_test.setEnabled(False)
        self.lb_ai_state.setStyleSheet("color:#888;")
        self.lb_ai_state.setText("正在连接…")
        self._ai_worker = _AiTestWorker(base, key,
                                        self.cb_ai_model.currentText().strip(), self)
        self._ai_worker.sig_done.connect(self._on_ai_tested)
        self._ai_worker.start()

    def _on_ai_tested(self, res):
        self.b_ai_test.setEnabled(True)
        models = res.get("models") or []
        if models:
            self.cb_ai_model.blockSignals(True)
            self.cb_ai_model.clear()
            self.cb_ai_model.addItems(models)
            pick = res.get("model") or models[0]
            self.cb_ai_model.setCurrentText(pick)
            self.cb_ai_model.blockSignals(False)
        if res.get("ok"):
            self.lb_ai_state.setStyleSheet("color:#4cd47c;")
            self.lb_ai_state.setText(
                "%s　当前模型：%s　回复：%s" % (res.get("msg", ""),
                                            res.get("model", ""),
                                            res.get("reply", "") or "（空）"))
        else:
            # 2026-11-16 用户反馈：长串报错塞在表单下面的说明行里，和页面文案
            # 混在一起，容易被当成提示文字忽略。改成浮层提示条，状态行只留一句短的。
            self.lb_ai_state.setStyleSheet(
                "color:%s;" % theme.fg("#e8635a"))
            self.lb_ai_state.setText(T("连接失败（详情见提示）"))
            show_toast(self.window(), res.get("msg") or T("连接失败"),
                       level="error")

    def _open_mcp_dialog(self):
        """方案 B：外部 Agent 接入配置片段（2026-11-03）"""
        from PySide6.QtWidgets import (QDialog, QPlainTextEdit, QGroupBox,
                                       QApplication)
        try:
            a, b, port = _mcp_snippets()
            remote, base, _port, inst = _mcp_state()
        except Exception as e:
            QMessageBox.warning(self, "生成配置失败", f"{type(e).__name__}: {e}")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("外部 Agent 接入（MCP）")
        v = QVBoxLayout(dlg)
        lb1 = QLabel(
            "方式一：ComfyHub 自带 MCP 服务（推荐，零依赖）——\n"
            "把下面片段加进 AI 客户端的 mcp.json。当前实例：")
        if remote:
            # 动态值单独一行，不拼进整句（i18n 铁律：整句分支不拼接）
            lb1b = QLabel("%s（%s）" % (inst.get("name") or "远程实例", base))
        else:
            lb1b = QLabel("本机实例，端口 %d" % port)
        lb1b.setStyleSheet("color:#7ec7ff;")
        lb1.setWordWrap(True)
        v.addWidget(lb1)
        v.addWidget(lb1b)
        ed1 = QPlainTextEdit(a)
        ed1.setReadOnly(True)
        ed1.setFixedHeight(96)
        v.addWidget(ed1)
        b1 = QPushButton("复制方式一")
        b1.clicked.connect(lambda: (QApplication.clipboard().setText(a),
                                    b1.setText("已复制")))
        v.addWidget(b1)
        if remote:
            lb2 = QLabel(
                "方式二：comfyui-mcp（需 node ≥18，npx 首次运行自动下载）——\n"
                "已按远程地址生成，直接加入 mcp.json：")
            lb2.setWordWrap(True)
            v.addWidget(lb2)
            ed2 = QPlainTextEdit(b)
            ed2.setReadOnly(True)
            ed2.setFixedHeight(120)
            v.addWidget(ed2)
            b2 = QPushButton("复制方式二")
            b2.clicked.connect(lambda: (QApplication.clipboard().setText(b),
                                        b2.setText("已复制")))
            v.addWidget(b2)
            # 远程模式三条硬约束：填错 CODE_PATH / 期望启停 / SSH 隧道的假本地
            warn = QLabel(
                "远程模式注意：\n"
                "① 不要填 COMFYUI_CODE_PATH——远程没有本地代码目录，填了它会去扫本机空路径；\n"
                "② 生成、队列、工作流、Manager 装节点可用；装 ComfyUI 本体 / comfy-cli / "
                "读日志 / 删模型文件 会明确报错；\n"
                "③ 若走 SSH 隧道（127.0.0.1 转发），在 env 里加 "
                "\"COMFYUI_MCP_FORCE_REMOTE\": \"1\"，否则它当成本机安装。")
            warn.setWordWrap(True)
            warn.setStyleSheet("color:#f0a04b;")
            v.addWidget(warn)
        else:
            lb2 = QLabel(
                "方式二：comfyui-mcp（需已装 node 与 comfyui-mcp 包）——\n"
                "把路径改成实际安装位置后加入 mcp.json：")
            lb2.setWordWrap(True)
            v.addWidget(lb2)
            ed2 = QPlainTextEdit(b)
            ed2.setReadOnly(True)
            ed2.setFixedHeight(120)
            v.addWidget(ed2)
            b2 = QPushButton("复制方式二")
            b2.clicked.connect(lambda: (QApplication.clipboard().setText(b),
                                        b2.setText("已复制")))
            v.addWidget(b2)
        tip = QLabel("两种方式二选一即可。配置写好后到 AI 客户端里重新加载/信任连接器才生效。")
        tip.setWordWrap(True)
        tip.setStyleSheet("color:#888;")
        v.addWidget(tip)
        dlg.resize(600, 520 if remote else 420)
        dlg.exec()

    # 保存前改动确认用的字段名（2026-11-06）
    _SAVE_LABELS = {
        "mirror": "PyPI 镜像", "gh_proxy": "GitHub 代理", "git_proxy": "Git Clone 代理",
        "hf_endpoint": "模型镜像端点",
        "tools_dir": "共享工具目录", "close_behavior": "关闭按钮行为",
        "gpu_monitor_enabled": "显卡监控栏",
        # 模型库选装组件包常显（2026-12-03 客户反馈）
        "show_comp_packs": "模型库选装组件包",
        "ai_enabled": "AI 接入", "ai_provider": "AI 服务商",
        "ai_base_url": "接口地址", "ai_api_key": "API Key",
        "ai_model": "模型名", "ai_think": "思考强度", "ai_max_tokens": "最大输出",
        "ai_ctx_msgs": "上下文条数", "ai_compress": "上下文压缩", "ai_persona": "助手设定",
        "ai_direct": "AI 直连", "theme": "主题", "bg_image": "背景图",
        "local_llm_model": "本地模型",
        "bg_opacity": "面板不透明度", "bg_blur": "背景模糊", "lang": "界面语言",
        "bg_zoom": "背景缩放", "bg_off_x": "背景横向位置", "bg_off_y": "背景纵向位置",
        # 远程产物清理（0.8.40 T07）
        "remote_cleanup_enabled": "自动清理远程产物",
        "remote_cleanup_policy": "远程清理策略",
        "remote_cleanup_days": "远程产物保留天数",
        "remote_cleanup_max_gb": "远程产物上限(GB)",
    }

    def _save(self):
        from app.ui.changes_dialog import diff_changes, confirm_changes
        from app import mirror as _mirror
        # 模型镜像端点校验：留空 = 用默认；填了就必须是合法地址
        _hf_ok, _hf_norm, _hf_err = _mirror.validate(self.ed_hf.text())
        if not _hf_ok:
            QMessageBox.warning(self, "ComfyHub", _hf_err)
            self.ed_hf.setFocus()
            return
        # 等于默认就不落盘：否则"本来就是默认"会被记成一次改动，
        # 下次打开设置总弹出"模型镜像端点：空 → hf-mirror.com"的确认框
        new_hf = "" if _hf_norm == _mirror.DEFAULT_ENDPOINT else _hf_norm
        # 工具目录校验：非空必须是绝对路径（防手滑相对路径落到诡异位置）
        new_tools = self.ed_tools.text().strip().rstrip("\\/")
        if new_tools and not os.path.isabs(new_tools):
            QMessageBox.warning(self, "ComfyHub",
                                "工具目录必须是绝对路径（如 F:\\ComfyHub_tools），"
                                "或留空使用默认。")
            return
        old_tools = str(self.cfg["settings"].get("tools_dir", "")).strip()
        st = self.cfg["settings"]
        old = dict(st)
        from app import ai_providers as _prov
        # 老配置没有 ai_provider 键：按地址反查补一个再比对，否则「什么都没改」
        # 也会被判成「AI 服务商：空 → deepseek」而弹确认框打扰用户
        if "ai_provider" not in old:
            old["ai_provider"] = _prov.match(old.get("ai_base_url", ""))
        # 先收集到 pending，确认后才真正写入 st —— 取消则一个字节都不动
        pending = self._collect_settings(hf_endpoint=new_hf, tools_dir=new_tools)
        # 2026-11-22：diff 的基线 = 老配置 + 控件初始状态（老配置缺键/空值时才用基线）。
        # 首次安装的 config.json 里没有这些键，直接拿它比会凭空冒出十几条"改动"
        # （客户反馈：点一次保存弹「本次将保存 14 处修改」）。
        _base = dict(old)
        for _k, _v in (getattr(self, "_baseline", None) or {}).items():
            if _k in _base and _base[_k] not in ("", None):
                continue                       # 老配置有真值 → 它就是基线
            if _v in ("", None, 0, False):
                # 基线也拿不到值（本地模型列表 / AI 候选是异步填的）→ 用当前值兜底，
                # 否则会冒出「本地模型：(空) → qwen3-vl-2b」这种必然出现的假差异
                _base[_k] = pending.get(_k, _v)
            else:
                _base[_k] = _v
        changes = diff_changes(_base, pending, self._SAVE_LABELS,
                               secret_keys=("ai_api_key",),
                               long_keys=("ai_persona",))
        if not changes:
            self.lb_saved.setText("没有改动，无需保存")
            return
        # 用户要求（2026-11-06）：保存前列出改了什么，防手滑改错配置后无感落盘
        if not confirm_changes(self, "系统设置", changes, "保存设置"):
            self.lb_saved.setText("已取消，未保存任何修改")
            return
        st.update(pending)
        old_lang = str(old.get("lang", "zh"))
        save_config(self.cfg)
        # 立即生效（2026-11-16）：下载/搜索从这一刻起走新端点，不必重启
        _mirror.set_endpoint(new_hf)
        self._refresh_hf_label()
        self.sig_saved.emit()       # 主窗接到后重设 QSS + 背景层
        # 立即生效（2026-12-03）：勾完不用重启就能看到顶部组件包出现/消失。
        # 只改模型库标题行按钮的勾选态 —— 它的 toggled → _on_comp_toggled
        # 那条路径本身不落盘（持久值已经由上面的 st.update 写好了），语义正好。
        try:
            self.mainwin.models_page.b_comp.setChecked(
                bool(st.get("show_comp_packs")))
        except Exception:          # 老主窗/测试替身没有 models_page 时静默
            pass
        try:                        # 底栏给个即时反馈，省掉一次弹窗打扰
            import datetime as _dt
            self.lb_saved.setText(f"已保存 · {_dt.datetime.now():%H:%M:%S}")
        except Exception:
            pass
        # 变更提示：旧目录原样保留（不自动搬迁 GB 级工具链）
        if new_tools != old_tools and old_tools and os.path.isdir(old_tools):
            QMessageBox.information(
                self, "ComfyHub",
                f"设置已保存。\n\n注意：旧工具目录保留在：\n{old_tools}\n\n"
                "新路径于下次装机/修复生效；确认无误后可手动删除旧目录。")
            return
        if st.get("lang", "zh") != old_lang:
            # 2026-11-02：改为**即时生效**。运行时翻译引擎（词表 + 控件树扫描）
            # 本来就支持双向切换（见 app/i18n.py 的 _EN_REV），原来却让人重启一次，
            # 用户会以为"切了没反应"。保存后立刻扫一遍整窗，顺带清掉旧语言的残留。
            from app import i18n as _i18n
            win = self.window()
            n = _i18n.apply_language(win, st["lang"])
            QMessageBox.information(
                self, "ComfyHub",
                f"设置已保存。\n\n界面语言已切换（替换 {n} 处文案）。\n"
                "少数动态文案（表格行、运行日志）切换页面后会对齐。")
