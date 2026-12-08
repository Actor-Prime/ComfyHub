# -*- coding: utf-8 -*-
"""AMD 显卡 → ROCm 安装接线回归（2026-12-02 客户 780M 反馈）。

背景：bootstrap 里 rocm_plan / install_torch(rocm) / process.py 的
HSA_OVERRIDE 注入早就写好了，但**向导与环境页的安装分支没接线** ——
两边都直接取 gpu.torch_variant（只有 cu126/cu130/cpu 三种值，NVIDIA 语义），
AMD 机器永远是 "cpu"：
  · 向导装完 CPU 版 → 复验弹「可装 ROCm 版启用显卡加速」→ 没有任何安装入口；
  · 环境页「修复 torch」同样装 CPU 版。
只有 full_setup（命令行/一键安装）走了 rocm_plan，所以客户在向导里永远
拿不到加速。

覆盖：
  1. pick_torch_variant 的五个分支（780M 家族冒充 / RX7900XTX 原生 /
     RX6600 无解 / 未知 AMD / N 卡 / Intel）
  2. install_torch_for_gpu：AMD 传 rocm-gfx1100、日志含包体积与 HSA 说明
  3. 安装失败自动回退 CPU（且再装时变体是 cpu）
  4. 向导 / 环境页的源码接线（不得再直接读 gpu.torch_variant）
  5. detect_torch_step 的 AMD 提示含「重试」行动指引
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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


class _FakeProc:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


def main():
    from PySide6.QtWidgets import QApplication
    _app = QApplication(sys.argv[:1])

    from app import bootstrap as bk
    G = bk.GpuInfo

    # ---------- 1. 变体选择 ----------
    g780 = G(name="AMD Radeon 780M Graphics", vendor="amd", arch="gfx1103",
             rocm_ok=False, is_igpu=True)
    v, plan = bk.pick_torch_variant(g780)
    # 2026-12-08：AMD 官方发了多架构包（amd-torch-device-gfx1103），
    # 780M 用**原生** gfx1103 内核，不再冒充 gfx1100、不再需要 HSA 伪装。
    check("780M 核显 → rocm-gfx1103", v == "rocm-gfx1103", v)
    check("780M 用原生 device 包（不需要 HSA 伪装）",
          not plan.get("hsa") and plan.get("multiarch") is True, str(plan))
    check("780M native=False（不能宣称官方支持）", plan.get("native") is False,
          str(plan.get("native")))
    check("780M 走 AMD 官方多架构源",
          "stable.repo.amd.com" in (plan.get("index") or ""),
          plan.get("index", ""))

    g7900 = G(name="AMD Radeon RX 7900 XTX", vendor="amd", arch="gfx1100",
              rocm_ok=True)
    v, plan = bk.pick_torch_variant(g7900)
    check("RX7900XTX → rocm-gfx1100 且 native", v == "rocm-gfx1100"
          and plan.get("native") is True, f"{v} {plan.get('native')}")
    check("原生支持的卡不需要 HSA 覆盖", not plan.get("hsa"), str(plan.get("hsa")))

    g6600 = G(name="AMD Radeon RX 6600", vendor="amd", arch="gfx1030")
    v, plan = bk.pick_torch_variant(g6600)
    check("RX6600（RDNA2）→ cpu，不猜 ROCm", v == "cpu" and plan == {},
          f"{v} {plan}")

    gunk = G(name="AMD Radeon(TM) Graphics", vendor="amd", arch="")
    check("未知 AMD 型号 → cpu", bk.pick_torch_variant(gunk)[0] == "cpu")

    gnv = G(name="NVIDIA GeForce RTX 4070", vendor="nvidia", torch_variant="cu130")
    check("N 卡口径不变（cu130）", bk.pick_torch_variant(gnv)[0] == "cu130")

    gintel = G(name="Intel UHD Graphics", vendor="intel")
    check("Intel → cpu", bk.pick_torch_variant(gintel)[0] == "cpu")

    # ---------- 2. 安装接线（AMD 必须传 rocm 变体） ----------
    logs, calls = [], []
    orig_detect, orig_install = bk.detect_gpu, bk.install_torch
    bk.detect_gpu = lambda *a, **k: g780
    bk.install_torch = lambda py, variant, **kw: (calls.append(variant), True)[1]
    try:
        info = bk.install_torch_for_gpu("py.exe", "mirror", log=logs.append)
    finally:
        bk.detect_gpu, bk.install_torch = orig_detect, orig_install
    text = "\n".join(logs)
    check("install_torch_for_gpu 传 rocm-gfx1103 给 pip 层",
          calls == ["rocm-gfx1103"], str(calls))
    check("日志说明多架构包体积（0.4~1.2 GB）", "0.4~1.2 GB" in text, text[:200])
    # mock 掉了 install_torch，看不到它内部的日志；这里只钉住「外层不再宣称
    # 要注入 HSA 伪装」，且明确说明用原生内核
    check("外层日志说明用原生内核、不再注入 HSA",
          "原生内核" in text and "HSA_OVERRIDE_GFX_VERSION=11" not in text,
          text[:260])
    check("返回结构带上 rocm 方案", bool(info.get("rocm")))

    # ---------- 3. 失败回退 CPU ----------
    # 2026-12-06：回退前会先探「本地 torch 还能不能用」，能 import 且是 CPU 版
    # 就跳过重装（否则又要下一遍 126MB）。所以这里要显式控制 run：
    #   3a torch 已不可用（run 失败）→ 必须重装 CPU
    #   3b torch 仍可用 → 跳过重装
    logs2, calls2 = [], []
    orig_run3 = bk.run
    bk.detect_gpu = lambda *a, **k: g780
    bk.install_torch = lambda py, variant, **kw: (
        calls2.append(variant), variant == "cpu")[1]     # rocm 失败、cpu 成功
    bk.run = lambda *a, **k: _FakeProc(stdout="", returncode=1)
    try:
        info2 = bk.install_torch_for_gpu("py.exe", "mirror", log=logs2.append)
    finally:
        bk.detect_gpu, bk.install_torch, bk.run = orig_detect, orig_install, orig_run3
    check("ROCm 失败 + 本地 torch 已不可用 → 自动回退重装 CPU",
          calls2 == ["rocm-gfx1103", "cpu"], str(calls2))
    check("回退日志点明原因与后续动作",
          "已回退 CPU 版" in "\n".join(logs2), "\n".join(logs2)[:120])
    check("回退后 variant 记为 cpu", info2.get("variant") == "cpu",
          str(info2.get("variant")))
    check("回退日志不再声称「安装完成（CUDA）」",
          "（CUDA）" not in "\n".join(logs2), "\n".join(logs2)[-160:])

    logs3, calls3 = [], []
    bk.detect_gpu = lambda *a, **k: g780
    bk.install_torch = lambda py, variant, **kw: (
        calls3.append(variant), variant == "cpu")[1]
    bk.run = lambda *a, **k: _FakeProc(stdout="2.15.0+cpu\ncpu\n\n")
    try:
        info3b = bk.install_torch_for_gpu("py.exe", "mirror", log=logs3.append)
    finally:
        bk.detect_gpu, bk.install_torch, bk.run = orig_detect, orig_install, orig_run3
    check("ROCm 失败但本地 CPU 版仍可用 → 不重复下载 126MB",
          calls3 == ["rocm-gfx1103"], str(calls3))
    check("跳过重装时日志写明原因",
          "跳过重装" in "\n".join(logs3), "\n".join(logs3)[-120:])

    # ---------- 4. 源码接线（防回归：调用点又走回 gpu.torch_variant） ----------
    def _code_only(path):
        """去掉注释行，避免「注释里提到旧字段」被误判为仍在用。"""
        keep = []
        for ln in open(path, encoding="utf-8"):
            keep.append(ln.split("#", 1)[0])
        return "".join(keep)

    for rel, need in (("app/ui/setup_wizard.py", "install_torch_for_gpu"),
                      ("app/ui/pages/env_page.py", "install_torch_for_gpu")):
        p = os.path.join(ROOT, rel)
        src = open(p, encoding="utf-8").read()
        code = _code_only(p)
        check(f"{rel} 调用统一入口", need in src)
        check(f"{rel} 代码里不再直接读 gpu.torch_variant",
              "gpu.torch_variant" not in code)

    # ---------- 5. 复验提示要给出动作 ----------
    orig_run = bk.run
    bk.run = lambda *a, **k: _FakeProc(stdout="2.15.0+cpu\ncpu\n\n")
    bk.detect_gpu = lambda *a, **k: g780
    try:
        # 2026-12-07：detect 现在会读「上次 ROCm 失败记录」决定给 cpu 还是
        # cpu_failed。这里要测的是「没有失败历史」时的首装提示，先清干净
        # （别的用例/真实使用可能已经留下记录）。
        bk.clear_rocm_failure()
        status, info3, _ = bk.detect_torch_step("py.exe")
    finally:
        bk.run, bk.detect_gpu = orig_run, orig_detect
    check("CPU 版 + 780M → 复验不通过（引导升级）", status == "cpu", status)
    check("提示里写明「点重试」即可装",
          "重试" in info3 and "加速" in info3, info3)
    check("提示保留架构与实验性说明",
          "gfx1103" in info3 and "实验性" in info3, info3)

    # ---------- 6. ROCm 索引解析（不依赖 pip dry-run 的整包下载） ----------
    # 背景：ROCm 源无 PEP 658 元数据，pip --dry-run 会把 638MB 整包拖下来再超时
    # → 安装退化成 CPU 版。这里只抓 330KB 索引页配对版本。
    A = '<a href="../%s">%s</a><br/>'

    def _fake_pages(torch_files, tv_files):
        def _get(url, timeout=30):
            files = tv_files if "/torchvision/" in url else torch_files
            body = "".join(A % (f, f.replace("%2B", "+")) for f in files)
            return "<html><body><h1>Links</h1>" + body
        return _get

    orig_http = bk._http_text
    try:
        # 6a 同一次构建 → 精确配对（最新一组）
        bk._http_text = _fake_pages(
            ["torch-2.10.0%2Brocm7.14.0a20260611-cp313-cp313-win_amd64.whl",
             "torch-2.9.0%2Brocm7.13.0a20260501-cp313-cp313-win_amd64.whl",
             "torch-2.10.0%2Brocm7.14.0a20260611-cp312-cp312-win_amd64.whl"],
            ["torchvision-0.25.0%2Brocm7.14.0a20260611-cp313-cp313-win_amd64.whl",
             "torchvision-0.24.0%2Brocm7.13.0a20260501-cp313-cp313-win_amd64.whl"])
        got = bk._rocm_wheels_from_index("https://x/v2/gfx110X-all/", "cp313",
                                         log=lambda *_: None)
        names = [f for f, _, _ in (got or [])]
        check("索引解析：配到同构建的 torch+torchvision", len(names) == 2
              and names[0].startswith("torch-2.10.0") and names[1].startswith("torchvision-0.25.0"),
              str(names))
        check("索引解析：URL 为绝对地址且已解码",
              all(u.startswith("https://") and "%2B" in u for _, u, _ in (got or [])),
              str([u for _, u, _ in (got or [])]))
        check("索引解析：忽略 cp312 轮子",
              all("cp313" in n for n in names), str(names))

        # 6b torchvision 落后一天 → 取同 rocm 版本里不晚于 torch 的最新
        bk._http_text = _fake_pages(
            ["torch-2.10.0%2Brocm7.14.0a20260611-cp313-cp313-win_amd64.whl"],
            ["torchvision-0.25.0%2Brocm7.14.0a20260610-cp313-cp313-win_amd64.whl"])
        got = bk._rocm_wheels_from_index("https://x/", "cp313", log=lambda *_: None)
        check("torchvision 落后时仍能配对", len(got or []) == 2
              and "20260610" in got[1][0], str([f for f, _, _ in (got or [])]))

        # 6c 只有 torch → 只装 torch，不整条失败
        bk._http_text = _fake_pages(
            ["torch-2.10.0%2Brocm7.14.0a20260611-cp313-cp313-win_amd64.whl"], [])
        got = bk._rocm_wheels_from_index("https://x/", "cp313", log=lambda *_: None)
        check("缺 torchvision 时退为只装 torch", len(got or []) == 1
              and got[0][0].startswith("torch-"), str(got))

        # 6d 无匹配 python 版本 / 页面异常 → None（调用方回退 dry-run）
        bk._http_text = _fake_pages(
            ["torch-2.10.0%2Brocm7.14.0a20260611-cp312-cp312-win_amd64.whl"], [])
        check("无匹配 cp 标签 → None",
              bk._rocm_wheels_from_index("https://x/", "cp313",
                                         log=lambda *_: None) is None)

        def _boom(url, timeout=30):
            raise OSError("network down")
        bk._http_text = _boom
        check("索引不可达 → None（回退）",
              bk._rocm_wheels_from_index("https://x/", "cp313",
                                         log=lambda *_: None) is None)
    finally:
        bk._http_text = orig_http

    print(f"\n结果：{PASS} 通过，{FAIL} 失败")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
