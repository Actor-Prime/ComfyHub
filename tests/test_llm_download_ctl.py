# -*- coding: utf-8 -*-
"""下载「暂停 / 取消」回归（2026-12-02 客户：「开始下载之后不能停止」）

客户两点诉求，语义必须分开验证：
  · 暂停 = 只停传输，.part 保留 → 下次（含软件闪退/关机后）按 Range 续传
  · 取消 = 停传输 + 清掉 .part（不留垃圾）

覆盖：
  1. DownloadControl 的信号语义（含非法 reason 按 pause 处理）
  2. 已经被叫停时 download_multi 直接返回 False，既不联网也不清 .part
  3. 真·暂停续传（本地 HTTP 服务，支持 Range）：暂停后 .part 变小、内容完整
     续传后文件与源逐字节一致
  4. UI 状态机：按钮文案（下载模型 / 继续下载）、暂停/取消只在需要时出现、
     暂停后提示「已暂停」、取消后 .part 消失、刷新按钮有图标且清零了 padding

第 3 项特意用**真 HTTP + 真 Range**，不 mock urlopen：断点续传的坑（206 判断、
首块校验、size 校验）全在真实响应里，mock 掉就测不到。
"""
import hashlib
import http.server
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# 本地回环必须绕过任何系统代理，否则测试会被代理拦成「源失败」
os.environ["no_proxy"] = "127.0.0.1,localhost"
os.environ["NO_PROXY"] = "127.0.0.1,localhost"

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


def _sink(*_a, **_k):
    pass


# ------------------------------------------------------------------ 1. 信号本身
def test_control():
    print("\n[1] DownloadControl 语义")
    from app.dl_control import DownloadControl

    c = DownloadControl()
    check("初始未叫停", c.stopped() is False and c.reason == "")
    check("初始 paused/cancelled 均为假", (c.paused, c.cancelled) == (False, False))
    c.stop("pause")
    check("pause 后 stopped", c.stopped() is True)
    check("pause 后 paused 为真、cancelled 为假", c.paused and not c.cancelled)
    check("reason 记录 pause", c.reason == "pause")
    c.clear()
    check("clear 后回到未叫停", c.stopped() is False and c.reason == "")
    c.stop("cancel")
    check("cancel 后 cancelled 为真、paused 为假", c.cancelled and not c.paused)
    c2 = DownloadControl()
    c2.stop("随便写的")
    check("非法 reason 退化成 pause（宁可保断点）",
          c2.reason == "pause" and c2.paused)


# ------------------------------------------------- 2. 已叫停 → 不联网、不动断点
def test_prestopped():
    print("\n[2] 已叫停时 download_multi 不联网、不动 .part")
    import tempfile
    from app.bootstrap import download_multi
    from app.dl_control import DownloadControl

    d = tempfile.mkdtemp(prefix="ch_dl_")
    dest = os.path.join(d, "model.gguf")
    with open(dest + ".part", "wb") as f:
        f.write(b"abc" * 100)
    ctl = DownloadControl()
    ctl.stop("pause")
    # 端口 9 是 discard，真去连也连不上；这里应当连都不连
    ok = download_multi("http://127.0.0.1:9/nope.bin", dest, log=_sink,
                        control=ctl)
    check("返回 False", ok is False)
    check(".part 原样保留（100×3 字节）",
          os.path.getsize(dest + ".part") == 300)
    check("没有生成正式文件", not os.path.exists(dest))


