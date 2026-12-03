# -*- coding: utf-8 -*-
"""工具台「先选工作流再生成」+ 模型缺失处理（offscreen，桩 AI 零网络）

解决的问题（2026-12-03 客户提问）：
  工具台是基于工作流的，工作流又依赖模型；老流程只看一句描述，AI 会自己
  臆想节点和模型名 → 生成的台子在真机上必然跑不起来。
  新流程 = 选一份跑通过的工作流当**事实**喂给 AI，缺的模型原样写进
  config.json / registry，界面负责说清「缺哪个、放哪个目录」。

覆盖：
1. build_system_prompt：绑工作流时追加硬约束段，不绑时保持原样
2. build_user：带节点构成、模型清单、槽位
3. workflow_context：模型齐全 / 缺模型 / 未核对三种状态与文案
4. generate：绑定工作流 → bench["workflow"] 记录 requires 与 missing；
   缺模型不阻断生成；空描述 + 工作流 → 用默认描述走通；
   空描述 + 无工作流 → 人话报错（老行为不变）

用法：APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen python tests/test_toolbench_wf.py
"""
import json
import os
import sys
import tempfile
from contextlib import contextmanager

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS  " if cond else "FAIL  ") + name
          + (f"  [{detail}]" if detail and not cond else ""))


from app import toolbench_gen as GEN            # noqa: E402
from app import toolbench_registry as REG       # noqa: E402

_TMP = tempfile.mkdtemp(prefix="tbwf_")
REG.root = lambda: os.path.join(_TMP, "toolbenches")

# ---- 假实例：造一个 ComfyUI 目录，只放两个模型（第三个故意不放） ----
CP = os.path.join(_TMP, "ComfyUI")
for sub, fn in (("diffusion_models", "krea2_turbo.safetensors"),
                ("text_encoders", "qwenvl_4b.safetensors")):
    d = os.path.join(CP, "models", sub)
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, fn), "wb").close()
INST = {"id": "inst_wf", "name": "本机实例", "comfyui_path": CP}

TPL = {
    "name": "krea2_t2i.json",
    "title": "Krea2 文生图",
    "path": os.path.join(CP, "user", "default", "workflows", "krea2_t2i.json"),
    "node_count": 8,
    "class_types": ["UNETLoader", "CLIPLoader", "VAELoader", "CLIPTextEncode",
                    "EmptyLatentImage", "KSampler", "VAEDecode", "SaveImage"],
    "models": {"diffusion_models": ["krea2_turbo.safetensors"],
               "text_encoders": ["qwenvl_4b.safetensors"],
               "vae": ["krea2_vae.safetensors"]},
    "slots": [{"role": "prompt", "class_type": "CLIPTextEncode", "value": "a cat"},
              {"role": "width", "class_type": "EmptyLatentImage", "value": 1024}],
    "tags": ["文生图"],
}

# =====================================================================
print("== [1] 提示词 ==")
base = GEN.build_system_prompt()
bound = GEN.build_system_prompt({"name": "x"})
check("1a 不绑工作流时不含硬约束段", "本次绑定工作流" not in base, base[:80])
check("1b 绑工作流时含硬约束段", "本次绑定工作流" in bound)
check("1c 硬约束里明确禁止臆想模型", "不许替换" in bound or "臆想" in bound)
check("1d 基础规范仍在（九端点契约）", "/api/generate" in bound and "/api/task" in bound)

ctx = GEN.workflow_context(TPL, INST)
user = GEN.build_user("做个出图台", 8771, INST, ctx)
check("2a user 含工作流标题", "Krea2 文生图" in user, user[:200])
check("2b user 含节点构成", "UNETLoader" in user and "KSampler" in user)
check("2c user 含已就位模型", "krea2_turbo.safetensors" in user)
check("2d user 含缺失模型与目标目录",
      "krea2_vae.safetensors" in user and "models/vae" in user)
check("2e user 含可替换槽位", "prompt" in user and "a cat" in user)

# =====================================================================
print("\n== [2] workflow_context ==")
check("3a 节点数透传", ctx["node_count"] == 8, ctx.get("node_count"))
check("3b 已核对（有实例目录）", ctx["checked"] is True)
reqs = {r["file"]: r for r in ctx["requires"]}
check("3c 已装模型 ok=True",
      reqs["krea2_turbo.safetensors"]["ok"] is True, reqs)
check("3d 缺模型 ok=False",
      reqs["krea2_vae.safetensors"]["ok"] is False, reqs)
check("3e missing 只收缺的",
      [m["file"] for m in ctx["missing"]] == ["krea2_vae.safetensors"],
      ctx["missing"])
check("3f 缺模型带目标目录",
      ctx["missing"] and ctx["missing"][0]["dir"] == "vae", ctx["missing"])

