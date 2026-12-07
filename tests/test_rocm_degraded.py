# -*- coding: utf-8 -*-
"""AMD 加速失败后「降级可继续」回归测试（2026-12-07）

客户现场（Radeon 780M / gfx1103，第二次报障）：
  装 ROCm 失败 → 回退 CPU 版 → 复验说「未通过，点重试可装加速版」→ 再点 →
  再失败……界面把唯一出路写成「重试」，而重试在他那条网络上永远走不通，
  于是「还是卡在这一步没办法完成安装」。

修法：把「ROCm 试过且失败」记一笔（24 小时有效），检测时改判 cpu_failed，
界面给「继续（先用 CPU）」作主按钮、「再试一次」作次要 —— 客户的目的是把
环境装上，不是必须把 GPU 点亮。

覆盖：
  1. 失败记录的写入 / 读取 / 清除 / 过期
  2. detect_torch_step：有失败记录 → cpu_failed；无记录 → cpu（照旧劝重试）
  3. 向导 degraded 决策：主按钮是「继续（先用 CPU）」且为默认
  4. 复验收到 cpu_failed 时不判「未通过」、不锁死在重试

跑法：QT_QPA_PLATFORM=offscreen .venv_build/Scripts/python.exe tests/test_rocm_degraded.py
"""
import json
import os
import sys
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


