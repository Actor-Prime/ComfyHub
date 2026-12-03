# -*- coding: utf-8 -*-
"""分段并发下载回归测试 — 2026-11-15

背景：ModelScope/HF 镜像单连接只有 2~4MB/s，8 线程实测 27~79MB/s。开关按
host 白名单打开（codeload 多线程反而被限速）。

这里用本地 HTTP 服务真跑一遍：服务端支持 Range，客户端走 download_multi，
校验拼回来的文件字节完全一致（分段偏移错一个字节，产物就是坏的）。
"""
import hashlib
import http.server
import os
import socket
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import bootstrap

FAILS = []
_N = [0]

SIZE = 12 * 1048576          # 12MB，够触发「大文件才分段」的阈值
BODY = bytes((i * 37 + 11) % 251 for i in range(1024)) * (SIZE // 1024)
SHA = hashlib.sha256(BODY).hexdigest()


def check(name, ok, detail=""):
    _N[0] += 1
    print(("PASS " if ok else "FAIL ") + name
          + (("  [%s]" % (detail,)) if detail else ""))
    if not ok:
        FAILS.append(name)


class _RangeHandler(http.server.BaseHTTPRequestHandler):
    """支持 Range 的最小文件服务（SimpleHTTPRequestHandler 不支持 Range）"""

    def log_message(self, *a):
        pass

    def do_GET(self):
        rng = self.headers.get("Range")
        if not rng:
            self.send_response(200)
            self.send_header("Content-Length", str(SIZE))
            self.send_header("Content-Type", "application/octet-stream")
            self.end_headers()
            self.wfile.write(BODY)
            return
        try:
            spec = rng.split("=", 1)[1]
            a, b = spec.split("-", 1)
            start = int(a)
            end = int(b) if b else SIZE - 1
        except Exception:
            self.send_response(416)
            self.end_headers()
            return
        end = min(end, SIZE - 1)
        chunk = BODY[start:end + 1]
        self.send_response(206)
        self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, SIZE))
        self.send_header("Content-Length", str(len(chunk)))
        self.send_header("Content-Type", "application/octet-stream")
        self.end_headers()
        self.wfile.write(chunk)


class _FlakyHandler(_RangeHandler):
    """让第一个真实分段的首次请求直接断连（模拟瞬断/超时）

    2026-11-16 真机踩到：1.1GB 下载到 98% 时第 7 段 TimeoutError，整轮作废，
    已下的 1045MB 全白费，只能从 0 单连接重来。改成段内重试后必须能救回来。
    """

    fails = {"n": 0}

    def do_GET(self):
        rng = self.headers.get("Range") or ""
        try:
            spec = rng.split("=", 1)[1]
            a, b = spec.split("-", 1)
            start, end = int(a), int(b) if b else SIZE - 1
        except Exception:
            start = end = -1
        # probe 用 bytes=0-0（start==end），不算真实分段
        if start == 0 and end > start and _FlakyHandler.fails["n"] == 0:
            _FlakyHandler.fails["n"] += 1
            self.close_connection = True
            return                     # 一个字都不回，直接断
        return _RangeHandler.do_GET(self)


class _NoRangeHandler(http.server.BaseHTTPRequestHandler):
    """明确不支持 Range 的源（返回 200 全量）"""

    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", str(SIZE))
        self.end_headers()
        self.wfile.write(BODY)


def _serve(handler):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, "http://127.0.0.1:%d/f.bin" % srv.server_address[1]


def part_a():
    print("== A. 白名单判定 ==")
    for u, want in [
        ("https://modelscope.cn/models/a/b/resolve/master/x.safetensors", True),
        ("https://cdn-lfs-cn-1.modelscope.cn/prod/x", True),
        ("https://hf-mirror.com/a/b/resolve/main/x", True),
        ("https://huggingface.co/a/b/resolve/main/x", True),
        ("https://download.pytorch.org/whl/cu130/torch.whl", True),
        ("https://codeload.github.com/x/y/zip/refs/heads/master", False),
        ("https://github.com/x/y/archive/master.zip", False),
        ("https://registry.npmmirror.com/-/binary/python/x.tar.gz", False),
        ("", False),
    ]:
        got = bootstrap._threaded_ok(u)
        check("%-58s → %s" % (u[-58:] or "(空)", want), got == want, got)


