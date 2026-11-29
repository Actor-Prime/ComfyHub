# -*- coding: utf-8 -*-
"""T04 端口占用误报修复回归（offscreen，netstat/kill_tree/映像查询全打桩）

覆盖（设计 §7-T04 验收）：
1. 瞬时占用 → 1.5s 重测释放 → 沿用原端口（无误报顺延）
2. 残留 python 占端口 → kill 后沿用原端口，日志含映像路径
3. 外部程序占端口 → 顺延 + 文案报映像名（映像查不到回退 PID x）
4. 在管实例 pid 绝不被杀；自身 pid 永不被杀（reclaim_port 内部兜底）
5. _PORT_RETEST_WAIT 模块常量默认 1.5、可桩 0；sleep 只发生在被占分支
6. 端口空闲 → 不进分支直接用原端口
7. orig..orig+10 全满 → 既有报错返回、不启动
8. port_holders 去重/映像失败回退；reclaim_port 三分判定
9. ComfyProcess(managed_pids=...) 构造；proc_manager 接线存在

用法：APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen python tests/test_port_reclaim.py
"""
import inspect
import os
import sys
import time as _real_time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from _qa_exit import clean_exit      # noqa: E402

from PySide6.QtCore import QCoreApplication   # noqa: E402

app = QCoreApplication([])

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS  " if cond else "FAIL  ") + name
          + (f"  [{detail}]" if detail and not cond else ""))


import app.process as P                # noqa: E402
from app.process import ComfyProcess, port_holders, reclaim_port   # noqa: E402

# --------------------------------------------------------------- 0. 常量与桩
PORT = 18188
TMP = os.path.join(os.environ.get("TEMP", "/tmp"), "t04_port_reclaim")
os.makedirs(TMP, exist_ok=True)

check("0a _PORT_RETEST_WAIT 默认 1.5", P._PORT_RETEST_WAIT == 1.5,
      P._PORT_RETEST_WAIT)

# time 记录器：只桩 sleep（process.py 全模块仅端口分支用 time.sleep）
class _TimeRec:
    def __init__(self):
        self.sleeps = []

    def sleep(self, sec):
        self.sleeps.append(sec)

    def __getattr__(self, k):
        return getattr(_real_time, k)


_time_rec = _TimeRec()
P.time = _time_rec
P._PORT_RETEST_WAIT = 0            # 桩成 0（设计：测试可桩掉）

# netstat 脚本器：按调用次序返回帧，帧用尽后重复最后一帧
class _Netstat:
    def __init__(self, *frames):
        self.frames = [list(f) for f in frames]
        self.calls = 0

    def __call__(self):
        i = min(self.calls, len(self.frames) - 1)
        self.calls += 1
        return list(self.frames[i])


IMAGES = {}     # pid -> 映像路径（process_image_name 桩）
KILLED = []     # kill_tree 桩记录


def _image(pid):
    return IMAGES.get(int(pid), "")


P.process_image_name = _image
P.kill_tree = lambda pid: KILLED.append(int(pid))


class _Stop(Exception):
    """build_command 桩：端口决策完成后立刻打断，不真启动进程"""

    def __init__(self, port):
        self.port = port


def _fake_build(inst, port=None):
    raise _Stop(port)


P.build_command = _fake_build


def make_inst(port=PORT):
    return {
        "id": "t04", "name": "T04",
        "python_path": sys.executable,      # 真实文件，过 start 前置检查
        "comfyui_path": TMP,
        "port": port,
        "engine_backend": "cpu",            # 环境预检直接放行
        "auto_apply_profile": False,
        "auto_open_browser": False,
    }


def run_start(proc, frames, inst=None, images=None, managed=None):
    """桩住 netstat/映像后跑 start()。
    返回 (outcome, logs)：outcome='stopped' 表示走到 build_command（端口已定），
    'returned' 表示 start 内部 return（全满报错等）。"""
    IMAGES.clear()
    if images:
        IMAGES.update(images)
    KILLED.clear()
    P._netstat_listening = _Netstat(*frames)
    logs = []
    proc.log_line.connect(logs.append)
    try:
        proc.start(inst or make_inst(), open_browser=False)
        return "returned", logs
    except _Stop as e:
        return ("stopped", e.port), logs


# ------------------------------------------------------- 1. 端口空闲直通
outcome, logs = run_start(ComfyProcess(), [[]])
check("1a 空闲端口 → 走到 build_command",
      isinstance(outcome, tuple) and outcome[0] == "stopped", outcome)
