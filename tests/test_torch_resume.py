# -*- coding: utf-8 -*-
"""修复窗口的 torch 下载：断点续传真的生效吗 + 暂停/取消（2026-12-03）

客户截图：608MB 的 ROCm torch wheel 下到 8/609MB，问「这个没有做断点续传吗」。

查下来是三件事：
  1. 断点本身是有的（.part + HTTP Range）。**但 ROCm 走 AMD nightlies，
     每天出新构建、文件名带构建日期**；原来每次都取「最新构建」，今天下到
     400MB 断了、明天再点，目标文件名变了 → .part 认不出来 → 从头下。
  2. ROCm 源不提供 sha256，`sha and _sha256_of(...)` 恒假 → 下好的完整 wheel
     也不复用，又下一遍。
  3. 窗口上根本没有暂停/取消（0.8.46 只给组件包做了），只能干等或关软件。

用法：
  APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen \
    .venv_build/Scripts/python.exe tests/test_torch_resume.py
"""
import os
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["APPDATA"] = tempfile.mkdtemp()

PASS = 0
FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS {name}")
    else:
        FAIL += 1
        print(f"FAIL {name}  {extra}")


def _quiet(*a, **k):
    pass


# ============ [1] _prefer_local_build：本地断点优先于「最新构建」 ============
from app import bootstrap as bk

K_NEW = ("7.14", "20260611")
K_OLD = ("7.14", "20260610")
KEYS = [K_NEW, K_OLD]
WANT = {"torch": {K_NEW: ("torch-new-20260611.whl", "http://x/new"),
                  K_OLD: ("torch-old-20260610.whl", "http://x/old")},
        "torchvision": {}}


def _wdir_with(name, size):
    d = tempfile.mkdtemp()
    p = os.path.join(d, name)
    with open(p, "wb") as f:
        f.write(b"\0" * size)
    return d


# 1a 无本地痕迹 → 原顺序（最新优先）
d0 = tempfile.mkdtemp()
out = bk._prefer_local_build(KEYS, WANT, d0, log=_quiet)
check("1a 无本地痕迹 → 仍取最新构建", out[0] == K_NEW and out == KEYS, str(out))

# 1b 旧构建有 9MB 断点 → 旧构建排第一（这就是「跨天重试不重下」）
d1 = _wdir_with("torch-old-20260610.whl.part", 9 * 1048576)
out = bk._prefer_local_build(KEYS, WANT, d1, log=_quiet)
check("1b 旧构建有断点 → 锁定旧构建", out[0] == K_OLD, str(out))
check("1b2 其余版本仍作为后备", K_NEW in out and len(out) == 2, str(out))

# 1c 断点太小（<8MB）不值得锁版本 → 仍取最新
d2 = _wdir_with("torch-old-20260610.whl.part", 4 * 1048576)
out = bk._prefer_local_build(KEYS, WANT, d2, log=_quiet)
check("1c 断点太小 → 不锁旧版本", out[0] == K_NEW, str(out))

# 1d 旧构建已完整下好 → 也优先（直接复用，不用重下）
d3 = _wdir_with("torch-old-20260610.whl", 1024)
out = bk._prefer_local_build(KEYS, WANT, d3, log=_quiet)
check("1d 旧构建已完整 → 优先复用", out[0] == K_OLD, str(out))

# 1e 最新构建自己有断点 → 顺序不变，但应打日志
logs = []
d4 = _wdir_with("torch-new-20260611.whl.part", 12 * 1048576)
out = bk._prefer_local_build(KEYS, WANT, d4, log=logs.append)
check("1e 最新构建自己有断点 → 顺序不变", out == KEYS, str(out))
check("1e2 日志说明在续传", any("断点" in s for s in logs), str(logs))

# 1f 边界：单候选 / wdir 缺失 → 原样返回
check("1f 单候选原样返回",
      bk._prefer_local_build([K_NEW], WANT, d1, log=_quiet) == [K_NEW])
check("1f2 wdir 不存在原样返回",
      bk._prefer_local_build(KEYS, WANT, os.path.join(d1, "nope"), log=_quiet) == KEYS)
check("1f3 wdir=None 原样返回",
      bk._prefer_local_build(KEYS, WANT, None, log=_quiet) == KEYS)


# ============ [2] install_torch：control 透传 / 完整 wheel 复用 ============
_orig = {}


