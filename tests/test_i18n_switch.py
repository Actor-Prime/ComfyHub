# -*- coding: utf-8 -*-
"""语言即时切换：拼接行 / 带动态值的行 / 表格单元格文案（2026-12-06）

背景：`apply_language` 是「词表 + 控件树扫描」，只能翻**整串登记**的静态文案。
下列几处是运行时拼出来的，扫描永远命中不了，切语言后原地留在中文：
  · 设置页「更新源：…　·　运行形态：…　·　上次检查：…」
  · 设置页「模型画像：…　·　当前生效：…　·　能力：…」
  · AI 配置行的「能力：工具调用 支持 · 识图 支持」
  · 工作台实例目录卡的「📦  模型 models」（图标 + 名字拼的）
  · 工作台快捷指令「⚡ 体检」（emoji 前缀）
  · 插件表状态格「已禁用」
  · 模型库搜索框占位符（按范围切换）
修法：`apply_language` 在**语言真的变了**时调用页面的 `retranslate()` 钩子，
页面自己用 T()/TK() 重算；扫不到的地方在各调用点补 T()。

本用例覆盖：
1. 中文建窗 → 切英文：上述 7 处全部不含中文
2. 英文 → 切回中文：上述 7 处全部回到中文（双向，不能只单程）
3. 同一语言再 apply 一次是**幂等**的（不重复重建行，不产生副作用）
4. 切换语言不打脏（不弹「有未保存修改」）

用法：.venv_build/Scripts/python.exe tests/test_i18n_switch.py
"""
import os
import re
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import (QApplication, QLabel, QMessageBox,
                               QAbstractButton)

app = QApplication([])
CJK = re.compile(r"[\u4e00-\u9fff]")
# 数据值（模型名 / 时间 / 地址）本来就可能含中文或数字，判定前先剥掉
DATA_NOISE = (
    re.compile(r"\d{2}-\d{2}\s+\d{1,2}:\d{2}"),
    re.compile(r"https?://\S+"),
)

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL'}  {name}"
          + (f"  [{detail}]" if detail and not cond else ""))


def strip_data(text):
    out = text or ""
    for p in DATA_NOISE:
        out = p.sub(" ", out)
    return out


def no_cjk(text):
    return not CJK.search(strip_data(text))


def has_cjk(text):
    return bool(CJK.search(strip_data(text)))


# ---------------------------------------------------------------- 建窗
from app.config import load_config                       # noqa: E402
from app import i18n                                     # noqa: E402
import app.ui.main_window as mw                          # noqa: E402

QMessageBox.exec = lambda self: 0
for _n in ("information", "warning", "critical", "question", "about"):
    if hasattr(QMessageBox, _n):
        setattr(QMessageBox, _n, staticmethod(lambda *a, **k: QMessageBox.Ok))

# 中文态建窗（关键：页面在 zh 下构建，动态文案才会「固化成中文」，
# 这正是线上用户看到的现象；只在 en 下建窗是测不出这个 bug 的）
cfg = load_config()
cfg.setdefault("settings", {})
cfg["settings"].update({"close_behavior": "close", "lang": "zh", "theme": "dark"})
mw.load_config = lambda: cfg
i18n.set_lang("zh")
win = mw.MainWindow()
app.processEvents()

sp = next((win.stack.widget(i) for i in range(win.stack.count())
           if win.stack.widget(i).__class__.__name__ == "SettingsPage"), None)
hp = next((win.stack.widget(i) for i in range(win.stack.count())
           if win.stack.widget(i).__class__.__name__ == "HomePage"), None)
mp = next((win.stack.widget(i) for i in range(win.stack.count())
           if win.stack.widget(i).__class__.__name__ == "ModelsPage"), None)
pp = next((win.stack.widget(i) for i in range(win.stack.count())
           if win.stack.widget(i).__class__.__name__ == "PluginsPage"), None)
ap = next((win.stack.widget(i) for i in range(win.stack.count())
           if win.stack.widget(i).__class__.__name__ == "AiPage"), None)
check("0 主窗与四个目标页都建起来了",
      all(x is not None for x in (sp, hp, mp, pp, ap)))

# 回归沙箱里通常**没有** AI 模型配置 → 画像行是空串，断言无从下手。
# 这里临时塞一条真配置，走的就是生产渲染路径（不是替身），测完还原。
_INJECTED = False
if not getattr(sp, "_profs", None):
    sp._profs = [{"id": "tmp_i18n", "name": "tmp", "model": "mimo",
                  "base_url": "https://api.xiaomimimo.com", "think": "off",
                  "max_tokens": 4000, "caps": {"tools": True, "vision": True}}]
    sp._ai_active = "tmp_i18n"
    sp._refresh_ai_profile()
    _INJECTED = True

# 中文态基线：这些位置此刻应该是**中文**（否则下面的英文断言没有意义）
check("0b 中文态基线：更新状态条是中文",
      "更新源" in sp.lb_upd_state.text(), sp.lb_upd_state.text())
check("0c 中文态基线：模型画像条是中文",
      "模型画像" in sp.lb_ai_profile.text(), sp.lb_ai_profile.text())