check("1b 空闲端口 → 用配置端口", isinstance(outcome, tuple)
      and outcome[1] == PORT, outcome)
check("1c 空闲端口 → 无端口相关日志",
      not any("端口" in s for s in logs), logs[-3:])
check("1d 空闲端口 → 不 sleep", len(_time_rec.sleeps) == 0,
      _time_rec.sleeps)

# ------------------------------------------- 2. 瞬时占用 → 重测释放 → 原端口
n0 = len(_time_rec.sleeps)
outcome, logs = run_start(
    ComfyProcess(),
    [[(9001, PORT)], []])          # 首拍被占，重测已释放
check("2a 瞬时占用 → 走到 build_command", isinstance(outcome, tuple),
      outcome)
check("2b 瞬时占用 → 沿用原端口", isinstance(outcome, tuple)
      and outcome[1] == PORT, outcome)
check("2c 日志报自行释放",
      any("占用已自行释放，沿用原端口" in s for s in logs),
      [s for s in logs if "端口" in s])
check("2d 无顺延日志", not any("已自动顺延到" in s for s in logs), logs)
check("2e 被占分支 sleep 桩值 0",
      _time_rec.sleeps[n0:] == [0], _time_rec.sleeps[n0:])

# ------------------------------------- 3. 残留 python → kill → 原端口 + 映像名
outcome, logs = run_start(
    ComfyProcess(),
    [[(777, PORT)], [(777, PORT)], [(777, PORT)], []],
    images={777: "C:\\Python311\\python.exe"})
check("3a 残留 python → 走到 build_command", isinstance(outcome, tuple),
      outcome)
check("3b 残留 python → 沿用原端口", isinstance(outcome, tuple)
      and outcome[1] == PORT, outcome)
check("3c kill_tree 收到 777", KILLED == [777], KILLED)
check("3d 日志含映像路径",
      any("已清理残留进程" in s and "C:\\Python311\\python.exe" in s
          and "沿用原端口" in s for s in logs),
      [s for s in logs if "端口" in s])
check("3e 无顺延日志", not any("已自动顺延到" in s for s in logs), logs)

# ------------------------------------------- 4. 外部程序 → 顺延 + 映像名文案
outcome, logs = run_start(
    ComfyProcess(),
    [[(888, PORT)]],
    images={888: "C:\\tools\\nginx.exe"})
check("4a 外部程序 → 顺延到 PORT+1", isinstance(outcome, tuple)
      and outcome[1] == PORT + 1, outcome)
check("4b 不杀外部程序", KILLED == [], KILLED)
bump = [s for s in logs if "已自动顺延到" in s]
check("4c 文案含映像名与 PID",
      bool(bump) and "nginx.exe（PID 888）" in bump[0]
      and f"配置端口 {PORT}" in bump[0], bump)
check("4d 文案含实际端口提示",
      bool(bump) and f"已自动顺延到 {PORT + 1}" in bump[0]
      and f"实际端口 {PORT + 1}" in bump[0], bump)

# ------------------------------------------- 5. 映像查不到 → 回退 PID 文案
outcome, logs = run_start(
    ComfyProcess(),
    [[(666, PORT)]],
    images={666: ""})             # QueryFullProcessImageNameW 失败
bump = [s for s in logs if "已自动顺延到" in s]
check("5a 映像失败 → 文案回退 PID 666",
      isinstance(outcome, tuple) and bool(bump)
      and "已被 PID 666 占用" in bump[0], bump)
check("5b 映像失败 → 不崩仍顺延", outcome[1] == PORT + 1, outcome)

# ------------------------------------- 6. 在管实例 pid 绝不被杀（同判顺延）
outcome, logs = run_start(
    ComfyProcess(managed_pids=lambda: {555}),
    [[(555, PORT)]],
    images={555: "C:\\Python311\\python.exe"})
check("6a 在管实例 → 不杀", KILLED == [], KILLED)
check("6b 在管实例 → 顺延", isinstance(outcome, tuple)
      and outcome[1] == PORT + 1, outcome)
bump = [s for s in logs if "已自动顺延到" in s]
check("6c 在管实例 → 文案报其映像名",
      bool(bump) and "python.exe（PID 555）" in bump[0], bump)

# ------------------------------------- 7. 自身 pid 永不被杀（e2e 占位防护）
outcome, logs = run_start(
    ComfyProcess(),
    [[(os.getpid(), PORT)]],
    images={os.getpid(): sys.executable})