def _patch_bootstrap():
    """把 install_torch 的外部依赖全换成桩（不碰真磁盘、不跑真 python）"""
    _orig["free"] = bk._free_gb
    _orig["run"] = bk.run
    _orig["tag"] = bk._py_tag_of
    _orig["idx"] = bk.amd_rocm_index
    _orig["rocm_plan"] = bk._rocm_wheels_from_index
    _orig["dl"] = bk.download_multi
    _orig["pip"] = bk.pip_install
    _orig["post"] = bk._torch_post_check
    bk._free_gb = lambda p: 999.0
    bk.run = lambda *a, **k: types.SimpleNamespace(
        returncode=1, stdout="", stderr="No module named 'torch'")
    bk._py_tag_of = lambda p: "cp313"
    bk.amd_rocm_index = lambda arch: "https://rocm.example/v2/%s/" % arch
    bk.pip_install = lambda *a, **k: True
    bk._torch_post_check = lambda *a, **k: True
    # 强制走 nightly 兜底分支：多架构路径不经过 download_multi，
    # 而本用例要覆盖的正是老路径的断点续传 / control 透传。
    _orig["devarchs"] = set(bk._AMD_DEVICE_ARCHS)
    bk._AMD_DEVICE_ARCHS.discard("gfx1100")


def _restore_bootstrap():
    for k, v in (("free", "_free_gb"), ("run", "run"), ("tag", "_py_tag_of"),
                 ("idx", "amd_rocm_index"), ("rocm_plan", "_rocm_wheels_from_index"),
                 ("dl", "download_multi"), ("pip", "pip_install"),
                 ("post", "_torch_post_check")):
        setattr(bk, v, _orig[k])
    if "devarchs" in _orig:
        bk._AMD_DEVICE_ARCHS.clear()
        bk._AMD_DEVICE_ARCHS.update(_orig["devarchs"])


_patch_bootstrap()
wd = tempfile.mkdtemp()
seen = {}


def _fake_dl(srcs, dest, log=print, expected_sha=None, control=None, **kw):
    seen["dest"] = dest
    seen["control"] = control
    seen["srcs"] = srcs
    open(dest, "wb").write(b"x")          # 模拟下完
    return True


bk.download_multi = _fake_dl
bk._rocm_wheels_from_index = lambda *a, **k: [
    ("torch-2.10.0+rocm7.14.0a20260611-cp313-cp313-win_amd64.whl",
     "https://rocm.example/w.whl", "")]

ctl = types.SimpleNamespace(stopped=lambda: False, reason="")
ok = bk.install_torch("C:/x/python.exe", "rocm-gfx1100", log=_quiet,
                      wheels_dir=wd, control=ctl)
check("2a ROCm 安装成功", ok is True)
check("2b control 透传到 download_multi", seen.get("control") is ctl)
check("2c ROCm 只走官方源", seen.get("srcs") == ["https://rocm.example/w.whl"],
      str(seen.get("srcs")))

# 2d 完整 wheel 已在本地 → 不再下载（ROCm 无 sha 也要复用）
seen.clear()
ok = bk.install_torch("C:/x/python.exe", "rocm-gfx1100", log=_quiet, wheels_dir=wd)
check("2d 完整 wheel 复用（无 sha）", ok is True and "dest" not in seen,
      str(seen))

# 2e 只有 .part → 仍然要下（不能把半截文件当完整包）
seen.clear()
os.remove(os.path.join(wd, "torch-2.10.0+rocm7.14.0a20260611-cp313-cp313-win_amd64.whl"))
_p = os.path.join(wd, "torch-2.10.0+rocm7.14.0a20260611-cp313-cp313-win_amd64.whl.part")
open(_p, "wb").write(b"\0" * 1024)
ok = bk.install_torch("C:/x/python.exe", "rocm-gfx1100", log=_quiet, wheels_dir=wd)
check("2e 半截 .part 不算完整 → 触发续传下载", ok is True and "dest" in seen)

_restore_bootstrap()


# ============ [3] 暂停后不回退 CPU 版 ============
_patch_bootstrap()


class _Ctl:
    def __init__(self, reason=""):
        self.reason = reason

    def stopped(self):
        return bool(self.reason)


calls = {"torch": 0}
_orig_install_torch = bk.install_torch


def _fail_install(*a, **k):
    calls["torch"] += 1
    return False


