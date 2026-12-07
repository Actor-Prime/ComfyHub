# -*- coding: utf-8 -*-
"""环境管理页：环境检测清单（对标 environment.js）+ 快照备份（envSnapshot.js）"""
import os
import re
import shutil

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor, QTextCursor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QHeaderView, QMessageBox, QPlainTextEdit,
    QTabWidget, QFrame, QLineEdit, QFileDialog, QDialog, QCheckBox,
    QProgressBar, QVBoxLayout,
    QScrollArea, QComboBox, QTextBrowser, QSizePolicy,
)

from app import plugin_deps
from app import dl_progress          # 进度行 → 命令行式单行进度条（纯函数，不依赖 Qt）
from app import env_probe            # 加速后端（CUDA / ROCm）判定与文案（纯函数）
from app.dl_control import DownloadControl   # 修复窗口的暂停 / 取消信号
from app.ui.dl_strip import DownloadStrip    # 常驻「下载中」条（客户 2026-12-06）
from app.ui.pages.comfyui_page import _FlowBox
from app.i18n import T, get_lang
from app.tools import EnvBackup, Rescue
from app.bootstrap import find_git
from app.winsub import run as sub_run
from app.workers import swap_worker
from app.ui.theme import card_table


# ---------------- 检测线程 ----------------
class DetectWorker(QThread):
    """逐项检测，每完成一项发一次信号 (索引, 状态文本, 是否OK)"""
    sig_item = Signal(int, str, bool)
    sig_backend = Signal(str)   # 实际加速后端 rocm/cuda/cpu（决定第 3 项叫什么）
    sig_done = Signal()

    def __init__(self, inst):
        super().__init__()
        self.inst = inst

    def run(self):
        py = self.inst.get("python_path", "")

        def probe(code, timeout=90):
            r = sub_run([py, "-c", code], capture_output=True, text=True, timeout=timeout)
            return (r.stdout or "").strip()

        # 0 GIT
        git = find_git()
        if git:
            r = sub_run([git, "--version"], capture_output=True, text=True, timeout=15)
            self.sig_item.emit(0, (r.stdout or "git").strip()[:60], True)
        else:
            self.sig_item.emit(0, "未找到（可在设置中安装便携 MinGit）", False)
        # 1 Python
        if os.path.isfile(py):
            r = sub_run([py, "-c", "import sys;print(sys.version.split()[0])"],
                        capture_output=True, text=True, timeout=30)
            self.sig_item.emit(1, (r.stdout or "?").strip(), True)
        else:
            self.sig_item.emit(1, "路径无效", False)
        # 显卡信息先取（detect_gpu 有缓存，毫秒级）：第 3 项的文案与第 5 项都靠它。
        # 拿不到就退化成 vendor="none"，不阻断后面的检测。
        g = None
        try:
            from app.bootstrap import detect_gpu
            g = detect_gpu()
        except Exception:                       # noqa: BLE001
            g = None
        vendor = str(getattr(g, "vendor", "none") or "none")

        # 2/3 PyTorch + 加速后端
        # 2026-12-03 客户反馈（AMD 780M）：ROCm 版 torch 把 HIP 伪装成 CUDA，
        # 只看 torch.cuda.is_available() 会把「ROCm 可用（AMD 卡）」写成
        # 「CUDA 可用（AMD 卡）」。加了 torch.version.hip 才能如实区分；
        # 单行 `|` 拼接输出，避免空行被下面的过滤逻辑吃掉导致字段错位。
        torch_ver = "未安装"
        usable, hip, cuda, dev = False, "", "", ""
        try:
            out = probe(
                "import torch;v=torch.version;"
                "print('|'.join([torch.__version__,"
                "str(getattr(v,'hip','') or ''),"
                "str(getattr(v,'cuda','') or ''),"
                "'1' if torch.cuda.is_available() else '0',"
                "torch.cuda.get_device_name(0) if torch.cuda.is_available() else '']))",
                timeout=180)
            lines = [l for l in out.splitlines() if l.strip()]
            if lines:
                p = (lines[-1] + "||||").split("|")
                torch_ver = p[0].strip() or "未安装"
                hip, cuda = p[1].strip(), p[2].strip()
                usable = p[3].strip() == "1"
                dev = p[4].strip()
                if p[0].strip() == "未安装":
                    torch_ver = "未安装"
            backend = env_probe.accel_backend(hip, cuda)
            if torch_ver == "未安装":
                # 还没装 torch 时没有「实际后端」可言，标题按这台机器该装的走
                # （AMD → PyTorch ROCm），否则会把预置好的标题又刷回通用名
                backend = env_probe.backend_of_vendor(vendor)
            self.sig_backend.emit(backend)
            self.sig_item.emit(2, torch_ver, torch_ver != "未安装")
            # 上次 ROCm 失败过就直说「没装上、但能用」，别让客户以为环境坏了
            # 反复点修复（2026-12-07 客户 780M：修完回列表还是红项，又点又失败）
            _fail = ""
            try:
                from app.bootstrap import rocm_recent_failure
                _fail = str((rocm_recent_failure() or {}).get("reason") or "")
            except Exception:                # noqa: BLE001
                _fail = ""
            self.sig_item.emit(
                3, env_probe.accel_result(torch_ver, hip, cuda, dev, usable,
                                          vendor, fail_reason=_fail),
                env_probe.accel_ok(usable))
        except Exception as e:
            self.sig_backend.emit(env_probe.backend_of_vendor(vendor))
            self.sig_item.emit(2, f"检测失败: {type(e).__name__}", False)
            self.sig_item.emit(3, "-", False)
        # 4/5 显卡/驱动
        try:
            if g is None:
                self.sig_item.emit(4, "未检测到显卡", False)
            elif g.vendor == "nvidia":
                self.sig_item.emit(4, f"{g.name}（{g.vram_mb}MB）", True)
            elif g.vendor:
                self.sig_item.emit(4, g.name, True)
            else:
                self.sig_item.emit(4, "未检测到显卡", False)
            txt, ok = env_probe.driver_status(g)
            self.sig_item.emit(5, txt, ok)
        except Exception as e:
            self.sig_item.emit(4, f"检测失败: {e}", False)
            self.sig_item.emit(5, "-", False)
        # 6 CPU
        import psutil
        import platform
        self.sig_item.emit(6, platform.processor() or "未知", True)
        self.sig_done.emit()



