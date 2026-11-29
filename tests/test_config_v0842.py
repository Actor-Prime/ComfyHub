# -*- coding: utf-8 -*-
"""T01 基线回归：APP_VERSION=0.8.42 + gpu_monitor_* 两键的 settings 自愈

锁定设计文档 §7-T01 验收：
  1. 版本号四处同步之首（config.py）= "0.8.42"
  2. _SETTINGS_DEFAULTS 含 gpu_monitor_enabled=False / gpu_monitor_screen=""
  3. 旧 config 加载 → 两键自动补齐（缺则补）
  4. 已有值不被覆盖（True / 指定屏名原样保留）
  5. 归一：手改配置 "false"/"true" 走 _as_bool；非 str 屏名 str()（None → 空串）
  6. load_config 级自愈结果落盘

用法：python tests/test_config_v0842.py
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import config as cfgmod  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS  " if cond else "FAIL  ") + name
          + (f"  [{detail}]" if detail and not cond else ""))


# ---- 1. 版本号 ----
check("APP_VERSION == 0.8.42", cfgmod.APP_VERSION == "0.8.42",
      cfgmod.APP_VERSION)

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
