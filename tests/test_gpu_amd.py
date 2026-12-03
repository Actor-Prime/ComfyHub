# -*- coding: utf-8 -*-
"""AMD 显卡/核显识别回归测试 — 2026-11-18。

背景：ComfyHub 从这一版开始支持 AMD。Windows 上让 AMD 卡跑 PyTorch 只有
ROCm 一条正路，而 ROCm 的 wheel 是**按 gfx 架构分发**的（gfx1100/1101/1200/
1151…），装错架构 = 装了个看不见显卡的 torch。所以「卡名 → gfx 架构」的映射
必须锁死，不能靠感觉。

覆盖（全部离线，不访问网络、不启动子进程）：
    A. 型号 → gfx 架构映射（RDNA1/2/3/4 + 核显）
    B. Windows ROCm 支持范围（官方没点名的卡必须判 False）
    C. 核显判定（含 RX Vega 64 这种"看着像核显其实是独显"的反例）
    D. 加速后端决策（cuda / rocm / dml / cpu）
    E. 多显卡优选（笔记本 AMD 独显 + Intel 核显）
    F. 虚拟显示适配器过滤
    G. GpuInfo.label 文案分支
    H. 注册表枚举走标准库（不依赖可选的 wmi 包）
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import bootstrap as B

FAILS = []
_N = [0]


def check(label, cond, detail=""):
    _N[0] += 1
    if cond:
        print("[PASS] %s" % label)
    else:
        FAILS.append("%s %s" % (label, detail))
        print("[FAIL] %s %s" % (label, detail))


# ---------------------------------------------------------------- A + B
_ARCH_CASES = [
    # (卡名, 期望架构, 是否在 Windows ROCm 支持列表)
    ("AMD Radeon RX 9070 XT", "gfx1201", True),      # RDNA4 旗舰
    ("AMD Radeon RX 9070 GRE", "gfx1201", True),
    ("AMD Radeon RX 9060 XT", "gfx1200", True),
    ("AMD Radeon RX 7900 XTX", "gfx1100", True),     # RDNA3 旗舰
    ("AMD Radeon RX 7900 GRE", "gfx1100", True),
    ("AMD Radeon RX 7800 XT", "gfx1101", True),
    ("AMD Radeon RX 7600", "gfx1102", True),
    ("AMD Radeon 8060S Graphics", "gfx1151", True),  # Strix Halo 核显
    # 以下都不在 Windows ROCm 列表：官方没点名就不能假设能跑
    ("AMD Radeon RX 6800 XT", "gfx1030", False),     # RDNA2
    ("AMD Radeon RX 6600", "gfx1030", False),
    ("AMD Radeon(TM) 780M Graphics", "gfx1103", False),   # RDNA3 核显
    ("AMD Radeon 680M", "gfx1032", False),           # RDNA2 核显
    ("AMD Radeon RX 5700 XT", "gfx1010", False),     # RDNA1
]


def t_arch_map():
    """A. 型号 → 架构；B. ROCm 支持范围"""
    for name, arch, ok in _ARCH_CASES:
        got_arch, got_ok = B.amd_arch_of(name)
        check("%s → %s" % (name, arch), got_arch == arch, "got=%r" % (got_arch,))
        check("%s rocm_ok=%s" % (name, ok), got_ok is ok, "got=%r" % (got_ok,))
    # 认不出来的必须返回空，不能猜
    for unknown in ("AMD Radeon(TM) Graphics", "AMD Radeon Pro W5700",
                    "Some Weird Card", ""):
        check("未知卡 %r 不猜架构" % (unknown,), B.amd_arch_of(unknown) == ("", False),
              "got=%r" % (B.amd_arch_of(unknown),))
    # None / 非字符串不许抛
    check("None 不抛异常", B.amd_arch_of(None) == ("", False))
    check("数字不抛异常", B.amd_arch_of(12345) == ("", False))


def t_rocm_index():
    """ROCm wheel 源：支持的架构必须有 index-url"""
    for arch in ("gfx1201", "gfx1200", "gfx1100", "gfx1101", "gfx1102", "gfx1151"):
        url = B.amd_rocm_index(arch)
        check("%s 有 ROCm 源" % arch, url.startswith("https://rocm.nightlies.amd.com/"),
              "got=%r" % (url,))
    for arch in ("gfx1030", "gfx1103", "gfx1010", "", "bogus"):
        check("%r 无 ROCm 源（不能去下错架构）" % (arch,), B.amd_rocm_index(arch) == "")
    check("gfx110X 与 gfx120X 不同源",
          B.amd_rocm_index("gfx1100") != B.amd_rocm_index("gfx1200"))


# ---------------------------------------------------------------- C
_IGPU_CASES = [
    # 独立显卡：绝不能判成核显
    ("AMD Radeon RX Vega 64", False),      # 反例：子串里含 "vega 6"
    ("AMD Radeon RX Vega 56", False),
    ("AMD Radeon RX 7900 XTX", False),
    ("AMD Radeon RX 6800 XT", False),
    ("NVIDIA GeForce RTX 4070 Ti", False),
    ("Intel Arc A770 Graphics", False),    # Arc 独显
    # 核显
    ("AMD Radeon(TM) Vega 8 Graphics", True),
    ("AMD Radeon Vega 11 Graphics", True),
    ("AMD Radeon(TM) 780M Graphics", True),
    ("AMD Radeon 680M", True),
    ("AMD Radeon 8060S Graphics", True),
    ("AMD Radeon(TM) Graphics", True),     # 没型号的通用名 → 按核显处理
    ("Intel(R) UHD Graphics 770", True),
    ("Intel(R) Iris(R) Xe Graphics", True),
]


def t_igpu():
    """C. 核显判定"""
    for name, want in _IGPU_CASES:
        got = B.is_igpu_name(name)
        check("%s igpu=%s" % (name, want), got is want, "got=%r" % (got,))
    check("空名不是核显", B.is_igpu_name("") is False)
    check("None 不抛异常", B.is_igpu_name(None) is False)


# ---------------------------------------------------------------- D
def _gpu(vendor, name="", arch="", rocm_ok=False, igpu=False):
    return B.GpuInfo(vendor=vendor, name=name, arch=arch,
                     rocm_ok=rocm_ok, is_igpu=igpu)


def t_backend():
    """D. 加速后端决策"""
    cases = [
        (_gpu("nvidia", "RTX 4070 Ti"), "cuda"),
        (_gpu("amd", "RX 7900 XTX", "gfx1100", True), "rocm"),
        (_gpu("amd", "RX 9070 XT", "gfx1201", True), "rocm"),
        (_gpu("amd", "RX 6800 XT", "gfx1030", False), "dml"),   # 官方不支持 → DML 兜底
        (_gpu("amd", "Radeon(TM) Graphics", "", False, True), "dml"),
        (_gpu("intel", "UHD Graphics 770", igpu=True), "dml"),
        (_gpu("none"), "cpu"),
    ]
    for g, want in cases:
        got = B.pick_backend(g)
        check("%s/%s → %s" % (g.vendor, g.name or "-", want), got == want,
              "got=%r" % (got,))
    # dml_ok=False 时应落到 cpu，而不是给出不可用的后端
    g = _gpu("amd", "RX 6800 XT", "gfx1030", False)
    check("DML 不可用时退回 cpu", B.pick_backend(g, dml_ok=False) == "cpu")


# ---------------------------------------------------------------- E
def t_best_card():
    """E. 多显卡优选"""
    got = B.best_card([("Intel(R) UHD Graphics 770", "PCI\\VEN_8086", 128),
                       ("AMD Radeon RX 7900 XTX", "PCI\\VEN_1002", 24576)])
    check("AMD 独显 + Intel 核显 → 选 AMD 独显", got and got[0] == "AMD Radeon RX 7900 XTX",
          "got=%r" % (got,))

    got = B.best_card([("Intel(R) Iris(R) Xe Graphics", "PCI\\VEN_8086", 128),
                       ("NVIDIA GeForce RTX 4060 Laptop GPU", "PCI\\VEN_10DE", 8188)])
    check("N 卡 + Intel 核显 → 选 N 卡", got and "NVIDIA" in got[0], "got=%r" % (got,))

    got = B.best_card([("AMD Radeon RX 7600", "PCI\\VEN_1002", 8188),
                       ("AMD Radeon RX 7900 XTX", "PCI\\VEN_1002", 24576)])
    check("两张 AMD 独显 → 选显存大的", got and got[0] == "AMD Radeon RX 7900 XTX",
          "got=%r" % (got,))

    got = B.best_card([("AMD Radeon(TM) Graphics", "PCI\\VEN_1002", 512),
                       ("AMD Radeon RX 7900 XTX", "PCI\\VEN_1002", 24576)])
    check("核显 + 独显 → 选独显", got and got[0] == "AMD Radeon RX 7900 XTX",
          "got=%r" % (got,))

    check("空列表返回 None", B.best_card([]) is None)
    check("None 返回 None", B.best_card(None) is None)


# ---------------------------------------------------------------- F
def t_fake_gpu():
    """F. 虚拟显示适配器过滤"""
    for name in ("Microsoft Basic Display Adapter",
                 "Microsoft Remote Display Adapter",
                 "Todesk Virtual Display Adapter",
                 "GameViewer Virtual Display Adapter",
                 "OrayIddDriver Device",
                 "Parsec Virtual Display Adapter"):
        check("%s 是虚拟卡" % name, B.is_fake_gpu(name) is True)
    for name in ("AMD Radeon RX 7900 XTX", "NVIDIA GeForce RTX 4070 Ti"):
        check("%s 是真卡" % name, B.is_fake_gpu(name) is False)
    # 全是虚拟卡时不能选出显卡
    check("只有虚拟卡时不选", B.best_card([
        ("Microsoft Basic Display Adapter", "", 0),
        ("Todesk Virtual Display Adapter", "", 0)]) is None)


# ---------------------------------------------------------------- G
def t_label():
    """G. label 文案分支（给安装向导/日志看，不能误导）"""
    g = _gpu("nvidia", "RTX 4070 Ti")
    g.vram_mb, g.driver = 12282, 610
    check("N 卡 label 提 CUDA", "cu130" in g.label or "cu126" in g.label, g.label)

    g = _gpu("amd", "AMD Radeon RX 7900 XTX", "gfx1100", True)
    g.vram_mb = 24576
    check("AMD 支持卡 label 提 ROCm", "ROCm" in g.label, g.label)
    check("AMD 支持卡 label 标注独显", "独显" in g.label, g.label)
    check("AMD 支持卡 label 带架构", "gfx1100" in g.label, g.label)

    g = _gpu("amd", "AMD Radeon RX 6800 XT", "gfx1030", False)
    g.vram_mb = 16384
    # 2026-11-19 改：原断言要求 label 提「DirectML」，但 torch-directml 的
    # Windows 轮子只到 cp312，而便携 Python 是 3.13（PyPI 全量标签实测），
    # 写「用 DirectML 加速」等于承诺一个装不上的方案。改为断言「如实说明无 ROCm 支持」。
    check("AMD 不支持卡 label 说明无 ROCm 支持",
          "无 ROCm 支持" in g.label, g.label)
    check("AMD 不支持卡 label 不再承诺 DirectML",
          "DirectML" not in g.label, g.label)

    g = _gpu("amd", "AMD Radeon(TM) Graphics", "", False, True)
    check("AMD 未知型号 label 标注按 CPU 推理", "CPU" in g.label, g.label)
    check("AMD 未知型号 label 标注核显", "核显" in g.label, g.label)
    check("AMD 未知型号 label 不承诺 DirectML",
          "DirectML" not in g.label, g.label)

    g = _gpu("intel", "Intel UHD Graphics 770", igpu=True)
    check("Intel label 不承诺 DirectML（cp313 装不上）",
          "DirectML" not in g.label, g.label)

    check("无显卡 label 提 CPU", "CPU" in B.GpuInfo().label)


# ---------------------------------------------------------------- H
def t_registry():
    """H. 注册表枚举必须走标准库，不依赖可选的 wmi 包"""
    cards = B.reg_cards()
    check("reg_cards 返回列表", isinstance(cards, list), type(cards).__name__)
    for c in cards:
        check("reg_cards 元素是三元组",
              isinstance(c, tuple) and len(c) == 3, repr(c))
        name, pnp, vram = c
        check("显卡名是字符串", isinstance(name, str) and name != "", repr(name))
        check("显存是非负整数", isinstance(vram, int) and vram >= 0, repr(vram))
    # 真正的要求：源码里 reg_cards 不许 import wmi
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "app", "bootstrap.py"), encoding="utf-8").read()
    seg_start = src.find("def reg_cards")
    seg_end = src.find("\ndef ", seg_start + 10)
    seg = src[seg_start:seg_end if seg_end > 0 else len(src)]
    check("reg_cards 不依赖 wmi", "import wmi" not in seg)
    check("reg_cards 使用 winreg", "winreg" in seg)


def t_detect():
    """detect_gpu 可调用且字段齐全（真机环境，不校验具体值）"""
    g = B.detect_gpu()
    check("detect_gpu 返回 GpuInfo", isinstance(g, B.GpuInfo))
    for fld in ("vendor", "name", "arch", "rocm_ok", "is_igpu", "backend",
                "vram_mb", "torch_variant"):
        check("GpuInfo 有字段 %s" % fld, hasattr(g, fld))
    check("backend 是四种之一", g.backend in ("cuda", "rocm", "dml", "cpu"),
          g.backend)
    check("vendor 是四种之一",
          g.vendor in ("nvidia", "amd", "intel", "none"), g.vendor)
    # 有缓存：连续调用不应重复探测
    check("detect_gpu 有进程级缓存", B.detect_gpu() is g)


def main():
    print("=" * 62)
    t_arch_map()
    print("-" * 62)
    t_rocm_index()
    print("-" * 62)
    t_igpu()
    print("-" * 62)
    t_backend()
    print("-" * 62)
    t_best_card()
    print("-" * 62)
    t_fake_gpu()
    print("-" * 62)
    t_label()
    print("-" * 62)
    t_registry()
    print("-" * 62)
    t_detect()
    print("=" * 62)
    print("%d/%d 通过" % (_N[0] - len(FAILS), _N[0]))
    if FAILS:
        print("失败项：")
        for f in FAILS:
            print("  -", f)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
