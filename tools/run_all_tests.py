# -*- coding: utf-8 -*-
r"""v0.8.49 全量回归驱动（tests/test_*.py 逐个直跑，非 pytest）

用法（在仓库根）：
  .venv_build\Scripts\python.exe tools\run_all_tests.py [--timeout 300] [--only 前缀]

每个测试用例分配独立 APPDATA（放在 %APPDATA%\Roaming 下，满足 test_feedback 1b 的前提），
互不污染，也不碰用户真实配置。输出：.artifacts/regress_<tag>.log + .artifacts/regress_logs_<tag>/<test>.log（本地工作目录，不入库）
"""
import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
PY = ROOT / ".venv_build" / "Scripts" / "python.exe"
ART = ROOT / ".artifacts"
LOGDIR = None   # 在 main 里按 tag 定（并行两轮不互相覆盖日志）
SANDBOX = pathlib.Path(os.environ.get("APPDATA", str(pathlib.Path.home() / "AppData/Roaming"))) / "_ch_regress"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--only", default="")
    ap.add_argument("--tag", default=time.strftime("%Y%m%d_%H%M%S"))
    args = ap.parse_args()

    if not PY.exists():
        print(f"缺少解释器：{PY}")
        return 2

    tests = sorted(p for p in (ROOT / "tests").glob("test_*.py"))
    if args.only:
        tests = [p for p in tests if p.stem.startswith(args.only)]

    global LOGDIR
    LOGDIR = ART / f"regress_logs_{args.tag}"
    LOGDIR.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(SANDBOX, ignore_errors=True)
    SANDBOX.mkdir(parents=True, exist_ok=True)

    summary_log = ART / f"regress_{args.tag}.log"
    rows = []
    t0 = time.time()

    with open(summary_log, "w", encoding="utf-8") as fh:
        fh.write(f"# 全量回归 {args.tag}  共 {len(tests)} 个测试文件\n")
        fh.flush()
        for i, path in enumerate(tests, 1):
            name = path.stem
            sandbox = SANDBOX / name
            (sandbox / "Roaming").mkdir(parents=True, exist_ok=True)
            (sandbox / "Local").mkdir(parents=True, exist_ok=True)
            (sandbox / "Temp").mkdir(parents=True, exist_ok=True)

            env = os.environ.copy()
            env.update({
                "APPDATA": str(sandbox / "Roaming"),
                "LOCALAPPDATA": str(sandbox / "Local"),
                "TEMP": str(sandbox / "Temp"),
                "TMP": str(sandbox / "Temp"),
                "QT_QPA_PLATFORM": "offscreen",
                "PYTHONIOENCODING": "utf-8",
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONUTF8": "1",
            })
            env.pop("COMFYHUB_FEEDBACK_ENDPOINT", None)

            out_path = LOGDIR / f"{name}.log"
            started = time.time()
            try:
                with open(out_path, "w", encoding="utf-8", errors="replace") as of:
                    proc = subprocess.run(
                        [str(PY), "-X", "faulthandler", str(path)],
                        cwd=str(ROOT), env=env, stdout=of, stderr=subprocess.STDOUT,
                        timeout=args.timeout,
                    )
                rc, state = proc.returncode, "ok"
            except subprocess.TimeoutExpired:
                rc, state = -9, f"timeout>{args.timeout}s"
            except Exception as e:  # noqa: BLE001
                rc, state = -1, f"launch-error:{e}"

            dur = time.time() - started
            text = out_path.read_text(encoding="utf-8", errors="replace") if out_path.exists() else ""
            tail = "\n".join(text.strip().splitlines()[-8:])
            ok = rc == 0
            rows.append((name, ok, rc, dur, state, tail))
            line = f"[{i:3d}/{len(tests)}] {'PASS' if ok else 'FAIL'} {name:<36s} rc={rc:<4d} {dur:6.1f}s {state}"
            print(line, flush=True)
            fh.write(line + "\n")
            if not ok:
                fh.write("      " + tail.replace("\n", "\n      ") + "\n")
                print("      " + tail.replace("\n", "\n      "), flush=True)
            fh.flush()

        passed = sum(1 for r in rows if r[1])
        total = len(rows)
        elapsed = time.time() - t0
        fh.write(f"\n# 合计：{passed}/{total} 通过，{total - passed} 失败，用时 {elapsed / 60:.1f} 分钟\n")
        failed = [r for r in rows if not r[1]]
        if failed:
            fh.write("# 失败清单：\n")
            for name, _, rc, dur, state, tail in failed:
                fh.write(f"#   {name}  rc={rc}  {state}\n")
    print(f"\n合计 {passed}/{total} 通过，失败 {total - passed}，用时 {elapsed / 60:.1f} 分钟")
    print(f"汇总日志：{summary_log}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
