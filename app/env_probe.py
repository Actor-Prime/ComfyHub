# -*- coding: utf-8 -*-
"""环境检测的「加速后端」判定与文案（纯逻辑，零 Qt / 零 psutil 依赖）

2026-12-03 客户反馈（AMD Radeon 780M 截图）：环境管理页整列写着
「PyTorch CUDA」「非 N 卡，暂用 CPU 模式」，而 ROCm 版 torch 在 Python 侧
本来就把 HIP 伪装成 CUDA（`torch.cuda.is_available()` 为真、
`get_device_name(0)` 返回 AMD 卡名），于是 ROCm 环境被显示成
「CUDA 可用（AMD Radeon 780M Graphics）」——客户看到的就是
「我的卡明明是 ROCm，为什么写 CUDA」。

唯一可信的后端来源是 torch 自己：
  · ROCm 版 → `torch.version.hip` 有版本号、`torch.version.cuda` 是 None
  · CUDA 版 → `torch.version.cuda` 有版本号、`torch.version.hip` 是 None
  · CPU 版  → 两者都是 None
显卡厂商只能决定「标题默认叫什么」，不能替代实际探测（装错版本是常事，
AMD 机器上装着 CUDA 版 torch 也要如实说出来）。
"""

ROCM = "rocm"
CUDA = "cuda"
CPU = "cpu"


# ---------------- 后端判定 ----------------
def accel_backend(hip: str = "", cuda: str = "") -> str:
    """torch 的 hip / cuda 版本串 → 加速后端（rocm / cuda / cpu）

    hip 优先：理论上二者互斥，真撞上了按 ROCm 记（ROCm 构建才带 HIP 运行时，
    带 hip 的 torch 一定不是 CUDA 构建）。

    2026-12-07：CPU 版 torch 的 `torch.version.cuda` 是 None，取出来会被写成
    字符串 "cpu"，原来只看"非空"就判成 CUDA —— AMD 机器上第 3 项又冒出
    「CUDA cpu 已装」，正是客户投诉过的"把我当 N 卡"。
    """
    if str(hip or "").strip():
        return ROCM
    c = str(cuda or "").strip().lower()
    if c and c not in ("cpu", "none", "false", "0"):
        return CUDA
    return CPU


def backend_of_vendor(vendor: str) -> str:
    """显卡厂商 → 「该机器应该走哪个后端」的默认猜测（探测出结果前用）"""
    v = str(vendor or "").lower()
    if v == "nvidia":
        return CUDA
    if v == "amd":
        return ROCM
    return CPU


# ---------------- 检测项标题 / 描述 ----------------
def accel_title(backend: str) -> str:
    """第 3 项的标题：AMD → PyTorch ROCm，N 卡 → PyTorch CUDA"""
    b = str(backend or "").lower()
    if b == ROCM:
        return "PyTorch ROCm"
    if b == CUDA:
        return "PyTorch CUDA"
    return "PyTorch 加速"


def accel_desc(backend: str) -> str:
    """第 3 项的说明（一行）"""
    b = str(backend or "").lower()
    if b == ROCM:
        return "检测 ROCm（HIP）是否可用 GPU 加速"
    if b == CUDA:
        return "检测 CUDA 是否可用 GPU 加速"
    return "检测 PyTorch 是否可用 GPU 加速"


def driver_desc(vendor: str) -> str:
    """第 5 项「显卡驱动」的说明：AMD 上写 CUDA 上限没有意义"""
    v = str(vendor or "").lower()
    if v == "nvidia":
        return "检测驱动版本，判断支持的 CUDA 上限"
    if v == "amd":
        return "检测驱动与 ROCm 状态，判断可用的加速后端"
    return "检测驱动版本，判断可用的加速后端"


