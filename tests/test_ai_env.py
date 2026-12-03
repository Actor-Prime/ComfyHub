# -*- coding: utf-8 -*-
"""环境画像（app/ai_env.py）回归（2026-11-13）

为什么要它：AI 每次排查都得先 get_health，等于把 MAX_ROUNDS=8 里的 1/8
浪费在"拿基本信息"上。但画像写进 system prompt 有代价——system 是前缀缓存的
命门，塞动态值会让每次请求的缓存全废。所以这里的断言重点是**稳定性**，
不是"信息多"：
  A. 各采集函数：拿到就写、拿不到就空（绝不抛）
  B. profile_text：缓存命中、两次逐字相同
  C. 磁盘按 10GB 量化（125.7GB → 约剩 120GB），小波动不改前缀
  D. 崩溃摘要跳过纯分隔线，取真正的异常行
  E. 注入 system prompt 生效，空画像时不污染提示
"""
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import ai_env  # noqa: E402

PASS, FAIL = 0, 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  " + name)
    else:
        FAIL += 1
        print(" FAIL " + name + ("  ← " + str(detail) if detail else ""))


def main():
    tmp = tempfile.mkdtemp(prefix="ch_aienv_")
    real_py = os.path.join(os.environ.get("APPDATA", ""), "ComfyHub",
                           "tools", "python", "python.exe")
    real_comfy = r"F:/ComfyUI-aki-v3/ComfyUI"

    print("== A. 单项采集：拿到就写，拿不到就空 ==")
    import app.process as proc
    _orig_gpu = proc.detect_gpus
    try:
        proc.detect_gpus = lambda: [{"id": 0, "name": "Test GPU",
                                     "vram_mib": 24576}]
        g = ai_env._gpu_text()
        check("显卡型号+显存总量", "Test GPU" in g and "24GB" in g, g)
        proc.detect_gpus = lambda: []
        check("无 N 卡返回空串", ai_env._gpu_text() == "", ai_env._gpu_text())
        proc.detect_gpus = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
        check("探测抛异常也返回空串（不炸助手）", ai_env._gpu_text() == "", "")
    finally:
        proc.detect_gpus = _orig_gpu

    check("torch：解释器不存在 → 空串", ai_env._torch_text("Z:/nope/python.exe") == "")
    if os.path.isfile(real_py):
        t = ai_env._torch_text(real_py)
        check("torch：真实解释器能读出构建变体",
              ("torch " in t) and ("CUDA" in t or "CPU" in t), t)
    else:
        print("  -- 跳过：本机无便携解释器")

    check("ComfyUI 版本：空路径 → 空串", ai_env._comfy_version("") == "")
    if os.path.isfile(os.path.join(real_comfy, "comfyui_version.py")):
        c = ai_env._comfy_version(real_comfy)
        check("ComfyUI 版本：能读出", c.startswith("ComfyUI "), c)
    else:
        print("  -- 跳过：测试实例无 comfyui_version.py")

    print("== B. 磁盘：量化到 10GB，避免小波动改前缀 ==")
    import shutil
    _orig_du = shutil.disk_usage
    try:
        class _U:
            total = 500 * 1024 ** 3
            used = 374 * 1024 ** 3

        def fake_du(path):
            u = _U()
            u.free = int(125.7 * 1024 ** 3)     # 125.7GB 剩余
            return u
        shutil.disk_usage = fake_du
        d = ai_env._disk_text(r"F:/ComfyUI-Anything")
        check("125.7GB → 约剩 120GB（量化）", "约剩 120GB" in d, d)
        check("写成「F 盘」而不是「F:」", "F 盘" in d, d)
        check("不出现小数（小数会让前缀抖动）", "125.7" not in d, d)

        class _Low(_U):
            pass

        def low_du(path):
            u = _Low()
            u.free = int(8.3 * 1024 ** 3)
            return u
        shutil.disk_usage = low_du
        d2 = ai_env._disk_text(r"F:/ComfyUI-Anything")
        check("低于 20GB 明确告警", "告急" in d2, d2)
    finally:
        shutil.disk_usage = _orig_du
    check("空路径 → 空串", ai_env._disk_text("") == "")

    print("== C. 崩溃摘要：跳过分隔线，取异常行 ==")
    import app.paths as paths
    _orig_root = paths.data_root
    try:
        paths.data_root = lambda: tmp
        with open(os.path.join(tmp, "crash.log"), "w", encoding="utf-8") as f:
            f.write("==========================\n"
                    "Traceback (most recent call last):\n"
                    '  File "x.py", line 1\n'
                    "IndexError: list index out of range\n"
                    "--------------------------\n")
        c = ai_env._crash_text()
        check("取到真正的异常行", "IndexError" in c, c)
        check("没把分隔线当摘要", not set(c) <= set("=- "), c)

        old = time.time() - 30 * 86400
        os.utime(os.path.join(tmp, "crash.log"), (old, old))
        check("超过 7 天的崩溃不再提（防误导）", ai_env._crash_text() == "",
              ai_env._crash_text())
    finally:
        paths.data_root = _orig_root

    print("== D. profile_text：缓存命中 + 逐字相同 ==")
    ai_env.clear_cache()
    calls = {"n": 0}
    _orig = proc.detect_gpus
    try:
        def counting():
            calls["n"] += 1
            return [{"id": 0, "name": "Cache GPU", "vram_mib": 12288}]
        proc.detect_gpus = counting
        inst = {"name": "T", "comfyui_path": tmp, "python_path": ""}
        t1 = ai_env.profile_text({}, inst)
        t2 = ai_env.profile_text({}, inst)
        check("首次采集后有内容", "【本机环境】" in t1, t1)
        check("两次调用逐字相同（前缀稳定）", t1 == t2, "")
        check("缓存命中，不重复探测硬件", calls["n"] == 1, calls["n"])
        ai_env.clear_cache()
        ai_env.profile_text({}, inst)
        check("clear_cache 后会重采", calls["n"] == 2, calls["n"])
    finally:
        proc.detect_gpus = _orig

    check("实例全空也不抛异常（返回空串或省略项）",
          isinstance(ai_env.profile_text({}, {}), str), "")

    print("== E. 注入 system prompt ==")
    from app import ai_agent
    _orig_pf = ai_env.profile_text
    try:
        ai_env.profile_text = lambda cfg, inst: "【本机环境】\\n测试画像行\\n"

        class Ctx:
            inst = {"name": "X", "port": 8188, "comfyui_path": "F:/x"}
            cfg = {"settings": {}}

        sp = ai_agent._system_prompt(Ctx(), "", "")
        check("画像被拼进 system", "测试画像行" in sp, sp[-200:])
        check("画像在写入前，注意事项紧随其后",
              sp.index("测试画像行") < sp.index("注意事项"), "")

        ai_env.profile_text = lambda cfg, inst: ""
        sp2 = ai_agent._system_prompt(Ctx(), "", "")
        check("画像为空时不出现「【本机环境】」段", "【本机环境】" not in sp2, "")
        check("画像为空也不影响基本提示", "ComfyUI 管理助手" in sp2, "")
    finally:
        ai_env.profile_text = _orig_pf

    print("\nPASS %d / FAIL %d" % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
