# -*- coding: utf-8 -*-
"""AI 模型配置库（0.8.47 客户需求）

客户给的样子：已保存的模型列在上，下面「添加模型」，弹窗里填供应商/地址/Key/
模型名。落地时定了三条：**配置库 + 回填扁平键**（下游零改动）、
**高级配置只留思考强度与最大输出**（其余自动判定，不做假开关）、
**能力实测把关**（必须能调 MCP 工具 + 识图）。

覆盖：
  1. normalize / ensure（老配置迁移、坏条目修复）
  2. apply_active 回填扁平键（这是与 ai_assist/ai_agent 的唯一接缝）
  3. upsert / remove（不许删最后一条）
  4. cap_text / unsuitable 三态语义
  5. probe_caps：接受 / 明确拒绝 / 测不出来（None）三种判定
  6. 弹窗：缺字段拦截、未检测先问、确认不支持时「仍然保存」可放行
  7. config：配置库里的 Key 落盘加密、读回明文

用法：APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen python tests/test_ai_profiles.py
"""
import json
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import ai_assist  # noqa: E402
from app import ai_profiles as A  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS  " if cond else "FAIL  ") + name
          + (f"  [{detail}]" if detail and not cond else ""))


# ==================================================== 1. normalize / ensure
print("\n[1] normalize 与老配置迁移")
p = A.normalize({"base_url": " https://x.test/v1 ", "model": "m1",
                 "think": "乱填", "max_tokens": 10, "caps": "不是dict"})
check("1a 地址去空格", p["base_url"] == "https://x.test/v1", p["base_url"])
check("1b 非法 think 归一 off", p["think"] == "off", p["think"])
check("1c max_tokens 下限 256", p["max_tokens"] == 256, p["max_tokens"])
check("1d caps 非法值 → 三态 None",
      p["caps"]["tools"] is None and p["caps"]["vision"] is None, p["caps"])
check("1e 没名字时用模型名兜底", p["name"] == "m1", p["name"])

old = {"ai_base_url": "https://api.deepseek.com/v1", "ai_api_key": "sk-1",
       "ai_model": "deepseek-chat", "ai_provider": "deepseek",
       "ai_think": "normal", "ai_max_tokens": 6000}
profs, act, changed = A.ensure(dict(old))
check("1f 老配置迁移成 1 条", len(profs) == 1 and changed, str(profs)[:120])
check("1g 迁移保留 think/max_tokens",
      profs[0]["think"] == "normal" and profs[0]["max_tokens"] == 6000,
      str(profs[0])[:120])
check("1h 迁移后 active 指向它", act == profs[0]["id"], act)

none_st = {}
profs2, act2, ch2 = A.ensure(none_st)
check("1i 完全没配置 → 空库且不需要落盘", profs2 == [] and not ch2, (profs2, ch2))

dup = {"ai_profiles": [{"id": "ap_a", "model": "m1"},
                       {"id": "ap_a", "model": "m2"},
                       {"model": "无 id"}],
       "ai_active": "ap_gone"}
profs3, act3, ch3 = A.ensure(dict(dup))
ids = [x["id"] for x in profs3]
check("1j 重复 id 被修成唯一", len(set(ids)) == 3, str(ids))
check("1k active 不存在 → 落到第一条", act3 == profs3[0]["id"], act3)
check("1l 修复算 changed", ch3 is True)

# ==================================================== 2. apply_active
print("\n[2] apply_active 回填扁平键")
st = {"ai_profiles": [
    {"id": "ap_1", "name": "主", "provider": "deepseek",
     "base_url": "https://a/v1", "api_key": "k1", "model": "m1",
     "think": "deep", "max_tokens": 9000},
    {"id": "ap_2", "name": "备", "provider": "custom",
     "base_url": "https://b/v1", "api_key": "k2", "model": "m2",
     "think": "off", "max_tokens": 2000}], "ai_active": "ap_1"}
A.apply_active(st, "ap_2")
check("2a 回填 ai_base_url", st["ai_base_url"] == "https://b/v1", st["ai_base_url"])
check("2b 回填 ai_api_key", st["ai_api_key"] == "k2", st["ai_api_key"])
check("2c 回填 ai_model", st["ai_model"] == "m2", st["ai_model"])
check("2d 回填 ai_provider", st["ai_provider"] == "custom", st["ai_provider"])
check("2e 回填 think/max_tokens",
      st["ai_think"] == "off" and st["ai_max_tokens"] == 2000,
      (st["ai_think"], st["ai_max_tokens"]))
