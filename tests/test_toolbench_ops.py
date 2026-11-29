# -*- coding: utf-8 -*-
"""T07 工具台启停运行时回归（offscreen，桩 urllib/subprocess/psutil 零真实进程）

覆盖（设计 §7-T07 验收）：
1. probe_status：200→True / 500→False / 连接失败→False / timeout 透传
2. pick_free_port：跳过占用、全占 None、范围 prefer..prefer+10
3. start 步骤①：探活 200 不重复起（不 Popen）、回填 pid、开浏览器
4. start 步骤②：端口被占自动 +1..+10 顺延并改写 config.json + registry；
   10 个全占报错；config 改写失败报错中止
5. start 步骤③：依赖实例 → 注入 tool.url；实例缺失 → warn 不阻断
6. start 步骤④：就绪记 pid/running；超时 kill 子进程 + status=error +
   msg 附日志尾；无 Python 人话报错；缺 app.py / 目录不存在
7. stop：pid≤0 复位、pid 死复位、python 映像才 kill、异映像防误杀
8. status_of 四态对账 + pid 回填
9. tail_log 尾 n 行 / 缺文件空串
10. resolve_python 三级回落（共享便携 → 开发态同目录 → None）
11. open_web / open_dir
12. ToolbenchStartWorker：透传参数、发 sig_done、异常兜底

用法：APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen python tests/test_toolbench_ops.py
"""
import json
import os
import subprocess
import sys
import tempfile
from contextlib import contextmanager

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from _qa_exit import clean_exit      # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS  " if cond else "FAIL  ") + name
          + (f"  [{detail}]" if detail and not cond else ""))


from app import toolbench_ops as OPS        # noqa: E402
from app import toolbench_registry as REG   # noqa: E402

# ------------------------------------------------ 隔离：注册表进临时目录
_TMP = tempfile.mkdtemp(prefix="tbops_")
TB_ROOT = os.path.join(_TMP, "toolbenches")
REG.root = lambda: TB_ROOT


@contextmanager
def _stub(obj, name, value):
    """打桩 obj.name = value，退出还原（脚本式测试无 pytest fixture）"""
    old = getattr(obj, name, None)
    setattr(obj, name, value)
    try:
        yield value
    finally:
        setattr(obj, name, old)


class _Resp:
    """urlopen 假响应（status + close）"""
    def __init__(self, status=200):
        self.status = status

    def close(self):
        pass


class _Probe:
    """probe_status 脚本器：按调用次序给值，超出末尾重复最后一个"""
    def __init__(self, *seq):
        self.seq = list(seq) or [False]
        self.calls = []

    def __call__(self, port, timeout=1.0):
        self.calls.append((port, timeout))
        i = min(len(self.calls) - 1, len(self.seq) - 1)
        return self.seq[i]


class _PopenFake:
    """subprocess.Popen 假对象（带 pid），记录全部调用"""
    def __init__(self, pid=5501):
        self.pid = pid

    def __call__(self, *args, **kwargs):
        _POPCALLS.append((args, kwargs))
        return self


_POPCALLS = []
_N = [0]