class FixDialog(QDialog):
    """修复进度窗口：阶段 + 真实百分比进度条 + 实时日志

    2026-11-08 用户报「这个修复中，能不能看进度」—— 加实时日志；
    2026-11-09 再报「修复那里出个修复进度」—— 从"只会转的不确定条"升级为：
    阶段（准备/清理旧包/下载组件/安装组件/装后验证）+ 真实百分比
    （解析下载器日志「↓ 文件: 已下/总量 MB (p%)」）+ 失败红/成功绿。
    阶段行按 i18n 铁律拆控件：静态前缀 + 动态序号 + 静态阶段名。
    2026-12-03 客户反馈「下载进度 0% 刷屏」—— 进度行改单行原地刷新
    （见 add()），渲染后的行仍保留 `↓ 文件名: 已下/总量 MB (p%)` 前缀，
    因为 FixWorker._DL_RE 与下载弹窗都在解析它。
    """
    STAGES = ("准备", "清理旧包", "下载组件", "安装组件", "装后验证")
    # 修复还在跑的时候窗口被收起（「后台运行」/ 右上角 X）→ 通知页面提示去哪找回
    sig_hidden = Signal()
    # 2026-12-03 客户问「这个没有做断点续传吗」：断点本来就有，但界面上既没有
    # 暂停/取消，也没有任何「正在续传」的迹象。这里补按钮，由页面去 stop()。
    sig_pause = Signal()
    sig_cancel = Signal()
    # 2026-12-07 客户 780M：「修复完没有完成按钮，也没有重试按钮」——窗口停在
    # 100% 只能关掉，想再试一次得回列表重新找那一行。这里直接给出口。
    sig_retry = Signal()

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowModality(Qt.NonModal)
        self.resize(760, 430)
        self._done = False               # finish() 之后收起窗口就不再提示「去后台找」
        # 2026-12-03 客户反馈「下载进度 0% 刷屏」：进度行从「每 2 秒追加一行」
        # 改成「单行原地刷新」，靠这个 tracker 算进度条/速度/ETA
        self._tracker = dl_progress.ProgressTracker()
        self._last_is_prog = False       # 日志最后一行是不是进度行
        self._prog_name = ""             # 那一行属于哪个文件（换文件必须新起一行）
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 12)
        v.setSpacing(10)
        # 阶段行：静态「阶段」+ 动态「1/5」+ 阶段名 + 右侧百分比
        row_stage = QHBoxLayout()
        row_stage.setSpacing(8)
        self.lb_stage_prefix = QLabel("阶段")
        self.lb_stage_prefix.setObjectName("RowDesc")
        self.lb_stage_num = QLabel("1/5")
        self.lb_stage_num.setObjectName("RowDesc")
        self.lb_stage_name = QLabel(self.STAGES[0])
        self.lb_stage_name.setObjectName("RowTitle")
        self.lb_pct = QLabel("0%")
        self.lb_pct.setObjectName("RowTitle")
        row_stage.addWidget(self.lb_stage_prefix)
        row_stage.addWidget(self.lb_stage_num)
        row_stage.addWidget(self.lb_stage_name)
        row_stage.addStretch(1)
        row_stage.addWidget(self.lb_pct)
        v.addLayout(row_stage)
        self.lb_head = QLabel("准备中…")
        self.lb_head.setObjectName("RowDesc")
        self.lb_head.setWordWrap(True)
        v.addWidget(self.lb_head)
        # 常驻下载状态条（2026-12-06 客户：看不出是不是在下载）
        # 放在状态文字与日志之间：眼睛不用在两处之间来回找。
        self.dl = DownloadStrip()
        v.addWidget(self.dl)
        self.log = QPlainTextEdit()
        self.log.setObjectName("LogConsole")
        self.log.setReadOnly(True)
        # 2026-12-07 客户：只要竖滚动条，不要横的。pip 的输出（`Requirement
        # already satisfied: xxx in C:\Users\...\site-packages`）动辄两百多字符，
        # 不换行就得拖横条才看得全，还容易把行尾的关键结论拖出视野。
        # 改成按控件宽度自动换行，横向滚动条直接关掉。
        self.log.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.log.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        v.addWidget(self.log, 1)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.pb = QProgressBar()
        self.pb.setObjectName("FixProgress")
        self.pb.setRange(0, 100)        # 真实百分比（下载日志可解析出进度）
        self.pb.setTextVisible(False)
        self.pb.setFixedHeight(4)
        row.addWidget(self.pb, 1)
        self.b_pause = QPushButton("暂停")
        self.b_pause.setToolTip(
            "停下下载，已下载的部分保留；点「继续修复」从断点接着下（不会从 0 开始）")
        self.b_pause.clicked.connect(self._on_pause_clicked)
        row.addWidget(self.b_pause)
        self.b_cancel = QPushButton("取消")
        self.b_cancel.setToolTip("停止并清理没下完的临时文件（下次从头下载）")
        self.b_cancel.clicked.connect(self._on_cancel_clicked)
        row.addWidget(self.b_cancel)
        self.b_close = QPushButton("后台运行")
        # 2026-12-03 客户反馈：点「后台运行」窗口关掉后就再也打不开了（找不到安装进度）。
        # 现在关窗只是隐藏（日志/进度都留在对象里），环境页顶部常驻「修复进度」入口。
        self.b_close.setToolTip(
            "关掉这个窗口不会中断安装；环境检测页顶部会出现「修复进度」，随时可再打开")
        self.b_close.clicked.connect(self.hide)
        row.addWidget(self.b_close)
        # ★ 2026-12-07：修复失败时客户只能截图。这里给一个出口——只在失败后出现，
        #   平时不占地方（成功装完的人不需要看见「导出日志」）。
        self.b_logs = QPushButton("导出日志")
        self.b_logs.setToolTip("把这次修复的完整过程打包（已脱敏），修不好时发给我")
        self.b_logs.clicked.connect(self._on_export_logs)
        self.b_logs.setVisible(False)
        row.addWidget(self.b_logs)
        # 失败/降级时给「再试一次」：原来只能关掉窗口、回列表重新找那一行
        self.b_retry = QPushButton("再试一次")
        self.b_retry.setToolTip("按同样的设置重跑这次修复（已下载的部分会续传）")
        self.b_retry.clicked.connect(self._on_retry_clicked)
        self.b_retry.setVisible(False)
        row.addWidget(self.b_retry)
        v.addLayout(row)

    def _on_retry_clicked(self):
        self.b_retry.setEnabled(False)
        self.lb_head.setText("准备重试…")
        self.sig_retry.emit()

    def _on_export_logs(self):
        from app.ui import log_export
        try:
            all_lines = (self.log.toPlainText() or "").splitlines()
        except Exception:                # noqa: BLE001
            all_lines = []
        incident = {
            "where": f"环境管理 · 修复窗口（{self.windowTitle()}）",
            "summary": (self.lb_head.text() or "").strip(),
            "detail": "\n".join(all_lines[-300:]),
            "extra": {
                "阶段": f"{self.lb_stage_num.text()} {getattr(self, '_stage_name', '')}".strip(),
                "进度": self.lb_pct.text() if hasattr(self, "lb_pct") else "",
            },
        }
        log_export.export_logs(self, incident=incident)

    def _on_pause_clicked(self):
        self.b_pause.setEnabled(False)
        self.b_cancel.setEnabled(False)
        self.lb_head.setText("正在暂停…（已下载的部分会保留）")
        self.sig_pause.emit()

    def _on_cancel_clicked(self):
        r = QMessageBox.question(
            self, "ComfyHub",
            "取消下载？已下载的临时文件会被清理，下次需要从头下载。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        self.b_pause.setEnabled(False)
        self.b_cancel.setEnabled(False)
        self.lb_head.setText("正在取消…")
        self.sig_cancel.emit()

    def mark_stopped(self, reason):
        """线程已按请求停下（暂停/取消）：按钮收掉，说清楚进度还在不在"""
        self._done = True
        self.b_pause.setEnabled(False)
        self.b_cancel.setEnabled(False)
        if reason == "cancel":
            self.lb_head.setText("已取消下载，临时文件已清理 —— 需要重新下载")
            self.pb.setValue(0)
            self.lb_pct.setText("0%")
            self.dl.set_idle()
        else:
            self.lb_head.setText("已暂停，断点已保留 —— 点「继续修复」接着下")
            # 暂停时把条留在原地、进度停住：客户能看出「下载的是这个包，已完成到这里」
            self.dl.set_paused()
        self.b_close.setText("关闭")

    def reset_running(self):
        """暂停后点「继续修复」：同一个窗口接着跑，之前的日志不清空"""
        self._done = False
        self.b_pause.setEnabled(True)
        self.b_cancel.setEnabled(True)
        self.b_close.setText("后台运行")
        self.lb_head.setText("继续下载…")
        self.dl.set_waiting("")
        try:
            self.b_logs.setVisible(False)
            self.b_retry.setVisible(False)
        except Exception:                # noqa: BLE001
            pass

    def set_stage(self, n):
        n = max(1, min(5, int(n)))
        self.lb_stage_num.setText(f"{n}/5")
        self.lb_stage_name.setText(self.STAGES[n - 1])
        # 阶段 4/5 是 pip 安装与自检，没有可协作式停止的下载了
        if not self._done:
            self.b_pause.setEnabled(n <= 3)
        # 非下载阶段给条「安装中」：下载阶段由进度行自己驱动（见 _sync_strip）
        if not self._done and n != 3:
            self.dl.set_waiting(self.STAGES[n - 1])

    def set_progress(self, pct, detail=""):
        pct = max(0, min(100, int(pct)))
        self.pb.setValue(pct)
        self.lb_pct.setText(f"{pct}%")
        if detail:
            self.lb_head.setText(str(detail)[:150])

    def _sync_strip(self, info, line):
        """进度行 → 常驻下载条（速度/ETA 从 tracker 渲染出的那一行里取）

        2026-12-06 客户反馈后加：日志里一闪而过的行留不住，条才是「一直在下载」
        的证据。速度与 ETA 已经在 dl_progress.ProgressTracker 里算好了，
        这里不重复计算（两套算法必然会出现条上 30KB/s、日志里 31KB/s 的矛盾）。
        """
        try:
            sp = re.search(r"([\d.]+)\s*MB/s", line or "")
            eta = re.search(r"ETA\s+(\S+)", line or "")
            self.dl.set_download(info.get("name") or "", info.get("cur") or 0,
                                 info.get("total") or 0, info.get("pct") or 0,
                                 float(sp.group(1)) if sp else None,
                                 eta.group(1) if eta else None)
        except Exception:                        # noqa: BLE001
            pass                                 # 显示出问题绝不能影响修复本体

    def add(self, text):
        """往日志区写一行（2026-12-03 客户反馈后改：进度行原地刷新）

        客户截图：608MB 的 ROCm torch wheel 从 1.0MB 到 2.0MB 全是 (0%)，
        每 2 秒追加一行，几分钟刷几十行 —— 看着像卡死，实际在正常下载。
        现在改成命令行那种单行原地刷新：

          ↓ torch-...whl: 12.3/608.6 MB (2%) [██░░░░░░░░░░░░░░░░] 5.2 MB/s ETA 01:54

        前缀 `↓ 文件名: 已下/总量 MB (p%)` **一个字都没动**，
        因为 FixWorker._DL_RE / 下载弹窗 / FixWorker._track
        三处都在正则解析它（动了就会连带把修复窗口的总体百分比打坏）。
        """
        text = (text or "").rstrip()
        # QPlainTextEdit 不认 \r（不会回到行首覆盖），有人想用 \r 模拟原地刷新
        # 只会得到一串看不见的怪字符，这里直接抹掉。
        text = text.replace("\r", "")
        if not text:
            return
        info = dl_progress.parse_line(text)
        if info is not None:
            line = self._tracker.update(info["name"], info["cur"],
                                       info["total"], info["pct"])
            # 2026-12-07：`[缓存]` / `[本地]` 是 bootstrap 带出来的语义标记
            # （这个包没下载，直接从本地就绪）。tracker 重拼整行会把它丢掉，
            # 客户就分不清「下载完成」和「本来就有，没花流量」。补回去。
            _tag = re.search(r"\[(缓存|本地)\]", text)
            if _tag:
                line += " · " + _tag.group(1)
            # 上一行也是进度行、且还是同一个文件 → 覆盖它，而不是再追加一行
            if self._last_is_prog and self._prog_name == info["name"]:
                self._rewrite_last_line(line)
            else:
                self.log.appendPlainText(line)
            self._last_is_prog = True
            self._prog_name = info["name"]
            self._sync_strip(info, line)      # 同步常驻条（客户 2026-12-06）
        else:
            self.log.appendPlainText(text)
            # 中间夹了普通输出 → 同名文件的进度再次出现时新起一行，
            # 不能把用户刚看到的「正在安装…」之类的正常输出盖掉
            self._last_is_prog = False
            self._prog_name = ""
            # 2026-12-07 客户现场：pip 下完包会停在
            # `Installing collected packages: torch` 好几分钟（2GB 解压写入），
            # 这段时间没有任何百分比 —— 切「不确定态条 + 秒表」，让人看得出在装。
            try:
                _dl = re.search(r"Downloading\s+(\S+\.whl)\s*\(([\d.]+)\s*MB\)", text)
                _ip = re.search(r"Installing collected packages:\s*(.+)", text)
                if _ip:
                    _pkgs = [x.strip() for x in _ip.group(1).split(",") if x.strip()]
                    self.dl.set_busy("、".join(_pkgs[:2]),
                                     T("解压写入，大包需 1~3 分钟"))
                elif re.search(r"Successfully installed\s", text):
                    self.dl.set_done()
                elif _dl:
                    # 知道大小就先把「0 / N MB」摆出来，pip 吐第一行进度前的空窗
                    # 里条上不能是空的（2026-12-07）
                    self.dl.set_download(_dl.group(1).split("-cp", 1)[0],
                                         0.0, float(_dl.group(2)), 0)
            except Exception:            # noqa: BLE001
                pass                     # 显示问题绝不影响修复本体
        sb = self.log.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _rewrite_last_line(self, new_text):
        """把日志最后一行原地替换成 new_text（单行原地刷新）

        注意 appendPlainText 的两种历史行为：QPlainTextEdit 新建时自带一个空
        block，第一条 appendPlainText 会**填满**它（实测 PySide6 6.x：blockCount
        不增加，末尾也不会多留空 block）；但换 Qt 版本后可能变成「末尾多一个空
        block」。所以这里先判空：最后 block 是空的就改替换它上面那个，
        否则原地刷新会刷到一个看不见的空行上（用户会以为进度停了）。
        """
        doc = self.log.document()
        block = doc.lastBlock()
        if not block.text() and block.previous().isValid():
            block = block.previous()
        start = block.position()
        end = doc.characterCount() - 1     # 文档末尾（末 block 分隔符不算字符）
        if end < start:
            end = start + len(block.text())
        cur = QTextCursor(doc)
        cur.setPosition(start)
        cur.setPosition(end, QTextCursor.KeepAnchor)
        cur.insertText(new_text)

    def hideEvent(self, ev):
        """修复还在跑时窗口被收起 → 通知页面（提示用户去哪把进度找回来）

        2026-12-03 客户反馈：点「后台运行」后窗口一关就再也打不开，只能干等
        或者以为卡死。窗口现在只是 hide（对象和日志都留着），由环境页顶部的
        「修复进度」按钮负责再打开；这里负责让用户当场知道这件事。
        """
        super().hideEvent(ev)
        if not self._done:
            self.sig_hidden.emit()

    def finish(self, ok, msg):
        self._done = True
        # 跑完了就别再让人点暂停/取消（点下去只会叫停一个已经结束的线程）
        self.b_pause.setEnabled(False)
        self.b_cancel.setEnabled(False)
        # 「关闭」永远可点：客户 2026-12-07 反馈「装完了关不掉」—— 收尾路径
        # （暂停/取消/失败）里任何一处把它禁用，都等于把窗口钉死在屏幕上。
        self.b_close.setEnabled(True)
        self.b_retry.setEnabled(True)
        # ★ 2026-12-07 客户 780M：「修复完没有完成按钮，也没有重试按钮」。
        #   更根本的问题是——ROCm 没装成、回退装了 CPU 版，这里却显示「✅ 完成」，
        #   客户以为修好了，回列表一看还是「修复」按钮，于是反复点、反复失败。
        #   msg 形如「torch cpu · 源里没有适配当前 Python 的轮子」，据此认出降级态。
        degraded = bool(ok) and "torch cpu" in str(msg)
        self.pb.setProperty("status", "ok" if ok and not degraded else "fail")
        self.pb.style().unpolish(self.pb)
        self.pb.style().polish(self.pb)
        if ok:
            self.pb.setValue(100)
            self.lb_pct.setText("100%")
            self.dl.set_done(str(msg)[:60])
        else:
            self.dl.set_idle()
        if degraded:
            self.lb_head.setText("⚠️ 已装 CPU 版（显卡加速未启用）：" + str(msg)[:130])
        else:
            self.lb_head.setText(("✅ 完成：" if ok else "❌ 失败：") + str(msg)[:150])
        # 成功且真装上了 → 「完成」（这就是客户找的那个按钮）；其余都给重试出口
        self.b_close.setText("完成" if (ok and not degraded) else "关闭")
        try:
            self.b_logs.setVisible(not ok or degraded)
            self.b_retry.setVisible(not ok or degraded)
        except Exception:                # noqa: BLE001
            pass
        # 日志最后一行也别写「完成」：客户往上翻日志时，这一行就是他的结论
        if degraded:
            self.add("⚠️ 已装 CPU 版（加速未启用）：" + str(msg))
        else:
            self.add(("完成：" if ok else "失败：") + str(msg))


class FixWorker(QThread):
    """环境修复：装便携 MinGit / 装便携 Python / 重装 CUDA 版 torch

    2026-11-08：环境检测原来只报问题、不给动作 —— 检测出「PyTorch CUDA 仅 CPU」
    用户只能自己去翻文档。这里把 bootstrap 里现成的安装函数接成"一键修复"。
    2026-11-09：加阶段/百分比信号 —— 解析安装链日志换算真实进度
    （下载器输出「↓ 文件: 已下/总量 MB (p%)」，正好映射到下载阶段），
    解析异常绝不影响安装本体。
    """
    sig_log = Signal(str)
    sig_stage = Signal(int)              # 阶段 1..5（准备/清理旧包/下载组件/安装组件/装后验证）
    sig_progress = Signal(int, str)      # 总进度百分比, 当前状态描述（动态）
    sig_done = Signal(int, bool, str)        # 索引, 是否成功, 结果说明
    # 用户主动叫停（暂停/取消）：和「失败」必须分开，否则会弹「修复失败」
    sig_stopped = Signal(int, str)           # 索引, "pause" / "cancel"

    # 各阶段起始百分比：下载占大头（8→78），安装/验证给固定带
    _STAGE_BASE = {1: 0, 2: 5, 3: 8, 4: 78, 5: 92}
    _DL_RE = re.compile(r"↓\s*([^:：]+?)\s*[:：]\s*([\d.]+)\s*/\s*([\d.]+)\s*MB\s*\((\d+)%\)")

    def __init__(self, idx, kind, inst, control=None):
        super().__init__()
        self.idx, self.kind, self.inst = idx, kind, inst
        self.control = control      # app.dl_control.DownloadControl（暂停/取消）
        self._wdir = ""             # 本次 wheel 落盘目录（取消时清 .part 用）
        self._stage = 0
        self._pct = 0
        self._files = {}          # 文件名 -> [总量MB, 已下MB]
        self._dl_files = []       # 本次要下的 wheel 名（取消时按名删 .part）
        self._pip_name = ""       # pip 当前在下的包（进度行不带文件名，靠这条补）

    # ---------- 进度换算 ----------
    def _log(self, msg):
        self.sig_log.emit(msg)
        try:
            self._track(msg or "")
        except Exception:
            pass

    def _emit_pct(self, pct, detail=""):
        pct = max(self._pct, min(99, int(pct)))   # 单调不回退
        self._pct = pct
        self.sig_progress.emit(pct, detail)

    def _set_stage(self, n):
        if n <= self._stage:
            return
        self._stage = n
        self.sig_stage.emit(n)
        self._emit_pct(self._STAGE_BASE[n])

    def _track(self, msg):
        m = msg.strip()
        if not m:
            return
        # 阶段识别（按安装链日志关键词）
        if "卸载旧 torch" in m:
            self._set_stage(2)
        elif ("预下载 wheel" in m or "复用本地 wheel" in m or "下载 " in m
              or self._DL_RE.search(m)):
            self._set_stage(3)
        elif ("回退直连 pip" in m or m.startswith("$ ")
              or "Installing collected" in m or "Successfully installed" in m):
            self._set_stage(4)
        elif "自检" in m or m.startswith("✅ torch") or m.startswith("❌ torch"):
            self._set_stage(5)
        # 预下载 wheel：torch-2.10.0+rocm7.14.0a...whl（断点续传+多源）
        if "预下载 wheel：" in m:
            fname = m.split("预下载 wheel：", 1)[-1].split("（", 1)[0].strip()
            if fname and fname not in self._dl_files:
                self._dl_files.append(fname)
        # pip 自己开始下某个 wheel：`Downloading torch-2.15.0-...win_amd64.whl (126.7 MB)`
        # 这不是我们的预下载（预下载有 ↓ 行），是 pip 直连公网在拉包。
        # 先给一条无百分比的占位，紧接着的 Progress 行会换成真正带进度的那行。
        dx = re.search(r"Downloading\s+(\S+\.whl)\s*\(([\d.]+\s*[KMG]B)\)", m)
        if dx:
            self._set_stage(4)
            self._pip_name = dx.group(1)      # 记住在下的包名（进度行没有文件名）
            # 文件名只留「包名-版本」，`-cp313-cp313-win_amd64.whl` 是噪音，
            # 全写出来会把这一行撑成两行（顶部是 wordWrap 的小字）
            short = dx.group(1).split("-cp", 1)[0]
            self._emit_pct(self._STAGE_BASE[4],
                           f"{T('安装中')} · {short} {dx.group(2)}")
            return
        # 下载百分比：↓ 文件: 已下/总量 MB (p%)
        md = self._DL_RE.search(m)
        if md:
            fname = md.group(1).strip()
            self._files[fname] = [float(md.group(3)), float(md.group(2))]
            self._emit_dl(fname)
            return
        if "复用本地 wheel" in m:
            fname = m.split("：", 1)[-1].split(":", 1)[-1].strip()
            if fname:
                self._files.setdefault(fname, [1.0, 1.0])   # 秒复用记满格
                self._emit_dl(fname)

    def _purge_partials(self):
        """取消下载：删掉本次 wheel 的 .part（暂停不删 —— 续传全靠它）

        只删 `.part`，不删已经下完的 wheel：完整包是有价值的缓存，
        下次「修复」直接复用，删了反而要重下几百 MB。
        """
        freed = 0
        names = list(dict.fromkeys(list(self._dl_files) +
                                   [k for k in self._files if k.endswith(".whl")]))
        if not self._wdir:
            return 0
        for fname in names:
            part = os.path.join(self._wdir, fname + ".part")
            try:
                if os.path.isfile(part):
                    freed += os.path.getsize(part)
                    os.remove(part)
            except OSError:
                pass
        return freed

    def _emit_dl(self, cur=""):
        total = sum(s for s, _ in self._files.values()) or 1.0
        done = sum(d for _, d in self._files.values())
        frac = max(0.0, min(1.0, done / total))
        band = self._STAGE_BASE[4] - self._STAGE_BASE[3]
        pct = self._STAGE_BASE[3] + band * frac
        detail = ""
        if cur and cur in self._files:
            s, d = self._files[cur]
            detail = f"下载 {cur}：{d:.0f}/{s:.0f} MB"
        self._emit_pct(pct, detail)

    # ---------- pip 自己的下载进度 ----------
    def _on_pip_prog(self, txt):
        """pip 安装阶段的下载进度（客户 2026-12-03「装组件时没有进度条」）

        预下载走的是我们自己的 download_multi，有 `↓ 文件: x/y MB (p%)`；
        但 torch 的依赖、以及预下载没覆盖到的包，是 **pip 自己在下载**
        （日志里那行 `Downloading torch-2.15.0-cp313-cp313-win_amd64.whl
        (126.7 MB)`），pip 的进度只有 `--progress-bar raw` 的
        `Progress <got> of <total>`，bootstrap.pip_install 已经把它交给
        prog 回调渲染成 `↓ 53% █████░░░░░ 68.2/126.7 MB 3.4 MB/s`。
        原来 FixWorker 调 install_torch_for_gpu 时**没传 prog**，这些行全被
        丢弃 → 阶段 4/5 一直是 78%、顶部停在「下载 torchvision 1/2MB」，
        客户看到的就是「不知道下载了多少」。

        这里把它接到总进度条上：78%→92% 这一段按 pip 自己的百分比插值。
        """
        s = str(txt or "").strip()
        if not s:
            return
        # 2026-12-07（客户第四次现场）：bootstrap 现在会把「缓存 / 本地 wheel
        # 已就绪」也发过来，格式是完整的 `↓ 文件名: x/y MB (p%) [缓存]`。
        # 这种行自带文件名，原样进日志区即可；**不能推顶部总进度** ——
        # 它不是下载进度，第一个缓存包就会把总条顶到 92%，后面全卡在那儿。
        _full = dl_progress.parse_line(s)
        if _full is not None:
            self._set_stage(4)
            self.sig_log.emit(s)
            return
        # 顶部这一行是 UI 字体（不是等宽字体）：_ProgFeed 拼的 ░（U+2591）
        # 在部分字体里缺字，实测渲染成空方框 ▯▯▯▯▯ —— 把 bar 段剥掉，只留
        # 数字，进度本身由下面的总进度条表达。
        s = re.sub(r"\s*[█░]{4,}\s*", "  ", s).strip()
        self._set_stage(4)
        m = re.search(r"(\d+(?:\.\d+)?)\s*%", s)
        frac = (float(m.group(1)) / 100.0) if m else 0.0
        base = self._STAGE_BASE[4]
        top = self._STAGE_BASE[5]
        self._emit_pct(base + (top - base) * max(0.0, min(1.0, frac)), s)
        # 2026-12-06：pip 的进度以前只进顶部一行文字，下一句普通输出就顶掉了，
        # 日志区里永远只有 `Downloading xxx.whl (126.7 MB)` —— 客户的原话是
        # 「不知道现在是不是处于下载状态」。这里再造一条**和下载器同格式**的行
        # `↓ 文件名: 已下/总量 MB (p%)` 走 sig_log → FixDialog.add()：
        # 原地刷新 + 终端式进度条 + 速度/ETA，并且驱动那条常驻状态条。
        mm = re.search(r"([\d.]+)\s*/\s*([\d.]+)\s*(MB|KB|B)\b", s)
        if mm:
            scale = {"MB": 1.0, "KB": 1 / 1024.0, "B": 1 / 1048576.0}[mm.group(3)]
            cur = float(mm.group(1)) * scale
            total = float(mm.group(2)) * scale
            name = self._pip_name or "pip"
            self.sig_log.emit("↓ %s: %.1f/%.1f MB (%d%%)"
                              % (name, cur, total, int(round(frac * 100))))

    def run(self):
        try:
            self._set_stage(1)
            if self.kind == "git":
                from app.bootstrap import install_min_git
                p = install_min_git(log=self._log)
                self.sig_done.emit(self.idx, bool(p), p or "安装失败")
            elif self.kind == "python":
                from app.bootstrap import install_portable_python, tools_root
                p = install_portable_python(tools_root(), log=self._log)
                self.sig_done.emit(self.idx, bool(p), p or "安装失败")
            elif self.kind == "torch":
                from app.bootstrap import (install_torch_for_gpu, tools_root,
                                           PYPI_MIRRORS)
                # 2026-12-02：同向导 —— 按显卡选变体（AMD 走 ROCm），不再一律
                # 拿 gpu.torch_variant（那字段只有 cu/cpu，AMD 永远 CPU 版）
                self._wdir = os.path.join(tools_root(), "wheels")
                info = install_torch_for_gpu(
                    self.inst.get("python_path", ""), PYPI_MIRRORS["官方"],
                    wheels_dir=self._wdir, log=self._log, control=self.control,
                    prog=self._on_pip_prog)
                # 主动暂停/取消：不是失败，别走 sig_done 的「修复失败」分支
                if self.control is not None and self.control.stopped():
                    reason = self.control.reason or "pause"
                    if reason == "cancel":
                        freed = self._purge_partials()
                        self._log(f"已取消，临时文件已清理（{freed / 1048576:.1f}MB）")
                    else:
                        self._log("已暂停，已下载的部分已保留（继续时会接着下）")
                    self.sig_stopped.emit(self.idx, reason)
                    return
                variant = info.get("variant") or "cpu"
                # 失败/回退原因一起带出去：只报「torch cpu」等于什么都没说，
                # 客户看到的就是「又装了一遍 CPU 版」（2026-12-06）
                msg = f"torch {variant}"
                if info.get("reason"):
                    msg += f" · {info['reason']}"
                self.sig_done.emit(self.idx, bool(info.get("ok")), msg)
            else:
                self.sig_done.emit(self.idx, False, "该项不支持自动修复")
        except Exception as e:                       # noqa: BLE001
            self.sig_done.emit(self.idx, False, f"{type(e).__name__}: {e}")


class EnvPage(QWidget):
    # 线程安全日志：bk.create/restore 在工作线程里直接调 log，
    # QWidget 不能跨线程碰 → 经信号回主线程（auto connection 自动 queued）
    sig_log = Signal(str)

    def __init__(self, cfg, mainwin):
        super().__init__()
        self.cfg = cfg
        self.mainwin = mainwin
        self._worker = None
        self._task = None
        self._ctl = None        # 本次修复的暂停/取消信号（DownloadControl）
        self._paused = False    # 上次修复是「暂停」而非失败：入口按钮变成「继续修复」
        self._last_fix = (None, "")     # (检测项索引, 修复类型)，供继续修复用
        self._filling = False           # 列表填充中：抑制 selectionChanged 回调
        self._build()

    def _inst(self):
        return self.mainwin.current_inst()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self.tabs.addTab(self._tab_detect(), "环境检测")
        self.tabs.addTab(self._tab_snapshot(), "快照 / 备份")
        self.tabs.addTab(self._tab_deps(), "依赖管理")

    # ---------- 环境检测 ----------
    def _tab_detect(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(22, 18, 22, 18)
        v.setSpacing(10)
        bar = QHBoxLayout()
        self.lb_inst = QLabel()
        self.lb_inst.setStyleSheet("color:#9aa4b2;")
        bar.addWidget(self.lb_inst)
        bar.addStretch()
        # 「修复进度」入口：修复开始即出现（哪怕进度窗被「后台运行」关掉），
        # 完成后变成「修复完成 / 修复失败」，随时能把日志叫回来看
        self.b_fixview = QPushButton("修复进度")
        self.b_fixview.setVisible(False)
        self.b_fixview.setCursor(Qt.PointingHandCursor)
        self.b_fixview.setToolTip("重新打开修复进度窗口（后台安装仍在继续）")
        self.b_fixview.clicked.connect(self._show_fix_dlg)
        bar.addWidget(self.b_fixview)
        b_run = QPushButton("🔍 采集检测")
        b_run.setProperty("accent", True)
        b_run.clicked.connect(self._run_detect)
        bar.addWidget(b_run)
        v.addLayout(bar)

        # 检测项列表：和实例设置/系统设置一致，收进 1120 的居中内容列。
        # 1520 宽下 7 张卡片铺满整屏、右侧"未检测"贴着屏幕边，读起来很散（2026-11-08）
        body = QWidget()
        bv = QVBoxLayout(body)
        bv.setContentsMargins(0, 0, 0, 0)
        bv.setSpacing(8)

        self.rows = []   # (row_frame, state_label)
        # 第 3 项是「修复类型」：失败时该行右侧出现「修复」按钮，点了走 bootstrap
        # 的安装函数（None = 硬件/无需修复，不显示按钮）
        # 2026-12-03 客户反馈（AMD 780M）：第 3 项原来写死「PyTorch CUDA」，
        # AMD 机器上装的是 ROCm，标题/说明按实际后端动态换（见 _apply_backend）。
        CHECKS = [
            ("GIT", "检测 Git，插件安装/更新的基础设施", "git"),
            ("Python", "管理当前实例的 Python 运行环境", "python"),
            ("PyTorch", "深度学习框架的版本检测", None),
            (env_probe.accel_title(env_probe.CPU), env_probe.accel_desc(env_probe.CPU), "torch"),
            ("显卡", "检测显卡型号与显存", None),
            ("显卡驱动", env_probe.driver_desc(""), None),
            ("处理器 (CPU)", "处理器型号", None),
        ]
        self._fix_kinds = [c[2] for c in CHECKS]
        self.fix_btns = []
        self.row_titles = []      # 标题 label：第 3 项要按后端改名（CUDA / ROCm）
        self.row_descs = []       # 说明 label：同上
        self._backend = env_probe.CPU   # 当前识别的加速后端（修复窗口标题用）
        self._fixing = False      # 修复进行中：期间不重跑检测、不显示修复按钮
        self._fix_idx = None
        # 7 张检测卡：宽屏排两列（复用 comfyui_page 的 _FlowBox）。
        # 单列铺满 2280 时每张卡的"名称+说明"后面直接接"未检测"，中间空 1800px
        grid_host = _FlowBox()
        grid_host.TWO_COL_MIN = 1500
        grid_host._grid.setContentsMargins(0, 0, 0, 0)
        for name, desc, fix_kind in CHECKS:
            f = QFrame()
            f.setObjectName("CheckRow")
            f.setAttribute(Qt.WA_StyledBackground, True)   # 否则 QSS 圆角/填充不生效
            h = QHBoxLayout(f)
            h.setContentsMargins(14, 10, 14, 10)
            left = QVBoxLayout()
            t = QLabel(name);  t.setObjectName("RowTitle")
            d = QLabel(desc);  d.setObjectName("RowDesc")
            self.row_titles.append(t)
            self.row_descs.append(d)
            left.addWidget(t)
            left.addWidget(d)
            h.addLayout(left, 1)
            st = QLabel("未检测")
            st.setObjectName("CheckState")
            st.setProperty("state", "pend")
            h.addWidget(st)
            # 修复按钮：默认隐藏，检测失败且该项支持修复时才出现
            fb = QPushButton("修复")
            fb.setObjectName("FixBtn")
            fb.setCursor(Qt.PointingHandCursor)
            fb.setVisible(False)
            fb.clicked.connect(
                lambda _c=False, i=len(self.rows), k=fix_kind: self._start_fix(i, k))
            h.addWidget(fb)
            self.fix_btns.append(fb)
            grid_host.addWidget(f)
            self.rows.append(st)
        bv.addWidget(grid_host)   # 不给 stretch：给了会把卡片行拉高成 120px
        bv.addStretch()
        # 卡片列表类内容列 1600（第 3 版，同 comfyui_page 的理由）
        body.setMaximumWidth(2280)
        host = QWidget()
        hl = QHBoxLayout(host)
        hl.setContentsMargins(0, 0, 0, 0)
        # 中间体给大 stretch（不是 1）：两侧 1:1 时 body 只能分到 1/3 宽度，
        # 卡在 ~500px 反而更窄。50:1:1 让 body 先吃饱到 maxWidth，余量再对半补两侧。
        hl.addStretch(1)
        hl.addWidget(body, 50)
        hl.addStretch(1)
        v.addWidget(host, 1)
        return w

    def _set_state(self, i, text, ok):
        st = self.rows[i]
        st.setText(text[:60] or "-")
        st.setProperty("state", "ok" if ok else "fail")
        st.style().unpolish(st)
        st.style().polish(st)
        st.setToolTip(text)
        # 失败 + 该项支持修复 → 显示「修复」按钮（修复中不抢状态）
        if i < len(self.fix_btns):
            bt = self.fix_btns[i]
            bt.setVisible(bool(not ok and self._fix_kinds[i] and not self._fixing))
            bt.setEnabled(True)

    def _apply_backend(self, backend):
        """按实际加速后端改第 3 项的标题/说明（AMD → PyTorch ROCm）

        2026-12-03 客户反馈：AMD Radeon 780M 机器的检测名单里写着
        「PyTorch CUDA」，而该机器只有 ROCm 一条路，客户直接指出「应该显示
        ROCm，不是 CUDA」。标题只改这一项，索引不变（修复按钮绑的是索引）。
        """
        self._backend = str(backend or env_probe.CPU)
        if len(self.row_titles) > 3:
            self.row_titles[3].setText(T(env_probe.accel_title(self._backend)))
            self.row_descs[3].setText(T(env_probe.accel_desc(self._backend)))

    def _preset_titles(self):
        """按显卡厂商预置第 3/5 项的标题与说明（检测结果回来后以实际后端为准）"""
        try:
            from app.bootstrap import detect_gpu
            g = detect_gpu()
        except Exception:                       # noqa: BLE001
            return
        vendor = str(getattr(g, "vendor", "") or "")
        self._apply_backend(env_probe.backend_of_vendor(vendor))
        if len(self.row_descs) > 5:
            self.row_descs[5].setText(T(env_probe.driver_desc(vendor)))

    def _set_fixview(self, text, kind=""):
        """更新「修复进度」入口按钮（kind: "" / "success" / "danger"）"""
        b = getattr(self, "b_fixview", None)
        if b is None:
            return
        b.setText(text)
        for prop in ("success", "danger"):
            b.setProperty(prop, prop == kind)
        b.style().unpolish(b)
        b.style().polish(b)
        b.setVisible(bool(text))

    def _show_fix_dlg(self):
        """把后台运行中的修复窗口重新叫回来（2026-12-03 客户反馈）

        客户点「后台运行」后窗口消失，找不到安装进度，只能干等或强退。
        现在窗口只 hide 不销毁，这个入口负责 show + 置顶。
        """
        # 暂停态下这个按钮是「继续修复」：点它是重新起线程接着下，不只是打开窗口
        if self._paused and not self._fixing:
            self._resume_fix()
            return
        dlg = getattr(self, "_fix_dlg", None)
        if dlg is None:
            self.b_fixview.setVisible(False)
            return
        try:
            dlg.show()
            dlg.raise_()
            dlg.activateWindow()
        except RuntimeError:        # 底层对象已回收（正常流程不该发生）
            self._fix_dlg = None
            self.b_fixview.setVisible(False)

    def _on_fix_hidden(self):
        """窗口被「后台运行」收起：当场告诉用户进度没丢、从哪再打开"""
        try:
            from app.ui.toast import show_toast
            show_toast(
                self.window(),
                T("安装转到后台继续；环境检测页顶部的「修复进度」可随时再打开"),
                "info")
        except Exception:                       # noqa: BLE001
            pass

    def _on_fix_progress(self, pct, detail=""):
        # 进度窗被关到后台后，这个按钮是页面上唯一能看见「还在动」的地方
        try:
            self._set_fixview(f"⏳ {T('修复进度')} {int(pct)}%")
        except Exception:                       # noqa: BLE001
            pass

    # ---------- 一键修复 ----------
    def _start_fix(self, idx, kind, reuse_dlg: bool = False):
        """点「修复」→ 后台跑 bootstrap 的安装函数，进度刷到状态标签上

        reuse_dlg（2026-12-07）：窗口里的「再试一次」复用同一个窗口 —— 客户刚看
        完的日志不能因为重试就被清空，否则失败现场又没了。
        """
        if self._fixing:
            # 已在修复中：绝不起第二个线程（两个 pip 同时动同一个 site-packages
            # 会把环境装坏），只把进度窗口叫回来
            self._show_fix_dlg()
            return
        if self._paused and self._last_fix[0] == idx:
            # 上次是「暂停」而不是失败：再点修复 = 从断点接着下，别重开窗口丢日志
            self._resume_fix()
            return
        inst = self._inst()
        if not inst:
            QMessageBox.information(self, "ComfyHub", "请先添加实例")
            return
        if kind == "torch" and not inst.get("python_path"):
            QMessageBox.information(
                self, "ComfyHub",
                "该实例还没有配置 Python 路径，请先在「ComfyUI · 实例设置」里指定。")
            return
        self._fixing = True
        self._paused = False
        self._fix_idx = idx
        self._last_fix = (idx, kind)
        self._ctl = DownloadControl()
        self.fix_btns[idx].setEnabled(False)
        self.rows[idx].setText("修复中…")
        # 进度窗口：pip 输出逐行灌进去，用户能看见走到哪一步
        dlg = getattr(self, "_fix_dlg", None) if reuse_dlg else None
        if dlg is None:
            dlg = FixDialog(
                "正在修复：" + env_probe.fix_title(idx, self._backend), self)
            dlg.sig_hidden.connect(self._on_fix_hidden)
            dlg.sig_pause.connect(lambda: self._stop_fix("pause"))
            dlg.sig_cancel.connect(lambda: self._stop_fix("cancel"))
            dlg.sig_retry.connect(self._on_fix_retry)
            self._fix_dlg = dlg
            dlg.show()
        else:
            dlg.reset_running()      # 同一个窗口接着跑，之前的日志留着
            dlg.show()
        self._set_fixview("⏳ " + T("修复进行中"))
        self._launch_fix_worker(idx, kind, dlg)

    def _on_fix_retry(self):
        """修复窗口里的「再试一次」（2026-12-07 客户 780M 反馈缺这个出口）"""
        idx, kind = getattr(self, "_last_fix", (None, ""))
        if idx is None or self._fixing:
            return
        self._start_fix(idx, kind, reuse_dlg=True)

    def _launch_fix_worker(self, idx, kind, dlg):
        """起修复线程并接线（首次修复与「继续修复」共用）"""
        w = FixWorker(idx, kind, self._inst(), control=self._ctl)
        w.sig_log.connect(dlg.add)
        w.sig_log.connect(self._on_fix_log)
        w.sig_stage.connect(dlg.set_stage)
        w.sig_progress.connect(dlg.set_progress)
        w.sig_progress.connect(self._on_fix_progress)
        w.sig_done.connect(self._on_fix_done)
        w.sig_stopped.connect(self._on_fix_stopped)
        swap_worker(self, "_fix_worker", w)
        w.start()   # 2026-11-09 修：漏了这行 → 线程永不启动，对话框永停「1/5 准备 0%」

    def _stop_fix(self, reason):
        """用户按了「暂停」/「取消」：只发协作式信号，不 terminate 线程"""
        if not self._fixing or self._ctl is None:
            return
        self._ctl.stop(reason)

    def _resume_fix(self):
        """暂停后继续：同一个窗口、同一份日志，下载从断点接着走"""
        if self._fixing:
            return
        idx, kind = self._last_fix
        if idx is None:
            return
        if not self._inst():
            return
        self._paused = False
        self._fixing = True
        self._ctl = DownloadControl()
        self.fix_btns[idx].setEnabled(False)
        self.rows[idx].setText("修复中…")
        dlg = getattr(self, "_fix_dlg", None)
        if dlg is None:
            dlg = FixDialog("正在修复：" + env_probe.fix_title(idx, self._backend),
                            self)
            dlg.sig_hidden.connect(self._on_fix_hidden)
            dlg.sig_pause.connect(lambda: self._stop_fix("pause"))
            dlg.sig_cancel.connect(lambda: self._stop_fix("cancel"))
            self._fix_dlg = dlg
        dlg.reset_running()
        dlg.show()
        dlg.raise_()
        self._set_fixview("⏳ " + T("修复进行中"))
        self._launch_fix_worker(idx, kind, dlg)

    def _on_fix_stopped(self, idx, reason):
        """线程按请求停下：这是「主动暂停/取消」，不能说成修复失败"""
        self._fixing = False
        self._fix_idx = None
        self._paused = (reason == "pause")
        dlg = getattr(self, "_fix_dlg", None)
        if dlg is not None:
            dlg.mark_stopped(reason)
        if idx < len(self.fix_btns):
            self.fix_btns[idx].setEnabled(True)
        if reason == "pause":
            self.rows[idx].setText("已暂停（断点已保留）")
            self._set_fixview("▶ " + T("继续修复"))
        else:
            self.rows[idx].setText("已取消下载")
            self._set_fixview("❌ " + T("修复已取消"), "danger")

    def _on_fix_log(self, text):
        # torch 要下几个 GB，把最后一行进度顶到状态标签上，用户能看见动静
        if self._fix_idx is None:
            return
        lines = [l for l in (text or "").splitlines() if l.strip()]
        if not lines:
            return
        self.rows[self._fix_idx].setText(lines[-1][:60])

    def _on_fix_done(self, idx, ok, msg):
        self._fixing = False
        self._fix_idx = None
        self._paused = False
        dlg = getattr(self, "_fix_dlg", None)
        visible = bool(dlg is not None and dlg.isVisible())
        if dlg is not None:
            dlg.finish(ok, msg)
        if idx < len(self.fix_btns):
            self.fix_btns[idx].setEnabled(True)
        # 降级（ROCm 没装上、回退 CPU 版）既不是成功也不是失败：
        # 显示「✅ 修复完成」会让客户以为加速已启用，回列表一看还是修复按钮。
        degraded = bool(ok) and "torch cpu" in str(msg)
        # 入口按钮留在页面上：完成/失败都能点回去看完整日志
        if degraded:
            self._set_fixview("⚠️ " + T("已装 CPU 版（加速未启用）"), "danger")
        else:
            self._set_fixview(("✅ " + T("修复完成")) if ok else ("❌ " + T("修复失败")),
                              "success" if ok else "danger")
        name = env_probe.fix_title(idx, self._backend)
        if not ok:
            self.rows[idx].setText(f"修复失败：{msg}"[:60])
            QMessageBox.warning(self, "修复失败", str(msg)[:500])
        # 用户已经把进度窗关到后台 → 必须主动提示，别让他以为还在装
        if not visible:
            if degraded:
                body = (f"已装 CPU 版，加速未启用 —— 点「{T('修复进度')}」"
                        "看日志或重试")
            elif ok:
                body = f"修复完成 —— 点「{T('修复进度')}」查看日志"
            else:
                body = f"修复失败：{str(msg)[:60]}"
            if self.window().isVisible():
                try:
                    from app.ui.toast import show_toast
                    show_toast(self.window(), f"{name} {body}",
                               "info" if ok else "error")
                except Exception:               # noqa: BLE001
                    pass
            else:
                # 主窗已缩到托盘：托盘气泡才看得见
                fn = getattr(self.mainwin, "_notify", None)
                if callable(fn):
                    try:
                        fn(name, body, err=not ok)
                    except Exception:           # noqa: BLE001
                        pass
        # 成败都重跑一遍检测，把真实结果刷出来
        self._run_detect()

    def _run_detect(self):
        inst = self._inst()
        if not inst:
            QMessageBox.information(self, "ComfyHub", "请先添加实例")
            return
        if self._fixing:
            # 修复线程正在写 site-packages，此时并发探测 torch 会读到半装状态，
            # 测出「未安装 / 损坏」误导用户；装完会自动重测，这里只提示
            try:
                from app.ui.toast import show_toast
                show_toast(self.window(),
                           T("正在修复中，完成后会自动重新检测"), "info")
            except Exception:                   # noqa: BLE001
                pass
            return
        for st in self.rows:
            st.setText("检测中…")
            st.setProperty("state", "pend")
            st.style().unpolish(st)
            st.style().polish(st)
        # 标题先按显卡厂商预置（AMD → PyTorch ROCm），探测出 torch 实际后端
        # 后再由 sig_backend 校正（装有 CUDA 版的 AMD 机器以实际为准）
        self._preset_titles()
        w = DetectWorker(inst)
        w.sig_item.connect(self._set_state)
        w.sig_backend.connect(self._apply_backend)
        w.sig_done.connect(lambda: self.lb_inst.setText(
            f"{T('实例')}: {inst.get('name')} — {T('检测完成')} ✅"))
        swap_worker(self, "_worker", w)
        w.start()

    def on_show(self):
        self.lb_inst.setText(
            f"{T('实例')}: {self._inst().get('name')}" if self._inst() else "（未选择实例）")
        self._preset_titles()      # AMD 机器进页面就该看到「PyTorch ROCm」
        self._refresh_snapshots()

    def on_instance_changed(self):
        self.on_show()

    # ---------- 快照 / 备份 ----------
    def _tab_snapshot(self):
        """快照 / 备份页（2026-12-05 按客户反馈重做）

        客户原话「这个界面没用懂，而且没有删除的按钮」，所以这次改三件事：
          1. 顶部一条说明，把「环境备份」和「救援快照」的差别写在脸上；
          2. 创建区 / 操作区分成两行，破坏性按钮（还原/回滚/删除）单独一行且**按选中类型启用**，
             未选中时是灰的 —— 以前点了只弹「请选择一个[备份]行」，等于没反馈；
          3. 表格改 4 列（类型/时间/备注/大小），时间戳翻译成人能读的时间，并补上「删除」。
        原始名称不参与显示，统一存在时间列的 UserRole 里（还原/回滚/删除都读它，
        绝不靠显示文本反推 —— 备注里带下划线也不会解析错）。
        """
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(22, 18, 22, 18)
        v.setSpacing(10)

        # ① 概念说明条（灰色小字，允许换行；不挤压下方表格的 stretch）
        hint = QLabel(
            "环境备份 = 一份 pip 依赖清单 + 插件清单，用来按原版本重装依赖（重装耗时较长）。\n"
            "救援快照 = 当前插件的启停状态，回滚只切换启停，不删除任何插件文件。\n"
            "两类都只存清单，不复制模型和插件本体，所以体积很小、可以随便建。")
        hint.setObjectName("SnapHint")
        hint.setWordWrap(True)
        v.addWidget(hint)

        # ② 创建区：备注 + 两个「只记录、不破坏」的按钮
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.ed_label = QLineEdit()
        self.ed_label.setPlaceholderText("这次改了什么？可空，比如：装完 Impact Pack")
        self.ed_label.setMinimumWidth(300)
        self.ed_label.setMaximumWidth(360)
        b_backup = QPushButton("创建环境备份")
        b_backup.setProperty("accent", True)
        b_backup.setToolTip("记录 pip 依赖清单 + 插件清单（只存清单，几 KB）")
        b_backup.clicked.connect(self._create_backup)
        b_snap = QPushButton("创建救援快照")
        b_snap.setToolTip("记录当前插件的启停状态（只存清单，几 KB）")
        b_snap.clicked.connect(self._snapshot)
        # 输入框有 maximumWidth，多出来的宽度会被「可增长」的按钮平分 →
        # 两个按钮各变成 357px 的巨型色块（离屏截图实测）。钉死成自然宽度。
        for _b in (b_backup, b_snap):
            _b.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        bar.addWidget(self.ed_label, 0)
        bar.addWidget(b_backup)
        bar.addWidget(b_snap)
        bar.addStretch(1)
        v.addLayout(bar)

        # ③ 操作区：全部作用于「选中的一项」，未选中时禁用（不再点了才弹提示）
        ops = QHBoxLayout()
        ops.setSpacing(8)
        lb_ops = QLabel("对选中的一项")
        lb_ops.setStyleSheet("color:#7d8797;")
        self.b_restore = QPushButton("还原选中备份")
        self.b_restore.setProperty("danger", True)
        self.b_restore.setToolTip("按备份里的 pip 清单重装依赖（会联网下载，耗时较长）")
        self.b_restore.clicked.connect(self._restore)
        self.b_rb = QPushButton("回滚选中快照")
        self.b_rb.setProperty("danger", True)
        self.b_rb.setToolTip("把插件启停状态切回快照那一刻（不删文件）")
        self.b_rb.clicked.connect(self._rollback)
        self.b_delete = QPushButton("删除选中")
        self.b_delete.setProperty("danger", True)
        self.b_delete.setToolTip("永久删除这一项清单，不可恢复")
        self.b_delete.clicked.connect(self._delete_snapshot)
        ops.addWidget(lb_ops)
        ops.addWidget(self.b_restore)
        ops.addWidget(self.b_rb)
        ops.addWidget(self.b_delete)
        ops.addStretch(1)
        v.addLayout(ops)

        # ④ 空态提示：常驻控件，按有无条目 show/hide（比弹窗友好，也不会挡住表格）
        self.lb_empty = QLabel("还没有备份或快照。改环境前先建一份，出问题能一键退回。")
        self.lb_empty.setObjectName("SnapEmpty")
        self.lb_empty.setWordWrap(True)
        v.addWidget(self.lb_empty)

        # ⑤ 列表：类型 / 时间 / 备注 / 大小（原始名称 → 时间列 UserRole）
        self.tb = QTableWidget(0, 4)
        self.tb.setHorizontalHeaderLabels(["类型", "时间", "备注", "大小"])
        hh = self.tb.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Fixed)
        hh.setSectionResizeMode(1, QHeaderView.Fixed)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.Fixed)
        self.tb.setColumnWidth(0, 60)
        self.tb.setColumnWidth(1, 160)
        self.tb.setColumnWidth(3, 90)
        self.tb.setSelectionBehavior(QTableWidget.SelectRows)
        self.tb.setSelectionMode(QTableWidget.SingleSelection)
        self.tb.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tb.itemSelectionChanged.connect(self._on_sel_changed)
        v.addWidget(card_table(self.tb), 2)

        # 详情面板：选中行 → 展示事件 / 内核 / 插件版本 / 工作流 / 模型哈希
        self.detail = QTextBrowser()
        self.detail.setObjectName("SnapDetail")
        self.detail.setOpenExternalLinks(False)
        # 空态文案**只在这一处**：无选中时 _show_detail() 清空文档，
        # 由 placeholder 兜底显示（以前两处各写一句，i18n 只翻一处就露中文）
        self.detail.setPlaceholderText(
            T("选中上方条目查看环境详情（内核/插件/工作流/模型哈希）"))
        self.detail.setMaximumHeight(190)
        v.addWidget(self.detail)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setObjectName("LogConsole")
        self.sig_log.connect(self.log.appendPlainText)
        v.addWidget(self.log, 1)
        self._update_actions()      # 初始无选中 → 三个操作按钮全灰
        return w

    def _log(self, m):
        self.sig_log.emit(str(m))

    def _refresh_snapshots(self):
        """重建列表：类型 / 时间 / 备注 / 大小。

        名称与类型都塞进 UserRole：显示文本会被 i18n 与备注改写，反推必错。
        次数多也不读 meta.json（列表只看 stat 出来的大小），刷新是毫秒级。
        """
        inst = self._inst()
        rows = []
        if inst:
            try:
                bk = EnvBackup(inst["comfyui_path"], inst["python_path"])
                rs = Rescue(inst["comfyui_path"])
                for x in bk.list_backups():
                    rows.append(("备份", x, bk.size_of(x)))
                for x in rs.list_snapshots():
                    rows.append(("快照", x, rs.size_of(x)))
            except Exception:                       # noqa: BLE001
                rows = []                           # 目录不可读：当空列表，不弹窗打断
        self._filling = True                        # 填表期间抑制 selection 回调
        try:
            self.tb.clearSelection()
            self.tb.setCurrentCell(-1, -1)
            self.tb.setRowCount(len(rows))
            for i, (kind, name, size) in enumerate(rows):
                # 显示文本走 T()（英文界面不能露「备份/快照」），
                # UserRole 里存**中文** kind —— _row_info 优先读它，比较逻辑不受语言影响
                it_kind = QTableWidgetItem(T(kind))
                it_kind.setData(Qt.UserRole, kind)
                it_time = QTableWidgetItem(_fmt_ts(name))
                it_time.setData(Qt.UserRole, name)  # 原始名称：还原/回滚/删除的唯一来源
                it_note = QTableWidgetItem(_note_of(name))
                it_size = QTableWidgetItem(_fmt_size(size))
                it_size.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.tb.setItem(i, 0, it_kind)
                self.tb.setItem(i, 1, it_time)
                self.tb.setItem(i, 2, it_note)
                self.tb.setItem(i, 3, it_size)
        finally:
            self._filling = False
        self._sync_empty(len(rows))
        self._show_detail()
        self._update_actions()

    def _sync_empty(self, n: int = -1):
        """空态提示条：0 条才显示"""
        if n < 0:
            n = self.tb.rowCount()
        self.lb_empty.setVisible(n == 0)

    def _row_info(self, row: int):
        """(类型, 原始名称)；无选中 / 行数据缺失返回 (None, None)"""
        if row is None or row < 0 or row >= self.tb.rowCount():
            return None, None
        it_kind = self.tb.item(row, 0)
        it_name = self.tb.item(row, 1)
        if it_kind is None or it_name is None:
            return None, None
        kind = it_kind.data(Qt.UserRole) or it_kind.text()
        name = it_name.data(Qt.UserRole)
        if not kind or not name:
            return None, None
        return kind, name

    def _selected(self, kind):
        k, name = self._row_info(self.tb.currentRow())
        return name if (name and k == kind) else None

    def _on_sel_changed(self):
        """选中行变化：详情面板 + 操作按钮启用态一起刷新"""
        if getattr(self, "_filling", False):
            return
        self._show_detail()
        self._update_actions()

    def _update_actions(self):
        """按选中行类型决定按钮可用性：
        备份 → 还原 / 删除；快照 → 回滚 / 删除；没选中 → 全禁用。"""
        kind, name = self._row_info(self.tb.currentRow())
        has = bool(name)
        self.b_restore.setEnabled(has and kind == "备份")
        self.b_rb.setEnabled(has and kind == "快照")
        self.b_delete.setEnabled(has)

    def _show_detail(self):
        """选中行 → 下方详情面板（内核版本/插件版本/工作流/模型哈希）"""
        kind, name = self._row_info(self.tb.currentRow())
        if not name:
            # 清空文档让 placeholder 显示：空态文案只维护一份（上面 setPlaceholderText 那处），
            # 这里再写一句中文 HTML 的话，英文模式就会漏翻（QA 巡检抓到过）。
            self.detail.setHtml("")
            return
        inst = self._inst()
        if not inst:
            return
        try:
            if kind == "备份":
                meta = EnvBackup(inst["comfyui_path"],
                                 inst["python_path"]).load_meta(name)
            else:
                meta = Rescue(inst["comfyui_path"]).load_meta(name)
        except Exception as e:                      # noqa: BLE001
            self.detail.setHtml(f"<i>读取详情失败: {e}</i>")
            return
        self.detail.setHtml(_render_meta(kind, name, meta))

    def _create_backup(self):
        inst = self._inst()
        if not inst:
            return
        bk = EnvBackup(inst["comfyui_path"], inst["python_path"])
        self._task = _RunTask(lambda: bk.create(self.ed_label.text().strip(),
                                                log=self._log))
        # create 内部已 log"备份完成"，此处只刷新列表
        self._task.sig_done.connect(lambda name: self._refresh_snapshots())
        self._task.sig_err.connect(lambda e: (self._log(f"备份失败: {e}"),
                                              self._refresh_snapshots()))
        self._task.start()

    def _snapshot(self):
        inst = self._inst()
        if not inst:
            return
        rs = Rescue(inst["comfyui_path"])
        # manifest 含模型 sha256（大模型首次采集要十几秒）→ 走工作线程防卡 UI
        self._task = _RunTask(lambda: rs.snapshot(log=self._log,
                                                  event="手动创建"))
        self._task.sig_done.connect(lambda _ts: self._refresh_snapshots())
        self._task.sig_err.connect(lambda e: (self._log(f"快照失败: {e}"),
                                              self._refresh_snapshots()))
        self._task.start()

    def _restore(self):
        name = self._selected("备份")
        if not name:
            QMessageBox.information(self, "ComfyHub", "请选择一个[备份]行")
            return
        r = QMessageBox.question(self, "还原", "将按备份重装 pip 依赖（耗时较长），继续？")
        if r != QMessageBox.Yes:
            return
        inst = self._inst()
        bk = EnvBackup(inst["comfyui_path"], inst["python_path"])
        self._task = _RunTask(lambda: bk.restore(name, log=self._log))
        self._task.sig_done.connect(lambda ok: (
            self._log(f"还原{'成功' if ok else '失败'}: {name}"),
            QMessageBox.information(self, "ComfyHub", "还原完成" if ok else "还原失败")))
        self._task.sig_err.connect(lambda e: (
            self._log(f"还原失败: {e}"),
            QMessageBox.information(self, "ComfyHub", f"还原失败: {e}")))
        self._task.start()

    def _rollback(self):
        name = self._selected("快照")
        if not name:
            QMessageBox.information(self, "ComfyHub", "请选择一个[快照]行")
            return
        r = QMessageBox.question(self, "救援回滚",
                                 "禁用快照后新装的插件并恢复启停状态（不删文件）。继续？")
        if r != QMessageBox.Yes:
            return
        inst = self._inst()
        ok, msg = Rescue(inst["comfyui_path"]).rollback(name, log=self._log)
        self._log(f"回滚{'完成' if ok else '失败'}: {msg}")
        self._refresh_snapshots()

    # ---- 删除（2026-12-05 新增：客户反馈「没有删除的按钮」）----
    def _confirm_delete(self, kind: str, when: str, size: str) -> bool:
        """删除二次确认；默认按钮固定为「取消」——回车不该删掉任何东西。

        正文给出类型 / 友好时间 / 大小，并说明删的只是清单：
        用户最怕的是「点删除会不会把我的插件和依赖也弄没」。
        """
        box = QMessageBox(QMessageBox.Question, T("删除"),
                          _kv(kind, when),
                          QMessageBox.Yes | QMessageBox.No, self)
        box.setInformativeText(
            _kv("大小", size) + "\n\n" +
            T("永久删除，不可恢复。删掉的是清单，不影响已装的插件和依赖。"))
        b_yes = box.button(QMessageBox.Yes)
        b_no = box.button(QMessageBox.No)
        if b_yes is not None:
            b_yes.setText(T("删除"))
        if b_no is not None:
            b_no.setText(T("取消"))
        box.setDefaultButton(QMessageBox.No)
        box.exec()
        return box.standardButton(box.clickedButton()) == QMessageBox.Yes

    def _delete_snapshot(self):
        """删除选中的那一项（只删一项，永远不提供「清空全部」）"""
        inst = self._inst()
        if not inst:
            return
        row = self.tb.currentRow()
        kind, name = self._row_info(row)
        if not name:
            QMessageBox.information(self, "ComfyHub", T("请先选中要删除的一行"))
            return
        it_time = self.tb.item(row, 1)
        it_size = self.tb.item(row, 3)
        when = it_time.text() if it_time is not None else name
        size = it_size.text() if it_size is not None else "—"
        if not self._confirm_delete(kind, when, size):
            return
        try:
            if kind == "备份":
                ok, msg = EnvBackup(inst["comfyui_path"],
                                    inst["python_path"]).delete(name,
                                                                log=self._log)
            else:
                ok, msg = Rescue(inst["comfyui_path"]).delete(name, log=self._log)
        except Exception as e:                      # noqa: BLE001
            ok, msg = False, str(e)
        if not ok:
            # 列表先对齐一次：删除失败最常见的原因是「别人已经删掉了」
            self._refresh_snapshots()
            # delete() 的失败原因可能是「删除失败：<系统异常>」（已带前缀）或
            # 「目标不存在/名称非法」（无前缀）。先剥前缀再拼，既避免
            # 「删除失败：删除失败：…」的双前缀，也能让前缀跟着语言走。
            reason = str(msg or "")
            pre = "删除失败："
            if reason.startswith(pre):
                reason = reason[len(pre):]
            QMessageBox.warning(self, "ComfyHub", T(pre) + T(reason))
            return
        self._refresh_snapshots()                   # delete() 已 log「已删除…」




