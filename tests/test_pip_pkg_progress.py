# -*- coding: utf-8 -*-
"""pip 包级进度：缓存 / 本地 wheel 也要有「命令行的进度条」

2026-12-07 客户（780M）第四次现场，日志包 repair_20261207_214236.log：
537 行、`↓` 进度行 **0 条**。原因不是界面没做条，而是 pip 全程走
`Using cached torch-2.15.0-...whl (126.7 MB)` —— 一个字节都没下载，
自然不会有 `Progress N of M` 行。客户的原话是「命令行里面也没有命令行的
进度条」，他看到的就是一屏文字 + 一条永远 0% 的细线。

本用例钉住三件事：
  1. bootstrap.pip_install 把 Using cached / Downloading / Processing
     都转成 `↓ 文件名: x/y MB (p%)` 进度事件（文件名必须带出来）；
  2. 这类「包已就绪」事件不能被 UI 当成下载进度去推顶部总百分比；
  3. FixDialog.add() 收到它要画得出条（走 dl_progress.parse_line）。
"""
import io
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PASS = FAIL = 0
FAILS = []


def check(name, ok, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        FAILS.append((name, detail))
        print(f"  FAIL {name}  {detail}")


# ---------------------------------------------------------------- 1. 正则与换算
def t_regex():
    from app import bootstrap as bs

    m = bs._RE_CACHED.match(
        "Using cached torch-2.15.0-cp313-cp313-win_amd64.whl (126.7 MB)")
    check("认出 Using cached", bool(m), "正则没匹配")
    if m:
        check("缓存行带出文件名", m.group(1).startswith("torch-2.15.0-"), m.group(1))
        check("缓存行带出体积", abs(bs._mb_of(m.group(2), m.group(3)) - 126.7) < 0.01)

    m2 = bs._RE_DOWNLOADING.match(
        "Downloading torchvision-0.29.2-cp313-cp313-win_amd64.whl (6.2 MB)")
    check("认出 Downloading", bool(m2), "正则没匹配")

    m3 = bs._RE_PROCESSING.match(
        r"Processing C:\Users\a\AppData\Roaming\ComfyHub\tools\wheels\torch-2.10.0+rocm.whl")
    check("认出 Processing", bool(m3), "正则没匹配")

    check("KB 换算", abs(bs._mb_of("512", "K") - 0.5) < 1e-6)
    check("G 换算", abs(bs._mb_of("1.5", "G") - 1536.0) < 1e-6)
    check("坏值不炸", bs._mb_of("x", "M") == 0.0)


# ------------------------------------------------- 2. pip_install 发出的事件
class _FakeProc:
    def __init__(self, lines):
        self.stdout = io.StringIO("\n".join(lines) + "\n")
        self.returncode = 0

    def poll(self):
        return 0

    def kill(self):
        pass


def t_pip_events():
    import subprocess
    from app import bootstrap as bs

    lines = [
        "Looking in indexes: https://mirrors.aliyun.com/pypi/simple/",
        "Collecting torch (from -r requirements.txt (line 4))",
        "Using cached torch-2.15.0-cp313-cp313-win_amd64.whl (126.7 MB)",
        "Downloading torchvision-0.29.2-cp313-cp313-win_amd64.whl (6.2 MB)",
        "Progress 1234567 of 6501171",
        "Installing collected packages: torch",
        "Successfully installed torch-2.15.0",
    ]
    orig = subprocess.Popen
    subprocess.Popen = lambda *a, **k: _FakeProc(lines)
    got, logs = [], []
    try:
        ok = bs.pip_install("py.exe", ["torch"], "https://mirror",
                            log=logs.append, prog=got.append)
    finally:
        subprocess.Popen = orig

    check("pip_install 返回成功", ok)
    joined = "\n".join(got)
    check("缓存包发出 100% 进度行",
          "↓ torch-2.15.0-cp313-cp313-win_amd64.whl: 126.7/126.7 MB (100%) [缓存]" in joined,
          joined[:300])
    check("Downloading 先发 0% 占位",
          "↓ torchvision-0.29.2-cp313-cp313-win_amd64.whl: 0.0/6.2 MB (0%)" in joined,
          joined[:300])
    check("raw Progress 仍走节流渲染（带百分比）",
          any("↓ " in g and "%" in g and "MB" in g for g in got), joined[:300])
    check("缓存事件排在日志行之后",
          any("Using cached" in l for l in logs),
          "日志里没有 Using cached 行")
    # 顺序：prog 里第一条应该是缓存的（log 之后发），不是 Downloading 的
    check("第一条进度事件是缓存包",
          got and "126.7" in got[0], got[:1])

    # prog=None：不崩、不产出
    subprocess.Popen = lambda *a, **k: _FakeProc(lines)
    try:
        ok2 = bs.pip_install("py.exe", ["torch"], "https://mirror", log=lambda *_: None)
    finally:
        subprocess.Popen = orig
    check("prog=None 时照常返回", ok2)


def t_processing_local():
    import subprocess
    from app import bootstrap as bs

    tmp = tempfile.NamedTemporaryFile(suffix=".whl", delete=False)
    tmp.write(b"x" * (3 * 1048576))
    tmp.close()
    try:
        lines = ["Processing %s" % tmp.name,
                 "Installing collected packages: torch"]
        orig = subprocess.Popen
        subprocess.Popen = lambda *a, **k: _FakeProc(lines)
        got = []
        try:
            bs.pip_install("py.exe", [tmp.name], "https://mirror",
                           log=lambda *_: None, prog=got.append)
        finally:
            subprocess.Popen = orig
        hit = [g for g in got if "[本地]" in g]
        check("本地 wheel 也发进度行", bool(hit), str(got)[:200])
        if hit:
            check("本地 wheel 体积取自文件",
                  "3.0/3.0 MB" in hit[0], hit[0])
    finally:
        os.unlink(tmp.name)


# ------------------------------------------------- 3. UI 侧：不推顶部总进度
def t_worker_not_top():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from app.ui.pages.env_page import FixWorker

    w = FixWorker(0, "torch", {"python_path": "py.exe"})
    logs, pcts = [], []
    w.sig_log.connect(lambda s: logs.append(s))
    w.sig_progress.connect(lambda p, d: pcts.append(p))

    w._on_pip_prog("↓ torch-2.15.0-cp313-cp313-win_amd64.whl: 126.7/126.7 MB (100%) [缓存]")
    check("缓存事件原样进日志区",
          logs and logs[-1].endswith("[缓存]"), str(logs)[:160])
    # 允许「进入阶段 4」的基线（78%），但不许把包体积当下载进度推到阶段末
    _base = list(pcts)
    w._on_pip_prog("↓ torchvision-0.29.2-cp313-cp313-win_amd64.whl: 6.2/6.2 MB (100%) [缓存]")
    check("缓存事件只推阶段基线、不推包进度", pcts == _base, str(pcts))
    check("缓存事件不把总进度顶到阶段末",
          all(p <= w._STAGE_BASE[4] for p in pcts), str(pcts))

    # 真下载的进度行仍要推（否则总进度不动）
    w._on_pip_prog("↓ 53% █████░░░░░ 68.2/126.7 MB 3.4 MB/s")
    check("真下载进度仍推总进度", bool(pcts), str(pcts))

    # 阶段被切到 4（安装组件）
    check("包级事件把阶段切到安装", w._stage == 4, str(w._stage))


# ------------------------------------------------- 4. FixDialog 画得出条
def t_dialog_renders():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from app.ui.pages.env_page import FixDialog

    d = FixDialog("正在修复：PyTorch 加速")
    d.add("Using cached torch-2.15.0-cp313-cp313-win_amd64.whl (126.7 MB)")
    d.add("↓ torch-2.15.0-cp313-cp313-win_amd64.whl: 126.7/126.7 MB (100%) [缓存]")
    txt = d.log.toPlainText()
    check("日志区出现带条前缀的进度行", "↓ torch-2.15.0" in txt, txt[-200:])
    check("进度行含完整体积", "126.7/126.7 MB" in txt, txt[-200:])
    check("进度行不被当成普通文字丢掉", txt.count("↓") == 1, txt[-200:])

    # 2026-12-07 客户：只要竖滚动条，不要横的（pip 输出动辄两百多字符）
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QPlainTextEdit
    check("日志区自动换行", d.log.lineWrapMode() == QPlainTextEdit.WidgetWidth,
          str(d.log.lineWrapMode()))
    check("横向滚动条已关闭",
          d.log.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff,
          str(d.log.horizontalScrollBarPolicy()))

    # 换行模式下原地刷新必须仍然生效：同一个文件连刷两次，只能留一行
    d.add("↓ torchvision-0.29.2-cp313-cp313-win_amd64.whl: 1.0/6.2 MB (16%) [缓存]")
    d.add("↓ torchvision-0.29.2-cp313-cp313-win_amd64.whl: 3.0/6.2 MB (48%) [缓存]")
    t2 = d.log.toPlainText()
    check("换行后同文件进度仍原地刷新", t2.count("torchvision-0.29.2") == 1,
          t2[-300:])
    check("刷新后显示的是最新进度", "3.0/6.2" in t2, t2[-300:])


# ------------------------------------------------- 5. requirements 不覆盖 torch
def t_req_filter():
    from app import bootstrap as bs

    d = tempfile.mkdtemp()
    p = os.path.join(d, "requirements.txt")
    with open(p, "w", encoding="utf-8") as f:
        f.write("# 注释\ncomfyui-frontend-package==1.60.3\ntorch\ntorchvision>=0.15\n"
                "torchaudio\ntorchsde\ntorchmetrics>=0.11\nnumpy>=1.25\n")
    logs = []
    tmp = bs._req_without_torch(p, log=logs.append)
    check("剔掉 torch 三件套", bool(tmp), "没生成临时文件")
    if tmp:
        body = open(tmp, encoding="utf-8").read()
        check("torch 行被剔除", "\ntorch\n" not in body and "torchvision" not in body
              and "torchaudio" not in body, body)
        check("torchsde 不被误删", "torchsde" in body, body)
        check("torchmetrics 不被误删", "torchmetrics" in body, body)
        check("其他依赖保留", "comfyui-frontend-package" in body, body)
        check("跳过时写日志说明", any("跳过" in x for x in logs), str(logs))
        os.unlink(tmp)

    # 没有 torch 行 → 不生成临时文件（不打扰原流程）
    p2 = os.path.join(d, "r2.txt")
    with open(p2, "w", encoding="utf-8") as f:
        f.write("numpy>=1.25\nrequests\n")
    check("无 torch 行时返回 None", bs._req_without_torch(p2) is None)

    # torch 可导入时，install_comfyui_requirements 必须用过滤后的文件
    calls = []
    o_imp, o_pip = bs._torch_importable, bs.pip_install
    bs._torch_importable = lambda py: True
    bs.pip_install = lambda py, pkgs, url, **k: (calls.append(list(pkgs)), True)[1]
    try:
        ok = bs.install_comfyui_requirements("py.exe", d, log=lambda *_: None)
    finally:
        bs._torch_importable, bs.pip_install = o_imp, o_pip
    check("依赖安装成功", ok)
    check("用的是过滤后的 requirements",
          calls and calls[0][0] == "-r"
          and "comfyhub_req_" in os.path.basename(calls[0][1]),
          str(calls)[:160])

    # torch 不可导入 → 仍用原始 requirements（首次安装不能被跳过）
    calls2 = []
    bs._torch_importable = lambda py: False
    bs.pip_install = lambda py, pkgs, url, **k: (calls2.append(list(pkgs)), True)[1]
    try:
        bs.install_comfyui_requirements("py.exe", d, log=lambda *_: None)
    finally:
        bs._torch_importable, bs.pip_install = o_imp, o_pip
    check("torch 未装时用原 requirements",
          calls2 and calls2[0][1].endswith("requirements.txt")
          and "comfyhub_req_" not in calls2[0][1], str(calls2)[:160])


if __name__ == "__main__":
    print("== 正则与换算 ==")
    t_regex()
    print("== pip_install 事件 ==")
    t_pip_events()
    t_processing_local()
    print("== UI：不推顶部总进度 ==")
    t_worker_not_top()
    print("== FixDialog 渲染 ==")
    t_dialog_renders()
    print("== requirements 不覆盖 torch ==")
    t_req_filter()
    print()
    print(f"结果: {PASS} 通过 / {FAIL} 失败")
    for n, d in FAILS:
        print("  -", n, "|", d[:160])
    sys.exit(1 if FAIL else 0)