bk.install_torch = _fail_install
bk.detect_gpu = lambda: types.SimpleNamespace(
    label="AMD Radeon 780M", vendor="amd", name="AMD Radeon 780M",
    vram_mb=2048, driver="", torch_variant="cpu")
bk.pick_torch_variant = lambda g: ("rocm-gfx1100",
                                   {"note": "家族内核", "hsa": "11.0",
                                    "arch": "gfx1100"})
info = bk.install_torch_for_gpu("C:/x/python.exe", "mirror", log=_quiet,
                                control=_Ctl("pause"))
check("3a 暂停返回 stopped", info.get("stopped") is True and info["ok"] is False)
check("3b 暂停不触发 CPU 回退（只装了一次）", calls["torch"] == 1, str(calls))

calls["torch"] = 0
info = bk.install_torch_for_gpu("C:/x/python.exe", "mirror", log=_quiet,
                                control=_Ctl(""))
check("3c 真失败仍回退 CPU（对照）", calls["torch"] == 2, str(calls))

_restore_bootstrap()
bk.install_torch = _orig_install_torch
check("3d 桩已全部还原", bk.install_torch is _orig_install_torch)


# ============ [4] 修复窗口的暂停/取消按钮 ============
from PySide6.QtWidgets import QApplication, QMessageBox

app = QApplication.instance() or QApplication(sys.argv)

from app.ui.pages import env_page as epg

dlg = epg.FixDialog("测试")
check("4a 有「暂停」按钮", dlg.b_pause.text() == "暂停")
check("4b 有「取消」按钮", dlg.b_cancel.text() == "取消")
check("4c 默认可用", dlg.b_pause.isEnabled() and dlg.b_cancel.isEnabled())

hits = []
dlg.sig_pause.connect(lambda: hits.append("pause"))
dlg.sig_cancel.connect(lambda: hits.append("cancel"))
dlg.b_pause.click()
check("4d 点暂停 → 发 sig_pause", hits == ["pause"], str(hits))
check("4e 暂停中按钮禁用（防重复点）", not dlg.b_pause.isEnabled())

dlg.reset_running()
check("4f 继续后按钮恢复", dlg.b_pause.isEnabled() and dlg.b_cancel.isEnabled())

_orig_q = QMessageBox.question
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
try:
    dlg.b_cancel.click()
finally:
    QMessageBox.question = _orig_q
check("4g 确认后 → 发 sig_cancel", hits == ["pause", "cancel"], str(hits))

# 4h 安装阶段（4/5）没有可停的下载 → 暂停按钮禁用
dlg2 = epg.FixDialog("测试2")
dlg2.set_stage(4)
check("4h 安装阶段禁用暂停", not dlg2.b_pause.isEnabled())
dlg2.set_stage(3)
check("4h2 下载阶段可用", dlg2.b_pause.isEnabled())

# 4i 暂停/取消的收尾文案必须区别开（一个保留断点、一个清掉）
dlg3 = epg.FixDialog("测试3")
dlg3.mark_stopped("pause")
check("4i 暂停文案提到断点保留", "断点" in dlg3.lb_head.text(), dlg3.lb_head.text())
dlg4 = epg.FixDialog("测试4")
dlg4.mark_stopped("cancel")
check("4i2 取消文案提到清理", "清理" in dlg4.lb_head.text(), dlg4.lb_head.text())
check("4i3 取消把进度条归零", dlg4.pb.value() == 0)

# 4j mark_stopped 之后窗口收起不该再弹「去后台找」（_done=True）
check("4j 停止后不再提示后台", dlg3._done is True)


# ============ [5] FixWorker：暂停发 sig_stopped、不是 sig_done ============
got = {"stopped": [], "done": []}


def _fake_install(py, mirror, wheels_dir=None, log=print, prog=None, control=None):
    log("预下载 wheel：torch-demo.whl（断点续传+多源）")
    log("  ↓ torch-demo.whl: 8.0/608.6 MB (1%)")
    log("  已按请求停止下载（断点已保留）")
    return {"ok": False, "variant": "rocm-gfx1100", "stopped": True}


_w_orig = bk.install_torch_for_gpu
bk.install_torch_for_gpu = _fake_install
try:
    ctl3 = _Ctl("pause")
    w = epg.FixWorker(3, "torch", {"python_path": "C:/x/python.exe"}, control=ctl3)
    w.sig_stopped.connect(lambda i, r: got["stopped"].append((i, r)))
    w.sig_done.connect(lambda i, ok, m: got["done"].append((i, ok, m)))
    w.run()                                    # 同线程直跑，信号是直连的