# ================= 依赖管理（对标管理大师 deps 管理） =================


    def _tab_deps(self):
        """依赖管理 tab（对标管理大师依赖管理）"""
        w = QWidget()
        v = QVBoxLayout(w)
        bar = QHBoxLayout()
        b_detect = QPushButton("📦 依赖检测")
        b_detect.setProperty("accent", True)
        b_detect.clicked.connect(self._deps_detect)
        b_pdep = QPushButton("🔍 插件依赖自检")
        b_pdep.setToolTip("扫 custom_nodes 各插件的 requirements.txt，"
                          "找出没装上的包（插件报 ModuleNotFoundError / 工作流 400 的根因）")
        b_pdep.clicked.connect(self._plugin_deps_check)
        b_install = QPushButton("➕ 安装新依赖")
        b_install.setProperty("success", True)
        b_install.clicked.connect(self._deps_install)
        self.ed_pkg_kw = QLineEdit()
        self.ed_pkg_kw.setPlaceholderText("🔍 搜索已装依赖…")
        self.ed_pkg_kw.textChanged.connect(lambda _t: self._deps_filter())
        bar.addWidget(b_detect)
        bar.addWidget(b_pdep)
        bar.addWidget(b_install)
        bar.addWidget(self.ed_pkg_kw, 1)
        v.addLayout(bar)

        self.deps_log = QPlainTextEdit()
        self.deps_log.setReadOnly(True)
        self.deps_log.setObjectName("LogConsole")
        self.deps_log.setPlaceholderText("依赖检测/安装日志…")
        self.deps_log.setMaximumHeight(130)
        v.addWidget(self.deps_log)

        self.tb_deps = QTableWidget(0, 3)
        self.tb_deps.setHorizontalHeaderLabels(["依赖名", "版本号", "操作"])
        self.tb_deps.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tb_deps.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tb_deps.setEditTriggers(QTableWidget.NoEditTriggers)
        v.addWidget(card_table(self.tb_deps), 1)

        hint = QLabel("首次加载需要点上方【依赖检测】；卸载前请先停止 ComfyUI。"
                      "插件节点报 ModuleNotFoundError 时，先跑【插件依赖自检】。")
        hint.setStyleSheet("color:#7d8797;")
        v.addWidget(hint)
        return w

    # ---- 插件依赖自检（2026-11-14）----
    def _plugin_deps_check(self):
        """扫 custom_nodes 的 requirements.txt，和实例解释器已装的包比对"""
        inst = self._inst()
        if not inst:
            QMessageBox.information(self, "ComfyHub", "请先选择实例")
            return
        if not inst.get("comfyui_path"):
            QMessageBox.information(self, "ComfyHub", "该实例还没有 ComfyUI 目录")
            return
        self._deps_log("正在扫描插件依赖（custom_nodes/*/requirements.txt）…")
        w = PluginScanWorker(inst)
        w.sig_done.connect(self._plugin_deps_done)
        swap_worker(self, "_pdep_scan_worker", w)
        w.start()

    def _plugin_deps_done(self, rows, installed, err):
        if err:
            self._deps_log("❌ 插件依赖自检失败：" + str(err))
            QMessageBox.warning(self, "ComfyHub", "自检失败：" + str(err))
            return
        s = plugin_deps.summarize(rows)
        if not s["plugins"]:
            self._deps_log("没有发现带 requirements.txt 的插件")
            QMessageBox.information(self, "ComfyHub",
                                    "custom_nodes 下没有带 requirements.txt 的插件")
            return
        self._deps_log(f"✅ 自检完成：{s['plugins']} 个插件，{s['bad']} 个缺依赖，"
                       f"共缺 {s['missing']} 个包")
        inst = self._inst()
        dlg = PluginDepsDialog(self, inst, rows, installed)
        dlg.sig_installed.connect(lambda: (self._deps_log("依赖有变化，重新拉取已装列表…"),
                                           self._deps_detect()))
        dlg.exec()

    # ---- 依赖管理逻辑 ----
    def _deps_log(self, m):
        self.deps_log.appendPlainText(str(m))

    def _deps_detect(self):
        inst = self._inst()
        if not inst:
            QMessageBox.information(self, "ComfyHub", "请先选择实例")
            return
        self._deps_log("正在检测已装依赖（pip list）…")
        w = PipListWorker(inst)
        w.sig_done.connect(self._deps_fill)
        swap_worker(self, "_pip_list_worker", w)
        w.start()

    def _deps_fill(self, pkgs, err):
        if err:
            self._deps_log(f"❌ 检测失败: {err}")
            return
        self._all_pkgs = pkgs
        self._deps_log(f"✅ 检测完成，共 {len(pkgs)} 个依赖")
        self._deps_render()

    def _deps_render(self):
        kw = self.ed_pkg_kw.text().strip().lower()
        self.tb_deps.setRowCount(0)
        for name, ver in getattr(self, "_all_pkgs", []):
            if kw and kw not in name.lower():
                continue
            r = self.tb_deps.rowCount()
            self.tb_deps.insertRow(r)
            self.tb_deps.setItem(r, 0, QTableWidgetItem(name))
            self.tb_deps.setItem(r, 1, QTableWidgetItem(ver))
            b = QPushButton("卸载")
            b.setStyleSheet("color:#e8635a; border:none; background:transparent;")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _c=False, n=name: self._deps_uninstall(n))
            self.tb_deps.setCellWidget(r, 2, b)

    def _deps_filter(self):
        self._deps_render()

    def _deps_uninstall(self, name):
        inst = self._inst()
        if not inst:
            return
        if self.mainwin.procs.is_running(inst):
            QMessageBox.warning(self, "ComfyHub", "卸载依赖前请先停止 ComfyUI")
            return
        r = QMessageBox.question(self, "卸载依赖",
                                 f"确定卸载 {name} 吗？\n（部分插件依赖它可能报错）")
        if r != QMessageBox.Yes:
            return
        self._deps_log(f"卸载 {name} …")
        w = PipOpWorker(inst["python_path"], ["uninstall", "-y", name])
        w.sig_log.connect(self._deps_log)
        w.sig_done.connect(
            lambda ok: (self._deps_log("✅ 卸载完成" if ok else "❌ 卸载失败"),
                        self._deps_detect()))
        swap_worker(self, "_deps_op_worker", w)
        w.start()

    def _deps_install(self):
        inst = self._inst()
        if not inst:
            QMessageBox.information(self, "ComfyHub", "请先选择实例")
            return
        mirror = "https://mirrors.aliyun.com/pypi/simple/"
        dlg = DepsDialog(self, mirror)
        dlg.sig_install.connect(lambda args: self._deps_run_install(inst, args))
        dlg.exec()

    def _deps_run_install(self, inst, args):
        if args and args[0] == "__RUN_PY__":
            # 通过 Python 文件安装（运行脚本）
            script = args[1]
            self._deps_log(f"运行脚本 {script} …")
            # 直接 run python 脚本
            w = _RunTask(
                lambda: sub_run([inst["python_path"], script],
                                capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=3600))
            w.sig_done.connect(
                lambda r: self._deps_log("脚本输出尾: "
                                         + ((r.stdout or r.stderr or "")[-300:] if hasattr(r, "stdout") else str(r))))
            w.sig_err.connect(lambda e: self._deps_log(f"❌ 脚本执行失败: {e}"))
            swap_worker(self, "_deps_op_worker", w)
            w.start()
            return
        w = PipOpWorker(inst["python_path"], args)
        w.sig_log.connect(self._deps_log)
        w.sig_done.connect(
            lambda ok: (self._deps_log("✅ 安装完成" if ok else "❌ 安装失败"),
                        self._deps_detect()))
        swap_worker(self, "_deps_op_worker", w)
        w.start()

