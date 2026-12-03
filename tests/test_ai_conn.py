# -*- coding: utf-8 -*-
"""AI 接入回归（2026-11-01）：测试接口 / 拉模型清单 / 绑定模型

覆盖：
1. pick_chat_model：跳过 asr/tts 等非对话模型；用户指定优先；空清单兜底
2. list_models / test_connection：成功、拉清单失败、对话失败三条分支（打桩 _request）
3. 设置页：有「测试接口」按钮、模型名是可编辑下拉、测试回填并与保存联动

用法：.venv_build/Scripts/python.exe tests/test_ai_conn.py
"""
import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QMessageBox, QFrame

app = QApplication([])
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  [{detail}]" if detail and not cond else ""))


QMessageBox.warning = staticmethod(lambda *a, **k: None)
QMessageBox.information = staticmethod(lambda *a, **k: None)

from app import ai_assist  # noqa: E402

# -------------------------------------------------- 1. 对话模型优选
models = ["mimo-v2.5-asr", "mimo-v2.5-tts", "mimo-v2.5-tts-voiceclone",
          "mimo-v2.5-tts-voicedesign", "mimo-v2.6-flash", "mimo-v2.6-pro"]
check("1a 自动跳过语音模型", ai_assist.pick_chat_model(models) == "mimo-v2.6-flash",
      ai_assist.pick_chat_model(models))
check("1b 用户指定优先", ai_assist.pick_chat_model(models, "mimo-v2.6-pro") == "mimo-v2.6-pro")
check("1c 指定的不在清单里 → 回落优选",
      ai_assist.pick_chat_model(models, "not-exist") == "mimo-v2.6-flash")
check("1d 空清单返回空", ai_assist.pick_chat_model([]) == "")
check("1e 全是语音模型时兜底取第一个",
      ai_assist.pick_chat_model(["x-asr", "y-tts"]) == "x-asr")

# -------------------------------------------------- 2. 接口调用（打桩 _request）
_orig = ai_assist._request


def fake_ok(url, api_key, data=None, timeout=20):
    if url.endswith("/models"):
        return {"object": "list", "data": [{"id": i} for i in models]}
    body = json.loads(data.decode("utf-8"))
    assert body["model"] and body["messages"], body
    return {"choices": [{"message": {"content": "你好"}}]}


ai_assist._request = fake_ok
check("2a 列表按字母序返回",
      ai_assist.list_models("https://x.test/v1", "k") == sorted(models))
r = ai_assist.test_connection("https://x.test", "k", "")
check("2b 未指定模型 → 选对话模型并对话成功",
      r["ok"] and r["model"] == "mimo-v2.6-flash" and r["reply"] == "你好", str(r))
check("2c 返回模型清单供下拉", r["models"] == sorted(models))
check("2d 地址自动补 /v1", ai_assist._v1_base("https://x.test") == "https://x.test/v1")
check("2e 已带 /v1 不重复拼", ai_assist._v1_base("https://x.test/v1/") == "https://x.test/v1")


def fake_list_fail(url, api_key, data=None, timeout=20):
    raise OSError("connection refused")


ai_assist._request = fake_list_fail
r2 = ai_assist.test_connection("https://x.test", "k", "")
check("2f 拉列表失败 → 明确报错", not r2["ok"] and "拉取模型列表失败" in r2["msg"], r2["msg"])
check("2g 失败时 ok=False 且模型为空", r2["model"] == "" and r2["models"] == [])


def fake_chat_fail(url, api_key, data=None, timeout=20):
    if url.endswith("/models"):
        return {"data": [{"id": "m"} for m in models]}
    raise OSError("timeout")


ai_assist._request = fake_chat_fail
r3 = ai_assist.test_connection("https://x.test", "k", "")
check("2h 对话失败 → 报对话请求失败", not r3["ok"] and "对话请求失败" in r3["msg"], r3["msg"])
ai_assist._request = _orig

# -------------------------------------------------- 3. 设置页
from app.ui.pages import settings_page as sp_mod  # noqa: E402


class FakeMain:
    def current_inst(self):
        return None


sp_mod.save_config = lambda cfg: None
cfg = {"settings": {"ai_base_url": "https://token-plan-cn.xiaomimimo.com/v1",
                    "ai_api_key": "tp-test", "ai_model": "mimo-v2.6-flash"}}
