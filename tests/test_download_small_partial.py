# -*- coding: utf-8 -*-
"""源码包下载死锁回归（2026-12-07 客户现场）

现场：向导第 2 步「下载 ComfyUI 源码」卡在 1.0MB。
日志逐轮重复：
    下载 ← gh-proxy… (续传 1.0MB)
    源1 失败（已得 1.0MB）: TimeoutError
    下载 ← codeload…(直连) (续传 1.0MB)
    源2 不支持续传，跳过（保留下载进度）

根因：有 .part 就不让「不支持 Range」的源从头下（这条规则本意是保护 GB 级断点），
但兜里只有 1MB、且能续传的源全挂 → 每轮都被跳过，永远停在 1MB。

本用例钉住两条：
  A. 断点 ≤ 8MB 且没有可续传的源 → 清空重下，能成功
  B. 断点很大（>8MB）→ 仍然保留断点、返回失败（不许烧掉大断点）

用法：.venv_build/Scripts/python.exe tests/test_download_small_partial.py
"""
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL'}  {name}"
          + (f"  [{detail}]" if detail and not cond else ""))


BODY = b"PK\x03\x04" + b"x" * (2 * 1024 * 1024)      # 2MB，ZIP 头（过首块魔数校验）


class _NoRange(BaseHTTPRequestHandler):
    """只回 200 全量 —— 模拟 codeload（不支持 Range 的源）"""

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", str(len(BODY)))
        self.send_header("Content-Type", "application/zip")
        self.end_headers()
        self.wfile.write(BODY)

    def log_message(self, *a):
        pass


def start_server():
    srv = HTTPServer(("127.0.0.1", 0), _NoRange)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


from app import bootstrap as bs          # noqa: E402

srv, port = start_server()
good = f"http://127.0.0.1:{port}/ComfyUI_src.zip"
dead = "http://127.0.0.1:1/ComfyUI_src.zip"     # 1 端口必拒连

_orig_probe = bs._probe_source
# 关掉探活：本用例要验证的是「死源一直在候选里」时的死锁，探活会提前把死源摘掉
bs._probe_source = lambda *a, **k: True
try:
    # ---------- A. 小断点：清空重下 ----------
    with tempfile.TemporaryDirectory() as td:
        dest = os.path.join(td, "ComfyUI_src.zip")
        with open(dest + ".part", "wb") as f:
            f.write(b"\0" * (1024 * 1024))          # 1MB 假断点
        logs = []
        ok = bs.download_multi([dead, good], dest, log=logs.append, max_retry=6)
        text = "\n".join(logs)
        check("A1 小断点 + 无可续传源 → 最终下载成功", ok is True, text[-200:])
        check("A2 落盘文件完整", os.path.isfile(dest)
              and os.path.getsize(dest) == len(BODY),
              str(os.path.getsize(dest) if os.path.isfile(dest) else "missing"))
        check("A3 日志说明「断点不值得保，清空重下」",
              "不值得保" in text or "清空从头下载" in text, text[-260:])

    # ---------- B. 大断点：必须保留 ----------
    with tempfile.TemporaryDirectory() as td:
        dest = os.path.join(td, "torch.whl")
        big = 20 * 1024 * 1024
        with open(dest + ".part", "wb") as f:
            f.write(b"\0" * big)                    # 20MB 假断点（模拟 GB 级）
        logs = []
        ok = bs.download_multi([dead], dest, log=logs.append, max_retry=4)
        text = "\n".join(logs)
        check("B1 大断点 + 源全挂 → 返回失败（不假装成功）", ok is False, str(ok))
        check("B2 大断点被完整保留（没被清空重下烧掉）",
              os.path.isfile(dest + ".part")
              and os.path.getsize(dest + ".part") == big,
              str(os.path.getsize(dest + ".part")
                  if os.path.isfile(dest + ".part") else "missing"))
        check("B3 失败日志说明进度已保留", "已保留进度" in text, text[-200:])

    # ---------- C. 快失败：死源不会耗满 8 轮 ----------
    with tempfile.TemporaryDirectory() as td:
        dest = os.path.join(td, "x.zip")
        logs = []
        ok = bs.download_multi([dead], dest, log=logs.append, max_retry=8)
        text = "\n".join(logs)
        check("C1 全死的源 → 失败", ok is False)
        check("C2 连续两轮零增长即收手（不再空转 8 轮）",
              "没有任何字节增长" in text, text[-200:])
finally:
    bs._probe_source = _orig_probe
    srv.shutdown()

bad = [r for r in RESULTS if not r[1]]
print(f"\n{len(RESULTS) - len(bad)}/{len(RESULTS)} 通过")
sys.exit(1 if bad else 0)