def part_b(tmp):
    print("== B. 分段下载（服务端支持 Range） ==")
    srv, url = _serve(_RangeHandler)
    dest = os.path.join(tmp, "seg.bin")
    logs = []
    orig = bootstrap._threaded_ok
    bootstrap._threaded_ok = lambda u: True          # 本地服务不在白名单里
    try:
        ok = bootstrap.download_multi([url], dest, log=logs.append, timeout=20)
    finally:
        bootstrap._threaded_ok = orig
        srv.shutdown()
    check("下载成功", ok)
    check("尺寸正确", os.path.exists(dest) and os.path.getsize(dest) == SIZE,
          os.path.getsize(dest) if os.path.exists(dest) else "-")
    got = hashlib.sha256(open(dest, "rb").read()).hexdigest() if ok else ""
    check("字节完全一致（分段偏移没串）", got == SHA, got[:12])
    check("日志里写明 8 线程", any("8 线程" in s for s in logs), logs[:2])
    check("没有残留 .part", not os.path.exists(dest + ".part"))


def part_c(tmp):
    print("== C. 源不支持 Range ==")
    srv, url = _serve(_NoRangeHandler)
    dest = os.path.join(tmp, "norange.bin")
    logs = []
    orig = bootstrap._threaded_ok
    bootstrap._threaded_ok = lambda u: True
    try:
        ok = bootstrap.download_multi([url], dest, log=logs.append, timeout=20)
    finally:
        bootstrap._threaded_ok = orig
        srv.shutdown()
    check("不支持分段时仍能下完", ok)
    check("产物一致",
          os.path.exists(dest) and
          hashlib.sha256(open(dest, "rb").read()).hexdigest() == SHA)
    check("没有瞎用分段", not any("8 线程" in s for s in logs),
          [s for s in logs if "8 线程" in s][:1])


def part_d(tmp):
    print("== D. 分段失败要退回单连接 ==")
    srv, url = _serve(_NoRangeHandler)
    dest = os.path.join(tmp, "fallback.bin")
    logs = []
    orig_ok, orig_dl = bootstrap._threaded_ok, bootstrap._download_threaded
    bootstrap._threaded_ok = lambda u: True
    calls = {"n": 0}

    def fake_threaded(*a, **k):
        calls["n"] += 1
        return False                       # 强制失败

    bootstrap._download_threaded = fake_threaded
    # 让探测假的「支持 Range」，才会进分段分支
    orig_probe = bootstrap._probe_range
    bootstrap._probe_range = lambda u, timeout=15: (True, SIZE)
    try:
        ok = bootstrap.download_multi([url], dest, log=logs.append, timeout=20)
    finally:
        bootstrap._threaded_ok = orig_ok
        bootstrap._download_threaded = orig_dl
        bootstrap._probe_range = orig_probe
        srv.shutdown()
    check("分段失败后仍下完", ok)
    check("确实尝试过分段", calls["n"] == 1, calls)
    check("单连接兜底后产物正确",
          os.path.exists(dest) and os.path.getsize(dest) == SIZE)


def part_e(tmp):
    print("== E. 单段瞬断要段内重试，不能整轮作废 ==")
    _FlakyHandler.fails["n"] = 0
    srv, url = _serve(_FlakyHandler)
    dest = os.path.join(tmp, "flaky.bin")
    logs = []
    orig = bootstrap._threaded_ok
    bootstrap._threaded_ok = lambda u: True
    try:
        ok = bootstrap.download_multi([url], dest, log=logs.append, timeout=20)
    finally:
        bootstrap._threaded_ok = orig
        srv.shutdown()
    check("断连确实发生过", _FlakyHandler.fails["n"] == 1, _FlakyHandler.fails)
    check("瞬断后仍然下完", ok)
    got = hashlib.sha256(open(dest, "rb").read()).hexdigest() if ok else ""
    check("产物字节一致", got == SHA, got[:12])
    # 只认实质放弃的那两句；启动时那句「被限速会自动回退单连接」是说明文案
    _give_up = ("分段未成功", "放弃并回退单连接", "分段下载总超时")
    check("没有整轮放弃去退单连接",
          not any(k in x for x in logs for k in _give_up),
          [x for x in logs if any(k in x for k in _give_up)][:2])


def main():
    part_a()
    with tempfile.TemporaryDirectory() as tmp:
        for fn in (part_b, part_c, part_d, part_e):
            fn(tmp)
    print("\n%d/%d 通过" % (_N[0] - len(FAILS), _N[0]))
    if FAILS:
        print("失败：", FAILS)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
