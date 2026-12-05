# -*- coding: utf-8 -*-
"""官方模板库回归测试 — 2026-11-15

覆盖：slug 美化/标签 / 官方目录定位与去重 / 全量扫描不重复 / 模型提取（含子图）
/ 缺模型提示 / 检索排序（产品名优先、API 模板后置）/ 提示词兜底猜测 /
子图实例与内部节点双向同步 / 本地模板优先于官方。

不依赖真实 ComfyUI 安装：用临时目录造假模板；真实安装存在时额外跑一遍只读检查。
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import workflow_lib as wl

FAILS = []
_N = [0]


def check(name, ok, detail=""):
    _N[0] += 1
    print(("PASS " if ok else "FAIL ") + name
          + (("  [%s]" % (detail,)) if detail else ""))
    if not ok:
        FAILS.append(name)


# ---------------------------------------------------------------- 造假模板
def _node(nid, ntype, widgets, title=""):
    return {"id": nid, "type": ntype, "widgets_values": widgets, "title": title}


def _wf_clip(prompt="a red apple", neg="blurry", w=832, h=1216):
    """最普通的 CLIPTextEncode 工作流（对照组）"""
    return {
        "nodes": [
            _node(1, "CheckpointLoaderSimple", ["sd_xl_base.safetensors"]),
            _node(2, "CLIPTextEncode", [prompt]),
            _node(3, "CLIPTextEncode", [neg], title="Negative"),
            _node(4, "EmptyLatentImage", [w, h, 1]),
            _node(5, "KSampler", [1, 20, 7, "euler", "normal", 1.0]),
            _node(6, "VAEDecode", []),
            _node(7, "SaveImage", ["out/x"]),
        ],
        "links": [],
    }


def _wf_h3(prompt="cinematic dusk street, a silver-haired girl"):
    """官方 H3 模板的简化形态：提示词在 MiniMaxH3ImageToVideo 里，且包了子图"""
    sg_id = "aaaa-bbbb-cccc"
    return {
        "nodes": [
            _node(10, "SaveVideo", ["video/h3", "auto", "auto"]),
            _node(11, "MarkdownNote", ["## MiniMax H3\n\n" + "note " * 40]),
            _node(12, sg_id, [prompt]),          # 子图实例（暴露出来的参数副本）
        ],
        "links": [],
        "definitions": {"subgraphs": [{
            "id": sg_id, "name": "Image to Video (MiniMax H3)",
            "nodes": [
                _node(20, "UNETLoader",
                      ["minimax_h3_fl2va_pruned_w4a8_mixed.safetensors", "default"]),
                _node(21, "CLIPLoader",
                      ["qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", "minimax"]),
                _node(22, "VAELoader",
                      ["minimax_h3_lightvae_lite_vae_int8_convrot.safetensors"]),
                _node(23, "LoraLoaderModelOnly",
                      ["minimax_h3_DMAD_4step_full_lora_avg_rank_39_bf16.safetensors", 1]),
                _node(24, "MiniMaxH3ImageToVideo",
                      ["vaporwave title sequence, pink and blue gradient"]),
                _node(25, "PrimitiveInt", [20, "fixed"]),
            ],
            "links": [],
        }]},
    }


def _write(dirpath, name, data):
    p = os.path.join(dirpath, name)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return p


# ---------------------------------------------------------------- A. 命名与标签
def part_a(tmp):
    print("== A. slug 美化与标签 ==")
    t = wl._pretty_title("video_minimax_h3_t2v")
    check("slug 变成人话", t == "Video MiniMax H3 T2V", t)
    check("带数字的词保持原样",
          wl._pretty_title("3d_hunyuan3d_image_to_model") ==
          "3D Hunyuan3d Image to Model")
    # 2026-12：官方把 Wan2.2 写成 wan2_2，旧美化会拆成「Wan2 2」，用户看不懂
    check("版本号还原成小数点（Wan2.2）",
          wl._pretty_title("video_wan2_2_14B_t2v") == "Video Wan2.2 14B T2V",
          wl._pretty_title("video_wan2_2_14B_t2v"))
    check("三段版本号也不丢",
          wl._pretty_title("video_wan2_2_1_14B_i2v") == "Video Wan2.2.1 14B I2V",
          wl._pretty_title("video_wan2_2_1_14B_i2v"))
    check("品牌前缀 + 版本号（SD3.5）",
          wl._pretty_title("sd3_5_txt2img") == "SD3.5 Txt2img",
          wl._pretty_title("sd3_5_txt2img"))
    check("数字不在词尾时不合并（image_2_video）",
          wl._pretty_title("image_2_video") == "Image 2 Video",
          wl._pretty_title("image_2_video"))
    tags = wl._slug_tags("video_minimax_h3_t2v")
    check("t2v 映射成文生视频", "文生视频" in tags, tags)
    check("h3 映射成 MiniMax H3", "MiniMax H3" in tags, tags)
    check("无声明的 slug 不产生标签", wl._slug_tags("abc_def") == [])


# ---------------------------------------------------------------- B. 模型提取
def part_b(tmp):
    print("== B. 模型提取（含子图） ==")
    m = wl.models_of(_wf_clip())
    check("checkpoints 归到 checkpoints",
          m.get("checkpoints") == ["sd_xl_base.safetensors"], m)
    m2 = wl.models_of(_wf_h3())
    check("穿透子图找到扩散模型",
          "minimax_h3_fl2va_pruned_w4a8_mixed.safetensors"
          in (m2.get("diffusion_models") or []), m2)
    check("CLIPLoader → text_encoders",
          "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"
          in (m2.get("text_encoders") or []))
    check("VAELoader → vae",
          any("lightvae" in x for x in (m2.get("vae") or [])))
    check("LoRA → loras",
          any("DMAD" in x for x in (m2.get("loras") or [])))
    check("同名文件不在「其他」里重复出现",
          all(x not in (m2.get("其他") or [])
              for k, v in m2.items() if k != "其他" for x in v))


# ---------------------------------------------------------------- C. 缺模型提示
def part_c(tmp):
    print("== C. 缺模型提示 ==")
    tpl = {"models": {"diffusion_models": ["a.safetensors", "b.safetensors"],
                      "vae": ["c.safetensors"]}}
    miss = wl.missing_models(tpl, {"a.safetensors": set()})
    check("按已装清单判定", [m["ok"] for m in miss] == [True, False, False], miss)
    note = wl.model_note(tpl, miss)
    check("提示里带文件名", "b.safetensors" in note)
    check("提示里带目标目录", "models/diffusion_models" in note)
    check("提示里报缺几个", "缺 2/3" in note, note.splitlines()[0])
    ok_note = wl.model_note(tpl, [dict(m, ok=True) for m in miss])
    check("全都在位时说已就位", "已全部就位" in ok_note, ok_note)


# ---------------------------------------------------------------- D. 扫描与去重
def part_d(tmp):
    print("== D. 官方目录定位与扫描 ==")
    # 按真实布局造：整合包的模板包在 <ComfyUI>/../python/Lib/site-packages 下
    sp = os.path.join(tmp, "python", "Lib", "site-packages")
    off = os.path.join(sp, "comfyui_workflow_templates_json", "templates")
    bp = os.path.join(tmp, "ComfyUI", "blueprints")
    os.makedirs(off)
    os.makedirs(bp)
    _write(off, "video_minimax_h3_t2v.json", _wf_h3())
    _write(off, "image_flux3_klein_t2i.json", _wf_clip("flux"))
    _write(off, "api_bfl_flux_pro_t2i.json", _wf_clip("api flux"))
    _write(off, "not_a_workflow.json", [1, 2, 3])       # 数组格式：必须跳过
    _write(bp, "Image to Video (MiniMax H3).json", _wf_h3())
    comfy = os.path.join(tmp, "ComfyUI")

    roots = wl.official_roots(comfy, "")
    names = [os.path.basename(d) for d, _k in roots]
    check("blueprints 被收进来", roots and roots[0][1] == "blueprint", names)
    check("pip 模板目录被收进来", any(n == "templates" for n in names), names)

    # 实例 python 与共享 python 指向同一份包时不能收两遍
    roots2 = wl.official_roots(comfy, os.path.join(tmp, "python", "python.exe"))
    off_cnt = sum(1 for _d, k in roots2 if k == "official")
    check("同一模板包不会收两份", off_cnt == 1, off_cnt)

    tpls = wl.scan(comfy, include_official=True, use_cache=False)
    check("数组格式的 json 被跳过", all(t["name"] != "not_a_workflow.json" for t in tpls))
    check("官方模板打上 source=official",
          any(t["source"] == "official" for t in tpls))
    check("blueprint 有独立 source",
          any(t["source"] == "blueprint" for t in tpls))
    names_all = [t["name"] for t in tpls]
    check("没有重复条目", len(names_all) == len(set(names_all)),
          [n for n in names_all if names_all.count(n) > 1][:3])


# ---------------------------------------------------------------- E. 检索排序
def part_e(tmp):
    print("== E. 检索排序 ==")
    tpls = [
        {"name": "video_wan2_2_14B_t2v.json", "title": "Video Wan2 2 14B t2v",
         "tags": ["文生视频", "视频"], "class_types": [], "models": {},
         "slots": [], "source": "official", "mtime": 0},
        {"name": "video_minimax_h3_t2v.json", "title": "Video MiniMax H3 T2V",
         "tags": ["文生视频", "MiniMax H3"], "class_types": [], "models": {},
         "slots": [], "source": "official", "mtime": 0},
        {"name": "api_minimax_h3_t2v.json", "title": "Api MiniMax H3 T2V",
         "tags": ["文生视频", "API 节点"], "class_types": [], "models": {},
         "slots": [], "source": "official", "mtime": 0},
    ]
    hits = wl.search(tpls, "h3 文生视频", limit=3)
    check("产品名压过用途标签", hits[0]["name"] == "video_minimax_h3_t2v.json",
          [h["name"] for h in hits])
    check("API 模板排在最后", hits[-1]["name"] == "api_minimax_h3_t2v.json",
          [h["name"] for h in hits])
    hits2 = wl.search(tpls, "文生视频", limit=3)
    check("只提用途时不把 api 顶上来",
          hits2[0]["name"] != "api_minimax_h3_t2v.json",
          [h["name"] for h in hits2])


# ---------------------------------------------------------------- F. 提示词槽位
def part_f(tmp):
    print("== F. 提示词兜底与子图同步 ==")
    wf = _wf_h3()
    tpl = wl.describe(_write(tmp, "h3.json", wf), source="official")
    proles = [s for s in tpl["slots"] if s["role"] == "prompt"]
    check("认得出 H3 合成节点里的提示词", len(proles) == 1,
          [(s["role"], str(s["value"])[:20]) for s in tpl["slots"]])
    check("认出来的是子图内部那个",
          proles and proles[0]["scope"] == "aaaa-bbbb-cccc", proles)

    new, applied, warns = wl.apply_edits(wf, {"prompt": "雨夜霓虹街头"})
    check("改写成功", bool(applied) and not warns, (applied, warns))
    check("结构指纹未变",
          wl.structure_sig(wf) == wl.structure_sig(new))
    inner = new["definitions"]["subgraphs"][0]["nodes"]
    check("子图内部节点已更新",
          inner[4]["widgets_values"][0] == "雨夜霓虹街头")
    check("主图子图实例同步更新",
          new["nodes"][2]["widgets_values"][0] == "雨夜霓虹街头",
          new["nodes"][2]["widgets_values"][0])

    # 说明文本不能被当成提示词
    g = wl._guess_prompt_slot(_wf_h3())
    check("兜底跳过 MarkdownNote",
          g and "note note note" not in str(g["value"]), g and g["value"][:30])


# ---------------------------------------------------------------- G. 定位优先级
def part_g(tmp):
    print("== G. 模板定位 ==")
    comfy = os.path.join(tmp, "ComfyUI")
    wfd = os.path.join(comfy, "user", "default", "workflows")
    os.makedirs(wfd)
    off = os.path.join(tmp, "python", "Lib", "site-packages",
                       "comfyui_workflow_templates_json", "templates")
    _write(wfd, "same.json", _wf_clip("local one"))
    _write(off, "same.json", _wf_clip("official one"))
    f = wl.find_template("same.json", comfy, "")
    check("同名时本地优先", f.get("path", "").endswith(os.path.join("workflows", "same.json")), f)
    f2 = wl.find_template("image_flux3_klein_t2i.json", comfy, "")
    check("本地没有时落到官方", f2.get("source") == "official", f2)
    check("找不到时返回空", wl.find_template("nope.json", comfy, "") == {})


# ---------------------------------------------------------------- H. 真实安装
def part_h():
    print("== H. 真实安装（存在才跑） ==")
    comfy = r"F:\ComfyUI-aki-v3\ComfyUI"
    if not os.path.isdir(comfy):
        print("SKIP 本机没有 ComfyUI 安装目录")
        return
    import time
    t0 = time.time()
    roots = wl.official_roots(comfy, "")
    check("真实环境能定位官方模板目录", len(roots) >= 1, len(roots))
    tpls = wl.scan(comfy, include_official=True, use_cache=False)
    dt = time.time() - t0
    check("全量扫描 < 5 秒", dt < 5.0, "%.2fs / %d 个" % (dt, len(tpls)))
    # 同一个文件被扫两遍才是真 bug；用户自己的 workflow 和官方模板同名是允许的
    keys = [(t["name"], os.path.normcase(os.path.abspath(t["path"])))
            for t in tpls]
    check("真实环境无重复（同路径不重复收录）", len(keys) == len(set(keys)),
          len(keys) - len(set(keys)))
    h3 = next((t for t in tpls if t["name"] == "video_minimax_h3_t2v.json"), None)
    if h3:
        check("真实 H3 模板能抽出模型清单", bool(h3["models"]), h3["models"])
        hits = wl.search(tpls, "h3 文生视频", limit=3)
        check("真实库检索命中 H3", "minimax" in hits[0]["name"].lower(),
              [h["name"] for h in hits])


def main():
    with tempfile.TemporaryDirectory() as tmp:
        for fn in (part_a, part_b, part_c, part_d, part_e, part_f, part_g):
            fn(tmp)
    part_h()
    print("\n%d/%d 通过" % (_N[0] - len(FAILS), _N[0]))
    if FAILS:
        print("失败：", FAILS)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
