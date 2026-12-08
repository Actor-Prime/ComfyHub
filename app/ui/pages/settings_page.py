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
    QProgressDialog, QApplication,
)

from app.config import save_config, APP_VERSION
from app.ui import theme
from app.bootstrap import PYPI_MIRRORS
from app.i18n import T
from app.ui.ai_profile_list import AiProfileList
from app.ui.toast import show_toast
from app.ui.dirty_watch import DirtyWatcher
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
        # ---- 未保存拦截（2026-12 客户反馈：改了设置没点保存就关窗，改动没了）----
        # 保留手动保存，只补「脏提示 + 离开时拦截」。底栏 lb_saved 复用成脏提示位：
        # 有未保存项 → 「● N 项修改未保存」；保存成功 → 「已保存 · HH:MM:SS」。
        self._dirty_state = False       # 上一次算出来的脏/不脏（用来判断要不要改底栏）
        self._dirty_text = ""           # 上一次写进去的脏提示原文（避免覆盖「已保存」）
        self._err_widgets = []          # 保存失败被标红的控件（下次改动时清掉红框）
        self._dirty_watch = DirtyWatcher(self, self._refresh_dirty)

    def _apply_autostart(self) -> bool:
        """按复选框状态写/删注册表启动项；返回是否真的改动过

        失败时把复选框拨回真实状态 —— 不能界面上打着勾、注册表里其实没有，
        用户会以为下次开机会自己起来。
        """
        from app import autostart as _as
        want = self.ck_autostart.isChecked()
        if want == _as.is_enabled():
            return False
        ok, err = _as.enable() if want else _as.disable()
        if not ok:
            QMessageBox.warning(self, "ComfyHub",
                                "设置开机自启失败：\n%s" % (err or "未知错误"))
            self.ck_autostart.setChecked(_as.is_enabled())
            return False
        return True

    def _collect_settings(self, hf_endpoint: str | None = None,
                          tools_dir: str | None = None) -> dict:
        """把控件当前状态收集成 settings 字典。

        保存（_save）和初始基线（__init__ 里的 self._baseline）共用这一份收集逻辑 ——
        基线就是「用户什么都没动时各控件的值」，用来判断哪些差异是真的。
        """
        from app import ai_profiles as _aip
        from app import mirror as _mirror
        if hf_endpoint is None:
            _n = _mirror.normalize(self.ed_hf.text()) or _mirror.DEFAULT_ENDPOINT
            hf_endpoint = "" if _n == _mirror.DEFAULT_ENDPOINT else _n
        if tools_dir is None:
            tools_dir = self.ed_tools.text().strip().rstrip("\\/")
        out = {
            "mirror": self.cb_mirror.currentText(),
            "gh_proxy": self.ed_ghproxy.text().strip(),
            "git_proxy": self.ed_gitproxy.text().strip(),
            "hf_endpoint": hf_endpoint,
            "tools_dir": tools_dir,
            "close_behavior": self.cb_close.currentData() or "ask",
            # 显卡监控栏（0.8.42 T02）；gpu_monitor_screen 是运行期键不收集
            # （UI 不编辑，st.update(pending) 不会覆盖它，先例 remote_output_dir）
            "gpu_monitor_enabled": bool(self.ck_gpu_mon.isChecked()),
            "ai_enabled": self.ck_ai.isChecked(),
            # AI 模型配置库（0.8.47）：列表 + 当前生效那条，扁平键在末尾统一回填
            "ai_profiles": [dict(p) for p in getattr(self, "_profs", [])],
            "ai_active": str(getattr(self, "_ai_active", "") or ""),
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
        # 当前生效那条 → 扁平键（ai_assist / ai_agent / ai_models 只读这些键，
        # 所以切换模型不需要下游配合；这是整个配置库与旧代码的唯一接缝）
        _aip.apply_active(out, str(getattr(self, "_ai_active", "") or ""))
        return out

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
        # 2026-12 未保存拦截：用户亲手改这个下拉 = 撤销「记住我的选择」的固化，
        # 退出时恢复未保存检查（否则「记住 → 不弹」会一直赖着，改回来也没用）。
        # 标记不进 _collect_settings，不会在保存确认框里多出一条。
        self.cb_close.currentIndexChanged.connect(self._on_close_behavior_changed)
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

        # 「模型库顶部常显选装组件包」开关 0.8.47 已删（客户：用户需要会自己下，
        # 没必要搞这些）；同版本又把组件包功能整体删除，这里不再有任何相关项。
        root.addWidget(g2)

        # ---- 启动（2026-12-08）：开机自启，默认关闭 ----
        # 状态直接读注册表，不落 cfg：这是系统状态不是配置项。
        # 所以它不进 _collect_settings，保存时单独应用（见 _apply_autostart）。
        from app import autostart as _as
        g_start = QGroupBox("启动")
        f_start = QFormLayout(g_start)
        self.ck_autostart = QCheckBox("开机时自动启动 ComfyHub")
        self.ck_autostart.setChecked(_as.is_enabled())
        _as_ok = _as.is_supported()
        self.ck_autostart.setEnabled(_as_ok)
        f_start.addRow("", self.ck_autostart)
        tip_start = QLabel(
            "开机后只驻留托盘，不弹窗口；点托盘图标再打开。"
            "移动程序目录后会自动更正路径。" if _as_ok
            else "开发模式下不写入系统启动项（打包版可用）")
        tip_start.setWordWrap(True)
        tip_start.setStyleSheet("color:#888;")
        f_start.addRow("", tip_start)
        root.addWidget(g_start)

        # ---- 自定义主题的显隐与初值 ----
        self._refresh_bg_label()
        self.cb_theme.currentIndexChanged.connect(self._sync_custom_visible)
        self._sync_custom_visible()

        # ---- AI 接入（可选）：确定性查不到的疑难条目才调用 ----
        # 0.8.47 客户需求：把「一套扁平配置」改成「保存过的模型列表 + 添加模型」
        # （截图给的形态）。底层不动：切换时把生效那条回填到 ai_base_url 等
        # 扁平键，ai_assist / ai_agent 一行不用改。
        g_ai = QGroupBox("AI 接入（可选）")
        f_ai = QFormLayout(g_ai)
        self.ck_ai = QCheckBox("启用 AI 接入（仅确定性查不到时调用）")
        self.ck_ai.setChecked(bool(st.get("ai_enabled", False)))
        f_ai.addRow("", self.ck_ai)

        from app import ai_profiles as _aip
        # 老配置（只有扁平键）在这里自动迁移成列表里的第一条；不落盘，
        # 等用户点保存才写，避免「只是打开设置页」就改了他的配置
        self._profs, self._ai_active, _migrated = _aip.ensure(st)
        if _migrated:
            st["ai_profiles"] = [dict(p) for p in self._profs]
            st["ai_active"] = self._ai_active

        lb_ai_list = QLabel("已保存的模型")
        lb_ai_list.setStyleSheet("color:#7f8894; font-size:11px;")
        f_ai.addRow("", lb_ai_list)

        self.plist = AiProfileList()
        self.plist.set_data(self._profs, self._ai_active)
        self.plist.sig_active.connect(self._ai_switch)
        self.plist.sig_edit.connect(self._ai_edit)
        self.plist.sig_delete.connect(self._ai_delete)
        f_ai.addRow("", self.plist)

        self.b_ai_add = QPushButton("+ 添加模型")
        self.b_ai_add.clicked.connect(self._ai_add)
        row_add = QHBoxLayout()
        row_add.setContentsMargins(0, 0, 0, 0)
        row_add.addWidget(self.b_ai_add)
        row_add.addStretch(1)
        f_ai.addRow("", row_add)

        # ---- 以下仍是「整机共用」的项（不属于某个模型）----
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
        # 稳定锚点（2026-12-05）：这 8 行是给模型的中文指令，i18n 巡检要按
        # objectName 整控件跳过，没有锚点只能靠文案猜
        self.ed_ai_persona.setObjectName("AiPersona")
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

        # ---- 字段宽度：不再单独钉宽（第 3 版）----
        # 上一版把 7 个控件钉成 420、助手设定钉成 720，结果是「字段 420 / 文本框 720 /
        # 下方说明拉满」三种右边缘，用户看了仍觉得没对齐。现在整页统一 900 单列、
        # 所有控件 fill，右边缘由分组框决定，天然对齐。
        self._refresh_ai_profile()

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
        # 清单异步更新 → 基线跟着走（否则假报「本地模型」未保存）
        self.card_local.sig_catalog.connect(self._resync_local_baseline)
        root.addWidget(self.card_local)

        # 保存按钮不再放在滚动内容里（2026-11-06 用户要求）：
        # 页面很长，滚到中间就看不到按钮了；改为页面底部常驻栏（见 _build 末尾）
        root.addSpacing(4)
        # ---- 运行环境（0.8.59）----
        # 客户诉求两条：①「我装的到底是哪个 Python、哪个 torch」看不到；
        # ②高级用户想换解释器，只能重跑一遍安装向导。
        # 所以这里只做「只读展示 + 指定解释器」。
        # 明确不做「一键切换 Python 版本」：换版本等于重建整个环境
        # （依赖全重装 + 每个版本各跑一遍全量回归），成本远超收益。
        g_env = QGroupBox(T("运行环境"))
        v_env = QVBoxLayout(g_env)
        self.lb_env_py = QLabel("")
        self.lb_env_torch = QLabel("")
        self.lb_env_note = QLabel("")
        for _lb in (self.lb_env_py, self.lb_env_torch, self.lb_env_note):
            _lb.setStyleSheet("color:#9aa4b2;")
            _lb.setWordWrap(True)
            _lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
            v_env.addWidget(_lb)
        row_env = QHBoxLayout()
        self.b_py_pick = QPushButton(T("指定解释器…"))
        self.b_py_pick.setToolTip(
            T("指定一个已有的 python.exe，新建实例和修复环境都会优先用它；"
              "留空则用 ComfyHub 共享便携 Python"))
        self.b_py_pick.clicked.connect(self._pick_python_exe)
        self.b_py_clear = QPushButton(T("清除指定"))
        self.b_py_clear.setToolTip(T("恢复成使用 ComfyHub 共享便携 Python"))
        self.b_py_clear.clicked.connect(self._clear_python_exe)
        self.b_py_refresh = QPushButton(T("刷新"))
        self.b_py_refresh.clicked.connect(self._refresh_env_info)
        row_env.addWidget(self.b_py_pick)
        row_env.addWidget(self.b_py_clear)
        row_env.addWidget(self.b_py_refresh)
        row_env.addStretch(1)
        v_env.addLayout(row_env)
        root.addWidget(g_env)
        self._refresh_env_info()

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
        # ---- 完整性自检（2026-12-06）----
        # 客户不该拿 certutil 去比对我们发的 hash 文件：软件自己核对签名与结构，
        # 客户只负责看结论。
        self.b_selfcheck = QPushButton(T("完整性自检"))
        self.b_selfcheck.setToolTip(
            T("核对程序签名与目录结构，确认没有被替换或装坏；出问题时把结果截图发回"))
        self.b_selfcheck.clicked.connect(self._run_selfcheck)
        row_fb.addWidget(self.b_selfcheck)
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
    def _run_selfcheck(self):
        """完整性自检（2026-12-06）

        取代「发 SHA256 附件让客户自己 certutil 比对」：软件自己核对签名指纹与
        onedir 结构，客户只看结论。计算 exe 指纹要读 44MB（0.1~0.3 秒），
        期间把按钮置灰并改文案，避免连点又不知道在干嘛。
        """
        from app import selfcheck
        from app.i18n import T
        self.b_selfcheck.setEnabled(False)
        old = self.b_selfcheck.text()
        self.b_selfcheck.setText(T("正在自检…"))
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            r = selfcheck.report(with_hash=True)
        finally:
            QApplication.restoreOverrideCursor()
            self.b_selfcheck.setText(old)
            self.b_selfcheck.setEnabled(True)

        head = (T("✅ 自检通过：程序完整，签名与本体一致。")
                if r.get("ok") else
                T("⚠ 自检未通过：请把下面这段截图发给开发者。"))
        if r.get("skipped"):
            head = T("ℹ 源码运行（开发态），已跳过签名与指纹自检。")
        lines = [head, ""]
        for c in r.get("checks") or []:
            mark = "✔" if c.get("ok") else "✘"
            # 指纹单独缩一行展示，太长不折行看不清
            if c.get("name") == T("程序指纹（SHA256）"):
                lines.append(f"{mark} {c['name']}：")
                lines.append("   " + c["detail"])
            else:
                detail = (": " + c["detail"]) if c.get("detail") else ""
                lines.append(f"{mark} {c['name']}{detail}")
        lines.append("")
        lines.append(T("本机无需自行比对任何 hash 文件；有问题把这段发回即可。"))
        QMessageBox.information(self, T("完整性自检"), "\n".join(lines))

    def _export_logs(self):
        """导出日志包（2026-12-07 统一到 app/ui/log_export.py）

        原来这里自己维护一份打包线程，向导和修复窗口又要各写一遍。抽出去后
        「任何失败现场都能一键导出」，行为只有一份，改一处全局生效。
        """
        from app.ui import log_export
        log_export.export_logs(
            self,
            incident={"where": "设置 · 关于 · 手动导出",
                      "summary": "用户主动导出（非失败现场）"},
            ctx=log_export.context_of(self, cfg=getattr(self, "cfg", None)))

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
            self._touch_dirty()        # 缩放/位置只在内存里，不招呼一声判不出脏

    def _clear_bg(self):
        self._bg_value = ""
        self._bg_zoom, self._bg_off_x, self._bg_off_y = 1.0, 0.0, 0.0
        self._refresh_bg_label()
        self._touch_dirty()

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

    def _on_close_behavior_changed(self, *_a):
        """用户亲手改「关闭主窗口时」下拉 → 撤掉「记住我的选择」的固化

        规格（2026-12）：勾过「记住」之后退出跳过未保存检查；用户后来又手动改过
        这个下拉，就必须把检查恢复回来，否则「不再提醒」永远生效、改也没用。
        close_remembered 不进 _collect_settings → 与保存确认框的 diff 无交集，
        不会凭空多出一条「未保存项」。
        """
        st = self.cfg.setdefault("settings", {})
        if st.get("close_remembered"):
            st["close_remembered"] = False
            save_config(self.cfg)       # 内部标记，立即落盘；不是表单字段

    def retranslate(self):
        """语言切换后重算「拼接 + 带动态值」的两处文案（2026-12-06）

        本页这两条是运行时拼出来的：
          · lb_upd_state   「更新源：…　·　运行形态：…　·　上次检查：…」
          · lb_ai_profile  「模型画像：…　·　当前生效：…　·　能力：…」
        控件树扫描只能整串查词表，拼出来的串永远命中不了，所以切语言后必须
        按新语言重算一遍（内部全部走 T()/TK()）。

        ⚠️ 只做「重算显示」：不重跑检测线程、不置脏、不写盘。
        `_ai_refresh()` 会 `_touch_dirty()`，这里**不能**用它 —— 切个语言就
        弹出「有未保存修改」是 bug 不是功能。
        """
        for fn in ("_refresh_update_state", "_refresh_ai_profile",
                   "_refresh_hf_label",
                   # 运行环境三行（0.8.59）同样是拼出来的：版本号 + 后端 + 来源
                   # 说明，整串查不到词表，切语言后要按新语言重算
                   "_refresh_env_info"):
            f = getattr(self, fn, None)
            if callable(f):
                try:
                    f()          # 无参调用 = 「显示当前状态」分支，不触发测试
                except Exception:
                    pass
        # 画像行（每个配置一行的「能力：…」）是整行重建出来的，得重建才跟得上
        try:
            self.plist.set_data(self._profs, self._ai_active)
        except Exception:
            pass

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
        # 上面两个键是「外部可写」的：切页回来以配置为准（控件值已被覆盖），
        # 基线也得跟着对齐 —— 否则「记住我的选择」写盘后本页会挂着一条假的未保存项
        if isinstance(getattr(self, "_baseline", None), dict):
            self._baseline["close_behavior"] = str(st.get("close_behavior", "ask"))
            self._baseline["gpu_monitor_enabled"] = bool(
                st.get("gpu_monitor_enabled", False))
        self._refresh_dirty()

    # ---------------- AI 接口测试 ----------------
    # ---------- 版本更新（2026-11-04）----------
    def _refresh_update_state(self):
        from app import updater
        from app.i18n import T, TK
        st = self.cfg.get("settings") or {}
        # 2026-12-06：这条是「拼接 + 带动态值」的行，词表命中不了整串，
        # 逐段走 T()/TK() 才能翻；语言一变由 retranslate() 重算（见文件末尾）。
        parts = [T("更新源：Gitee（主）→ GitHub（备用）"),
                 (TK("upd.mode") or "运行形态：{v}").format(
                     v=T("便携版") if updater.is_portable() else T("安装版"))]
        ts = st.get("update_last_check")
        if ts:
            import time as _t
            parts.append((TK("upd.last") or "上次检查：{v}").format(
                v=_t.strftime("%m-%d %H:%M", _t.localtime(float(ts)))))
        skipped = st.get("update_skipped_version")
        if skipped:
            parts.append((TK("upd.skip") or "已跳过版本：{v}").format(v=skipped))
        # 延后提醒的到期时间（动态值单独拼，别进词表）
        try:
            from app import update_notify
            _until = update_notify.snooze_until(st)
            import time as _t2
            if _until > _t2.time():
                parts.append((TK("upd.snooze") or "提醒已延后至：{v}").format(
                    v=_t2.strftime("%m-%d %H:%M", _t2.localtime(_until))))
        except Exception:
            pass
        self.lb_upd_state.setText("　·　".join(parts))

    # ---------- 运行环境（0.8.59）----------
    def _shared_python_exe(self) -> str:
        """ComfyHub 共享便携 Python 的路径（没装过就返回空串）"""
        try:
            from app import bootstrap
            p = os.path.join(bootstrap.tools_root(), "python", "python.exe")
        except Exception:                        # noqa: BLE001
            return ""
        return p if os.path.isfile(p) else ""

    def _env_python_exe(self) -> str:
        """当前实际会用的解释器：指定优先，其次共享便携版（指定失效则回落）"""
        py = str((self.cfg.get("settings") or {}).get("python_exe") or "").strip()
        if py and os.path.isfile(py):
            return py
        return self._shared_python_exe()

    def _refresh_env_info(self):
        """刷新三行只读文案（读文件，不 import torch，毫秒级）"""
        from app import env_probe
        st = self.cfg.get("settings") or {}
        want = str(st.get("python_exe") or "").strip()
        py = self._env_python_exe()
        if want and not os.path.isfile(want):
            self.lb_env_note.setText(
                T("⚠ 指定的解释器不存在：{p}（已临时回落到共享便携 Python）").format(p=want))
        elif want:
            self.lb_env_note.setText(
                T("✔ 正在使用你指定的解释器（不是 ComfyHub 安装的，卸载 ComfyHub 不会删它）"))
        else:
            self.lb_env_note.setText(
                T("未指定解释器 → 用 ComfyHub 共享便携 Python（所有实例共用，装一次全用）"))
        if not py:
            self.lb_env_py.setText(T("Python：未安装（首次安装时会自动下载便携版）"))
            self.lb_env_torch.setText(T("PyTorch：—"))
            return
        ver = env_probe.python_version(py) or T("版本未知")
        self.lb_env_py.setText(f"Python：{ver}\n{py}")
        meta = env_probe.torch_meta(py)
        if not meta.get("found"):
            self.lb_env_torch.setText(T("PyTorch：未安装（新建实例时会装）"))
            return
        b = meta.get("backend") or env_probe.CPU
        if b == env_probe.ROCM:
            tail = f"ROCm {meta.get('hip')}"
        elif b == env_probe.CUDA:
            tail = f"CUDA {meta.get('cuda')}"
        else:
            tail = T("CPU 版（没有 GPU 加速）")
        self.lb_env_torch.setText(f"PyTorch：{meta.get('version')} · {tail}")

    def _pick_python_exe(self):
        """选一个已有 python.exe 存进配置；不做版本切换（那要重建整个环境）"""
        cur = self._env_python_exe()
        start = os.path.dirname(cur) if cur else os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(
            self, T("选择 Python 解释器"), start,
            "python.exe (*.exe);;所有文件 (*.*)")
        if not path:
            return
        if os.path.basename(path).lower() != "python.exe":
            QMessageBox.warning(self, "ComfyHub",
                                T("请选择 python.exe 文件（如 …\\python\\python.exe）。"))
            return
        # 选一个裸 Python（没装 torch）也能指定，但必须先说清后果：
        # 新建实例会把依赖装进它，若它是系统 Python 或别的软件在用的，会互相影响
        from app import env_probe
        if not env_probe.torch_meta(path).get("found"):
            r = QMessageBox.question(
                self, "ComfyHub",
                T("这个解释器里没有装 PyTorch。\n\n"
                  "继续指定的话，新建实例时会把依赖装进它；"
                  "如果它是系统 Python 或别的软件正在用的，可能影响那些程序。\n\n"
                  "仍然使用它吗？"),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r != QMessageBox.Yes:
                return
        st = self.cfg.setdefault("settings", {})
        st["python_exe"] = path
        save_config(self.cfg)
        self._refresh_env_info()
        show_toast(self.window(), T("已指定解释器"), "ok")

    def _clear_python_exe(self):
        st = self.cfg.setdefault("settings", {})
        if not str(st.get("python_exe") or "").strip():
            self._refresh_env_info()
            return
        st["python_exe"] = ""
        save_config(self.cfg)
        self._refresh_env_info()
        show_toast(self.window(), T("已恢复用共享便携 Python"), "ok")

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

    # ------------------------------------------------------------ AI 模型列表
    @staticmethod
    def _ai_name_of(st: dict) -> str:
        """生效配置 id → 模型名（仅用于改动清单展示）"""
        pid = str((st or {}).get("ai_active") or "")
        for p in ((st or {}).get("ai_profiles") or []):
            if isinstance(p, dict) and str(p.get("id")) == pid:
                return str(p.get("name") or p.get("model") or pid)
        return pid or "（空）"

    def _ai_find(self, pid: str) -> dict:
        for p in getattr(self, "_profs", []):
            if str(p.get("id") or "") == str(pid or ""):
                return p
        return {}

    def _ai_refresh(self):
        self.plist.set_data(self._profs, self._ai_active)
        self._refresh_ai_profile()
        # 模型列表只在内存里变（不点保存就丢）→ 手动招呼脏检查
        self._touch_dirty()

    def _ai_upsert(self, prof: dict) -> dict:
        """就地更新内存里的列表（不写盘，等点保存）"""
        from app import ai_profiles as _aip
        box = {"ai_profiles": [dict(p) for p in self._profs],
               "ai_active": self._ai_active}
        n = _aip.upsert(box, prof)
        self._profs = box["ai_profiles"]
        self._ai_active = str(box.get("ai_active") or n["id"])
        return n

    def _ai_switch(self, pid: str):
        """点列表某行 → 切换为当前生效（客户要的就是「换 Key 不用重填」）"""
        if not pid or pid == self._ai_active:
            return
        prof = self._ai_find(pid)
        if not prof:
            return
        self._ai_active = pid
        self.ck_ai.setChecked(True)
        self._ai_refresh()
        self.lb_ai_state.setStyleSheet("color:#4cd47c;")
        self.lb_ai_state.setText(
            "已切换到「%s」，点底部「保存设置」后生效"
            % (prof.get("name") or prof.get("model") or ""))

    def _ai_add(self):
        from app.ui.ai_model_dialog import AiModelDialog
        dlg = AiModelDialog(self, {},
                            direct=bool(self.ck_ai_direct.isChecked()))
        if not dlg.exec() or not dlg.profile:
            return
        n = self._ai_upsert(dlg.profile)
        self._ai_active = n["id"]          # 新加的直接生效，符合直觉
        self.ck_ai.setChecked(True)
        self._ai_refresh()
        self.lb_ai_state.setStyleSheet("color:#4cd47c;")
        self.lb_ai_state.setText("已添加「%s」并设为当前，点底部保存后生效"
                                 % (n.get("name") or n.get("model") or ""))

    def _ai_edit(self, pid: str):
        from app.ui.ai_model_dialog import AiModelDialog
        prof = self._ai_find(pid)
        if not prof:
            return
        dlg = AiModelDialog(self, prof,
                            direct=bool(self.ck_ai_direct.isChecked()))
        if not dlg.exec() or not dlg.profile:
            return
        dlg.profile["id"] = prof["id"]     # 编辑不改身份，否则「使用中」会丢
        n = self._ai_upsert(dlg.profile)
        self._ai_refresh()
        self.lb_ai_state.setStyleSheet("color:#4cd47c;")
        self.lb_ai_state.setText("已更新「%s」，点底部保存后生效"
                                 % (n.get("name") or n.get("model") or ""))

    def _ai_delete(self, pid: str):
        from app import ai_profiles as _aip
        prof = self._ai_find(pid)
        if not prof:
            return
        if len(self._profs) <= 1:
            QMessageBox.information(self, "ComfyHub", "至少要保留一个模型配置")
            return
        r = QMessageBox.question(
            self, "删除模型配置",
            "确定删除「%s」？\n只删这条配置，不会动服务商那边的 Key。"
            % (prof.get("name") or prof.get("model") or ""),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        box = {"ai_profiles": [dict(p) for p in self._profs],
               "ai_active": self._ai_active}
        ok, msg = _aip.remove(box, pid)
        if not ok:
            QMessageBox.information(self, "ComfyHub", msg)
            return
        was_active = str(self._ai_active) == str(pid)
        self._profs = box["ai_profiles"]
        self._ai_active = str(box.get("ai_active") or "")
        self._ai_refresh()
        if was_active:
            cur = self._ai_find(self._ai_active)
            self.lb_ai_state.setStyleSheet("color:#e8a33d;")
            self.lb_ai_state.setText(
                "已删除当前使用的配置，自动切到「%s」"
                % (cur.get("name") or cur.get("model") or ""))

    def _apply_local_provider(self, pid: str, base: str, model: str):
        """本地服务就绪 → 写成一条模型配置并设为当前（仍需点底部保存）

        不直接写 cfg：下载/启动只是运行时动作，静默改用户配置属于越权。
        同地址同模型的复用原条目，别每下载一次就堆一条。
        """
        prof = {"provider": pid or "custom", "base_url": base or "",
                "api_key": "local",           # 本地服务不校验 Key，但 enabled() 要求非空
                "model": model or "", "name": model or "本地模型",
                "think": "off", "max_tokens": 4000, "caps": {}}
        for p in self._profs:
            if (p.get("base_url") == prof["base_url"]
                    and p.get("model") == prof["model"]):
                prof["id"] = p["id"]
                prof["caps"] = p.get("caps") or {}
                break
        n = self._ai_upsert(prof)
        self._ai_active = n["id"]
        self.ck_ai.setChecked(True)
        self._ai_refresh()
        self.lb_ai_state.setStyleSheet("color:#4cd47c;")
        self.lb_ai_state.setText(
            "已填入本地模型地址与模型名，点底部「保存设置」后生效")

    def _refresh_ai_profile(self, _model_text: str = ""):
        """按当前生效配置的模型画像，说清这套参数会怎么生效"""
        try:
            from app import ai_models
            from app import ai_profiles as _aip
            from app.i18n import TK
            prof = self._ai_find(self._ai_active)
            if not prof:
                self.lb_ai_profile.setText("")
                return
            mp = ai_models.detect(str(prof.get("model") or ""),
                                  str(prof.get("base_url") or ""))
            think = str(prof.get("think") or "off")
            eff_max = ai_models.max_tokens_for(
                mp, think, int(prof.get("max_tokens") or 4000))
            self.lb_ai_profile.setText(
                (TK("ai.profile")
                 or "模型画像：{desc}　·　当前生效：思考={think}，输出上限={max}"
                    "　·　能力：{caps}").format(
                    desc=ai_models.describe(mp), think=think,
                    max=eff_max, caps=_aip.cap_text(prof.get("caps") or {})))
        except Exception:
            self.lb_ai_profile.setText("")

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
    # AI 配置库（ai_profiles）的镜像键：这 6 个值都是「当前生效那条」的派生物
    # （`_collect_settings` 末尾 `_aip.apply_active(out, ai_active)` 回填的）。
    # 同一份数据在改动清单里会各占一行 —— 客户口径是「配置库整份算 1 项」，
    # 所以「未保存提示」这条路把它们合并掉（`_dirty_pairs(merge_ai=True)`）。
    _AI_MIRROR_KEYS = ("ai_provider", "ai_base_url", "ai_api_key",
                       "ai_model", "ai_think", "ai_max_tokens")

    _SAVE_LABELS = {
        "mirror": "PyPI 镜像", "gh_proxy": "GitHub 代理", "git_proxy": "Git Clone 代理",
        "hf_endpoint": "模型镜像端点",
        "tools_dir": "共享工具目录", "close_behavior": "关闭按钮行为",
        "gpu_monitor_enabled": "显卡监控栏",
        "ai_enabled": "AI 接入", "ai_provider": "AI 服务商",
        "ai_base_url": "接口地址", "ai_api_key": "API Key",
        "ai_model": "模型名", "ai_think": "思考强度", "ai_max_tokens": "最大输出",
        # 0.8.47 配置库：ai_profiles 整份当密钥（含 Key 明文）只显示"已修改"
        "ai_profiles": "模型配置列表", "ai_active": "当前模型",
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

    # ---------------- 未保存拦截接口（2026-12 客户反馈） ----------------
    # 三页统一接口（主窗只调这几个）：
    #   is_dirty() / unsaved_items() / unsaved_changes()  —— 判脏与列清单
    #   save_pending()                                    —— 拦截框里点「确认保存」时落盘
    #   revert_pending()                                  —— 点「放弃修改」时回滚控件
    # 各页自己决定怎么判脏、怎么落盘（本页走 save_config，启动模式页走 profile.json）。
    def _diff_base(self, pending: dict) -> dict:
        """diff 的「旧值」侧 = 老配置 + 控件初始基线（2026-11-22 客户反馈）

        首次安装的 config.json 里没有这些键，直接拿它比会凭空冒出十几条"改动"
        （客户反馈：点一次保存弹「本次将保存 14 处改动」）。老配置有真值时它就是
        基线；老配置缺键或存空值时用基线兜底。`_save` 与脏提示共用这一份，
        保证「底栏说有 N 项」和确认框里列的是同一批。
        """
        from app import ai_providers as _prov
        old = dict(self.cfg.get("settings") or {})
        # 老配置没有 ai_provider 键：按地址反查补一个再比对，否则「什么都没改」
        # 也会被判成「AI 服务商：空 → deepseek」而弹确认框打扰用户
        if "ai_provider" not in old:
            old["ai_provider"] = _prov.match(old.get("ai_base_url", ""))
        base = dict(old)
        for key, val in (getattr(self, "_baseline", None) or {}).items():
            if key in base and base[key] not in ("", None):
                continue                       # 老配置有真值 → 它就是基线
            if val in ("", None, 0, False):
                # 基线也拿不到值（本地模型列表 / AI 候选是异步填的）→ 用当前值兜底，
                # 否则会冒出「本地模型：(空) → qwen3-vl-2b」这种必然出现的假差异
                base[key] = pending.get(key, val)
            else:
                base[key] = val
        # ai_active 落盘是 ap_xxx 这种 id，直接摆进改动清单没人看得懂 →
        # 展示时换成模型名（只改展示副本，落盘的还是 id）
        base["ai_active"] = self._ai_name_of(base)
        return base

    def _diff_pairs(self, pending: dict | None = None) -> list:
        """控件当前值 vs 旧值 → [(字段名, 旧值, 新值), ...]，只含真有差异的项"""
        from app.ui.changes_dialog import diff_changes
        if pending is None:
            pending = self._collect_settings()
        disp = dict(pending)
        disp["ai_active"] = self._ai_name_of(pending)
        return diff_changes(
            self._diff_base(pending), disp, self._SAVE_LABELS,
            # ai_profiles 里每条都带 API Key 明文，必须当密钥处理，
            # 否则确认框会把整份列表（含 Key）打印在屏幕上
            secret_keys=("ai_api_key", "ai_profiles"),
            long_keys=("ai_persona",))

    def _dirty_base(self, pending: dict) -> dict:
        """判脏专用的「旧值」侧：纯用控件基线，不掺配置里的值（2026-12 未保存拦截）

        与 _diff_base 的区别（别合并）：_diff_base 在「老配置有真值」时以配置为准
        （保存确认框要跟真正落盘的内容对齐）；判脏必须只看「控件相对加载时变没变」——
        配置里有些键是外部写入的（close_behavior 由关闭询问框写、gpu_monitor_enabled
        由监控栏右键写），控件被 on_show 同步后如果还拿配置去比，就会挂着一条假的
        「未保存」。异步填充的本地模型下拉另由 `_resync_local_baseline` 刷基线。
        """
        base = dict((getattr(self, "_baseline", None) or {}))
        out = {}
        for key, cur in pending.items():
            out[key] = base.get(key, cur)       # 基线里没有的键 = 没改过
        # 与 _diff_base 同样的展示口径（ai_active 落盘是 id，清单里要给人看的模型名）
        out["ai_active"] = self._ai_name_of(out)
        return out

    def _resync_local_baseline(self, *_a) -> None:
        """本地模型下拉是异步填的（git 清单拉回来会重建列表、选中项会变）

        这不是用户改的，所以基线跟着控件走 —— 否则刚启动几秒就会挂着一条
        「本地模型：(空) → qwen3-vl-2b」的假未保存。
        """
        if isinstance(getattr(self, "_baseline", None), dict):
            try:
                self._baseline["local_llm_model"] = (
                    self.card_local.cb_model.currentData() or "")
            except Exception:               # noqa: BLE001
                pass
        self._refresh_dirty()

    def _dirty_pairs(self, merge_ai: bool = False) -> list:
        """判脏用：控件当前值 vs 基线 → [(字段名, 旧, 新), ...]

        merge_ai=True 只给「未保存提示」用：把 AI 配置库的 6 个镜像键并进去
        （见 `_AI_MIRROR_KEYS` 的说明）。`is_dirty` 一律走全量，真假不受展示口径影响。
        """
        from app.ui.changes_dialog import diff_changes
        pending = self._collect_settings()
        disp = dict(pending)
        disp["ai_active"] = self._ai_name_of(pending)
        base = self._dirty_base(pending)
        full = diff_changes(base, disp, self._SAVE_LABELS,
                            secret_keys=("ai_api_key", "ai_profiles"),
                            long_keys=("ai_persona",))
        if not merge_ai or not full:
            return full
        # 6 个镜像键是「当前生效那条」的派生物：改一次模型名，同一份数据会占 3~6 行
        # （QA 实测底栏 3 项 / 切一次模型 6 项，里面还有「API Key：已设置 → 已修改」）。
        # 客户口径「ai_profiles 整份算 1 项」，所以提示这条路把它们合并掉；
        # ai_active（用哪条）保留 —— 它表达的是「选择」，不是镜像值。
        b2, d2 = self._mirror_dropped(base, disp)
        merged = diff_changes(b2, d2, self._SAVE_LABELS,
                              secret_keys=("ai_api_key", "ai_profiles"),
                              long_keys=("ai_persona",))
        return merged or full        # 兜底：绝不因过滤把「有改动」变成「没改动」

    def _mirror_dropped(self, old: dict, new: dict) -> tuple:
        """把 AI 配置库的 6 个镜像键从「旧值」和「新值」两侧一起去掉

        为什么两边都要去掉：`diff_changes` 是按 key 逐项比的，只删一侧会把
        「没这个键」当成一次改动，反倒多出一条假差异。
        """
        keys = set(self._AI_MIRROR_KEYS)
        return ({k: v for k, v in (old or {}).items() if k not in keys},
                {k: v for k, v in (new or {}).items() if k not in keys})

    def is_dirty(self) -> bool:
        """有没有未保存的修改（主窗在退出 / 切页前调它）"""
        return bool(self._dirty_pairs())

    def unsaved_changes(self) -> list:
        """未保存的改动 [(字段名, 旧值, 新值), ...] —— 拦截框直接拿它渲染

        merge_ai=True：AI 配置库只占 1 项（客户口径），不把 6 个镜像键各列一行。
        `_save` 的保存确认框仍走全量 `_diff_pairs`（那里列全是对的）。
        """
        return self._dirty_pairs(merge_ai=True)

    def unsaved_items(self) -> list:
        """未保存项的中文清单（复用 _SAVE_LABELS 的字段名给人看）"""
        return [str(p[0]) for p in self.unsaved_changes()]

    def _refresh_dirty(self) -> None:
        """重算脏状态并刷新底栏灰字（DirtyWatcher 防抖后调）"""
        # 用户真动过了才清掉上次的红框：标红后若马上清掉，用户根本看不到哪里错了
        if getattr(self, "_err_widgets", None) and self._collect_settings() != getattr(
                self, "_err_snapshot", None):
            self._clear_error_flags()
        try:
            # merge_ai=True：底栏的数字与「未保存提示」框里的行数必须一致
            # （AI 配置库只算 1 项；否则会「底栏说 6 项、框里列 1 条」）
            n = len(self._dirty_pairs(merge_ai=True))
        except Exception:                   # noqa: BLE001 - 底栏提示不许影响操作
            return
        if n:
            txt = T("●") + " %d " % n + T("项修改未保存")
            if self.lb_saved.text() != txt:
                self.lb_saved.setText(txt)
            self._dirty_text = txt
            self._dirty_state = True
        else:
            # 只在「上一条确实是脏提示」时清空 —— 否则会把「已保存 · 12:00:00」
            # 或「没有改动，无需保存」擦掉
            if self._dirty_state and self.lb_saved.text() == self._dirty_text:
                self.lb_saved.setText("")
            self._dirty_state = False

    def _touch_dirty(self) -> None:
        """信号打不到的地方（AI 模型列表 / 背景图参数只在内存里变）手动招呼一声"""
        watcher = getattr(self, "_dirty_watch", None)
        if watcher is not None:             # _build 期间可能还没建好
            watcher.poke()

    def revert_pending(self) -> None:
        """「放弃修改」= 把控件回滚到 cfg["settings"] 的当前值

        为什么回滚到 cfg 而不是 `_baseline`：基线只是「第一次画出来的样子」，
        用户可能在这之后又保存过一次（cfg 变了、基线没跟着变）。放弃修改的正确
        语义是「丢弃未保存的编辑」= 回到上次保存下来的样子。
        内存态也要一起回滚（`_profs`、背景图 4 个参数只在内存里，漏了就等于没放弃）。
        """
        from app import mirror as _mirror
        st = self.cfg.get("settings") or {}

        def _set_combo(box, value) -> None:
            """按 data 找，找不到再按文本找（老配置里的显示名不一定还是 data）"""
            idx = box.findData(value)
            box.setCurrentIndex(idx if idx >= 0 else max(0, box.findText(str(value))))

        self.cb_mirror.setCurrentText(str(st.get("mirror", "阿里云")))
        self.ed_ghproxy.setText(str(st.get("gh_proxy", "") or ""))
        self.ed_gitproxy.setText(str(st.get("git_proxy", "") or ""))
        self.ed_hf.setText(str(st.get(_mirror.SETTINGS_KEY, "") or ""))
        self.ed_tools.setText(str(st.get("tools_dir", "") or ""))
        _set_combo(self.cb_close, str(st.get("close_behavior", "ask")))
        self.ck_gpu_mon.setChecked(bool(st.get("gpu_monitor_enabled", False)))
        self.ck_ai.setChecked(bool(st.get("ai_enabled")))
        # AI 模型配置库：列表 + 当前生效那条（都只在内存里）
        self._profs = [dict(p) for p in (st.get("ai_profiles") or [])]
        self._ai_active = str(st.get("ai_active") or "")
        _set_combo(self.cb_ai_ctx, int(st.get("ai_ctx_msgs", 12) or 12))
        _set_combo(self.cb_ai_compress, str(st.get("ai_compress", "mid") or "mid"))
        self.ed_ai_persona.setPlainText(str(st.get("ai_persona") or ""))
        self.ck_ai_direct.setChecked(bool(st.get("ai_direct")))
        try:                            # 本地模型下拉是异步填的，取不到就算了
            _set_combo(self.card_local.cb_model, str(st.get("local_llm_model") or ""))
        except Exception:               # noqa: BLE001
            pass
        _set_combo(self.cb_theme, str(st.get("theme", "dark")))
        # 背景图：路径 + 缩放/横向/纵向（4 个键，值只在内存里）
        self._bg_value = str(st.get("bg_image", "") or "")
        try:
            self._bg_zoom = max(1.0, min(4.0, float(st.get("bg_zoom", 1.0) or 1.0)))
            self._bg_off_x = max(-0.5, min(0.5, float(st.get("bg_off_x", 0.0) or 0.0)))
            self._bg_off_y = max(-0.5, min(0.5, float(st.get("bg_off_y", 0.0) or 0.0)))
        except (TypeError, ValueError):
            self._bg_zoom, self._bg_off_x, self._bg_off_y = 1.0, 0.0, 0.0
        self.sl_alpha.setValue(int(st.get("bg_opacity", self.sl_alpha.value())))
        self.sl_blur.setValue(int(st.get("bg_blur", self.sl_blur.value())))
        _set_combo(self.cb_lang, str(st.get("lang", "zh")))
        # 远程产物清理（2026-12-01，0.8.40 T07）
        self.ck_rc_auto.setChecked(bool(st.get("remote_cleanup_enabled")))
        if str(st.get("remote_cleanup_policy") or "days") == "size":
            self.rb_rc_size.setChecked(True)
        else:
            self.rb_rc_days.setChecked(True)
        self.sp_rc_days.setValue(
            int(st.get("remote_cleanup_days", self.sp_rc_days.value())))
        self.sp_rc_gb.setValue(
            int(st.get("remote_cleanup_max_gb", self.sp_rc_gb.value())))
        # 界面跟随（背景图文件名 / 自定义两行 / 镜像端点提示）
        for fn in ("_refresh_bg_label", "_sync_custom_visible", "_refresh_hf_label"):
            try:
                getattr(self, fn)()
            except Exception:           # noqa: BLE001
                pass
        self._ai_refresh()
        self._clear_error_flags()
        # 回滚完重算基线：脏状态必须清零，底栏不能还挂着「N 项未保存」
        self._baseline = self._collect_settings()
        self._dirty_state = False
        self._dirty_text = ""
        self.lb_saved.setText("")
        self._refresh_dirty()

    def save_pending(self) -> tuple:
        """静默保存当前未保存项 → (状态, 说明)，状态 ∈ saved / cancel / fail

        与 _save 的区别（不合并：_save 是用户点「保存设置」的完整流程，动它风险大）：
          · 不弹「没有改动」「已保存」这类信息框 —— 主窗随后就要退出/切页了；
          · 校验失败不弹警告框，改为标红字段 + 返回原因，由调用方决定停在哪一页；
          · 保存列确认框（changes_dialog）保留：规格允许它当第二层弹框。

        为什么要三态（2026-12 QA）：用户自己在第二层框点「取消」时，主窗不能报
        「保存失败」——那不是失败，是他不想存了。`cancel` 由调用方当作「留在原地」。
        """
        from app.ui.changes_dialog import confirm_changes
        from app import mirror as _mirror
        self._clear_error_flags()
        ok, norm, err = _mirror.validate(self.ed_hf.text())
        if not ok:
            self._flag_error(self.ed_hf, err)
            self.lb_saved.setText(T("❌ 保存失败：") + str(err))
            return ("fail", str(err))
        # 等于默认就不落盘（同 _save 口径）
        new_hf = "" if norm == _mirror.DEFAULT_ENDPOINT else norm
        new_tools = self.ed_tools.text().strip().rstrip("\\/")
        if new_tools and not os.path.isabs(new_tools):
            why = "工具目录必须是绝对路径（如 F:\\ComfyHub_tools），或留空使用默认。"
            self._flag_error(self.ed_tools, why)
            self.lb_saved.setText(T("❌ 保存失败：") + why)
            return ("fail", why)
        pending = self._collect_settings(hf_endpoint=new_hf, tools_dir=new_tools)
        changes = self._diff_pairs(pending)
        if changes and not confirm_changes(self, T("系统设置"), changes,
                                           T("保存并继续")):
            return ("cancel", "已取消保存")
        st = self.cfg["settings"]
        old_lang = str(st.get("lang", "zh"))
        old = dict(st)                      # 写盘失败要能整份回滚（见下）
        st.update(pending)
        try:
            save_config(self.cfg)
        except Exception as e:              # noqa: BLE001 - 写盘失败不许静默退出
            # 磁盘没写成功 → 内存也回滚：否则用户改对重试时，落盘的是这一轮的
            # 半成品（st 已经被 update 过了，而磁盘还是旧内容）。
            # st 是 cfg["settings"] 的**同一个对象**，必须原地 clear+update，
            # 不能 `self.cfg["settings"] = old`（那样别处持有的引用会指向旧字典）。
            st.clear()
            st.update(old)
            why = "写入配置失败：%s" % str(e)
            self._refresh_dirty()           # 改动还在 → 底栏继续挂着「N 项未保存」
            # 顺序不能反：_refresh_dirty 会把底栏刷成「● N 项修改未保存」，
            # 之后再写失败原因才留得住（用户更该看到「为什么没存上」）
            self.lb_saved.setText(T("❌ 保存失败：") + why)
            return ("fail", why)
        _mirror.set_endpoint(new_hf)        # 立即生效，不必重启
        self.sig_saved.emit()               # 主窗据此重设 QSS + 背景层
        self._baseline = self._collect_settings()
        self._dirty_state = False
        self._dirty_text = ""
        import datetime as _dt
        self.lb_saved.setText("已保存 · %s" % (_dt.datetime.now().strftime("%H:%M:%S")))
        if str(st.get("lang", "zh")) != old_lang:
            # 与 _save 同口径：语言保存后立即生效（这里不弹说明框，避免多层弹框）
            from app import i18n as _i18n
            _i18n.apply_language(self.window(), st["lang"])
        return ("saved", "")

    def _flag_error(self, widget, why: str) -> None:
        """保存失败 → 把出错的控件标红并说明原因（规格：绝不静默退出）"""
        try:
            widget.setStyleSheet("border:1px solid #e8635a; border-radius:4px;")
            widget.setToolTip(str(why))
            widget.setFocus()
            self._err_widgets.append(widget)
            self._err_snapshot = self._collect_settings()
        except Exception:                   # noqa: BLE001 - 标红失败不能反过来阻断流程
            pass

    def _clear_error_flags(self) -> None:
        """清掉上一次保存失败留下的红框/提示"""
        for w in getattr(self, "_err_widgets", []):
            try:
                w.setStyleSheet("")
                w.setToolTip("")
            except Exception:               # noqa: BLE001
                pass
        self._err_widgets = []

    def _save(self):
        from app.ui.changes_dialog import confirm_changes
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
        old = dict(st)          # old_tools / old_lang 从这里取，口径不变
        # 先收集到 pending，确认后才真正写入 st —— 取消则一个字节都不动
        pending = self._collect_settings(hf_endpoint=new_hf, tools_dir=new_tools)
        # 基线口径统一走 _diff_base / _diff_pairs（与底栏脏提示完全同口径，
        # 免得「底栏说有 2 项」而确认框里列出 3 条）
        changes = self._diff_pairs(pending)
        # 开机自启是系统状态（不落 cfg）：单独算一项改动。否则「只勾了自启」
        # 会因为 changes 为空直接 return，用户以为存了、其实注册表一个字没写。
        from app import autostart as _as
        as_pending = self.ck_autostart.isChecked() != _as.is_enabled()
        if not changes and not as_pending:
            self.lb_saved.setText("没有改动，无需保存")
            return
        # 用户要求（2026-11-06）：保存前列出改了什么，防手滑改错配置后无感落盘
        # 只有自启一项时不必弹确认框：复选框是用户刚点的，意图已经很明确
        if changes and not confirm_changes(self, "系统设置", changes, "保存设置"):
            self.lb_saved.setText("已取消，未保存任何修改")
            return
        # 放在确认之后：用户点「取消」时注册表也不能被改
        if as_pending:
            self._apply_autostart()
        st.update(pending)
        old_lang = str(old.get("lang", "zh"))
        save_config(self.cfg)
        # 立即生效（2026-11-16）：下载/搜索从这一刻起走新端点，不必重启
        _mirror.set_endpoint(new_hf)
        self._refresh_hf_label()
        self.sig_saved.emit()       # 主窗接到后重设 QSS + 背景层
        try:                        # 底栏给个即时反馈，省掉一次弹窗打扰
            import datetime as _dt
            self.lb_saved.setText(f"已保存 · {_dt.datetime.now():%H:%M:%S}")
        except Exception:
            pass
        # 保存成功 → 基线跟上新值，否则底栏会一直挂着「● N 项修改未保存」
        self._baseline = self._collect_settings()
        self._dirty_state = False
        self._dirty_text = ""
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