# ---------------- 检测结果文案 ----------------
def accel_result(ver: str = "", hip: str = "", cuda: str = "",
                 device: str = "", usable: bool = False,
                 vendor: str = "none", fail_reason: str = "") -> str:
    """第 3 项的状态文案（徽章里直接显示这个）

    · ROCm 环境 → 「ROCm 7.14.0 可用（AMD Radeon 780M Graphics）」
    · CPU 版 torch + AMD 卡 → 明确点名「是 CPU 版 + 可装 ROCm 版」，
      否则客户只看到「仅 CPU」，不知道点「修复」能换成 ROCm
    · fail_reason（2026-12-07）：上次 ROCm 尝试失败过 → 直接说清「没装上，
      但可以继续用」，别让客户以为环境是坏的、反复点修复
    """
    b = accel_backend(hip, cuda)
    ver = str(ver or "").strip() or "?"
    dev = str(device or "").strip()
    if b == ROCM:
        h = str(hip).strip()
        if usable:
            return f"ROCm {h} 可用（{dev}）" if dev else f"ROCm {h} 可用"
        return f"ROCm {h} 已装，显卡不可用（仅 CPU）"
    if b == CUDA:
        c = str(cuda).strip()
        if usable:
            return f"CUDA {c} 可用（{dev}）" if dev else f"CUDA {c} 可用"
        return f"CUDA {c} 已装，显卡不可用（仅 CPU）"
    if str(vendor or "").lower() == "amd":
        if fail_reason:
            return (f"仅 CPU（AMD 加速上次没装上：{fail_reason}）"
                    "—— 可继续使用，点「修复」可再试")
        return f"仅 CPU（torch {ver} 是 CPU 版）→ 可装 ROCm 版"
    return f"仅 CPU（torch {ver} 是 CPU 版）"


def accel_ok(usable: bool) -> bool:
    """第 3 项是否算通过（有 GPU 加速才算，CPU 版一律要露「修复」按钮）"""
    return bool(usable)


# ---------------- 第 5 项「显卡驱动」状态 ----------------
def driver_status(gpu) -> tuple:
    """显卡对象 → (状态文案, 是否通过)

    为什么 AMD 不再写「非 N 卡，暂用 CPU 模式」：
      780M 这类核显走的是 bootstrap.rocm_plan 的「家族内核兼容」
      （gfx1103 → gfx1100 + HSA_OVERRIDE_GFX_VERSION），明明有 ROCm 路径，
      却报「非 N 卡」把客户推到 CPU，等于把可用的加速功能藏起来。
    但只有真能装上 ROCm 的卡才给绿徽章：RDNA2 及更早的卡在 Windows 上
    确实没有 ROCm，DirectML 又没有 cp313 轮子，只能如实说 CPU。
    """
    vendor = str(getattr(gpu, "vendor", "none") or "none").lower()
    if vendor == "nvidia":
        drv = int(getattr(gpu, "driver", 0) or 0)
        tv = getattr(gpu, "torch_variant", "") or "cpu"
        return f"驱动 {drv} → 推荐写法 {tv}", drv >= 525
    if vendor == "amd":
        arch = str(getattr(gpu, "arch", "") or "").strip()
        try:
            from app.bootstrap import rocm_plan
            plan = rocm_plan(gpu)
        except Exception:                        # noqa: BLE001
            plan = {}
        if plan:
            if plan.get("native"):
                return f"ROCm 官方支持（{arch}）→ 可装 rocm wheel", True
            return (f"ROCm 可试（{arch} → {plan.get('arch')} 家族内核，需实测）", True)
        if arch:
            return f"{arch} 不支持 Windows ROCm → DirectML / CPU 模式", False
        return "AMD 显卡，架构未识别 → 暂用 CPU 模式", False
    if vendor == "intel":
        return "Intel 显卡 → DirectML / CPU 模式", False
    return "未检测到独立加速显卡，CPU 模式", False


# ---------------- 修复窗口标题 ----------------
def fix_title(idx: int, backend: str = CPU) -> str:
    """「正在修复：xxx」里的 xxx（第 3 项按后端叫 ROCm / CUDA）"""
    names = {0: "GIT", 1: "Python", 3: accel_title(backend)}
    return names.get(idx, "环境")