class PipListWorker(QThread):
    """pip list 后台检测"""
    sig_done = Signal(list, str)

    def __init__(self, inst, parent=None):
        # ⚠️ 必须显式收 inst：QThread.__init__(dict) 会直接 TypeError
        super().__init__(parent)
        self._inst = inst

    def run(self):
        inst = self._inst_ref()
        try:
            r = sub_run([inst["python_path"], "-m", "pip", "list",
                         "--format=freeze", "--disable-pip-version-check"],
                        capture_output=True, text=True, timeout=300)
            pkgs = []
            for ln in (r.stdout or "").splitlines():
                if "==" in ln:
                    name, ver = ln.split("==", 1)
                    pkgs.append((name.strip(), ver.strip()))
            self.sig_done.emit(pkgs, "")
        except Exception as e:
            self.sig_done.emit([], str(e))

    _inst = None
    def _inst_ref(self):
        return self._inst


class PipOpWorker(QThread):
    """通用 pip 操作（安装/卸载），日志实时回调"""
    sig_log = Signal(str)
    sig_done = Signal(bool)

    def __init__(self, python_exe, args, timeout=7200):
        super().__init__()
        self.python_exe = python_exe
        self.args = args
        self.timeout = timeout

    def run(self):
        self.sig_log.emit("$ " + " ".join([self.python_exe] + self.args[:14]))
        try:
            r = sub_run([self.python_exe, "-m", "pip"] + self.args,
                        capture_output=True, text=True, encoding="utf-8",
                        errors="replace", timeout=self.timeout)
        except Exception as e:
            self.sig_log.emit(f"❌ 异常: {e}")
            self.sig_done.emit(False)
            return
        tail = [ln for ln in ((r.stdout or "") + (r.stderr or "")).splitlines()
                if "[safe-delete]" not in ln and ln.strip()]
        for ln in tail[-15:]:
            self.sig_log.emit("  " + ln[:160])
        self.sig_done.emit(r.returncode == 0)

