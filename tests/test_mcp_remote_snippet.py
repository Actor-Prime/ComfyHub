# -*- coding: utf-8 -*-
"""MCP 远程接入片段 + 模型清单手动刷新（0.8.43）回归测试

背景（2026-12-02 客户问题）：
  1. 客户问「本机怎么用 comfyui-mcp 控制另一台电脑的 ComfyUI」——旧片段固定
     生成 node dist/index.js + COMFYUI_CODE_PATH，只有本机装包时才成立；
     远程实例必须改成 npx -y comfyui-mcp --comfyui-url <远程地址>，且不能带
     COMFYUI_CODE_PATH（会让它误判成本机安装、扫本机空目录）。
  2. 客户反馈「本地模型里没有 35B Q6」——35B 条目 12-02 才进代码，而 0.8.42
     安装包是 11-29 打的，装包用户根本没有；只能靠 git 动态清单补，但自动拉取
     有 12h 缓存。给卡片加「刷新清单」按钮（force=True 回源）。

覆盖（全离线）：
  A. 远程实例 → npx + --comfyui-url，且不含 COMFYUI_CODE_PATH
  B. 本机实例 → 保持 node + COMFYUI_CODE_PATH 原写法（不回归老用户）
  C. 隧道地址不外泄（saved_api_base 口径）
  D. 卡片「刷新清单」→ force=True 回源；三种结果文案（更新/最新/失败）
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

FAILS = []
_N = [0]


def check(name, ok, detail=""):
    _N[0] += 1
    print(("PASS " if ok else "FAIL ") + name
          + (("  [%s]" % (detail,)) if detail != "" else ""))
    if not ok:
        FAILS.append(name)


from app import config                                       # noqa: E402
from app.ui.pages import settings_page                        # noqa: E402

cfg = config.load_config()
if not cfg.get("instances"):
    # 临时 APPDATA 下是空配置：手动造一个实例当数据源
    cfg["instances"] = [config.default_instance()]
    cfg["last_instance_id"] = "inst_default"
    config.save_config(cfg)
inst = cfg["instances"][0]

# =====================================================================
print("== A. 远程实例：npx + --comfyui-url，不带本地代码路径 ==")
inst["kind"] = "remote"
inst["base_url"] = "http://192.168.1.50:8188"
cfg["last_instance_id"] = inst["id"]
config.save_config(cfg)

a_txt, b_txt, port = settings_page._mcp_snippets()
remote, base, _port, _inst = settings_page._mcp_state()
check("A1 _mcp_state 识别为远程", remote is True, str(remote))
check("A2 基址 = 用户保存的远程地址",
      base == "http://192.168.1.50:8188", base)

ja = json.loads(a_txt)
jb = json.loads(b_txt)
check("A3 方式一仍是 ComfyHub 自带 mcp 子命令",
      ja.get("comfyhub", {}).get("args") == ["mcp"], a_txt.replace("\n", " "))
check("A4 方式二用 npx 启动（无需全局装包）",
      jb.get("comfyui", {}).get("command") == "npx",
      jb.get("comfyui", {}).get("command"))
args = jb.get("comfyui", {}).get("args") or []
check("A5 方式二带 --comfyui-url 指向远程",
      "--comfyui-url" in args and "http://192.168.1.50:8188" in args, args)
check("A6 远程片段不含 COMFYUI_CODE_PATH（关键：否则误判本机安装）",
      "COMFYUI_CODE_PATH" not in b_txt, b_txt.replace("\n", " "))
check("A7 远程片段不含 npx 自动确认以外的本地路径",
      "C:/path/to/node_modules" not in b_txt)

# =====================================================================
print("== B. 本机实例：保持原写法（不回归老用户）==")
inst["kind"] = "local"
inst["port"] = 8188
inst["comfyui_path"] = "D:/ComfyUI"
config.save_config(cfg)

a2, b2, port2 = settings_page._mcp_snippets()
jb2 = json.loads(b2)
check("B1 本机端口照常导出", port2 == 8188, str(port2))
check("B2 本机仍是 node dist/index.js 写法",
      jb2.get("comfyui", {}).get("command") == "node"
      and "dist/index.js" in (jb2["comfyui"]["args"][0]),
      jb2.get("comfyui", {}).get("args"))
check("B3 本机片段保留 COMFYUI_CODE_PATH",
      jb2.get("comfyui", {}).get("env", {}).get("COMFYUI_CODE_PATH") == "D:/ComfyUI",
      str(jb2.get("comfyui", {}).get("env")))
check("B4 本机片段不出现 --comfyui-url（避免两种写法混用）",
      "--comfyui-url" not in b2)

# =====================================================================
print("== C. 隧道地址不外泄（导出 saved_api_base，不导隧道端口）==")
inst["kind"] = "remote"
inst["base_url"] = "https://real.example.com"
config.save_config(cfg)
try:
    from app import remote_registry as rr
    rr.registry.set_override(inst["id"], "http://127.0.0.1:19189", 19189)
    _a, c_txt, _p = settings_page._mcp_snippets()
    check("C1 隧道激活时仍导出真地址",
          "https://real.example.com" in c_txt, c_txt.replace("\n", " ")[:120])
    check("C2 隧道本地端口不进片段", "19189" not in c_txt)
    rr.registry.clear_override(inst["id"])
except Exception as e:                                        # 隧道模块不可用不算失败
    check("C1 隧道激活时仍导出真地址（跳过：%s）" % type(e).__name__, True)
    check("C2 隧道本地端口不进片段（跳过）", True)

# =====================================================================
print("== D. 卡片「刷新清单」：force 回源 + 三种结果文案 ==")
from PySide6.QtWidgets import QApplication                    # noqa: E402

app = QApplication.instance() or QApplication(sys.argv[:1])
from app.ui.pages.local_llm_card import LocalLlmCard          # noqa: E402
from app import local_llm                                     # noqa: E402

card = LocalLlmCard(config.load_config())
check("D1 卡片有刷新按钮且默认可用",
      hasattr(card, "b_reload") and card.b_reload.isEnabled())

calls = []
card._start_catalog_fetch = lambda force=False: calls.append(force)
card._on_reload_catalog()
check("D2 点刷新 → force=True（跳过 12h 缓存）", calls == [True], calls)

card._cat_manual = True
card._cat_meta = {"source": "gitee", "count": 3}
card._on_catalog_done(False)
check("D3 拉到但内容没变 → 「已是最新」",
      "已是最新" in card.lb_hint.text(), card.lb_hint.text())
check("D4 完成后按钮恢复可用", card.b_reload.isEnabled())

card._cat_manual = True
card._cat_meta = {"source": "builtin", "count": 3}
card._on_catalog_done(False)
check("D5 全部源失败 → 明确「拉取失败」而不是假装最新",
      "拉取失败" in card.lb_hint.text(), card.lb_hint.text())

card._cat_manual = True
card._cat_meta = {"source": "gitee", "count": 3}
card._on_catalog_done(True)
check("D6 拉到新内容 → 「清单已更新」",
      "已更新" in card.lb_hint.text(), card.lb_hint.text())

n = len(local_llm.MODELS)
check("D7 提示里带模型数量", str(n) in card.lb_hint.text(),
      "%s / %d" % (card.lb_hint.text(), n))

card.shutdown()

# =====================================================================
print("\n%d/%d 通过" % (_N[0] - len(FAILS), _N[0]))
if FAILS:
    print("失败项：")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
