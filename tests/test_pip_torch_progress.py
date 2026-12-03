# -*- coding: utf-8 -*-
"""修复窗口「安装组件」阶段：pip 自己下载时有没有进度（2026-12-03）

客户截图：阶段 4/5「安装组件」78%，日志最后一行
  `Downloading torch-2.15.0-cp313-cp313-win_amd64.whl (126.7 MB)`
之后再没有任何输出 —— 126MB 从公网拉，界面完全不动，客户问
「这个没有进度条不知道下载了多少，你看看之前那个修复有没有解决这个问题」。

答案是没有：0.8.47 那次只把我们**自己下载器**的 `↓ 文件: x/y MB (p%)`
行改成了单行进度条；而 pip 阶段走的是 `pip_install()` 的 prog 回调
（`--progress-bar raw` → `_ProgFeed` 渲染 `↓ 53% ███ 68.2/126.7 MB`），
**FixWorker 调 install_torch_for_gpu 时压根没传 prog**，这些行全被丢弃。

本测试覆盖：
  [1] FixWorker 必须把 prog 传给 install_torch_for_gpu（接线断了就白改）
  [2] prog 回调 → sig_progress 真的发到 UI，且 detail 是 pip 的原文
  [3] pip 百分比 → 总进度 78→92 的映射
  [4] pip 换包（100% 之后又 0%）总进度不许回退
  [5] `Downloading xxx.whl (126.7 MB)` 行 → 阶段 4 + 占位文案（空窗期也有交代）
  [6] `Progress 123 of 456` 不会被误当成我们的 ↓ 行去更新文件表
  [7] 回退直连 pip 那条路径也走 pip_install（原来 subprocess.run 全静默）

用法：
  APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen \
    .venv_build/Scripts/python.exe tests/test_pip_torch_progress.py
"""
import os
import subprocess
import sys
import tempfile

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


from PySide6.QtCore import QCoreApplication        # noqa: E402

_app = QCoreApplication.instance() or QCoreApplication(sys.argv)

from app import bootstrap as bk                     # noqa: E402
from app.ui.pages import env_page as epg             # noqa: E402


def _mk_worker(prog_holder=None):
    """造一个 torch 修复 worker（不启动线程，直接调 run）"""
    inst = {"id": "t", "name": "测试", "python_path": sys.executable}
    w = epg.FixWorker(3, "torch", inst)
    got = {"prog": None, "kw": None}
    orig = bk.install_torch_for_gpu

    def fake_install(py, mirror, **kw):
        got["prog"] = kw.get("prog")
        got["kw"] = kw
        if prog_holder is not None and callable(got["prog"]):
            for line in prog_holder:
                got["prog"](line)
        return {"ok": True, "variant": "cpu", "gpu_ok": False}

    return w, got, fake_install, orig


# ============ [1] 接线：prog 必须传给 install_torch_for_gpu ============
w, got, fake, orig = _mk_worker()
bk.install_torch_for_gpu = fake
try:
    w.run()
finally:
    bk.install_torch_for_gpu = orig

check("1a 调用了 install_torch_for_gpu", got["kw"] is not None)
check("1b 传了 prog 回调", callable(got["prog"]),
      f"got={got['prog']!r}（None = 进度行还是被丢弃）")
check("1c 仍然传了 control（暂停/取消没丢）", "control" in (got["kw"] or {}))

# ============ [2] prog → sig_progress（真的到 UI 了吗）============
evts = []
# 用 bootstrap 自己的渲染器造样例（别手写格式，改了 _fmt 这里跟着走）
_feed = bk._ProgFeed()
_s1 = _feed.feed(71303168, 132855808)          # 68.2 / 126.7 MB
_s2 = _feed.feed(132855808, 132855808)         # 下完
w2, got2, fake2, orig2 = _mk_worker(prog_holder=[_s1 or "↓ 53% 68.2/126.7 MB", _s2 or _s1])
w2.sig_progress.connect(lambda p, d: evts.append((p, d)))
bk.install_torch_for_gpu = fake2
try:
    w2.run()
finally:
    bk.install_torch_for_gpu = orig2

check("2a sig_progress 收到 pip 进度事件", len(evts) >= 2, f"got={evts}")
check("2b detail 是 pip 的原文（带 ↓ 和总量）",
      any("↓" in d and "126.7 MB" in d for _, d in evts),
      f"got={[d for _, d in evts]}")
check("2c 顶部不放 █░ 方块（UI 字体缺字会变方框）",
      all("░" not in d and "█" not in d for _, d in evts),
      f"got={[d for _, d in evts]}")
check("2d 剥掉 bar 后数字还在", any("/126.7 MB" in d for _, d in evts),
      f"got={[d for _, d in evts]}")

# ============ [3] 百分比映射 78 → 92 ============
w3 = epg.FixWorker(3, "torch", {"id": "t", "python_path": sys.executable})
seen = []
w3.sig_progress.connect(lambda p, d: seen.append((p, d)))
w3._on_pip_prog("↓ 0% ░░░░░░░░░░ 0.0/126.7 MB")
p0 = seen[-1][0]
w3._on_pip_prog("↓ 50% █████░░░░░ 63.3/126.7 MB")
p50 = seen[-1][0]
w3._on_pip_prog("↓ 100% ██████████ 126.7/126.7 MB")
p100 = seen[-1][0]

