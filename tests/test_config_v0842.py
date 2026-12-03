# -*- coding: utf-8 -*-
"""T01 基线回归：APP_VERSION 四处同步 + gpu_monitor_* 两键的 settings 自愈

锁定设计文档 §7-T01 验收：
  1. 版本号四处同步（0.8.47 修正）：config.py 的 APP_VERSION 必须与
     installer/ComfyHub.nsi 的 !define APP_VERSION、VIProductVersion（四段式）、
     packaging/installer.iss 的 MyAppVersion 完全一致
  2. _SETTINGS_DEFAULTS 含 gpu_monitor_enabled=False / gpu_monitor_screen=""
  3. 旧 config 加载 → 两键自动补齐（缺则补）
  4. 已有值不被覆盖（True / 指定屏名原样保留）
  5. 归一：手改配置 "false"/"true" 走 _as_bool；非 str 屏名 str()（None → 空串）
  6. load_config 级自愈结果落盘

用法：python tests/test_config_v0842.py
"""
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import config as cfgmod  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS  " if cond else "FAIL  ") + name
          + (f"  [{detail}]" if detail and not cond else ""))


def _read(rel: str) -> str:
    try:
        with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


# ---- 1. 版本号：结构 + 与三个打包脚本交叉校验 ----
# 旧写法是 check("APP_VERSION == 0.8.42", ...)，版本一升就变成假红：0.8.43 起
# 连续 15 个版本没人跑它，红灯就这么躺着。真正会出事的是「漏改某一处打包
# 脚本」——exe 里写 0.8.47、安装包属性里写 0.8.46，用户看「关于」对不上。
VER = cfgmod.APP_VERSION
check("APP_VERSION 是 x.y.z 三段式",
      bool(re.fullmatch(r"\d+\.\d+\.\d+", VER)), VER)

_nsi = _read(os.path.join("installer", "ComfyHub.nsi"))
m_nsi = re.search(r'^!define\s+APP_VERSION\s+"([^"]+)"', _nsi, re.M)
check("nsi !define APP_VERSION 与 config 一致",
      bool(m_nsi) and m_nsi.group(1) == VER,
      (m_nsi.group(1) if m_nsi else "未找到该行"))

m_vip = re.search(r'^VIProductVersion\s+"([^"]+)"', _nsi, re.M)
check("nsi VIProductVersion 是四段式且前三段一致",
      bool(m_vip) and m_vip.group(1) == VER + ".0",
      (m_vip.group(1) if m_vip else "未找到该行"))

_iss = _read(os.path.join("packaging", "installer.iss"))
m_iss = re.search(r'^#define\s+MyAppVersion\s+"([^"]+)"', _iss, re.M)
check("iss MyAppVersion 与 config 一致",
      bool(m_iss) and m_iss.group(1) == VER,
      (m_iss.group(1) if m_iss else "未找到该行"))

# ---- 2. 默认值两键 ----
check("gpu_monitor_enabled 默认 False",
      cfgmod._SETTINGS_DEFAULTS.get("gpu_monitor_enabled") is False,
      repr(cfgmod._SETTINGS_DEFAULTS.get("gpu_monitor_enabled")))
check("gpu_monitor_screen 默认空串",
      cfgmod._SETTINGS_DEFAULTS.get("gpu_monitor_screen") == "",
      repr(cfgmod._SETTINGS_DEFAULTS.get("gpu_monitor_screen")))

# ---- 3. 缺键自愈补齐 ----
c = {"settings": {}}
changed = cfgmod._sanitize_settings(c)
st = c["settings"]
check("缺键 → 补 gpu_monitor_enabled=False", st.get("gpu_monitor_enabled") is False,
      repr(st.get("gpu_monitor_enabled")))
check("缺键 → 补 gpu_monitor_screen=''", st.get("gpu_monitor_screen") == "",
      repr(st.get("gpu_monitor_screen")))
check("补键时返回 changed=True", changed is True, repr(changed))

# ---- 4. 已有值不被覆盖 ----
st = dict(cfgmod._SETTINGS_DEFAULTS)
st["gpu_monitor_enabled"] = True
st["gpu_monitor_screen"] = "HDMI-1"
c = {"settings": st}
changed = cfgmod._sanitize_settings(c)
check("已有 True 不被覆盖", c["settings"]["gpu_monitor_enabled"] is True,
      repr(c["settings"]["gpu_monitor_enabled"]))
check("已有屏名不被覆盖", c["settings"]["gpu_monitor_screen"] == "HDMI-1",
      repr(c["settings"]["gpu_monitor_screen"]))
check("全量键齐备时无变更", changed is False, repr(changed))

# ---- 5. 归一 ----
c = {"settings": {"gpu_monitor_enabled": "false", "gpu_monitor_screen": 123}}
cfgmod._sanitize_settings(c)
check("\"false\" 归一为 False", c["settings"]["gpu_monitor_enabled"] is False,
      repr(c["settings"]["gpu_monitor_enabled"]))
check("非 str 屏名 str() 归一", c["settings"]["gpu_monitor_screen"] == "123",
      repr(c["settings"]["gpu_monitor_screen"]))

c = {"settings": {"gpu_monitor_enabled": "true"}}
cfgmod._sanitize_settings(c)
check("\"true\" 归一为 True", c["settings"]["gpu_monitor_enabled"] is True,
      repr(c["settings"]["gpu_monitor_enabled"]))

c = {"settings": {"gpu_monitor_enabled": 1, "gpu_monitor_screen": None}}
cfgmod._sanitize_settings(c)
check("1 归一为 True", c["settings"]["gpu_monitor_enabled"] is True,
      repr(c["settings"]["gpu_monitor_enabled"]))
check("None 屏名归一为空串", c["settings"]["gpu_monitor_screen"] == "",
      repr(c["settings"]["gpu_monitor_screen"]))

# ---- 6. load_config 级自愈（旧 config.json 只写了一个 gpu 键）----
tmpdir = tempfile.mkdtemp(prefix="cfg0842_")
old_path = cfgmod.CONFIG_PATH
try:
    cfgmod.CONFIG_PATH = os.path.join(tmpdir, "config.json")
    with open(cfgmod.CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "instances": [],
                   "settings": {"gpu_monitor_enabled": True}},
                  f, ensure_ascii=False)
    cfg = cfgmod.load_config()
    st = cfg["settings"]
    check("load_config 补出 gpu_monitor_screen", st.get("gpu_monitor_screen") == "",
          repr(st.get("gpu_monitor_screen")))
    check("load_config 不覆盖已有 True", st.get("gpu_monitor_enabled") is True,
          repr(st.get("gpu_monitor_enabled")))
    with open(cfgmod.CONFIG_PATH, encoding="utf-8") as f:
        disk = json.load(f)
    check("自愈结果已落盘",
          disk.get("settings", {}).get("gpu_monitor_screen") == ""
          and disk.get("settings", {}).get("gpu_monitor_enabled") is True,
          json.dumps(disk.get("settings", {}), ensure_ascii=False))
finally:
    cfgmod.CONFIG_PATH = old_path

bad = [n for n, ok, _ in RESULTS if not ok]
print()
print("test_config_v0842：%d/%d 通过" % (len(RESULTS) - len(bad), len(RESULTS)))
if bad:
    print("FAILED:")
    for n in bad:
        print("  - " + n)
sys.exit(1 if bad else 0)
