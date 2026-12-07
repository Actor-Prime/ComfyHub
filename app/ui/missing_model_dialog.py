# -*- coding: utf-8 -*-
"""「检测到缺失模型」一键下载对话框（2026-12-06）

数据来源：`app.missing_watch` 解析 ComfyUI 报错拿到的可下载项（每个含 repo/path/
dest_name/size）。这里只负责三件事：让人看清缺什么、勾选要下哪个、下载时能取消。

下载走 `model_resolve.download_with_retry`（hf-mirror + ModelScope 双源、断点续传、
「有进展就重置」重试），落到 `<实例>/models/<subdir>/`，并按工作流要求的文件名落盘。
"""
import os
import time

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton,
    QVBoxLayout, QWidget,
)

from app.i18n import T


def human_size(n: int) -> str:
    """字节 → 人话（体积用来判断「要不要现在下」，精度到 0.1 就够）"""
    try:
        n = float(n or 0)
    except (TypeError, ValueError):
        return ""
    if n <= 0:
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return ""


class _DownWorker(QThread):
    """串行下载勾选项：一个失败不影响下一个，全部结束才发 finished_all"""
    sig_item_start = Signal(str)
    sig_progress = Signal(int, int)          # done, total（当前文件）
    sig_item_done = Signal(str, bool, str)   # file, ok, msg
    sig_log = Signal(str)

    def __init__(self, items: list, parent=None):
        super().__init__(parent)
        self.items = items
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        from app import model_resolve
        for it in self.items:
            if self._cancel:
                break
            name = it["file"]
            self.sig_item_start.emit(name)
            dest_dir = it["_dest_dir"]
            try:
                final = model_resolve.download_with_retry(
                    it["repo"], it["path"], dest_dir,
                    progress_cb=lambda d, t: self.sig_progress.emit(int(d), int(t)),
                    cancel_flag=lambda: self._cancel,
                    dest_name=it.get("dest_name") or "",
                    log=lambda m: self.sig_log.emit(str(m)))
                self.sig_item_done.emit(name, True, os.path.basename(final))
            except KeyboardInterrupt:
                self.sig_item_done.emit(name, False, T("已取消（.part 保留可续传）"))
                break
            except Exception as e:            # noqa: BLE001
                self.sig_item_done.emit(name, False, f"{type(e).__name__}: {e}")


class MissingModelDialog(QDialog):
    """缺模型 → 勾选 → 下载（取消 = 立刻停，已下的 .part 保留）"""

    def __init__(self, items: list, models_root: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(T("检测到缺失模型"))
        self._items = [dict(x) for x in items]
        self._models_root = models_root
        self._worker = None
        self._t0 = 0.0
        self.resize(620, 320)

        v = QVBoxLayout(self)
        v.setSpacing(8)
        tip = QLabel(T("ComfyUI 报了缺文件。勾选要下载的项，ComfyHub 走镜像下载到实例模型目录。"))
        tip.setWordWrap(True)
        v.addWidget(tip)

        self._rows = []
        host = QWidget()
        hv = QVBoxLayout(host)
        hv.setContentsMargins(0, 0, 0, 0)
        hv.setSpacing(4)
        for it in self._items:
            sub = it.get("subdir") or "checkpoints"
            dest = os.path.join(models_root, sub)
            it["_dest_dir"] = dest
            ok = bool(it.get("downloadable"))
            size = human_size(it.get("size") or 0)
            label = f"{it['file']}   →  models/{sub}"
            if size:
                label += f"（{size}）"
            if not ok:
                label += "  ·  " + T("未找到直链，需手动下载")
            cb = QCheckBox(label)
            cb.setChecked(ok)
            cb.setEnabled(ok)
            cb.setToolTip(dest)
            hv.addWidget(cb)
            self._rows.append((cb, it))
        hv.addStretch(1)
        v.addWidget(host, 1)

        self.lb_state = QLabel("")
        self.lb_state.setWordWrap(True)
        v.addWidget(self.lb_state)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.bar.setVisible(False)
        v.addWidget(self.bar)

        row = QHBoxLayout()
        row.addStretch(1)
        self.b_go = QPushButton(T("下载选中项"))
        self.b_go.clicked.connect(self._start)
        row.addWidget(self.b_go)
        self.b_close = QPushButton(T("取消"))
        self.b_close.clicked.connect(self._close)
        row.addWidget(self.b_close)
        v.addLayout(row)

    # ---------- 交互 ----------
    def _picked(self) -> list:
        return [it for cb, it in self._rows if cb.isChecked() and it.get("downloadable")]

    def _close(self):
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
            self.lb_state.setText(T("正在取消…（已下载部分保留，下次可续传）"))
            return
        self.reject()

    def _start(self):
        picked = self._picked()
        if not picked:
            self.lb_state.setText(T("没有勾选可下载的项"))
            return
        self.b_go.setEnabled(False)
        for cb, _ in self._rows:
            cb.setEnabled(False)
        self.bar.setVisible(True)
        self.bar.setValue(0)
        self._t0 = time.time()
        w = _DownWorker(picked, self)
        w.sig_item_start.connect(lambda n: self.lb_state.setText(T("正在下载：") + n))
        w.sig_progress.connect(self._on_progress)
        w.sig_item_done.connect(self._on_item_done)
        self._worker = w
        self._pending = [it["file"] for it in picked]
        w.start()

    def _on_progress(self, done: int, total: int):
        if total > 0:
            self.bar.setValue(min(1000, int(done * 1000 / total)))
            mb = done / 1048576
            tmb = total / 1048576
            speed = ""
            if self._t0:
                dt = max(0.5, time.time() - self._t0)
                speed = f"  {done / dt / 1048576:.1f} MB/s"
            self.lb_state.setText(f"{mb:.0f} / {tmb:.0f} MB{speed}")

    def _on_item_done(self, name: str, ok: bool, msg: str):
        if name in getattr(self, "_pending", []):
            self._pending.remove(name)
        self.lb_state.setText((T("完成：") if ok else T("失败：")) + f"{name} {msg}")
        if ok:
            self.bar.setValue(1000)
        if not getattr(self, "_pending", []):
            self._finish()

    def _finish(self):
        if self._worker is not None:
            self._worker.wait(2000)
            self._worker = None
        self.b_go.setEnabled(True)
        self.b_close.setText(T("关闭"))
        for cb, _ in self._rows:
            cb.setEnabled(bool(_.get("downloadable")))


def ask_and_download(items: list, models_root: str, parent=None) -> bool:
    """在 UI 线程弹对话框；返回是否真的打开过（False = 没有可下项，未弹）"""
    if not items:
        return False
    if not os.path.isdir(models_root):
        return False
    MissingModelDialog(items, models_root, parent).exec()
    return True
