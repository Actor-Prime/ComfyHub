# -*- coding: utf-8 -*-
"""环境引导模块：为最终用户一键装齐 ComfyUI 运行环境
覆盖：显卡检测 / 便携 Python / ComfyUI 源码 / torch / 依赖 / 便携 Git
所有下载内置断点续传 + 国内镜像回退，不依赖外部脚本。
"""
import os
import re
import sys
import ssl
import json
import shutil
import hashlib
import urllib.request
import urllib.parse
import subprocess

from app.winsub import run
from dataclasses import dataclass, field

# ---------------- 常量 ----------------
# 便携 Python：python-build-standalone 免安装版（完整标准库 + pip，解压即用，
# 不写注册表、无安装器、无 Burn 缓存 —— 彻底绕开官方安装器的静默跳过/挂起问题）
PY_VERSION_TAG = "20261013"
PY_VERSION_STR = "3.13.16"
PY_TARBALL = (f"cpython-{PY_VERSION_STR}+{PY_VERSION_TAG}"
              "-x86_64-pc-windows-msvc-install_only_stripped.tar.gz")
PY_TARBALL_URLS = [
    # npmmirror 二进制镜像（国内首选，实测 7MB/s）
    f"https://registry.npmmirror.com/-/binary/python-build-standalone/"
    f"{PY_VERSION_TAG}/{PY_TARBALL.replace('+', '%2B')}",
    # gh-proxy 加速
    "https://gh-proxy.com/https://github.com/astral-sh/python-build-standalone/releases/download/"
    f"{PY_VERSION_TAG}/{PY_TARBALL.replace('+', '%2B')}",
    # 可配置代理 + GitHub 直连兜底
    "{proxy}https://github.com/astral-sh/python-build-standalone/releases/download/"
    f"{PY_VERSION_TAG}/{PY_TARBALL.replace('+', '%2B')}",
    "https://github.com/astral-sh/python-build-standalone/releases/download/"
    f"{PY_VERSION_TAG}/{PY_TARBALL.replace('+', '%2B')}",
]
GET_PIP_URLS = [
    "https://mirrors.aliyun.com/pypi/get-pip.py",
    "https://bootstrap.pypa.io/get-pip.py",
]
COMFYUI_ZIP_URLS = [
    # 公共加速（200-400KB/s；偶发超时/断流会被自动换源）
    # 注：gitee.com/mirrors 的 archive 地址对程序请求只返回 HTML 登录页，不可用
    "https://gh-proxy.com/https://codeload.github.com/comfyanonymous/ComfyUI/zip/refs/heads/master",
    # 用户自定义代理（界面填了才生效；为空时该项会被自动过滤）
    "{proxy}https://codeload.github.com/comfyanonymous/ComfyUI/zip/refs/heads/master",
    # 直连兜底（支持断点续传，速度慢但稳）
    "https://codeload.github.com/comfyanonymous/ComfyUI/zip/refs/heads/master",
]
COMFYUI_MANAGER_URLS = [
    "https://gh-proxy.com/https://codeload.github.com/Comfy-Org/ComfyUI-Manager/zip/refs/heads/main",
    "{proxy}https://codeload.github.com/Comfy-Org/ComfyUI-Manager/zip/refs/heads/main",
    "https://codeload.github.com/Comfy-Org/ComfyUI-Manager/zip/refs/heads/main",
]
MINGIT_VERSION = "2.47.1"
MINGIT_URLS = [
    f"https://registry.npmmirror.com/-/binary/git-for-windows/v{MINGIT_VERSION}.windows.1/MinGit-{MINGIT_VERSION}-64-bit.zip",
    f"https://github.com/git-for-windows/git/releases/download/v{MINGIT_VERSION}.windows.1/MinGit-{MINGIT_VERSION}-64-bit.zip",
]
# PyPI 镜像（安装依赖用）
PYPI_MIRRORS = {
    "阿里云": "https://mirrors.aliyun.com/pypi/simple/",
    "清华": "https://pypi.tuna.tsinghua.edu.cn/simple",
    "上交": "https://mirrors.sjtug.sjtu.edu.cn/pypi/web/simple/",
    "官方": "https://pypi.org/simple/",
}
# torch 变体：驱动版本 → 推荐索引
TORCH_VARIANTS = {
    "cu130": {"index": "https://download.pytorch.org/whl/cu130", "min_driver": 580},
    "cu126": {"index": "https://download.pytorch.org/whl/cu126", "min_driver": 525},
    "cpu":   {"index": "https://pypi.org/simple",               "min_driver": 0},
}


# ---------------- AMD 架构识别（2026-11-18 起兼容 AMD 独立显卡/核显） ----------------
# Windows 上让 AMD 卡跑 PyTorch 只有 ROCm 一条正路，而 ROCm 的 wheel 是**按 gfx
# 架构分发**的（gfx1100 / gfx1101 / gfx1200 / gfx1151 …）。装错架构 = 装了个
# 看不见显卡的 torch，用户只会看到「装了 5GB 还是 CPU 速度」。所以第一步必须把
# 「商品名」翻译成「gfx 架构」。
#
# 依据 AMD ROCm 兼容矩阵（2026-10 版，Linux/Windows 已统一列表）。
# **不在表里的卡一律 rocm_ok=False**——官方没点名的卡不能假设能跑，同代也不行
# （例：Radeon 780M 是 RDNA3，却不在 Windows ROCm 列表内）。
_AMD_ARCH = (
    # ---- RDNA 4（gfx1201 / gfx1200）----
    (("rx 9070 xt", "rx 9070 gre", "rx 9070", "r9700"), "gfx1201", True),
    (("rx 9060 xt", "rx 9060", "rx 9050"), "gfx1200", True),
    # ---- RDNA 3 独立显卡（gfx1100 / gfx1101 / gfx1102）----
    (("rx 7900 xtx", "rx 7900 xt", "rx 7900 gre", "w7900", "w7800"), "gfx1100", True),
    (("rx 7800 xt", "rx 7700 xt", "rx 7700"), "gfx1101", True),
    (("rx 7600 xt", "rx 7600"), "gfx1102", True),
    # ---- RDNA 3.5 核显（Strix Halo / Strix Point）----
    (("8060s", "8050s", "890m", "880m"), "gfx1151", True),
    # ---- RDNA 3 核显（Phoenix / Hawk Point）：Windows ROCm 不支持 ----
    (("780m", "760m", "740m"), "gfx1103", False),
    # ---- RDNA 2 独立显卡：Windows ROCm 不支持（Linux 才行）----
    (("rx 6950", "rx 6900", "rx 6800", "rx 6750", "rx 6700", "rx 6650",
      "rx 6600", "rx 6500", "w6800"), "gfx1030", False),
    (("680m", "660m"), "gfx1032", False),
    # ---- RDNA 1 ----
    (("rx 5700", "rx 5600", "rx 5500"), "gfx1010", False),
)

# gfx 架构 → ROCm nightly 的 index-url。稳定的 repo.radeon.com 只发 cp312，
# 而本项目便携 Python 是 3.13，所以只能走 nightly（实测有 cp313-win_amd64）。
_AMD_ROCM_INDEX = {
    "gfx1201": "https://rocm.nightlies.amd.com/v2/gfx120X-all/",
    "gfx1200": "https://rocm.nightlies.amd.com/v2/gfx120X-all/",
    "gfx1100": "https://rocm.nightlies.amd.com/v2/gfx110X-all/",
    "gfx1101": "https://rocm.nightlies.amd.com/v2/gfx110X-all/",
    "gfx1102": "https://rocm.nightlies.amd.com/v2/gfx110X-all/",
    "gfx1151": "https://rocm.nightlies.amd.com/v2/gfx1151/",
}

# ---------------------------------------------------------------- AMD 多架构包
# 2026-12-08（客户 780M 第五次现场）：AMD 官方在 Windows 上改了发行方式 ——
# 不再发「一个 torch 打天下」的 nightly，而是按 GPU 架构拆成
# amd-torch-device-gfxXXXX，用 `torch[device-gfxXXXX]` extra 拉对应内核 +
# ROCm 运行时（rocm[libraries] / rocm-sdk-*）。
#
# 这正好解释了客户那两次失败：老 nightly 里 torch 的 METADATA 写着
#   Requires-Dist: rocm==7.14.0a20260611
# 而 gfx110X-all 源里根本没有叫 rocm 的包（只有 torch/torchvision），
# pip 必然 No matching distribution → 回退 CPU。**不是网络问题，是源本身缺依赖。**
#
# 新源实测（2026-12-08，本机直连 1.8s 响应）：
#   · https://stable.repo.amd.com/rocm/whl-next/ 可达，102 个包
#   · torch 的 METADATA 有 Provides-Extra: device-gfx1103，
#     且 Requires-Dist: amd-torch-device-gfx1103 == 2.15.0+rocm10.2.0
#   · 源自包含 filelock / sympy / networkx / jinja2 / fsspec / numpy / pillow
#     / typing-extensions / setuptools —— 通用依赖不用另配镜像
#   · 有 cp313-win_amd64 轮子，支持 Python 3.11~3.14（官方文档）
#   · 体积：torch 109MB + device-gfx1103 50MB + device-gfx110x 307MB，
#     比 nightly 的 3~5GB 小一个量级
#   · 原生 gfx1103 内核 → **不需要 HSA_OVERRIDE_GFX_VERSION 伪装**
_AMD_STABLE_INDEX = "https://stable.repo.amd.com/rocm/whl-next/"

# 已在真机跑通的版本组合（2026-12-08，客户 cjj 的 780M 现场）
#
# 为什么不「取最新」：pip 不钉版本会拿 2.15.0+rocm10.2.0，而本机没有 AMD 卡，
# 那条路只验到 import（HIP 7.17 加载成功），**没人见过它在 780M 上出图**。
# 客户这套是唯一跑通了完整链路的组合：
#     ComfyUI 启动 → Total VRAM 7351 MB → Device: cuda:0 ... 780M : native
#     → DynamicVRAM enabled → 实例 102 秒就绪
# 所以 780M 优先钉这个组合；源里下架时自动退回「取最新」，不把用户卡死。
#
# 值 = (torch, torchvision, torchaudio)，均为 +rocm10.0.0 构建。
_AMD_VERIFIED_COMBO = {
    "gfx1103": ("2.13.0+rocm10.0.0", "0.28.0+rocm10.0.0", "2.11.0.2+rocm10.0.0"),
}

# 该源已发布的 torch device 架构（2026-12-08 抓取，28 个）
_AMD_DEVICE_ARCHS = {
    "gfx1010", "gfx1011", "gfx1012", "gfx1030", "gfx1031", "gfx1032",
    "gfx1033", "gfx1034", "gfx1035", "gfx1036", "gfx1100", "gfx1101",
    "gfx1102", "gfx1103", "gfx1150", "gfx1151", "gfx1152", "gfx1153",
    "gfx1200", "gfx1201", "gfx1250", "gfx908", "gfx90a", "gfx942", "gfx950",
}


def amd_arch_of(name: str) -> tuple:
    """AMD 显卡商品名 → (gfx 架构, 是否在 Windows ROCm 支持列表)

    返回 ("", False) 表示认不出来。**宁可走 CPU/DirectML 也不猜架构**：
    猜错会装一个看不见显卡的 torch，比明确告知不支持更糟。
    """
    low = str(name or "").lower()
    if not low:
        return "", False
    for keys, arch, ok in _AMD_ARCH:
        if any(k in low for k in keys):
            return arch, ok
    return "", False


def amd_rocm_index(arch: str) -> str:
    """gfx 架构 → ROCm wheel 的 index-url（空串 = 没有可用源）"""
    return _AMD_ROCM_INDEX.get(str(arch or "").strip().lower(), "")


# 「家族冒充」（2026-11-19）：gfx1103 是 Phoenix / Hawk Point 核显（Radeon
# 780M / 760M / 740M），架构上属于 RDNA3、与 gfx1100 同一 wave32 指令集家族，
# 只是不在 AMD 的 Windows ROCm 官方列表里。用 gfx110X-all 的 wheel 加
# HSA_OVERRIDE_GFX_VERSION 让运行时按 gfx1100 的 kernel 走，是社区验证过的路径。
# ⚠️ 属于实验性：**必须现场实测**，失败要能干净退回 DML/CPU。
_ROCM_FAMILY_HACK = {
    "gfx1103": ("gfx1100", "11.0.0"),
}


# ---------------------------------------------------------------- ROCm 失败记忆
# 2026-12-07（客户 780M 第二次现场）：他点「重试」→ ROCm 下载失败 → 回退 CPU →
# 复验说「未通过，点重试可装加速版」→ 再点 → 再失败……界面把唯一出路写成
# 「重试」，而重试在他那条网络上永远走不通，于是「没办法完成安装」。
# 记一笔失败，下次检测就能直接说「上次没装上（原因），可以先用 CPU 继续」。
_ROCM_FAIL_FILE = "rocm_attempt.json"
_ROCM_FAIL_TTL_H = 24


def rocm_failure_path() -> str:
    from app.paths import data_root
    return os.path.join(data_root(), _ROCM_FAIL_FILE)


def record_rocm_failure(reason: str, arch: str = "") -> None:
    """记下这次 ROCm 尝试失败（时间 / 原因 / 架构）；写不进去也不影响安装"""
    try:
        import datetime as _dt
        import json as _json
        p = rocm_failure_path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            _json.dump({"at": _dt.datetime.now().isoformat(timespec="seconds"),
                        "reason": str(reason or "")[:300],
                        "arch": str(arch or "")}, f, ensure_ascii=False)
    except Exception:                       # noqa: BLE001
        pass


def rocm_recent_failure(hours: int = _ROCM_FAIL_TTL_H) -> dict:
    """最近 hours 小时内失败过 → {at, reason, arch}；否则 {}"""
    try:
        import datetime as _dt
        import json as _json
        p = rocm_failure_path()
        if not os.path.isfile(p):
            return {}
        with open(p, encoding="utf-8") as f:
            d = _json.load(f)
        at = _dt.datetime.fromisoformat(str(d.get("at") or ""))
        if (_dt.datetime.now() - at).total_seconds() > hours * 3600:
            return {}
        return d if isinstance(d, dict) else {}
    except Exception:                       # noqa: BLE001
        return {}


def clear_rocm_failure() -> None:
    """ROCm 真装成了 → 抹掉失败记录（否则以后检测一直劝他"上次失败了"）"""
    try:
        os.remove(rocm_failure_path())
    except OSError:
        pass


def rocm_plan(gpu: "GpuInfo") -> dict:
    """AMD 显卡 → ROCm 安装方案（{} = 不该走 ROCm）

    返回键：
      arch     实际用于选 wheel 的 gfx 架构（家族冒充时是 gfx1100）
      index    ROCm wheel 的 index-url
      hsa      需要注入的 HSA_OVERRIDE_GFX_VERSION（空串 = 不用）
      native   True = AMD 官方 Windows 列表内的卡
      variant  install_torch 用的变体名（"rocm-gfx1100"）
      note     给 UI 显示的一句话（含风险提示）
    """
    if str(getattr(gpu, "vendor", "") or "").lower() != "amd":
        return {}
    arch = str(getattr(gpu, "arch", "") or "").strip().lower()
    if not arch:
        return {}                       # 认不出架构就不猜（猜错=装个看不见显卡的 torch）
    native = bool(getattr(gpu, "rocm_ok", False))
    # 2026-12-08：AMD 官方已发布 Windows「多架构包」。原本会走 ROCm 的卡
    # （官方支持列表内 + 家族冒充表里的 gfx1103）现在优先用原生 device 包：
    # 不需要 HIP SDK，也不需要 HSA_OVERRIDE_GFX_VERSION。
    # RDNA2/RDNA1（rocm_ok=False 且不在冒充表）保持原样走 CPU —— 它们虽然也
    # 有 device 包，但不在本次改动范围内，不扩大试验面。
    if arch in _AMD_DEVICE_ARCHS and (native or arch in _ROCM_FAMILY_HACK):
        note = "AMD 官方多架构包（device-%s，原生内核）" % arch
        if not native:
            note += "；该卡不在官方支持列表，实验性，需实测"
        return {"arch": arch, "index": _AMD_STABLE_INDEX, "hsa": "",
                "native": native, "variant": "rocm-" + arch,
                "note": note, "multiarch": True}
    # ---- 老路兜底：nightly + 家族冒充（AMD 尚未发 device 包的架构）----
    hsa = ""
    target = arch
    if not native:
        hack = _ROCM_FAMILY_HACK.get(arch)
        if not hack:
            return {}                   # RDNA2 / RDNA1：Windows ROCm 无解，走 DML/CPU
        target, hsa = hack
    idx = amd_rocm_index(target)
    if not idx:
        return {}
    if native:
        note = "AMD 官方 Windows ROCm 支持，可直接装"
    else:
        note = ("不在官方支持列表，按 %s 家族内核运行"
                "（HSA_OVERRIDE_GFX_VERSION=%s，实验性，需实测）" % (target, hsa))
    return {"arch": target, "index": idx, "hsa": hsa, "native": native,
            "variant": "rocm-" + target, "note": note}


def is_rocm_variant(variant: str) -> bool:
    """install_torch 的变体名是否为 ROCm（"rocm-gfx1100"）"""
    return str(variant or "").lower().startswith("rocm-")