check("7a 自身占端口 → 不杀自己", KILLED == [], KILLED)
check("7b 自身占端口 → 顺延不自杀", isinstance(outcome, tuple)
      and outcome[1] == PORT + 1, outcome)

# ------------------------------------- 8. orig..orig+10 全满 → 报错不启动
full = [(8000 + i, PORT + i) for i in range(11)]
outcome, logs = run_start(
    ComfyProcess(), [full],
    images={8000 + i: "C:\\tools\\nginx.exe" for i in range(11)})
check("8a 全满 → start 返回（没到 build_command）", outcome == "returned",
      outcome)
check("8b 全满 → 既有报错文案",
      any(f"端口 {PORT} 起连续 10 个均被占用" in s for s in logs), logs[-3:])
check("8c 全满 → 一个都没杀", KILLED == [], KILLED)

# ------------------------------------- 9. _PORT_RETEST_WAIT 可桩 + 只占分支睡
# 被占场景共 7 个（2 瞬时/3 残留/4 外部/5 映像失败/6 在管/7 自身/8 全满），
# 端口空闲的场景 1 不 sleep
check("9a 桩后常量为 0", P._PORT_RETEST_WAIT == 0, P._PORT_RETEST_WAIT)
check("9b 只在被占分支 sleep 且值为桩 0（7 次）",
      _time_rec.sleeps == [0] * 7, _time_rec.sleeps)
P._PORT_RETEST_WAIT = 1.5         # 还原
check("9c 可还原 1.5", P._PORT_RETEST_WAIT == 1.5, P._PORT_RETEST_WAIT)

# ------------------------------------- 10. port_holders / reclaim_port 单测
P._netstat_listening = _Netstat([(5, PORT), (5, PORT)])   # 同 pid 双地址
IMAGES.clear()
IMAGES[5] = "C:\\Python311\\python.exe"
hs = port_holders(PORT)
check("10a 同 pid 只报一次", len(hs) == 1, hs)
check("10b name=basename", hs and hs[0]["name"] == "python.exe", hs)

P._netstat_listening = _Netstat([(6, PORT)])
IMAGES.clear()
hs = port_holders(PORT)
check("10c 映像失败 → image/name 空串",
      hs and hs[0]["image"] == "" and hs[0]["name"] == "", hs)
check("10d 非目标端口不报", port_holders(PORT + 99) == [],
      port_holders(PORT + 99))

# reclaim 三分判定
KILLED.clear()
P._netstat_listening = _Netstat([(10, PORT), (11, PORT), (12, PORT),
                                 (os.getpid(), PORT)])
IMAGES.clear()
IMAGES.update({10: "C:\\Py\\python.exe", 11: "C:\\Py\\python.exe",
               12: "C:\\tools\\nginx.exe",
               os.getpid(): sys.executable})
cleared, remaining = reclaim_port(PORT, exclude_pids={11})
check("10e 残留 python 进 cleared", [c["pid"] for c in cleared] == [10],
      cleared)
check("10f 在管 python 进 remaining",
      any(r["pid"] == 11 for r in remaining), remaining)
check("10g 外部程序进 remaining",
      any(r["pid"] == 12 for r in remaining), remaining)
check("10h 自身 pid 进 remaining（不杀）",
      any(r["pid"] == os.getpid() for r in remaining), remaining)
check("10i kill 只打 10", KILLED == [10], KILLED)

# ------------------------------------- 11. 构造与 proc_manager 接线
p1 = ComfyProcess(managed_pids=lambda: {1, 2})
check("11a managed_pids 存储", callable(p1._managed_pids)
      and p1._managed_pids() == {1, 2}, p1._managed_pids)
p2 = ComfyProcess()
check("11b 不传 → None（兼容旧构造）", p2._managed_pids is None,
      p2._managed_pids)

from app import proc_manager as pm     # noqa: E402
src = inspect.getsource(pm)
check("11c proc_manager 传 running_pids",
      "ComfyProcess(managed_pids=self.running_pids)" in src)
check("11d running_pids 返回运行中 pid 集合",
      "def running_pids" in src)

# ------------------------------------- 汇总
bad = [n for n, ok, _ in RESULTS if not ok]
print()
print("test_port_reclaim：%d/%d 通过" % (len(RESULTS) - len(bad), len(RESULTS)))
if bad:
    print("FAILED:")
    for n in bad:
        print("  - " + n)
clean_exit(1 if bad else 0)
