# -*- coding: utf-8 -*-
"""pip 下载进度条（--progress-bar raw + 单行原地刷新）回归用例。

三层覆盖：
  1. _PROG_RE 解析：raw 行 `Progress <got> of <total>` 命中、普通行不命中
  2. _ProgFeed 节流/格式化：假时钟驱动，断言节流、完成必出、速率平滑、换包重置
  3. _LogPage._on_prog 原地替换：blockCount 不变式 + 普通行后追加语义
  4. pip_install 集成（打桩 subprocess）：raw 参数、进度行走 prog 不走 log、
     prog=None 时进度行被丢弃（向后兼容旧调用点）
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}  {detail}")


# ---------------- 1. 正则解析 ----------------
def test_regex():
    from app.bootstrap import _PROG_RE
    m = _PROG_RE.match("Progress 1048576 of 12573354")
    check("raw 行命中", m is not None and m.group(1) == "1048576"
          and m.group(2) == "12573354", str(m))
    check("普通行不命中", _PROG_RE.match("  Downloading torch-2.15.0.whl (126.7 MB)") is None)
    check("命令行不命中", _PROG_RE.match("$ python -m pip install torch") is None)
    check("成功行不命中", _PROG_RE.match("Successfully installed torch") is None)
    # Windows 行尾（readline 可能带 \r，虽然调用方 strip 了，正则也要稳）
    m2 = _PROG_RE.match("Progress 0 of 7284777\r")
    check("带 \\r 也命中", m2 is not None)


# ---------------- 2. _ProgFeed 节流/格式化 ----------------
def test_feed():
    from app.bootstrap import _ProgFeed

    class FakeClock:
        def __init__(self):
            self.t = 100.0

        def __call__(self):
            return self.t

    clk = FakeClock()
    f = _ProgFeed(interval=0.3, clock=clk)

    # 首行必出
    out = f.feed(0, 126733544)
    check("首行必出", out is not None and out.startswith("↓ 0%"), str(out))

    # 0.3s 内的行被节流
    clk.t += 0.1
    check("0.1s 后被节流", f.feed(1048576, 126733544) is None)

    # 超过 interval 必出
    clk.t += 0.3
    out = f.feed(6336772, 126733544)
    check("0.4s 后必出", out is not None and "5%" in out, str(out))

    # 完成行即使在节流窗口内也必出
    clk.t += 0.05
    out = f.feed(126733544, 126733544)
    check("完成行节流内必出", out is not None and "100%" in out and "█" * 10 in out,
          str(out))

    # 格式：MB 单位 + 进度条 10 格
    f2 = _ProgFeed(interval=0.0, clock=clk)
    out = f2.feed(63367772, 126733544)
    check("MB 格式", out is not None and "60.4/120.9 MB" in out, str(out))
    check("进度条 10 格", out is not None and ("█" in out and "░" in out
                                              and len(out.split()[2]) == 10), str(out))

    # 小包用 KB
    out = f2.feed(5632, 11187)
    check("KB 格式", out is not None and "6/11 KB" in out, str(out))

    # 换包（字节回退）→ 速率基准重置，不出现负速率/倒退百分比
    f3 = _ProgFeed(interval=0.0, clock=clk)
    f3.feed(1000000, 2000000)
    clk.t += 1.0
    out = f3.feed(50000, 7000000)     # 新包从头开始
    check("换包后正常渲染", out is not None and "1%" in out, str(out))

    # 速率出现且平滑（两次 0.5s+ 采样后）
    f4 = _ProgFeed(interval=0.0, clock=clk)
    f4.feed(0, 100000000)
    clk.t += 1.0
    f4.feed(50000000, 100000000)      # 50MB/s 采样
    clk.t += 1.0
    out = f4.feed(60000000, 100000000)
    check("速率显示", out is not None and "MB/s" in out, str(out))


# ---------------- 3. UI 原地替换 ----------------
def test_log_page_inplace():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app.ui.setup_wizard import _LogPage

    p = _LogPage()
    ed = p.log

    # 普通行 → 追加
    p._on_log("  Downloading torch-2.15.0.whl (126.7 MB)")
    check("普通行后 blocks=1", ed.blockCount() == 1, str(ed.blockCount()))

    # 进度行首条 → 追加
    p._on_prog("↓ 0% ░░░░░░░░░░ 0.0/120.9 MB")
    check("进度首条 blocks=2", ed.blockCount() == 2, str(ed.blockCount()))

    # 进度行第二条 → 原地替换，blockCount 不变
    p._on_prog("↓ 45% ████░░░░░░ 54.4/120.9 MB 2.3 MB/s")
    check("进度替换 blocks 不变", ed.blockCount() == 2, str(ed.blockCount()))
    check("进度已刷新", "45%" in ed.toPlainText(), ed.toPlainText())
    check("旧行未残留", "0% ░░" not in ed.toPlainText(), ed.toPlainText())

    # 进度第三条 → 仍替换同一行
    p._on_prog("↓ 99% █████████░ 119.7/120.9 MB 2.1 MB/s")
    check("三连进度 blocks=2", ed.blockCount() == 2, str(ed.blockCount()))
    check("99% 生效", "99%" in ed.toPlainText())

    # 普通行到来 → 追加新行（不覆盖进度行）
    p._on_log("✅ 依赖安装完成")
    check("普通行追加 blocks=3", ed.blockCount() == 3, str(ed.blockCount()))
    txt = ed.toPlainText()
    check("进度行保留", "99%" in txt, txt)
    check("普通行在末尾", txt.splitlines()[-1] == "✅ 依赖安装完成", txt)

    # 普通行之后的进度行 → 必须追加（_prog_on 已复位）
    p._on_prog("↓ 0% ░░░░░░░░░░ 0.0/1.0 KB")
    check("普通行后进度追加 blocks=4", ed.blockCount() == 4, str(ed.blockCount()))

    # 着色分支
    check("进度行着色", _LogPage._log_css("⏳ 45% ████ 54.4/120.9 MB")[0] == "#7ec7ff")


# ---------------- 4. pip_install 集成（打桩） ----------------
def test_pip_install_stub():
    from unittest import mock
    from app import bootstrap

    LINES = [
        "Looking in indexes: https://mirrors.aliyun.com/pypi/simple/\n",
        "Collecting torch\n",
        "  Downloading torch-2.15.0-cp313.whl (126.7 MB)\n",
        "Progress 0 of 126733544\n",
        "Progress 63367772 of 126733544\n",
        "Progress 126733544 of 126733544\n",
        "Installing collected packages: torch\n",
        "Successfully installed torch-2.15.0\n",
    ]

    class FakeProc:
        def __init__(self, lines):
            self._lines = list(lines)
            self.returncode = 0
            self.stdout = self      # pip_install 只用 proc.stdout.readline()

        def readline(self):
            return self._lines.pop(0) if self._lines else ""

        def poll(self):
            return 0 if not self._lines else None

        def kill(self):
            pass

    captured = {}

    def fake_popen(cmd, **kw):
        captured["cmd"] = cmd
        return FakeProc(LINES)

    logs, progs = [], []

    with mock.patch("subprocess.Popen", side_effect=fake_popen):
        ok = bootstrap.pip_install("python.exe", ["torch"],
                                   "https://mirror", log=logs.append,
                                   prog=progs.append)

    check("pip_install 返回 True", ok is True)
    check("命令带 --progress-bar raw",
          "--progress-bar" in captured["cmd"]
          and captured["cmd"][captured["cmd"].index("--progress-bar") + 1] == "raw",
          str(captured["cmd"]))
    check("进度行走 prog", len(progs) >= 1, str(progs))
    check("进度行不进 log", not any("Progress" in x for x in logs), str(logs))
    check("普通行走 log", any("Downloading" in x for x in logs), str(logs))
    check("成功行走 log", any("Successfully" in x for x in logs), str(logs))
    check("进度文案含百分比", any("%" in x for x in progs), str(progs))

    # prog=None（旧调用点）：进度行被丢弃，log 不被灌爆
    logs2 = []
    with mock.patch("subprocess.Popen", side_effect=fake_popen):
        bootstrap.pip_install("python.exe", ["torch"], "https://mirror",
                              log=logs2.append, prog=None)
    check("prog=None 进度行丢弃",
          not any("Progress" in x for x in logs2), str(logs2))
    check("prog=None 普通行保留", any("Downloading" in x for x in logs2), str(logs2))

    # 信号清理列表已预留 sig_prog（swap_worker / _swap_worker）
    import app.workers as w
    src = open(w.__file__, encoding="utf-8").read()
    check("swap_worker 断开列表含 sig_prog", '"sig_prog"' in src)
    from app.ui import setup_wizard as sw
    src2 = open(sw.__file__, encoding="utf-8").read()
    check("_swap_worker 断开列表含 sig_prog", '"sig_prog"' in src2)
    check("SetupWorker 有 sig_prog", "sig_prog = Signal(str)" in src)


if __name__ == "__main__":
    print("== 1. 正则解析 ==")
    test_regex()
    print("== 2. _ProgFeed ==")
    test_feed()
    print("== 3. UI 原地替换 ==")
    test_log_page_inplace()
    print("== 4. pip_install 打桩 ==")
    test_pip_install_stub()
    print(f"\nPASS={PASS} FAIL={FAIL}")
    sys.exit(1 if FAIL else 0)
