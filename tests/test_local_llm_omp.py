# -*- coding: utf-8 -*-
"""OpenMP 运行时兼容补丁回归测试 — 2026-11-18。

现场背景：Intel i5-13600KF（Alder Lake 混合架构）上 llama-server 一启动就
0xC0000374 崩溃，根因是 llama.cpp 自带的 libomp.dll 在 DLL 初始化阶段越界
写堆。解法是把 bin/libomp.dll 换成随包的 Intel OpenMP 运行时。

覆盖（全部离线，不下载、不启动真实进程）：
    A. 退出码判定（Windows 有符号码 / 无符号码 / 无关码）
    B. 首次崩溃打补丁（原版备份、内容校验）
    C. 重装组件后必须能再修一次（不能因 .orig 存在就放过）
    D. 幂等 + 资源缺失时安全返回
    E. start() 在 0xC0000374 后自动换运行时并重试
"""
import filecmp
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app.local_llm as L

FAILS = []
_N = [0]


def check(label, cond, detail=""):
    _N[0] += 1
    if cond:
        print("[PASS] %s" % label)
    else:
        FAILS.append("%s %s" % (label, detail))
        print("[FAIL] %s %s" % (label, detail))


def t_omp_crash():
    """A. 退出码判定"""
    check("3221226356（无符号）判为崩溃", L._is_omp_crash(3221226356) is True)
    check("-1073740940（有符号）判为崩溃", L._is_omp_crash(-1073740940) is True)
    check("None 不是崩溃", L._is_omp_crash(None) is False)
    check("0 不是崩溃", L._is_omp_crash(0) is False)
    check("普通非零退出（1）不是崩溃", L._is_omp_crash(1) is False)
    check("AV(0xC0000005) 不当作 OpenMP 崩溃",
          L._is_omp_crash(3221225477) is False)
    check("非法值不抛异常", L._is_omp_crash("x") is False)


def t_patch_paths():
    """B/C/D. 补丁三条路径（用临时目录，不碰真实安装）"""
    src = L.omp_compat_src()
    if not os.path.isfile(src):
        check("随包 OpenMP 运行时存在（assets/omp/libomp-intel.dll）", False, src)
        return
    orig_src = os.path.join(L.bin_dir(), "libomp.dll.orig")
    if not os.path.isfile(orig_src):
        # 真实机器可能还没产生备份，就从已装 bin 里取一份当"官方原版"
        orig_src = os.path.join(L.bin_dir(), "libomp.dll")
    if not os.path.isfile(orig_src):
        print("  跳过 B/C/D：本机没有可用的官方原版 libomp.dll 样本")
        return

    tmp = tempfile.mkdtemp(prefix="omp_test_")
    binp = os.path.join(tmp, "bin")
    os.makedirs(binp)
    real_bin_dir, real_src = L.bin_dir, L.omp_compat_src
    L.bin_dir = lambda: binp
    dst = os.path.join(binp, "libomp.dll")
    bak = dst + ".orig"

    def reset():
        shutil.copy2(orig_src, dst)

    try:
        reset()
        check("初装后 omp_patched() 为 False", L.omp_patched() is False)
        check("apply 返回 True", L.apply_omp_compat(lambda *_: None) is True)
        check("打完包后 omp_patched() 为 True", L.omp_patched() is True)
        check(".orig 备份内容 = 官方原版",
              filecmp.cmp(bak, orig_src, shallow=False))

        # C. 重装组件会把 libomp.dll 覆盖回原版，.orig 仍在
        reset()
        check("重装后 omp_patched() 必须重新为 False（否则不会再修）",
              L.omp_patched() is False)
        check("重装后 apply 能再修一次",
              L.apply_omp_compat(lambda *_: None) is True)
        check(".orig 未被兼容版覆盖（仍是官方原版）",
              filecmp.cmp(bak, orig_src, shallow=False))

        # D. 幂等 / 资源缺失
        check("重复 apply 幂等返回 True",
              L.apply_omp_compat(lambda *_: None) is True)
        check("幂等后仍是兼容版", L.omp_patched() is True)
        L.omp_compat_src = lambda: os.path.join(tmp, "missing.dll")
        reset()
        check("资源缺失时 apply 返回 False",
              L.apply_omp_compat(lambda *_: None) is False)
        check("资源缺失时不动原文件", filecmp.cmp(dst, orig_src, shallow=False))
    finally:
        L.bin_dir, L.omp_compat_src = real_bin_dir, real_src
        shutil.rmtree(tmp, ignore_errors=True)