check("2f ai_active 跟着改", st["ai_active"] == "ap_2", st["ai_active"])

# ==================================================== 3. upsert / remove
print("\n[3] upsert / remove")
st3 = {"ai_profiles": [], "ai_active": ""}
n = A.upsert(st3, {"model": "m1", "base_url": "https://x/v1", "api_key": "k"})
check("3a 空库 upsert 自动生成 id", bool(n["id"]), n["id"])
check("3b 首条自动成为 active", st3["ai_active"] == n["id"], st3["ai_active"])
n["model"] = "m1-fixed"
A.upsert(st3, n)
check("3c 同 id upsert 是更新不是新增", len(st3["ai_profiles"]) == 1,
      len(st3["ai_profiles"]))
check("3d 更新生效", st3["ai_profiles"][0]["model"] == "m1-fixed",
      st3["ai_profiles"][0]["model"])

ok, msg = A.remove(st3, n["id"])
check("3e 不许删掉最后一条", ok is False and "至少" in msg, msg)
st3["ai_profiles"].append({"id": "ap_b", "model": "m2",
                          "base_url": "https://y/v1", "api_key": "k2"})
ok2, _ = A.remove(st3, "ap_b")
check("3f 有多条时可以删", ok2 is True and len(st3["ai_profiles"]) == 1)
# 3g：重新加一条并设为当前，再删它 —— 验证「删的正好是当前生效」
st3["ai_profiles"].append({"id": "ap_c", "model": "m3",
                           "base_url": "https://z/v1", "api_key": "k3"})
st3["ai_active"] = "ap_c"
A.remove(st3, "ap_c")
check("3g 删的是当前生效 → 自动切到剩下的",
      st3["ai_active"] == st3["ai_profiles"][0]["id"], st3["ai_active"])

# ==================================================== 4. 三态文案
print("\n[4] cap_text / unsuitable")
check("4a 全支持", A.cap_text({"tools": True, "vision": True})
      == "工具调用 支持 · 识图 支持", A.cap_text({"tools": True, "vision": True}))
check("4b 未测不等于不支持",
      "未验证" in A.cap_text({"tools": None, "vision": None})
      and A.unsuitable({"tools": None, "vision": None}) == [],
      A.cap_text({"tools": None, "vision": None}))
check("4c 明确不支持才拦",
      A.unsuitable({"tools": False, "vision": None}) == ["工具调用"],
      str(A.unsuitable({"tools": False, "vision": None})))
check("4d 两项都不支持", A.unsuitable({"tools": False, "vision": False})
      == ["工具调用", "识图"])

# ==================================================== 5. probe_caps
print("\n[5] probe_caps 三种判定")
_orig_req = ai_assist._request
try:
    def _ok(url, key, data=None, timeout=20, direct=False):
        return {"choices": [{"message": {"content": "pong"}}]}
    ai_assist._request = _ok
    caps = A.probe_caps("https://x/v1", "k", "m")
    check("5a 都接受 → True/True", caps["tools"] is True
          and caps["vision"] is True, caps)

    def _no_tools(url, key, data=None, timeout=20, direct=False):
        body = json.loads(data.decode("utf-8"))
        if "tools" in body:
            raise ai_assist.ApiError(400, "unsupported parameter: tools")
        return {"choices": [{"message": {"content": "ok"}}]}
    ai_assist._request = _no_tools
    caps = A.probe_caps("https://x/v1", "k", "m")
    check("5b 拒 tools → False，识图仍 True",
          caps["tools"] is False and caps["vision"] is True, caps)
    check("5c 人话说明了原因", "tools" in caps["detail"], caps["detail"])

    def _no_vision(url, key, data=None, timeout=20, direct=False):
        body = json.loads(data.decode("utf-8"))
        if "image_url" in json.dumps(body):
            raise ai_assist.ApiError(400, "invalid content: image_url not supported")
        return {"choices": [{"message": {"content": "ok"}}]}
    ai_assist._request = _no_vision
    caps = A.probe_caps("https://x/v1", "k", "m")
    check("5d 拒图片 → vision=False", caps["vision"] is False, caps)

    def _unauth(url, key, data=None, timeout=20, direct=False):
        raise ai_assist.ApiError(401, "invalid api key")
    ai_assist._request = _unauth
    caps = A.probe_caps("https://x/v1", "k", "m")
    check("5e 401 → None（测不出来，不判死）",
          caps["tools"] is None and caps["vision"] is None, caps)
    check("5f 401 给出未完成原因", "未完成" in caps["detail"], caps["detail"])

    def _net(url, key, data=None, timeout=20, direct=False):
        raise OSError("getaddrinfo failed")
    ai_assist._request = _net
    caps = A.probe_caps("https://x/v1", "k", "m")
    check("5g 网络错 → None（不是「不支持」）", caps["tools"] is None, caps)

    check("5h 缺参数直接返回未检测",
          "未做能力检测" in A.probe_caps("", "", "")["detail"])