# ---------------- 运行环境只读展示（0.8.59）----------------
# 为什么要「读文件」而不是「import torch 问它」：
#   torch 的 import 是 3~10 秒（要加载 DLL、初始化 HIP/CUDA 运行时），
#   设置页一打开就卡这么久用户会以为软件死了。而 torch 的版本号、hip、
#   cuda 三个字段就明写在 `Lib/site-packages/torch/version.py` 里，
#   正则读一遍是毫秒级，且**不会触发任何运行时初始化**（装坏的 torch
#   也能读出版本号——这正是客户最需要看到的信息）。
# torch/version.py 有两种写法（2026-12-09 实测踩到）：
#   cuda = '13.0'                    ← 老版本 / 无类型标注
#   cuda: Optional[str] = '13.0'     ← torch 2.9+ 起加了标注
# 只匹配第一种会把 cu130 的 torch 判成「CPU 版」，正是客户投诉过的
# 「明明是 CUDA 版却显示 CPU」。所以中间的 `: 类型` 必须可选。
_TORCH_VER_RE = r"^{name}\s*(?::\s*[^=\n]+)?=\s*['\"]([^'\"]*)['\"]"


def _read_assign(text: str, name: str) -> str:
    """从 version.py 里取一个赋值（`cuda = None` 要读成空串而不是 "None"）"""
    import re
    m = re.search(_TORCH_VER_RE.format(name=name), text, re.M)
    return m.group(1).strip() if m else ""


def torch_meta(python_exe: str) -> dict:
    """解释器 → torch 版本信息（不 import torch，毫秒级）

    返回 {found, version, hip, cuda, backend, torch_dir}；
    found=False 表示这个解释器里没装 torch（或路径不对）。
    """
    import os
    exe = str(python_exe or "").strip()
    if not exe:
        return {"found": False, "version": "", "hip": "", "cuda": "",
                "backend": "", "torch_dir": ""}
    # 两种布局都要认：
    #   · 便携 Python / 整合包 → <python 目录>/Lib/site-packages
    #   · venv → <venv>/Lib/site-packages（exe 在 <venv>/Scripts 里）
    base = os.path.dirname(exe)
    if os.path.basename(base).lower() in ("scripts", "bin"):
        base = os.path.dirname(base)
    cands = [os.path.join(base, "Lib", "site-packages", "torch")]
    # Linux/macOS 或部分嵌入式布局：lib/pythonX.Y/site-packages
    lib = os.path.join(base, "lib")
    if os.path.isdir(lib):
        try:
            for d in sorted(os.listdir(lib)):
                if d.startswith("python"):
                    cands.append(os.path.join(lib, d, "site-packages", "torch"))
        except OSError:
            pass
    tdir = next((c for c in cands
                 if os.path.isfile(os.path.join(c, "version.py"))), cands[0])
    vfile = os.path.join(tdir, "version.py")
    if not os.path.isfile(vfile):
        return {"found": False, "version": "", "hip": "", "cuda": "",
                "backend": "", "torch_dir": tdir}
    try:
        with open(vfile, "r", encoding="utf-8", errors="replace") as f:
            text = f.read(4096)
    except OSError:
        return {"found": False, "version": "", "hip": "", "cuda": "",
                "backend": "", "torch_dir": tdir}
    ver = _read_assign(text, "__version__")
    hip = _read_assign(text, "hip")
    cuda = _read_assign(text, "cuda")
    # `cuda = None` 在文件里是裸 None（没有引号），正则匹配不到 → 空串，
    # 正好被 accel_backend 当 CPU 处理（0.8.55「CUDA cpu」误判的老坑）
    return {"found": bool(ver), "version": ver, "hip": hip, "cuda": cuda,
            "backend": accel_backend(hip, cuda) if ver else "",
            "torch_dir": tdir}


def python_version(python_exe: str, timeout: float = 8.0) -> str:
    """解释器版本串（3.13.16）；只起 python 本体，不 import 任何三方包"""
    import os
    import subprocess
    exe = str(python_exe or "").strip()
    if not exe or not os.path.isfile(exe):
        return ""
    try:
        r = subprocess.run(
            [exe, "-s", "-c",
             "import sys;print('%d.%d.%d' % sys.version_info[:3])"],
            capture_output=True, text=True, timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return (r.stdout or "").strip().splitlines()[-1].strip() if r.stdout else ""
    except Exception:                            # noqa: BLE001
        return ""