def t_start_self_heal():
    """E. start() 遇到 0xC0000374 会自动换运行时并重试（全打桩，不起进程）"""
    real = {k: getattr(L, k) for k in
            ("is_installed", "has_model", "find_free_port", "apply_omp_compat",
             "current_binary_backend", "list_devices")}
    seq = []

    try:
        L.is_installed = lambda: True
        L.has_model = lambda mid: True
        L.find_free_port = lambda p: 8099
        L.apply_omp_compat = lambda log=print: True
        # 后端固定为 cpu：本测试只验 OMP 自愈，不该受本机显卡/已装包影响
        L.current_binary_backend = lambda: "cpu"
        L.list_devices = lambda force=False: []

        srv = L.LocalServer()
        srv.loaded = lambda: {}

        def fake_try(model, mmproj, ctx, threads, quiet, flags, log,
                     timeout, ngl=0):
            seq.append(quiet)
            if len(seq) == 1:                 # 第一次：模拟 OpenMP 崩溃
                srv.last_exit = 3221226356
                return "died"
            return "ok"

        srv._try_start = fake_try
        ok = srv.start(L.MODELS[0]["id"], log=lambda *_: None, ready_timeout=1,
                       ngl=0)
        check("崩溃后自动修复并启动成功", ok is True)
        check("确实重试了一次（_try_start 调用 2 次）", len(seq) == 2, str(seq))

        # 非 OpenMP 原因的崩溃：不应该动用补丁，走常规降级
        seq.clear()
        patched = []
        L.apply_omp_compat = lambda log=print: (patched.append(1), True)[1]
        srv2 = L.LocalServer()
        srv2.loaded = lambda: {}

        def fake_try2(model, mmproj, ctx, threads, quiet, flags, log,
                      timeout, ngl=0):
            seq.append(quiet)
            srv2.last_exit = 1                # 普通失败
            return "died"

        srv2._try_start = fake_try2
        ok2 = srv2.start(L.MODELS[0]["id"], log=lambda *_: None,
                         ready_timeout=1, ngl=0)
        check("普通失败不启用 OpenMP 补丁",
              (not ok2) and (not patched), "ok=%s patched=%s" % (ok2, patched))
    finally:
        for k, v in real.items():
            setattr(L, k, v)


def t_src_locate():
    """F. 资源定位兜底：__file__ 推算不出来时退回 _MEIPASS（打包形态差异）"""
    tmp = tempfile.mkdtemp(prefix="omp_src_")
    real_file, had_mp = L.__file__, hasattr(sys, "_MEIPASS")
    real_mp = getattr(sys, "_MEIPASS", None)
    try:
        L.__file__ = os.path.join(tmp, "nope", "app", "local_llm.py")
        sys._MEIPASS = tmp
        p = L.omp_compat_src()
        check("_MEIPASS 兜底生效",
              p == os.path.join(tmp, "assets", "omp", "libomp-intel.dll"), p)
    finally:
        L.__file__ = real_file
        if had_mp:
            sys._MEIPASS = real_mp
        else:
            del sys._MEIPASS
        shutil.rmtree(tmp, ignore_errors=True)


def t_stderr_tail():
    """F. 启动诊断：stderr 环形缓冲（2026-11-18）

    原先子进程 stderr 直接 DEVNULL，崩溃时什么都拿不到，排查 0xC0000374
    只能靠外部 procdump。这里锁死「日志必须能留下来」这个行为。
    """
    import collections
    import io
    import subprocess

    check("LOG_TAIL_LINES 已定义且合理",
          isinstance(L.LOG_TAIL_LINES, int) and 10 <= L.LOG_TAIL_LINES <= 500)

    # 1) 纯管道读取 + 环形截断
    srv = L.LocalServer()
    check("LocalServer.tail 是带 maxlen 的 deque",
          isinstance(srv.tail, collections.deque) and srv.tail.maxlen == L.LOG_TAIL_LINES)
    check("新建实例 tail 为空", len(srv.tail) == 0)

    # 2) _drain_stream 正确解码、跳过空行
    sink = collections.deque(maxlen=100)
    L._drain_stream(io.BytesIO("第一行\n\nsecond\n  \nthird".encode("utf-8")), sink)
    check("_drain_stream 读出 3 行非空内容", list(sink) == ["第一行", "second", "third"],
          "got=%r" % (list(sink),))

    # 3) 超长输入被截断成 maxlen 行（只留最后几条）
    sink2 = collections.deque(maxlen=5)
    payload = "".join("L%d\n" % i for i in range(50)).encode("utf-8")
    L._drain_stream(io.BytesIO(payload), sink2)
    check("环形缓冲只保留最后 5 行", list(sink2) == ["L45", "L46", "L47", "L48", "L49"],
          "got=%r" % (list(sink2),))

    # 4) 真实子进程管道（验真正会阻塞的那条路径）
    p = subprocess.Popen(
        [sys.executable, "-c",
         "import sys\nfor i in range(4): sys.stderr.write('REAL%d\\n' % i)\n"
         "sys.stdout.write('ignored\\n')"],
        stderr=subprocess.PIPE, stdout=subprocess.DEVNULL)
    sink3 = collections.deque(maxlen=50)
    L._drain_stream(p.stderr, sink3)     # 读到 EOF 才返回
    p.wait(timeout=30)
    check("真实子进程 stderr 被捕获且不含 stdout",
          list(sink3) == ["REAL0", "REAL1", "REAL2", "REAL3"],
          "got=%r" % (list(sink3),))

    # 5) _log_tail 输出格式（含分隔线，空输入不打任何东西）
    seen = []
    L._log_tail(["a", "b"], seen.append)
    check("_log_tail 打出分隔头", any("输出尾部" in s for s in seen), "got=%r" % (seen,))
    check("_log_tail 逐行带前缀", "  | a" in seen and "  | b" in seen)
    check("_log_tail 有结束标记", any("结束" in s for s in seen))
    empty = []
    L._log_tail([], empty.append)
    check("_log_tail 空输入不打日志", empty == [])

    # 6) 模块源码里不许再出现 stderr=DEVNULL（防回归到静默失败）
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "app", "local_llm.py"), encoding="utf-8").read()
    check("启动子进程不再丢弃 stderr",
          "stderr=subprocess.DEVNULL" not in src)


def main():
    print("=" * 60)
    t_omp_crash()
    print("-" * 60)
    t_patch_paths()
    print("-" * 60)
    t_start_self_heal()
    print("-" * 60)
    t_src_locate()
    print("-" * 60)
    t_stderr_tail()
    print("=" * 60)
    print("%d/%d 通过" % (_N[0] - len(FAILS), _N[0]))
    if FAILS:
        print("失败项：", FAILS)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
