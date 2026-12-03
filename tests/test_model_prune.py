# -*- coding: utf-8 -*-
"""本地模型清单收敛 + 残留清理（2026-11-16 用户反馈）

用户原话：
    「有用户反馈，无法调用工具的本地 AI 不要放进去，没用又浪费空间」

**先实测再删**（真实链路：完整系统提示 22 个工具 schema + 历史，问「帮我启动实例」）：
    qwen3-0.6b   : 两次请求 **0 次工具调用**，直接凭记忆瞎答
    qwen3-vl-2b  : 正常调用 control_instance
（裸提示下 0.6B 其实能选对工具 —— 说明它撑不住真实上下文，不是"完全不会"）

所以：
    A. 清单里不再有 0.6B，且保留下来的都声明支持工具调用
    B. 磁盘上旧的 0.6B 权重能被识别成"残留"并一键清理（不然就是白占 378 MB）
    C. 清单变短后，下拉默认选**已下载**的那个，而不是列表第一项（避免再下 1.1 GB）

用法：.venv_build/Scripts/python.exe tests/test_model_prune.py
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FAILED = []


def check(name, ok, detail=""):
    if ok:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s   %s" % (name, detail))
        FAILED.append(name)


from app import local_llm as L  # noqa: E402

print("== A. 模型清单 ==")
ids = [m["id"] for m in L.MODELS]
check("0.6B 已从清单移除", "qwen3-0.6b" not in ids, ids)
check("纯文本 1.7B 已全部移除",
      not any("1.7b" in i for i in ids), ids)
check("清单非空", len(ids) >= 1, ids)
# 用户口径（2026-11-16）：「不能识图的也删掉」——清单里每个都必须能看图
check("清单内每个模型都能看图（带 vision + mmproj）",
      all(m.get("vision") and m.get("mmproj") for m in L.MODELS),
      [m["id"] for m in L.MODELS if not (m.get("vision") and m.get("mmproj"))])
check("每个模型都写明用途（note 非空）",
      all(str(m.get("note") or "").strip() for m in L.MODELS),
      [m["id"] for m in L.MODELS if not m.get("note")])
check("未知 id 不会崩（回落到第一项）",
      L.get_model("qwen3-0.6b")["id"] == L.MODELS[0]["id"])

print("== B. 残留识别 ==")
tmp = tempfile.mkdtemp()
real_models = tmp

_orig_models_dir = L.models_dir
_orig_install = L.install_root
L.models_dir = lambda: real_models
try:
    # 清单内的文件
    known = L.MODELS[0]["file"]
    open(os.path.join(real_models, known), "wb").write(b"x" * 1024)
    # 清单外的旧权重（模拟被移除的 0.6B）
    open(os.path.join(real_models, "Qwen3-0.6B-Q4_K_M.gguf"), "wb").write(b"y" * 2048)
    # 非权重文件：不能动
    open(os.path.join(real_models, "keep.txt"), "w").write("don't touch")
    os.makedirs(os.path.join(real_models, "sub"), exist_ok=True)

    o = L.orphans()
    names = [x["file"] for x in o]
    check("认出清单外的权重", names == ["Qwen3-0.6B-Q4_K_M.gguf"], names)
    check("清单内的不算残留", known not in names, names)
    check("非权重文件不碰", "keep.txt" not in names, names)
    check("带出字节数", o and o[0]["size"] == 2048, o[0]["size"] if o else None)

    n, freed = L.remove_orphans()
    check("删除数量正确", n == 1, n)
    check("释放字节正确", freed == 2048, freed)
    check("文件真的没了",
          not os.path.exists(os.path.join(real_models, "Qwen3-0.6B-Q4_K_M.gguf")))
    check("保留的文件还在（清单内）",
          os.path.exists(os.path.join(real_models, known)))
    check("非权重文件还在",
          os.path.exists(os.path.join(real_models, "keep.txt")))
    check("清完后没有残留", L.orphans() == [], L.orphans())

    # 目录不存在时不能抛
    L.models_dir = lambda: os.path.join(tmp, "nope")
    check("目录不存在时安全返回空", L.orphans() == [])
finally:
    L.models_dir = _orig_models_dir

print("== C. 卡片：默认选已下载 + 清理按钮 ==")
import app.ai_chat_store  # noqa: F401,E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from app.ui.pages.local_llm_card import LocalLlmCard  # noqa: E402

_orig_has = L.has_model
_orig_installed = L.is_installed
_orig_orph = L.orphans
L.is_installed = lambda: True
try:
    # 只有 VL-2B（清单里的最后一个）已下载，其余没有
    vl = L.MODELS[-1]["id"]
    L.has_model = lambda mid: mid == vl
    L.orphans = lambda: []
    card = LocalLlmCard({"settings": {}})     # 没有 saved 配置
    check("默认选中已下载的模型", card.cb_model.currentData() == vl,
          card.cb_model.currentData())
    check("没有残留时按钮隐藏", card.b_orphan.isHidden() is True)

    # 有残留时按钮出现，tooltip 写明文件
    L.orphans = lambda: [{"file": "Qwen3-0.6B-Q4_K_M.gguf",
                          "path": os.path.join(tmp, "x.gguf"), "size": 396705472}]
    card.refresh()
    check("有残留时按钮可见", card.b_orphan.isHidden() is False)
    check("tooltip 点名文件", "Qwen3-0.6B" in card.b_orphan.toolTip(),
          card.b_orphan.toolTip())
    card.close()
finally:
    L.has_model = _orig_has
    L.is_installed = _orig_installed
    L.orphans = _orig_orph

print()
if FAILED:
    print("FAILED %d 项：%s" % (len(FAILED), ", ".join(FAILED)))
    sys.exit(1)
print("全部通过")