check("3a 0% → 阶段 4 起点 78", p0 == 78, f"got={p0}")
check("3b 50% → 中间值（78+7=85）", p50 == 85, f"got={p50}")
check("3c 100% → 92（阶段 5 起点）", p100 == 92, f"got={p100}")
check("3d 三个点严格递增", p0 < p50 < p100, f"{p0},{p50},{p100}")

# ============ [4] pip 换包时总进度不回退 ============
before = seen[-1][0]
w3._on_pip_prog("↓ 3% ░░░░░░░░░░ 2.1/63.9 MB")      # 下一个包，pip 自己从 0 起
check("4a 换包后总进度不回落", seen[-1][0] >= before,
      f"{before} → {seen[-1][0]}")
check("4b 但 detail 换成了新包的进度", "2.1/63.9" in seen[-1][1],
      f"got={seen[-1][1]}")

# 空的/异常输入不许炸
for bad in ("", None, "   ", "hello"):
    try:
        w3._on_pip_prog(bad)
    except Exception as e:                            # noqa: BLE001
        check(f"4c 输入 {bad!r} 不抛异常", False, f"{type(e).__name__}: {e}")
        break
else:
    check("4c 空/无关输入不抛异常", True)

# ============ [5] Downloading 行 → 阶段 4 + 占位文案 ============
w5 = epg.FixWorker(3, "torch", {"id": "t", "python_path": sys.executable})
stages, progs = [], []
w5.sig_stage.connect(lambda n: stages.append(n))
w5.sig_progress.connect(lambda p, d: progs.append((p, d)))
w5._track("  Downloading torch-2.15.0-cp313-cp313-win_amd64.whl (126.7 MB)")

check("5a 识别为阶段 4", 4 in stages, f"stages={stages}")
check("5b 顶部文案带包名版本", any("torch-2.15.0" in d for _, d in progs),
      f"got={progs}")
check("5b2 文案去掉了 -cp313-cp313-win_amd64.whl 噪音（不撑成两行）",
      all("-cp313" not in d for _, d in progs), f"got={progs}")
check("5c 顶部文案带总量", any("126.7 MB" in d for _, d in progs),
      f"got={progs}")
check("5d 空窗期百分比 = 阶段 4 起点", progs and progs[-1][0] == 78,
      f"got={progs}")

# ============ [6] pip 的 Progress 行不进我们的文件表 ============
w6 = epg.FixWorker(3, "torch", {"id": "t", "python_path": sys.executable})
w6._track("  Progress 12345678 of 126700000")
check("6a Progress 行不写 _files", not w6._files, f"got={w6._files}")
check("6b Progress 行不产生 ↓ 解析", w6._dl_files == [], f"got={w6._dl_files}")

# ============ [7] 回退直连 pip 也走 pip_install（原来全静默）============
calls = {"n": 0, "prog": None, "pkgs": None, "extra": None, "subrun": 0}
orig_pi = bk.pip_install
orig_rw = bk._pip_report_wheels
orig_post = bk._torch_post_check
orig_run = subprocess.run      # 兜底：万一代码回退成 subprocess.run 也绝不能真下载


def fake_run(*a, **k):
    """只关心「pip install」这种回退（其他 subprocess.run 是 import 探测/pip uninstall）"""
    argv = []
    if a and isinstance(a[0], (list, tuple)):
        argv = [str(x) for x in a[0]]
    elif isinstance(k.get("args"), (list, tuple)):
        argv = [str(x) for x in k["args"]]
    if "install" in argv and any("pip" in x for x in argv):
        calls["subrun"] += 1
    return subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")


def fake_pi(py, pkgs, idx, log=None, extra=None, timeout=None, prog=None):
    calls["n"] += 1
    calls["pkgs"] = list(pkgs)
    calls["extra"] = list(extra or [])
    calls["prog"] = prog
    return True


bk.pip_install = fake_pi
bk._pip_report_wheels = lambda *a, **k: None       # 清单解析失败 → 走回退
bk._torch_post_check = lambda *a, **k: True
subprocess.run = fake_run
try:
    ok = bk.install_torch(sys.executable, "cu126", log=lambda *_: None,
                          prog=lambda *_: None, wheels_dir=tempfile.mkdtemp())
finally:
    subprocess.run = orig_run
    bk.pip_install = orig_pi
    bk._pip_report_wheels = orig_rw
    bk._torch_post_check = orig_post

check("7a 回退路径也是 True", ok is True, f"ok={ok}")
check("7b 回退路径走了 pip_install（不再 subprocess.run 静默）", calls["n"] == 1,
      f"calls={calls['n']}")
check("7c 回退路径没退回 subprocess.run", calls["subrun"] == 0,
      f"subrun={calls['subrun']}（>0 = 又静默了）")
check("7d 回退路径把 prog 透传下去", callable(calls["prog"]),
      f"prog={calls['prog']!r}")
check("7e 回退路径装的还是 torch 三件套", calls["pkgs"] ==
      ["torch", "torchvision", "torchaudio"], f"got={calls['pkgs']}")

print(f"\n结果：PASS {PASS} / FAIL {FAIL}")
sys.exit(1 if FAIL else 0)
