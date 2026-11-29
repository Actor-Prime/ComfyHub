# -*- coding: utf-8 -*-
"""T02 显卡监控栏回归（offscreen，零环境要求：nvidia-smi/save_config 全打桩）

覆盖（设计 §7-T02 验收）：
1. dock_pos 纯函数：右下角对齐 availableGeometry（已扣除任务栏）
2. 文案格式：有数据 / 无卡占位 / 整值 GB 省 .0 / 非整保留 1 位
3. 窗口 flags：Tool + Frameless + StaysOnTop + DoesNotAcceptFocus；
   WA_TranslucentBackground + WA_ShowWithoutActivating 双保险
4. 轮询渲染：桩 gpu_vram_usage → 标签与 tooltip 跟着变
5. 双击收起/展开：收起只留百分比小片
6. 停靠屏解析：失效屏名回落主窗所在屏
7. 右键菜单两项（退出监控 / 打开 ComfyHub）
8. 退出监控：开关落盘 False + 关窗 + 清主窗引用（save_config 打桩）
9. i18n 键齐全；设置页/主窗/theme 接线存在

用法：APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen python tests/test_gpu_monitor.py
"""
import inspect
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from _qa_exit import clean_exit      # noqa: E402

from PySide6.QtCore import QRect, QSize, Qt      # noqa: E402
from PySide6.QtWidgets import QApplication        # noqa: E402

app = QApplication([])

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS  " if cond else "FAIL  ") + name
          + (f"  [{detail}]" if detail and not cond else ""))


import app.ui.gpu_monitor as gm          # noqa: E402
from app.ui.gpu_monitor import (         # noqa: E402
    GpuMonitor, dock_pos, format_status, _gb)


def pump(sec=0.15):
    import time
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.02)


# ------------------------------------------------ 1. dock_pos 纯函数
# 1920×1080 屏，任务栏占 40px → 可用区高 1040
avail = QRect(0, 0, 1920, 1040)
pos = dock_pos(avail, QSize(200, 30))
check("1a 右下对齐 x（right-w+1）", pos.x() == 1920 - 200, pos.x())
check("1b 右下对齐 y（bottom-h+1）", pos.y() == 1040 - 30, pos.y())
# 可用区带偏移（第二屏）
avail2 = QRect(2560, 100, 1280, 940)
pos2 = dock_pos(avail2, QSize(150, 28))
check("1c 多屏偏移正确",
      pos2.x() == 2560 + 1280 - 150 and pos2.y() == 100 + 940 - 28,
      (pos2.x(), pos2.y()))

# ------------------------------------------------ 2. 文案格式
check("2a 整值 GB 省 .0", _gb(2048) == "2", _gb(2048))
check("2b 非整保留 1 位", _gb(1536) == "1.5", _gb(1536))
check("2c 非法输入兜底", _gb("x") == "—", _gb("x"))
s = format_status({"gpu_percent": 14.4, "used_mb": 2048, "total_mb": 12288})
check("2d 有数据格式", s == "GPU 使用率 14% · 显存 2/12 GB", s)
check("2e 空数据占位", format_status({}) == "GPU — · 显存 —", format_status({}))
s3 = format_status({"gpu_percent": 0, "used_mb": 512, "total_mb": 8192})
check("2f 0% 正常渲染", "0%" in s3, s3)

# ------------------------------------------------ 3. 构造与窗口属性
class FakeMain:
    """最小主窗替身：GpuMonitor 只用 screen()/showNormal()/raise_/activateWindow"""
    _gpu_monitor = None

    def __init__(self, scr):
        self._scr = scr
        self.opened = False

    def screen(self):
        return self._scr

    def showNormal(self):
        self.opened = True

    def raise_(self):
        pass

    def activateWindow(self):
        pass


cfg = {"settings": {"gpu_monitor_enabled": True, "gpu_monitor_screen": ""}}
fake = FakeMain(app.primaryScreen())
mon = GpuMonitor(fake, cfg)
fake._gpu_monitor = mon

check("3a Qt.Tool 顶层", bool(mon.windowFlags() & Qt.Tool))
check("3b 无边框", bool(mon.windowFlags() & Qt.FramelessWindowHint))
check("3c 置顶", bool(mon.windowFlags() & Qt.WindowStaysOnTopHint))
check("3d 不抢焦点 flag",
      bool(mon.windowFlags() & Qt.WindowDoesNotAcceptFocus))
check("3e 半透明背景", mon.testAttribute(Qt.WA_TranslucentBackground))
check("3f show 不激活", mon.testAttribute(Qt.WA_ShowWithoutActivating))
check("3g objectName=GpuMonitor", mon.objectName() == "GpuMonitor")

# ------------------------------------------------ 4. 轮询渲染（桩 nvidia-smi）
gm.gpu_vram_usage = lambda *a, **k: {
    "gpu_percent": 42.0, "used_mb": 3072, "total_mb": 12288,
    "percent": 25.0}
mon._poll()
check("4a poll 更新标签", "42%" in mon.lb.text() and "3/12" in mon.lb.text(),
      mon.lb.text())
check("4b 有数据无 tooltip", mon.toolTip() == "", mon.toolTip())

gm.gpu_vram_usage = lambda *a, **k: {}
mon._poll()
check("4c 无卡占位", mon.lb.text() == "GPU — · 显存 —", mon.lb.text())
check("4d 无卡 tooltip",
      mon.toolTip() == "未检测到 NVIDIA 显卡或查询失败", mon.toolTip())

# 查询抛异常也不崩（防御路径）
def _boom(*a, **k):
    raise RuntimeError("nvidia-smi 挂了")