def torch_tag_of(variant: str, cuda: str = "", hip: str = "") -> str:
    """**实际装上的** torch 后端标签：ROCm/HIP > CUDA > CPU

    2026-12-06 客户（Radeon 780M）反馈：ROCm 没装成、回退到 CPU 版之后，
    结论行仍按「本来打算装的方案」打印成「CUDA」——AMD 机器上写着 CUDA，
    用户直接认定「软件把我当 N 卡了，所以还是走 CUDA」。

    标签必须由**实际变体 + 实际运行时字段**决定，不能由计划决定：
      · hip 非空 → 真的是 ROCm
      · variant 还是 rocm-* 但 hip 空 → ROCm 装了没生效
      · variant 是 cpu（含回退后的）→ 就是 CPU，不许提 CUDA
    """
    if hip:
        return "ROCm/HIP " + str(hip)
    v = str(variant or "").lower()
    if v.startswith("rocm-"):
        return "ROCm"
    if v.startswith("cu") and str(cuda or "").lower() != "cpu":
        return "CUDA " + str(cuda)
    return "CPU"


def fallback_reason(lines) -> str:
    """从安装日志里摘出「为什么回退到 CPU」的一句话

    原来只有一句「失败原因见上文日志」——日志动辄几百行，客户找不到根因，
    只会重复点「重试」再失败一次（2026-12-06 客户现场就是这样）。
    """
    blob = "\n".join(str(x) for x in (lines or []))
    if "磁盘空间不足" in blob:
        for ln in blob.splitlines():
            if "磁盘空间不足" in ln:
                return ln.strip()          # 自带「剩余 X GB / 需要 Y GB」，最有信息量
        return "磁盘空间不足"
    for key, tip in (
        ("没有匹配当前 Python 的 Windows torch 轮子",
         "ROCm 源里没有适配当前 Python 版本的轮子"),
        ("没有 HIP 运行时", "ROCm 包装上了但 HIP 运行时没生效（等于还是 CPU）"),
        # 必须排在笼统的 "No matching distribution" 前面：客户 780M 现场报的就是
        # 「No matching distribution found for rocm==7.14.0a...」，真实原因是
        # torch 的 ROCm 版依赖 AMD 的 rocm 运行时包，而依赖是从 PyPI 镜像解析的。
        ("No matching distribution found for rocm",
         "ROCm 运行时包（rocm）没装上——AMD 源不通或版本对不上"),
        ("安装后自检失败", "torch 导入崩溃（多为磁盘空间不足或文件损坏）"),
        ("索引失败", "读不到 ROCm 索引（网络不通）"),
        ("No matching distribution", "源里没有适配当前 Python 的轮子"),
        ("校验失败", "下载的包校验不通过（传输损坏）"),
        ("未完成", "下载未完成（超时/中断）"),
        ("下载失败", "下载中断"),
        ("Cannot", "依赖解析失败"),
    ):
        if key in blob:
            return tip
    return "原因见上方日志"


# 核显特征：共享系统内存，显存不是独占的，不能按「显存够大就能跑大模型」来判断。
# 另外实测（RX 9070 XT + 同机 iGPU）：核显 offload 后 pp 从 385 掉到 31 t/s，
# 所以核显默认不该开 llama.cpp 的 -ngl。
_IGPU_TOKENS = ("8060s", "8050s", "890m", "880m", "780m", "760m", "740m",
                "680m", "660m", "radeon(tm) graphics", "radeon graphics",
                "iris", "uhd graphics", "hd graphics", "xe graphics")

# Vega 核显（Vega 3/6/7/8/11）与 Vega 独显（RX Vega 56/64）名字只差一个数字，
# 用子串匹配会把 "RX Vega 64" 里的 "vega 6" 当成核显——必须带词尾边界。
_VEGA_IGPU_RE = re.compile(r"vega\s*(11|8|7|6|3)\b")


def is_igpu_name(name: str) -> bool:
    """显卡名是否为核显（集成显卡 / APU 内建）"""
    low = str(name or "").lower()
    if not low:
        return False
    if any(k in low for k in _IGPU_TOKENS):
        return True
    if "vega" in low:
        if "rx vega" in low:           # RX Vega 56/64 是独立显卡
            return False
        return bool(_VEGA_IGPU_RE.search(low))
    return False


def pick_backend(gpu: "GpuInfo", dml_ok: bool = True) -> str:
    """该机器最终走哪个加速后端：cuda / rocm / dml / cpu

    2026-11-18 用户口径：不在 Windows ROCm 支持列表的 AMD 卡（RX 6000、780M
    核显等）用 DirectML 兜底，而不是直接掉回 CPU。
    """
    if gpu.vendor == "nvidia":
        return "cuda"
    if gpu.vendor == "amd":
        if gpu.arch and gpu.rocm_ok:
            return "rocm"
        return "dml" if dml_ok else "cpu"
    if gpu.vendor == "intel":
        return "dml" if dml_ok else "cpu"
    return "cpu"


def pick_torch_variant(gpu: "GpuInfo") -> tuple:
    """该显卡该装哪个 torch 变体 → (variant, rocm_plan)

    N 卡 → (cu126/cu130, {})；AMD 能走 ROCm（含 gfx1103 家族冒充）→
    ("rocm-gfx1100", plan)；其余 → ("cpu", {})。

    2026-12-02 修（客户 780M 反馈）：向导与环境页原先直接取
    gpu.torch_variant —— 那个字段只有 cu126/cu130/cpu 三种值（NVIDIA 语义），
    AMD 机器永远是 "cpu"，于是装完 CPU 版、复验时才弹一句「可装 ROCm 版
    启用显卡加速」，却没有任何安装入口。full_setup 走的是 rocm_plan，
    两条路径口径不一致，这里统一成一个函数。
    """
    plan = rocm_plan(gpu)
    if plan:
        return plan["variant"], plan
    return (getattr(gpu, "torch_variant", "") or "cpu"), {}


def reg_cards() -> list:
    """从注册表枚举所有显示适配器：[(name, pnp_device_id, vram_mb)]

    为什么不用 WMI：
      · `AdapterRAM` 是 **uint32**，显存超过 4 GB 就回绕（12 GB 卡会报成 4GB 左右
        的诡异值），而显存正是「能不能跑 SDXL / 大图 / 大模型」的第一判据；
      · `wmi` 是可选第三方依赖，少装一个包就让整条 AMD 支持失效，不能接受。
    注册表 `HardwareInformation.qwMemorySize` 是 64 位值，不溢出；winreg 是标准库。
    读不到就返回空列表，调用方退回默认 CPU。
    """
    out = []
    try:
        import winreg
    except ImportError:
        return out
    base = (r"SYSTEM\CurrentControlSet\Control\Class"
            r"\{4d36e968-e325-11ce-bfc1-08002be10318}")
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base)
    except OSError:
        return out
    try:
        idx = 0
        while True:
            try:
                sub = winreg.EnumKey(root, idx)
            except OSError:
                break                      # 枚举结束
            idx += 1
            if not sub.isdigit():
                continue
            k = None
            try:
                k = winreg.OpenKey(root, sub)
                try:
                    name = str(winreg.QueryValueEx(k, "DriverDesc")[0] or "").strip()
                except OSError:
                    name = ""
                if not name:
                    continue
                pnp = ""
                for fld in ("MatchingDeviceId", "HardwareID"):
                    try:
                        v = winreg.QueryValueEx(k, fld)[0]
                        if isinstance(v, (list, tuple)):
                            v = v[0] if v else ""
                        if v and not pnp:
                            pnp = str(v)
                    except OSError:
                        pass
                vram_mb = 0
                try:
                    size = winreg.QueryValueEx(
                        k, "HardwareInformation.qwMemorySize")[0]
                    if isinstance(size, int) and size > 0:
                        vram_mb = int(size // (1024 * 1024))
                except OSError:
                    pass                   # 虚拟适配器没有这个值，属正常
                out.append((name, pnp, vram_mb))
            except OSError:
                pass
            finally:
                if k is not None:
                    try:
                        k.Close()
                    except OSError:
                        pass
    finally:
        try:
            root.Close()
        except OSError:
            pass
    return out


# 厂商判定的名字特征（注册表 DriverDesc 通常是 "AMD Radeon RX 7900 XTX" 这种）
_VENDOR_RANK = {"nvidia": 0, "amd": 1, "intel": 2}
# 虚拟/基础显示适配器一律不当显卡（远程桌面、Hyper-V、MS 基本显示）
_FAKE_GPU_TOKENS = ("microsoft basic display", "remote display", "hyper-v",
                    "virtual", "parsec", "spacedesk", "idd")


def _vendor_of(name: str) -> str:
    """显卡名 → 厂商（nvidia / amd / intel / 空）"""
    low = str(name or "").lower()
    if any(k in low for k in ("nvidia", "geforce", "quadro", "rtx ", "gtx ")):
        return "nvidia"
    if any(k in low for k in ("amd", "radeon", "advanced micro devices", "ati ")):
        return "amd"
    if any(k in low for k in ("intel", "iris", "uhd graphics", "arc ")):
        return "intel"
    return ""


def is_fake_gpu(name: str) -> bool:
    """虚拟 / 基础显示适配器（不能当显卡用来加速）"""
    low = str(name or "").lower()
    return any(k in low for k in _FAKE_GPU_TOKENS)


def best_card(cards) -> "tuple | None":
    """从多张卡里挑最该用的那张：独立显卡优先 → 厂商优先级 → 显存大优先

    笔记本常见「AMD 独显 + Intel 核显」或「N 卡 + AMD 核显」双适配器，取错一张
    就会把独显判成核显、或者拿核显去跑 5GB 的 ROCm 包。
    """
    real = [c for c in (cards or []) if not is_fake_gpu(c[0])]
    if not real:
        return None
    def _key(c):
        name, _pnp, vram = c
        return (is_igpu_name(name),
                _VENDOR_RANK.get(_vendor_of(name), 9),
                -int(vram or 0))
    return sorted(real, key=_key)[0]


# ---------------- 数据类 ----------------
@dataclass
class GpuInfo:
    vendor: str = "none"        # nvidia / amd / intel / none
    name: str = ""
    vram_mb: int = 0
    driver: int = 0             # NVIDIA 驱动主版本号
    torch_variant: str = "cpu"  # cu130 / cu126 / cpu（NVIDIA 专用，保持既有语义）
    # ---- AMD / 后端选择（2026-11-18）----
    arch: str = ""              # AMD 的 gfx 架构（gfx1100 等）；认不出为空
    rocm_ok: bool = False       # 是否在 AMD Windows ROCm 支持列表
    is_igpu: bool = False       # 核显（共享内存，不能按显存策划模型）
    backend: str = "cpu"        # 最终加速后端：cuda / rocm / dml / cpu

    @property
    def label(self) -> str:
        if self.vendor == "nvidia":
            # 裸构造的 GpuInfo（或没装 nvidia-smi 时）torch_variant 还停在默认
            # "cpu"，直接拿它拼文案会写成「推荐 torch cpu」，自相矛盾。
            tv = self.torch_variant if self.torch_variant != "cpu" else "cu126"
            return f"{self.name}（{self.vram_mb}MB，驱动 {self.driver}）→ 推荐 torch {tv}"
        if self.vendor == "amd":
            kind = "核显" if self.is_igpu else "独显"
            plan = rocm_plan(self)
            if plan:
                # 家族冒充的卡（gfx1103 核显）不能写成「官方支持」
                tag = ("推荐 ROCm 加速" if plan["native"] else
                       "可试 ROCm 加速（官方 device 包，需实测）")
                return (f"{self.name}（{kind}，{self.vram_mb}MB，{self.arch}）→ {tag}")
            if self.arch:
                # 别写「用 DirectML 加速」：torch-directml 只有 cp312 轮子，
                # 便携 Python 是 3.13，装不上（2026-11-19 实测 PyPI 全量标签）。
                return (f"{self.name}（{kind}，{self.vram_mb}MB，{self.arch}）"
                        "→ Windows 无 ROCm 支持，建议按 CPU 推理")
            return (f"{self.name}（{kind}，{self.vram_mb}MB）"
                    "→ 未识别型号，按 CPU 推理")
        if self.vendor == "intel":
            return (f"{self.name}（{self.vram_mb}MB）"
                    "→ 无可用加速后端，按 CPU 推理")
        return "未检测到可用显卡 → CPU 版 torch"
        return "未检测到可用显卡 → CPU 版 torch"


@dataclass
class SetupReport:
    lines: list = field(default_factory=list)
    def log(self, msg: str):
        self.lines.append(msg)
        return msg


# ---------------- 显卡检测 ----------------
_GPU_CACHE = None   # 显卡不会变，进程内只探测一次


def detect_gpu() -> GpuInfo:
    global _GPU_CACHE
    if _GPU_CACHE is None:
        _GPU_CACHE = _detect_gpu_impl()
    return _GPU_CACHE


def _detect_gpu_impl() -> GpuInfo:
    gpu = GpuInfo()
    # 1) NVIDIA：优先 nvidia-smi（唯一能同时给出显存 + 驱动版本的来源）
    smi = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "nvidia-smi.exe")
    if os.path.isfile(smi):
        try:
            out = run(
                [smi, "--query-gpu=name,memory.total,driver_version",
                 "--format=csv,noheader"], capture_output=True, timeout=15, text=True)
            if out.returncode == 0 and out.stdout.strip():
                name, mem, drv = [x.strip() for x in out.stdout.splitlines()[0].split(",")]
                gpu.vendor, gpu.name = "nvidia", name
                try:
                    # nvidia-smi 返回 "12282 MiB"，剥掉单位再转
                    import re as _re
                    gpu.vram_mb = int(_re.sub(r"[^\d]", "", mem) or 0)
                except (ValueError, TypeError):
                    gpu.vram_mb = 0
                try: gpu.driver = int(drv.split(".")[0])
                except (ValueError, IndexError): pass
                # 驱动够新用 cu130，否则 cu126
                if gpu.driver >= TORCH_VARIANTS["cu130"]["min_driver"]:
                    gpu.torch_variant = "cu130"
                else:
                    gpu.torch_variant = "cu126"
                gpu.backend = "cuda"
                return gpu
        except Exception:
            pass
    # 2) 注册表枚举（纯标准库，不依赖可选的 wmi 包）：AMD / Intel / 没装 smi 的 N 卡
    card = best_card(reg_cards())
    if card is None:
        card = _best_card_from_wmi()       # 最后手段，显存可能因 uint32 溢出不准
    if card is not None:
        _fill_gpu(gpu, card)
    return gpu


def _best_card_from_wmi() -> "tuple | None":
    """注册表读不到时的兜底：可选的 wmi 包（显存字段是 uint32，>4GB 会失真）"""
    try:
        import wmi  # 可选依赖
    except Exception:
        return None
    try:
        cards = []
        for c in wmi.WMI().Win32_VideoController():
            nm = str(getattr(c, "Name", "") or "").strip()
            if not nm:
                continue
            try:
                raw = int(getattr(c, "AdapterRAM", 0) or 0)
            except (TypeError, ValueError):
                raw = 0
            vram = raw // (1024 * 1024) if raw > 0 else 0
            cards.append((nm, str(getattr(c, "PNPDeviceID", "") or ""), vram))
        return best_card(cards)
    except Exception:
        return None


def _fill_gpu(gpu: GpuInfo, card) -> None:
    """把一张卡的结果填进 GpuInfo（含 AMD 架构识别、核显判定、后端选择）"""
    name, _pnp, vram_mb = card
    vendor = _vendor_of(name)
    gpu.name = name
    gpu.vram_mb = int(vram_mb or 0)
    gpu.vendor = vendor or "none"
    gpu.is_igpu = is_igpu_name(name)
    if vendor == "nvidia":
        # 没有 nvidia-smi 就拿不到驱动版本，按兼容面最广的 cu126 索引
        gpu.torch_variant = "cu126"
    elif vendor == "amd":
        gpu.arch, gpu.rocm_ok = amd_arch_of(name)
    gpu.backend = pick_backend(gpu)


# ---------------- 下载器（断点续传 + 多源重试） ----------------
# 公共加速代理域名（这些域名证书常过期/自签，需宽松校验；直连仍严格校验）
_PROXY_HOSTS = ("gh-proxy.com", "ghproxy.", "gh.llkk.cc", "ghfast.top",
                "gh.ddlc.top", "ghp.ci", "ghproxy.cc",
                # 2026-11-15 实测：hf-mirror.com 的证书在部分网络/中间设备下报
                # "certificate has expired"，严格校验会直接下载失败（可选组件
                # 拉 GGUF 时踩到）。镜像站与模型文件本身有体积与哈希校验兜底，
                # 这里按既有「加速域名走宽松 SSL」的约定处理。
                "hf-mirror.com")
_SSL_LOOSE = None


def _proxy_hosts() -> tuple:
    """加速/镜像域名集合 = 内置名单 + 用户自定义的模型镜像端点。

    2026-11-16：端点可在设置里改成自建反代（app.mirror），自建反代同样
    常见自签/过期证书，必须一并走宽松校验，否则换完端点立刻下不动。
    """
    from app import mirror
    extra = mirror.extra_hosts()
    return _PROXY_HOSTS + extra if extra else _PROXY_HOSTS