# --------------------------------------------------------------- 3. 暂停 → 续传
PAYLOAD = (b"ComfyHub-resume-test-" * 600000)[: 12 * 1024 * 1024]  # 12MB：>8MB 才走分段
CHUNK = 64 * 1024
DELAY = 0.015            # 每块间隔，测试里可调（分段测试调慢好叫停）


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        # Range 语义要完整：探测用 "bytes=0-0"（也必须回 206 + Content-Range），
        # 分段用 "bytes=a-b"，续传用 "bytes=a-"
        rng = self.headers.get("Range") or ""
        start, end, partial = 0, len(PAYLOAD) - 1, False
        if rng.startswith("bytes="):
            a, _, b = rng.split("=", 1)[1].partition("-")
            try:
                start = int(a or 0)
                end = min(int(b), len(PAYLOAD) - 1) if b else len(PAYLOAD) - 1
            except ValueError:
                start, end = 0, len(PAYLOAD) - 1
            partial = True
        body = PAYLOAD[start:end + 1]
        self.send_response(206 if partial else 200)
        self.send_header("Content-Length", str(len(body)))
        if partial:
            self.send_header("Content-Range",
                             "bytes %d-%d/%d" % (start, end, len(PAYLOAD)))
        self.end_headers()
        # 慢速小块：给「暂停」留出窗口，同时模拟真实网络的节流
        for i in range(0, len(body), CHUNK):
            try:
                self.wfile.write(body[i:i + CHUNK])
                self.wfile.flush()
            except Exception:
                return
            time.sleep(DELAY)

    def log_message(self, *_a):
        pass