finally:
    ai_assist._request = _orig_req

# ==================================================== 6. 弹窗把关
print("\n[6] 弹窗：必填 / 未检测 / 不支持")
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402
app = QApplication([])
from app.ui.ai_model_dialog import AiModelDialog  # noqa: E402

warned = {"n": 0}
QMessageBox.warning = staticmethod(lambda *a, **k: warned.update(n=warned["n"] + 1))
asked = {"r": QMessageBox.No, "n": 0}


def _question(*a, **k):
    asked["n"] += 1
    return asked["r"]
QMessageBox.question = staticmethod(_question)


class _Box:
    """QMessageBox 实例替身：exec 直接返回，clickedButton 由测试指定"""

    pick = ""

    def exec(self):
        return 0

    def clickedButton(self):
        for b in self.buttons():
            if b.text() == _Box.pick:
                return b
        return None

    def buttons(self):
        return self._bs

    def setWindowTitle(self, *_a):
        pass

    def setIcon(self, *_a):
        pass

    def setText(self, *_a):
        pass

    def setInformativeText(self, *_a):
        pass

    def addButton(self, text, _role=None):
        b = type("B", (), {"text": lambda _s, t=text: t})()
        self._bs.append(b)
        return b


def _make_box(*_a, **_k):
    b = _Box()
    b._bs = []
    return b


_orig_mb = QMessageBox.__new__
QMessageBox.__new__ = staticmethod(_make_box)

try:
    # 6a 缺字段 → 拦下，不 accept
    d = AiModelDialog(None, {})
    d.ed_base.setText("")
    d.ed_key.setText("")
    d.cb_model.setCurrentText("")
    d._on_save()
    check("6a 缺字段被拦（提示了 warning）", warned["n"] >= 1, warned["n"])
    check("6b 缺字段不产出 profile", d.profile == {}, str(d.profile))
    d.deleteLater()

    # 6c 字段齐全但没测能力 → 问一句；选「取消」就不保存
    d = AiModelDialog(None, {})
    d.ed_base.setText("https://x.test/v1")
    d.ed_key.setText("k")
    d.cb_model.setCurrentText("m1")
    asked.update(r=QMessageBox.Cancel, n=0)
    d._on_save()
    check("6c 没测能力会先问", asked["n"] == 1, asked["n"])
    check("6d 选取消 → 不保存", d.profile == {}, str(d.profile))
    d.deleteLater()

    # 6e 没测能力但选「否（直接保存）」→ 放行
    asked.update(r=QMessageBox.No, n=0)
    d = AiModelDialog(None, {})
    d.ed_base.setText("https://x.test/v1")
    d.ed_key.setText("k")
    d.cb_model.setCurrentText("m1")
    d._on_save()
    check("6e 选不检测 → 直接保存", bool(d.profile.get("model")), str(d.profile)[:80])
    d.deleteLater()

    # 6f 明确不支持 → 弹「该模型不适合使用」；选「仍然保存」放行
    _Box.pick = "仍然保存"
    d = AiModelDialog(None, {})
    d.ed_base.setText("https://x.test/v1")
    d.ed_key.setText("k")
    d.cb_model.setCurrentText("m1")
    d._caps = {"tools": False, "vision": True, "checked_at": "2026-12-03",
               "detail": ""}
    done = {"ok": False}
    d.accept = lambda: done.update(ok=True)
    d._on_save()
    check("6f 不支持时弹窗拦一下", done["ok"] is True, done)
    check("6g 仍然保存能拿到 profile",
          d.profile.get("caps", {}).get("tools") is False, str(d.profile)[:80])
    d.deleteLater()

    # 6h 选「换个模型」→ 不放行
    _Box.pick = "换个模型"
    d = AiModelDialog(None, {})
    d.ed_base.setText("https://x.test/v1")
    d.ed_key.setText("k")
    d.cb_model.setCurrentText("m1")
    d._caps = {"tools": False, "vision": False, "checked_at": "x", "detail": ""}
    done2 = {"ok": False}
    d.accept = lambda: done2.update(ok=True)
    d._on_save()
    check("6h 选换个模型 → 不保存", done2["ok"] is False and d.profile == {},
          done2)
    d.deleteLater()

    # 6i 能力检测结果回填到 label
    d = AiModelDialog(None, {})
    d._on_probe_done({"tools": False, "vision": True, "checked_at": "x",
                      "detail": ""})
    check("6i 不支持时 label 写明缺什么",
          "不适合使用" in d.lb_caps.text() and "工具调用" in d.lb_caps.text(),
          d.lb_caps.text())
    d.deleteLater()