def _ssl_ctx_for(url: str):
    """代理加速域名 → 宽松 SSL（证书过期也能用）；其余 → 默认严格校验"""
    global _SSL_LOOSE
    host = url.split("//", 1)[-1].split("/", 1)[0].lower()
    if any(h in host for h in _proxy_hosts()):
        if _SSL_LOOSE is None:
            import ssl as _ssl
            ctx = _ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = _ssl.CERT_NONE
            _SSL_LOOSE = ctx
        return _SSL_LOOSE
    return None   # None = urllib 默认严格校验


def _http_get(url: str, timeout: int = 60) -> urllib.request.Request:
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ComfyHub/0.2",
    })
    return req


def _looks_like_error_page(head: bytes, ctype: str = "") -> bool:
    """首块像不像网页/JSON 错误页（镜像反爬、登录墙、限流提示）。

    2026-11-15 改：原来是「必须是 ZIP/GZIP/TAR 头」的白名单，结果 GGUF 模型
    （文件头 "GGUF"）和其它非压缩产物全被误杀成"响应不是压缩包"。
    这里翻成黑名单 —— 只否决明确的 HTML/XML/JSON 错误体，其余一律放行。
    """
    if "text/html" in (ctype or "").lower():
        return True
    h = (head or b"")[:512].lstrip().lower()
    if h.startswith((b"<!doctype", b"<html", b"<?xml", b"<head", b"<body")):
        return True
    if h[:1] in (b"{", b"[") and (b'"error"' in h or b'"code"' in h
                                  or b'"message"' in h):
        return True
    return False


def _sha256_of(path: str) -> str:
    """计算文件 sha256（大文件分块读取）"""
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _unzip(zpath: str, dest: str, strip_root: bool = False):
    """解压 zip 到 dest；strip_root=True 时剥掉压缩包里的顶层目录。
    GitHub/Gitee 的 archive 都是 ComfyUI-master/ 这种单层结构，必须剥离。"""
    import zipfile
    import shutil as _sh
    os.makedirs(dest, exist_ok=True)
    with zipfile.ZipFile(zpath) as z:
        names = z.namelist()
        prefix = ""
        if strip_root and names:
            first = names[0].split("/", 1)[0]
            if all(nm.split("/", 1)[0] == first for nm in names[:50]):
                prefix = first + "/"
        for nm in names:
            if prefix and not nm.startswith(prefix):
                continue
            rel = nm[len(prefix):] if prefix else nm
            if not rel or rel.endswith("/"):
                if rel:
                    os.makedirs(os.path.join(dest, rel), exist_ok=True)
                continue
            target = os.path.join(dest, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with z.open(nm) as fsrc, open(target, "wb") as fdst:
                _sh.copyfileobj(fsrc, fdst)


# 支持分段并发、且实测不会被限速的源（2026-11-15 实测 ModelScope 8 线程 27MB/s，
# 单连接只有 3~4MB/s）。codeload 明确不在此列：多线程反而被限速到近乎停滞。
_THREADED_HOSTS = (
    "modelscope.cn", "modelscope.net", "cdn-lfs",
    "hf-mirror.com", "huggingface.co", "hf.co",
    "aliyuncs.com", "pytorch.org", "download.pytorch.org",
    "mirrors.cloud.tencent.com",
    # AMD nightlies 是 S3 + CloudFront，实测 Accept-Ranges: bytes 且 206 正常，
    # 638MB 的 torch wheel 单连接跑十几分钟，分段能明显缩短（2026-12-03）
    "rocm.nightlies.amd.com",
)


def _host_of(url: str) -> str:
    try:
        return (urllib.parse.urlsplit(url).hostname or "").lower()
    except Exception:
        return ""


def _threaded_ok(url: str) -> bool:
    """该源是否值得开多线程（白名单，别拿 codeload 去试）"""
    h = _host_of(url)
    hosts = list(_THREADED_HOSTS)
    # 自定义镜像端点（设置里填的自建反代）默认按"值得分段"处理：
    # 它是给整仓库拉权重用的，单连接跑几 GB 会让人以为卡死
    try:
        from app import mirror
        hosts.extend(mirror.extra_hosts())
    except Exception:
        pass
    return any(h == x or h.endswith("." + x) or x in h for x in hosts)


def _probe_range(url: str, timeout: int = 15) -> tuple[bool, int]:
    """探测源是否支持 Range 并返回文件总长（0=未知）"""
    try:
        _kw = {"timeout": timeout}
        _ctx = _ssl_ctx_for(url)
        if _ctx is not None:
            _kw["context"] = _ctx
        req = _http_get(url)
        req.add_header("Range", "bytes=0-0")
        r = urllib.request.urlopen(req, **_kw)
        status = getattr(r, "status", 200)
        cr = r.headers.get("Content-Range", "")
        r.close()
        if status == 206 and "/" in cr:
            total = int(cr.rsplit("/", 1)[-1])
            return True, total
        return False, 0
    except Exception:
        return False, 0


_SEG_RETRY = 3          # 单个分段的尝试次数（段内重试，不丢已下数据）


def _download_threaded(url: str, dest: str, size: int, log=print,
                       threads: int = 8, timeout: int = 30, control=None) -> bool:
    """分段并发下载（同一 .part 文件按偏移写入）。失败返回 False 交给上层换源。

    2026-12-02 起支持 control：叫停时把 .part 截成可续传的连续前缀，然后抛
    DownloadStopped（上层据此退到「返回 False 保留进度」，不再换源）。
    """
    import threading
    import time as _t
    tmp = dest + ".part"
    try:
        with open(tmp, "wb") as f:
            f.truncate(size)          # 预分配，避免多线程 seek 越界
    except OSError as e:
        log(f"  预分配失败: {e}")
        return False

    seg = size // threads + 1
    errors: list = []
    done = [0]
    # 每段写到哪了（叫停时靠它算「从头连贯到哪」，见 _keep_contiguous）
    prog = {i: i * seg for i in range(threads)}
    lock = threading.Lock()
    name = os.path.basename(dest)
    total_mb = size / 1048576

    _kw = {"timeout": timeout}
    _ctx = _ssl_ctx_for(url)
    if _ctx is not None:
        _kw["context"] = _ctx

    def worker(i: int):
        start = i * seg
        end = min(start + seg - 1, size - 1)
        if start >= size:
            return
        # 2026-11-16：原来单段一超时就整轮作废（实测 1.1GB 跑到 98% 时第 7 段
        # TimeoutError，前面 1045MB 全白下，只能从 0 单连接重来）。改成本段内
        # 重试，已写进 .part 的部分不重下——分段各自的偏移互不影响。
        pos = start
        last_err = ""
        for attempt in range(_SEG_RETRY):
            if _halted(control):
                return
            try:
                req = _http_get(url)
                req.add_header("Range", f"bytes={pos}-{end}")
                r = urllib.request.urlopen(req, **_kw)
                if getattr(r, "status", 200) != 206:
                    raise IOError("该源不支持分段")
                with open(tmp, "r+b") as f:
                    f.seek(pos)
                    while True:
                        chunk = r.read(256 * 1024)
                        if not chunk:
                            break
                        f.write(chunk)
                        pos += len(chunk)
                        with lock:
                            done[0] += len(chunk)
                            prog[i] = pos
                        if _halted(control):     # 叫停：本段立刻收手，已写字节保留
                            r.close()
                            return
                r.close()
                if pos > end:            # 本段下满
                    return
                last_err = "数据提前结束"
            except Exception as e:
                last_err = type(e).__name__
            if attempt < _SEG_RETRY - 1:
                _t.sleep(1.0 + attempt * 1.5)
        with lock:
            errors.append(f"段{i + 1}: {last_err}")

    ts = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(threads)]
    [t.start() for t in ts]
    # 总超时：按最慢 20KB/s 估算 + 90 秒余量，超时即放弃（避免卡死在个别段）
    _deadline = _t.time() + max(90, size / 1024 / 20 + 90)
    _last = 0.0
    _win_start = _t.time()
    _win_bytes = 0
    while any(t.is_alive() for t in ts):
        _t.sleep(0.5)
        _now = _t.time()
        if _halted(control):
            break
        if _now > _deadline:
            log(f"  分段下载总超时（{done[0] / 1048576:.1f}/{total_mb:.1f}MB），放弃该源")
            return False
        # 有效速度判定：每 45 秒结算，增长不足 2MB（≈45KB/s）就放弃换单连接
        if _now - _win_start >= 45.0:
            _grow = done[0] - _win_bytes
            if _grow < 2 * 1048576:
                log(f"  分段并发被限速（45 秒仅 {_grow / 1048576:.1f}MB），"
                    f"放弃并回退单连接")
                return False
            _win_start, _win_bytes = _now, done[0]
        if _now - _last >= 2.0:
            _last = _now
            cur = min(done[0], size)
            log(f"  ↓ {name}: {cur / 1048576:.1f}/{total_mb:.1f} MB "
                f"({cur * 100 // max(size, 1)}%) ×{threads} 线程")
    [t.join(timeout=2) for t in ts]

    def _drop_partial():
        try:
            os.remove(tmp)
        except OSError:
            pass

    if _halted(control):
        # 线程都已 join：此刻没人再写，可以安全截断成「连续前缀」。
        # join(2s) 不够的情况下再等 5 秒——**绝不能边写边截断**，那会把文件
        # 撕裂成「前缀有效、总长虚高」，下次续传从假 offset 接着写就永久损坏。
        _hold = _t.time()
        while any(t.is_alive() for t in ts) and _t.time() - _hold < 5.0:
            _t.sleep(0.2)
        if any(t.is_alive() for t in ts):
            log("  仍有分段未退出，放弃本次断点（避免截断撕裂文件）")
            _drop_partial()
            raise DownloadStopped()
        _keep_contiguous(tmp, prog, seg, size, log=log)
        raise DownloadStopped()

    if errors:
        log(f"  分段下载失败: {', '.join(errors[:3])}")
        _drop_partial()      # 稀疏文件含空洞，不能作为续传基础
        return False
    got = os.path.getsize(tmp)
    if got != size:
        log(f"  分段下载尺寸不符 {got}/{size}")
        _drop_partial()
        return False
    os.replace(tmp, dest)
    log(f"下载完成: {name} ({got / 1048576:.1f} MB，{threads} 线程)")
    return True


# 单连接卡死检测：窗口内增长不足下限 → 主动放弃当前源换下一家（断点保留）
STALL_WINDOW_S = 45.0
STALL_MIN_BYTES = 2 * 1048576     # ≈45KB/s，低于此视为卡死/被限速到不可用
# 断点保护下限（2026-12-07 客户现场）：小于这个值的 .part 没有保留价值。
# 事故现场：ComfyUI 源码只下到 1.0MB，gh-proxy 全部超时，唯一能通的 codeload
# 直连**不支持 Range** → 每轮都被「有进度就不从头下」的规则跳过 → 永远停在
# 1MB，界面上看就是「卡在这里」。1MB 的断点没有任何可惜的，宁可清空重下。
SMALL_PARTIAL_MB = 8.0


class DownloadStopped(Exception):
    """用户叫停（暂停/取消），2026-12-02

    单独一个类型只为把「用户叫停」和「源失败」分开：源失败要继续换源，
    用户叫停必须立刻收摊，而且**绝不能**碰 `.part`（那是续传的命）。
    上层看到它只当 False 返回，具体文案由 UI 按 control.reason 决定。
    """


def _halted(control) -> bool:
    """control 可为 None（老调用点不传），也可为任何有 stopped() 的对象"""
    if control is None:
        return False
    try:
        return bool(control.stopped())
    except Exception:
        return False


def _keep_contiguous(tmp: str, prog: dict, seg: int, size: int, log=print) -> None:
    """分段下载被叫停：把 .part 截到「从头连贯的字节数」，别留空洞

    预分配过的 .part 长度恒等于文件总长，里面到处是 8 个线程各写一段留下的
    空洞。原样留着，下次续传按体积算 offset 就会从「假进度」处接着写，
    结果是一个永远 sha 校验失败的文件。所以只保留段 0、段 1……按序拼到
    第一个没写满的段为止，后面全截掉——截断后的前缀是真正可续传的。
    """
    keep = 0
    try:
        total_seg = (int(size) + int(seg) - 1) // int(seg)
        for i in range(total_seg):
            start = i * seg
            end = min(start + seg, size)
            got = int(prog.get(i, start) or start)
            if got >= end:
                keep = end
                continue
            keep = max(start, min(got, end))
            break
        if keep <= 0:
            try:
                os.remove(tmp)
            except OSError:
                pass
        else:
            with open(tmp, "r+b") as f:
                f.truncate(keep)
        log(f"  分段下载已停止，保留断点 {keep / 1048576:.1f}MB")
    except OSError as e:
        log(f"  断点整理失败（下次将从头下载）: {e}")


def _probe_source(url: str, timeout: int = 4) -> bool:
    """快速探活：这个源现在能不能吐出哪怕 1 个字节

    为什么加（2026-12-07 客户现场）：gh-proxy 系列域名整段失效时，urllib 要等到
    **socket 超时（20 秒）**才报错，一源一轮，8 轮就是两三分钟 —— 用户看到的就是
    「点了安装，界面不动了」。这里用 4 秒的 Range 请求先探一次，把死源提前摘掉。

    只读 64 字节，不下载任何实质内容；探活失败不等于源永久不可用，所以调用方
    在「全部探活失败」时仍会原样尝试（可能是瞬间抖动）。
    """
    try:
        req = _http_get(url)
        req.add_header("Range", "bytes=0-63")
        kw = {"timeout": timeout}
        ctx = _ssl_ctx_for(url)
        if ctx is not None:
            kw["context"] = ctx
        r = urllib.request.urlopen(req, **kw)
        try:
            head = r.read(64)
        finally:
            r.close()
        return bool(head)
    except Exception:                   # noqa: BLE001 —— 探活不允许影响主流程
        return False


def _probe_many(urls: list, timeout: int = 4) -> dict:
    """并发探活一批源，返回 {url: bool}

    2026-12-07：原来逐个探活，5 个源就是 5×4 秒；全挂时用户先白等 20 秒才看到
    第一句提示。并发之后总耗时≈最慢那个源（4 秒），且「全部不可达」能立刻判定。
    """
    if not urls:
        return {}
    if len(urls) == 1:
        return {urls[0]: _probe_source(urls[0], timeout=timeout)}
    try:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=min(8, len(urls))) as ex:
            return dict(zip(urls, ex.map(
                lambda u: _probe_source(u, timeout=timeout), urls)))
    except Exception:                    # noqa: BLE001 —— 退化为串行，不影响正确性
        return {u: _probe_source(u, timeout=timeout) for u in urls}


