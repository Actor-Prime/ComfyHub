# -*- coding: utf-8 -*-
"""AMD 显卡的 torch 后端标签与回退归因（2026-12-06 客户 780M 反馈）

客户现场：机器是 Radeon 780M，ROCm 没装成 → 回退 CPU 版，结论行却打印
「torch 安装完成（CUDA）」，客户直接认定「软件把我当 N 卡了」。修复后要求：
  1. 标签只来自**实际装上的变体**，CPU 就是 CPU，AMD 机器上永不出现 CUDA
  2. 回退必须一句话说清根因（磁盘不足 / 无适配轮子 / 索引不可达 / 下载中断）
  3. 780M 仍按 gfx1103 → gfx1100 家族冒充方案尝试 ROCm（不是直接放弃）
  4. 本地已有可用的 CPU 版 torch 时，回退不再重复下载 126MB

用法：.venv_build/Scripts/python.exe tests/test_torch_amd_label.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL'}  {name}"
          + (f"  [{detail}]" if detail and not cond else ""))


from app import bootstrap as bs          # noqa: E402


class _Gpu:
    def __init__(self, vendor="amd", arch="gfx1103", rocm_ok=False,
                 name="AMD Radeon 780M Graphics", label="AMD Radeon 780M"):
        self.vendor, self.arch, self.rocm_ok = vendor, arch, rocm_ok
        self.name, self.label = name, label
        self.torch_variant = "cpu"


# ---------------------------------------------------------------- 1. 标签
check("1a 回退后的 cpu 变体 → CPU（不许写 CUDA）",
      bs.torch_tag_of("cpu", "", "") == "CPU",
      bs.torch_tag_of("cpu", "", ""))
check("1b rocm 变体但 hip 为空 → ROCm（未生效），不写 CUDA",
      bs.torch_tag_of("rocm-gfx1100", "", "") == "ROCm",
      bs.torch_tag_of("rocm-gfx1100", "", ""))
check("1c 真有 hip → ROCm/HIP x.y",
      bs.torch_tag_of("rocm-gfx1100", "", "7.13.0") == "ROCm/HIP 7.13.0",
      bs.torch_tag_of("rocm-gfx1100", "", "7.13.0"))
check("1d 真 CUDA 变体 → CUDA 12.6",
      bs.torch_tag_of("cu126", "12.6", "") == "CUDA 12.6",
      bs.torch_tag_of("cu126", "12.6", ""))

# ---------------------------------------------------------------- 2. 归因
_r = bs.fallback_reason([
    "卸载旧 torch 三件套（干净起装，防混装/防已满足跳过）…",
    "❌ 磁盘空间不足：C: 剩余 8.2 GB，安装 PyTorch（rocm-gfx1100）需要约 10 GB。",
])
check("2a 磁盘不足 → 原样带出剩余/需要 GB", "8.2 GB" in _r and "10 GB" in _r, _r)
_r = bs.fallback_reason(["⚠️ ROCm 索引里没有匹配当前 Python 的 Windows torch 轮子"])
check("2b 无适配轮子 → 说清「没有适配当前 Python」", "适配当前 Python" in _r, _r)
_r = bs.fallback_reason(["⚠️ 读取 torch 索引失败：URLError: timed out"])
check("2c 索引读不到 → 说清网络", "网络" in _r or "索引" in _r, _r)
_r = bs.fallback_reason(["❌ pip 退出码: 1（最后输出见上）"])
check("2d 什么都没有时给可读兜底", _r and _r != "", _r)

# ---------------------------------------------------------------- 3. 780M 仍走 ROCm
plan = bs.rocm_plan(_Gpu())
check("3a 780M 用原生 device 包 gfx1103",
      plan.get("variant") == "rocm-gfx1103", str(plan))
check("3b 780M 不再需要 HSA 伪装（原生内核）",
      not plan.get("hsa") and plan.get("multiarch") is True, str(plan))
check("3c 780M 标记为「非官方支持」", plan.get("native") is False, str(plan))
check("3d N 卡不会被判成 ROCm",
      bs.rocm_plan(_Gpu(vendor="nvidia", arch="", name="RTX 4070")) == {})

# ---------------------------------------------------------------- 4. 回退流程文案
_calls = []
_verify = {"stdout": "HIP=\nCUDA_NO\n", "returncode": 0}


class _R:
    returncode = 0

    def __init__(self, out="HIP=\nCUDA_NO\n"):
        self.stdout = out
        self.stderr = ""
        self.returncode = 0


_orig = (bs.detect_gpu, bs.install_torch, bs.run)
_logs = []


def _fake_install(python_exe, variant, log=print, **kw):
    _calls.append(variant)
    if variant == "cpu":
        return True
    log("❌ 磁盘空间不足：C: 剩余 6.0 GB，安装 PyTorch（rocm-gfx1100）需要约 10 GB。")
    return False                        # 模拟 ROCm 失败


try:
    bs.detect_gpu = lambda: _Gpu()
    bs.install_torch = _fake_install
    bs.run = lambda *a, **k: _R()
    info = bs.install_torch_for_gpu("C:/fake/python.exe", "https://pypi.org/simple",
                                    log=_logs.append)
    text = "\n".join(_logs)
    check("4a 先尝试 ROCm 再回退 CPU", _calls[:2] == ["rocm-gfx1103", "cpu"], str(_calls))
    check("4b 回退日志带根因（磁盘 6.0 GB）", "6.0 GB" in text, text[-200:])
    check("4c 回退日志明确「加速未启用」", "未启用" in text, text[-200:])
    check("4d AMD 机器上的日志**不出现**「完成（CUDA）」",
          "完成（CUDA）" not in text, text[-200:])
    check("4e 返回值 variant=cpu 且带 reason",
          info.get("variant") == "cpu" and "6.0 GB" in (info.get("reason") or ""),
          str(info.get("reason")))
    # 2026-12-07：客户只截一张图就够定位 —— 诊断块必须自带卡型/方案/处置
    check("4f 诊断块给出显卡与架构", "AMD 加速诊断" in text and "780M" in text, text[-300:])
    check("4g 诊断块给出 ROCm 方案与源",
          "rocm-gfx1103" in text and "stable.repo.amd.com" in text, text[-300:])
    check("4h 诊断块给出处置（磁盘不足→清空间）", "清出约 10 GB" in text, text[-300:])
finally:
    bs.detect_gpu, bs.install_torch, bs.run = _orig

# ---------------------------------------------------------------- 5. 已有可用 CPU 版不重复下载
_calls2 = []
_logs2 = []


def _fake_install2(python_exe, variant, log=print, **kw):
    _calls2.append(variant)
    if variant != "cpu":
        log("❌ 磁盘空间不足：C: 剩余 6.0 GB，安装 PyTorch（rocm-gfx1100）需要约 10 GB。")
        return False
    return True


try:
    bs.detect_gpu = lambda: _Gpu()
    bs.install_torch = _fake_install2
    # 回退前的探测：torch 还能 import 且是 CPU 版 → 应跳过重装
    bs.run = lambda *a, **k: _R("cpu\n")
    info2 = bs.install_torch_for_gpu("C:/fake/python.exe", "https://pypi.org/simple",
                                     log=_logs2.append)
    check("5a 已有可用 CPU 版 → 不再调 install_torch 装 cpu",
          _calls2 == ["rocm-gfx1103"], str(_calls2))
    check("5b 日志说明「跳过重装」",
          any("跳过重装" in x for x in _logs2), str(_logs2[-2:]))
finally:
    bs.detect_gpu, bs.install_torch, bs.run = _orig

# ---------------------------------------------------------------- 6. 下载失败不能先把旧 torch 卸掉
# 2026-12-06 改顺序：卸载挪到「包已下完、真要装」那一刻。否则 ROCm 640MB
# 一下失败，机器上连能用的 CPU 版都没了，回退只能再下一遍 126MB 的 CPU 包
# —— 客户 30KB/s 下了一个多小时，看到的就是「怎么又在下 torch」。
import tempfile                     # noqa: E402

_cmds = []
_orig2 = (bs.run, bs.pip_install, bs._free_gb)
try:
    class _R2:
        stdout = ""
        stderr = ""
        returncode = 0

    def _run_rec(*a, **k):
        if len(a) > 0 and isinstance(a[0], list):
            _cmds.append(" ".join(str(x) for x in a[0]))
        return _R2()

    bs.run = _run_rec
    # 2026-12-08：gfx1100/gfx1103 走 AMD 多架构包（stable.repo.amd.com）。
    # 第 1 段是 pip download，这里模拟它失败 —— 旧 torch 必须原地不动。
    _pipcalls = []

    def _pip_rec(*a, **k):
        _pipcalls.append(k.get("subcmd", "install"))
        return False

    bs.pip_install = _pip_rec
    bs._free_gb = lambda p: 999.0                    # 跳过磁盘预检
    with tempfile.TemporaryDirectory() as td:
        ok6 = bs.install_torch("C:/fake/python.exe", "rocm-gfx1100",
                               log=lambda *_: None, wheels_dir=td)
    check("6a 下载失败 → install_torch 返回 False", ok6 is False, str(ok6))
    check("6b 下载失败时没有执行 pip uninstall（旧 torch 保持可用）",
          not any("uninstall" in c for c in _cmds), str(_cmds))
    check("6c 下载阶段用的是 pip download（不是 install）",
          _pipcalls == ["download"], str(_pipcalls))
finally:
    (bs.run, bs.pip_install, bs._free_gb) = _orig2

# ---------------------------------------------------------------- 汇总
bad = [r for r in RESULTS if not r[1]]
print(f"\n{len(RESULTS) - len(bad)}/{len(RESULTS)} 通过")
sys.exit(1 if bad else 0)
