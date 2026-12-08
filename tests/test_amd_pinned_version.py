"""AMD 多架构包「钉已验证版本」的回归测试（2026-12-08）

背景：客户 cjj 在 780M 上手动装通的是 torch 2.13.0+rocm10.0.0，
这是唯一被真机验证过完整链路（ComfyUI 启动 / device native / DynamicVRAM）的组合。
0.8.57 让 pip 取最新会拿到 2.15.0，本机没有 AMD 卡，那条路只验到 import。
所以 780M 改成优先钉 2.13.0+rocm10.0.0，源里下架时退回最新版。

覆盖点：
  1. 包名拼装（钉 / 不钉）
  2. 「版本不存在」与「网络中断」的区分
  3. 退回最新版前清残留 wheel（防两版本混装）
  4. _install_torch_multiarch 两段式 + 退回分支（mock pip_install，不联网）
  5. 780M 钉版本、其他架构不钉
"""
import io
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import bootstrap as bs

OK = []
BAD = []


def check(name, cond, detail=""):
    if cond:
        OK.append(name)
        print("PASS  " + name)
    else:
        BAD.append(name)
        print("FAIL  %s%s" % (name, ("  << " + str(detail)[:200]) if detail else ""))


# ---------------------------------------------------------------- 1. 包名拼装
def t_pkg_names():
    combo = bs._AMD_VERIFIED_COMBO["gfx1103"]
    pin = bs._multiarch_pkgs("gfx1103", combo)
    check("钉版本 torch 带 device extra + 精确版本",
          pin[0] == "torch[device-gfx1103]==2.13.0+rocm10.0.0", pin[0])
    check("钉版本 torchvision 同版本",
          pin[1] == "torchvision[device-gfx1103]==0.28.0+rocm10.0.0", pin[1])
    check("钉版本 torchaudio 不带 device extra",
          pin[2] == "torchaudio==2.11.0.2+rocm10.0.0", pin[2])

    latest = bs._multiarch_pkgs("gfx1103", None)
    check("不钉版本时无 ==", not any("==" in x for x in latest), latest)
    check("不钉版本仍带 device extra",
          latest[0] == "torch[device-gfx1103]", latest[0])

    other = bs._multiarch_pkgs("gfx1100", bs._AMD_VERIFIED_COMBO.get("gfx1100"))
    check("gfx1100 没有已验证组合 → 走最新版",
          other[0] == "torch[device-gfx1100]", other)


# ---------------------------------------------------------------- 2. 失败分类
def t_ver_gone():
    check("No matching distribution → 版本不存在",
          bs._ver_gone("ERROR: No matching distribution found for torch==2.13.0"))
    check("Could not find a version → 版本不存在",
          bs._ver_gone("ERROR: Could not find a version that satisfies the requirement"))
    check("from versions: none → 版本不存在",
          bs._ver_gone("(from versions: none)"))
    check("网络中断不算版本不存在",
          not bs._ver_gone("ERROR: Could not install packages due to an OSError: "
                           "[WinError 10054] 远程主机强迫关闭了一个现有的连接"))
    check("空输出不算版本不存在", not bs._ver_gone(""))


# ---------------------------------------------------------------- 3. 清残留
def t_purge():
    d = tempfile.mkdtemp(prefix="chwheel_")
    try:
        files = [
            "torch-2.13.0+rocm10.0.0-cp313-cp313-win_amd64.whl",
            "torch-2.15.0+rocm10.2.0-cp313-cp313-win_amd64.whl",
            "torchvision-0.28.0+rocm10.0.0-cp313-cp313-win_amd64.whl",
            "torchaudio-2.11.0.2+rocm10.0.0-cp313-cp313-win_amd64.whl",
            "filelock-3.16.0-py3-none-any.whl",
            "numpy-2.3.4-cp313-cp313-win_amd64.whl",
        ]
        for f in files:
            io.open(os.path.join(d, f), "w").close()
        n = bs._wheels_purge_combo(d, bs._AMD_VERIFIED_COMBO["gfx1103"])
        left = sorted(os.listdir(d))
        check("清掉 3 个钉版本 wheel", n == 3, "删了 %d 个：%s" % (n, left))
        check("2.15.0 的 torch 不被误删",
              any("2.15.0" in x for x in left), left)
        check("通用依赖 wheel 不被误删",
              any(x.startswith("filelock") for x in left)
              and any(x.startswith("numpy") for x in left), left)
        check("清空目录不报错", bs._wheels_purge_combo("", ("1.0+x",)) == 0)
        check("不存在的目录不报错",
              bs._wheels_purge_combo(os.path.join(d, "nope"), ("1.0+x",)) == 0)
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ------------------------------------------------- 4. 两段式与退回（mock 掉 pip）
class _Rec:
    def __init__(self):
        self.calls = []       # (pkgs, subcmd, extra)
        self.uninstalled = 0