def download_multi(url_or_tpl: str | list, dest: str, log=print,
                   max_retry: int = 8, proxy: str = "", expected_sha: str | None = None,
                   timeout: int = 20, control=None) -> bool:
    """多源下载 + 断点续传。

    设计要点（踩过的坑）：
    · **选定源后下到底，绝不中途按速度切换**——切换 + 不支持 Range 的源会导致进度清零，
      形成"0~3MB 无限循环"（v0.5.73 的死循环事故）。唯一例外：窗口内几乎零增长
      （卡死/被限速）才放弃当前源，且断点保留、换源原地续传
    · 只有当前源**抛异常/断开**才换下一个源；有进度时，不支持续传(Range)的源直接跳过
    · 首块魔数校验（防 HTML 错误页）**只在从头下载时做**——206 续传的首块是文件
      中段数据，必然不是 PK/gzip 头，误杀会让所有源续传全部失败
      （2026-11-11：torch 1.9GB 断点 1002MB 处续传被误杀事故）
    · 所有源都失败且**全都明确拒绝续传** → 清空 .part 从头下（只做一次）；
      瞬时故障（网络抖动/代理不可用）一律保留 .part 直接失败——重试原地续传，
      绝不烧掉 GB 级进度（2026-11-09：1263MB 断点被烧事故）
    · control（可选）：暂停/取消信号，见 app/dl_control.py。叫停时（内部先抛
      DownloadStopped）把 .part 整理成可续传的前缀，然后返回 False；
      既不换源也不清进度——「叫停」和「失败」是两件事。
    """
    if isinstance(url_or_tpl, str):
        urls = [url_or_tpl]
    else:
        # proxy 为空时跳过 {proxy} 模板项（否则与直连重复，白占第一顺位）
        raw = [u for u in url_or_tpl if not ("{proxy}" in u and not proxy)]
        urls = [u.format(proxy=proxy) if "{proxy}" in u else u for u in raw]
    # 官方 HF 直链统一改写到当前镜像端点（2026-11-16）：只在下载器入口做一次，
    # 任何调用方——组件包、本地模型、AI 工具、用户粘贴的链接——都自动受益
    try:
        from app import mirror as _mir
        urls = [_mir.rewrite(u) for u in urls]
    except Exception:
        pass
    # 去重保序
    _seen = set()
    urls = [u for u in urls if not (u in _seen or _seen.add(u))]
    # 探活：提前摘掉已经死掉的源（否则每个死源都要等满 socket 超时才轮到下一个）
    _all_dead = False
    if len(urls) > 1:
        _alive = _probe_many(urls)
        _dead = [u for u in urls if not _alive.get(u)]
        if _dead and len(_dead) < len(urls):
            log("  预检：{} 个源不可达，已跳过（{}）".format(
                len(_dead), "、".join(_host_of(u) for u in _dead)))
            urls = [u for u in urls if _alive.get(u)]
        elif _dead:
            log("  预检：{} 个源全都不可达（网络层面不通，不是下载慢）"
                "—— 再做最后一轮尝试（约 1 分钟内给结论）".format(len(_dead)))
            _all_dead = True
    _deadline = None
    if _all_dead:
        # 全不通就别按「慢」处理：原来每源等满 20s、跑 8 轮 ≈ 3 分钟，用户看到的是
        # 「点了安装，界面不动」。这里压到「8 秒超时 + 45 秒总时限」：
        # 探活和真正下载走的是同一个请求，全挂还硬跑 8 轮只是拿用户的耐心赌博。
        # 留 45 秒而不是直接判死，是因为「断点清空后重下一次」需要额外一轮
        # （test_download_resume 场景 B），那一轮通常几秒就完。
        import time as _t0
        timeout = min(int(timeout), 8)
        _deadline = _t0.time() + 35
    tmp = dest + ".part"
    name = os.path.basename(dest)
    no_range = set()          # 不支持断点续传的源
    _threaded_deny = set()    # 本次调用内分段失败过的 host（改走单连接）
    failed_count = {}         # 每个源本轮累计失败次数
    restart_done = False      # 是否已经清空重下过
    _stall_rounds = 0         # 连续「零字节增长」的轮数（快失败用）
    _last_pos = -1

    for attempt in range(1, max_retry + 1):
        if _deadline is not None:
            import time as _t1
            if _t1.time() > _deadline:
                log("  所有源在预检阶段就不可达，已停止重试（不是下载慢，是网络不通）")
                break
        if _halted(control):        # 用户点了暂停/取消：别再换源重试了
            log("  已按请求停止下载（断点已保留）")
            return False
        pos = os.path.getsize(tmp) if os.path.exists(tmp) else 0
        if expected_sha and pos > 0 and _sha256_of(tmp) == expected_sha:
            os.replace(tmp, dest)
            return True

        last_err = None
        # 有进度时，把候选源按"是否支持续传"排序：codeload 直连在末尾但支持 Range
        _ordered = urls
        if pos > 0:
            _ordered = sorted(urls, key=lambda u: (u in no_range, "codeload.github.com" not in u))
        for ui, url in enumerate(_ordered):
            if _deadline is not None:
                import time as _t2b
                if _t2b.time() > _deadline:
                    log("  超出重试时限（所有源预检都不可达），停在这里")
                    break
            if pos > 0 and url in no_range:
                continue      # 有进度时，不重头下不支持续传的源
            if failed_count.get(url, 0) >= 3:
                continue      # 该源已连续失败三次，本轮直接跳过（避免空转）
            try:
                headers = {"User-Agent": "Mozilla/5.0 ComfyHub/0.2"}
                if pos > 0:
                    headers["Range"] = f"bytes={pos}-"
                log(f"  下载 {name} ← {url[:78]}"
                    + (f"  (续传 {pos / 1048576:.1f}MB)" if pos else ""))
                # 分段并发：只对「支持 Range 且不限速」的源开（ModelScope / HF 镜像等）。
                # codeload 之类多线程会被限速到近乎停滞，故走白名单而不是全开。
                # 分段失败不算致命——本源退回单连接重下，绝不因分段失败丢掉整个源。
                use_threaded = _threaded_ok(url) and _host_of(url) not in _threaded_deny
                if pos == 0 and use_threaded:
                    _ok_range, _size = _probe_range(url)
                    if _ok_range and _size > 8 * 1048576:
                        log(f"  该源支持分段，尝试 8 线程并发（共 {_size / 1048576:.1f}MB，"
                            f"被限速会自动回退单连接）")
                        if _download_threaded(url, dest, _size, log=log,
                                              threads=8, timeout=timeout,
                                              control=control):
                            if expected_sha and _sha256_of(dest) != expected_sha:
                                log("  sha256 校验失败，删除重试")
                                os.remove(dest)
                                raise IOError("sha256 校验不通过")
                            return True
                        _threaded_deny.add(_host_of(url))
                        log("  分段未成功，本源改用单连接重下")
                        pos = 0          # 分段已清掉 .part，落到下面的单连接分支
                _kw = {"timeout": timeout}
                _ctx = _ssl_ctx_for(url)
                if _ctx is not None:
                    _kw["context"] = _ctx
                req = _http_get(url)
                for k, v in headers.items():
                    req.add_header(k, v)
                r = urllib.request.urlopen(req, **_kw)
                if pos > 0 and getattr(r, "status", 200) != 206:
                    no_range.add(url)
                    log(f"  源{ui + 1} 不支持续传，跳过（保留下载进度）")
                    r.close()
                    continue
                total = pos + int(r.headers.get("Content-Length", 0) or 0)
                mode = "ab" if pos else "wb"
                import time as _t
                _last_log = 0.0
                _first = True
                _win_start = _t.time()    # 卡死检测窗口起点
                _win_bytes = pos
                with open(tmp, mode) as f:
                    while True:
                        chunk = r.read(1 << 20)
                        if not chunk:
                            break
                        # 用户点了暂停/取消：单连接是顺序写，已落盘的字节天然连续，
                        # 直接抛出去让 .part 原样保留（续传靠它）
                        if _halted(control):
                            raise DownloadStopped()
                        # ★ 首个数据块校验：必须是 ZIP(PK\x03\x04) 或 GZIP(\x1f\x8b) 或 TAR
                        #   否则说明拿到的是 HTML/错误页（镜像反爬、登录墙等），立刻换源
                        #   ★ 仅从头下载(pos==0)时做——206 续传首块是文件中段数据，
                        #     必然不是包头，误杀会让断点续传永远失败（IOError=OSError 别名，
                        #     用户看到的就是「源1 失败: OSError」）
                        if _first:
                            _first = False
                            if pos == 0 and _looks_like_error_page(
                                    chunk, r.headers.get("Content-Type", "")):
                                raise IOError("响应是网页/错误页而非文件")
                        f.write(chunk)
                        _now = _t.time()
                        if _now - _last_log >= 2.0:     # 仅节流输出，不做任何切换判断
                            _last_log = _now
                            _cur = f.tell()
                            if total > 0:
                                log(f"  ↓ {name}: {_cur / 1048576:.1f}/{total / 1048576:.1f} MB "
                                    f"({_cur * 100 // max(total, 1)}%)")
                            else:
                                log(f"  ↓ {name}: {_cur / 1048576:.1f} MB")
                        # 卡死检测：窗口内几乎零增长 → 放弃该源（断点保留，换源原地续传）
                        if _now - _win_start >= STALL_WINDOW_S:
                            _grow = f.tell() - _win_bytes
                            if _grow < STALL_MIN_BYTES:
                                raise IOError(f"源限速/卡死（{_now - _win_start:.0f} 秒仅增长 "
                                              f"{_grow / 1048576:.1f}MB），放弃该源")
                            _win_start, _win_bytes = _now, f.tell()
                got = os.path.getsize(tmp)
                # 完整性：有 Content-Length 时校验大小，防止连接中断被当成成功
                if total > 0 and got < total:
                    raise IOError(f"下载不完整 {got / 1048576:.1f}/{total / 1048576:.1f}MB")
                if expected_sha and _sha256_of(tmp) != expected_sha:
                    raise IOError("sha256 校验不通过")
                os.replace(tmp, dest)
                log(f"下载完成: {name} ({got / 1048576:.1f} MB)")
                return True
            except DownloadStopped:
                # 用户叫停：不换源、不重试、不动 .part。文案由 UI 按 reason 给
                log("  已按请求停止下载（断点已保留，可续传）")
                return False
            except Exception as e:
                last_err = e
                failed_count[url] = failed_count.get(url, 0) + 1
                now = os.path.getsize(tmp) if os.path.exists(tmp) else 0
                # 异常消息一并打出（如「源限速/卡死」「响应不是压缩包」），别只给类型名
                log(f"  源{ui + 1} 失败（已得 {now / 1048576:.1f}MB）: "
                    f"{type(e).__name__}: {e}")

        # 一轮结束：判断是否还有源可用
        pos_now = os.path.getsize(tmp) if os.path.exists(tmp) else 0
        usable = [u for u in urls
                  if not (pos_now > 0 and u in no_range) and failed_count.get(u, 0) < 3]
        if pos_now > 0 and not usable and not restart_done:
            # ★ 2026-11-09：只有「所有源都明确拒绝续传」才允许清空从头下，
            #   瞬时故障必须保留 .part —— 重试原地续传，绝不烧掉 GB 级进度
            #   （1263MB 断点被烧事故）。
            # ★ 2026-12-07 补：断点很小时要允许清空 —— 客户现场只下到 1.0MB，
            #   能续传的源全超时、唯一能通的 codeload 不支持 Range，于是每轮都被
            #   「有进度就不从头下」跳过，永远停在 1MB（界面看着像卡死）。
            #   1~8MB 的断点没有保护价值，清空重下远好过死锁。
            _all_norange = bool(urls) and all(u in no_range for u in urls)
            _small = pos_now <= SMALL_PARTIAL_MB * 1048576
            if _all_norange or _small:
                restart_done = True
                failed_count.clear()
                no_range.clear()
                log("  没有可续传的源，且断点只有 %.1fMB（不值得保）"
                    "→ 清空从头下载（仅一次）" % (pos_now / 1048576))
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                continue
            break
        if pos_now == 0:
            log(f"  第 {attempt} 轮全部源失败: {last_err}")
        # 快失败（2026-12-07）：整轮下来一个字节都没涨，说明不是「慢」而是「不通」。
        # 原来固定跑满 8 轮（每轮最多 20 秒 socket 超时 + 退避），用户看到 3 分钟
        # 界面不动。两轮零增长就收手，把真实原因立刻摊给用户。
        if pos_now == _last_pos:
            _stall_rounds += 1
        else:
            _stall_rounds = 0
        _last_pos = pos_now
        if _stall_rounds >= 2:
            log("  连续两轮没有任何字节增长，停止重试（网络到这些源都不通）")
            break
        import time as _t2
        _t2.sleep(min(2 * attempt, 8))

    if os.path.exists(tmp) and os.path.getsize(tmp) > 0:
        log(f"  下载失败（已保留进度 {os.path.getsize(tmp) / 1048576:.1f}MB，"
            "重试将原地续传，不会清空）")
    return False


# ---------------- 便携 Python ----------------
def install_portable_python(tools_dir: str, log=print, proxy: str = "",
                            force: bool = False) -> str:
    """部署 python-build-standalone 免安装 Python 到 tools_dir\\python

    ★ 原子性保证：先下载并解压到临时目录，验证 pip 可用后才替换正式目录。
      中途失败（断网/包损坏）时旧环境原样保留——绝不出现"旧的删了、新的没装上"。
    force=True 时即使已存在也重装（用于"重新安装便携 Python"）。
    """
    py_dir = os.path.join(tools_dir, "python")
    exe = os.path.join(py_dir, "python.exe")
    if os.path.isfile(exe) and not force:
        log(f"便携 Python 已存在: {exe}")
        return exe
    os.makedirs(tools_dir, exist_ok=True)
    tgz = os.path.join(tools_dir, PY_TARBALL)
    log(f"下载便携 Python {PY_VERSION_STR}（21MB，免安装版）…")
    ok = download_multi(PY_TARBALL_URLS, tgz, log=log, proxy=proxy)
    if not ok:
        raise RuntimeError("便携 Python 下载失败（可尝试在设置中更换 GitHub 代理）")
    log("解压中…")
    import tarfile
    import shutil as _sh
    stage = os.path.join(tools_dir, "_python_stage")      # 临时落地区
    _sh.rmtree(stage, ignore_errors=True)
    os.makedirs(stage, exist_ok=True)
    try:
        with tarfile.open(tgz, "r:gz") as tf:
            for m in tf.getmembers():
                if m.issym() or m.islnk():
                    continue   # Windows 包内 Linux 符号链接成员直接跳过
                tf.extract(m, stage)
        staged_exe = os.path.join(stage, "python", "python.exe")
        if not os.path.isfile(staged_exe):
            raise RuntimeError("解压后未找到 python.exe（压缩包结构异常）")
        # 先在临时目录验证 pip，通过后再替换正式目录
        r2 = run([staged_exe, "-m", "pip", "--version"],
                 capture_output=True, text=True, timeout=120)
        if r2.returncode != 0:
            raise RuntimeError(f"pip 不可用: {(r2.stderr or '')[:200]}")
        # 替换：旧目录改名备份 → 新目录就位 → 删备份；失败则回滚
        backup = None
        if os.path.isdir(py_dir):
            backup = py_dir + "_old"
            _sh.rmtree(backup, ignore_errors=True)
            os.rename(py_dir, backup)
        try:
            os.rename(os.path.join(stage, "python"), py_dir)
        except Exception:
            if backup and os.path.isdir(backup):
                os.rename(backup, py_dir)   # 回滚
            raise
        if backup:
            _sh.rmtree(backup, ignore_errors=True)
        log(f"便携 Python 就绪: {exe}（{(r2.stdout or '').strip()[:60]}）")
        return exe
    finally:
        _sh.rmtree(stage, ignore_errors=True)
        try:
            os.remove(tgz)
        except OSError:
            pass


def portable_pip(python_exe: str) -> str:
    """返回便携环境的 pip 启动参数（python -m pip 最稳）"""
    return python_exe


def uninstall_portable_python(tools_dir: str, log=print) -> bool:
    """卸载便携 Python（只删 python 子目录，不动 MinGit/wheels）。
    2026-10-29 用户需求：重装=先卸载原本的，再装新的。
    返回是否确实删除了目录。"""
    py_dir = os.path.join(tools_dir, "python")
    if not os.path.isdir(py_dir):
        log(f"便携 Python 不存在，无需卸载: {py_dir}")
        return False
    import shutil as _sh
    # 先杀可能残留的 python 进程句柄无从下手——直接删（便携版无后台常驻）
    _sh.rmtree(py_dir, ignore_errors=True)
    # 顺带清掉历史 stage/backup 残留
    for extra in ("_python_stage", "python_old"):
        _sh.rmtree(os.path.join(tools_dir, extra), ignore_errors=True)
    gone = not os.path.isdir(py_dir)
    log(f"已卸载便携 Python: {py_dir}" if gone else f"⚠️ 卸载未完全: {py_dir}")
    return gone


# ---------------- ComfyUI 源码 ----------------
def install_comfyui_source(dest: str, log=print, proxy: str = "") -> str:
    """下载 ComfyUI 源码 zip 并解压到 dest，返回实际目录"""
    if os.path.isfile(os.path.join(dest, "main.py")):
        log(f"ComfyUI 源码已存在: {dest}")
        return dest
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    zpath = dest.rstrip("\\/") + "_src.zip"   # 实例目录同级（不占 C 盘）
    log(f"ComfyUI 源码压缩包下载到: {zpath}")
    # 2026-12-07：已经有一个像样的 zip 就直接用 —— 客户网络拉不动时，
    # 「手动下载 → 另存为这个路径 → 重试」是最快脱困路径，别再白下 30MB。
    _manual = False
    try:
        if os.path.isfile(zpath) and os.path.getsize(zpath) > 1048576:
            with open(zpath, "rb") as _f:
                _manual = _f.read(2) == b"PK"
    except OSError:
        _manual = False
    if _manual:
        log("检测到本地已有源码压缩包（1MB 以上且为 zip 格式），跳过下载直接解压")
        ok = True
    else:
        ok = download_multi(COMFYUI_ZIP_URLS, zpath, log=log, proxy=proxy)
    if not ok:
        # 2026-12-07：客户卡在「1.0MB + 全是超时」时的**可执行**出路，别只说网络故障
        raise RuntimeError(
            "ComfyUI 源码下载失败（GitHub 与各加速镜像都连不上）。\n"
            "处理办法（任选其一）：\n"
            "  ① 点本页右侧的「选择本地压缩包…」—— 在上面任意一台能上网的设备\n"
            "     下好 ComfyUI 源码 zip（约 13MB），拷过来选中即可，不用改网络；\n"
            "  ② 换网络（手机热点）后点「重试」—— 这类失效多是线路/代理被封；\n"
            "  ③ 在第 1 页「GitHub 代理」填一个当前可用的加速地址后重试。\n"
            f"也可以把 zip 手动放到这个路径再点「重试」：\n"
            f"     {zpath}\n"
            "浏览器直下的地址（拷到手机/另一台电脑上下，约 13MB）：\n"
            "  https://gh-proxy.com/https://codeload.github.com/comfyanonymous/"
            "ComfyUI/zip/refs/heads/master\n"
            "  https://codeload.github.com/comfyanonymous/ComfyUI/zip/refs/heads/master\n"
            "（直连 codeload 通常能通，只是慢；它不支持断点续传，进度会从 0 开始）")
    _unzip(zpath, dest, strip_root=True)
    os.remove(zpath)
    log(f"✅ 已清理安装包: {zpath}（解压成功后自动删除）")
    log(f"ComfyUI 源码就绪: {dest}")
    return dest


