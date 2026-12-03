# -*- coding: utf-8 -*-
"""联网搜索回归测试 — 2026-11-15

全程离线：解析用假 HTML，网络层用桩替换。真机网络只在 T_WEB_LIVE=1 时跑
（沙箱/CI 里不该因为外网抖动红）。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import web_search as ws

FAILS = []
_N = [0]


def check(name, ok, detail=""):
    _N[0] += 1
    print(("PASS " if ok else "FAIL ") + name
          + (("  [%s]" % (detail,)) if detail else ""))
    if not ok:
        FAILS.append(name)


BING_HTML = """
<ol id="b_results">
<li class="b_algo" data-id iid=SERP.1>
  <h2><a href="https://docs.comfy.org/zh/installation" h="ID=1">
    ComfyUI &amp; 安装文档</a></h2>
  <div class="b_caption"><p class="b_lineclamp2">ComfyUI 是节点式的生成式 AI 界面，
    支持 Windows 与 Linux，需要独立显卡。</p></div>
</li>
<li class="b_algo">
  <h2><a href="https://cn.bing.com/redirect?x=1">Bing 自己</a></h2>
  <p>不该出现的内链。</p>
</li>
<li class="b_algo">
  <h2><a href="https://github.com/comfyanonymous/ComfyUI">GitHub 仓库</a></h2>
  <p>官方仓库，含 release 与 issue。</p>
</li>
</ol>
"""


def part_a():
    print("== A. 文本清洗 ==")
    check("去标签", ws._strip("<b>粗</b> 体") == "粗 体")
    check("反转义", ws._strip("a &amp; b &lt;c&gt;") == "a & b <c>")
    check("压空白", ws._strip("a\n\n   b\t c") == "a b c")


def part_b():
    print("== B. Bing 解析 ==")
    orig = ws._get
    ws._get = lambda *a, **k: BING_HTML
    try:
        res = ws.search("ComfyUI 安装", limit=5, engine="bing")
    finally:
        ws._get = orig
    check("解析成功", res["ok"] and res["engine"] == "bing")
    titles = [r["title"] for r in res["results"]]
    check("拿到标题", any("ComfyUI" in t for t in titles), titles)
    check("摘要带上", any("节点式" in r["snippet"] for r in res["results"]))
    check("过滤 bing 内链",
          all("bing.com" not in r["url"] for r in res["results"]),
          [r["url"] for r in res["results"]])
    check("limit 生效", len(res["results"]) <= 5)


def part_c():
    print("== C. 引擎顺序与降级 ==")
    calls = {"tavily": 0, "bing": 0, "ddg": 0}
    o_t, o_b, o_d = ws._tavily, ws._bing, ws._ddg

    def fake_tavily(*a, **k):
        calls["tavily"] += 1
        return [{"title": "T", "url": "https://t.example", "snippet": "s"}]

    def fake_bing(*a, **k):
        calls["bing"] += 1
        return [{"title": "B", "url": "https://b.example", "snippet": "s"}]

    def boom(*a, **k):
        calls["ddg"] += 1
        raise OSError("no net")

    ws._tavily, ws._bing, ws._ddg = fake_tavily, fake_bing, boom
    try:
        r1 = ws.search("q", tavily_key="k")
        check("有 Key 时用 Tavily", r1["engine"] == "tavily", r1.get("engine"))
        calls.update(tavily=0, bing=0, ddg=0)
        r2 = ws.search("q")                       # 无 Key → Bing
        check("无 Key 时退到 Bing", r2["engine"] == "bing", r2.get("engine"))
        check("退到 Bing 就不碰 Tavily", calls["tavily"] == 0, calls)
        ws._bing = lambda *a, **k: (_ for _ in ()).throw(OSError("blocked"))
        r3 = ws.search("q")
        check("Bing 挂了报友好错误",
              r3["ok"] is False and "所有搜索源都失败" in r3["error"],
              r3.get("error", "")[:40])
        check("错误里点名了失败引擎", "ddg" in r3["error"], r3["error"][:60])
    finally:
        ws._tavily, ws._bing, ws._ddg = o_t, o_b, o_d


def part_d():
    print("== D. 入参与边界 ==")
    check("空 query 明确失败", ws.search("  ")["ok"] is False)
    orig = ws._bing
    ws._bing = lambda *a, **k: []
    try:
        r = ws.search("q", engine="bing")
        check("无结果不算崩", r["ok"] is False and "无结果" in r["error"], r.get("error"))
    finally:
        ws._bing = orig
    orig2 = ws._bing
    ws._bing = lambda q, limit, timeout: [{"title": "x%d" % i,
                                           "url": "https://e/%d" % i,
                                           "snippet": ""} for i in range(limit)]
    try:
        r = ws.search("q", limit=99)
        check("limit 被夹到 10", len(r["results"]) == 10, len(r["results"]))
    finally:
        ws._bing = orig2


def part_e():
    print("== E. AI 工具接线 ==")
    from app import ai_tools
    names = [t["name"] for t in ai_tools.TOOLS]
    check("web_search 已注册", "web_search" in names)
    check("web_search 是只读工具（可缓存）", "web_search" in ai_tools.READONLY_TOOLS)
    sch = [t for t in ai_tools.schemas()
           if t["function"]["name"] == "web_search"][0]["function"]
    check("query 是必填项", "query" in sch["parameters"]["required"])
    check("描述里提醒别编", "不要凭记忆编" in sch["description"])
    import app.ai_skills as sk
    skills = {s["id"]: s for s in sk.list_skills()}
    check("有建工作流的技能", "workflow-build" in skills, list(skills))
    check("技能声明了 web_search",
          "web_search" in (skills.get("workflow-build") or {}).get("tools", []))
    check("排错技能也能搜",
          "web_search" in (skills.get("error-diagnosis") or {}).get("tools", []))
    only = sk.tools_for(["workflow-build"])
    check("勾技能后工具表收窄但含搜索",
          only is not None and "web_search" in only, only)


def part_f():
    print("== F. 真机网络（T_WEB_LIVE=1 才跑） ==")
    if os.environ.get("T_WEB_LIVE") != "1":
        print("SKIP 未设置 T_WEB_LIVE")
        return
    r = ws.search("ComfyUI 安装", limit=3, engine="bing")
    check("能连上 Bing", r["ok"], r.get("error", "")[:60])
    if r["ok"]:
        check("结果带真实 url", all(x["url"].startswith("http") for x in r["results"]))


def main():
    for fn in (part_a, part_b, part_c, part_d, part_e, part_f):
        fn()
    print("\n%d/%d 通过" % (_N[0] - len(FAILS), _N[0]))
    if FAILS:
        print("失败：", FAILS)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
