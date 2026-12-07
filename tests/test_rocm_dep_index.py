# -*- coding: utf-8 -*-
"""ROCm 依赖索引 + 修复窗口出口 回归测试（2026-12-07）

客户 780M 第三次现场（带回了日志包），真凶不是网络也不是没有 cp313 轮子：

    ROCm 轮子：torch-2.10.0+rocm7.14.0a20260611-cp313-cp313-win_amd64.whl + ...
    复用本地 wheel：torch-2.10.0+rocm7.14.0a20260611-cp313-cp313-win_amd64.whl
    ERROR: Could not find a version that satisfies the requirement rocm==7.14.0a20260611
           (from torch) (from versions: 0.1.0)
    ERROR: No matching distribution found for rocm==7.14.0a20260611

torch 的 ROCm 版依赖 AMD 的 `rocm` 运行时包，而本地 wheel 安装时用的是
PyPI 镜像 —— 镜像里恰好有个同名无关包 `rocm 0.1.0`，于是整条 ROCm 安装判失败、
回退 CPU。客户看到的就是「一直装 CPU 版，点重试也没用」，而 638MB 的 wheel
其实早就下好了。

同时修掉客户原话里的另外两个问题：「没有完成按钮」「没有重试按钮」。

覆盖：
  1. ROCm 本地 wheel 安装必须带 --extra-index-url <AMD 源>
  2. 非 ROCm（CUDA / CPU）不带，别把 AMD 源塞进正常安装
  3. fallback_reason 对 rocm 依赖失败给准确文案（不能笼统说"源里没轮子"）
  4. 修复窗口：降级态显示「已装 CPU 版」+ 露出「再试一次」「导出日志」
  5. 修复窗口：真装上了按钮写「完成」，不显示重试
  6. 修复窗口：失败态也露出重试

跑法：QT_QPA_PLATFORM=offscreen .venv_build/Scripts/python.exe tests/test_rocm_dep_index.py
"""
import os
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PASS = FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS  {name}")
    else:
        FAIL += 1
        print(f"FAIL  {name}  {extra}")


def _fake_proc(rc=1, out="", err=""):
    return types.SimpleNamespace(returncode=rc, stdout=out, stderr=err)


