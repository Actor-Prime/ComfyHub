# -*- coding: utf-8 -*-
"""「模型明明有，还提示要下载」回归（2026-12-04 客户反馈）

客户截图：Qwen-Image-2.1 三件套明明已经在模型库/模型目录里，
工作流智能安装仍列出三行「✅ 可下载」并要用户下 3 个模型。

根因：workflow_scan.analyze_workflow 只从工作流里抽文件名，
**完全不看本机**；plan_from_scan 于是把所有引用都当「缺的」。
本用例锁死修好后的行为：
  1) 精确命中（同目录同文件名）→ 本地已有
  2) 宽松命中（分隔符不同：- _ . 差异）→ 本地已有，标 loose
  3) 子目录写法（diffusion_models/xxx）→ 按 basename 命中
  4) 实例模型目录（inst["models_dir"]）里的模型也算
  5) extra_model_paths.yaml 外挂库里的模型也算
  6) 实例级挂载根（mount_root）里的模型也算
  7) 0 字节空壳不算「已有」
  8) 计划层：present 的项不下发下载步骤（build_solve_queue 里没有它）
  9) UI 层：底部计数把「已就位」与「待下载」分开

用法：APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen \
      .venv_build/Scripts/python.exe tests/test_workflow_models_present.py
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL'}  {name}"
          + (f"  [{detail}]" if detail and not cond else ""))


from app import workflow_scan, installer, workflow_lib

TMP = tempfile.mkdtemp(prefix="wf_present_")


def make_inst(tag, models=None, extra_yaml=None):
    """造一个「内核目录 + models/<类别>/<文件>」的假实例"""
    base = os.path.join(TMP, tag)
    cp = os.path.join(base, "ComfyUI")
    os.makedirs(os.path.join(cp, "comfy_extras"), exist_ok=True)
    os.makedirs(os.path.join(cp, "models"), exist_ok=True)
    with open(os.path.join(cp, "pyproject.toml"), "w", encoding="utf-8") as f:
        f.write('[project]\nname = "comfyui"\nversion = "0.9.2"\n')
    for cat, fn in (models or []):
        d = os.path.join(cp, "models", cat)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, fn), "wb") as f:
            f.write(b"\0" * 4096)
    if extra_yaml:
        with open(os.path.join(cp, "extra_model_paths.yaml"), "w",
                  encoding="utf-8") as f:
            f.write(extra_yaml)
    return cp


def make_wf(tag, files, kind="diffusion_models"):
    """UI 格式工作流：UNETLoader + widgets_values=[文件名]"""
    p = os.path.join(TMP, tag + ".json")
    wf = {"nodes": [{"type": "UNETLoader", "widgets_values": [f]}
                    for f in files]}
    json.dump(wf, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    return p


M1 = "qwen_image_2.1_int8_convrot.safetensors"
M2 = "qwen3vl_8b_bf16_convrot.safetensors"
M3 = "qwen_image_2.1_vae_bf16.safetensors"

# ---------------- 1. 精确命中：本地有两个，缺一个 ----------------
cp1 = make_inst("a", models=[("diffusion_models", M1),
                             ("text_encoders", M2)])
wf1 = make_wf("wf1", [M1, M2, M3])
res1 = workflow_scan.analyze_workflow(cp1, wf1)
have1 = res1.get("models_have") or {}
check("1a 返回 models_have 字段", isinstance(have1, dict), type(have1).__name__)
check("1b 本地有的两个被标出", set(have1) == {M1, M2}, str(sorted(have1)))
check("1c 缺的那个没被标", M3 not in have1)
check("1d 精确命中 loose=False", have1.get(M1, {}).get("loose") is False,
      str(have1.get(M1)))
check("1e 命中路径指向真实文件",
      os.path.isfile(have1.get(M1, {}).get("at") or ""),
      have1.get(M1, {}).get("at"))

plan1 = installer.plan_from_scan(res1, resolve_online=False)
byf = {m["file"]: m for m in plan1["models"]}
check("1f 计划里 3 个模型都还在（能看见）", len(byf) == 3, str(sorted(byf)))
check("1g 已有的标 present 且不可下载",
      byf[M1].get("present") is True and byf[M1].get("downloadable") is False,
      str(byf[M1]))
check("1h 已有的状态写「本地已有」", "本地已有" in byf[M1]["status"],
      byf[M1]["status"])
check("1i 缺的仍是待下载", not byf[M3].get("present"), str(byf[M3]))

q1 = installer.build_solve_queue(plan1, include_models=True)
model_steps = [s for s in q1 if s.get("type") == "model_url"]
queued = {os.path.basename((s.get("content") or {}).get("path") or "")
          for s in model_steps}
check("1j 下载队列只含「真缺的」那一个",
      queued == {M3}, str(sorted(queued)))

# ---------------- 2. 宽松命中：分隔符不同 ----------------
cp2 = make_inst("b", models=[("diffusion_models",
                              "qwen-image-2.1-int8-convrot.safetensors")])
wf2 = make_wf("wf2", [M1])
res2 = workflow_scan.analyze_workflow(cp2, wf2)
h2 = (res2.get("models_have") or {}).get(M1) or {}
check("2a 分隔符不同也算已有", bool(h2), str(res2.get("models_have")))
check("2b 标 loose 并给出实际文件名",
      h2.get("loose") is True
      and h2.get("actual") == "qwen-image-2.1-int8-convrot.safetensors",
      str(h2))
plan2 = installer.plan_from_scan(res2, resolve_online=False)
check("2c 状态里说明文件名不同",
      "文件名略不同" in plan2["models"][0]["status"],
      plan2["models"][0]["status"])

# ---------------- 3. 工作流里带子目录 ----------------
cp3 = make_inst("c", models=[("unet", M3)])
wf3 = make_wf("wf3", ["diffusion_models/" + M3])
res3 = workflow_scan.analyze_workflow(cp3, wf3)
check("3a 子目录写法按 basename 命中",
      bool((res3.get("models_have") or {}).get("diffusion_models/" + M3)),
      str(res3.get("models_have")))

# ---------------- 4. 实例模型目录（models_dir 指向别处） ----------------
cp4 = make_inst("d")          # 内核目录下一个模型都没有
ext_root = os.path.join(TMP, "d", "MyModels")
os.makedirs(os.path.join(ext_root, "diffusion_models"), exist_ok=True)
with open(os.path.join(ext_root, "diffusion_models", M1), "wb") as f:
    f.write(b"\0" * 4096)
wf4 = make_wf("wf4", [M1])
res4a = workflow_scan.analyze_workflow(cp4, wf4)
check("4a 没传 models_dir 时不命中（确认这是真需要传的参数）",
      not (res4a.get("models_have") or {}), str(res4a.get("models_have")))
res4b = workflow_scan.analyze_workflow(cp4, wf4, models_dir=ext_root)
check("4b 传了 models_dir 才命中",
      bool((res4b.get("models_have") or {}).get(M1)),
      str(res4b.get("models_have")))

# ---------------- 5. extra_model_paths.yaml 外挂库 ----------------
cp5 = make_inst("e")
ext5 = os.path.join(TMP, "e", "shared")
os.makedirs(os.path.join(ext5, "text_encoders"), exist_ok=True)
with open(os.path.join(ext5, "text_encoders", M2), "wb") as f:
    f.write(b"\0" * 4096)
with open(os.path.join(cp5, "extra_model_paths.yaml"), "w",
          encoding="utf-8") as f:
    f.write("comfyui:\n    base_path: %s\n"
            "    text_encoders: text_encoders\n" % ext5)
wf5 = make_wf("wf5", [M2])
res5 = workflow_scan.analyze_workflow(cp5, wf5)
check("5a yaml 外挂库里的模型也算已有",
      bool((res5.get("models_have") or {}).get(M2)),
      str(res5.get("models_have")))

# ---------------- 6. 实例级挂载根 ----------------
cp6 = make_inst("f")
mr6 = os.path.join(TMP, "f", "MountRoot")
os.makedirs(os.path.join(mr6, "vae"), exist_ok=True)
with open(os.path.join(mr6, "vae", M3), "wb") as f:
    f.write(b"\0" * 4096)
wf6 = make_wf("wf6", [M3])
res6a = workflow_scan.analyze_workflow(cp6, wf6)
check("6a 没传 mount_root 时不命中", not (res6a.get("models_have") or {}))
res6b = workflow_scan.analyze_workflow(cp6, wf6, mount_root=mr6)
check("6b 传了 mount_root 才命中",
      bool((res6b.get("models_have") or {}).get(M3)),
      str(res6b.get("models_have")))

# ---------------- 7. 0 字节空壳不算已有 ----------------
cp7 = make_inst("g")
empty = os.path.join(cp7, "models", "diffusion_models", M1)
os.makedirs(os.path.dirname(empty), exist_ok=True)
open(empty, "wb").close()
wf7 = make_wf("wf7", [M1])
res7 = workflow_scan.analyze_workflow(cp7, wf7)
check("7a 0 字节文件不算已有（否则用户以为装好了、跑起来报错）",
      not (res7.get("models_have") or {}), str(res7.get("models_have")))

# ---------------- 8. local_hits / model_key 单元 ----------------
check("8a model_key 去扩展名与分隔符",
      workflow_lib.model_key("Qwen-Image_2.1 .INT8.safetensors")
      == workflow_lib.model_key("qwen_image_2.1_int8.SAFETENSORS"),
      workflow_lib.model_key("Qwen-Image_2.1 .INT8.safetensors"))
check("8b model_key 不把两个不同模型并成一个",
      workflow_lib.model_key("a_1000.safetensors")
      != workflow_lib.model_key("a_100.safetensors"))
check("8c 空文件名不炸", workflow_lib.model_key("") == "")
check("8d local_hits 传空列表返回空",
      workflow_lib.local_hits([], cp1) == {})

# ---------------- 9. UI 层计数（plan 层数据契约） ----------------
n_have = sum(1 for m in plan1["models"] if m.get("present"))
n_left = len(plan1["models"]) - n_have
check("9a 已就位 2 个、待下载 1 个", (n_have, n_left) == (2, 1),
      f"{n_have}/{n_left}")
check("9b present 项带 at 供 tooltip",
      bool(byf[M1].get("at")) and os.path.isfile(byf[M1]["at"]),
      byf[M1].get("at"))

# ---------------- 收尾 ----------------
ok = sum(1 for _n, c, _d in RESULTS if c)
bad = len(RESULTS) - ok
print(f"\n=== workflow models present: {ok}/{len(RESULTS)} 通过"
      + (f"，{bad} 失败" if bad else "") + " ===")
sys.stdout.flush()
import os as _os                                   # noqa: E402
_os._exit(0 if bad == 0 else 1)
