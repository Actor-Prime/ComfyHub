# -*- coding: utf-8 -*-
"""工具台启动前「依赖实例在跑吗」（0.8.47 客户需求）

客户现场：点「启动」→ 工具台网页打开、界面正常，但每张图都失败。
根因不是工具台坏了，是它依赖的 ComfyUI 实例根本没启动，而旧流程只在实例
「配置里存在」时注入 tool.url 就照常启动 —— 交付了一个能开不能用的东西。

改法：
  · ops.ensure_instance 在启动前确保实例在跑（没跑就拉起，等 HTTP 就绪）；
  · 页面先问一句（启动实例并继续 / 只启工具台 / 取消）；
  · worker 里 ensure 失败就**不启工具台**，别再造出「能开不能用」。

覆盖：
  1. instance_ready：probe 真/假/抛异常
  2. ensure_instance：无依赖 / 实例已删 / 已就绪 / 拉起后成功 / 进程没起来 / 就绪超时
  3. worker：ensure 失败不调 ops.start；成功则把实例消息拼进 msg
  4. 页面：三选一 cancel 不启动、bench 不拉实例、start 拉实例

用法：APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen python tests/test_toolbench_inst_guard.py
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import toolbench_ops as ops  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS  " if cond else "FAIL  ") + name
          + (f"  [{detail}]" if detail and not cond else ""))


INST = {"id": "inst_a", "name": "主实例", "port": 8188,
        "comfyui_path": r"F:\ComfyUI"}


# ============================================================ 1. instance_ready
print("\n[1] instance_ready 探活")
import app.api_base as apib  # noqa: E402

_orig_probe = apib.probe
try:
    apib.probe = lambda inst, timeout=4, **kw: True
    check("1a probe=True → ready", ops.instance_ready(INST) is True)

    apib.probe = lambda inst, timeout=4, **kw: False
    check("1b probe=False → not ready", ops.instance_ready(INST) is False)

    def _boom(*a, **k):
        raise RuntimeError("网络炸了")
    apib.probe = _boom
    check("1c probe 抛异常 → 当未就绪（不冒泡）", ops.instance_ready(INST) is False)

    apib.probe = lambda inst, timeout=4, **kw: True
    check("1d 空实例 → 直接 False", ops.instance_ready({}) is False,
          repr(ops.instance_ready({})))
finally:
    apib.probe = _orig_probe


# ============================================================ 2. ensure_instance
print("\n[2] ensure_instance 六种情形")


class FakeProc:
    def __init__(self, owner):
        self.owner = owner

    def start(self, inst, open_browser=True):
        self.owner.started += 1


class FakeProcs:
    """进程管理器替身：start 后按剧本决定 is_running 何时为真"""

    def __init__(self, alive_after=0, ready_after=0):
        self.started = 0
        self._alive_after = alive_after
        self._ready_after = ready_after
        self._calls = 0

    def get(self, inst):
        return FakeProc(self)

    def is_running(self, inst):
        self._calls += 1
        return self._calls > self._alive_after


_orig_lookup = ops._lookup_inst
_orig_ready = ops.instance_ready
_orig_boot = ops._INST_BOOT_WAIT
try:
    ops._INST_BOOT_WAIT = 0.2          # 让「进程没起来」用例不真等 20 秒
    ops._lookup_inst = lambda dep: dict(INST) if dep == "inst_a" else None

    # 2a 没有 depends_inst
    ops.instance_ready = lambda inst, timeout=3.0: False
    r = ops.ensure_instance({"id": "tb_x"}, FakeProcs())
    check("2a 无依赖 → ok 且不启动", r["ok"] and not r["started"], r)

    # 2b 依赖实例已从配置里删掉
    ops._lookup_inst = lambda dep: None
    r = ops.ensure_instance({"id": "tb_x", "depends_inst": "inst_gone"},
                            FakeProcs())
    check("2b 实例已删 → ok=True 但带 warn（允许降级）",
          r["ok"] and "不存在" in r["warn"], r)
    ops._lookup_inst = lambda dep: dict(INST) if dep == "inst_a" else None

    # 2c 实例已在跑且就绪：零等待、不启动
    fp = FakeProcs()
    ops.instance_ready = lambda inst, timeout=3.0: True
    r = ops.ensure_instance({"id": "tb_x", "depends_inst": "inst_a"}, fp)
    check("2c 已就绪 → ok 且没调用 start", r["ok"] and fp.started == 0, r)

    # 2d 没在跑 → 拉起 → 就绪
    fp = FakeProcs(alive_after=0)
    state = {"ready": False}

    def _ready_after_start(inst, timeout=3.0):
        return fp.started > 0 and state["ready"]
    ops.instance_ready = _ready_after_start
    import threading
    threading.Timer(0.15, lambda: state.update(ready=True)).start()
    steps = []
    r = ops.ensure_instance({"id": "tb_x", "depends_inst": "inst_a"}, fp,
                            timeout_s=4.0, prog=steps.append)
    check("2d 拉起实例并等到就绪", r["ok"] and r["started"] and fp.started == 1, r)
    check("2d-2 上报了阶段文案", len(steps) >= 2, steps)
    check("2d-3 msg 说清了是哪个实例", "主实例" in r["msg"], r["msg"])

    # 2e 进程根本没起来（缺依赖秒退）
    fp = FakeProcs(alive_after=999)     # is_running 恒 False
    ops.instance_ready = lambda inst, timeout=3.0: False
    r = ops.ensure_instance({"id": "tb_x", "depends_inst": "inst_a"}, fp,
                            timeout_s=0.6)
    check("2e 进程起不来 → ok=False", r["ok"] is False, r)
    check("2e-2 报错提到常见原因", "Python 路径" in r["msg"], r["msg"])

    # 2f 进程活着但 HTTP 一直不就绪（模型加载慢）
    fp = FakeProcs(alive_after=0)
    ops.instance_ready = lambda inst, timeout=3.0: False
    r = ops.ensure_instance({"id": "tb_x", "depends_inst": "inst_a"}, fp,
                            timeout_s=1.0)
    check("2f 就绪超时 → ok=False 且提示可能还在加载",
          r["ok"] is False and "加载" in r["msg"], r)

    # 2g 拿不到 procs（无主窗/测试替身）→ 不硬拦
    ops.instance_ready = lambda inst, timeout=3.0: False
    r = ops.ensure_instance({"id": "tb_x", "depends_inst": "inst_a"}, None)
    check("2g 无管理器 → ok=True + warn（不阻断）", r["ok"] and r["warn"], r)
finally:
    ops._lookup_inst = _orig_lookup
    ops.instance_ready = _orig_ready
    ops._INST_BOOT_WAIT = _orig_boot


# ============================================================ 3. worker 行为
print("\n[3] ToolbenchStartWorker：ensure 失败就别启工具台")
from PySide6.QtWidgets import QApplication  # noqa: E402
from app import workers as W  # noqa: E402

app = QApplication([])

_orig_ensure = ops.ensure_instance
_orig_start = ops.start
try:
    calls = {"start": 0, "ensure": 0}

    def _fail_ensure(bench, procs, timeout_s=90.0, prog=None):
        calls["ensure"] += 1
        return {"ok": False, "msg": "实例没起来", "warn": "", "started": True}

    def _ok_start(bench, py="", open_browser=True):
        calls["start"] += 1
        return {"ok": True, "port": 8801, "pid": 1, "msg": "已启动", "warn": ""}

    ops.ensure_instance = _fail_ensure
    ops.start = _ok_start
    got = {}
    w = W.ToolbenchStartWorker({"id": "tb_x", "port": 8801}, ensure_inst=INST,
                               ensure_procs=object())
    w.sig_done.connect(lambda r: got.update(r))
    w.run()                              # 同步跑，不启线程
    check("3a ensure 失败 → 不调用 ops.start", calls["start"] == 0, calls)
    check("3b 回报 ok=False 且 msg 是实例原因",
          got.get("ok") is False and "实例没起来" in str(got.get("msg")), got)

    def _ok_ensure(bench, procs, timeout_s=90.0, prog=None):
        calls["ensure"] += 1
        if prog:
            prog("正在启动 ComfyUI 实例…")
        return {"ok": True, "msg": "已启动实例「主实例」", "warn": "", "started": True}

    ops.ensure_instance = _ok_ensure
    calls["start"] = 0
    got2 = {}
    steps = []
    w2 = W.ToolbenchStartWorker({"id": "tb_x", "port": 8801}, ensure_inst=INST,
                                ensure_procs=object())
    w2.sig_done.connect(lambda r: got2.update(r))
    w2.sig_step.connect(steps.append)
    w2.run()
    check("3c ensure 成功 → 照常启动工具台", calls["start"] == 1, calls)
    check("3d 消息里带上实例启动说明",
          "已启动实例「主实例」" in str(got2.get("msg")), got2.get("msg"))
    check("3e 阶段文案透传出去", steps and "实例" in steps[0], steps)

    # 3f 不传 ensure_inst（用户选了「只启工具台」）→ 完全不该碰实例
    calls["ensure"] = 0
    calls["start"] = 0
    w3 = W.ToolbenchStartWorker({"id": "tb_x", "port": 8801},
                                ensure_inst=None, ensure_procs=object())
    w3.sig_done.connect(lambda r: None)
    w3.run()
    check("3f 不传实例 → 跳过 ensure，直接启工具台",
          calls["ensure"] == 0 and calls["start"] == 1, calls)
finally:
    ops.ensure_instance = _orig_ensure
    ops.start = _orig_start


# ============================================================ 4. 页面三选一
print("\n[4] 页面：实例没跑时的三种选择")
import json  # noqa: E402
tmpd = tempfile.mkdtemp(prefix="cbf_tbguard_")
os.environ["APPDATA"] = tmpd
os.makedirs(os.path.join(tmpd, "ComfyHub"), exist_ok=True)
with open(os.path.join(tmpd, "ComfyHub", "config.json"), "w",
          encoding="utf-8") as f:
    json.dump({"version": 1, "settings": {}, "instances": [
        {"id": "inst_a", "name": "主实例", "comfyui_path": r"F:\ComfyUI",
         "port": 8799}]}, f, ensure_ascii=False)

from app import toolbench_registry as reg  # noqa: E402
reg.root = lambda: os.path.join(tmpd, "toolbenches")
import app.ui.pages.toolbench_page as TBP  # noqa: E402


class FakeProcs2:
    def __init__(self, running):
        self.running = running

    def is_running(self, inst):
        return self.running


class FakeMain:
    def __init__(self, running):
        self.procs = FakeProcs2(running)


created = []


class FakeSig:
    def connect(self, *_a, **_k):
        pass


class FakeWorker:
    def __init__(self, bench, open_browser=True, ensure_inst=None,
                 ensure_procs=None):
        self.bench = bench
        self.ensure_inst = ensure_inst
        self.sig_step = FakeSig()
        self.sig_done = FakeSig()
        created.append(self)

    def start(self):
        pass

    def isRunning(self):
        return False


_orig_worker = TBP.ToolbenchStartWorker
_orig_swap = TBP.swap_worker
_orig_toast = TBP.show_toast
try:
    TBP.ToolbenchStartWorker = FakeWorker
    TBP.swap_worker = lambda owner, attr, w: setattr(owner, attr, w)
    TBP.show_toast = lambda *a, **k: None

    BENCH = {"id": "tb_a", "name": "测试台", "port": 8801,
             "depends_inst": "inst_a", "workflow": {}}

    def _make(choice, running=False):
        created.clear()
        page = TBP.ToolbenchPage({"instances": [
            {"id": "inst_a", "name": "主实例"}]}, FakeMain(running))
        page._ask_start_inst = lambda b, i: choice
        page._missing_now = lambda b: []
        page._reload = lambda: None
        page._apply_statuses = lambda: None
        page._refresh_status = lambda: None
        page._start(dict(BENCH))
        return page

    p1 = _make("cancel")
    check("4a 选取消 → 一个 worker 都不建", len(created) == 0, len(created))
    check("4b 选取消 → 不残留 starting 标记", "tb_a" not in p1._starting,
          p1._starting)

    _make("bench")
    check("4c 选只启工具台 → 建 worker 但不带实例",
          len(created) == 1 and created[0].ensure_inst is None,
          created[0].ensure_inst if created else "无")

    _make("start")
    check("4d 选启动实例并继续 → worker 带上依赖实例",
          len(created) == 1
          and isinstance(created[0].ensure_inst, dict)
          and created[0].ensure_inst.get("id") == "inst_a",
          created[0].ensure_inst if created else "无")

    # 4e 实例本来就在跑 → 不弹窗
    asked = {"n": 0}
    created.clear()
    page = TBP.ToolbenchPage({"instances": [
        {"id": "inst_a", "name": "主实例"}]}, FakeMain(True))

    def _ask(b, i):
        asked["n"] += 1
        return "cancel"
    page._ask_start_inst = _ask
    page._missing_now = lambda b: []
    page._reload = lambda: None
    page._apply_statuses = lambda: None
    page._refresh_status = lambda: None
    page._start(dict(BENCH))
    check("4e 实例在跑 → 不打扰、直接启动",
          asked["n"] == 0 and len(created) == 1 and created[0].ensure_inst is None,
          f"ask={asked['n']} workers={len(created)}")

    # 4f 没有依赖实例的工具台（纯前端）→ 不弹窗
    asked["n"] = 0
    created.clear()
    page2 = TBP.ToolbenchPage({"instances": []}, FakeMain(False))
    page2._ask_start_inst = _ask
    page2._missing_now = lambda b: []
    page2._reload = lambda: None
    page2._apply_statuses = lambda: None
    page2._refresh_status = lambda: None
    page2._start({"id": "tb_free", "name": "无依赖", "port": 8802,
                  "depends_inst": "", "workflow": {}})
    check("4f 无依赖工具台 → 不弹窗、直接启动",
          asked["n"] == 0 and len(created) == 1, f"ask={asked['n']}")
finally:
    TBP.ToolbenchStartWorker = _orig_worker
    TBP.swap_worker = _orig_swap
    TBP.show_toast = _orig_toast


# ============================================================ 汇总
fails = [r for r in RESULTS if not r[1]]
print("\n" + "=" * 52)
print(f"工具台实例守卫：{len(RESULTS) - len(fails)}/{len(RESULTS)} 通过")
for n, _, d in fails:
    print(f"  FAIL {n}  [{d}]")
sys.stdout.flush()
os._exit(1 if fails else 0)
