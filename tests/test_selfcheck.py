# -*- coding: utf-8 -*-
"""安装完整性自检 + 更新校验值来源（2026-12-06）

背景：以前把 `*.sha256.txt` / `SHA256SUMS.txt` 当 Release 附件发出去，让客户
自己 `certutil` 比对。现改为软件内自检（`app/selfcheck.py`），附件取消，
更新链路的校验值改从 Release **说明正文**取。

覆盖：
1. selfcheck.check_layout：齐全 / 缺文件 / 空文件 / 内嵌解释器识别
2. selfcheck.report：开发态 skipped 且不崩（源码运行时不该判死）
3. selfcheck.check_signature：路径不存在 → 明确失败且有原因
4. selfcheck.file_sha256：算得对、路径不存在返回空
5. updater.parse_notes_sha：正文里 `SHA256: <hash>  <文件名>` 能解析，
   表格行（`| <hash> | file.zip |`）也能解析，无 hash 返回空
6. updater.check：**没有 SHA256SUMS.txt 附件**时，改从 notes 取
   （打桩 fetch_latest/fetch_sha256sums，不联网）

用法：.venv_build/Scripts/python.exe tests/test_selfcheck.py
"""
import hashlib
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL'}  {name}"
          + (f"  [{detail}]" if detail and not cond else ""))


from app import selfcheck, updater        # noqa: E402

# ---------------------------------------------------------------- 1. 目录结构
root = tempfile.mkdtemp(prefix="ch_layout_")
os.makedirs(os.path.join(root, "_internal", "PySide6"), exist_ok=True)


def touch(rel, size=16):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(b"x" * size)


touch("ComfyHub.exe", 1024)
touch(os.path.join("_internal", "PySide6", "Qt6Core.dll"))
touch(os.path.join("_internal", "PySide6", "Qt6Widgets.dll"))
touch(os.path.join("_internal", "python313.dll"))

r = selfcheck.check_layout(root)
check("1a 齐全 → ok", r["ok"] and not r["missing"], str(r))
check("1b 识别内嵌解释器", r["has_embedded_python"] is True, str(r))

os.remove(os.path.join(root, "_internal", "PySide6", "Qt6Widgets.dll"))
r2 = selfcheck.check_layout(root)
check("1c 缺 Qt6Widgets → 判失败并点名", (not r2["ok"])
      and any("Qt6Widgets" in m for m in r2["missing"]), str(r2))

open(os.path.join(root, "_internal", "PySide6", "Qt6Widgets.dll"), "wb").close()
r3 = selfcheck.check_layout(root)
check("1d 空文件也算缺（0 字节视为损坏）", (not r3["ok"])
      and any("Qt6Widgets" in m for m in r3["missing"]), str(r3))

# ---------------------------------------------------------------- 2. 开发态
rep = selfcheck.report()
check("2a 开发态 report 不崩且 skipped",
      rep["skipped"] is True and rep["frozen"] is False, str(rep)[:120])
check("2b 开发态不判失败（源码运行不该报红）", rep["ok"] is True, str(rep)[:120])
check("2c 开发态不算指纹", rep["sha256"] == "", rep["sha256"])

# ---------------------------------------------------------------- 3. 签名
sig = selfcheck.check_signature(os.path.join(root, "nope.exe"))
check("3a 路径不存在 → 失败且有原因",
      sig["ok"] is False and "找不到" in sig["detail"], str(sig))

# ---------------------------------------------------------------- 4. 指纹
big = os.path.join(root, "blob.bin")
with open(big, "wb") as f:
    f.write(b"hello-comfyhub")
want = hashlib.sha256(b"hello-comfyhub").hexdigest()
check("4a sha256 算得对", selfcheck.file_sha256(big) == want,
      selfcheck.file_sha256(big))
check("4b 路径不存在 → 空串", selfcheck.file_sha256(big + ".nope") == "")

# ---------------------------------------------------------------- 5. 正文取 hash
H1 = "a" * 64
H2 = "b" * 64
notes = ("## 变更\n\n### 校验值\n"
         f"SHA256: {H1}  ComfyHub_Setup_0.8.53.exe\n"
         f"| {H2} | comfyhub_portable_0.8.53.zip |\n")
s = updater.parse_notes_sha(notes)
check("5a 正文行能解析", s.get("ComfyHub_Setup_0.8.53.exe") == H1, str(s))
check("5b 表格行能解析", s.get("comfyhub_portable_0.8.53.zip") == H2, str(s))
check("5c 无 hash 返回空", updater.parse_notes_sha("没有校验值") == {})
check("5d 旧附件口径仍可用（parse_sha256sums 未回归）",
      updater.parse_sha256sums(f"{H1}  a.exe\n") == {"a.exe": H1})

# ---------------------------------------------------------------- 6. check() 回退
# 打桩：无 SHA256SUMS.txt 附件、notes 里有 hash → check() 应取到该 hash
_orig_fetch = updater.fetch_latest
_orig_sums = updater.fetch_sha256sums


def fake_fetch():
    return {"version": "99.0.0", "tag": "v99.0.0", "notes": notes,
            "page": "https://example.invalid", "source": "gitee",
            "source_label": "Gitee",
            "assets": {"ComfyHub_Setup_0.8.53.exe": "https://example.invalid/a.exe"}}


updater.fetch_latest = fake_fetch
updater.fetch_sha256sums = lambda *a, **k: {}      # 附件已删除
try:
    info = updater.check({}, force=True)
finally:
    updater.fetch_latest = _orig_fetch
    updater.fetch_sha256sums = _orig_sums

check("6a 无附件时从正文取到 hash",
      info.get("sha256") == H1, str(info)[:160])
check("6b 没附件也不阻断更新", info.get("ok") is True
      and info.get("asset_name") == "ComfyHub_Setup_0.8.53.exe", str(info)[:160])

# ---------------------------------------------------------------- 汇总
bad = [r for r in RESULTS if not r[1]]
print(f"\n{len(RESULTS) - len(bad)}/{len(RESULTS)} 通过")
if bad:
    print("失败项：")
    for name, _ok, detail in bad:
        print(f"  · {name}  [{detail}]")
sys.exit(1 if bad else 0)