gm.gpu_vram_usage = _boom
mon._poll()
check("4e 查询异常 → 占位不崩", mon.lb.text() == "GPU — · 显存 —", mon.lb.text())
gm.gpu_vram_usage = lambda *a, **k: {
    "gpu_percent": 42.0, "used_mb": 3072, "total_mb": 12288}
mon._poll()     # 4e 的异常桩把 _data 清空了，恢复桩后重新拉一拍

# ------------------------------------------------ 5. 收起 / 展开
mon.show()
pump(0.1)
mon.set_collapsed(True)
pump(0.05)
check("5a 收起只留百分比", mon.lb.text() == "42%", mon.lb.text())
mon.set_collapsed(False)
pump(0.05)
check("5b 展开恢复全文", "GPU" in mon.lb.text() and "42%" in mon.lb.text(),
      mon.lb.text())
# 展开后仍贴可用区右下角
scr = mon._resolve_screen()
expect = dock_pos(scr.availableGeometry(), mon.size())
check("5c 展开后贴角", mon.pos() == expect, f"{mon.pos()} vs {expect}")

# ------------------------------------------------ 6. 停靠屏解析
cfg_bad = {"settings": {"gpu_monitor_screen": "HDMI-99-不存在"}}
mon_bad = GpuMonitor(FakeMain(app.primaryScreen()), cfg_bad)
check("6a 失效屏名回落主窗屏",
      mon_bad._resolve_screen() is fake.screen(),
      mon_bad.screen_name())
mon_bad.close()
# 设置里记的屏存在 → 用它（offscreen 只有一屏，用真实屏名验证命中分支）
real_name = app.primaryScreen().name()
cfg_ok = {"settings": {"gpu_monitor_screen": real_name}}
mon_ok = GpuMonitor(FakeMain(None), cfg_ok)   # 主窗屏为 None 也应命中设置值
check("6b 设置屏名命中", mon_ok.screen_name() == real_name, mon_ok.screen_name())
mon_ok.close()
# 空设置 → 主窗所在屏
cfg_empty = {"settings": {"gpu_monitor_screen": ""}}
mon_e = GpuMonitor(FakeMain(app.primaryScreen()), cfg_empty)
check("6c 空设置用主窗屏", mon_e._resolve_screen() is fake.screen())
mon_e.close()

# ------------------------------------------------ 7. 右键菜单
menu = mon._build_menu()
texts = [a.text() for a in menu.actions()]
check("7a 菜单两项", texts == ["退出监控", "打开 ComfyHub"], texts)
menu.deleteLater()

# ------------------------------------------------ 8. 退出监控（落盘打桩）
saved = {}
gm.save_config = lambda c: saved.update(hit=True)
cfg["settings"]["gpu_monitor_enabled"] = True
mon._quit_monitor()
pump(0.05)
check("8a 开关写 False", cfg["settings"]["gpu_monitor_enabled"] is False,
      cfg["settings"]["gpu_monitor_enabled"])
check("8b save_config 被调", saved.get("hit") is True, saved)
check("8c 窗口已关", not mon.isVisible())
check("8d 主窗引用清空", fake._gpu_monitor is None, fake._gpu_monitor)

# 重新开一个验证「打开 ComfyHub」链路
mon2 = GpuMonitor(fake, cfg)
fake._gpu_monitor = mon2
mon2._open_main()
check("8e 打开 ComfyHub → 主窗 restore", fake.opened is True, fake.opened)
mon2.close()

# ------------------------------------------------ 9. i18n + 接线
from app.i18n_en import EN_DICT       # noqa: E402

for key in ("显示显卡监控栏", "显卡监控栏", "退出监控", "打开 ComfyHub",
            "GPU 使用率", "未检测到 NVIDIA 显卡或查询失败", "显存"):
    check(f"9a i18n 键「{key}」", key in EN_DICT)

from app.ui.pages import settings_page as sp_mod     # noqa: E402
check("9b 设置页 _SAVE_LABELS 标签",
      sp_mod.SettingsPage._SAVE_LABELS.get("gpu_monitor_enabled") == "显卡监控栏",
      sp_mod.SettingsPage._SAVE_LABELS.get("gpu_monitor_enabled"))
sp_src = inspect.getsource(sp_mod)
check("9c 设置页 ck_gpu_mon 控件", "ck_gpu_mon" in sp_src)
check("9d _collect 收 gpu_monitor_enabled",
      '"gpu_monitor_enabled"' in sp_src)

from app.ui import main_window as mw_mod             # noqa: E402
mw_src = inspect.getsource(mw_mod)
check("9e 主窗 _sync_gpu_monitor", "_sync_gpu_monitor" in mw_src)
check("9f sig_saved 联动接线",
      "sig_saved.connect(self._sync_gpu_monitor)" in mw_src)
check("9g closeEvent 显式关监控", "_gpu_monitor" in mw_src)

from app.ui import theme as theme_mod                # noqa: E402
q_dark = theme_mod.build_qss("dark")
check("9h 深色 QSS 含 #GpuMonitor", "#GpuMonitor {" in q_dark)
q_light = theme_mod.build_qss("light")
check("9i 浅色自动换色（rgba 三元组走 _LIGHT_MAP）",
      "rgba(233,230,220" in q_light or "#e9e6dc" in q_light,
      q_light[q_light.find("#GpuMonitor"):q_light.find("#GpuMonitor") + 220])

# ------------------------------------------------ 汇总
bad = [n for n, ok, _ in RESULTS if not ok]
print()
print("test_gpu_monitor：%d/%d 通过" % (len(RESULTS) - len(bad), len(RESULTS)))
if bad:
    print("FAILED:")
    for n in bad:
        print("  - " + n)
clean_exit(1 if bad else 0)