COMMON_DEPS = [
    ("opencv-python", "图像处理（很多插件需要）"),
    ("rembg", "AI 抠图"),
    ("mediapipe", "人体/人脸关键点检测"),
    ("onnxruntime-gpu", "ONNX 推理（GPU）"),
    ("insightface", "人脸识别（IPAdapter/InstantID 用）"),
    ("huggingface_hub", "HF 模型下载工具"),
    ("comfyui-frontend-package", "ComfyUI 前端包（更新界面）"),
    ("scipy", "科学计算"),
]


# ---------------- 插件依赖自检（2026-11-14） ----------------
class PluginScanWorker(QThread):
    """扫 custom_nodes 各插件 requirements.txt，与实例解释器已装包比对"""
    sig_done = Signal(list, dict, str)      # (rows, installed, err)

    def __init__(self, inst, parent=None):
        super().__init__(parent)
        self._inst = inst

    def run(self):
        try:
            py = self._inst.get("python_path") or ""
            if not os.path.isfile(py):
                self.sig_done.emit([], {}, "解释器不存在：" + str(py))
                return
            installed = plugin_deps.installed_packages(py)
            rows = plugin_deps.scan(self._inst.get("comfyui_path") or "", installed)
            self.sig_done.emit(rows, installed, "")
        except Exception as e:                     # 线程里绝不能抛出去
            self.sig_done.emit([], {}, str(e))


