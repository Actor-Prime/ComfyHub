# -*- coding: utf-8 -*-
"""模型镜像端点可配置化（2026-11-16）

背景：HF 下载端点此前硬编码在五处（model_store / component_packs /
local_llm / tools / bootstrap 白名单），用户换自建反代或公司内网镜像
只能改代码重编译。现在收敛到 app.mirror，设置页开放填写。

守这些点：
    A. 规范化：无协议补全、去尾斜杠、保留路径前缀；query/fragment/非 http 一律拒
    B. 端点改动要传导到所有消费方（搜索/下载地址、组件包、本地模型）
    C. 改写幂等：端点就是默认时，rewrite 前后必须逐字相同
    D. 白名单联动：自定义端点要进宽松 SSL 名单与分段并发名单，
       否则换完端点反而更慢更脆（自签证书过期会直接下不动）
    E. 官方域名不进加速名单：它该严格校验 + 单连接
    F. i18n：新增短语必须能查到英文，否则英文模式漏译

用法：.venv_build/Scripts/python.exe tests/test_mirror_endpoint.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FAILED = []


def check(name, ok, detail=""):
    if ok:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s  %s" % (name, detail))
        FAILED.append(name)


def test_normalize():
    print("[A] 规范化")
    from app import mirror as m
    check("无协议自动补 https", m.normalize("hf-mirror.com") == "https://hf-mirror.com")
    check("去掉尾斜杠", m.normalize("https://hf-mirror.com/") == "https://hf-mirror.com")
    check("保留路径前缀（反代常带前缀）",
          m.normalize("https://my.proxy/hf/") == "https://my.proxy/hf")
    check("带端口保留", m.normalize("https://my.corp.local:8443/hf")
          == "https://my.corp.local:8443/hf")
    check("拒绝 query（拼接会错位）", m.normalize("https://x.com/a?q=1") == "")
    check("拒绝 fragment", m.normalize("https://x.com/a#frag") == "")
    check("拒绝非 http 协议", m.normalize("ftp://x.com") == "")
    check("拒绝空主机", m.normalize("https://") == "")
    check("空输入返回空串", m.normalize("") == "")
    check("None 不炸", m.normalize(None) == "")


def test_validate():
    print("[A] 校验")
    from app import mirror as m
    ok, norm, err = m.validate("")
    check("留空 = 用默认", ok and norm == m.DEFAULT_ENDPOINT and err == "")
    ok, norm, err = m.validate("hf-mirror.com")
    check("无协议算合法", ok and norm == "https://hf-mirror.com")
    ok, norm, err = m.validate("ftp://x")
    check("坏地址要报错", (not ok) and bool(err))
    ok, norm, err = m.validate("https://x.com/a?q=1")
    check("带 query 要报错", (not ok) and bool(err))


def test_endpoint_rw():
    print("[A] 端点读写")
    from app import mirror as m
    try:
        got = m.set_endpoint("https://my.corp.local:8443/hf")
        check("set_endpoint 返回规范值", got == "https://my.corp.local:8443/hf")
        check("endpoint 反映新值", m.endpoint() == "https://my.corp.local:8443/hf")
        check("is_custom 为真", m.is_custom())
        check("is_default 为假", not m.is_default())
        check("is_official 为假", not m.is_official())
        m.set_endpoint("https://huggingface.co")
        check("官方端点判定正确", m.is_official())
        check("官方端点不是默认镜像", not m.is_default())
        check("官方端点不该被标成「默认」", m.is_custom())
    finally:
        m.set_endpoint("")
    check("清空后回落默认", m.endpoint() == m.DEFAULT_ENDPOINT)
    check("清空后 is_default 为真", m.is_default())
    check("清空后 is_custom 为假", not m.is_custom())


def test_url_build():
    print("[A] 地址构造")
    from app import mirror as m
    try:
        m.set_endpoint("https://my.corp.local/hf")
        check("hf_url 拼完整直链",
              m.hf_url("a/b", "c/d.gguf")
              == "https://my.corp.local/hf/a/b/resolve/main/c/d.gguf")
        check("hf_url 只给仓库时不带 resolve", m.hf_url("a/b") == "https://my.corp.local/hf/a/b")
        check("api_url 正常", m.api_url("api/models?limit=1")
              == "https://my.corp.local/hf/api/models?limit=1")
    finally:
        m.set_endpoint("")


def test_rewrite():
    print("[C] 改写幂等")
    from app import mirror as m
    official = "https://huggingface.co/a/b/resolve/main/x.gguf"
    default_mirror = "https://hf-mirror.com/a/b/resolve/main/x.gguf"
    github = "https://github.com/x/y.zip"
    try:
        # 默认端点下：官方链接要改写到镜像（这正是镜像替换的核心目的，
        # 用户没梯子时贴官方链接就得自动掰过来），已经是镜像的必须逐字不变
        check("默认端点下 HF 链接改写到默认镜像",
              m.rewrite(official) == default_mirror)
        check("默认端点下镜像链接逐字不变（幂等）",
              m.rewrite(default_mirror) == default_mirror)
        check("非 HF 链接不动", m.rewrite(github) == github)
        check("空串不炸", m.rewrite("") == "")

        m.set_endpoint("https://my.corp.local/hf")
        check("自定义端点下 HF 链接被改写",
              m.rewrite(official) == "https://my.corp.local/hf/a/b/resolve/main/x.gguf")
        check("自定义端点下默认镜像链接也被改写（模式表里写的是默认镜像）",
              m.rewrite(default_mirror) == "https://my.corp.local/hf/a/b/resolve/main/x.gguf")
        check("自定义端点下 GitHub 链接仍不动", m.rewrite(github) == github)
        check("改写后不带双斜杠", "//" not in m.rewrite(official).replace("https://", ""))

        m.set_endpoint("https://huggingface.co")
        check("官方端点下 HF 链接逐字不变（幂等）", m.rewrite(official) == official)
        check("官方端点下镜像链接掰回官方", m.rewrite(default_mirror) == official)
    finally:
        m.set_endpoint("")


def test_extra_hosts():
    print("[E] 白名单追加范围")
    from app import mirror as m
    try:
        m.set_endpoint("https://my.corp.local:8443/hf")
        check("自定义端点返回 host", m.extra_hosts() == ("my.corp.local",))
        m.set_endpoint("https://huggingface.co")
        check("官方域名不进加速名单", m.extra_hosts() == ())
    finally:
        m.set_endpoint("")
    check("默认端点不重复追加（名单里本来就有）", m.extra_hosts() == ())


def test_whitelist_link():
    print("[D] 白名单联动")
    from app import mirror as m
    from app import bootstrap
    try:
        m.set_endpoint("https://my.corp.local/hf")
        hosts = bootstrap._proxy_hosts()
        check("自定义端点进宽松 SSL 名单", "my.corp.local" in hosts)
        check("内置加速域名不丢", "hf-mirror.com" in hosts)
        check("自定义端点走宽松 SSL",
              bootstrap._ssl_ctx_for("https://my.corp.local/hf/x.gguf") is not None)
        check("自定义端点认分段并发",
              bootstrap._threaded_ok("https://my.corp.local/hf/a/resolve/main/x.gguf"))
    finally:
        m.set_endpoint("")
    check("默认端点仍走宽松 SSL",
          bootstrap._ssl_ctx_for("https://hf-mirror.com/x.gguf") is not None)
    check("默认端点仍认分段并发", bootstrap._threaded_ok("https://hf-mirror.com/x.gguf"))
    check("GitHub 不认分段并发", not bootstrap._threaded_ok("https://codeload.github.com/x/y.zip"))


def test_consumers():
    print("[B] 消费方传导")
    from app import mirror as m
    from app import model_store, component_packs, local_llm
    try:
        m.set_endpoint("https://my.corp.local/hf")
        check("搜索/下载地址跟着换", model_store.base_url() == "https://my.corp.local/hf")
        packs = component_packs._ms_urls("a/b", "c/d.gguf")
        check("组件包兜底源跟着换", packs[-1] == "https://my.corp.local/hf/a/b/resolve/main/c/d.gguf")
        check("组件包 ModelScope 源不动", packs[0].startswith("https://modelscope.cn/"))
        got = local_llm._endpoint_urls(["https://hf-mirror.com/u/r/resolve/main/m.gguf",
                                        "https://github.com/x/y.zip"])
        check("本地模型地址跟着换", got[0] == "https://my.corp.local/hf/u/r/resolve/main/m.gguf")
        check("本地模型的 GitHub 源不动", got[1] == "https://github.com/x/y.zip")
    finally:
        m.set_endpoint("")
    check("默认下搜索地址回落", model_store.base_url() == m.DEFAULT_ENDPOINT)


def test_save_label():
    print("[G] 保存提示")
    from app.ui.pages.settings_page import SettingsPage
    label = SettingsPage._SAVE_LABELS.get("hf_endpoint")
    check("改动确认框能叫出名字", bool(label and label.strip()))


def test_i18n():
    print("[F] i18n 词表")
    from app.i18n import _EN
    need = ["模型镜像端点:", "测试", "留空用默认镜像；可填自建反代或公司内网镜像",
            "当前生效", "保存后生效", "正在测试", "（默认）", "可用",
            "地址格式不对", "地址格式不对，要像 https://hf-mirror.com 这样",
            "连接超时（网络不通或地址有误）", "证书校验失败",
            "域名解析失败（地址拼错了？）", "连接被拒绝（端口/服务没起？）"]
    miss = [k for k in need if k not in _EN]
    check("新增短语全部有英文", not miss, "缺: %s" % miss)
    # 译文必须非空且不等于原文（等于原文说明填了空值糊弄过去）
    same = [k for k in need if k in _EN and _EN[k].strip() == k]
    check("译文不是原样抄一遍", not same, "同值: %s" % same)


def test_ui():
    print("[H] 设置页控件")
    from PySide6.QtWidgets import QApplication
    from app import mirror as m
    from app.ui.pages.settings_page import SettingsPage
    app = QApplication.instance() or QApplication([])
    # 先把端点钉成默认：否则这一步会去读本机真实配置，断言就随用户环境漂移
    m.set_endpoint("")
    cfg = {"version": 1, "instances": [], "last_instance_id": "", "settings": {}}
    p = SettingsPage(cfg, mainwin=None)
    app.processEvents()
    check("输入框存在", hasattr(p, "ed_hf"))
    check("测试按钮存在", hasattr(p, "b_hf_test"))
    check("状态行存在", hasattr(p, "lb_hf"))
    check("placeholder 是纯短语（不含地址，否则 i18n 查不到）",
          "https://" not in p.ed_hf.placeholderText())
    txt = p.lb_hf.text()
    check("初始显示当前生效端点", bool(txt) and "hf-mirror.com" in txt, txt)

    p.ed_hf.setText("https://my.corp.local/hf")
    app.processEvents()
    check("改输入后提示保存后生效", "保存后生效" in p.lb_hf.text(), p.lb_hf.text())
    p.ed_hf.setText("")
    app.processEvents()
    check("清空后回到默认提示", "hf-mirror.com" in p.lb_hf.text(), p.lb_hf.text())


if __name__ == "__main__":
    print("=== test_mirror_endpoint ===")
    for fn in (test_normalize, test_validate, test_endpoint_rw, test_url_build,
               test_rewrite, test_extra_hosts, test_whitelist_link,
               test_consumers, test_save_label, test_i18n, test_ui):
        try:
            fn()
        except Exception as e:
            import traceback
            traceback.print_exc()
            check(fn.__name__ + " 抛异常", False, repr(e))
    print()
    if FAILED:
        print("FAILED (%d): %s" % (len(FAILED), ", ".join(FAILED)))
        sys.exit(1)
    print("all green")
