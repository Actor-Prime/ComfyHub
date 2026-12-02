# -*- coding: utf-8 -*-
"""install_comfyui_requirements 镜像兜底回归用例（2026-12 客户安装失败）。

背景：客户机（8750H/780M/16G）步骤 3/4 装依赖失败，pip 报
`No matching distribution found for comfyui-workflow-templates-media-assets-02==0.1.36`。
根因是清华源整包 404（未同步该包），而旧兜底硬编码换清华 —— 恰好换到缺包源；
首源即清华时 alt == mirror 还会直接跳过重试；最终一律误报「网络中断」。

覆盖（打桩 bootstrap.pip_install，不碰网络）：
  1. 遍历顺序：所选源优先 → 其余镜像按 PYPI_MIRRORS 顺序，跳过已试、不重复
  2. 首源即清华（旧 bug 场景）仍会继续换源重试，不再 alt == mirror 短路
  3. 中途成功即停（不再浪费时间试后面的源）
  4. 全部失败 + 缺包特征（No matching distribution / from versions: none）
     → 提示「镜像未同步该依赖包（非网络问题）」
  5. 全部失败 + 网络类输出 → 保留原「网络中断或镜像不可用」文案
  6. 重试日志行文案与着色前提（⚠️ 前缀，供 ui_click_matrix G2 分类）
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


# ---------------- 打桩执行 ----------------
def run_case(first_mirror, fail_outputs, succeed_at=None):
    """跑一次 install_comfyui_requirements。

    fail_outputs: dict[url, 输出行列表] —— 该源失败时 pip 会打印的行
    succeed_at:   第几个源成功（0 基）；None = 全部失败
    返回 (结果, 依次尝试过的 url 列表, 日志行列表)
    """
    from app import bootstrap

    calls = []
    logs = []
    mirrors = list(bootstrap.PYPI_MIRRORS.values())

    def fake_pip(python_exe, pkgs, index_url, log=print, extra=None,
                 timeout=5400, prog=None):
        calls.append(index_url)
        idx = mirrors.index(index_url) if index_url in mirrors else -1
        if succeed_at is not None and idx == succeed_at:
            log("  Successfully installed fake-1.0")
            return True
        for line in fail_outputs.get(index_url, ["ERROR: boom"]):
            log("  " + line)
        log("❌ pip 退出码: 1")
        return False

    orig = bootstrap.pip_install
    bootstrap.pip_install = fake_pip
    try:
        ok = bootstrap.install_comfyui_requirements(
            "python.exe", os.path.dirname(__file__),
            log=logs.append, mirror=first_mirror)
    finally:
        bootstrap.pip_install = orig
    return ok, calls, logs


# ---------------- 1. 遍历顺序 ----------------
def test_order():
    from app import bootstrap
    M = bootstrap.PYPI_MIRRORS
    print("\n【1】失败后遍历全部镜像（所选源优先、跳过已试、不重复）")

    # 首源阿里云 → 依次试 清华/上交/官方
    ok, calls, _ = run_case(M["阿里云"], {})
    check("首源失败后试完剩余 3 个源",
          calls == [M["阿里云"], M["清华"], M["上交"], M["官方"]], str(calls))
    check("全部失败返回 False", ok is False)

    # 首源上交 → 只补 阿里云/清华/官方（上交不重复）
    ok, calls, _ = run_case(M["上交"], {})
    check("首源=上交时不重复试上交",
          calls == [M["上交"], M["阿里云"], M["清华"], M["官方"]], str(calls))


# ---------------- 2. 首源即清华（旧 bug 场景） ----------------
def test_first_is_tsinghua():
    from app import bootstrap
    M = bootstrap.PYPI_MIRRORS
    print("\n【2】首源即清华：旧代码 alt==mirror 跳过重试，新代码必须继续换源")

    # 清华缺包失败 → 应继续试阿里云，且阿里云成功
    ok, calls, logs = run_case(M["清华"], {
        M["清华"]: ["ERROR: No matching distribution found for "
                    "comfyui-workflow-templates-media-assets-02==0.1.36"],
    }, succeed_at=mirrors_index(M, "阿里云"))
    check("清华失败后继续试阿里云",
          calls[0] == M["清华"] and M["阿里云"] in calls, str(calls))
    check("阿里云成功 → 整体成功", ok is True, str(ok))
    check("有 ⚠️ 换源重试行",
          any(l.startswith("⚠️ 首次安装失败，自动换镜像重试") for l in logs),
          str([l for l in logs if l.startswith("⚠️")]))


def mirrors_index(M, name):
    return list(M.values()).index(M[name])


# ---------------- 3. 中途成功即停 ----------------
def test_stop_on_success():
    from app import bootstrap
    M = bootstrap.PYPI_MIRRORS
    print("\n【3】第 2 个源成功即停，不再试后面的源")

    ok, calls, logs = run_case(M["阿里云"], {}, succeed_at=mirrors_index(M, "清华"))
    check("只试了阿里云+清华两个源",
          calls == [M["阿里云"], M["清华"]], str(calls))
    check("成功返回 True", ok is True)
    check("成功后无 ❌ 失败提示",
          not any("❌ 依赖安装失败" in l for l in logs),
          str([l for l in logs if "❌" in l]))


# ---------------- 4. 缺包特征 → 镜像未同步文案 ----------------
def test_missing_package_message():
    from app import bootstrap
    M = bootstrap.PYPI_MIRRORS
    print("\n【4】全部失败且含缺包特征 → 提示「镜像未同步（非网络问题）」")

    miss = ["ERROR: Could not find a version that satisfies the requirement "
            "comfyui-workflow-templates-media-assets-02==0.1.36 "
            "(from versions: none)",
            "ERROR: No matching distribution found for "
            "comfyui-workflow-templates-media-assets-02==0.1.36"]
    ok, calls, logs = run_case(M["阿里云"],
                               {u: miss for u in M.values()})
    final = [l for l in logs if l.startswith("❌ 依赖安装失败")]
    check("返回 False", ok is False)
    check("4 个源都试过", len(calls) == 4, str(calls))
    check("提示镜像未同步且标注非网络问题",
          len(final) == 1 and "未同步" in final[0] and "非网络问题" in final[0],
          str(final))
    check("不再误报「网络中断」",
          not any("网络中断" in l for l in final), str(final))


# ---------------- 5. 网络类输出 → 原文案 ----------------
def test_network_message():
    from app import bootstrap
    M = bootstrap.PYPI_MIRRORS
    print("\n【5】全部失败且为网络类输出 → 保留「网络中断或镜像不可用」")

    net = ["urllib3.exceptions.ReadTimeoutError: Read timed out. "
           "(read timeout=60)"]
    ok, calls, logs = run_case(M["阿里云"], {u: net for u in M.values()})
    final = [l for l in logs if l.startswith("❌ 依赖安装失败")]
    check("返回 False", ok is False)
    check("提示网络中断或镜像不可用",
          len(final) == 1 and "网络中断或镜像不可用" in final[0], str(final))
    check("不含「未同步」",
          not any("未同步" in l for l in final), str(final))


# ---------------- 6. 重试日志行着色前提 ----------------
def test_retry_log_lines():
    from app import bootstrap
    M = bootstrap.PYPI_MIRRORS
    print("\n【6】重试日志行保持 ⚠️ 前缀（ui_click_matrix G2 着色依赖）")

    ok, calls, logs = run_case(M["阿里云"], {})
    warns = [l for l in logs if l.startswith("⚠️")]
    check("第 2 源行文案=首次安装失败，自动换镜像重试",
          len(warns) >= 1
          and warns[0].startswith("⚠️ 首次安装失败，自动换镜像重试"),
          str(warns))
    check("第 3/4 源行文案=仍失败，继续换镜像重试",
          len(warns) >= 3
          and warns[1].startswith("⚠️ 仍失败，继续换镜像重试")
          and warns[2].startswith("⚠️ 仍失败，继续换镜像重试"),
          str(warns))
    # _log_css 分类：⚠️ 行必须落警告色（与 ui_click_matrix G2.1 同口径）
    from app.ui import setup_wizard
    for w in warns:
        c, _b = setup_wizard._LogPage._log_css(w)
        check(f"着色=警告色: {w[:24]}", c == "#f0a04b", c)


if __name__ == "__main__":
    test_order()
    test_first_is_tsinghua()
    test_stop_on_success()
    test_missing_package_message()
    test_network_message()
    test_retry_log_lines()
    print(f"\n结果：{PASS} 通过，{FAIL} 失败")
    sys.exit(0 if FAIL == 0 else 1)