def main():
    from app import bootstrap as bs

    # ---------------- 1/2. 本地 wheel 安装的索引参数 ----------------
    wdir = tempfile.mkdtemp(prefix="ch_rocm_wheels_")
    T = "torch-2.10.0+rocm7.14.0a20260611-cp313-cp313-win_amd64.whl"
    V = "torchvision-0.25.0+rocm7.14.0a20260611-cp313-cp313-win_amd64.whl"
    for n in (T, V):
        open(os.path.join(wdir, n), "wb").close()

    calls = []
    orig = {k: getattr(bs, k) for k in
            ("pip_install", "run", "_free_gb", "_py_tag_of",
             "_rocm_wheels_from_index", "_torch_post_check",
             "download_multi", "_uninstall_old" if hasattr(bs, "_uninstall_old") else "run")}
    try:
        bs._free_gb = lambda p: 999.0
        bs._py_tag_of = lambda p: "cp313"
        bs.run = lambda *a, **k: _fake_proc(1, "", "No module named 'torch'")
        bs._torch_post_check = lambda *a, **k: True
        bs._rocm_wheels_from_index = lambda idx, tag, log=None, wdir=None: [
            (T, "", ""), (V, "", "")]
        bs.pip_install = lambda py, pkgs, index_url, **kw: (
            calls.append({"pkgs": pkgs, "index": index_url,
                          "extra": kw.get("extra") or []}), True)[1]

        # 强制走 nightly 兜底分支（见文件头说明）
        _had = "gfx1100" in bs._AMD_DEVICE_ARCHS
        bs._AMD_DEVICE_ARCHS.discard("gfx1100")
        try:
            ok = bs.install_torch("C:/fake/python.exe", "rocm-gfx1100",
                                  log=lambda *a: None, wheels_dir=wdir)
        finally:
            if _had:
                bs._AMD_DEVICE_ARCHS.add("gfx1100")
        check("ROCm 本地 wheel 安装成功返回", ok is True, str(ok))
        check("只装了一次 pip", len(calls) == 1, str(len(calls)))
        if calls:
            c = calls[0]
            check("装的是本地 wheel 文件",
                  all(str(p).endswith(".whl") for p in c["pkgs"]), str(c["pkgs"])[:120])
            check("主索引仍是 PyPI 镜像（filelock 等依赖在那儿）",
                  "aliyun" in c["index"] or "pypi" in c["index"].lower(), c["index"])
            check("额外索引加了 AMD 源",
                  "--extra-index-url" in c["extra"], str(c["extra"]))
            check("额外索引指向 rocm.nightlies",
                  any("rocm.nightlies.amd.com" in str(x) for x in c["extra"]),
                  str(c["extra"]))

        # 非 ROCm 不该带 AMD 源
        calls.clear()
        bs._rocm_wheels_from_index = orig["_rocm_wheels_from_index"]
        cu = ["torch-2.15.0+cu130-cp313-cp313-win_amd64.whl",
              "torchvision-0.29.2+cu130-cp313-cp313-win_amd64.whl",
              "torchaudio-2.15.0+cu130-cp313-cp313-win_amd64.whl"]
        for n in cu:                      # 放本地，免得真去下载
            open(os.path.join(wdir, n), "wb").close()
        bs._pip_report_wheels = lambda *a, **k: [(n, "", "") for n in cu]
        bs.install_torch("C:/fake/python.exe", "cu130",
                         log=lambda *a: None, wheels_dir=wdir)
        check("CUDA 安装不塞 AMD 源",
              calls and not any("rocm.nightlies" in str(x) for x in calls[0]["extra"]),
              str(calls[0]["extra"]) if calls else "no call")
    finally:
        for k, v in orig.items():
            try:
                setattr(bs, k, v)
            except Exception:                # noqa: BLE001
                pass
        bs.__dict__.pop("_pip_report_wheels", None) if hasattr(
            bs, "_pip_report_wheels") else None

    # ---------------- 3. 失败原因文案 ----------------
    why = bs.fallback_reason([
        "ERROR: Could not find a version that satisfies the requirement "
        "rocm==7.14.0a20260611 (from torch) (from versions: 0.1.0)",
        "ERROR: No matching distribution found for rocm==7.14.0a20260611",
    ])
    check("rocm 依赖失败给出专门原因", "rocm" in why.lower() or "ROCm" in why, why)
    check("不再笼统说「源里没有轮子」", "轮子" not in why, why)
    why2 = bs.fallback_reason(["ERROR: No matching distribution found for torch"])
    check("普通 torch 无匹配仍走原文案", "轮子" in why2, why2)

    # ---------------- 4/5/6. 修复窗口出口 ----------------
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from app.ui.pages.env_page import FixDialog

    # 降级：装回 CPU 版
    d1 = FixDialog("正在修复：PyTorch 加速")
    d1.finish(True, "torch cpu · ROCm 运行时包（rocm）没装上")
    check("降级态标题点明「已装 CPU 版」", "CPU 版" in d1.lb_head.text(),
          d1.lb_head.text())
    check("降级态不再写「✅ 完成」", "✅ 完成" not in d1.lb_head.text(),
          d1.lb_head.text())
    check("降级态露出「再试一次」", not d1.b_retry.isHidden())
    check("降级态露出「导出日志」", not d1.b_logs.isHidden())
    check("降级态关闭按钮写「关闭」（不是「完成」）",
          d1.b_close.text() == "关闭", d1.b_close.text())

    # 真装上了
    d2 = FixDialog("正在修复：PyTorch 加速")
    d2.finish(True, "torch rocm-gfx1100")
    check("成功态标题是「完成」", "完成" in d2.lb_head.text(), d2.lb_head.text())
    check("成功态按钮写「完成」", d2.b_close.text() == "完成", d2.b_close.text())
    check("成功态不显示重试", d2.b_retry.isHidden())
    check("成功态不显示导出日志", d2.b_logs.isHidden())

    # 失败
    d3 = FixDialog("正在修复：GIT")
    d3.finish(False, "下载失败")
    check("失败态露出「再试一次」", not d3.b_retry.isHidden())
    check("失败态露出「导出日志」", not d3.b_logs.isHidden())
    check("失败态标题是「失败」", "失败" in d3.lb_head.text(), d3.lb_head.text())

    # 重试后按钮要收起
    d3.reset_running()
    check("重试开始后收起「再试一次」", d3.b_retry.isHidden())
    check("重试开始后收起「导出日志」", d3.b_logs.isHidden())

    print(f"\n结果：{PASS} 通过，{FAIL} 失败")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