page = sp_mod.SettingsPage(cfg, FakeMain())

# 0.8.47：设置页改成「已保存的模型列表 + 添加模型」，
# 老的单套扁平配置在构造时自动迁移成列表里的第一条（不落盘）
check("3a 老配置迁移成 1 条模型配置",
      len(page._profs) == 1 and page._profs[0]["model"] == "mimo-v2.6-flash",
      str(page._profs)[:160])
check("3b 迁移后选中那条为当前生效",
      page._ai_active == page._profs[0]["id"], page._ai_active)
# 用布局条目数而不是 findChildren：重建时旧行走 deleteLater，事件循环没转
# 之前 findChildren 还能看到它们（会数成 5 行，纯属假红）
check("3c 列表渲染出 1 行", page.plist._v.count() == 1,
      str(page.plist._v.count()))
check("3d 有「添加模型」按钮", page.b_ai_add.text() == "+ 添加模型",
      page.b_ai_add.text())

# ---- 对话框：测试连接回填（0.8.47 起在弹窗里）----
from app.ui.ai_model_dialog import AiModelDialog  # noqa: E402
dlg = AiModelDialog(page, page._profs[0])
check("3e 弹窗预填已保存模型", dlg.cb_model.currentText() == "mimo-v2.6-flash",
      dlg.cb_model.currentText())
check("3f 模型名是可编辑下拉", dlg.cb_model.isEditable())

dlg._on_test_done({"ok": True, "models": sorted(models),
                   "model": "mimo-v2.6-flash", "latency_ms": 1500,
                   "reply": "你好", "msg": "连接正常：6 个模型，用时 1.5s"})
items = [dlg.cb_model.itemText(i) for i in range(dlg.cb_model.count())]
check("3g 回填后下拉有 6 个模型", len(items) == 6, str(items))
check("3h 自动选中对话模型", dlg.cb_model.currentText() == "mimo-v2.6-flash",
      dlg.cb_model.currentText())
check("3i 提示条显示连接正常", "连接正常" in dlg.lb_msg.text(), dlg.lb_msg.text())

dlg._on_test_done({"ok": False, "models": [], "model": "", "latency_ms": 0,
                   "reply": "", "msg": "对话请求失败：OSError: timeout"})
check("3j 失败提示条显示原因", "失败" in dlg.lb_msg.text(), dlg.lb_msg.text())

# 缺 Key 时点测试：拦下、不起线程
dlg.ed_key.setText("")
dlg._w = None
dlg._test()
check("3k 缺 Key 时测试被拦下（不起线程）", dlg._w is None)
dlg.close()

# 切换生效条目 → 保存后扁平键跟随
page._profs.append({"id": "ap_second", "name": "备用",
                    "provider": "custom", "base_url": "https://backup.test/v1",
                    "api_key": "bk", "model": "backup-model", "think": "deep",
                    "max_tokens": 8000, "created_at": "", "caps": {}})
page._ai_switch("ap_second")
check("3l 切换后当前生效变了", page._ai_active == "ap_second", page._ai_active)
import app.ui.changes_dialog as _cd
_cd.confirm_changes = lambda *a, **k: True
page._save()
check("3m 保存后 ai_model 跟随切换",
      cfg["settings"].get("ai_model") == "backup-model",
      str(cfg["settings"].get("ai_model")))
check("3n 保存后扁平 Key 也跟着换",
      cfg["settings"].get("ai_api_key") == "bk",
      str(cfg["settings"].get("ai_api_key")))
check("3o 配置库里两条都在",
      len(cfg["settings"].get("ai_profiles") or []) == 2,
      str(cfg["settings"].get("ai_profiles"))[:120])
check("3p ai_active 落到配置里",
      cfg["settings"].get("ai_active") == "ap_second",
      str(cfg["settings"].get("ai_active")))

# -------------------------------------------------- 汇总
fails = [r for r in RESULTS if not r[1]]
print("=" * 50)
print(f"AI 接入回归：{len(RESULTS) - len(fails)}/{len(RESULTS)} 通过")
if fails:
    for n, _, d in fails:
        print(f"  FAIL {n}  [{d}]")
sys.exit(1 if fails else 0)