finally:
    QMessageBox.__new__ = _orig_mb

# ==================================================== 7. 落盘加密
print("\n[7] 配置库 Key 落盘加密")
from app import config as cfgmod  # noqa: E402
from app import secret_store  # noqa: E402

tmp = tempfile.mkdtemp(prefix="cbf_aip_")
_orig_path = cfgmod.CONFIG_PATH
cfgmod.CONFIG_PATH = os.path.join(tmp, "config.json")
try:
    cfg = {"version": 1, "instances": [], "settings": {
        "ai_profiles": [
            {"id": "ap_1", "model": "m1", "base_url": "https://a/v1",
             "api_key": "sk-secret-1"},
            {"id": "ap_2", "model": "m2", "base_url": "https://b/v1",
             "api_key": "sk-secret-2"}],
        "ai_active": "ap_1",
        "ai_api_key": "sk-secret-1"}}
    cfgmod.save_config(cfg)
    raw = json.load(open(cfgmod.CONFIG_PATH, encoding="utf-8"))
    stored = [p.get("api_key") for p in raw["settings"]["ai_profiles"]]
    if sys.platform == "win32":
        check("7a 盘上两条 Key 都是密文",
              all(secret_store.is_encrypted(s) for s in stored), str(stored)[:80])
        check("7b 盘上找不到明文", "sk-secret-1" not in json.dumps(raw),
              "明文泄露")
    else:
        check("7a 非 Windows 原样返回（不误判）", stored == ["sk-secret-1",
                                                            "sk-secret-2"], stored)
        check("7b 非 Windows 跳过", True)
    back = cfgmod.load_config()
    keys = [p.get("api_key") for p in back["settings"]["ai_profiles"]]
    check("7c 读回是明文", keys == ["sk-secret-1", "sk-secret-2"], str(keys))
    check("7d 内存里的 ai_api_key 也是明文",
          back["settings"].get("ai_api_key") == "sk-secret-1",
          str(back["settings"].get("ai_api_key")))
finally:
    cfgmod.CONFIG_PATH = _orig_path

# ==================================================== 8. 词表可导入
print("\n[8] 英文词表完整性")
# app/i18n.py 用 try/except 包着 `from app.i18n_en import EN_DICT`：词表里
# 只要有一个语法错误（例如多行文案被写成真换行），**整个英文界面静默退回中文**，
# 谁都不会发现。这一条就是防这个 —— 本功能开发时真踩到了。
import app.i18n_en as _en  # noqa: E402

check("8a EN_DICT 能导入且规模正常", len(_en.EN_DICT) > 1000,
      len(_en.EN_DICT))
_need = ["已保存的模型", "+ 添加模型", "使用中", "检测能力", "测试连接",
         "该模型不适合使用", "仍然保存"]
_miss = [k for k in _need if k not in _en.EN_DICT]
check("8b 本次新增的词条都在表里", not _miss, str(_miss))
_k1 = "确定删除「%s」？\n只删这条配置，不会动服务商那边的 Key。"
check("8c 带换行的长文案键没被写成真换行", _k1 in _en.EN_DICT, _k1)

# ==================================================== 汇总
fails = [r for r in RESULTS if not r[1]]
print("\n" + "=" * 52)
print(f"AI 模型配置库：{len(RESULTS) - len(fails)}/{len(RESULTS)} 通过")
for n, _, d in fails:
    print(f"  FAIL {n}  [{d}]")
sys.stdout.flush()
os._exit(1 if fails else 0)