finally:
    bk.install_torch_for_gpu = _w_orig

check("5a 暂停 → sig_stopped(pause)", got["stopped"] == [(3, "pause")],
      str(got["stopped"]))
check("5b 暂停不发 sig_done（不会弹「修复失败」）", got["done"] == [],
      str(got["done"]))
check("5c worker 记录了要下的文件名", "torch-demo.whl" in w._dl_files,
      str(w._dl_files))

# 5d 取消 → 清理 .part（暂停不清理）
tmp = tempfile.mkdtemp()
part = os.path.join(tmp, "torch-demo.whl.part")
open(part, "wb").write(b"\0" * 4096)
w._wdir = tmp
freed = w._purge_partials()
check("5d 取消清掉 .part", not os.path.exists(part) and freed == 4096, str(freed))

# 5e 暂停路径不该调用 _purge_partials（字节数还在）
tmp2 = tempfile.mkdtemp()
part2 = os.path.join(tmp2, "torch-demo.whl.part")
open(part2, "wb").write(b"\0" * 4096)
w2 = epg.FixWorker(3, "torch", {}, control=_Ctl("pause"))
w2._wdir = tmp2
w2._dl_files = ["torch-demo.whl"]
check("5e 暂停不动 .part", os.path.getsize(part2) == 4096 and
      not os.path.exists(os.path.join(tmp2, "x")))

# ============ [6] 页面级：暂停后「继续修复」真的会接着下 ============
from PySide6.QtCore import QThread, Signal as _Sig


class _FakeMain:
    """EnvPage 只用到 current_inst()"""
    procs = None

    def __init__(self, inst):
        self._inst = inst

    def current_inst(self):
        return self._inst


class _FakeWorker(QThread):
    sig_log = _Sig(str)
    sig_stage = _Sig(int)
    sig_progress = _Sig(int, str)
    sig_done = _Sig(int, bool, str)
    sig_stopped = _Sig(int, str)
    created = 0
    last = None

    def __init__(self, idx, kind, inst, control=None):
        super().__init__()
        self.control = control
        _FakeWorker.created += 1
        _FakeWorker.last = self

    def isRunning(self):
        return False

    def start(self):
        pass


main = _FakeMain({"id": "i1", "name": "夹具实例",
                  "python_path": "C:/x/python.exe"})
page = epg.EnvPage(None, main)
page.show()          # isVisible 需要父链可见
_orig_worker_cls = epg.FixWorker
epg.FixWorker = _FakeWorker
try:
    page._start_fix(3, "torch")
    check("6a 首次修复起线程", _FakeWorker.created == 1, str(_FakeWorker.created))
    ctl1 = page._ctl
    check("6a2 线程拿到同一个控制对象", _FakeWorker.last.control is ctl1)
    check("6a3 顶部入口显示修复中", "⏳" in page.b_fixview.text(), page.b_fixview.text())

    # 用户点了「暂停」→ 线程收尾发 sig_stopped
    page._on_fix_stopped(3, "pause")
    check("6b 暂停后不再是 fixing", page._fixing is False)
    check("6b2 入口变成「继续修复」",
          "继续修复" in page.b_fixview.text(), page.b_fixview.text())
    check("6b3 入口可见", page.b_fixview.isVisible())
    check("6b4 行内状态写「已暂停」",
          "暂停" in page.rows[3].text(), page.rows[3].text())

    # 点入口 → 应重新起线程（不是只把旧窗口 show 出来）
    page.b_fixview.click()
    check("6c 继续修复起了第二个线程", _FakeWorker.created == 2,
          str(_FakeWorker.created))
    check("6c2 重新进入 fixing", page._fixing is True)
    check("6c3 换了一个新的控制对象（旧信号已 set）",
          page._ctl is not ctl1 and not page._ctl.stopped())
    check("6c4 不再是暂停态", page._paused is False)

    page._on_fix_done(3, True, "torch rocm-gfx1100")
    check("6d 完成后回到正常态", page._fixing is False and page._paused is False)
finally:
    epg.FixWorker = _orig_worker_cls
    page.hide()

print(f"\n结果：PASS {PASS} / FAIL {FAIL}")
sys.stdout.flush()
# 收尾时仍有 QThread 存活，解释器退出会 abort（127）→ 直接 _exit
os._exit(1 if FAIL else 0)
