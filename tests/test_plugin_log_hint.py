# -*- coding: utf-8 -*-
"""T05 H3 横幅文案回归（offscreen，纯函数测试，零环境要求）

覆盖（设计 §7-T05 验收）：
1. incomplete 场景 → summarize 输出含新追加句（分号后静态整句）
2. 无 incomplete → 文案与旧输出逐字一致（回归断言锁死）
3. 多个 broken → 追加句只拼一次（names 用 、 连接、截断 max_plugins）
4. i18n 键存在且译文非空（EN_DICT 收录静态整句片段）
5. analyze() 端到端：缺 __init__.py 日志 → incomplete 落账、mods 清空
6. has_deps_hint / signature 在 incomplete 场景行为不变

用法：APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen python tests/test_plugin_log_hint.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from _qa_exit import clean_exit      # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS  " if cond else "FAIL  ") + name
          + (f"  [{detail}]" if detail and not cond else ""))


from app import plugin_log           # noqa: E402
from app.plugin_log import analyze, summarize, has_deps_hint, signature  # noqa: E402

NEW_SENTENCE = ("若该目录是从 GitHub 克隆的模型仓库而非插件，请直接删除，"
                "重装无效")

# ------------------------------------------------ 1. incomplete 场景含新句
hit_broken = {
    "count": 1,
    "plugins": [{"name": "SomePlugin", "mods": []}],
    "modules": [],
    "lines": ["Cannot import ... custom_nodes\\SomePlugin module"],
    "incomplete": ["SomePlugin"],
}
s = summarize(hit_broken)
check("1a 输出含新追加句", NEW_SENTENCE in s, s)
check("1b 保留原「需重装插件」前半句",
      "SomePlugin 目录不完整（缺 __init__.py），需重装插件；" in s, s)

# ------------------------------------------------ 2. 无 incomplete 逐字一致
hit_mods = {
    "count": 2,
    "plugins": [{"name": "ComfyUI-GGUF", "mods": ["gguf"]},
                {"name": "XB_ToolBox", "mods": ["cv2"]}],
    "modules": ["cv2", "gguf"],
    "lines": [],
    "incomplete": [],
}
expect_mods = "2 个插件加载失败（ComfyUI-GGUF、XB_ToolBox），缺 cv2、gguf"
check("2a 缺包场景逐字一致", summarize(hit_mods) == expect_mods,
      summarize(hit_mods))
check("2b 缺包场景无新句", NEW_SENTENCE not in summarize(hit_mods),
      summarize(hit_mods))

hit_fail_only = {
    "count": 1,
    "plugins": [{"name": "minimax-h3", "mods": []}],
    "modules": [],
    "lines": [],
    "incomplete": [],
}
expect_fail = "1 个插件加载失败（minimax-h3）"
check("2c 纯失败场景逐字一致", summarize(hit_fail_only) == expect_fail,
      summarize(hit_fail_only))

check("2d 空 hit 返回空串", summarize({}) == "" and summarize(None) == "",
      repr(summarize({})))

# 超长截断（旧行为，回归锁死）
hit_many = {
    "count": 5,
    "plugins": [{"name": "p%d" % i, "mods": []} for i in range(5)],
    "modules": ["m%d" % i for i in range(5)],
    "lines": [],
    "incomplete": [],
}
s_many = summarize(hit_many)
check("2e 插件超 max_plugins 截断", "p0、p1、p2…" in s_many, s_many)
check("2f 模块超 max_mods 截断", "缺 m0、m1、m2…" in s_many, s_many)

# ------------------------------------------------ 3. 多 broken 只拼一次
hit_multi = {
    "count": 2,
    "plugins": [{"name": "A", "mods": []}, {"name": "B", "mods": []}],
    "modules": [],
    "lines": [],
    "incomplete": ["A", "B", "C", "D"],
}
s_multi = summarize(hit_multi)
check("3a 追加句只出现一次", s_multi.count(NEW_SENTENCE) == 1, s_multi)
# 既有行为：broken 段按 max_plugins 截断、无省略号（回归锁死，不改旧行为）
check("3b broken 截断 max_plugins",
      "A、B、C 目录不完整" in s_multi and "D 目录不完整" not in s_multi,
      s_multi)
check("3c 分隔符用 、", "A、B、C" in s_multi, s_multi)

# 既有默认 max_plugins=3 之外的自定义参数
s_custom = summarize(hit_multi, max_plugins=2)
check("3d max_plugins=2 生效", "A、B 目录不完整" in s_custom, s_custom)
check("3e 自定义参数下追加句仍一次", s_custom.count(NEW_SENTENCE) == 1,
      s_custom)

# ------------------------------------------------ 4. i18n 键存在
from app.i18n_en import EN_DICT       # noqa: E402

check("4a EN_DICT 收录新句", NEW_SENTENCE in EN_DICT)
en = EN_DICT.get(NEW_SENTENCE, "")
check("4b 译文非空", bool(en.strip()), en)
check("4c 译文含关键语义",
      "model repo" in en and "delete it directly" in en, en)

from app import i18n                  # noqa: E402
i18n.set_lang("en")
check("4d T() 英文模式命中", i18n.T(NEW_SENTENCE) == en, i18n.T(NEW_SENTENCE))
i18n.set_lang("zh")
check("4e T() 中文模式恒等", i18n.T(NEW_SENTENCE) == NEW_SENTENCE,
      i18n.T(NEW_SENTENCE))

# ------------------------------------------------ 5. analyze 端到端
# 真实形态（实测 probe）：失败词与缺文件必须同行才判 incomplete
log_lines = [
    r"Cannot import F:\ComfyUI\custom_nodes\BrokenPlug module for "
    r"custom nodes: No such file or directory: "
    r"'F:\ComfyUI\custom_nodes\BrokenPlug\__init__.py'",
]
hit = analyze(log_lines)
check("5a incomplete 落账", hit["incomplete"] == ["BrokenPlug"],
      hit["incomplete"])
check("5b broken 的 mods 被清空（不推补装）",
      all(not p["mods"] for p in hit["plugins"]), hit["plugins"])
check("5c has_deps_hint=False（补装是死路）", not has_deps_hint(hit),
      hit["modules"])
s5 = summarize(hit)
check("5d 端到端输出含新句", NEW_SENTENCE in s5, s5)

# 混合场景：一个缺包（Error loading 同行带模块名）+ 一个目录坏 → 两段都在
log_mixed = [
    r"Error loading F:\ComfyUI\custom_nodes\GoodPlug\x.py: "
    r"No module named 'gguf'",
    r"Cannot import F:\ComfyUI\custom_nodes\BadPlug module for "
    r"custom nodes: No such file or directory: "
    r"'F:\ComfyUI\custom_nodes\BadPlug\__init__.py'",
]
hit2 = analyze(log_mixed)
s6 = summarize(hit2)
check("5e 混合场景缺包段保留", "缺 gguf" in s6, s6)
check("5f 混合场景追加句仅一次", s6.count(NEW_SENTENCE) == 1, s6)
check("5g 混合场景 good 不进 incomplete",
      "GoodPlug" not in (hit2.get("incomplete") or []), hit2["incomplete"])
check("5h 混合场景 bad 进 incomplete",
      hit2.get("incomplete") == ["BadPlug"], hit2.get("incomplete"))

# ------------------------------------------------ 6. signature 不变
sig = signature(hit_broken)
check("6a signature 含 incomplete 段", sig.endswith("@SomePlugin"), sig)
check("6b signature 稳定可复算", sig == signature(hit_broken), sig)

# ------------------------------------------------ 汇总
bad = [n for n, ok, _ in RESULTS if not ok]
print()
print("test_plugin_log_hint：%d/%d 通过"
      % (len(RESULTS) - len(bad), len(RESULTS)))
if bad:
    print("FAILED:")
    for n in bad:
        print("  - " + n)
clean_exit(1 if bad else 0)
