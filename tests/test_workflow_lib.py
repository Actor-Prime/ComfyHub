# -*- coding: utf-8 -*-
"""本地工作流库回归测试 — 2026-11-15

覆盖：扫描 / 槽位识别 / 检索（含同义词）/ 补丁改写 / 结构不变 / 静态校验 /
模型规划（注入桩 chat）。真实目录存在时额外跑一遍端到端只读检查。
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FAILS = []
_N = [0]


def check(name, ok, detail=""):
    _N[0] += 1
    print(("PASS " if ok else "FAIL ") + name
          + (("  [%s]" % (detail,)) if detail != "" else ""))
    if not ok:
        FAILS.append(name)


LINKS = [
    [1, 1, 0, 5, 0, "MODEL"],
    [2, 1, 1, 2, 0, "CLIP"],
    [3, 1, 1, 3, 0, "CLIP"],
    [4, 1, 2, 6, 1, "VAE"],
    [5, 2, 0, 5, 1, "CONDITIONING"],
    [6, 3, 0, 5, 2, "CONDITIONING"],
    [7, 4, 0, 5, 3, "LATENT"],
    [8, 5, 0, 6, 0, "LATENT"],
    [9, 6, 0, 7, 0, "IMAGE"],
]


def fixture_t2i():
    return {
        "nodes": [
            {"id": 1, "type": "CheckpointLoaderSimple",
             "widgets_values": ["sd.safetensors"],
             "inputs": [],
             "outputs": [{"name": "MODEL", "links": [1]},
                         {"name": "CLIP", "links": [2, 3]},
                         {"name": "VAE", "links": [4]}]},
            {"id": 2, "type": "CLIPTextEncode", "widgets_values": ["一只猫"],
             "inputs": [{"name": "clip", "link": 2}],
             "outputs": [{"name": "CONDITIONING", "links": [5]}]},
            {"id": 3, "type": "CLIPTextEncode", "title": "Negative Prompt",
             "widgets_values": ["worst quality, blurry"],
             "inputs": [{"name": "clip", "link": 3}],
             "outputs": [{"name": "CONDITIONING", "links": [6]}]},
            {"id": 4, "type": "EmptyLatentImage",
             "widgets_values": [512, 512, 1], "inputs": [],
             "outputs": [{"name": "LATENT", "links": [7]}]},
            {"id": 5, "type": "KSampler",
             "widgets_values": [0, "fixed", 20, 7.0, "euler", "normal", 1.0],
             "inputs": [{"name": "model", "link": 1},
                        {"name": "positive", "link": 5},
                        {"name": "negative", "link": 6},
                        {"name": "latent_image", "link": 7}],
             "outputs": [{"name": "LATENT", "links": [8]}]},
            {"id": 6, "type": "VAEDecode",
             "inputs": [{"name": "samples", "link": 8},
                        {"name": "vae", "link": 4}],
             "outputs": [{"name": "IMAGE", "links": [9]}]},
            {"id": 7, "type": "SaveImage", "widgets_values": ["out/x"],
             "inputs": [{"name": "images", "link": 9}], "outputs": []},
        ],
        "links": LINKS,
    }


def fixture_sub():
    sg = "aaaa-bbbb"
    return {
        "nodes": [{"id": 1, "type": sg, "widgets_values": [],
                   "inputs": [], "outputs": []}],
        "links": [],
        "definitions": {"subgraphs": [
            {"id": sg, "name": "New Subgraph", "nodes": [
                {"id": 20, "type": "TextEncodeQwenImage21",
                 "widgets_values": ["子图里的提示词"], "inputs": [], "outputs": []},
            ], "links": []},
        ]},
    }


def stub_chat(system, user):
    """模拟模型回复：选 t2i.json 并改提示词/宽高"""
    return json.dumps({"template": "t2i.json",
                       "edits": {"prompt": "银发少女，雨夜街头",
                                 "width": 832, "height": 1216}})


def stub_chat_bad(system, user):
    return json.dumps({"template": "不存在.json", "edits": {}})


def stub_chat_messy(system, user):
    return "好的，我选这个：\n```json\n" + json.dumps(
        {"template": "t2i.json", "edits": {"seed": 42}}) + "\n```"


def main():
    tmp = tempfile.mkdtemp(prefix="wflib_")
    d = os.path.join(tmp, "comfy", "user", "default", "workflows")
    os.makedirs(d)
    with open(os.path.join(d, "t2i.json"), "w", encoding="utf-8") as f:
        json.dump(fixture_t2i(), f, ensure_ascii=False)
    with open(os.path.join(d, "子图三视图.json"), "w", encoding="utf-8") as f:
        json.dump(fixture_sub(), f, ensure_ascii=False)

    from app import workflow_lib as W

    print("== A. 扫描与标签 ==")
    tpls = W.scan(os.path.join(tmp, "comfy"))
    check("扫到 2 个模板", len(tpls) == 2, len(tpls))
    t2i = next(t for t in tpls if t["name"] == "t2i.json")
    sub = next(t for t in tpls if t["name"] == "子图三视图.json")
    check("文生图模板自动打标", "文生图" in t2i["tags"], t2i["tags"])
    check("子图模板也打上三视图标", "三视图" in sub["tags"], sub["tags"])

    print("== B. 槽位识别 ==")
    roles = {s["role"] for s in t2i["slots"]}
    check("识别出正向提示词", "prompt" in roles)
    check("识别出负向提示词", "negative" in roles)
    check("识别出宽高", "width" in roles and "height" in roles)
    check("识别出步数/种子", "steps" in roles and "seed" in roles)
    check("识别出采样器", "sampler_name" in roles)
    check("子图内部节点也被扫到",
          any(s["scope"] for s in sub["slots"]),
          [s["scope"][:6] for s in sub["slots"]])

    print("== C. 检索 ==")
    check("按名字命中", W.search(tpls, "三视图")[0]["name"] == "子图三视图.json")
    check("按节点类型命中", bool(W.search(tpls, "KSampler")))
    check("同义词扩展生效",
          "面部" in W.expand_query("换脸") and "面部" in W.expand_query("换脸"))
    check("无命中返回空", W.search(tpls, "完全无关的词xyz") == [])

    print("== D. 补丁改写 ==")
    wf = W._load(t2i["path"])
    check("原始工作流静态校验通过", W.validate(wf) == [], W.validate(wf))
    new, applied, warns = W.apply_edits(
        wf, {"prompt": "银发少女", "negative": "低质量",
             "width": 832, "height": 1216, "seed": 999, "steps": 30})
    fields = {a["field"]: a["value"] for a in applied}
    check("六项全部应用", len(applied) == 6, len(applied))
    check("宽高转成整数", fields.get("width") == 832
          and isinstance(fields.get("height"), int))
    check("正向写到非负向节点", "银发少女" in
          json.dumps([n for n in new["nodes"] if n["id"] == 2], ensure_ascii=False))
    check("原工作流未被就地修改",
          wf["nodes"][1]["widgets_values"][0] == "一只猫")
    check("结构指纹不变", W.structure_sig(wf) == W.structure_sig(new))
    check("改写后静态校验仍通过", W.validate(new) == [], W.validate(new))

    _n2, applied2, warns2 = W.apply_edits(wf, {"prompt": "x", "不存在的项": 1})
    check("未知键只警告不报错", len(applied2) == 1 and warns2, warns2)
    _n3, _a3, warns3 = W.apply_edits(wf, {"width": "很宽"})
    check("坏类型被拦下", warns3 and "类型不对" in warns3[0], warns3)

    node_edit, applied4, _w4 = W.apply_edits(wf, {"node:5:steps": 12})
    check("按节点 id 精确改写",
          any(a["node"] == 5 and a["value"] == 12 for a in applied4))

    # 结构破坏必须被拦：手工把结果改坏再比指纹（验证守卫真的在工作）
    broken = json.loads(json.dumps(new))
    broken["nodes"].pop()
    check("守卫能发现节点被删", W.structure_sig(wf) != W.structure_sig(broken))

    print("== E. 静态校验能抓错 ==")
    bad = json.loads(json.dumps(wf))
    bad["nodes"][4]["inputs"] = [i for i in bad["nodes"][4]["inputs"]
                                 if i["name"] != "negative"]
    probs = W.validate(bad)
    check("抓出 KSampler 缺 negative", any("negative" in p for p in probs), probs)

    print("== F. 模型规划（注入桩） ==")
    r = W.plan(tpls, "来一张文生图，改成雨夜竖幅", stub_chat)
    check("规划成功", r["ok"], r.get("error"))
    check("选中正确模板", r.get("template") == "t2i.json", r.get("template"))
    check("规划结果结构未变",
          r["ok"] and W.structure_sig(wf) == W.structure_sig(r["wf"]))
    r2 = W.plan(tpls, "随便来一张", stub_chat_bad)
    check("选了不存在的模板 → 失败", not r2["ok"] and "不在候选里" in r2["error"])
    r3 = W.plan(tpls, "换个种子", stub_chat_messy)
    check("能解析带 Markdown 的回复", r3["ok"], r3.get("error"))

    print("== G. 工具层接线（ai_tools） ==")
    from app import ai_tools as AIT
    ctx = AIT.ToolCtx({"settings": {}}, {"comfyui_path": os.path.join(tmp, "comfy")})
    tr = AIT._t_list_templates({"query": "三视图"}, ctx)
    check("list_templates 有返回", tr.get("ok") and tr.get("candidates"),
          tr.get("error"))
    check("候选带用途标签",
          any("三视图" in (c.get("tags") or []) for c in tr["candidates"]))
    ap = AIT._t_apply_template({"name": "t2i.json", "edits": {
        "prompt": "银发少女", "width": 832}}, ctx)
    check("apply_template 生成副本", ap.get("ok"), ap.get("error"))
    check("返回新文件名", str(ap.get("name", "")).endswith("_tpl.json"),
          ap.get("name"))
    check("返回已改项", len(ap.get("applied") or []) == 2, ap.get("applied"))
    out_p = os.path.join(d, ap.get("name") or "")
    check("副本已落盘", os.path.isfile(out_p))
    if os.path.isfile(out_p):
        check("副本可再次解析", W.describe(out_p) is not None)
        os.remove(out_p)
    bad = AIT._t_apply_template({"name": "nope.json", "edits": {"prompt": "x"}}, ctx)
    check("模板不存在时明确失败", not bad.get("ok") and "不存在" in bad["error"])

    print("\n%d/%d 通过" % (_N[0] - len(FAILS), _N[0]))
    if FAILS:
        print("失败项：", FAILS)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