def _wait_until(cond, timeout=15.0, step=0.02, app=None):
    """等条件成立；app 非空时顺便泵事件（Qt 信号是队列投递，不泵就永远不派发）"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        if app is not None:
            app.processEvents()
        if cond():
            return True
        time.sleep(step)
    return False


def test_pause_resume():
    print("\n[3] 真 HTTP：暂停保留断点 → 续传后逐字节一致")
    import tempfile
    from app.bootstrap import download_multi
    from app.dl_control import DownloadControl

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = srv.server_address[1]
    th_srv = threading.Thread(target=srv.serve_forever, daemon=True)
    th_srv.start()
    url = "http://127.0.0.1:%d/model.gguf" % port

    d = tempfile.mkdtemp(prefix="ch_dl_")
    dest = os.path.join(d, "model.gguf")
    part = dest + ".part"
    ctl = DownloadControl()
    out = {}

    def _run():
        out["ok"] = download_multi(url, dest, log=_sink, control=ctl)

    th = threading.Thread(target=_run, daemon=True)
    th.start()
    got = _wait_until(lambda: os.path.exists(part) and os.path.getsize(part) > 512 * 1024)
    check("下载已开始（>512KB 后叫停）", got, "15s 内没收到数据")
    ctl.stop("pause")
    th.join(20)
    check("叫停后线程在 20s 内退出", not th.is_alive())
    check("返回 False（暂停不算成功）", out.get("ok") is False)
    size1 = os.path.getsize(part) if os.path.exists(part) else 0
    check("断点保留且小于全长（%d < %d）" % (size1, len(PAYLOAD)),
          0 < size1 < len(PAYLOAD))
    check("没有落成正式文件", not os.path.exists(dest))

    # 续传：不带 control，模拟用户重新点「继续下载」
    ok2 = download_multi(url, dest, log=_sink)
    check("续传成功", ok2 is True)
    check("续传后大小 = 源文件", os.path.exists(dest) and os.path.getsize(dest) == len(PAYLOAD))
    if os.path.exists(dest):
        with open(dest, "rb") as f:
            h = hashlib.sha256(f.read()).hexdigest()
        check("续传后内容逐字节一致", h == hashlib.sha256(PAYLOAD).hexdigest())
    check(".part 已清理（成功后被 os.replace 掉）", not os.path.exists(part))
    srv.shutdown()


def test_segmented_pause():
    print("\n[3b] 分段并发（hf-mirror / ModelScope 走的就是这条）暂停 → 截成连续前缀")
    import tempfile
    import app.bootstrap as bs
    from app.dl_control import DownloadControl

    global DELAY
    old_threaded, old_delay = bs._threaded_ok, DELAY
    # 让下载器把 127.0.0.1 当白名单源 → 走 8 线程分段
    bs._threaded_ok = lambda url: True
    DELAY = 0.05                  # 每块 50ms：单段约 1.2s，留足叫停窗口
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/model.gguf" % port
    d = tempfile.mkdtemp(prefix="ch_seg_")
    dest = os.path.join(d, "model.gguf")
    part = dest + ".part"
    out = {}
    try:
        ctl = DownloadControl()

        def _run():
            out["ok"] = bs.download_multi(url, dest, log=_sink, control=ctl)

        th = threading.Thread(target=_run, daemon=True)
        th.start()
        time.sleep(0.7)
        ctl.stop("pause")
        th.join(30)
        check("分段下载被叫停后线程退出", not th.is_alive())
        check("暂停返回 False", out.get("ok") is False, str(out))
        size1 = os.path.getsize(part) if os.path.exists(part) else 0
        # 关键：预分配的 .part 长度恒等于全长，必须被截成「连续前缀」，
        # 否则下次按体积续传会从假 offset 写、文件永久损坏
        check("断点已截成连续前缀（0 < %d < %d）" % (size1, len(PAYLOAD)),
              0 < size1 < len(PAYLOAD))
        check("不是预分配的空洞文件（< 全长一半）", size1 < len(PAYLOAD) // 2,
              str(size1))
        ok2 = bs.download_multi(url, dest, log=_sink)
        check("分段暂停后单连接续传成功", ok2 is True)
        if os.path.exists(dest):
            with open(dest, "rb") as f:
                h = hashlib.sha256(f.read()).hexdigest()
            check("续传后内容逐字节一致", h == hashlib.sha256(PAYLOAD).hexdigest())
        else:
            check("续传后内容逐字节一致", False, "dest 不存在")
    finally:
        bs._threaded_ok = old_threaded
        DELAY = old_delay
        srv.shutdown()


# --------------------------------------------------------------- 4. UI 状态机
def test_ui():
    print("\n[4] 卡片 UI：刷新图标 + 暂停/取消状态机")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv[:1])

    from app import local_llm
    import app.ui.pages.local_llm_card as card_mod

    # 造一个「组件已装、模型未下」的假环境（真实模型 20GB 不可能在测试里下）
    local_llm.is_installed = lambda: True
    local_llm.has_model = lambda mid: False
    local_llm.orphans = lambda: []
    os.makedirs(local_llm.models_dir(), exist_ok=True)

    # 「取消」的空闲分支会弹确认框，offscreen 会卡住 → 换成自动 Yes 的假类
    class _FakeMB:
        Yes, No = 1, 0

        @staticmethod
        def question(*_a, **_k):
            return 1

    card_mod.QMessageBox = _FakeMB

    # 假下载：写 4KB 断点后就等叫停（真下载是阻塞的，行为等价）
    def _fake_dl(mid, log=_sink, control=None):
        try:
            with open(local_llm.partial_path(local_llm.model_file(mid)), "wb") as f:
                f.write(b"0" * 4096)
        except OSError:
            pass
        while control is not None and not control.stopped():
            time.sleep(0.02)
        return False

    local_llm.download_model = _fake_dl

    card = card_mod.LocalLlmCard({"settings": {}})
    card.show()
    for _ in range(10):
        app.processEvents()
    mid = card.cb_model.currentData() or ""
    part = local_llm.partial_path(local_llm.model_file(mid))
    print("     模型 id =", mid)

    # ---- 刷新按钮（客户截图里的空方块）----
    check("刷新按钮挂了 IconBtn（清零 padding）",
          card.b_reload.objectName() == "IconBtn")
    check("刷新按钮不再用字符文案", card.b_reload.text() == "")
    check("刷新按钮有画出来的图标", not card.b_reload.icon().isNull())
    check("刷新按钮宽度 ≥ 28（够放 16px 图标）", card.b_reload.width() >= 28,
          str(card.b_reload.width()))

    # ---- 主题切换后图标必须重画（2026-12-03 实测）----
    # QIcon 把颜色烤进 pixmap；主窗是「先建页面 → 再 apply_theme」，构造时拿到
    # 默认深色口径的浅灰箭头，切浅色主题后就是浅灰压浅底 —— 又是一个空按钮。
    # 判别办法：抓按钮像素，看「最暗/最亮差」和背景中位亮度是否随主题翻转。
    def _btn_lum():
        img = card.b_reload.grab().toImage()
        vals = []
        for y in range(6, img.height() - 6):
            for x in range(6, img.width() - 6):
                c = img.pixelColor(x, y)
                vals.append((c.red() * 299 + c.green() * 587
                             + c.blue() * 114) // 1000)
        vals.sort()
        return vals[0], vals[len(vals) // 2], vals[-1]

    from app.ui import theme as _th
    _th.apply_theme(app, {"settings": {"theme": "light"}})
    for _ in range(10):
        app.processEvents()
    _lo, _mid, _hi = _btn_lum()
    check("切浅色后刷新图标仍高对比（浅灰压浅底的坑）",
          _hi - _lo > 100 and _mid > 150,
          "min=%d median=%d max=%d" % (_lo, _mid, _hi))
    _th.apply_theme(app, {"settings": {"theme": "dark"}}, force=True)
    for _ in range(10):
        app.processEvents()
    _lo, _mid, _hi = _btn_lum()
    check("切回深色后刷新图标仍高对比", _hi - _lo > 100 and _mid < 120,
          "min=%d median=%d max=%d" % (_lo, _mid, _hi))

    # ---- 初始态 ----
    if os.path.exists(part):
        os.remove(part)
    card.refresh()
    check("无断点时按钮是「下载模型」", card.b_model.text() == "下载模型",
          card.b_model.text())
    check("无断点时暂停按钮隐藏", not card.b_pause.isVisible())
    check("无断点时取消按钮隐藏", not card.b_cancel.isVisible())

    # ---- 有断点（= 软件闪退后重开）→ 应显示「继续下载」----
    with open(part, "wb") as f:
        f.write(b"0" * 4096)
    card.refresh()
    check("有断点时按钮变「继续下载」", card.b_model.text() == "继续下载",
          card.b_model.text())
    check("有断点时出现「取消」（可清残留）", card.b_cancel.isVisible())
    check("有断点时提示已保存的断点",
          "已保存" in card.lb_hint.text(), card.lb_hint.text())

    # ---- 空闲态点取消 → 删断点 ----
    card.b_cancel.click()
    for _ in range(10):
        app.processEvents()
    check("空闲取消后 .part 被删掉", not os.path.exists(part))
    check("空闲取消后按钮回到「下载模型」", card.b_model.text() == "下载模型",
          card.b_model.text())

    # ---- 下载中点暂停 ----
    card.b_model.click()
    got = _wait_until(lambda: card.b_pause.isVisible(), 5)
    for _ in range(5):
        app.processEvents()
    check("下载中暂停按钮出现", got and card.b_pause.isVisible())
    check("下载中取消按钮出现", card.b_cancel.isVisible())
    check("下载中下载按钮显示「下载中…」", card.b_model.text() == "下载中…",
          card.b_model.text())
    card.b_pause.click()
    done = _wait_until(lambda: card._worker is None, 10, app=app)
    check("暂停后线程退出", done)
    check("暂停后提示「已暂停」", "已暂停" in card.lb_hint.text(),
          card.lb_hint.text())
    check("暂停后按钮变「继续下载」", card.b_model.text() == "继续下载",
          card.b_model.text())
    check("暂停后断点仍在磁盘上", os.path.exists(part))
    check("暂停后暂停按钮隐藏", not card.b_pause.isVisible())

    # ---- 下载中点取消 → 叫停 + 清残留 ----
    card.b_model.click()
    _wait_until(lambda: card.b_pause.isVisible(), 5)
    for _ in range(5):
        app.processEvents()
    card.b_cancel.click()
    done = _wait_until(lambda: card._worker is None, 10, app=app)
    check("取消后线程退出", done)
    check("取消后提示「已取消」", "已取消" in card.lb_hint.text(),
          card.lb_hint.text())
    check("取消后 .part 被清理", not os.path.exists(part))
    check("取消后按钮回到「下载模型」", card.b_model.text() == "下载模型",
          card.b_model.text())

    card.shutdown()
    card.deleteLater()
    for _ in range(5):
        app.processEvents()


def main():
    test_control()
    test_prestopped()
    test_pause_resume()
    test_segmented_pause()
    test_ui()
    print(f"\n结果：{PASS} 通过，{FAIL} 失败")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