def main():
    from app import bootstrap as bs

    # ---------------- 1. 失败记录 ----------------
    bs.clear_rocm_failure()
    check("初始没有失败记录", bs.rocm_recent_failure() == {})
    bs.record_rocm_failure("源里没有适配当前 Python 的轮子", "gfx1100")
    d = bs.rocm_recent_failure()
    check("失败原因已写入", d.get("reason") == "源里没有适配当前 Python 的轮子", str(d))
    check("架构已写入", d.get("arch") == "gfx1100", str(d))
    check("记录文件落在数据目录", os.path.isfile(bs.rocm_failure_path()),
          bs.rocm_failure_path())

    # 过期（25 小时前）→ 不该再算「最近失败」
    p = bs.rocm_failure_path()
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"at": "2020-01-01T00:00:00", "reason": "old", "arch": "gfx1100"}, f)
    check("过期记录不算最近失败", bs.rocm_recent_failure() == {})
    check("过期记录可调 TTL 读到", bool(bs.rocm_recent_failure(hours=24 * 365 * 10)))

    bs.clear_rocm_failure()
    check("清除后读不到", bs.rocm_recent_failure() == {})
    check("清除不存在的文件不抛异常", (bs.clear_rocm_failure() or True))

    # ---------------- 2. 本地 wheel 兜底（索引连不上时的唯一出路）----------------
    import tempfile
    wdir = tempfile.mkdtemp(prefix="ch_wheels_")
    _T = "torch-2.10.0+rocm7.14.0a20260611-cp313-cp313-win_amd64.whl"
    _V = "torchvision-0.25.0+rocm7.14.0a20260611-cp313-cp313-win_amd64.whl"

    check("空目录 → 没有本地 ROCm 轮子",
          bs._local_rocm_wheels(wdir, "cp313", log=lambda *a: None) is None)

    for n in (_T, _V, "torch-2.15.0+cpu-cp313-cp313-win_amd64.whl",
              "torch-2.10.0+rocm7.14.0a20260611-cp312-cp312-win_amd64.whl"):
        open(os.path.join(wdir, n), "wb").close()
    got = bs._local_rocm_wheels(wdir, "cp313", log=lambda *a: None)
    check("扫出本地 torch+torchvision", got and len(got) == 2, str(got))
    check("选中的是 cp313 的 ROCm 轮子", got and got[0][0] == _T, str(got))
    check("不会误选 CPU 版", got and "cpu" not in got[0][0], str(got))
    check("不会误选别的 Python 版本", got and "cp312" not in str(got), str(got))
    check("本地轮子的 url 为空（走本地安装）", got and got[0][1] == "", str(got))

    got2 = bs._local_rocm_wheels(wdir, "cp311", log=lambda *a: None)
    check("Python 版本对不上时不下手", got2 is None, str(got2))

    # ---------------- 3. detect_torch_step ----------------
    gpu = bs.GpuInfo(vendor="amd", name="AMD Radeon 780M Graphics",
                     arch="gfx1103", rocm_ok=False, is_igpu=True)
    _orig_gpu = bs.detect_gpu
    _orig_run = bs.run
    bs.detect_gpu = lambda: gpu
    bs.run = lambda *a, **k: types.SimpleNamespace(
        returncode=0, stdout="2.10.0+cpu\ncpu\n\n", stderr="")
    try:
        bs.clear_rocm_failure()
        st, info, _ = bs.detect_torch_step("C:/fake/python.exe")
        check("无失败记录时仍是 cpu 状态（照旧劝重试）", st == "cpu", st)
        check("无记录时文案提「重试」", "重试" in info, info)

        bs.record_rocm_failure("源里没有适配当前 Python 的轮子", "gfx1100")
        st2, info2, _ = bs.detect_torch_step("C:/fake/python.exe")
        check("有失败记录时改判 cpu_failed", st2 == "cpu_failed", st2)
        check("文案带上次失败原因", "源里没有适配当前 Python 的轮子" in info2, info2)
        check("文案给出「继续（先用 CPU）」出路", "继续" in info2, info2)

        # 真装上 ROCm 后不该再劝（hip 非空 → ok）
        bs.run = lambda *a, **k: types.SimpleNamespace(
            returncode=0, stdout="2.10.0+rocm7.14\n\n7.14.0\n", stderr="")
        st3, info3, _ = bs.detect_torch_step("C:/fake/python.exe")
        check("ROCm 装成后判 ok", st3 == "ok", st3)
        check("ROCm 文案提 HIP", "HIP" in info3, info3)
    finally:
        bs.detect_gpu = _orig_gpu
        bs.run = _orig_run
        bs.clear_rocm_failure()

    # ---------------- 3. 向导 degraded 决策 ----------------
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from app.ui.setup_wizard import _LogPage

    lp = _LogPage()
    lp.state = {"total": 4}
    lp.cur = 3
    lp._show_decision("degraded", "已装 CPU 版 torch —— AMD 加速上次没装上")
    check("degraded：主按钮是「再试一次」",
          lp.b_act.text() == "🔄 再试一次", lp.b_act.text())
    check("degraded：次按钮是「继续（先用 CPU）」",
          "继续" in lp.b_skip.text() and "CPU" in lp.b_skip.text(), lp.b_skip.text())
    check("degraded：「继续」是默认按钮（回车走它）", lp.b_skip.isDefault(), "")
    check("degraded：两个按钮都可用",
          lp.b_act.isEnabled() and lp.b_skip.isEnabled())
    check("degraded：导出日志按钮被提级（客户能一键导出）",
          not lp.b_logs.isFlat(), "仍是灰链接")

    # 对比：retry 仍是「重试 + 跳过此步」
    lp._show_decision("retry", "x")
    check("retry：主按钮仍是「重试」", lp.b_act.text() == "🔄 重试", lp.b_act.text())
    check("retry：次按钮是「跳过此步」", "跳过此步" in lp.b_skip.text(), lp.b_skip.text())

    # ---------------- 4. 复验收到 cpu_failed ----------------
    lp2 = _LogPage()
    lp2.state = {"total": 4}
    lp2.cur = 3
    lp2._on_verify_done(True, ("cpu_failed", "已装 CPU 版 —— 加速上次没装上", {}), "")
    txt = lp2.lb_state.text()
    check("复验不再写「复验未通过」", "复验未通过" not in txt, txt)
    check("复验文案点明 CPU 模式", "CPU" in txt, txt)
    check("复验后主按钮变成「再试一次」", lp2.b_act.text() == "🔄 再试一次",
          lp2.b_act.text())
    check("复验后「继续（先用 CPU）」可用", lp2.b_skip.isEnabled())

    # 普通 cpu 状态仍走「未通过 + 重试」（不能把 N 卡的劝更新也吞掉）
    lp3 = _LogPage()
    lp3.state = {"total": 4}
    lp3.cur = 3
    lp3._on_verify_done(True, ("cpu", "已装 CPU 版 —— 点重试可装加速版", {}), "")
    check("普通 cpu 状态仍是「复验未通过」", "复验未通过" in lp3.lb_state.text(),
          lp3.lb_state.text())

    print(f"\n结果：{PASS} 通过，{FAIL} 失败")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