def install_comfyui_manager(comfyui_path: str, log=print, proxy: str = "") -> str:
    """全新安装后附带装 ComfyUI-Manager（官方插件商店，custom_nodes/ComfyUI-Manager）"""
    dest = os.path.join(comfyui_path, "custom_nodes", "ComfyUI-Manager")
    if os.path.isdir(dest) and os.listdir(dest):
        log("ComfyUI-Manager 已存在，跳过")
        return dest
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    zpath = os.path.join(comfyui_path, "custom_nodes", "_manager.zip")
    ok = download_multi(COMFYUI_MANAGER_URLS, zpath, log=log, proxy=proxy)
    if not ok:
        log("⚠️ ComfyUI-Manager 下载失败（不影响 ComfyUI 使用，可在插件管理页手动安装）")
        return ""
    try:
        _unzip(zpath, dest, strip_root=True)
        os.remove(zpath)
        log("ComfyUI-Manager 已安装（重启 ComfyUI 后在网页里出现 Manager 按钮）")
        return dest
    except Exception as e:
        log(f"⚠️ ComfyUI-Manager 解压失败: {e}")
        return ""


def install_manager_deps(comfyui_path: str, python_exe: str, log=print,
                         mirror: str = "") -> dict:
    """补装 ComfyUI-Manager 自己的依赖（GitPython / PyGithub / typer 等 8 个）

    为什么要有：`install_comfyui_manager` 只解压 zip，Manager 的 requirements.txt
    从来没人装。全新机器上 Manager 就此残缺（它会在网页里提示依赖缺失，用户
    多半不知道要理），等于我们装进去的东西自己就是坏的。

    ⚠️ 必须在 ComfyUI 本体 requirements 之后、torch 之前/之后都可以，但不能在
    `install_comfyui_manager` 里顺手装 —— 那时解释器连 pip 依赖都没有，拉
    transformers 大概率把 torch 的解析链拖进来。

    失败不抛异常：Manager 残了不影响 ComfyUI 主流程，只记日志。
    """
    dest = os.path.join(comfyui_path or "", "custom_nodes", "ComfyUI-Manager")
    if not os.path.isdir(dest):
        return {"ok": True, "skipped": "Manager 未安装"}
    if not os.path.isfile(os.path.join(dest, "requirements.txt")):
        return {"ok": True, "skipped": "Manager 无 requirements.txt"}
    from app import plugin_deps
    log("检查 ComfyUI-Manager 运行依赖…")
    res = plugin_deps.install_for_dirs(
        python_exe, [("ComfyUI-Manager", dest)],
        log=log, mirror=mirror or PYPI_MIRRORS["阿里云"])
    if not res["ok"]:
        log("⚠️ ComfyUI-Manager 依赖没装全（%s）——不影响 ComfyUI 本体运行，"
            "可稍后在 环境管理 → 依赖管理 点「插件依赖自检」补装"
            % (res.get("error") or "部分包无 Windows 轮子"))
    return res


# ---------------- pip / torch / 依赖 ----------------
# pip --progress-bar raw 的输出行：`Progress <已下载字节> of <总字节>`
# （行尾 \n 单独成行，不会像 \r 单行重绘那样阻塞 readline）
_PROG_RE = re.compile(r"Progress\s+(\d+)\s+of\s+(\d+)\s*$")

# 2026-12-07（客户 780M 第四次现场）：pip 从**本地缓存 / 本地文件**装包时
# 一个字节都不下载，自然不会输出任何 `Progress` 行 —— 修复窗口的日志区里
# 就只有一屏 `Requirement already satisfied` / `Using cached` 文字，
# 进度条一直停在 0%。客户的原话是「命令行里面也没有命令行的进度条」。
# 客户日志（repair_20261207_214236.log）里 537 行、`↓` 行 0 条，就是这个原因。
# 这里把「包已就绪」也变成一条进度事件，让每个包都留下一条看得见的条。
_RE_CACHED = re.compile(r"^Using cached\s+(\S+\.whl)\s*\(([\d.]+)\s*([KMG])B\)")
_RE_DOWNLOADING = re.compile(r"^Downloading\s+(\S+\.whl)\s*\(([\d.]+)\s*([KMG])B\)")
_RE_PROCESSING = re.compile(r"^(?:Processing|Installing)\s+(.+?\.whl)\s*$")


def _mb_of(value: str, unit: str) -> float:
    """`(126.7, 'M')` → 126.7 MB（KB/G 统一换算成 MB）"""
    try:
        return float(value) * {"K": 1 / 1024.0, "M": 1.0, "G": 1024.0}[unit]
    except (TypeError, ValueError, KeyError):
        return 0.0


class _ProgFeed:
    """把 pip raw 模式的字节进度节流成单行进度文案。

    pip>=23 的 raw 进度条自身每 0.25s 输出一行 `Progress <got> of <total>`
    （见 pip._internal.cli.progress_bars._raw_progress_bar）；这里再做一层
    >=0.3s 节流 + 完成行必出，供 UI 侧原地替换刷新——直接 append 会把日志
    灌爆（126 MB 的包约 500 行）。速率按 >=0.5s 采样点做指数平滑，
    字节数回退（换下一个包下载）时重置采样基准。"""

    def __init__(self, interval: float = 0.3, clock=None):
        import time as _t
        self._interval = interval
        self._clock = clock or _t.monotonic
        self._last_t = None        # 上次渲染时刻（None = 还没出过文案）
        self._sp_t = None          # 速率采样基准时刻/字节
        self._sp_got = 0
        self._speed = 0.0          # 平滑后的 B/s

    def feed(self, got: int, total: int) -> str | None:
        """喂一行进度；返回要显示的文案，被节流命中时返回 None。"""
        now = self._clock()
        if self._sp_t is None or got < self._sp_got:
            self._sp_t, self._sp_got = now, got      # 首行/换包：重置基准
        elif now - self._sp_t >= 0.5:
            inst = (got - self._sp_got) / (now - self._sp_t)
            self._speed = inst if self._speed <= 0 else \
                self._speed * 0.6 + inst * 0.4       # EMA 平滑防跳变
            self._sp_t, self._sp_got = now, got
        done = total > 0 and got >= total
        if not done and self._last_t is not None and \
                now - self._last_t < self._interval:
            return None
        self._last_t = now
        return self._fmt(got, total)

    def _fmt(self, got: int, total: int) -> str:
        pct = 100.0 if total <= 0 else min(100.0, got * 100.0 / total)
        n = max(0, min(10, int(pct / 10.0 + 0.5)))
        bar = "█" * n + "░" * (10 - n)
        if total >= 1048576:
            size = f"{got / 1048576:.1f}/{total / 1048576:.1f} MB"
        elif total >= 1024:
            size = f"{got / 1024:.0f}/{total / 1024:.0f} KB"
        else:
            size = f"{got}/{total} B"
        out = f"↓ {pct:.0f}% {bar} {size}"
        sp = self._speed
        if sp >= 1048576:
            out += f" {sp / 1048576:.1f} MB/s"
        elif sp >= 1024:
            out += f" {sp / 1024:.0f} KB/s"
        elif sp > 0:
            out += f" {sp:.0f} B/s"
        return out


def pip_install(python_exe: str, pkgs: list, index_url: str, log=print,
                extra: list | None = None, timeout: int = 5400,
                prog=None, subcmd: str = "install") -> bool:
    """流式执行 pip：逐行实时输出（装依赖可能要几分钟，必须可见进度）。
    --retries/--timeout 限制单包卡顿；--progress-bar raw 输出逐行的
    `Progress <got> of <total>`（行尾 \n，不会像 \r 单行进度条阻塞读取）。
    prog 非 None：进度行经 _ProgFeed 节流渲染成单行进度文案交 prog 回调；
    prog 为 None：进度行直接丢弃——旧调用点零改动，也不被 raw 输出刷屏。

    subcmd（2026-12-08）："download" 时走 `pip download`（配合 -d 只下不装），
    用于「先下完再卸载旧 torch」—— 下载失败时旧环境必须原地不动。"""
    import subprocess as _sp
    import time as _time
    cmd = [python_exe, "-s", "-m", "pip", subcmd, "--no-warn-script-location",
           "--retries", "3", "--timeout", "60", "--progress-bar", "raw",
           "-i", index_url] + pkgs
    if extra:
        cmd += extra
    log("$ " + " ".join(cmd[:12]) + (" …" if len(cmd) > 12 else ""))
    try:
        _env = dict(os.environ)
        for _k in ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP"):
            _env.pop(_k, None)
        _flags = _sp.CREATE_NO_WINDOW if os.name == "nt" else 0
        proc = _sp.Popen(cmd, stdout=_sp.PIPE, stderr=_sp.STDOUT, text=True,
                         encoding="utf-8", errors="replace", bufsize=1, env=_env,
                         creationflags=_flags)
    except Exception as e:
        log(f"❌ 无法启动 pip: {e}")
        return False
    start = _time.time()
    tail = []
    feed = _ProgFeed() if prog else None
    while True:
        line = proc.stdout.readline()
        if not line:
            if proc.poll() is not None:
                break
            if _time.time() - start > timeout:
                proc.kill()
                log(f"⏱ pip 超过 {timeout // 60} 分钟未完成，已终止")
                return False
            _time.sleep(0.05)
            continue
        line = line.strip()
        if not line or "[safe-delete]" in line:
            continue
        m = _PROG_RE.match(line)
        if m:
            # 进度行：不进 tail、不走 log（否则 126MB 的包灌 500 行日志）
            if feed is not None:
                txt = feed.feed(int(m.group(1)), int(m.group(2)))
                if txt:
                    prog(txt)
            continue
        tail = (tail + [line])[-12:]
        log("  " + line[:160])
        # 包级进度事件（见 _RE_CACHED 注释）：缓存 / 本地 wheel 没有字节进度，
        # 但客户要能看见「这个包已经就绪」。放在 log 之后 —— 日志里先出现
        # `Downloading xxx.whl` 文字、再出现条，紧随其后的真实进度行才能
        # 原地刷新那一条，而不是在条上面再插一行。
        if prog:
            _mc = _RE_CACHED.match(line)
            _md = None if _mc else _RE_DOWNLOADING.match(line)
            _mp = None if (_mc or _md) else _RE_PROCESSING.match(line)
            if _mc:
                _sz = _mb_of(_mc.group(2), _mc.group(3))
                prog("↓ %s: %.1f/%.1f MB (100%%) [缓存]" % (_mc.group(1), _sz, _sz))
            elif _md:
                _sz = _mb_of(_md.group(2), _md.group(3))
                prog("↓ %s: 0.0/%.1f MB (0%%)" % (_md.group(1), _sz))
            elif _mp:
                _f = _mp.group(1)
                try:
                    _sz = os.path.getsize(_f) / 1048576.0
                except OSError:
                    _sz = 0.0
                prog("↓ %s: %.1f/%.1f MB (100%%) [本地]"
                     % (os.path.basename(_f), _sz, _sz))
    ok = proc.returncode == 0
    if not ok:
        log("❌ pip 退出码: {}（最后输出见上）".format(proc.returncode))
    return ok


def _free_gb(path: str) -> float | None:
    """返回 path 所在盘的剩余空间（GB）；取不到返回 None"""
    import shutil
    try:
        return shutil.disk_usage(os.path.abspath(path)).free / 1e9
    except OSError:
        return None


def _zero_byte_dlls(pkg_dir: str) -> list:
    """扫描包目录下 0 字节 DLL（磁盘满/下载中断的典型残留）"""
    import glob as _g
    hits = []
    for pat in ("*.dll", "*.pyd"):
        for f in _g.glob(os.path.join(pkg_dir, "**", pat), recursive=True):
            try:
                if os.path.getsize(f) == 0:
                    hits.append(f)
            except OSError:
                pass
    return hits[:5]


def _pip_report_wheels(python_exe: str, pkgs: list, index: str,
                       log=print) -> list | None:
    """用 pip --dry-run --report 解析安装清单（wheel 文件名/URL/sha256），不下载大包。
    返回 [(fname, url, sha256)]；解析失败返回 None（调用方回退直连安装）。"""
    import json as _json
    import tempfile as _tf
    from urllib.parse import unquote as _unquote
    fd, report = _tf.mkstemp(suffix=".json")
    os.close(fd)
    try:
        cmd = [python_exe, "-s", "-m", "pip", "install", "--dry-run", "--no-deps",
               "--quiet", "--report", report, "-i", index, *pkgs]
        r = run(cmd, capture_output=True, text=True, timeout=600)
        if r.returncode != 0 or not os.path.isfile(report):
            return None
        with open(report, encoding="utf-8") as f:
            data = _json.load(f)
        out = []
        for item in data.get("install", []):
            di = item.get("download_info") or {}
            url = di.get("url") or ""
            if not url.lower().endswith(".whl"):
                continue
            fname = _unquote(url.rsplit("/", 1)[-1])
            sha = ((di.get("archive_info") or {}).get("hashes")
                   or {}).get("sha256") or ""
            out.append((fname, url, sha))
        return out or None
    except Exception as e:
        log(f"⚠️ wheel 清单解析异常：{e}")
        return None
    finally:
        try:
            os.remove(report)
        except OSError:
            pass