class PluginInstallWorker(QThread):
    """按插件补装缺失依赖（2026-11-22 改成流式输出）

    两条保护（缺一条都可能把环境改坏）：
      · 每行只带「确实没装的包」→ 不会去动已装包；
      · 全局 -c 约束文件把当前所有已装版本钉死 → pip 只能找不冲突的版本，
        找不到就报错，而不是把 transformers / huggingface_hub 悄悄降级。

    2026-11-22 用户报障「补装卡住、日志空白」：旧实现是
    `capture_output=True` 一次读完，pip 的全部输出被吞到进程退出才吐 8 行，
    于是「解析依赖 20 分钟」和「2 秒就失败」在界面上一模一样。
    现在逐行流式吐 + 三档时间判定（见 plugin_deps.run_pip_stream），
    并且随时可以取消（pip 进程树一起杀，不留后台任务）。
    """
    sig_log = Signal(str)
    sig_state = Signal(str)                  # "idle" / "" → 对话框换按钮文案
    sig_done = Signal(list, str)             # (仍导不进来的包, err)

    def __init__(self, python_exe, rows, installed, mirror="", parent=None):
        super().__init__(parent)
        self.python_exe = python_exe
        self.rows = rows
        self.installed = installed
        self.mirror = mirror
        self._cancel = False

    # ---- 外部控制 ----
    def cancel(self):
        """请求终止（pip 进程树会被强杀，不会留后台任务）"""
        self._cancel = True

    def cancelled(self) -> bool:
        return self._cancel

    def run(self):
        import tempfile
        tmp = tempfile.mkdtemp(prefix="ch_pdep_")
        failed, aborted = [], False
        try:
            cons = plugin_deps.write_constraints(
                self.installed, os.path.join(tmp, "constraints.txt"))
        except Exception as e:
            self.sig_done.emit([], "写约束文件失败：" + str(e))
            return
        n_pkg = sum(len(r["missing"]) for r in self.rows)
        self.sig_log.emit("== 开始：%d 个插件 / %d 个包（镜像 %s）"
                          % (len(self.rows), n_pkg, self.mirror or "官方"))
        for i, r in enumerate(self.rows):
            if self.cancelled():
                aborted = True
                self.sig_log.emit("⏹ 已终止：后续插件未处理")
                break
            text, base, special = plugin_deps.build_requirements([r])
            if base:
                self.sig_log.emit("   跳过底座包（由 ComfyHub 管，装了可能毁 torch）："
                                  + "、".join(base))
            if special:
                self.sig_log.emit("   需手工安装：" + "；".join(special)[:160])
            if not text.strip():
                continue
            self.sig_log.emit("== %s：补装 %d 个包" % (r["name"], len(r["missing"])))
            req = os.path.join(tmp, "req_%d.txt" % i)
            with open(req, "w", encoding="utf-8") as f:
                f.write(text)
            args = plugin_deps.install_args(req, cons, self.mirror)
            res = plugin_deps.run_pip_stream(
                self.python_exe, args,
                on_line=lambda ln: self.sig_log.emit("   " + str(ln)[:200]),
                on_state=lambda st: self.sig_state.emit(str(st)),
                cancelled=self.cancelled)
            self.sig_state.emit("")
            if res["cancelled"]:
                aborted = True
                failed.append(r["name"])
                self.sig_log.emit("⏹ %s 的补装被取消（pip 进程已终止）" % r["name"])
                break
            if res["idle"]:
                failed.append(r["name"])
                self.sig_log.emit("   ⚠️ %s 连续 %d 分钟没有任何输出，已中止"
                                  % (r["name"], plugin_deps.IDLE_KILL // 60))
                self.sig_log.emit("      → 多为依赖回溯打转或没有 Windows 轮子，"
                                  "可在插件目录里手动 pip install 再看报错")
                continue
            if res["timeout"]:
                failed.append(r["name"])
                self.sig_log.emit("   ⚠️ %s 超过 %d 分钟总时长，已中止"
                                  % (r["name"], plugin_deps.PLUGIN_TIMEOUT // 60))
                continue
            if res["code"] != 0:
                failed.append(r["name"])
                self.sig_log.emit("   ⚠️ %s 有包没装上（多为没有 Windows 轮子，"
                                  "其余插件继续）" % r["name"])
            else:
                self.sig_log.emit("   ✅ %s 完成" % r["name"])

        names = sorted({m["name"] for r in self.rows for m in r["missing"]})
        bad = []
        if names and not aborted:
            self.sig_log.emit("正在校验（逐个 import）…")
            try:
                bad = plugin_deps.verify(self.python_exe, names)
            except Exception as e:
                self.sig_done.emit([], "校验失败：" + str(e))
                return
        # 取消/中止/失败之后：跑一次 pip check，把半装的包列出来。
        # 只提示不自动回滚 —— 自动卸包比半装更容易连带弄坏别的插件。
        if failed or aborted:
            self.sig_log.emit("正在检查环境完整性（pip check）…")
            problems = plugin_deps.pip_check(self.python_exe)
            if problems:
                self.sig_log.emit("⚠ 以下包互相冲突（只提示，不自动回滚）：")
                for p in problems[:8]:
                    self.sig_log.emit("   " + p)
                self.sig_log.emit("   → 前往「依赖管理」按需卸载/重装，再复核")
            else:
                self.sig_log.emit("   ✅ 环境依赖关系正常（pip check 通过）")
        err = ""
        if bad:
            err = "以下包仍然导不进来：" + "、".join(bad[:8])
        elif failed:
            err = "有 %d 个插件没装全：%s" % (len(failed), "、".join(failed[:6]))
        self.sig_done.emit(bad, err)



class DepsDialog(QDialog):
    """安装新依赖：六种方式标签页（对标管理大师安装弹窗）"""
    sig_install = Signal(list)   # pip args

    def __init__(self, parent, mirror):
        super().__init__(parent)
        self.setWindowTitle("安装新依赖")
        self.resize(640, 420)
        self.mirror = mirror
        v = QVBoxLayout(self)
        self.tw = QTabWidget()
        v.addWidget(self.tw, 1)
        tip = QLabel("💡 温馨提示：可在【系统设置】切换国内镜像，提高安装速度！")
        tip.setStyleSheet("color:#4cd47c; background:rgba(76,212,124,.08);"
                          "border-radius:4px; padding:8px;")
        v.addWidget(tip)
        hb = QHBoxLayout()
        hb.addStretch()
        b_ok = QPushButton("开始安装")
        b_ok.setProperty("accent", True)
        b_ok.clicked.connect(self._collect)
        b_cancel = QPushButton("关闭")
        b_cancel.clicked.connect(self.reject)
        hb.addWidget(b_cancel)
        hb.addWidget(b_ok)
        v.addLayout(hb)

        # tab1 包名
        w1 = QWidget(); f1 = QVBoxLayout(w1)
        self.ed_names = QLineEdit()
        self.ed_names.setPlaceholderText("输入依赖包名（空格分隔多个），如: opencv-python rembg")
        f1.addWidget(self.ed_names)
        f1.addWidget(QLabel("等价于 pip install <包名>，走国内镜像。"))
        self.tw.addTab(w1, "根据名字安装")

        # tab2 requirements.txt
        w2 = QWidget(); f2 = QVBoxLayout(w2)
        h2 = QHBoxLayout()
        self.ed_req = QLineEdit()
        self.ed_req.setPlaceholderText("requirements.txt 文件路径")
        b2 = QPushButton("浏览…")
        b2.clicked.connect(lambda: self.ed_req.setText(QFileDialog.getOpenFileName(
            self, "选择 requirements.txt", "", "requirements (*.txt)")[0]))
        h2.addWidget(self.ed_req, 1)
        h2.addWidget(b2)
        f2.addLayout(h2)
        f2.addWidget(QLabel("等价于 pip install -r <文件>，适合批量补依赖。"))
        self.tw.addTab(w2, "根据 requirements.txt 安装")

        # tab3 whl 轮子
        w3 = QWidget(); f3 = QVBoxLayout(w3)
        h3 = QHBoxLayout()
        self.ed_whl = QLineEdit()
        self.ed_whl.setPlaceholderText("浏览轮子文件（.whl），如 torch-2.10.0+cu130-....whl")
        b3 = QPushButton("浏览 .whl")
        b3.clicked.connect(lambda: self.ed_whl.setText(QFileDialog.getOpenFileName(
            self, "选择 wheel 文件", "", "wheel (*.whl)")[0]))
        h3.addWidget(self.ed_whl, 1)
        h3.addWidget(b3)
        f3.addLayout(h3)
        f3.addWidget(QLabel("适合离线安装大包（torch 等），不受网络影响。"))
        self.tw.addTab(w3, "安装轮子文件")

        # tab4 python 文件
        w4 = QWidget(); f4 = QVBoxLayout(w4)
        h4 = QHBoxLayout()
        self.ed_py = QLineEdit()
        self.ed_py.setPlaceholderText("Python 脚本路径（如 get-pip.py）")
        b4 = QPushButton("浏览…")
        b4.clicked.connect(lambda: self.ed_py.setText(QFileDialog.getOpenFileName(
            self, "选择 Python 文件", "", "Python (*.py)")[0]))
        h4.addWidget(self.ed_py, 1)
        h4.addWidget(b4)
        f4.addLayout(h4)
        f4.addWidget(QLabel("以当前实例解释器运行该脚本（等价 python <文件>）。"))
        self.tw.addTab(w4, "通过 Python 文件安装")

        # tab5 常用依赖
        w5 = QWidget(); f5 = QVBoxLayout(w5)
        self.ck_list = []
        for name, desc in COMMON_DEPS:
            ck = QCheckBox(f"{name} — {desc}")
            self.ck_list.append((ck, name))
            f5.addWidget(ck)
        scroll5 = QScrollArea()
        scroll5.setWidgetResizable(True)
        scroll5.setFrameShape(QFrame.NoFrame)
        scroll5.setWidget(w5)
        self.tw.addTab(scroll5, "常用依赖")

        # tab6 执行命令
        w6 = QWidget(); f6 = QVBoxLayout(w6)
        self.ed_cmd = QLineEdit()
        self.ed_cmd.setPlaceholderText("pip 子命令与参数，如: install numpy --upgrade")
        f6.addWidget(self.ed_cmd)
        f6.addWidget(QLabel("以 python -m pip <你输入的内容> 执行，熟练玩家用。"))
        self.tw.addTab(w6, "执行命令")

    def _collect(self):
        i = self.tw.currentIndex()
        if i == 0:
            names = self.ed_names.text().split()
            if not names:
                return
            self.sig_install.emit(["install", *names, "-i", self.mirror,
                                   "--no-warn-script-location"])
        elif i == 1:
            f = self.ed_req.text().strip()
            if f:
                self.sig_install.emit(["install", "-r", f, "-i", self.mirror,
                                       "--no-warn-script-location"])
        elif i == 2:
            f = self.ed_whl.text().strip()
            if f:
                self.sig_install.emit(["install", f, "--no-warn-script-location"])
        elif i == 3:
            f = self.ed_py.text().strip()
            if f:
                self.sig_install.emit(["__RUN_PY__", f])
        elif i == 4:
            names = [n for ck, n in self.ck_list if ck.isChecked()]
            if not names:
                return
            self.sig_install.emit(["install", *names, "-i", self.mirror,
                                   "--no-warn-script-location"])
        elif i == 5:
            cmd = self.ed_cmd.text().strip().split()
            if cmd:
                self.sig_install.emit(cmd)
        self.accept()


from PySide6.QtCore import QThread as _QThread, Signal as _Signal


class PluginDepsDialog(QDialog):
    """插件依赖自检结果 + 勾选补装（2026-11-14）

    起因：共享 Python 只装了 ComfyUI 本体的 requirements，插件自带的一律没装。
    表现是插件加载失败、节点不注册，提交工作流直接 HTTP 400，
    用户只看到「未知节点」完全看不出是缺依赖。
    """
    sig_installed = _Signal()          # 装完 → 让依赖管理页刷新已装列表

    def __init__(self, parent, inst, rows, installed):
        super().__init__(parent)
        self.inst = inst
        self.rows = rows
        self.installed = installed
        self._worker = None
        self._running = False
        self._starting = False          # 防重入：正在弹「停机/确认」过程
        self.setWindowTitle("插件依赖自检")
        self.resize(860, 600)
        v = QVBoxLayout(self)

        s = plugin_deps.summarize(rows)
        head_txt = (f"扫描到 {s['plugins']} 个带 requirements.txt 的插件，"
                    f"其中 <b>{s['bad']}</b> 个缺依赖，共缺 <b>{s['missing']}</b> 个包。")
        if s.get("broken"):
            head_txt += (f"　另有 <b style='color:#e05a5a'>{s['broken']}</b> 个插件"
                         f"目录不完整（补依赖修不好，需要重装插件）。")
        head = QLabel(head_txt)
        head.setTextFormat(Qt.RichText)
        head.setWordWrap(True)
        v.addWidget(head)

        heavy = [n for r in rows for n in r["heavy"]]
        hint = plugin_deps.heavy_hint(heavy)
        if hint:
            lb = QLabel("⚠ " + hint)
            lb.setStyleSheet("color:#e8a33d;")
            v.addWidget(lb)

        self.tb = QTableWidget(0, 4)
        self.tb.setHorizontalHeaderLabels(["补装", "插件", "缺失", "缺失的包"])
        hh = self.tb.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hh.setHighlightSections(False)
        self.tb.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tb.verticalHeader().setVisible(False)
        v.addWidget(card_table(self.tb), 1)
        self._fill()

        tip = QLabel(
            "· 只补「确实没装」的包；已装版本用约束文件钉死，不会把 torch / transformers 降级\n"
            "· torch、numpy 等底座包自动跳过（由 ComfyHub 按显卡统一管）\n"
            "· 标「需手工」的是 git 依赖，得在插件目录里手动装；没有 Windows 轮子的包会失败但其余继续\n"
            "· 标「目录不完整」的是插件没装好（缺 __init__.py），补依赖没用 —— 点该行「删除」后重装插件")
        tip.setStyleSheet("color:#7d8797; font-size:11px;")
        tip.setWordWrap(True)
        v.addWidget(tip)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setObjectName("LogConsole")
        self.log.setPlaceholderText("补装日志…")
        self.log.setMaximumHeight(150)
        v.addWidget(self.log)

        btns = QHBoxLayout()
        self.b_all = QPushButton("全选")
        self.b_none = QPushButton("全不选")
        self.b_all.clicked.connect(lambda: self._check_all(True))
        self.b_none.clicked.connect(lambda: self._check_all(False))
        self.b_go = QPushButton("补装选中")
        self.b_go.setProperty("accent", True)
        self.b_go.clicked.connect(self._on_go)
        b_close = QPushButton("关闭")
        b_close.clicked.connect(self.reject)
        btns.addWidget(self.b_all)
        btns.addWidget(self.b_none)
        btns.addStretch(1)
        btns.addWidget(b_close)
        btns.addWidget(self.b_go)
        v.addLayout(btns)

    # ---- 表格 ----
    def _fill(self):
        self.tb.setRowCount(0)
        for r in self.rows:
            n = self.tb.rowCount()
            self.tb.insertRow(n)
            broken = r.get("incomplete") or ""
            if broken:
                # 目录装坏了：勾选框换成「删除」，补依赖对这种情况无效
                b = QPushButton("删除")
                b.setToolTip("删除这个不完整的插件目录：\n%s\n\n%s" % (r["path"], broken))
                b.clicked.connect(lambda _c=False, row=r: self._remove_dir(row))
                b.setStyleSheet("padding:1px 8px; font-size:11px;")
                self.tb.setCellWidget(n, 0, b)
            else:
                it = QTableWidgetItem("")
                if r["missing"]:
                    it.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
                    it.setCheckState(Qt.Checked)
                else:
                    it.setFlags(Qt.NoItemFlags)
                self.tb.setItem(n, 0, it)
            self.tb.setItem(n, 1, QTableWidgetItem(r["name"]))
            if broken:
                cell = QTableWidgetItem("目录不完整")
                cell.setForeground(QColor("#e05a5a"))
                cell.setToolTip(broken)
                self.tb.setItem(n, 2, cell)
                cell2 = QTableWidgetItem(broken)
                cell2.setForeground(QColor("#e05a5a"))
                cell2.setToolTip("插件没装好，补依赖修不好：%s\n\n需要删除后重新安装该插件。"
                                 % broken)
                self.tb.setItem(n, 3, cell2)
                continue
            self.tb.setItem(n, 2, QTableWidgetItem(
                f"{len(r['missing'])}/{r['total']}" if r["missing"]
                else f"齐 ({r['total']})"))
            names = [m["name"] for m in r["missing"]]
            if r["special"]:
                names.append("需手工 " + str(len(r["special"])) + " 项")
            cell = QTableWidgetItem("、".join(names) or "—")
            cell.setToolTip("\n".join(
                [m["raw"] for m in r["missing"]] + (r["special"] or []))[:1500])
            self.tb.setItem(n, 3, cell)

    def _remove_dir(self, row):
        """删除一个不完整的插件目录（用户显式点「删除」才走这里）"""
        name, path = row.get("name") or "", row.get("path") or ""
        if not path or not os.path.isdir(path):
            QMessageBox.information(self, "ComfyHub", "目录已经不在了，刷新一下自检即可")
            self.rows = [x for x in self.rows if x.get("path") != path]
            self._fill()
            return
        mw = self.parent().mainwin if self.parent() is not None else None
        try:
            if mw is not None and mw.procs.is_running(self.inst):
                QMessageBox.warning(self, "ComfyHub", "先停止 ComfyUI 再删插件目录")
                return
        except Exception:
            pass
        if QMessageBox.question(
                self, "删除插件目录",
                "确定删除这个不完整的插件目录？\n\n%s\n%s\n\n%s\n\n"
                "删掉后 ComfyUI 不再加载它；需要用时重新装一遍插件。"
                % (name, path, row.get("incomplete") or "")) != QMessageBox.Yes:
            return
        try:
            shutil.rmtree(path)
        except Exception as e:
            QMessageBox.warning(self, "删除失败",
                                "%s\n\n（多半是被占用：先停止 ComfyUI 再试）" % e)
            return
        self.log.appendPlainText("🗑 已删除不完整目录：" + path)
        self.rows = [x for x in self.rows if x.get("path") != path]
        self._fill()

    def _check_all(self, on: bool):
        for i in range(self.tb.rowCount()):
            it = self.tb.item(i, 0)
            if it is not None and it.flags() & Qt.ItemIsUserCheckable:
                it.setCheckState(Qt.Checked if on else Qt.Unchecked)

    def _selected(self) -> list:
        out = []
        for i in range(self.tb.rowCount()):
            it = self.tb.item(i, 0)
            if it is not None and it.checkState() == Qt.Checked:
                out.append(self.rows[i])
        return out

    # ---- 补装 ----
    def _note(self, msg: str):
        """往日志写一行（日志是第一现场：到底动没动，第一行就要能回答）"""
        self.log.appendPlainText(msg)

    def _on_go(self):
        """同一个按钮两种身份：空闲时「补装选中」，运行时「取消并终止」"""
        if self._running:
            self._cancel_install()
        else:
            self._install()

    def _cancel_install(self):
        w = self._worker
        if w is None:
            return
        self.b_go.setEnabled(False)
        self.b_go.setText("正在终止…")
        self._note("⏹ 收到取消：正在终止 pip（进程树一起杀）…")
        try:
            w.cancel()
        except Exception as e:
            self._note("   取消失败：%s" % e)

    def _ensure_instance_stopped(self) -> bool:
        """实例在跑就先停下（2026-11-22 加一键处置）

        旧流程只弹「请先停止 ComfyUI」，用户关掉弹窗后界面回到原样、日志空白，
        看着就像"点了没反应"。现在直接给「停止并继续」，点完自动停机再补装。
        """
        mw = self.parent().mainwin if self.parent() is not None else None
        try:
            running = bool(mw is not None and mw.procs.is_running(self.inst))
        except Exception:
            return True
        if not running:
            return True
        box = QMessageBox(self)
        box.setWindowTitle("补装依赖")
        box.setIcon(QMessageBox.Warning)
        box.setText("ComfyUI 正在运行，pip 会去改被占用的文件，装一半就会失败。")
        box.setInformativeText("可以先由 ComfyHub 停止它，再继续补装。")
        b_stop = box.addButton("停止 ComfyUI 并继续", QMessageBox.AcceptRole)
        box.addButton("先不装", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not b_stop:
            self._note("未开始：ComfyUI 正在运行，你选择了先停止它再说")
            return False
        self._note("… 正在停止 ComfyUI")
        try:
            mw.procs.get(self.inst).stop()
        except Exception as e:
            self._note("   停止失败：%s" % e)
        import time as _t
        from PySide6.QtWidgets import QApplication as _QA
        t0 = _t.time()
        while True:
            try:
                if not mw.procs.is_running(self.inst):
                    break
            except Exception:
                break
            if _t.time() - t0 > 30:
                break
            _QA.processEvents()
            _t.sleep(0.2)
        try:
            still = mw.procs.is_running(self.inst)
        except Exception:
            still = False
        if still:
            self._note("未开始：等了 30 秒 ComfyUI 还没停下来，请手动停止后再补装")
            return False
        self._note("   ✅ 已停止，继续补装")
        return True

    def _install(self):
        # 防重入：_ensure_instance_stopped 里跑 processEvents 等停机，这期间用户
        # 还能点到「补装选中」，不加这个闸门会起两个 pip 同时改一个环境。
        if getattr(self, "_starting", False):
            return
        rows = self._selected()
        if not rows:
            self._note("未开始：没有勾选任何插件（缺依赖的行默认已勾选）")
            QMessageBox.information(self, "ComfyHub", "先勾选要补装的插件")
            return
        if self._worker is not None or self._running:
            self._note("未开始：上一次补装还在跑，等它结束（或点「取消并终止」）")
            return
        self._starting = True
        try:
            self._install_inner(rows)
        finally:
            self._starting = False

    def _install_inner(self, rows):
        if not self._ensure_instance_stopped():
            return
        heavy = [n for r in rows for n in r["heavy"]]
        n_pkg = sum(len(r["missing"]) for r in rows)
        msg = f"将补装 {len(rows)} 个插件的 {n_pkg} 个缺失包。"
        h = plugin_deps.heavy_hint(heavy)
        if h:
            msg += "\n\n" + h
        msg += "\n\n补装期间请不要启动 ComfyUI。开始吗？"
        if QMessageBox.question(self, "补装依赖", msg) != QMessageBox.Yes:
            self._note("未开始：你取消了本次补装")
            return
        from app.bootstrap import PYPI_MIRRORS
        mirror = PYPI_MIRRORS.get("阿里云", "")
        # 留痕在先：这几行写下去，日志第一行永远能回答「到底动没动」
        self.log.clear()
        self._note("已开始补装 %d 个插件的 %d 个包（镜像 %s）"
                   % (len(rows), n_pkg, "阿里云" if mirror else "官方"))
        self._running = True
        self.b_go.setText("取消并终止")
        # 先置灰：worker 吐第一行日志（证明真的跑起来了）才解锁成可取消。
        # 否则手快双击「补装选中」会变成「刚启动就被自己取消」。
        self.b_go.setEnabled(False)
        self.b_all.setEnabled(False)
        self.b_none.setEnabled(False)
        w = PluginInstallWorker(self.inst.get("python_path") or "",
                                rows, self.installed, mirror=mirror)
        w.sig_log.connect(self._on_worker_log)
        w.sig_state.connect(self._on_worker_state)
        w.sig_done.connect(self._done)
        swap_worker(self, "_pdep_worker", w)
        self._worker = w
        w.start()

    def _on_worker_log(self, text):
        self.log.appendPlainText(str(text))
        if self._running and not self.b_go.isEnabled():
            self.b_go.setEnabled(True)

    def _on_worker_state(self, st):
        """worker 报「没输出了」→ 把按钮解锁成可取消（不杀进程，可能只是在下大文件）"""
        if st == "idle" and self._running:
            self.b_go.setEnabled(True)
            self.b_go.setText("取消并终止")

    def _done(self, bad, err):
        self._worker = None
        self._running = False
        self.b_go.setText("补装选中")
        self.b_go.setEnabled(True)
        self.b_all.setEnabled(True)
        self.b_none.setEnabled(True)
        if err:
            self.log.appendPlainText("⚠ " + err)
            self.log.appendPlainText("→ 可在插件目录里手动 pip install 缺的包，或换镜像重试")
        else:
            self.log.appendPlainText("✅ 全部补齐，可以启动 ComfyUI 试跑工作流了")
        self.log.appendPlainText("（已让依赖列表刷新；可再点一次「插件依赖自检」复核）")
        self.sig_installed.emit()

    def reject(self):
        """运行中关窗：先请求终止并等线程收尾（否则 QThread 被析构会崩）"""
        if self._running and self._worker is not None:
            if QMessageBox.question(
                    self, "补装进行中",
                    "补装还没结束。关闭窗口会终止 pip 进程，已装的包保持原样。\n\n确定关闭？"
            ) != QMessageBox.Yes:
                return
            try:
                self._worker.cancel()
                if not self._worker.wait(8000):
                    self._note("pip 正在退出，请等几秒再关（已请求终止）")
                    return
            except Exception:
                pass
            self._running = False
        super().reject()


class _RunTask(_QThread):
    sig_done = _Signal(object)
    sig_err = _Signal(str)   # 异常独立通道：不再伪装成返回值（曾导致"失败"被当成功）

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.sig_done.emit(self.fn())
        except Exception as e:
            self.sig_err.emit(str(e))


# ---------- 详情渲染（备份/快照共用） ----------
# 备份名 `YYYYMMDD_HHMMSS[_备注]`、快照名 `YYYYMMDD_HHMMSS.json`（这是落盘规则，
# 不能改：老数据要能继续读）。列表里只把时间戳「翻译」成人能读的形式。
_TS_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})")


def _sep() -> str:
    """「标签：值」之间的分隔符：中文全角「：」/ 英文半角 ": "。

    英文界面不能出现全角标点（也不该出现全角空格），标点同样要跟着语言走。
    """
    return "：" if get_lang() != "en" else ": "


def _kv(key: str, value: str) -> str:
    """「标签：值」按当前语言拼（中文全角「：」/ 英文半角 ": "）。

    弹窗正文里的「备份：2026-11-08 16:15:29」「大小：3.4 MB」是动态串，
    整句查表永远查不到，只能把**标签**和**分隔符**分别本地化；
    否则英文界面会留下 `Size：3.4 MB` 这种混排（2026-12-05 QA 验收发现）。
    """
    return f"{T(key)}{_sep()}{value}"


def _count_label(key: str, n: int, extra: str = "") -> str:
    """「插件（3）」「模型（3，共 2.1 MB）」这类计数标题。

    中文用全角括号 + 全角逗号，英文用半角括号 + ", "——
    英文里出现「（3）」这种全角括号是明显的残留（2026-12-05 QA 验收）。
    """
    if get_lang() == "en":
        body = f"{n}, {extra}" if extra else str(n)
        return f"{T(key)} ({body})"
    body = f"{n}，{extra}" if extra else str(n)
    return f"{T(key)}（{body}）"


def _fmt_ts(name: str) -> str:
    """`20261108_161529` → `2026-11-08 16:15:29`。

    解析失败（手工建的目录、老命名、空名）原样返回，绝不因为一个怪名字让整页刷新炸掉。
    """
    s = name or ""
    m = _TS_RE.match(s)
    if not m:
        return s
    y, mo, d, h, mi, sec = m.groups()
    try:
        if not (1 <= int(mo) <= 12 and 1 <= int(d) <= 31
                and int(h) <= 23 and int(mi) <= 59 and int(sec) <= 59):
            return s                            # 20261399_999999 这种：原样显示
    except ValueError:
        return s
    return f"{y}-{mo}-{d} {h}:{mi}:{sec}"


def _note_of(name: str) -> str:
    """名称里的用户备注 = 时间戳之后的部分（没有则 `—`）。

    不能简单地取「第一个 _ 之后」：`20261108_161529` 里日期与时间之间也有下划线，
    那样会把 `161529` 当成备注。先剥时间戳前缀，再**只**剥「快照文件名」的
    `.json` 后缀 —— 判断条件是前缀剥完只剩 `.json` 本身。
    否则用户自己写的备注 `_v1.json` 会丢掉后缀变成 `v1`（2026-12-05 QA 验收发现）。
    """
    s = name or ""
    m = _TS_RE.match(s)
    rest = s[m.end():] if m else s
    rest = rest.lstrip("_")
    if m and rest.lower() == ".json":           # 纯时间戳快照文件：后缀属于文件名
        rest = ""
    elif not m and rest.lower().endswith(".json"):   # 无时间戳的手工文件：兜底剥后缀
        rest = rest[:-len(".json")]
    rest = rest.strip()
    return rest or "—"


def _fmt_size(n):
    """字节数 → 人读的大小。**小于 1KB 要显示 B**：

    以前一律走 `n/1024:.0f KB`，502 字节的备份会显示「0 KB」，
    删除确认框里等于告诉用户「这是空的」（2026-12-05 QA 验收发现）。
    """
    try:
        n = max(int(n or 0), 0)
    except (TypeError, ValueError):
        n = 0
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.2f} GB"
    if n >= 1024 ** 2:
        return f"{n / 1024 ** 2:.1f} MB"
    if n >= 1024:
        return f"{n / 1024:.0f} KB"
    return f"{n} B"


# 旧备份/快照（详情功能上线前创建）的说明整句：整段当一个词条，
# 不拆成碎片 —— 拆了以后英文语序没法拼（2026-12-05 QA 复验要求）
_OLD_ENTRY_HTML = ("<i>旧条目：创建于详情功能上线前，无环境清单记录。<br>"
                   "还原/回滚功能不受影响。</i>")


def _render_meta(kind: str, name: str, meta: "dict | None") -> str:
    """把环境清单 dict 渲染成详情面板 HTML

    两处取舍（2026-12-05）：
      1. kind 传进来是**中文**（调用方逻辑用它比较），标题处走 T()：
         英文界面下顶行不能只剩「备份」两个字。
      2. 标题里的 name 用**原始名称**（`20261205_234328_装完 Impact Pack`），
         不换成友好时间 —— 详情面板是排障视图，要能和磁盘上的目录名对上，
         换成 `2026-12-05 23:43:28` 反而没法反查。
    """
    title = f"{T(kind)} {name}"
    if not meta:
        return f"<b>{title}</b><br>" + T(_OLD_ENTRY_HTML)
    from html import escape as esc
    parts = [f"<b>{esc(title)}</b>"]
    ev = meta.get("event") or "—"
    created = meta.get("created") or ""
    # 事件值是 meta.json 里的系统枚举（tools.EVT_MANUAL / EVT_BEFORE_PLUGIN_INSTALL /
    # EVT_BEFORE_WORKFLOW_RUN），落盘是中文；显示时翻译，落盘不动（元数据格式不能改）。
    ev = T(ev) if isinstance(ev, str) else ev
    # 「事件：x　创建：y」：中文用全角空格分隔，英文用 " · "（全角空格也是全角标点）
    join = "　" if get_lang() != "en" else "  ·  "
    parts.append(_kv("事件", f"<b>{esc(ev)}</b>")
                 + (f"{join}{_kv('创建', esc(created))}" if created else ""))
    k = meta.get("kernel") or "?"
    # kernel 也是落盘值：instance.read_comfyui_version 在缺 comfyui_version.py 时
    # 返回中文「未知（无 comfyui_version.py）」，显示时翻译，落盘不动。
    parts.append(_kv("内核版本", f"<b>{esc(T(str(k)))}</b>"))
    # 插件
    plugs = meta.get("plugins") or []
    if plugs:
        rows = "".join(
            f"<tr><td>{esc(str(p.get('name', '?')))}</td>"
            f"<td>{esc(str(p.get('version') or '—'))}</td>"
            f"<td>{'✔ ' + T('启用') if p.get('enabled') else '✘ ' + T('禁用')}</td></tr>"
            for p in plugs)
        parts.append(f"{_count_label('插件', len(plugs))}{_sep()}"
                     f"<table cellspacing='0' width='100%'>{rows}</table>")
    else:
        parts.append(_kv("插件", T("无")))
    # 工作流
    wfs = meta.get("workflows") or []
    if wfs:
        # 顿号也是全角标点：英文改半角逗号 + 空格
        list_join = "、" if get_lang() != "en" else ", "
        parts.append(f"{_count_label('工作流', len(wfs))}{_sep()}" +
                     list_join.join(esc(w) for w in wfs))
    else:
        parts.append(_kv("工作流", T("无")))
    # 模型 + 哈希
    models = meta.get("models") or []
    if models:
        total = sum(m.get("size", 0) for m in models)
        rows = "".join(
            f"<tr><td>{esc(str(m.get('subdir', '')))}/{esc(str(m.get('name', '')))}</td>"
            f"<td>{_fmt_size(m.get('size', 0))}</td>"
            f"<td style='font-size:11px'>{esc(str(m.get('sha256', ''))[:16])}…</td></tr>"
            for m in models)
        # 「共 2.1 MB」整段走词条：英文是 "%s total"（语序相反），
        # 纯标签查表拼不出来，用 %s 模板键（词表里已有 `T("本地 · %s") % name` 的同类写法）
        total_s = _fmt_size(total)
        parts.append(f"{_count_label('模型', len(models), T('共 %s') % total_s)}"
                     f"{_sep()}<table cellspacing='0' width='100%'>{rows}</table>")
    else:
        parts.append(_kv("模型", T("无")))
    return "<br>".join(parts)