def make_bench(port=8188, dep="", log_lines=None, status="stopped", pid=0):
    """在隔离 root 里造一个合法工具台目录 + 注册项，返回最新 Bench"""
    _N[0] += 1
    bid = "tb_t%05d" % _N[0]
    d = os.path.join(TB_ROOT, bid)
    os.makedirs(os.path.join(d, "web"), exist_ok=True)
    cfg = {"port": port, "host": "127.0.0.1", "name": "台%d" % _N[0]}
    with open(os.path.join(d, "config.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False)
    with open(os.path.join(d, "app.py"), "w", encoding="utf-8") as f:
        f.write("print('hi')\n")
    if log_lines is not None:
        os.makedirs(os.path.join(d, "data"), exist_ok=True)
        with open(os.path.join(d, "data", "app.log"), "w",
                  encoding="utf-8") as f:
            f.write("\n".join(log_lines) + "\n")
    REG.add({"id": bid, "name": cfg["name"], "desc": "", "dir": bid,
             "source": "generated", "port": port, "depends_inst": dep,
             "created_at": "2026-12-08T00:00:00", "pid": pid, "status": status})
    return dict(REG.get(bid))


def read_cfg(bench):
    p = os.path.join(TB_ROOT, bench["id"], "config.json")
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


# ================================================== 1. probe_status
with _stub(OPS.urllib.request, "urlopen",
           lambda url, timeout=None: _Resp(200)):
    check("1a 200 → True", OPS.probe_status(8188) is True)
with _stub(OPS.urllib.request, "urlopen",
           lambda url, timeout=None: _Resp(500)):
    check("1b 500 → False", OPS.probe_status(8188) is False)


def _raise(url, timeout=None):
    raise OSError("connection refused")


with _stub(OPS.urllib.request, "urlopen", _raise):
    check("1c 连接失败 → False", OPS.probe_status(8188) is False)

_seen = {}
def _rec(url, timeout=None):
    _seen["t"] = timeout
    raise OSError("x")

with _stub(OPS.urllib.request, "urlopen", _rec):
    OPS.probe_status(1234, 0.4)
check("1d timeout 参数透传", _seen.get("t") == 0.4, _seen)

# ================================================== 2. pick_free_port
with _stub(OPS.proc, "port_in_use", lambda p: p in (8188, 8189)):
    check("2a 跳过占用选下一个", OPS.pick_free_port(8188) == 8190)
with _stub(OPS.proc, "port_in_use", lambda p: True):
    check("2b 全占 → None", OPS.pick_free_port(8188) is None)
with _stub(OPS.proc, "port_in_use", lambda p: False):
    check("2c 全空闲 → prefer 本身", OPS.pick_free_port(8188) == 8188)
with _stub(OPS.proc, "port_in_use", lambda p: p != 8198):
    check("2d 末端 prefer+10 命中", OPS.pick_free_port(8188) == 8198)
with _stub(OPS.proc, "port_in_use", lambda p: p != 8199):
    check("2e 超出 +10 不选", OPS.pick_free_port(8188) is None)

# ================================================== 3. start 步骤① 已在跑
b = make_bench(port=8188)
opened = []
with _stub(OPS, "probe_status", _Probe(True)), \
     _stub(OPS.proc, "pid_listening_on", lambda port: [4242]), \
     _stub(OPS.webbrowser, "open", opened.append), \
     _stub(subprocess, "Popen", _PopenFake()):
    _POPCALLS.clear()
    res = OPS.start(b, "C:/fake/pythonw.exe", open_browser=True)
check("3a 探活 200 → ok 且不重复起",
      res["ok"] and "已在运行" in res["msg"], res)
check("3b 未调 Popen", _POPCALLS == [], _POPCALLS)
check("3c 回填 pid 4242（内存+注册表）",
      res["pid"] == 4242 and REG.get(b["id"])["pid"] == 4242, res)
check("3d 开浏览器", opened == ["http://127.0.0.1:8188/"], opened)

# 不开浏览器模式
with _stub(OPS, "probe_status", _Probe(True)), \
     _stub(OPS.proc, "pid_listening_on", lambda port: [4242]), \
     _stub(OPS.webbrowser, "open", lambda u: opened.append(u)):
    opened.clear()
    res = OPS.start(b, "pyw", open_browser=False)
check("3e open_browser=False 不开", opened == [], opened)

# ================================================== 4. start 步骤② 端口顺延
b = make_bench(port=8188)
probe = _Probe(False, True)         # 首探不通，轮询即就绪
busy = {8188, 8189}
with _stub(OPS, "probe_status", probe), \
     _stub(OPS.proc, "port_in_use", lambda p: p in busy), \
     _stub(subprocess, "Popen", _PopenFake(pid=5502)), \
     _stub(OPS.webbrowser, "open", lambda u: None):
    _POPCALLS.clear()
    res = OPS.start(b, "pyw", open_browser=False)
check("4a 端口被占 → 顺延到 8190", res["ok"] and res["port"] == 8190, res)
check("4b config.json port 已改写", read_cfg(b)["port"] == 8190, read_cfg(b))
check("4c registry port 已同步", REG.get(b["id"])["port"] == 8190,
      REG.get(b["id"]))
check("4d 先探原端口、再按顺延端口轮询",
      probe.calls and probe.calls[0][0] == 8188
      and all(p == 8190 for p, _t in probe.calls[1:]), probe.calls)
check("4e Popen 被调", len(_POPCALLS) == 1, _POPCALLS)
check("4f 成功记 pid/running",
      res["pid"] == 5502 and REG.get(b["id"])["status"] == "running"
      and REG.get(b["id"])["pid"] == 5502, REG.get(b["id"]))

# 10 个全占 → 报错中止
b = make_bench(port=8288)
with _stub(OPS, "probe_status", _Probe(False)), \
     _stub(OPS.proc, "port_in_use", lambda p: True), \
     _stub(subprocess, "Popen", _PopenFake()):
    _POPCALLS.clear()
    res = OPS.start(b, "pyw", open_browser=False)
check("4g 10 端口全占 → 报错",
      not res["ok"] and "均被占用" in res["msg"], res)
check("4h 全占时不 Popen", _POPCALLS == [])

# config 改写失败 → 报错中止（不 Popen）
b = make_bench(port=8388)
with open(os.path.join(TB_ROOT, b["id"], "config.json"), "w",
          encoding="utf-8") as f:
    f.write("{bad json")
with _stub(OPS, "probe_status", _Probe(False)), \
     _stub(OPS.proc, "port_in_use", lambda p: p in (8388,)), \
     _stub(subprocess, "Popen", _PopenFake()):
    _POPCALLS.clear()
    res = OPS.start(b, "pyw", open_browser=False)
check("4i config 改写失败中止",
      not res["ok"] and "改写端口失败" in res["msg"], res)
check("4j 失败不 Popen", _POPCALLS == [])

# ================================================== 5. start 步骤③ 注入
b = make_bench(port=8488, dep="inst_ab12")
inst = {"id": "inst_ab12", "port": 8188}
with _stub(OPS, "probe_status", _Probe(False, True)), \
     _stub(OPS.proc, "port_in_use", lambda p: False), \
     _stub(OPS, "_lookup_inst", lambda dep: inst), \
     _stub(subprocess, "Popen", _PopenFake(pid=5503)), \
     _stub(OPS.webbrowser, "open", lambda u: None):
    res = OPS.start(b, "pyw", open_browser=False)
check("5a 启动成功", res["ok"], res)
check("5b tool.url 已注入实例 api_base",
      read_cfg(b).get("tool", {}).get("url") == "http://127.0.0.1:8188",
      read_cfg(b))
check("5c 无 warn", res["warn"] == "", res)

# 实例缺失 → warn 不阻断
b = make_bench(port=8588, dep="inst_gone")
with _stub(OPS, "probe_status", _Probe(False, True)), \
     _stub(OPS.proc, "port_in_use", lambda p: False), \
     _stub(OPS, "_lookup_inst", lambda dep: None), \
     _stub(subprocess, "Popen", _PopenFake(pid=5504)), \
     _stub(OPS.webbrowser, "open", lambda u: None):
    res = OPS.start(b, "pyw", open_browser=False)
check("5d 实例缺失仍启动成功", res["ok"], res)
check("5e warn 提示已缺失",
      "已缺失" in res["warn"], res)
check("5f 不写 tool.url", "tool" not in read_cfg(b), read_cfg(b))

# 无依赖 → 静默
b = make_bench(port=8688)
with _stub(OPS, "probe_status", _Probe(False, True)), \
     _stub(OPS.proc, "port_in_use", lambda p: False), \
     _stub(subprocess, "Popen", _PopenFake(pid=5505)), \
     _stub(OPS.webbrowser, "open", lambda u: None):
    res = OPS.start(b, "pyw", open_browser=False)
check("5g 无依赖 warn 为空", res["ok"] and res["warn"] == "", res)

# ================================================== 6. start 步骤④ 拉起/超时
# 超时：探活一直不通 → kill + error + 日志尾
b = make_bench(port=8788, log_lines=["boot ok", "ERR boom", "trace end"])
killed = []
with _stub(OPS, "probe_status", _Probe(False)), \
     _stub(OPS.proc, "port_in_use", lambda p: False), \
     _stub(subprocess, "Popen", _PopenFake(pid=6606)), \
     _stub(OPS.proc, "kill_tree", lambda pid: killed.append(pid)), \
     _stub(OPS, "_POLL_TIMEOUT", 0.0):
    res = OPS.start(b, "pyw", open_browser=False)
check("6a 超时 ok=False", not res["ok"], res)
check("6b kill 刚起的进程", killed == [6606], killed)
check("6c registry 记 error/清 pid",
      REG.get(b["id"])["status"] == "error" and REG.get(b["id"])["pid"] == 0,
      REG.get(b["id"]))
check("6d msg 附日志尾 50 行",
      "日志尾部" in res["msg"] and "trace end" in res["msg"], res["msg"])

# 无 Python → 人话报错（resolve_python 打桩 None）
b = make_bench(port=8888)
with _stub(OPS, "probe_status", _Probe(False)), \
     _stub(OPS.proc, "port_in_use", lambda p: False), \
     _stub(OPS, "resolve_python", lambda: None), \
     _stub(subprocess, "Popen", _PopenFake()):
    _POPCALLS.clear()
    res = OPS.start(b, "", open_browser=False)
check("6e 无 Python 人话报错",
      not res["ok"] and "环境管理" in res["msg"], res)
check("6f 无 Python 不 Popen", _POPCALLS == [])

# 目录不存在
res = OPS.start({"id": "tb_ghost00", "port": 8188}, "pyw")
check("6g 目录不存在拒绝", not res["ok"] and "不存在" in res["msg"], res)

# 端口未配置
b = make_bench(port=1)
REG.update(b["id"], port=0)
res = OPS.start(dict(REG.get(b["id"]), port=0), "pyw")
check("6h 端口未配置拒绝", not res["ok"] and "端口" in res["msg"], res)

# 缺 app.py
b = make_bench(port=8988)
os.remove(os.path.join(TB_ROOT, b["id"], "app.py"))
with _stub(OPS, "probe_status", _Probe(False)), \
     _stub(OPS.proc, "port_in_use", lambda p: False):
    res = OPS.start(b, "pyw", open_browser=False)
check("6i 缺 app.py 拒绝", not res["ok"] and "app.py" in res["msg"], res)

# ================================================== 7. stop
# pid≤0 → 复位
b = make_bench(port=9088, pid=0, status="running")
res = OPS.stop(b)
check("7a pid0 → ok 复位 stopped",
      res["ok"] and REG.get(b["id"])["status"] == "stopped", (res, REG.get(b["id"])))

# pid 已死 → 复位
b = make_bench(port=9089, pid=12345)
with _stub(OPS.psutil, "pid_exists", lambda p: False):
    res = OPS.stop(b)
check("7b pid 死 → 复位 stopped",
      res["ok"] and "已退出" in res["msg"]
      and REG.get(b["id"])["status"] == "stopped", res)

# pid 活 + python 映像 → kill
b = make_bench(port=9090, pid=7777, status="running")
killed = []
with _stub(OPS.psutil, "pid_exists", lambda p: True), \
     _stub(OPS.proc, "process_image_name",
           lambda p: r"C:\shared\python\pythonw.exe"), \
     _stub(OPS.proc, "kill_tree", lambda pid: killed.append(pid)):
    res = OPS.stop(b)
check("7c python 映像 → kill", res["ok"] and killed == [7777], (res, killed))
check("7d 停后 pid0/stopped",
      REG.get(b["id"])["pid"] == 0
      and REG.get(b["id"])["status"] == "stopped", REG.get(b["id"]))

# pid 活 + 异映像（pid 复用）→ 绝不杀
b = make_bench(port=9091, pid=8888, status="running")
killed = []
with _stub(OPS.psutil, "pid_exists", lambda p: True), \
     _stub(OPS.proc, "process_image_name",
           lambda p: r"C:\Windows\System32\notepad.exe"), \
     _stub(OPS.proc, "kill_tree", lambda pid: killed.append(pid)):
    res = OPS.stop(b)
check("7e 异映像不杀（防 pid 复用）",
      res["ok"] and killed == [] and "复用" in res["msg"], (res, killed))
check("7f 复用场景仍复位状态",
      REG.get(b["id"])["status"] == "stopped", REG.get(b["id"]))

# kill_tree 抛错 → ok False
b = make_bench(port=9092, pid=9999, status="running")
def _kfail(pid):
    raise RuntimeError("access denied")
with _stub(OPS.psutil, "pid_exists", lambda p: True), \
     _stub(OPS.proc, "process_image_name", lambda p: "python.exe"), \
     _stub(OPS.proc, "kill_tree", _kfail):
    res = OPS.stop(b)
check("7g kill 失败 ok False", not res["ok"] and "失败" in res["msg"], res)

# ================================================== 8. status_of
b = make_bench(port=9188, pid=4242, status="stopped")
with _stub(OPS.psutil, "pid_exists", lambda p: True), \
     _stub(OPS, "probe_status", _Probe(True)):
    check("8a pid 活 + 200 → running",
          OPS.status_of(b) == "running", b)
with _stub(OPS.psutil, "pid_exists", lambda p: True), \
     _stub(OPS, "probe_status", _Probe(False)):
    check("8b pid 活 + 无响应 → error",
          OPS.status_of(b) == "error", b)

b = make_bench(port=9189, pid=0)
with _stub(OPS.psutil, "pid_exists", lambda p: False), \
     _stub(OPS, "probe_status", _Probe(True)), \
     _stub(OPS.proc, "pid_listening_on", lambda port: [31313]):
    st = OPS.status_of(b)
    check("8c pid 丢但探活通 → running + 回填",
          st == "running" and REG.get(b["id"])["pid"] == 31313,
          (st, REG.get(b["id"])))

with _stub(OPS.psutil, "pid_exists", lambda p: False), \
     _stub(OPS, "probe_status", _Probe(False)):
    check("8d pid 死 + 不通 → stopped",
          OPS.status_of(b) == "stopped", b)

check("8e 端口 0 → unknown", OPS.status_of({"port": 0, "pid": 0}) == "unknown")

# ================================================== 9. tail_log
b = make_bench(port=9288, log_lines=["L%d" % i for i in range(10)])
t = OPS.tail_log(b, 3)
check("9a 尾 3 行", t.splitlines() == ["L7", "L8", "L9"], t)
t = OPS.tail_log(b)
check("9b 默认尾 200 行（全量）", t.splitlines() == ["L%d" % i for i in range(10)])
check("9c 无日志文件 → 空串", OPS.tail_log({"id": "tb_ghost01"}) == "")
check("9d 未知 id → 空串", OPS.tail_log({"id": "tb_ghost02"}, 5) == "")

# ================================================== 10. resolve_python 三级回落
import app.bootstrap as BS      # noqa: E402

tools = os.path.join(_TMP, "tools")
os.makedirs(os.path.join(tools, "python"), exist_ok=True)
shared_pyw = os.path.join(tools, "python", "pythonw.exe")
with open(shared_pyw, "w", encoding="utf-8") as f:
    f.write("")
empty_tools = os.path.join(_TMP, "tools_empty")
os.makedirs(empty_tools, exist_ok=True)

# ① 共享便携优先
with _stub(BS, "tools_root", lambda: tools):
    check("10a 共享便携 pythonw 优先", OPS.resolve_python() == shared_pyw,
          OPS.resolve_python())

# ② 开发态同目录回落
env2 = os.path.join(_TMP, "pyenv2")
os.makedirs(env2, exist_ok=True)
fake_exe = os.path.join(env2, "python.exe")
sib_pyw = os.path.join(env2, "pythonw.exe")
for p in (fake_exe, sib_pyw):
    with open(p, "w", encoding="utf-8") as f:
        f.write("")
_old_exe = sys.executable
try:
    sys.executable = fake_exe
    with _stub(BS, "tools_root", lambda: empty_tools):
        check("10b 开发态同目录 pythonw 回落",
              OPS.resolve_python() == sib_pyw, OPS.resolve_python())
    # ③ 都没有 → None
    env3 = os.path.join(_TMP, "pyenv3")
    os.makedirs(env3, exist_ok=True)
    exe3 = os.path.join(env3, "python.exe")
    with open(exe3, "w", encoding="utf-8") as f:
        f.write("")
    sys.executable = exe3
    with _stub(BS, "tools_root", lambda: empty_tools):
        check("10c 都无 → None", OPS.resolve_python() is None,
              OPS.resolve_python())
finally:
    sys.executable = _old_exe

# ================================================== 11. open_web / open_dir
b = make_bench(port=9388)
opened = []
with _stub(OPS.webbrowser, "open", opened.append):
    OPS.open_web(b)
check("11a open_web 开首页", opened == ["http://127.0.0.1:9388/"], opened)

explorer = []
with _stub(os, "startfile", lambda p: explorer.append(p)):
    OPS.open_dir(b)
check("11b open_dir 开目录",
      explorer == [os.path.join(TB_ROOT, b["id"])], explorer)
try:
    OPS.open_dir({"id": "tb_ghost03"})
    check("11c open_dir 不存在抛", False, "未抛")
except RuntimeError:
    check("11c open_dir 不存在抛", True)

# ================================================== 12. ToolbenchStartWorker
from PySide6.QtWidgets import QApplication       # noqa: E402

app = QApplication.instance() or QApplication([])
from app.workers import ToolbenchStartWorker    # noqa: E402

b = make_bench(port=9488)
rec = {}
def _rec_start(bench, python_exe, open_browser=True):
    rec.update(bench=bench, py=python_exe, ob=open_browser)
    return {"ok": True, "port": 9488, "pid": 1, "msg": "stub", "warn": ""}

got = []
with _stub(OPS, "start", _rec_start):
    w = ToolbenchStartWorker(b, open_browser=False, python_exe="pyw")
    w.sig_done.connect(got.append)
    w.run()                              # 同线程直接跑，信号同步回传
check("12a worker 发 sig_done", len(got) == 1 and got[0]["ok"], got)
check("12b 透传 bench/python/open_browser",
      rec.get("py") == "pyw" and rec.get("ob") is False
      and rec.get("bench", {}).get("id") == b["id"], rec)

got2 = []
def _boom(*a, **k):
    raise RuntimeError("炸了")
with _stub(OPS, "start", _boom):
    w = ToolbenchStartWorker(b)
    w.sig_done.connect(got2.append)
    w.run()
check("12c 异常兜底不炸线程",
      len(got2) == 1 and not got2[0]["ok"] and "炸了" in got2[0]["msg"], got2)
check("12d 异常结果结构完整",
      set(got2[0]) == {"ok", "port", "pid", "msg", "warn"} if got2 else False,
      got2)

# ================================================== 汇总
total = len(RESULTS)
passed = sum(1 for _, ok, _ in RESULTS if ok)
print(f"\n== 结果: {passed}/{total} 通过 ==")
if passed == total:
    print("ALL PASS")
    clean_exit(0)
else:
    for n, ok, d in RESULTS:
        if not ok:
            print("FAIL:", n, "|", d)
    clean_exit(1)
