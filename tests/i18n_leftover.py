# -*- coding: utf-8 -*-
"""英文包补词工具：导出「英文模式下仍显示中文」的控件文案。

用途：给 app/i18n_en.py 补漏译。静态扫描抓不到用辅助函数拼出来的行文案
（如 _Row() 生成的行标签、表格刷新后的表头），只能靠运行时导出。

用法：.venv_build/Scripts/python.exe tests/i18n_leftover.py [out.txt]
输出：默认 tests/_i18n_left.txt。**列数有两种**：
  · 控件树静态文本（QLabel/Button/LineEdit/Tab/Header…）→ 2 列 `<控件类型>\\t<中文原文>`
  · 富文本/纯文本控件（QTextBrowser/QTextEdit/QPlainTextEdit）→ 3 列
    `<控件类型>\\t<页面>\\t<中文原文>`（多一列页面，便于按页排期）
  两列的老格式没动，补强前的基线（19 条）仍可直接对比。

口径：**只报告、不阻塞**。不加断言、不改退出码、不判红绿 —— 残留多少都不影响跑测试。

2026-12-05 补强（QA 验收提出）：`QTextBrowser/QTextEdit/QPlainTextEdit` 的内容
不进控件树文本扫描（它们不是 QLabel，文本在 document 里），所以之前
「快照/备份详情面板英文标题 + 中文正文」的中英混排差点被漏掉。现在把这三类加入
白名单，逐行 `toPlainText()` 抓中文。三类控件里大量是**运行时**内容（日志台、
AI 回复正文、用户可编辑的提示词模板），因此逐行过滤「明显动态串」：
时间、日期、路径、UNC、环境变量、URL、版本号 —— 否则日志一行就把真残留淹掉。
另把 `LogConsole`（运行日志台，内容 100% 是运行时中文日志）整体排除，并在输出里
单列「已排除」计数（`I18N_SHOW_SKIPPED=1` 可打印明细），避免"看不见就算干净"的错觉。
过滤**不含版本号**：`内核版本：0.41.0` 是静态模板，正是要补的词，按版本号过滤会误删。

已知盲区（下一轮可补）：详情面板正文只在「选中某一行」时才渲染，而巡检不做选中，
所以只会抓到未选中时的空态占位 `选中上方条目查看环境详情`；要覆盖正文需巡检里先选一行。
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, ROOT)

from PySide6.QtCore import Qt        # noqa: E402
from PySide6.QtWidgets import (      # noqa: E402
    QApplication, QLabel, QAbstractButton, QGroupBox, QLineEdit, QTabWidget,
    QTableWidget, QTextBrowser, QTextEdit, QPlainTextEdit,
)

app = QApplication([])
CJK = re.compile(r"[\u4e00-\u9fff]")


def trace(msg):
    """进度跟踪（`I18N_TRACE=1` 时打印到 stderr）——巡检卡住时用来定位阶段"""
    if os.environ.get("I18N_TRACE"):
        sys.stderr.write(f"[trace] {msg}\n")
        sys.stderr.flush()

# 明显动态串：时间 / 日期 / 路径 / UNC / 环境变量 / URL。
# 这些行每次运行都不一样，抄进词表没有意义，留着只会把真残留淹掉。
# ⚠️ 故意**不**过滤版本号：`内核版本：0.41.0` 这种行是**静态模板**（每版固定、
#   需要补词的正是「内核版本：」这几个字），按版本号过滤会把详情面板的真残留误删 ——
#   2026-12-05 QA 自测时发现并改口径：只滤「随运行变化」的部分。
NOISE = (
    re.compile(r"[A-Za-z]:[\\/]"),             # F:\  C:/
    re.compile(r"\\\\"),                       # UNC \\server\share
    re.compile(r"%[A-Za-z_]{3,}%"),            # %APPDATA%
    re.compile(r"https?://"),                  # 网址
    re.compile(r"\d{4}-\d{2}-\d{2}"),          # 2026-12-05
    re.compile(r"\d{2}-\d{2}\s+\d{1,2}:\d{2}"),  # 12-05 23:30
    re.compile(r"\d{1,2}:\d{2}:\d{2}"),        # 23:35:08
)
# 内容 100% 是运行时日志的控件（objectName），整体跳过并单独计数
# AiPersona = 设置页的 AI 人设/系统提示词模板：它是**给模型的中文指令**，
# 不是界面文案，翻成英文会改变模型行为（团队 2026-12-05 拍板列为例外）。
DYNAMIC_OBJECTS = {"LogConsole": "运行日志台，整体跳过",
                   "AiPersona": "AI 人设提示词模板（给模型的中文指令，不翻）"}

# 用户自己的数据（objectName / 祖先 objectName）→ 不是界面文案，整体跳过。
# 判据与 AiPersona 同理：翻译它等于**改用户内容**，不是补漏译（2026-12-06）。
#   ChatRow   AI 对话的气泡/选项按钮：内容是用户输入、AI 回复、历史会话回放
#   RowTitle/RowDesc/TbMeta  工具台卡片的名称/描述/元信息：值来自用户
#            自己写的 config.json（如 Krea2 灵感工坊），换语言也不该跟着变
USER_DATA_OBJECTS = {
    "RowTitle": "工具台名称（用户 config.json 的 name）",
    "RowDesc": "工具台描述（用户 config.json 的 desc）",
    "TbMeta": "工具台元信息（模板名等，来自用户配置/工作流文件名）",
}

# 页面类名 → 导航名（报告里按页面分组用；不用 nav 文本，避免又受语言影响）
PAGE_NAME = {
    "HomePage": "工作台", "ComfyuiPage": "ComfyUI", "PluginsPage": "插件管理",
    "EnvPage": "环境管理", "ModelsPage": "模型库", "WorkflowPage": "工作流",
    "AiPage": "AI 助手", "ToolbenchPage": "工具台", "ConsolePage": "控制台",
    "SettingsPage": "系统设置",
}

from app.config import load_config       # noqa: E402
from app import i18n as _i18n           # noqa: E402
from app.ui import main_window as mw     # noqa: E402

# 巡检是**非交互**程序：任何模态弹窗（检测失败的提示框、错误对话框）都会让
# offscreen 进程永久挂住（2026-12-05 实测：补详情正文扫描后卡死 13 分钟）。
# 这里把 QMessageBox 的 exec / 静态方法改成立即返回，巡检期间不弹任何框。
from PySide6.QtWidgets import QMessageBox      # noqa: E402

QMessageBox.exec = lambda self: 0          # 巡检期间不弹任何模态框
for _name in ("information", "warning", "critical", "question", "about"):
    if hasattr(QMessageBox, _name):
        setattr(QMessageBox, _name, staticmethod(lambda *a, **k: QMessageBox.Ok))

cfg = load_config()
cfg.setdefault("settings", {})
cfg["settings"].update({"close_behavior": "close", "lang": "en", "theme": "dark"})
mw.load_config = lambda: cfg
trace('MainWindow 建好')
win = mw.MainWindow()
app.processEvents()
trace('MainWindow 构建 + 首轮事件完成')
# 切一遍所有页面：触发 on_show 刷新与导航补扫，覆盖动态文案
for i in range(win.stack.count()):
    win.nav.setCurrentRow(i)
    app.processEvents()
win.nav.setCurrentRow(0)
app.processEvents()
trace('10 个页面切完并回到工作台')

user_data_hits = []    # (控件类型, 页面, 原因) 用户数据，不算残留


def _page_of(w):
    """控件所属页面名（沿父链走到 stack 的直接子控件）"""
    p = w.parent()
    while p is not None:
        if p.parent() is win.stack:
            return PAGE_NAME.get(p.__class__.__name__, p.__class__.__name__)
        p = p.parent()
    return "-"


def _user_data_reason(w):
    """用户/运行时内容 → 返回原因；否则返回空串（2026-12-06）

    词表只覆盖界面文案。这些控件的文字是用户自己的数据（AI 对话正文、
    工具台 name/desc、工作流模板名），翻它等于改用户内容 —— 与 AiPersona
    同理，列为例外而不是补词。
    """
    name = w.objectName()
    if name in USER_DATA_OBJECTS:
        return USER_DATA_OBJECTS[name]
    p = w.parent()
    while p is not None:
        if p.objectName() == "ChatRow":
            return "AI 对话内容（用户消息 / AI 回复 / 选项按钮）"
        p = p.parent()
    return ""


def _put(t, kind, w):
    """记一条残留；用户数据 / 已译值先剔除（否则巡检永远清不干净）"""
    why = _user_data_reason(w)
    if why:
        user_data_hits.append((kind, _page_of(w), why))
        return
    # 有些译文必须**故意保留中文**（「中文搜索自动换词：写实→realistic …」）。
    # 这类串是词表的**值**，英文模式下当然是中文 —— 是正确结果，不是残留。
    if _i18n.is_translation_value(t):
        return
    left.setdefault(t, kind)


left = {}          # 原文 -> 控件类型（控件树静态文本，2 列口径，与补强前一致）
for w in win.findChildren(QLabel):
    t = w.text()
    if t and CJK.search(t):
        _put(t, "QLabel", w)
for w in win.findChildren(QAbstractButton):
    t = w.text()
    if t and CJK.search(t):
        _put(t, "Button", w)
for w in win.findChildren(QGroupBox):
    t = w.title()
    if t and CJK.search(t):
        _put(t, "GroupBox", w)
for w in win.findChildren(QLineEdit):
    for t in (w.placeholderText(), w.toolTip()):
        if t and CJK.search(t):
            _put(t, "LineEdit", w)
for w in win.findChildren(QTabWidget):
    for i in range(w.count()):
        if CJK.search(w.tabText(i)):
            left.setdefault(w.tabText(i), "Tab")
for w in win.findChildren(QTableWidget):
    for c in range(w.columnCount()):
        it = w.horizontalHeaderItem(c)
        if it and it.text() and CJK.search(it.text()):
            left.setdefault(it.text(), "Header")

base_n = len(left)


def _kind_of(w):
    # QTextBrowser 是 QTextEdit 的子类：先判更具体的类型，免得都记成 QTextEdit
    if isinstance(w, QTextBrowser):
        return "QTextBrowser"
    if isinstance(w, QPlainTextEdit):
        return "QPlainTextEdit"
    return "QTextEdit"


def _dynamic_reason(w, page):
    """整控件跳过 → 返回原因；否则返回空串

    主判据是 objectName（LogConsole / AiPersona）。AI 人设那块的 objectName 由
    工程师随后落地，落地前用「设置页 + 正文以默认模板首行开始」兜底识别，
    免得例外没生效、8 行提示词继续淹没真残留。落地后第一分支命中，兜底自然失效。
    """
    name = w.objectName()
    if name in DYNAMIC_OBJECTS:
        return DYNAMIC_OBJECTS[name]
    if (isinstance(w, QPlainTextEdit) and page == "系统设置"
            and (w.toPlainText() or "").lstrip().startswith("你是我的 ComfyUI")):
        return "AI 人设提示词模板（兜底识别：objectName=AiPersona 尚未落地）"
    return ""


text_hits = []        # (控件类型, 页面, 原文)
skipped_dynamic = []  # (控件类型, 页面, 被过滤原因)
# QTextBrowser 已被 QTextEdit 包含（子类），这里只遍历 QTextEdit + QPlainTextEdit，
# 避免同一个控件被抓两遍。
for w in list(win.findChildren(QTextEdit)) + list(win.findChildren(QPlainTextEdit)):
    kind = _kind_of(w)
    page = _page_of(w)
    why = _dynamic_reason(w, page)
    if why:
        skipped_dynamic.append((kind, page, why))
        continue
    # 占位符：QPlainTextEdit 的占位符 _translate_tree 会扫，但 QTextBrowser/QTextEdit
    # **不扫**（它们不在 QLineEdit/QPlainTextEdit 那两个分支里）→ 运行时切语言会留中文。
    # 这里一并抓，免得象详情面板空态那种文案再次漏掉。
    ph = w.placeholderText() if hasattr(w, "placeholderText") else ""
    if ph and CJK.search(ph) and not any(p_.search(ph) for p_ in NOISE):
        text_hits.append((kind + "[placeholder]", page, ph.strip()))
    for raw in (w.toPlainText() or "").splitlines():
        line = raw.strip()
        if not line or not CJK.search(line):
            continue
        noise = next((p.pattern for p in NOISE if p.search(line)), "")
        if noise:
            skipped_dynamic.append((kind, page, f"{noise} → {line[:60]}"))
            continue
        text_hits.append((kind, page, line))

# 去重（同一句可能在多个页面出现）：按原文去重，保留首次出现的控件/页面
seen = set()
uniq_hits = []
for kind, page, line in text_hits:
    if line in seen:
        continue
    seen.add(line)
    uniq_hits.append((kind, page, line))


# ---------- 详情面板正文（_render_meta）专项 ----------
# 详情正文**只有选中某一行时才渲染**（_show_detail），上面那轮扫描是空选中状态，
# 只能抓到空态占位。这里回到环境管理页、给快照表选首行、抓正文（2026-12-05 团队要求补这个盲区）。
# ⚠️ 为什么**不** pump 事件循环：实测 `app.processEvents()` 会把后台的环境检测/依赖检查
#    线程的重活（探测 torch/GPU）拉起来跑，巡检因此卡死 13 分钟（2026-12-05 实测）。
#    `selectRow` → `itemSelectionChanged` → `_on_sel_changed` 是**直连信号、同步生效**，
#    `setHtml` 也是同步的，所以这里显式调一次 `_show_detail()` 兜底即可，无需事件循环；
#    抓完再校验正文标题含该行名称，确保不是旧内容（见下方 stale 检查）。


def _meta_strings(meta):
    """meta 里的**数据值**（插件名/模型名/事件/时间…）——它们是数据不是界面文案，
    先在行里剥掉再判中文，否则中文插件名会被误报成残留。"""
    out = set()
    if not isinstance(meta, dict):
        return out
    for k in ("event", "created", "kernel"):
        if meta.get(k):
            out.add(str(meta[k]))
    for p in meta.get("plugins") or []:
        for k in ("name", "version"):
            if p.get(k):
                out.add(str(p[k]))
    for wf in meta.get("workflows") or []:
        out.add(str(wf))
    for m in meta.get("models") or []:
        for k in ("subdir", "name", "sha256"):
            if m.get(k):
                out.add(str(m[k]))
                out.add(str(m[k])[:16])
    return {s for s in out if s}


# 合成 meta：没有真实条目时走同一条渲染路径（值全 ASCII，正文里剩下的中文
# 只可能来自模板，检测结果与有无备份数据无关）
SYNTH = {"event": "manual", "created": "2026-01-01 00:00:00", "kernel": "1.0.0",
         "plugins": [{"name": "plugX", "enabled": True, "version": "1.0"},
                     {"name": "plugY", "enabled": False, "version": "1.0"}],
         "workflows": ["wf1.json"], "models": [{"subdir": "checkpoints",
                                                "name": "m.safetensors",
                                                "size": 2048, "sha256": "a" * 64}]}

detail_hits = []      # (控件类型, 页面, 原文)
detail_mode = "未执行（没有环境管理页）"
env_idx = next((i for i in range(win.stack.count())
                if win.stack.widget(i).__class__.__name__ == "EnvPage"), -1)
if env_idx >= 0:
    trace(f'切到环境管理页 idx={env_idx}')
    win.nav.setCurrentRow(env_idx)      # 直连信号：同步刷列表，不需要 pump
    trace('环境管理页 on_show 完成')
    envp = win.stack.widget(env_idx)
    tb = getattr(envp, "tb", None)
    page_name = PAGE_NAME.get(envp.__class__.__name__, "环境管理")
    modes = []

    def scan_body(body, data_vals, label):
        """抓一段正文：先剥数据值再判中文；返回 (非空行数, 命中数)"""
        lines = [x.strip() for x in (body or "").splitlines() if x.strip()]
        hits = 0
        for line in lines:
            if not CJK.search(line):
                continue
            probe = line
            for v in sorted(data_vals, key=len, reverse=True):
                probe = probe.replace(v, "")
            if not CJK.search(probe):
                continue                      # 中文只出现在数据值里 → 不是残留
            if any(p.search(line) for p in NOISE):
                skipped_dynamic.append(("QTextBrowser", page_name,
                                        f"动态串 → {line[:60]}"))
                continue
            if line not in [h[2] for h in detail_hits]:
                detail_hits.append(("QTextBrowser", page_name, line))
            hits += 1
        modes.append(f"{label}（正文 {len(lines)} 行）")
        return hits

    if tb is not None and tb.rowCount() > 0:
        trace(f'表内 {tb.rowCount()} 行，选首行')
        tb.selectRow(0)                 # selectRow → itemSelectionChanged 是直连、同步
        envp._show_detail()             # 兜底再同步渲染一次（不 pump，见上方注释）
        trace('首行选中 + 详情同步渲染完成')
        raw_name = tb.item(0, 1).data(Qt.UserRole) if tb.item(0, 1) else ""
        kind0 = tb.item(0, 0).data(Qt.UserRole) if tb.item(0, 0) else ""
        # 防「抓到旧内容」：正文标题必须含该行名称（与 _render_meta 的标题口径一致）
        _b = envp.detail.toPlainText() or ""
        if raw_name and raw_name not in _b:
            print(f"  [warn] 详情正文疑似未刷新（标题不含 {raw_name}），"
                  f"本条结果仅供参考：{_b[:40]!r}")
        data_vals = set()
        try:
            from app.tools import EnvBackup, Rescue
            inst = envp._inst() or {}
            if kind0 == "备份":
                meta = EnvBackup(inst.get("comfyui_path", ""),
                                 inst.get("python_path", "")).load_meta(raw_name)
            else:
                meta = Rescue(inst.get("comfyui_path", "")).load_meta(raw_name)
            data_vals = _meta_strings(meta)
        except Exception as e:                     # noqa: BLE001
            print(f"  [warn] 读 meta 失败（数据值未剥离）: {e}")
        scan_body(_b, data_vals, f"真实条目 {raw_name}")

    # 合成 meta 永远再跑一遍：真实那行可能是「旧条目（无 meta）」分支，
    # 只靠它覆盖不到事件/插件/工作流/模型这些分支。值全 ASCII，正文里剩下的中文
    # 只可能来自模板（不写盘、不建备份，仅渲染到已有控件里）。
    from app.ui.pages.env_page import _render_meta
    trace('准备合成 meta 渲染')
    _html = _render_meta("备份", "20260101_000000_synth", SYNTH)
    trace(f'_render_meta 返回 {len(_html)} 字符')
    envp.detail.setHtml(_html)          # setHtml 同步生效，无需 pump
    trace('合成 meta 渲染完成')
    scan_body(envp.detail.toPlainText(), set(), "合成 meta")
    envp.detail.clear()                # 还原成空面板，别让巡检改变窗口状态
    trace('详情面板已清空')
    detail_mode = " + ".join(modes)
    # 详情正文这批也算文本控件命中，但**单独成组**输出（便于判断 _render_meta 是否改干净）
    seen.update(l for _k, _p, l in detail_hits)

out = [f"{v}\t{k}" for k, v in left.items()]
out += [f"{kind}\t{page}\t{line}" for kind, page, line in uniq_hits]
out += [f"{kind}\t{page}\t{line}" for kind, page, line in detail_hits]
txt = "\n".join(out)
trace('写文件前')
path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "tests", "_i18n_left.txt")
with open(path, "w", encoding="utf-8") as f:
    f.write(txt)

print(f"残留 {len(out)} 条 → {path}")
print(f"  其中控件树静态文本 {base_n} 条（补强前基线口径，未变）"
      f" + 文本控件 {len(uniq_hits)} 条 + 详情正文 {len(detail_hits)} 条")
print(f"  已按动态串过滤 {len(skipped_dynamic)} 行（时间/日期/路径/UNC/环境变量/URL/日志台/提示词模板）")
if user_data_hits:
    uniq_ud = {}
    for kind, page, why in user_data_hits:
        uniq_ud.setdefault(why, []).append(f"{kind}@{page}")
    print(f"  已按「用户数据」跳过 {len(user_data_hits)} 处（不是界面文案，不翻）：")
    for why, items in uniq_ud.items():
        print(f"    · {why}：{len(items)} 处（{', '.join(sorted(set(items)))}）")
if uniq_hits:
    print("\n文本控件命中（控件 / 页面 / 原文）：")
    for kind, page, line in uniq_hits:
        print(f"  {kind:15s} {page:10s} {line}")
print(f"\n详情正文命中（{detail_mode}）：")
if detail_hits:
    for kind, page, line in detail_hits:
        print(f"  {kind:15s} {page:10s} {line}")
else:
    print("  （无）")
if os.environ.get("I18N_SHOW_SKIPPED"):
    print("\n被过滤的动态行（排查用，设 I18N_SHOW_SKIPPED=1 才打印）：")
    for kind, page, why in skipped_dynamic:
        print(f"  {kind:15s} {page:10s} {why}")
trace('输出完成，准备关窗')
win.cfg["settings"]["close_behavior"] = "close"
win.close()
trace('窗口已 close')