def _http_text(url: str, timeout: int = 30) -> str:
    """抓纯文本（带 UA，部分 CDN 会拒绝默认 python-urllib UA）。"""
    req = urllib.request.Request(url, headers={"User-Agent": "ComfyHub"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _py_tag_of(python_exe: str) -> str:
    """目标解释器的 wheel 标签（cp313）——不能拿本进程的 sys.version_info，
    因为可能正在给另一个便携 Python 装包。"""
    try:
        r = run([python_exe, "-c",
                 "import sys;print('cp%d%d' % sys.version_info[:2])"],
                capture_output=True, text=True, timeout=60)
        return (r.stdout or "").strip().lower()
    except Exception:
        return ""


_ROCM_LOCAL_KEEP = 8 * 1048576     # 本地断点 ≥8MB 才值得为它锁版本


def _local_rocm_wheels(wdir: str, py_tag: str, log=print) -> list | None:
    """wheels 目录里现成的 ROCm 轮子 → [(fname, url, sha)]（url 空 = 本地安装）

    2026-12-07：客户网络连不上 AMD 源时的唯一出路就是「别处下好、放过来」。
    原来只有索引解析成功才会复用本地文件，索引一失败就直接回退 pip ——
    用户辛苦下好的 638MB wheel 一点用不上。
    """
    try:
        names = os.listdir(wdir)
    except OSError:
        return None
    torch_f = tv_f = ""
    for n in sorted(names):
        low = n.lower()
        if not low.endswith(".whl") or "-win_amd64" not in low:
            continue
        if py_tag and f"-{py_tag}-" not in low:
            continue
        if "+rocm" not in low:
            continue
        if low.startswith("torchvision-"):
            if not tv_f or n > tv_f:
                tv_f = n
        elif low.startswith("torch-"):
            if not torch_f or n > torch_f:
                torch_f = n
    if not torch_f:
        return None
    log(f"发现本地 ROCm 轮子：{torch_f}"
        + (f" + {tv_f}" if tv_f else "（缺 torchvision，只装 torch 也能跑）"))
    out = [(torch_f, "", "")]
    if tv_f:
        out.append((tv_f, "", ""))
    return out


def _prefer_local_build(keys: list, want: dict, wdir: str | None, log=print) -> list:
    """把「本地已有断点/完整 wheel」的构建排到候选最前（2026-12-03）

    客户问「这个没有做断点续传吗」。断点是有的，但 ROCm 走 AMD nightlies，
    **每天出新构建、文件名带构建日期**（…+rocm7.14.0a20260611-…whl）。原来每次
    都取「最新构建」，于是今天下到 400MB 断开、明天再点，目标文件名变了，
    600MB 的 .part 谁都认不出来 —— 体感就是「根本没有续传」。

    这里改成：本地已有某个构建的 .part（≥8MB）或完整 wheel，就优先用那个构建；
    没有本地痕迹才用最新。旧构建仍留在 S3 上（实测几个月前的都能下）。
    """
    if not wdir or not os.path.isdir(wdir) or len(keys) < 2:
        return keys
    keep = []

    def _local(k):
        fname = want["torch"][k][0]
        full = os.path.join(wdir, fname)
        try:
            if os.path.isfile(full) and os.path.getsize(full) > 0:
                return "full"
            part = full + ".part"
            if os.path.isfile(part) and os.path.getsize(part) >= _ROCM_LOCAL_KEEP:
                return "part"
        except OSError:
            pass
        return ""

    for k in keys:
        kind = _local(k)
        if kind:
            keep.append((k, kind))
    if not keep:
        return keys
    k0, kind0 = keep[0]
    if k0 == keys[0]:
        if kind0 == "part":
            try:
                mb = os.path.getsize(
                    os.path.join(wdir, want["torch"][k0][0] + ".part")) / 1048576
                log(f"  本地已有断点 {mb:.1f}MB，接着续传（不重新开始）")
            except OSError:
                pass
        return keys
    log(f"沿用上次没下完的构建：{want['torch'][k0][0]}")
    log("  （nightlies 每天出新构建；直接用最新会让本地断点作废，先下完这一个）")
    rest = [k for k in keys if k not in [x for x, _ in keep]]
    return [k for k, _ in keep] + rest


def _rocm_wheels_from_index(index: str, py_tag: str = "",
                            log=print, wdir: str | None = None) -> list | None:
    """直接从 AMD ROCm 的 PEP 503 索引解析 torch + torchvision 的 wheel 清单。

    为什么不能只靠 `_pip_report_wheels`：ROCm 源**没有 PEP 658 元数据文件**，
    pip 的 --dry-run 必须把整个 wheel 下完才能读到元数据（实测 torch 单个
    638MB）。下载到一半超时/断线就整条路径失败 → 退化为 CPU 版，客户
    （780M）现场看到的就是「装完 CPU 版 + 一句可装 ROCm 的提示」。
    这里只抓两个 ~330KB 的索引页挑出配对版本，再用 download_multi 断点续传
    下大包，稳得多。

    返回 [(fname, url, sha256)]（sha 为空 = 该源不提供，跳过校验）；
    解析不出返回 None。
    """
    import re as _re
    from urllib.parse import urljoin, unquote
    py_tag = (py_tag or "").strip().lower()
    if not py_tag:
        return None
    want = {"torch": {}, "torchvision": {}}
    for pkg in want:
        page = urljoin(index.rstrip("/") + "/", pkg + "/")
        try:
            html = _http_text(page)
        except Exception as e:
            log(f"⚠️ 读取 {pkg} 索引失败：{type(e).__name__}: {e}")
            return None
        for href in _re.findall(r'href="([^"]+\.whl)"', html, _re.I):
            fname = unquote(href.rsplit("/", 1)[-1])
            low = fname.lower()
            if not low.startswith(pkg + "-") or "-win_amd64.whl" not in low:
                continue
            if f"-{py_tag}-" not in low:
                continue
            # torch-2.10.0+rocm7.14.0a20260611-cp313-cp313-win_amd64.whl
            # torchvision-0.26.0a0+rocm7.12.0a20260223-cp313-...
            ver = fname[len(pkg) + 1:].split("-cp", 1)[0]
            m = _re.match(r"^(.+)\+rocm([0-9.]+)a(\d{8})$", ver)
            if not m:
                continue
            key = (m.group(2), m.group(3))      # (rocm 版本, 构建日期)
            want[pkg][key] = (fname, urljoin(page, href))
    if not want["torch"]:
        log("⚠️ ROCm 索引里没有匹配当前 Python 的 Windows torch 轮子")
        return None
    # 选最新的 torch，再配同一次构建的 torchvision（同一 rocm 版本 + 日期最稳）
    keys = sorted(want["torch"], key=lambda k: (tuple(int(x) for x in
                    k[0].split(".") if x.isdigit()), k[1]), reverse=True)
    keys = _prefer_local_build(keys, want, wdir, log)
    for key in keys:
        tv = want["torchvision"].get(key)
        if tv:
            t = want["torch"][key]
            log(f"ROCm 轮子：{t[0]} + {tv[0]}")
            return [(t[0], t[1], ""), (tv[0], tv[1], "")]
        # torchvision 落后一两天是常态：同 rocm 版本里取不晚于 torch 的最新一个
        cands = [k for k in want["torchvision"] if k[0] == key[0] and k[1] <= key[1]]
        if cands:
            k2 = max(cands, key=lambda k: k[1])
            t, tv = want["torch"][key], want["torchvision"][k2]
            log(f"ROCm 轮子：{t[0]} + {tv[0]}（torchvision 最近构建）")
            return [(t[0], t[1], ""), (tv[0], tv[1], "")]
    # 实在配不上：只装 torch（少个 torchvision 也能跑大部分工作流）
    key = keys[0]
    t = want["torch"][key]
    log(f"⚠️ 找不到配对的 torchvision，仅安装 {t[0]}")
    return [(t[0], t[1], "")]


def _torch_post_check(python_exe: str, variant: str, log=print) -> bool:
    """安装后自检：import 能过 + 版本对得上变体（装 cu 出 +cpu = 失败）。
    磁盘满时 pip 可能报成功但留下损坏文件；pip"已满足"也可能装了个寂寞。

    ROCm 版要单独判定（2026-11-19）：它在 Windows 上装的是 HIP 后端，
    `torch.version.cuda` 是 **None** —— 只看这个字段会把成功安装误判成
    「装成了 CPU 版」，白让用户重下 5GB。真正的标记是 `torch.version.hip`。
    """
    r2 = run([python_exe, "-c",
              "import torch;print(torch.__version__);"
              "print(getattr(torch.version,'cuda') or 'cpu');"
              "print(getattr(torch.version,'hip') or '')"],
             capture_output=True, text=True, timeout=300)
    if r2.returncode != 0:
        err_tail = ((r2.stderr or "").strip().splitlines() or ["未知错误"])[-1]
        log(f"❌ torch 安装后自检失败（pip 完成但 import 崩溃）：{err_tail[:140]}")
        zeros = _zero_byte_dlls(
            os.path.join(os.path.dirname(python_exe), "Lib", "site-packages", "torch"))
        if zeros:
            log(f"⚠️ 发现 {len(zeros)} 个 0 字节 DLL（如 {os.path.basename(zeros[0])}）"
                "——请确认磁盘空间充足后重新点「安装」强制重装")
        return False
    lines = [(x or "").strip() for x in (r2.stdout or "").strip().splitlines()]
    ver = lines[0] if lines else "?"
    cuda = lines[1] if len(lines) > 1 else "cpu"
    hip = lines[2] if len(lines) > 2 else ""
    if is_rocm_variant(variant):
        if not hip:
            log(f"❌ 安装后自检：torch {ver} 没有 HIP 运行时（要求 {variant}）"
                f"——实际是 {'CUDA ' + cuda if cuda != 'cpu' else 'CPU'} 版，安装未生效")
            return False
        log(f"✅ torch {ver}（ROCm/HIP {hip}）安装完成并通过导入自检")
        return True
    if variant != "cpu" and cuda == "cpu":
        log(f"❌ 安装后自检：torch {ver} 仍是 CPU 版（要求 {variant}）——安装未生效")
        return False
    log(f"✅ torch {ver}（{'CUDA ' + cuda if cuda != 'cpu' else 'CPU 版'}）"
        "安装完成并通过导入自检")
    return True


def _multiarch_pkgs(arch: str, combo: tuple | None = None) -> list:
    """拼 AMD 多架构包名。combo 非空 → 钉版本（见 _AMD_VERIFIED_COMBO）

    注意 torchaudio 不带 device extra：AMD 只给 torch/torchvision 发了
    按架构拆的内核包，torchaudio 是通用 wheel（客户现场命令同样如此）。
    """
    if combo:
        return ["torch[device-%s]==%s" % (arch, combo[0]),
                "torchvision[device-%s]==%s" % (arch, combo[1]),
                "torchaudio==%s" % combo[2]]
    return ["torch[device-%s]" % arch,
            "torchvision[device-%s]" % arch,
            "torchaudio"]


def _ver_gone(blob: str) -> bool:
    """pip 输出里是否表明「这个版本/包在源里不存在」（区别于网络中断）

    钉版本装不上时只有两种可能：版本被下架、或网断了。前者该退回最新版，
    后者该让用户重试 —— 混在一起处理会让网络差的用户白等一轮完整下载。
    """
    b = blob or ""
    return ("No matching distribution" in b
            or "Could not find a version" in b
            or "from versions: none" in b)


def _wheels_purge_combo(wdir: str, combo: tuple) -> int:
    """删掉 wdir 里属于 combo 的残留 wheel（钉版本退回最新版前必须清）

    不清的后果：目录里同时躺着 2.13.0 的 torch 和 2.15.0 的 device 包，
    第 2 段 `--no-index --find-links` 会挑出互相不匹配的一对，装完 import 就崩。
    """
    if not wdir or not os.path.isdir(wdir):
        return 0
    keys = [v.split("+")[0] + "+" + v.split("+")[1] for v in combo if "+" in v]
    n = 0
    for f in os.listdir(wdir):
        if not f.endswith(".whl"):
            continue
        if any(k.replace("+", "_").lower() in f.lower().replace("+", "_")
               for k in keys):
            try:
                os.remove(os.path.join(wdir, f))
                n += 1
            except OSError:
                pass
    return n


def _install_torch_multiarch(python_exe: str, arch: str, variant: str,
                             log=print, prog=None, control=None,
                             wheels_dir: str | None = None) -> bool:
    """AMD 官方多架构包安装（2026-12-08）

    `torch[device-gfx1103]` 会带出该架构的内核包与 ROCm 运行时，全部来自
    _AMD_STABLE_INDEX（源自带 filelock/sympy/numpy 等通用依赖，不用另配镜像）：
        torch 109MB + amd-torch-device-gfx1103 50MB
        + amd-torch-device-gfx110x 307MB + rocm-sdk-* 运行时
    比 nightly 的 3~5GB 小一个量级，且**不需要 HSA_OVERRIDE_GFX_VERSION**。

    **两段式**（2026-12-06 客户 30KB/s 的教训，不能违背）：
      1. 先 `pip download` 把包全部下到 wheels 目录 —— 失败时旧 torch 原地不动
      2. 下完才 uninstall + `--no-index --find-links` 本地装（秒装，不重复下载）
    以前「先卸再下」的写法，一下失败机器上连能用的 CPU 版都没了。
    """
    combo = _AMD_VERIFIED_COMBO.get(arch)
    pkgs = _multiarch_pkgs(arch, combo)
    wdir = wheels_dir or os.path.join(os.path.dirname(python_exe), "wheels")
    log("AMD 多架构包（官方源）：%s" % " + ".join(pkgs))
    if combo:
        log("　　版本：已真机验证的组合（780M 上跑通 ComfyUI 出图链路）")
    log("　　gfx %s 原生内核 —— 不需要 HIP SDK，也不需要 HSA_OVERRIDE_GFX_VERSION"
        % arch)
    log("　　源：%s（下载约 0.4~1.2 GB，比 nightly 的 3~5 GB 小得多）"
        % _AMD_STABLE_INDEX)
    try:
        os.makedirs(wdir, exist_ok=True)
    except OSError as e:
        log("⚠️ 无法创建下载目录 %s（改用 pip 缓存）：%s" % (wdir, str(e)[:80]))
        wdir = ""

    def _download(pkgs_):
        """下到 wdir；返回 (ok, pip 输出)。无 wdir 时直接放行给第 2 段"""
        if not wdir:
            return True, ""
        seen: list = []

        def _cap(line):
            seen.append(str(line))
            log(line)

        ok_ = pip_install(python_exe, pkgs_, _AMD_STABLE_INDEX, log=_cap,
                          prog=prog, subcmd="download",
                          extra=["-d", wdir], timeout=10800)
        return ok_, "\n".join(seen)

    # ---- 第 1 段：只下载，不动现有环境 ----
    if wdir:
        log("先下载到 %s（下载失败时旧 torch 保持可用）…" % wdir)
        ok, blob = _download(pkgs)
        if not ok and combo and _ver_gone(blob):
            # 已验证版本被下架：退回最新版。不清残留的话，目录里会同时躺着
            # 2.13.0 的 torch 和 2.15.0 的 device 包，第 2 段会装出互相不匹配的一对。
            n = _wheels_purge_combo(wdir, combo)
            log("⚠️ 已验证版本 %s 在源里已不存在（清掉 %d 个残留），"
                "退回最新版重试…" % (combo[0], n))
            pkgs = _multiarch_pkgs(arch, None)
            log("改用最新版：%s" % " + ".join(pkgs))
            ok, blob = _download(pkgs)
        if not ok:
            log("❌ 下载失败 —— 现有 torch 保持原样，可直接重试（已下的部分会复用）")
            return False

    # ---- 第 2 段：下完了才卸载 + 本地装 ----
    log("卸载旧 torch 三件套（干净起装，防混装/防已满足跳过）…")
    try:
        run([python_exe, "-m", "pip", "uninstall", "-y",
             "torch", "torchvision", "torchaudio"],
            capture_output=True, text=True, timeout=600)
    except Exception as e:                  # noqa: BLE001
        log("⚠️ 卸载旧 torch 失败（继续尝试安装）：%s" % str(e)[:120])
    extra = ["--no-index", "--find-links", wdir] if wdir else None
    seen2: list = []

    def _cap2(line):
        seen2.append(str(line))
        log(line)

    ok = pip_install(python_exe, pkgs, _AMD_STABLE_INDEX, log=_cap2,
                     prog=prog, extra=extra, timeout=10800)
    if not ok and combo and _ver_gone("\n".join(seen2)):
        # wdir 创建失败、或下载阶段没暴露「版本不存在」时，这里兜最后一次
        log("⚠️ 已验证版本装不上（源里已无该版本），退回最新版重装…")
        pkgs = _multiarch_pkgs(arch, None)
        ok = pip_install(python_exe, pkgs, _AMD_STABLE_INDEX, log=log,
                         prog=prog, extra=extra, timeout=10800)
    if not ok:
        log("❌ AMD 多架构包没装上（源不通，或该架构没有对应版本）")
        return False
    return _torch_post_check(python_exe, variant, log)


def install_torch(python_exe: str, variant: str, log=print,
                  mirror: str = PYPI_MIRRORS["官方"], wheels_dir: str | None = None,
                  prog=None, control=None) -> bool:
    """按变体安装 torch 三件套。
    · 磁盘空间预检：cu 版需约 6GB（解压+安装），不足直接失败并明确提示
      （磁盘满会留下 0 字节 DLL → import 时报 WinError 193，事后极难排查）
    · cu 变体：已装 CPU 版 → 先卸载再装（防混装）；torch 已装但无法 import
      （安装损坏）→ --force-reinstall 强制重装
    · wheels_dir 存在匹配的本地 wheel 时用 --find-links 秒装（免 2.5GB 慢速下载）
    · 安装后 import 自检：pip 成功 ≠ 真的能用，损坏要当场抓住
    · ROCm 变体（2026-11-19，形如 "rocm-gfx1100"）：index 由 amd_rocm_index 决定，
      没有国内镜像可用，只能走 AMD nightlies 直连 + 断点续传
    · control（2026-12-03 客户问「这个没有做断点续传吗」）：暂停/取消信号，
      只作用于下载阶段；叫停后不再回退 CPU 版（回退会真的把 CPU 包装上）"""
    rocm = is_rocm_variant(variant)
    # ROCm 的 torch + rocblas/miopen 比 CUDA 版还大（实测 3.5~5GB，解压后更多）
    need_gb = 3.0 if variant == "cpu" else (10.0 if rocm else 6.0)
    free = _free_gb(os.path.dirname(python_exe) or ".")
    if free is not None and free < need_gb:
        log(f"❌ 磁盘空间不足：{os.path.splitdrive(python_exe)[0] or '目标盘'} "
            f"剩余 {free:.1f} GB，安装 PyTorch（{variant}）需要约 {need_gb:.0f} GB。"
            "请清理磁盘后重试（torch 约 6GB，磁盘满会导致安装损坏）。")
        return False

    # ROCm 的 Windows 构建经常没有 torchaudio（nightlies 里不齐），少装一个少踩坑
    pkgs = ["torch", "torchvision"] if rocm else \
        ["torch", "torchvision", "torchaudio"]
    force_flags: list = []   # 安装损坏时的强制重装参数

    # 检测已装 torch 状态：import 崩了要区分"没装"与"装损坏"（决定 --force-reinstall）
    r = run([python_exe, "-c",
             "import torch;print(getattr(torch.version,'cuda') or 'cpu')"],
            capture_output=True, text=True, timeout=300)
    if r.returncode == 0:
        pass   # 已装：cu 变体在下方统一分批卸载干净起装；cpu 变体由 pip 判已满足
    elif "No module named 'torch'" in (r.stderr or ""):
        # 2026-10-31 修：全新安装绝不能按"安装损坏"处理——--force-reinstall
        # --no-deps 会装出缺依赖的残缺 torch（新装环境必炸，此前被步骤3
        # 预装依赖掩盖才侥幸能跑）
        log("torch 未安装，全新安装")
    else:
        # pip 认为已装、但 import 直接崩（典型：0 字节 DLL / WinError 193）
        err_tail = ((r.stderr or "").strip().splitlines() or ["未知错误"])[-1]
        log(f"⚠️ 检测到 torch 已安装但无法加载（安装损坏）：{err_tail[:140]}")
        zeros = _zero_byte_dlls(
            os.path.join(os.path.dirname(python_exe), "Lib", "site-packages", "torch"))
        if zeros:
            log(f"⚠️ 发现 {len(zeros)} 个 0 字节 DLL（如 {os.path.basename(zeros[0])}）"
                "——通常是磁盘空间不足/下载中断导致，将强制重装修复")
        force_flags = ["--force-reinstall", "--no-deps"]

    if variant == "cpu":
        if not pip_install(python_exe, pkgs, mirror, log=log,
                           extra=force_flags, prog=prog):
            return False
        return _torch_post_check(python_exe, variant, log)

    if rocm:
        arch = str(variant).split("-", 1)[1]
        # 2026-12-08：AMD 官方多架构包优先（见 _AMD_STABLE_INDEX 注释）。
        # 这条路上包名带 extra、依赖 rocm[libraries]，与 nightly 完全不同，
        # 所以直接交给 pip 解析，不走 _rocm_wheels_from_index 的手工下载
        # （包名带 extra、文件名也不同，硬解析只会更脆）。
        if arch in _AMD_DEVICE_ARCHS:
            return _install_torch_multiarch(
                python_exe, arch, variant, log=log, prog=prog, control=control,
                wheels_dir=wheels_dir)
        idx = amd_rocm_index(arch)
        if not idx:
            log(f"❌ 未知的 ROCm 架构 {arch}（没有对应的 wheel 源）")
            return False
        log(f"ROCm 源：{idx}（gfx {arch}）")
    else:
        idx = TORCH_VARIANTS[variant]["index"]
    wdir = wheels_dir or os.path.join(os.path.dirname(python_exe), "wheels")
    os.makedirs(wdir, exist_ok=True)

    # 卸干净再装：防 pip 把同版本 CPU wheel 判"已满足"静默跳过（装了个寂寞）。
    # ★ 2026-12-06 改顺序：**卸载推迟到「包已经下完、真要装」的那一刻**。
    #   原来一进门就卸，结果 ROCm 那 640MB 一下失败，环境里连 CPU 版都没了，
    #   回退只能再下一遍 126MB 的 CPU 包（客户 30KB/s 下了一个多小时，看到的就是
    #   「怎么又在下 torch」）。现在下载失败 = 旧 torch 原地不动。
    def _uninstall_old():
        log("卸载旧 torch 三件套（干净起装，防混装/防已满足跳过）…")
        run([python_exe, "-m", "pip", "uninstall", "-y", *pkgs],
            capture_output=True, text=True, timeout=600)

    # ★ 2026-10-31 修：torch cu wheel 3GB+，pip 自身无断点续传，download.pytorch.org
    #   大包 SSL 断连一次就前功尽弃（实测 E2E 因此装出 CPU 版）。改为：
    #   pip --dry-run --report 解析 wheel 清单 → download_multi 多源断点续传预下载
    #   到 wheels_dir（sha256 校验，已下过的秒复用）→ 本地 wheel 显式安装
    #   （显式文件路径不会被 pip"已满足"跳过）。
    # ★ 2026-12-02（客户 780M）：ROCm 源**没有 PEP 658 元数据**，pip --dry-run
    #   会把 638MB 的 torch 整包拖下来才读到 metadata，超时即整条路径失败。
    #   改走 _rocm_wheels_from_index（只抓 330KB 索引页、按 rocm 版本+构建日期
    #   配对 torch/torchvision），失败再退回 dry-run 解析。
    plan = None
    _py_tag = _py_tag_of(python_exe) if rocm else ""
    if rocm:
        # wdir 传进去：nightlies 每天滚动构建，文件名的日期跟着变。跨天重试时
        # 若仍取「最新构建」，昨天下了 400MB 的 .part 就白扔了——客户看到的
        # 就是「明明没下完，重开又从 0 开始」。本地已有断点就锁定那个构建。
        plan = _rocm_wheels_from_index(idx, _py_tag, log, wdir=wdir)
        if not plan:
            # 2026-12-07 客户 780M 第二次现场：国内直连 AMD nightlies 常年超时，
            # 索引一读不到就整条路断。但「别处下好、放过来」本该是兜底方案 ——
            # 原来只有索引解析成功才会走到「复用本地 wheel」，索引一失败就直接
            # 回退 pip，用户辛苦下好的 638MB 文件完全用不上。
            plan = _local_rocm_wheels(wdir, _py_tag, log)
        if not plan:
            log("⚠️ 连不上 AMD 源，本地也没有现成的 ROCm 轮子")
            log(f"   手动下载：用浏览器打开 {idx}torch/ ，挑最新日期的")
            log(f"   torch-*+rocm*-{_py_tag or 'cp3XX'}-{_py_tag or 'cp3XX'}-win_amd64.whl")
            log("   （torchvision 同日期的一起下），放进下面这个目录后点「重试」：")
            log(f"   {wdir}")
    if not plan and not rocm:
        # ROCm 源没有 PEP 658 元数据，dry-run 要下完整包才能读 metadata；
        # 索引都读不到时再跑一遍只会让客户多等 10 分钟（超时 600s）。
        plan = _pip_report_wheels(python_exe, pkgs, idx, log)
    if rocm:
        # 只装到 torch（缺 torchvision）也可以跑大部分工作流，别因此回退 CPU
        ready = bool(plan) and any(f.startswith("torch-") for f, _, _ in plan)
    else:
        ready = bool(plan) and all(
            any(f.startswith(p + "-") for f, _, _ in plan) for p in pkgs)
    if ready:
        wheel_paths = []
        for fname, url, sha in plan:
            dest = os.path.join(wdir, fname)
            # 完整文件直接复用：dest 只会在「大小校验通过」后才由 .part 改名而来
            # （见 download_multi），所以存在即为完整。ROCm 源不提供 sha256，
            # 原来 `sha and ...` 会把下好的 638MB 判成不可用、重下一遍。
            if os.path.isfile(dest) and (not sha or _sha256_of(dest) == sha):
                log(f"复用本地 wheel：{fname}")
            else:
                # 源顺序：官方 → 阿里（平铺镜像，最新）→ 上交（301→s3，Range 保留）→ 腾讯
                # 腾讯是 PyPI 风格布局（多一层包名目录），且同步滞后于官方
                # （2026-11 实测 cu130 止步 torch 2.9.1）——新版 wheel 在此 404 会
                # 快速跳过，旧版可用，故放在末位当补充
                _pkg = fname.split("-", 1)[0]      # torch / torchvision / torchaudio
                if rocm:
                    # AMD nightlies 没有国内镜像，只能直连；
                    # download_multi 负责断点续传 + 首选源失败不换源
                    srcs = [url]
                else:
                    srcs = [url,
                            f"https://mirrors.aliyun.com/pytorch-wheels/{variant}/{fname}",
                            f"https://mirror.sjtu.edu.cn/pytorch-wheels/{variant}/{fname}",
                            f"https://mirrors.cloud.tencent.com/pytorch-wheels/"
                            f"whl/{variant}/{_pkg}/{fname}"]
                log(f"预下载 wheel：{fname}（断点续传+多源）")
                _pos_hint = ""
                _part = dest + ".part"
                try:
                    if os.path.isfile(_part) and os.path.getsize(_part) > 0:
                        _pos_hint = f"，本地已有断点 {os.path.getsize(_part) / 1048576:.1f}MB，接着下"
                except OSError:
                    _pos_hint = ""
                if _pos_hint:
                    log(f"  续传{_pos_hint.split('，', 1)[-1]}")
                if not download_multi(srcs, dest, log=log, expected_sha=sha or None,
                                      control=control):
                    log(f"❌ {fname} 多源下载失败")
                    return False
            wheel_paths.append(dest)
        _uninstall_old()
        # ★ 2026-12-07 客户 780M 真凶：ROCm 的 torch wheel 依赖 `rocm==<版本>`
        #   运行时包，**只在 AMD 源里有**。原来这里用 PyPI 镜像解析依赖，
        #   镜像里恰好有个同名无关包 `rocm 0.1.0`，于是 pip 报
        #   「Could not find a version that satisfies rocm==7.14.0a20260611
        #   (from versions: 0.1.0)」→ 整条 ROCm 安装判失败 → 回退 CPU。
        #   客户看到的就是「一直装 CPU 版、点重试也没用」，而 wheel 其实早就下好了。
        #   修法：主索引仍用镜像（filelock/sympy 等依赖在那儿），AMD 源加为额外索引
        #   供 `rocm` 包解析。
        _extra = list(force_flags)
        if rocm:
            _extra += ["--extra-index-url", idx]
        if not pip_install(python_exe, wheel_paths, mirror, log=log,
                           prog=prog, extra=_extra or None):
            return False
        return _torch_post_check(python_exe, variant, log)

    # 清单解析失败（离线元数据/老 pip）→ 回退直连 pip（无续传，赌一次网络）
    log("wheel 清单解析失败，回退直连 pip 安装（无续传，网络抖动可能失败）")
    f_links = []
    if wheels_dir and os.path.isdir(wheels_dir):
        for f in os.listdir(wheels_dir):
            if variant in f and f.endswith(".whl"):
                f_links = ["--find-links", wheels_dir]
                log(f"发现本地 wheel 缓存（{f}），跳过大包下载")
                break

    # ★ 2026-12-03：原来这里是 subprocess.run(capture_output) —— 整个 pip
    #   （含 126MB 的 torch 下载）期间日志区一个字都不出，结束后才一次性吐
    #   10 行。客户截图「阶段 4/5 卡在 78%，不知道下了多少」正是这条路径。
    #   改成和正常路径同一个 pip_install（流式 + --progress-bar raw + prog
    #   回调），下载时顶部就有进度条。
    _uninstall_old()
    if not pip_install(python_exe, pkgs, idx, log=log,
                       extra=list(force_flags) + list(f_links),
                       timeout=10800, prog=prog):
        return False
    return _torch_post_check(python_exe, variant, log)


def install_torch_for_gpu(python_exe: str, mirror: str,
                          wheels_dir: str | None = None, log=print,
                          prog=None, allow_fallback: bool = True,
                          control=None) -> dict:
    """按本机显卡自动选变体并安装 torch（向导/环境页的统一入口）。

    2026-12-02：原先向导 _install_torch_step 与环境页修复项各自拿
    gpu.torch_variant，AMD 永远装 CPU 版，用户只能看到「可装 ROCm 版」的
    提示却没法装。这里把「选变体 → 装 → 失败回退 → 验证」收成一条，
    向导重试、环境页修复、全量安装三条路走同一份逻辑。

    返回 {ok, variant, gpu_ok, hip, gpu, rocm}
    """
    gpu = detect_gpu()
    variant, plan = pick_torch_variant(gpu)
    log(f"显卡: {gpu.label}")
    if plan:
        log(f"后端: ROCm（{plan['note']}）")
        if plan.get("multiarch"):
            log("开始安装 torch（%s）—— AMD 官方多架构包，下载约 0.4~1.2 GB，"
                "只从 AMD 官方源下载，请耐心等待…" % variant)
        else:
            log(f"开始安装 torch（{variant}），ROCm 包约 3~5GB（比 CUDA 版更大），"
                "只从 AMD 官方源下载、无国内镜像，请耐心等待…")
        if plan["hsa"]:
            # 真正注入点在 app/process.py（每次启动按当前显卡动态判定），
            # 这里只把结论打进日志，方便用户对照排查
            log(f"  启动时将自动注入 HSA_OVERRIDE_GFX_VERSION={plan['hsa']}"
                f"（让运行时按 {plan['arch']} 的内核走）")
    else:
        log(f"开始安装 torch（{variant}）"
            + ("，CUDA 包约 1.5~2.5GB，请耐心等待…" if variant != "cpu" else "…"))

    # 收集本次安装日志：回退时要能一句话说出「为什么」，而不是让客户翻几百行
    _rec: list = []

    def _log_rec(line):
        _rec.append(str(line))
        if len(_rec) > 600:                 # 长跑安装别把内存吃穿
            del _rec[:300]
        log(line)

    ok = install_torch(python_exe, variant, log=_log_rec, mirror=mirror,
                       wheels_dir=wheels_dir, prog=prog, control=control)
    if not ok and control is not None and control.stopped():
        # 用户按了暂停/取消 → 这是「主动停下」，不是安装失败：
        # 不能回退 CPU 版（那会真的装个 CPU 包，还烧掉刚下好的断点上下文）
        log("已按要求停止（断点保留，下次接着下）")
        return {"ok": False, "variant": variant, "gpu_ok": False,
                "hip": "", "gpu": gpu, "rocm": bool(plan), "stopped": True}
    why = ""
    if not ok and variant != "cpu" and allow_fallback:
        kind = "ROCm" if plan else "CUDA"
        why = fallback_reason(_rec)
        if plan:
            # 记一笔：下次检测直接给「先用 CPU 继续」的出路，不再无限劝重试
            record_rocm_failure(why, str(plan.get("arch") or ""))
        # 回退要出声，还要说清**根因**：原来只写「失败原因见上文日志」，
        # 客户根本不会去几百行日志里翻，于是重复点「重试」再失败一次
        # （2026-12-06 客户现场：三次都停在 CPU 版，还以为是软件把他当 N 卡）。
        log(f"⚠️ {kind} 版 torch 没装上（{why}）→ 已回退 CPU 版保底运行。"
            "显卡加速**未启用**，这次出图会走 CPU（慢）。")
        if plan:
            # 诊断块（2026-12-07）：AMD 用户报「装完还是 CPU」时，前几行日志全是
            # pip 的 Requirement already satisfied，根因早被滚出屏幕。这 5 行把
            # 「什么卡 / 走哪个方案 / 卡在哪 / 怎么办」一次说清，客户截图就够定位。
            log("　　──── AMD 加速诊断（截图这 5 行发回即可）────")
            log(f"　　显卡：{getattr(gpu, 'name', '?')}"
                f"（架构 {getattr(gpu, 'arch', '?')} → 按 {plan.get('arch')} 运行）")
            log(f"　　方案：{plan.get('variant')}　源：{plan.get('index')}")
            log(f"　　失败：{why}")
            if "磁盘" in why:
                log("　　处置：清出约 10 GB 磁盘空间后点「重试」")
            else:
                log("　　处置：ROCm 包 1~2 GB 且只有 AMD 官方源，国内直连常中断；"
                    "换网络（手机热点）后点「重试」，已下部分会续传")
        _rec.clear()
        # 已经是能用的 CPU 版就别再下一遍 126MB —— 客户看到的「又在装 torch」
        # 十有八九就是这个（2026-12-06）。只有 torch 真的没了才重装。
        _still_ok = False
        try:
            _r = run([python_exe, "-c",
                      "import torch;print(getattr(torch.version,'cuda') or 'cpu')"],
                     capture_output=True, text=True, timeout=300)
            _still_ok = _r.returncode == 0 and "cpu" in (_r.stdout or "").lower()
        except Exception:                       # noqa: BLE001
            _still_ok = False
        if _still_ok:
            log("本地已是可用的 CPU 版 torch —— 跳过重装，直接继续（不重复下载）")
            variant = "cpu"
            ok = True
        elif install_torch(python_exe, "cpu", log=_log_rec, mirror=mirror, prog=prog):
            variant = "cpu"
            ok = True

    # 加速自检：ROCm 在 Windows 上同样以 torch.cuda.is_available() 表示，
    # 必须靠 torch.version.hip 认出「装的是 ROCm 版」而不是继续当 CPU 版劝重装
    gpu_ok, hip = False, ""
    try:
        r = run([python_exe, "-c",
                 "import torch;"
                 "print('HIP=' + (getattr(torch.version, 'hip') or ''));"
                 "print('CUDA_OK' if torch.cuda.is_available() else 'CUDA_NO')"],
                capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            tail = ((r.stderr or "").strip().splitlines() or ["未知错误"])[-1]
            log(f"❌ torch 无法导入（安装损坏或依赖不全）：{tail[:140]}")
        else:
            out = (r.stdout or "").strip()
            for ln in out.splitlines():
                if ln.startswith("HIP="):
                    hip = ln[4:].strip()
            gpu_ok = "CUDA_OK" in out
            if hip:
                # 真装成 ROCm 了：清掉上次的失败记录，别再跟用户提"上次没装上"
                clear_rocm_failure()
            # 2026-12-06：标签必须取「实际装上的变体」，不取「本来想装的方案」
            tag = torch_tag_of(variant, "", hip)
            if gpu_ok:
                log(f"torch 安装完成，GPU 加速（{tag}）: ✅ 可用")
            elif hip:
                log(f"⚠️ torch 安装完成（{tag}），但加速未点亮"
                    "（这类卡属实验性路径，可能仍需换独立显卡）"
                    "——可点「跳过此步」先按 CPU 使用")
            elif variant == "cpu" and plan:
                # 回退后的真实状态：AMD 卡 + CPU 版。这里绝不能再出现 CUDA 字样
                log(f"⚠️ 当前是 CPU 版 torch（{why or '显卡加速未装成'}）"
                    "——ComfyUI 会以 CPU 运行；要试 AMD 加速请点「重试」")
            elif getattr(gpu, "vendor", "") == "nvidia":
                log(f"⚠️ torch 安装完成，GPU 加速: 不可用（检测到 {gpu.name} "
                    "却以 CPU 运行）——可点「重试」重装 CUDA 版")
            else:
                log(f"⚠️ torch 安装完成（{tag}），GPU 加速: 不可用（将以 CPU 运行）")
    except Exception:
        log("torch 验证跳过")

    return {"ok": bool(ok), "variant": variant, "gpu_ok": gpu_ok,
            "hip": hip, "gpu": gpu, "rocm": plan, "reason": why}


_TORCH_REQ_RE = re.compile(
    r"^\s*(torch|torchvision|torchaudio)\s*(?:\[[^\]]*\])?\s*(?:[<>=!~].*)?$",
    re.IGNORECASE)


def _torch_importable(python_exe: str) -> bool:
    """解释器里 torch 能不能 import（拿不准就当没装，走老路）"""
    try:
        r = run([python_exe, "-c", "import torch"],
                capture_output=True, text=True, timeout=120)
        return r.returncode == 0
    except Exception:                       # noqa: BLE001
        return False


def _req_without_torch(req_path: str, log=print) -> str | None:
    """把 requirements.txt 里 torch 三件套剔掉，返回临时文件路径（没得剔返回 None）

    2026-12-07（客户 780M，日志包实锤）：
        Collecting torch (from -r requirements.txt (line 4))
        Using cached torch-2.15.0-cp313-cp313-win_amd64.whl (126.7 MB)
    他先修「加速」装上 ROCm 版，再修「依赖」，这一行又把镜像里的 CPU 版
    装回去 —— 界面说"修好了"，实际加速没了，于是反复投诉「还是 CPU 版」。
    torch 的变体（cuXXX / rocm-gfxXXXX）由专门的加速步骤选，requirements
    里那行 `torch` 只会把结果打回 CPU，必须跳过。
    """
    try:
        with open(req_path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    kept, dropped = [], []
    for ln in lines:
        s = ln.strip()
        if s and not s.startswith("#") and _TORCH_REQ_RE.match(s):
            dropped.append(s)
        else:
            kept.append(ln)
    if not dropped:
        return None
    import tempfile
    try:
        fd, tmp = tempfile.mkstemp(prefix="comfyhub_req_", suffix=".txt")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(kept) + "\n")
    except OSError:
        return None
    log("已装 torch —— requirements 里的 {} 跳过（避免被镜像的 CPU 版覆盖）"
        .format("、".join(dropped)))
    return tmp


def install_comfyui_requirements(python_exe: str, comfyui_path: str, log=print,
                                 mirror: str = PYPI_MIRRORS["阿里云"],
                                 prog=None) -> bool:
    """装 ComfyUI 本体依赖（requirements.txt）。

    失败自动换源重试：按「所选源 → 其余 PYPI_MIRRORS」顺序逐个尝试、成功即停，
    不再硬编码换清华 —— 2026-12 客户案例：清华源整包缺失
    comfyui-workflow-templates-media-assets-02，换过去照样挂；且首源就是
    清华时旧代码 alt == mirror 直接跳过重试。全部失败后按 pip 输出分类
    提示：缺包（镜像未同步）≠ 网络问题，别再一律误报「网络中断」。
    """
    req = os.path.join(comfyui_path, "requirements.txt")
    # 2026-12-07：torch 已经装好（尤其是 ROCm/CUDA 版）时，requirements 里
    # 那行 `torch` 会把镜像里的 CPU 版装回来，覆盖掉加速版。跳过它。
    tmp_req = None
    if _torch_importable(python_exe):
        tmp_req = _req_without_torch(req, log=log)
    use_req = tmp_req or req
    order = [mirror] + [u for u in PYPI_MIRRORS.values() if u != mirror]
    missing_pkg = False          # 是否观察到「镜像缺包」特征
    try:
        for i, url in enumerate(order):
            if i:
                log("⚠️ {}：{}".format(
                    "首次安装失败，自动换镜像重试" if i == 1
                    else "仍失败，继续换镜像重试", url))
            # 收集本次 pip 输出，仅用于失败后的错误分类（日志行为不变）
            seen: list = []

            def _cap(line, _buf=seen):
                _buf.append(str(line))
                log(line)

            if pip_install(python_exe, ["-r", use_req], url, log=_cap, prog=prog):
                return True
            blob = "\n".join(seen)
            # pip 缺包特征：整包 404 / 该版本不存在（网络故障不会出现这两句）
            if ("No matching distribution" in blob
                    or "from versions: none" in blob):
                missing_pkg = True
    finally:
        if tmp_req:
            try:
                os.remove(tmp_req)
            except OSError:
                pass
    if missing_pkg:
        log("❌ 依赖安装失败：PyPI 镜像未同步该依赖包（非网络问题，已试过全部"
            "镜像）。可稍后重试，或直接点「再次检测」重走本步。")
    else:
        log("❌ 依赖安装失败：网络中断或镜像不可用。可更换 PyPI 镜像后重试，"
            "或直接点「再次检测」重走本步。")
    return False


# ---------------- 便携 Git（MinGit） ----------------
_FIND_GIT_CACHE = []   # 进程级缓存（结果可能为 None，用列表区分「未查过」）


def find_git() -> str | None:
    if _FIND_GIT_CACHE:
        return _FIND_GIT_CACHE[0]
    for c in (r"C:\Program Files\Git\cmd\git.exe",
              r"C:\Program Files (x86)\Git\cmd\git.exe"):
        if os.path.isfile(c):
            _FIND_GIT_CACHE.append(c)
            return c
    from shutil import which
    p = which("git")
    if p:
        _FIND_GIT_CACHE.append(p)
        return p
    # ComfyHub 自带便携 Git
    cand = os.path.join(tools_root(), "MinGit", "cmd", "git.exe")
    out = cand if os.path.isfile(cand) else None
    _FIND_GIT_CACHE.append(out)
    return out


def tools_root() -> str:
    """工具存放根目录：<数据根>\\tools（便携模式=程序目录\\data\\ComfyHub\\tools）
    2026-10-29 用户需求：支持自定义——settings.tools_dir 非空且为绝对路径时优先。
    旧目录不自动搬迁：改路径只影响下次安装/修复（GB 级拷贝中断风险归零，
    旧目录由用户按提示手动删除）。"""
    custom = ""
    try:
        from app.config import CONFIG_PATH
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            custom = str(((json.load(f).get("settings") or {}).get("tools_dir")
                          or "")).strip()
    except Exception:
        custom = ""          # 配置损坏/不存在 → 走默认，绝不因此崩
    if custom and os.path.isabs(custom):
        d = custom
    else:
        from app.paths import data_root
        d = os.path.join(data_root(), "tools")
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass   # 只读检测场景返回路径即可；真正安装写入时会明确报错
    return d


def install_min_git(log=print) -> str:
    """下载便携 MinGit，返回 git.exe 路径"""
    existing = find_git()
    if existing:
        log(f"Git 已可用: {existing}")
        return existing
    root = tools_root()
    dst = os.path.join(root, "MinGit")
    zpath = os.path.join(root, "MinGit.zip")
    ok = download_multi(MINGIT_URLS, zpath, log=log)
    if not ok:
        raise RuntimeError("MinGit 下载失败")
    _unzip(zpath, dst)
    os.remove(zpath)
    exe = os.path.join(dst, "cmd", "git.exe")
    if not os.path.isfile(exe):
        raise RuntimeError("MinGit 解压异常")
    log(f"便携 Git 就绪: {exe}")
    return exe


# ---------------- 一键全流程 ----------------


# ---------------- 步进式安装：每步检测函数 ----------------
# 返回 (status, info, payload)
# status: "ok"=已就绪建议跳过 / "missing"=未安装 / "cpu"=CPU 版建议更新 / "outdated"=旧版本

def detect_python_step(python_exe, tools_dir):
    """步骤1 检测：用户指定解释器 或 便携 Python"""
    if python_exe and os.path.isfile(python_exe):
        return "ok", f"使用指定解释器: {python_exe}", {"python_path": python_exe}
    std = os.path.join(tools_dir, "python", "python.exe")
    if os.path.isfile(std):
        return ("ok", f"ComfyHub 共享便携 Python（所有实例共用，装一次全用）: {std}",
                {"python_path": std})
    return "missing", "未检测到可用的 Python 解释器", {}


def detect_source_step(target_dir):
    """步骤2 检测：ComfyUI 源码（main.py + 特征文件，避免误判同名 main.py）"""
    from app.config import is_comfyui_dir
    if is_comfyui_dir(target_dir):
        return "ok", f"ComfyUI 源码已存在: {target_dir}", {"comfyui_path": target_dir}
    return "missing", "未检测到 ComfyUI 源码（main.py + comfy/ 等特征）", {}


_REQ_MARKS = ["rich", "aiohttp", "kornia", "yaml",
              "comfyui_frontend_package", "comfyui_workflow_templates"]


def detect_requirements_step(python_exe, comfyui_path):
    """步骤3 检测：标志性依赖包（全部在=ok，缺=missing）"""
    if not python_exe:
        return "missing", "缺少 Python，无法检测依赖", {}
    code = ";".join(f"import {m}" for m in _REQ_MARKS)
    try:
        r = run([python_exe, "-c", code], capture_output=True, text=True, timeout=120)
        if r.returncode == 0:
            return "ok", f"核心依赖已齐备（{_len_marks(r)}）——依据解释器: {python_exe}", {}
        return "missing", f"检测到依赖缺失（依据解释器: {python_exe}）", {}
    except Exception as e:
        return "missing", f"依赖检测失败: {e}", {}


def _len_marks(r):
    return "/".join(_REQ_MARKS)


def detect_torch_step(python_exe):
    """步骤4 检测：torch 是否安装 / CUDA / CPU / 版本
    status 额外支持 "broken"：torch 已安装但无法 import（安装损坏，
    如磁盘满导致 0 字节 DLL / WinError 193）→ 引导强制重装而非"未安装"重装"""
    if not python_exe:
        return "missing", "缺少 Python，无法检测 torch", {}
    try:
        r = run([python_exe, "-c",
                 "import torch;print(torch.__version__);"
                 "print(getattr(torch.version,'cuda') or 'cpu');"
                 "print(getattr(torch.version,'hip') or '')"],
                capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            err = (r.stderr or "") + (r.stdout or "")
            if "ModuleNotFoundError" in err and "torch" in err:
                return "missing", "未检测到 torch", {}
            # import 崩了但不是"没装" → 安装损坏
            tail = (err.strip().splitlines() or ["未知错误"])[-1]
            return ("broken",
                    f"torch 已安装但无法加载（安装损坏）：{tail[:120]}"
                    " —— 点「强制重装」修复", {})
        lines = (r.stdout or "").strip().splitlines()
        ver = lines[0].strip() if lines else "?"
        cuda = lines[1].strip() if len(lines) > 1 else "cpu"
        hip = lines[2].strip() if len(lines) > 2 else ""
        if hip:
            # ROCm 版：torch.version.cuda 是 None，必须靠 hip 字段认出来，
            # 否则会显示成「CPU 版」并反复劝用户重装（2026-11-19）
            return "ok", f"已装 torch {ver}（ROCm/HIP {hip}）——AMD 显卡加速已就绪", {}
        if cuda == "cpu":
            # 2026-10-31 修：CPU 版只在有 N 卡时算"未达标"——无 N 卡机器上
            # CPU 就是合适版本，不该永远卡"复验未通过"
            gpu = detect_gpu()
            if gpu.vendor == "nvidia":
                return ("cpu", f"已装 torch {ver}（CPU 版）——检测到 {gpu.name}，"
                        "建议更新为 CUDA 版以启用显卡加速", {})
            plan = rocm_plan(gpu)
            if plan:
                # 2026-12-07（客户 780M 第二次现场）：上次已经试过 ROCm 且失败了。
                # 这时再喊「点重试可改装加速版」就是把人钉死在一条走不通的路上 ——
                # 客户的原话是「还是卡在这一步没办法完成安装」。改判为
                # cpu_failed：界面会给「继续（先用 CPU）」和「再试一次」两个出路。
                fail = rocm_recent_failure()
                if fail:
                    return ("cpu_failed",
                            f"已装 torch {ver}（CPU 版）——AMD 加速上次没装上"
                            f"（{fail.get('reason') or '原因见日志'}）；"
                            "可直接点「继续（先用 CPU）」完成安装，"
                            "或换网络后点「再试一次」", {})
                # 点明「重试 = 装 ROCm」：客户 780M 装完 CPU 版后只看到
                # 「可装 ROCm 版」的结论，不知道怎么装（2026-12-02）
                # 2026-12-06：补上「需要多少磁盘」——现场反复失败就是因为
                # ROCm 要 10 GB 而客户没清盘，重试永远停在同一处。
                return ("cpu", f"已装 torch {ver}（CPU 版）——检测到 {gpu.name}，"
                        f"点「重试」可改装 AMD 显卡加速版（{plan['note']}；"
                        "需约 10 GB 空闲磁盘）", {})
            return "ok", f"已装 torch {ver}（CPU 版）——未检测到受支持的显卡，已是合适版本", {}
        return "ok", f"已装 torch {ver}（CUDA {cuda}）——已就绪", {}
    except Exception as e:
        return "missing", f"torch 检测失败: {e}", {}




def verify_comfyui_runnable(python_exe, comfyui_path=None):
    """最终验证：ComfyUI 是否真的能运行。
    返回 (ok: bool, info: str)。检查：解释器存在 + torch/核心依赖可 import + main.py 存在"""
    if not python_exe or not os.path.isfile(python_exe):
        return False, "未找到 Python 解释器"
    try:
        # ★ 门禁要贴近"真实能启动"：ComfyUI 启动必经的模块（曾因只查 3 个包导致
        #   "验证通过但启动报 No module named tqdm"）
        r = run([python_exe, "-c",
                 "import torch, rich, aiohttp, tqdm, einops, safetensors, yaml, PIL"],
                capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            tail = ((r.stderr or "") or "").strip().splitlines()
            why = tail[-1][:120] if tail else "import 校验未通过"
            return False, f"核心依赖缺失（{why}）"
    except Exception as e:
        return False, f"验证执行失败: {e}"
    if comfyui_path and not os.path.isfile(os.path.join(comfyui_path, "main.py")):
        return False, "ComfyUI 源码（main.py）不存在"
    return True, "验证通过：Python + 核心依赖齐备，ComfyUI 可运行"


def full_setup(target_dir: str, python_exe: str | None, mirror_name: str,
               proxy: str, log=print, install_torch_flag: bool = True,
               progress=None, prog=None) -> dict:
    """完整环境安装流程。
    python_exe 为 None 时自动安装便携 Python。
    返回 {comfyui_path, python_path} 或抛异常。
    progress: 可选回调 (step, total) 用于步骤进度条。
    prog: 可选回调 (str) 用于 pip 下载字节进度（原地刷新的单行文案）。
    """
    steps_total = 4 if install_torch_flag else 3
    mirror = PYPI_MIRRORS.get(mirror_name, PYPI_MIRRORS["阿里云"])
    result = {}

    # Step 1: Python
    if progress: progress(1, steps_total)
    log(f"── 步骤 1/{steps_total}：准备 Python 环境 ──")
    py = python_exe or install_portable_python(tools_root(), log=log, proxy=proxy)
    result["python_path"] = py

    # Step 2: 源码
    if progress: progress(2, steps_total)
    log(f"── 步骤 2/{steps_total}：下载 ComfyUI 源码 ──")
    cpath = install_comfyui_source(target_dir, log=log, proxy=proxy)
    result["comfyui_path"] = cpath

    # Step 3: 依赖
    if progress: progress(3, steps_total)
    log(f"── 步骤 3/{steps_total}：安装 ComfyUI 依赖（{mirror_name} 镜像）──")
    if not install_comfyui_requirements(py, cpath, log=log, mirror=mirror,
                                        prog=prog):
        raise RuntimeError("依赖安装失败，请查看日志后重试")

    # Step 4: torch
    if install_torch_flag:
        if progress: progress(4, steps_total)
        log("── 步骤 4/4：检测显卡并安装 PyTorch ──")
        gpu = detect_gpu()
        log(f"显卡: {gpu.label}")
        # 后端决策：N 卡 CUDA / A 卡 ROCm / 其余 CPU。统一走 pick_torch_variant
        # （与向导、环境页同一口径，2026-12-02）
        variant, rplan = pick_torch_variant(gpu)
        if rplan:
            log(f"后端: ROCm（{rplan['note']}）")
            log(f"开始安装 torch（{variant}），ROCm 包约 3~5GB（比 CUDA 版更大），"
                "只从 AMD 官方源下载，请耐心等待…")
            if rplan["hsa"]:
                # 不在官方列表的卡（gfx1103 核显）要靠家族冒充才能用上 GPU。
                # 真正注入点在 app/process.py 的启动环境构造里（每次启动按当前
                # 显卡动态判定），这里只把结论打进日志便于排查。
                log("  启动时将注入 HSA_OVERRIDE_GFX_VERSION=%s"
                    "（让运行时按 %s 的内核走）" % (rplan["hsa"], rplan["arch"]))
        else:
            log(f"开始安装 torch（{variant}），CUDA 包约 1.5~2.5GB，请耐心等待…")
        ok = install_torch(py, variant, log=log, mirror=mirror,
                           wheels_dir=os.path.join(tools_root(), "wheels"),
                           prog=prog)
        if not ok:
            log(f"{variant} 版 torch 安装失败，回退 CPU 版（功能可用但速度慢）")
            install_torch(py, "cpu", log=log, mirror=mirror, prog=prog)
        # GPU 加速验证（ROCm 在 Windows 上同样以 torch.cuda.is_available() 表示）
        try:
            r = run([py, "-c",
                "import torch;"
                "print('HIP=' + (getattr(torch.version,'hip') or ''));"
                "print('CUDA_OK' if torch.cuda.is_available() else 'CUDA_NO')"],
                capture_output=True, text=True, timeout=120)
            out = (r.stdout or "").strip()
            hip = ""
            for ln in out.splitlines():
                if ln.startswith("HIP="):
                    hip = ln[4:].strip()
            tag = ("ROCm/HIP " + hip) if hip else "CUDA"
            log(f"torch 安装完成，GPU 加速（{tag}）: "
                f"{'✅ 可用' if 'CUDA_OK' in out else '❌ 不可用（使用 CPU 模式）'}")
        except Exception:
            log("torch 验证跳过")
    return result