no_inst = GEN.workflow_context(TPL, None)
check("3g 没实例 → 未核对不谎报缺",
      no_inst["checked"] is False
      and all(r["ok"] is None for r in no_inst["requires"]),
      [r["ok"] for r in no_inst["requires"]])
check("3h 未核对的文案写「未核对」", "未核对" in no_inst["text"])

allok = GEN.workflow_context(
    dict(TPL, models={"diffusion_models": ["krea2_turbo.safetensors"]}), INST)
check("3i 全齐时 missing 为空", allok["missing"] == [] and allok["checked"])

# =====================================================================
print("\n== [3] generate 绑定工作流 ==")
SAMPLE = {
    "name": "Krea2 出图台",
    "desc": "基于 Krea2 工作流的出图台",
    "files": {
        "config.json": json.dumps({
            "host": "127.0.0.1", "port": 8771, "name": "Krea2 出图台",
            "workflow": {"name": "krea2_t2i.json",
                         "requires": [{"file": "krea2_vae.safetensors",
                                       "dir": "vae"}]}}, ensure_ascii=False),
        "app.py": ("# fake\nPATHS = ['/api/status', '/api/generate', "
                   "'/api/task', '/api/versions']\n"),
        "web/index.html": "<!doctype html><html><body>" + "x" * 1200 + "</body></html>",
    },
}
SETTINGS = {"ai_enabled": True, "ai_base_url": "http://llm.local/v1",
            "ai_api_key": "sk-test", "ai_model": "deepseek-chat"}


@contextmanager
def _stub(obj, name, value):
    old = getattr(obj, name, None)
    setattr(obj, name, value)
    try:
        yield value
    finally:
        setattr(obj, name, old)


def _fake_chat(*_a, **_k):
    return json.dumps(SAMPLE, ensure_ascii=False)


logs = []
with _stub(GEN.ai_assist, "enabled", lambda s: True), \
        _stub(GEN.ai_assist, "_post_chat", _fake_chat), \
        _stub(GEN, "_pick_port", lambda: 8771):
    res = GEN.generate(SETTINGS, "做个出图台", INST, log=logs.append, wf=ctx)

check("4a 生成成功", res.get("ok") is True, res.get("msg"))
bench = res.get("bench") or {}
wfmeta = bench.get("workflow") or {}
check("4b bench 记录工作流名", wfmeta.get("name") == "krea2_t2i.json", wfmeta)
check("4c bench 记录 requires",
      any(r["file"] == "krea2_vae.safetensors" for r in wfmeta.get("requires") or []),
      wfmeta.get("requires"))
check("4d bench 记录 missing 文件名",
      wfmeta.get("missing") == ["krea2_vae.safetensors"], wfmeta.get("missing"))
check("4e 日志里说明了缺哪个模型",
      any("缺" in ln and "krea2_vae" in ln for ln in logs), logs[-3:])
check("4f 缺模型不阻断（照样入册）", bool(bench.get("id")), bench.get("id"))

# ---- 空描述 + 工作流：允许（用默认描述） ----
with _stub(GEN.ai_assist, "enabled", lambda s: True), \
        _stub(GEN.ai_assist, "_post_chat", _fake_chat), \
        _stub(GEN, "_pick_port", lambda: 8772):
    res2 = GEN.generate(SETTINGS, "", INST, log=lambda *_: None, wf=ctx)
check("4g 空描述但绑了工作流 → 允许生成", res2.get("ok") is True, res2.get("msg"))

# ---- 空描述 + 没工作流：仍报错（老行为） ----
with _stub(GEN.ai_assist, "enabled", lambda s: True), \
        _stub(GEN.ai_assist, "_post_chat", _fake_chat):
    res3 = GEN.generate(SETTINGS, "", INST, log=lambda *_: None, wf=None)
check("4h 空描述且没工作流 → 人话报错",
      res3.get("ok") is False and "工作流" in str(res3.get("msg")),
      res3.get("msg"))

# ---- 不绑工作流：bench.workflow 为空（老路径不受影响） ----
with _stub(GEN.ai_assist, "enabled", lambda s: True), \
        _stub(GEN.ai_assist, "_post_chat", _fake_chat), \
        _stub(GEN, "_pick_port", lambda: 8773):
    res4 = GEN.generate(SETTINGS, "随便做个台", INST, log=lambda *_: None)
check("4i 不绑工作流 → bench.workflow 为空",
      res4.get("ok") is True and not (res4.get("bench") or {}).get("workflow"),
      (res4.get("bench") or {}).get("workflow"))

# =====================================================================
print()
for name, ok, detail in RESULTS:
    if not ok:
        print("FAIL: %s | %s" % (name, detail))
bad = [r for r in RESULTS if not r[1]]
print("结果：PASS %d / FAIL %d" % (len(RESULTS) - len(bad), len(bad)))
sys.exit(1 if bad else 0)