# ---------------------------------------------------------------- 断言集合
def probe():
    """采一次样：返回 7 个位置当前的文案（键 → 文本）"""
    out = {}
    out["更新状态条"] = sp.lb_upd_state.text()
    out["模型画像条"] = sp.lb_ai_profile.text()
    # AI 配置行的「能力：…」：取第一行
    cap = ""
    for lb in sp.plist.findChildren(QLabel):
        low = (lb.text() or "").lower()
        if "能力" in lb.text() or "capabilit" in low:
            cap = lb.text()
            break
    if not cap:
        # 本机没配 AI 模型时列表是空的 → 现造一行同源控件测（走的是同一个
        # AiProfileRow 构建路径，测的仍是真代码，不是替身）
        from app.ui.ai_profile_list import AiProfileRow
        row = AiProfileRow({"id": "t", "name": "t", "model": "m",
                            "caps": {"tools": True, "vision": True}},
                           True, None)
        for lb in row.findChildren(QLabel):
            low = (lb.text() or "").lower()
            if "能力" in lb.text() or "capabilit" in low:
                cap = lb.text()
                break
        row.setParent(None)
        row.deleteLater()
    out["配置行能力"] = cap
    # 工作台目录卡标题
    title = ""
    for item in getattr(hp, "_dir_cards", []):
        t_lb = item[3]
        if "模型" in t_lb.text() or "model" in t_lb.text().lower():
            title = t_lb.text()
            break
    out["目录卡标题"] = title
    # 工作台快捷指令（第一个 ⚡ 按钮）
    chip = ""
    if ap is not None:
        for b in ap.findChildren(QAbstractButton):
            if (b.text() or "").startswith("⚡"):
                chip = b.text()
                break
    out["快捷指令"] = chip
    # 插件表状态格（造一行，不依赖本机有没有插件数据）
    st = ""
    if pp is not None:
        w = pp._make_status({"name": "x", "enabled": False}, None, None, None)
        for lb in w.findChildren(QLabel):
            if lb.text():
                st = lb.text()
                break
    out["插件状态格"] = st
    # 模型库搜索框占位符（模拟「切到 HF 镜像范围」这一步）
    if mp is not None:
        mp._set_search_hint(1)
        out["搜索占位符"] = mp.ed_search.placeholderText()
    return out


def count_rows():
    """AI 配置列表行数（用于幂等断言：语言没变不该重建行）"""
    try:
        return sum(1 for _ in range(sp.plist._v.count()))
    except Exception:
        return -1


# ---------------------------------------------------------------- 1. 切英文
rows_before = count_rows()
dirty_before = bool(getattr(sp, "_dirty_state", False))
n = i18n.apply_language(win, "en")
app.processEvents()
P = probe()

check("1a apply_language(en) 有替换量", n > 0, str(n))
check("1b 更新状态条已英文", no_cjk(P["更新状态条"]), P["更新状态条"])
check("1c 模型画像条已英文", no_cjk(P["模型画像条"]), P["模型画像条"])
check("1d 配置行「能力」已英文", P["配置行能力"] and no_cjk(P["配置行能力"]),
      P["配置行能力"])
check("1e 工作台目录卡标题已英文", P["目录卡标题"] and no_cjk(P["目录卡标题"]),
      P["目录卡标题"])
check("1f 快捷指令按钮已英文（emoji 保留）",
      P["快捷指令"].startswith("⚡") and no_cjk(P["快捷指令"]), P["快捷指令"])
check("1g 插件状态格「已禁用」已英文", P["插件状态格"] and no_cjk(P["插件状态格"]),
      P["插件状态格"])
check("1h 模型库搜索占位符已英文", P.get("搜索占位符") and no_cjk(P["搜索占位符"]),
      P.get("搜索占位符", ""))
check("1i 切语言不打脏（不弹未保存修改）",
      bool(getattr(sp, "_dirty_state", False)) == dirty_before,
      f"{dirty_before} → {getattr(sp, '_dirty_state', None)}")

# ---------------------------------------------------------------- 2. 幂等
rows_en = count_rows()
i18n.apply_language(win, "en")      # 同一语言再来一次
app.processEvents()
check("2a 同语言重复 apply 不重复建行（幂等）",
      count_rows() == rows_en, f"{rows_en} → {count_rows()}")
check("2b 同语言重复 apply 文案不变", no_cjk(sp.lb_upd_state.text()),
      sp.lb_upd_state.text())

# ---------------------------------------------------------------- 3. 切回中文
i18n.apply_language(win, "zh")
app.processEvents()
Z = probe()
check("3a 更新状态条回中文", "更新源" in Z["更新状态条"], Z["更新状态条"])
check("3b 模型画像条回中文", "模型画像" in Z["模型画像条"], Z["模型画像条"])
check("3c 配置行「能力」回中文", "能力" in Z["配置行能力"], Z["配置行能力"])
check("3d 工作台目录卡标题回中文", "模型" in Z["目录卡标题"], Z["目录卡标题"])
check("3e 快捷指令回中文", "体检" in Z["快捷指令"], Z["快捷指令"])
check("3f 插件状态格回中文", "已禁用" in Z["插件状态格"], Z["插件状态格"])
check("3g 搜索占位符回中文", has_cjk(Z.get("搜索占位符", "")),
      Z.get("搜索占位符", ""))

# ---------------------------------------------------------------- 汇总
if _INJECTED:                       # 还原临时配置，别影响后续用例/落盘
    sp._profs = []
    sp._ai_active = ""

bad = [r for r in RESULTS if not r[1]]
print(f"\n{len(RESULTS) - len(bad)}/{len(RESULTS)} 通过")
if bad:
    print("失败项：")
    for name, _ok, detail in bad:
        print(f"  · {name}  [{detail}]")
sys.exit(1 if bad else 0)