def _patch(monkeypatch_results):
    """把 pip_install / run / _torch_post_check 换成假的

    monkeypatch_results: 按调用顺序返回 bool 的列表（超出则重复最后一个）
    """
    rec = _Rec()
    orig = (bs.pip_install, bs.run, bs._torch_post_check)
    seq = list(monkeypatch_results)

    def fake_pip(python_exe, pkgs, index_url, log=print, extra=None,
                 timeout=5400, prog=None, subcmd="install"):
        rec.calls.append((list(pkgs), subcmd, list(extra or [])))
        # 模拟 pip 的失败输出，供 _ver_gone 判定
        blob = "\n".join(monkeypatch_results_blob)
        for line in blob.splitlines():
            log(line)
        v = seq.pop(0) if len(seq) > 1 else (seq[0] if seq else True)
        return v

    def fake_run(cmd, **kw):
        if "uninstall" in cmd:
            rec.uninstalled += 1

        class R:
            returncode = 0
            stdout = ""
            stderr = ""
        return R()

    monkeypatch_results_blob = []
    bs.pip_install = fake_pip
    bs.run = fake_run
    bs._torch_post_check = lambda *a, **k: True
    return rec, orig, monkeypatch_results_blob


def _restore(orig):
    bs.pip_install, bs.run, bs._torch_post_check = orig


def t_install_pinned():
    d = tempfile.mkdtemp(prefix="chinst_")
    try:
        rec, orig, blob = _patch([True, True])
        try:
            ok = bs._install_torch_multiarch("C:/fake/python.exe", "gfx1103",
                                             "rocm-gfx1103", log=lambda *a: None,
                                             wheels_dir=d)
        finally:
            _restore(orig)
        check("钉版本安装成功", ok is True)
        check("第一段是 pip download",
              rec.calls and rec.calls[0][1] == "download", rec.calls[:1])
        check("download 阶段钉了 2.13.0+rocm10.0.0",
              rec.calls and "==2.13.0+rocm10.0.0" in rec.calls[0][0][0],
              rec.calls[:1])
        check("download 落到指定目录",
              rec.calls and "-d" in rec.calls[0][2], rec.calls[:1])
        check("第二段是 install（不是 download）",
              len(rec.calls) > 1 and rec.calls[1][1] == "install", rec.calls)
        check("第二段用 --no-index 走本地 wheel",
              len(rec.calls) > 1 and "--no-index" in rec.calls[1][2], rec.calls)
        check("卸载发生在下载成功之后", rec.uninstalled == 1, rec.uninstalled)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def t_install_version_gone():
    """钉版本在源里没了 → 退回最新版，且不卸载旧 torch"""
    d = tempfile.mkdtemp(prefix="chgone_")
    try:
        rec, orig, blob = _patch([False, True, True])
        blob.append("ERROR: No matching distribution found for "
                    "torch==2.13.0+rocm10.0.0")
        try:
            ok = bs._install_torch_multiarch("C:/fake/python.exe", "gfx1103",
                                             "rocm-gfx1103", log=lambda *a: None,
                                             wheels_dir=d)
        finally:
            _restore(orig)
        check("版本不存在时退回最新版并最终成功", ok is True)
        check("第一次下载钉版本", "==" in rec.calls[0][0][0], rec.calls[0][0])
        check("第二次下载改成不钉版本",
              len(rec.calls) > 1 and "==" not in rec.calls[1][0][0],
              rec.calls[1][0] if len(rec.calls) > 1 else "")
        check("退回时卸载了 1 次（在真正安装前）", rec.uninstalled == 1,
              rec.uninstalled)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def t_install_network_fail():
    """网络中断 → 直接失败，不白跑第二轮，也不卸载旧 torch"""
    d = tempfile.mkdtemp(prefix="chnet_")
    try:
        rec, orig, blob = _patch([False])
        blob.append("ERROR: Could not install packages due to an OSError: "
                    "[WinError 10054] 远程主机强迫关闭了一个现有的连接")
        try:
            ok = bs._install_torch_multiarch("C:/fake/python.exe", "gfx1103",
                                             "rocm-gfx1103", log=lambda *a: None,
                                             wheels_dir=d)
        finally:
            _restore(orig)
        check("网络中断 → 安装判失败", ok is False)
        check("网络中断只下载一次（不退回最新版重下）",
              len(rec.calls) == 1, rec.calls)
        check("网络中断不卸载旧 torch", rec.uninstalled == 0, rec.uninstalled)
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------- 5. 变体选择接线
def t_variant_wiring():
    class G:
        vendor = "amd"
        name = "AMD Radeon 780M Graphics"
        arch = "gfx1103"
        rocm_ok = False
        label = "AMD Radeon 780M Graphics"

    v, plan = bs.pick_torch_variant(G())
    check("780M 选 rocm-gfx1103", v == "rocm-gfx1103", v)
    check("780M 走多架构源", plan.get("multiarch") is True, plan)
    check("780M 不需要 HSA 伪装", not plan.get("hsa"), plan.get("hsa"))
    check("780M 有已验证组合", "gfx1103" in bs._AMD_VERIFIED_COMBO)


def main():
    print("== 1. 包名拼装 ==")
    t_pkg_names()
    print("\n== 2. 失败分类 ==")
    t_ver_gone()
    print("\n== 3. 清残留 ==")
    t_purge()
    print("\n== 4. 两段式安装 ==")
    t_install_pinned()
    t_install_version_gone()
    t_install_network_fail()
    print("\n== 5. 变体选择 ==")
    t_variant_wiring()
    print("\n结果：%d 通过 / %d 失败" % (len(OK), len(BAD)))
    if BAD:
        print("失败项：" + ", ".join(BAD))
    return 1 if BAD else 0


if __name__ == "__main__":
    sys.exit(main())
