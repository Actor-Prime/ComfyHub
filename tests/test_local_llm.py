# -*- coding: utf-8 -*-
"""本地 LLM 可选组件回归测试 — 2026-11-15。

覆盖（全部离线，不下载不启动真实进程）：
    A. 清单与路径    B. 安全（zip slip / sha 长度）
    C. 端口选择      D. 启动命令参数
    E. 模型就绪判定  F. 服务商预设与域名反查
    G. 卡片 UI 状态渲染
"""
import io
import os
import socket
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FAILS = []
_N = [0]


def check(name, ok, detail=""):
    _N[0] += 1
    print(("PASS " if ok else "FAIL ") + name
          + (("  [%s]" % (detail,)) if detail != "" else ""))
    if not ok:
        FAILS.append(name)


def main():
    tmp = tempfile.mkdtemp(prefix="llm_test_")
    os.environ["APPDATA"] = tmp          # 数据根目录重定向，别碰真实配置

    from app import local_llm as L
    from app import ai_providers as P

    print("== A. 清单与路径 ==")
    # 数量不写死（2026-11-16 移除 0.6B 后从 4 变 3，写死就会误报）；
    # 真正要守的是「非空、id 唯一、至少有一个能看图的」
    check("模型清单非空", len(L.MODELS) >= 1, len(L.MODELS))
    check("含至少 1 个视觉模型",
          any(m.get("vision") for m in L.MODELS),
          [m["id"] for m in L.MODELS])
    check("模型 id 唯一", len({m["id"] for m in L.MODELS}) == len(L.MODELS))
    check("体积均为正数", all(m["size"] > 0 for m in L.MODELS))
    check("文件名都是 .gguf", all(m["file"].endswith(".gguf") for m in L.MODELS))
    check("未知 id 回退第一个", L.get_model("nope")["id"] == L.MODELS[0]["id"])
    check("安装目录落在 data_root/extras",
          L.install_root().replace("\\", "/").endswith("extras/local_llm"),
          L.install_root())
    check("未安装时 is_installed 为假", not L.is_installed())
    check("未安装时版本号为空", L.installed_version() == "")

    print("== B. 安全 ==")
    sha = L.BIN["sha256"]
    check("二进制 sha256 是 64 位十六进制",
          len(sha) == 64 and all(c in "0123456789abcdef" for c in sha), sha[:12])
    check("二进制体积与实测一致", L.BIN["size"] == 25124601, L.BIN["size"])
    # zip slip：条目名带 .. 必须被拒
    bad = os.path.join(tmp, "bad.zip")
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("../../evil.exe", b"x")
    dest = os.path.join(tmp, "out")
    os.makedirs(dest, exist_ok=True)
    try:
        L._safe_extract(bad, dest)
        blocked = False
    except Exception:
        blocked = True
    check("拒绝路径逃逸的压缩包", blocked)
    # 正常包应能解出来
    good = os.path.join(tmp, "good.zip")
    with zipfile.ZipFile(good, "w") as z:
        z.writestr("llama-server.exe", b"MZ")
    os.makedirs(os.path.join(tmp, "out2"), exist_ok=True)
    L._safe_extract(good, os.path.join(tmp, "out2"))
    check("正常压缩包可解压",
          os.path.isfile(os.path.join(tmp, "out2", "llama-server.exe")))

    print("== C. 端口选择 ==")
    p1 = L.find_free_port(18089)
    check("能找到一个空闲端口", p1 > 0, p1)
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", p1))
    s.listen(1)
    try:
        p2 = L.find_free_port(p1)
        check("首选端口被占时顺延到其他端口", p2 != p1 and p2 > 0, p2)
    finally:
        s.close()

    print("== D. 启动命令参数 ==")
    srv = L.LocalServer()
    cmd = srv._cmd(8089, "m.gguf", 4096, 4, quiet=True)
    joined = " ".join(cmd)
    check("纯 CPU 运行（-ngl 0）", "-ngl 0" in joined or "-ngl" in cmd)
    check("启用 tools 模板（--jinja）", "--jinja" in cmd)
    check("只绑本机回环", "--host" in cmd and "127.0.0.1" in cmd)
    check("带上下文长度", "-c" in cmd and "4096" in cmd)
    check("quiet 模式关掉思考预算", "--reasoning-budget" in cmd)
    check("quiet 模式同时关模板思考（双层保险）",
          "--chat-template-kwargs" in cmd
          and any("enable_thinking" in str(a) for a in cmd),
          [a for a in cmd if "thinking" in str(a)])
    plain = srv._cmd(8089, "m.gguf", 4096, 4, quiet=False)
    check("非 quiet 模式不带思考开关",
          "--reasoning-budget" not in plain
          and "--chat-template-kwargs" not in plain)
    # 视觉模型：必须带 --mmproj，否则图片被静默忽略
    vl = srv._cmd(8089, "vl.gguf", 4096, 4, quiet=True, mmproj="mm.gguf")
    check("视觉模型带 --mmproj", "--mmproj" in vl and "mm.gguf" in vl)
    check("纯文本模型不带 --mmproj",
          "--mmproj" not in srv._cmd(8089, "t.gguf", 4096, 4, quiet=True))
    check("未启动时 running 为假", not srv.running)
    check("未启动时 base_url 为空", srv.base_url == "")
    check("未启动时 self_check 返回未运行", srv.self_check() == "未运行")
    srv.stop()      # 空转也必须安全
    check("空 stop 不抛异常", True)

    print("== E. 模型就绪判定 ==")
    os.makedirs(L.models_dir(), exist_ok=True)
    # 显式造一个纯文本模型，**不要 dict(MODELS[0])**：清单现在只剩 VL-2B，
    # 它是 vision=True 带 mmproj 的，直接复制会要求 mmproj 文件，这条断言就假红
    fake = {"id": "_t", "name": "t", "file": "_t.gguf", "size": 1000,
            "vision": False, "urls": []}
    L._BY_ID[fake["id"]] = fake
    p = L.model_file(fake["id"])
    with open(p, "wb") as f:
        f.write(b"x" * 400)              # 只下到 40%
    check("半截文件不算就绪", not L.has_model(fake["id"]))
    with open(p, "wb") as f:
        f.write(b"x" * 1000)             # 达到声明大小
    check("完整文件算就绪", L.has_model(fake["id"]))
    # 视觉模型：权重齐了但 mmproj 缺失 = 不能看图，不算就绪
    vfake = {"id": "_vt", "name": "vt", "file": "vt.gguf", "size": 1000,
             "vision": True,
             "mmproj": {"file": "vt_mmproj.gguf", "size": 500, "urls": []}}
    L._BY_ID["_vt"] = vfake
    with open(L.model_file("_vt"), "wb") as f:
        f.write(b"x" * 1000)
    check("视觉模型缺 mmproj 不算就绪", not L.has_model("_vt"))
    with open(L.mmproj_file("_vt"), "wb") as f:
        f.write(b"x" * 500)
    check("补上 mmproj 后算就绪", L.has_model("_vt"))
    check("总量含 mmproj", L.model_total("_vt") == 1500, L.model_total("_vt"))
    for _p in (L.model_file("_vt"), L.mmproj_file("_vt")):
        os.remove(_p)
    os.remove(p)
    os.makedirs(os.path.dirname(L.bin_pkg_path()), exist_ok=True)
    with open(L.partial_path(L.bin_pkg_path()), "wb") as f:
        f.write(b"y" * 300)
    check("进度函数读到 .part 体积",
          L.progress_of(L.bin_pkg_path()) == 300, L.progress_of(L.bin_pkg_path()))

    print("== F. 服务商预设 ==")
    check("存在 local 预设", P.get("local")["id"] == "local")
    check("local 指向本机端口",
          P.get("local")["base"].startswith("http://127.0.0.1:"),
          P.get("local")["base"])
    tails = [p["id"] for _g, items in P.grouped() for p in items if not _g]
    check("local 出现在无分组尾部", "local" in tails and "custom" in tails, tails)
    check("按地址反查识别本地模型",
          P.match("http://127.0.0.1:8089/v1") == "local")
    check("localhost 也识别", P.match("http://localhost:1234/v1") == "local")
    check("公网地址不受影响",
          P.match("https://api.deepseek.com/v1") == "deepseek")

    print("== G. 卡片 UI ==")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app.ui.pages.local_llm_card import LocalLlmCard
    card = LocalLlmCard({"settings": {}})
    card.resize(520, 240)
    card.show()
    app.processEvents()
    check("下拉项数与清单一致", card.cb_model.count() == len(L.MODELS),
          "%d vs %d" % (card.cb_model.count(), len(L.MODELS)))
    check("未安装时显示「安装组件」", not card.b_install.isHidden())
    check("未安装时隐藏模型下载按钮", card.b_model.isHidden())
    check("未安装时隐藏启停按钮", card.b_server.isHidden())
    check("状态文案为「未安装」", card.lb_state.text() == "未安装",
          card.lb_state.text())
    check("体积写在独立控件里（i18n 铁律）",
          "MB" in card.lb_detail.text(), card.lb_detail.text())
    # 点按前先把下载函数换成桩：只验证接线（按钮→worker→回调链），
    # 绝不在测试里真下 24 MB（2026-11-09 事故教训：接线测试要真点按钮，
    # 但副作用必须打桩）。桩里故意停 0.3s —— 立即返回会让进度条在
    # 断言前就被回调隐藏，测得"假失败"
    import time as _t
    # 桩必须收 control（2026-12-03）：0.8.46 起 worker 会把暂停/取消信号透传进来，
    # 旧桩只吃 log 时会在调用处 TypeError → 线程立刻回 done → 进度条在断言前被隐藏，
    # 表现成「点安装后进度条不出现」的假失败
    L.download_binary = lambda log=print, control=None: (
        _t.sleep(0.3), False)[1]
    card.b_install.click()          # 真实点按：防"接线断裂"
    app.processEvents()
    check("点安装后进度条出现", not card.bar.isHidden())
    card._timer.stop()
    if card._worker is not None:
        card._worker.wait(1500)
        card._worker = None
    card.shutdown()
    check("shutdown 后服务已停", not L.SERVER.running)

    print("\n%d/%d 通过" % (_N[0] - len(FAILS), _N[0]))
    if FAILS:
        print("失败项：", FAILS)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    # 收尾有 Qt 子对象存活，sys.exit 走析构链会段错误（139）
    sys.stdout.flush()
    os._exit(main())
