# -*- coding: utf-8 -*-
"""「添加 / 编辑模型」对话框（0.8.47 客户需求）

对应客户给的那张截图：供应商（仅 OpenAI 兼容协议）→ 接口地址 → API Key（带
「测试连接」）→ 模型名称 → 高级配置。这里**故意只保留两项高级配置**
（默认思考强度、最大输出），其余不抄：

  · 工具调用 / 识图：ComfyHub 的 ai_models 按「模型名 + 域名」自动判定族系，
    手加勾选会和自动表打架（勾了「允许关闭思考」，碰上 reasoning_effort 族系
    照样关不掉），所以改成**实测 + 只读展示**；
  · 仅思考模式 / 自定义协议：ComfyHub 没有对应的请求路径，加了就是假开关。

能力要求（客户：「必须要求能调用 MCP 和识图的」）：保存前实测两项，确认
**不支持**时弹窗拦一下（「仍然保存」仍可用，免得用户被彻底卡死），测不出来
（网络/鉴权问题）只说「未验证」，不拦。
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QVBoxLayout,
)

from app import ai_profiles
from app import ai_providers as prov_mod
from app.i18n import T
from app.ui import theme
from app.ui.toast import show_toast
from app.workers import BgWorker


def _do_test(base_url: str, api_key: str, model: str = "") -> dict:
    """测试连接（模块级，便于测试打桩）"""
    from app import ai_assist
    return ai_assist.test_connection(base_url, api_key, model)


def _do_caps(base_url: str, api_key: str, model: str,
             direct: bool = True) -> dict:
    """能力实测（模块级，便于测试打桩）"""
    return ai_profiles.probe_caps(base_url, api_key, model, direct=direct)


class AiModelDialog(QDialog):
    """prof 为空 = 新增；否则编辑。结果在 self.profile（dict）"""

    def __init__(self, parent=None, prof: dict = None, direct: bool = True):
        super().__init__(parent)
        self.profile = {}
        self._direct = bool(direct)
        self._w = None                    # 后台 worker 持引用
        self.setWindowTitle(T("编辑模型") if prof else T("添加模型"))
        self.setMinimumWidth(560)
        self._build(prof or {})
        self._fill(prof or {})

    # ---------------------------------------------------------------- 构建
    def _build(self, prof: dict):
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(9)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)

        # ---- 供应商（分组，含自定义）----
        self.cb_prov = QComboBox()
        self.cb_prov.setMaxVisibleItems(24)
        for gname, items in prov_mod.grouped():
            if self.cb_prov.count():
                self.cb_prov.insertSeparator(self.cb_prov.count())
            if gname:
                self.cb_prov.addItem(f"—— {T(gname)} ——", None)
                it = self.cb_prov.model().item(self.cb_prov.count() - 1)
                if it is not None:
                    it.setEnabled(False)
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                    it.setForeground(_fg("#7aa2d0"))
            for p in items:
                self.cb_prov.addItem(T(p["name"]), p["id"])
        self.cb_prov.currentIndexChanged.connect(self._on_prov)
        form.addRow(T("供应商:"), self.cb_prov)

        self.lb_hint = QLabel("")
        self.lb_hint.setWordWrap(True)
        self.lb_hint.setStyleSheet("color:#6c7a8c; font-size:11px;")
        form.addRow("", self.lb_hint)

        # ---- 接口地址 ----
        self.ed_base = QLineEdit()
        self.ed_base.setPlaceholderText(
            T("OpenAI 兼容端点，如 https://api.deepseek.com/v1"))
        form.addRow(T("接口地址:"), self.ed_base)

        # ---- API Key + 测试连接 ----
        row_key = QHBoxLayout()
        row_key.setSpacing(8)
        self.ed_key = QLineEdit()
        self.ed_key.setEchoMode(QLineEdit.Password)
        self.ed_key.setPlaceholderText(T("API Key（加密后仅存本机）"))
        row_key.addWidget(self.ed_key, 1)
        self.b_test = QPushButton(T("测试连接"))
        self.b_test.clicked.connect(self._test)
        row_key.addWidget(self.b_test)
        form.addRow(T("API Key:"), row_key)

        # ---- 模型名称（可编辑下拉，测试后换成接口真实清单）----
        self.cb_model = QComboBox()
        self.cb_model.setEditable(True)
        if self.cb_model.lineEdit():
            self.cb_model.lineEdit().setPlaceholderText(
                T("模型名，如 mimo-v2.6-pro / deepseek-chat"))
        self.cb_model.currentTextChanged.connect(self._refresh_caps_label)
        form.addRow(T("模型名称:"), self.cb_model)

        # ---- 高级配置（只有两项，见模块 docstring）----
        self.cb_think = QComboBox()
        for label, val in (("关闭（最快，推荐）", "off"),
                           ("标准思考", "normal"),
                           ("深度思考", "deep")):
            self.cb_think.addItem(T(label), val)
        form.addRow(T("默认思考强度:"), self.cb_think)

        self.sp_max = QSpinBox()
        self.sp_max.setRange(256, 32768)
        self.sp_max.setSingleStep(256)
        self.sp_max.setValue(4000)
        self.sp_max.setToolTip(T("单次回复的最大 token。开思考时要给足，"
                                 "否则正文会被思考过程挤空"))
        form.addRow(T("最大输出:"), self.sp_max)

        root.addLayout(form)

        # ---- 能力检测（实测，不勾选）----
        box = QHBoxLayout()
        box.setSpacing(8)
        self.lb_caps = QLabel("")
        self.lb_caps.setWordWrap(True)
        self.lb_caps.setStyleSheet("color:#7f8894; font-size:11px;")
        box.addWidget(self.lb_caps, 1)
        self.b_caps = QPushButton(T("检测能力"))
        self.b_caps.setToolTip(
            T("实测该模型是否支持工具调用（MCP 的底座）与图片输入；"
              "各发一条极短请求，几乎不消耗额度"))
        self.b_caps.clicked.connect(self._probe)
        box.addWidget(self.b_caps)
        root.addLayout(box)

        self.lb_msg = QLabel("")
        self.lb_msg.setWordWrap(True)
        root.addWidget(self.lb_msg)

        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText(T("保存"))
        bb.button(QDialogButtonBox.Cancel).setText(T("取消"))
        bb.accepted.connect(self._on_save)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

    # ---------------------------------------------------------------- 填充
    def _fill(self, prof: dict):
        pid = str(prof.get("provider") or "custom")
        i = self.cb_prov.findData(pid)
        if i < 0:
            i = self.cb_prov.findData("custom")
        self.cb_prov.setCurrentIndex(i if i >= 0 else 0)
        self.ed_base.setText(str(prof.get("base_url") or ""))
        self.ed_key.setText(str(prof.get("api_key") or ""))
        cur_model = str(prof.get("model") or "")
        for m in prov_mod.get(pid)["models"]:
            self.cb_model.addItem(m)
        if cur_model:
            self.cb_model.setCurrentText(cur_model)
        ti = self.cb_think.findData(str(prof.get("think") or "off"))
        self.cb_think.setCurrentIndex(ti if ti >= 0 else 0)
        self.sp_max.setValue(int(prof.get("max_tokens") or 4000))
        self._caps = (prof.get("caps") if isinstance(prof.get("caps"), dict)
                      else {"tools": None, "vision": None, "checked_at": "",
                            "detail": ""})
        self._refresh_caps_label()

    # ---------------------------------------------------------------- 交互
    def _on_prov(self):
        pid = str(self.cb_prov.currentData() or "custom")
        p = prov_mod.get(pid)
        if p and p.get("base"):
            self.ed_base.setText(p["base"])
        # 候选模型：换供应商就重置清单（自定义保留用户输入）
        self.cb_model.blockSignals(True)
        if p and p.get("models"):
            keep = self.cb_model.currentText().strip()
            self.cb_model.clear()
            for m in p["models"]:
                self.cb_model.addItem(m)
            self.cb_model.setCurrentText(keep or p["models"][0])
        self.cb_model.blockSignals(False)
        self.lb_hint.setText(T(p.get("hint") or "") if p else "")

    def _refresh_caps_label(self, *_a):
        caps = getattr(self, "_caps", {})
        txt = T("能力：") + ai_profiles.cap_text(caps)
        bad = ai_profiles.unsuitable(caps)
        if bad:
            txt += "  ·  " + T("该模型不适合使用（缺 %s）" % "、".join(bad))
            self.lb_caps.setStyleSheet("color:#e8635a; font-size:11px;")
        elif caps.get("tools") is True and caps.get("vision") is True:
            self.lb_caps.setStyleSheet("color:#4cd47c; font-size:11px;")
        else:
            self.lb_caps.setStyleSheet("color:#7f8894; font-size:11px;")
        self.lb_caps.setText(txt)

    def _collect(self) -> dict:
        return ai_profiles.normalize({
            "id": str((self.profile or {}).get("id") or ""),
            "name": self.cb_model.currentText().strip(),
            "provider": str(self.cb_prov.currentData() or "custom"),
            "base_url": self.ed_base.text().strip(),
            "api_key": self.ed_key.text().strip(),
            "model": self.cb_model.currentText().strip(),
            "think": str(self.cb_think.currentData() or "off"),
            "max_tokens": int(self.sp_max.value()),
            "caps": getattr(self, "_caps", {}),
            "created_at": str((self.profile or {}).get("created_at") or ""),
        })

    def _busy(self, on: bool, msg: str = ""):
        for b in (self.b_test, self.b_caps):
            b.setEnabled(not on)
        self.lb_msg.setText(msg)
        self.lb_msg.setStyleSheet("color:#7f8894;")

    def _test(self):
        base = self.ed_base.text().strip()
        key = self.ed_key.text().strip()
        model = self.cb_model.currentText().strip()
        if not (base and key):
            self.lb_msg.setStyleSheet("color:#e8635a;")
            self.lb_msg.setText(T("先填接口地址与 API Key"))
            return
        self._busy(True, T("正在测试连接…"))
        w = BgWorker(lambda: _do_test(base, key, model))
        w.sig_done.connect(self._on_test_done)
        self._w = w
        w.start()

    def _on_test_done(self, res):
        """测试连接回填（按钮回调；测试里直接调它绕过线程）"""
        self._busy(False, "")
        res = res if isinstance(res, dict) else {}
        if res.get("ok"):
            models = [m for m in (res.get("models") or []) if m]
            if models:
                keep = self.cb_model.currentText().strip()
                self.cb_model.blockSignals(True)
                self.cb_model.clear()
                self.cb_model.addItems(models)
                self.cb_model.setCurrentText(
                    keep if keep in models else models[0])
                self.cb_model.blockSignals(False)
            self.lb_msg.setText(T("连接正常，已拉取 %d 个可用模型")
                                % len(models) if models else T("连接正常"))
            self.lb_msg.setStyleSheet("color:#4cd47c;")
        else:
            # 长报错不进表单：2026-11-16 用户反馈「塞在说明行里会被当成提示文字
            # 忽略」，所以状态行只留一句短的，详情走浮层提示条（弹窗里也一样）
            self.lb_msg.setText(T("连接失败（详情见提示）"))
            self.lb_msg.setStyleSheet("color:#e8635a;")
            show_toast(self, str(res.get("msg") or T("连接失败")), "error")

    def _probe(self):
        base = self.ed_base.text().strip()
        key = self.ed_key.text().strip()
        model = self.cb_model.currentText().strip()
        if not (base and key and model):
            self.lb_msg.setStyleSheet("color:#e8635a;")
            self.lb_msg.setText(T("先填接口地址、API Key 与模型名"))
            return
        self._busy(True, T("正在检测模型能力（工具调用 / 识图）…"))
        w = BgWorker(lambda: _do_caps(base, key, model, self._direct))
        w.sig_done.connect(self._on_probe_done)
        self._w = w
        w.start()

    def _on_probe_done(self, res):
        """能力检测回填（测试里直接调它绕过线程）"""
        self._busy(False, "")
        self._caps = res if isinstance(res, dict) else {
            "tools": None, "vision": None, "checked_at": "", "detail": ""}
        self._refresh_caps_label()
        bad = ai_profiles.unsuitable(self._caps)
        if bad:
            self.lb_msg.setText(T("该模型不适合使用：不支持 %s")
                                % "、".join(bad))
            self.lb_msg.setStyleSheet("color:#e8635a;")
        elif self._caps.get("detail"):
            self.lb_msg.setText(str(self._caps["detail"]))
        else:
            self.lb_msg.setText(T("能力检测通过"))
            self.lb_msg.setStyleSheet("color:#4cd47c;")

    # ---------------------------------------------------------------- 保存
    def _on_save(self):
        p = self._collect()
        missing = []
        if not p["base_url"]:
            missing.append(T("接口地址"))
        if not p["api_key"]:
            missing.append(T("API Key"))
        if not p["model"]:
            missing.append(T("模型名称"))
        if missing:
            QMessageBox.warning(self, T("还差几项"),
                                T("请填写：") + "、".join(missing))
            return
        caps = p.get("caps") or {}
        if not caps.get("checked_at"):
            # 没实测过：问一句。客户要求「必须能调 MCP 和识图」，不测就等于没把关
            r = QMessageBox.question(
                self, T("还没检测模型能力"),
                T("还没检测这个模型是否支持工具调用（MCP）与识图。\n"
                  "现在检测吗？大约多花 20 秒、消耗几十个 token。"),
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
                QMessageBox.Yes)
            if r == QMessageBox.Cancel:
                return
            if r == QMessageBox.Yes:
                self._probe_then_save(p)
                return
        self._finish_save(p)

    def _probe_then_save(self, p: dict):
        self._busy(True, T("正在检测模型能力（工具调用 / 识图）…"))

        def _done(res):
            self._busy(False, "")
            caps = res if isinstance(res, dict) else {}
            p["caps"] = caps
            self._caps = caps
            self._refresh_caps_label()
            self._finish_save(p)

        w = BgWorker(lambda: _do_caps(p["base_url"], p["api_key"],
                                      p["model"], self._direct))
        w.sig_done.connect(_done)
        self._w = w
        w.start()

    def _finish_save(self, p: dict):
        bad = ai_profiles.unsuitable(p.get("caps") or {})
        if bad:
            box = QMessageBox(self)
            box.setWindowTitle(T("该模型不适合使用"))
            box.setIcon(QMessageBox.Warning)
            box.setText(T("检测发现这个模型不支持：") + "、".join(bad))
            box.setInformativeText(
                T("ComfyHub 的 AI 功能需要工具调用（MCP 的底座），"
                  "识图用于看截图排错。缺这些能力时部分功能会失效。"))
            b_save = box.addButton(T("仍然保存"), QMessageBox.DestructiveRole)
            box.addButton(T("换个模型"), QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is not b_save:
                return
        self.profile = p
        self.accept()


def _fg(color: str):
    from PySide6.QtGui import QColor
    return QColor(theme.fg(color))
