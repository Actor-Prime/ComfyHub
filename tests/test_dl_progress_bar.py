# -*- coding: utf-8 -*-
"""修复窗口「命令行式单行进度条」回归（2026-12-03 客户反馈「下载进度 0% 刷屏」）

背景：客户装 AMD 机器，修复窗口里下 608MB 的 ROCm torch wheel，日志区每 2 秒
追加一行 `↓ torch-...whl: 1.0/608.6 MB (0%)`，10 分钟几百行、百分比一直是 0
（608MB 的 1~2MB 连 1% 都不到），看着像卡死。要求改成 tqdm 那种单行原地刷新。

改法见 app/dl_progress.py + env_page.FixDialog.add()。**本轮最重要的回归点**：
渲染后的行必须仍然以 `↓ 文件名: 已下/总量 MB (p%)` 开头，因为三处都在解析它
（env_page.FixWorker._DL_RE / FixWorker._track、component_card._on_log）。

覆盖：
  1. render_bar：0 / 1 / 0.5 / 越界 / width=1
  2. parse_line：标准行、前导空格、×8 线程后缀、非进度行
  3. 渲染行仍被 FixWorker._DL_RE 吃下（含 pct 数值正确）、
     ComponentCard._on_log 仍认这行、tracker 里的文件名仍能取出
  4. ProgressTracker：速度/ETA 数值、换文件名不串速度、进度回退不出负速度、
     跳变噪声丢弃
  5. FixDialog.add()：同文件原地刷新（blockCount 只涨 1）、换文件新起一行、
     中间插普通行后同名进度新起一行、普通行内容完好
  6. 任何一行都不含 \r（QPlainTextEdit 不认回车覆盖）

用法：
  APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen \
    .venv_build/Scripts/python.exe tests/test_dl_progress_bar.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# 配置/日志落盘隔离：别碰用户真实的 %APPDATA%\ComfyHub
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="ch_dlprog_appdata_")

PASS = 0
FAIL = 0

WHL = "torch-2.10.0+rocm7.14.0a20260611-cp313-cp313-win_amd64.whl"


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}  {detail}")


def raw_line(cur, total=608.6, pct=0, name=WHL):
    """数据源（app/bootstrap.py 764 行）的真实格式，行尾带 ×8 线程"""
    return f"  ↓ {name}: {cur:.1f}/{total:.1f} MB ({pct}%) ×8 线程"


# ---------------- 1. render_bar ----------------
def test_render_bar(dp):
    print("[1] render_bar")
    W = dp.BAR_WIDTH
    b = dp.render_bar(0.0)
    check(f"frac=0 → 全 ░（{W} 格）", b == "░" * W, repr(b))
    b = dp.render_bar(1.0)
    check(f"frac=1 → 全 █（{W} 格）", b == "█" * W, repr(b))
    b = dp.render_bar(0.5, 18)
    check("frac=0.5 width=18 → 9 实心", b.count("█") == 9 and b.count("░") == 9, repr(b))
    check("frac=-1 钳到 0", dp.render_bar(-1.0) == "░" * W, repr(dp.render_bar(-1.0)))
    check("frac=2 钳到 1", dp.render_bar(2.0) == "█" * W, repr(dp.render_bar(2.0)))
    check("width=1 可用", dp.render_bar(0.9, 1) == "█", repr(dp.render_bar(0.9, 1)))
    check("width=0 按 1 处理", len(dp.render_bar(0.0, 0)) == 1, repr(dp.render_bar(0.0, 0)))
    check("块字符是 U+2588/U+2591（不是 =/-）",
          "\u2588" in dp.render_bar(0.5) and "\u2591" in dp.render_bar(0.5))
    check("条子长度不涨（行宽预算已被 QA 实测卡死 ≤18）", W <= 18, str(W))


# ---------------- 2. parse_line ----------------
def test_parse_line(dp):
    print("[2] parse_line")
    d = dp.parse_line(raw_line(12.3))
    check("标准行命中", d is not None, repr(d))
    if d:
        check("name 解析正确", d["name"] == WHL, d["name"])
        check("cur=12.3", abs(d["cur"] - 12.3) < 1e-6, d["cur"])
        check("total=608.6", abs(d["total"] - 608.6) < 1e-6, d["total"])
        check("pct=0", d["pct"] == 0, d["pct"])
    check("前导空格不影响",
          dp.parse_line("      " + raw_line(5.0)) is not None)
    check("中文冒号也能吃", dp.parse_line(f"↓ {WHL}：5.0/608.6 MB (1%)") is not None)
    check("×8 线程 后缀不影响 pct",
          dp.parse_line(raw_line(7.0, pct=1))["pct"] == 1)
    check("随便什么 → None", dp.parse_line("随便什么") is None)
    check("空串 → None", dp.parse_line("") is None)
    check("普通日志行 → None", dp.parse_line("== 开始下载 torch") is None)

    # chunked 镜像（bootstrap.py:994）：只有已下载 MB，没有总量和百分比
    d2 = dp.parse_line(f"  ↓ {WHL}: 12.3 MB")
    check("无总量形态命中", d2 is not None, repr(d2))
    if d2:
        check("无总量 → total=0.0", d2["total"] == 0.0, d2["total"])
        check("无总量 → pct=0", d2["pct"] == 0, d2["pct"])
        check("无总量 → cur 仍正确", abs(d2["cur"] - 12.3) < 1e-6, d2["cur"])
        check("无总量 → name 正确", d2["name"] == WHL, d2["name"])
    check("无总量的渲染行也能被自己重新解析（幂等）",
          dp.parse_line(dp.ProgressTracker(width=14).update(WHL, 5.0, 0.0, 0)) is not None)


# ---------------- 3. 三个解析器兼容 ----------------
def test_parsers_compat(dp):
    print("[3] 渲染后仍可被现有解析器吃下（本轮最重要的回归点）")
    from app.ui.pages.env_page import FixWorker
    tr = dp.ProgressTracker()
    line = tr.update(WHL, 121.0, 608.6, 19, now=1000.0)
    print("    渲染行：" + line)
    m = FixWorker._DL_RE.search(line)
    check("FixWorker._DL_RE 命中", m is not None, line)
    if m:
        check("_DL_RE 文件名仍以 torch 开头", m.group(1).strip().startswith("torch-"),
              m.group(1))
        check("_DL_RE 文件名仍保留扩展名", m.group(1).strip().endswith(".whl"),
              m.group(1))
        check("_DL_RE 已下 MB 正确", abs(float(m.group(2)) - 121.0) < 0.06, m.group(2))
        check("_DL_RE 总量 MB 正确", abs(float(m.group(3)) - 608.6) < 0.06, m.group(3))
        check("_DL_RE 百分比正确", int(m.group(4)) == 19, m.group(4))
    check("行首是 ↓（component_card 用 startswith 挑行）", line.startswith("↓"), line[:8])
    check("行里不含 \\r", "\r" not in line)

    # 短文件名必须原样透传：省略只对超长名字生效，否则 _DL_RE 的 group(1)
    # 和 FixWorker._files 的键就对不上了（进度详情会变成「下载 x」空白）
    short = "clip_l.safetensors"
    l_short = dp.ProgressTracker().update(short, 3.0, 9.1, 33, now=1.0)
    m2 = FixWorker._DL_RE.search(l_short)
    check("短文件名原样透传（不被省略）",
          m2 is not None and m2.group(1).strip() == short,
          m2.group(1) if m2 else l_short)

    # 无总量的行：_DL_RE 本来就不认（它要求 total+pct），所以不受影响；
    # 但渲染后仍须以 ↓ 开头，component_card 才挑得到
    l_nototal = dp.ProgressTracker(width=14).update(WHL, 12.3, 0.0, 0)
    check("无总量行以 ↓ 开头", l_nototal.startswith("↓"), l_nototal)
    check("无总量行不含 \\r", "\r" not in l_nototal)
    check("无总量行仍被 component_card 认（startswith ↓）",
          l_nototal.lstrip().startswith("↓"))

    # ComponentCard._on_log 只碰 self.lb_log.setText，可脱壳直接调（真实现，非断言替代）
    class _Lb:
        def __init__(self):
            self.text = ""

        def setText(self, s):            # noqa: N802 （Qt 命名）
            self.text = s

    class _Card:
        def __init__(self):
            self.lb_log = _Lb()

    from app.ui.pages.component_card import ComponentCard
    fake = _Card()
    ComponentCard._on_log(fake, line)
    check("ComponentCard._on_log 认这行", fake.lb_log.text == line,
          repr(fake.lb_log.text[:40]))

    # FixWorker._track() 的阶段判定：进度行必须被判成「下载组件」阶段 3。
    # 直接造一个真 worker（QThread 不 start 就不会跑 run，纯逻辑可调）。
    real = FixWorker(3, "torch", {})
    stages, pcts = [], []
    real.sig_stage.connect(stages.append)
    real.sig_progress.connect(lambda p, _d: pcts.append(p))
    # 生产里 _track 吃的是 bootstrap 的**原始行**（sig_log 直连 FixDialog.add），
    # 不是渲染后的行 —— 这里按生产口径喂原始行
    real._track(raw_line(121.0, pct=19))
    check("_track 把进度行判成阶段 3（下载组件）", stages == [3], str(stages))
    check("_track 记下了该文件的进度",
          WHL in real._files and abs(real._files[WHL][1] - 121.0) < 0.06,
          str(real._files))
    check("_track 换算出非零总进度", bool(pcts) and pcts[-1] > 8, str(pcts))


# ---------------- 4. ProgressTracker ----------------
def test_tracker(dp):
    print("[4] ProgressTracker 速度 / ETA")
    tr = dp.ProgressTracker()
    l0 = tr.update(WHL, 10.0, 608.6, 1, now=100.0)
    check("首个样本不显示速度", "MB/s" not in l0, l0)
    check("首个样本仍含条与百分比", "░░" in l0 and "(1%)" in l0, l0)
    l1 = tr.update(WHL, 20.0, 608.6, 3, now=102.0)
    l2 = tr.update(WHL, 30.0, 608.6, 4, now=104.0)
    # 速度 = (30-10)/(104-100) = 5.0 MB/s
    check("速度≈5.0 MB/s（容差 10%）", "5.0 MB/s" in l2, l2)
    remain = 608.6 - 30.0
    want_eta = dp.fmt_eta(remain / 5.0)
    check(f"ETA≈剩余/速度（{want_eta}）", f"ETA {want_eta}" in l2, l2)
    check("第三行仍含最新 MB 数", "30.0/608.6" in l2, l2)

    # 换文件名 → 采样清空，速度不能接着上一个文件算下去。
    # 判别性设计：上一个文件末尾是 (104s, 30MB)，这里给 (106s, 40MB) ——
    # 若没清空就会算出 (40-30)/2 = 5.0 MB/s 这种「看着正常」的假速度。
    l3 = tr.update("other-model.safetensors", 40.0, 100.0, 40, now=106.0)
    check("换文件后首行不显示速度（采样已清空）", "MB/s" not in l3, l3)
    l4 = tr.update("other-model.safetensors", 50.0, 100.0, 50, now=108.0)
    check("换文件后按新采样算出速度", "5.0 MB/s" in l4, l4)

    # 进度回退（换源重下）→ 不出负速度、ETA 只有合法值
    tr2 = dp.ProgressTracker()
    tr2.update(WHL, 100.0, 608.6, 16, now=200.0)
    tr2.update(WHL, 200.0, 608.6, 32, now=202.0)
    l5 = tr2.update(WHL, 5.0, 608.6, 0, now=204.0)
    check("回退后不出速度（历史作废）", "MB/s" not in l5, l5)
    check("回退后的行里没有负号速度", " -" not in l5, l5)
    l6 = tr2.update(WHL, 15.0, 608.6, 2, now=206.0)
    check("回退后重新算出正速度", "5.0 MB/s" in l6, l6)

    # 跳变噪声（>100MB/s）→ 丢弃旧样本，不出离谱速度
    tr3 = dp.ProgressTracker()
    tr3.update(WHL, 1.0, 608.6, 0, now=300.0)
    l7 = tr3.update(WHL, 600.0, 608.6, 98, now=302.0)
    check("跳变噪声不显示速度", "MB/s" not in l7, l7)
    l8 = tr3.update(WHL, 601.0, 608.6, 98, now=304.0)
    check("噪声后恢复成正常速度", "0.5 MB/s" in l8, l8)

    # pct 越界钳制 / 超长文件名中间省略（保留扩展名）
    tr4 = dp.ProgressTracker()
    check("pct 上限钳到 100", "(100%)" in tr4.update(WHL, 608.6, 608.6, 180))
    check("pct 下限钳到 0", "(0%)" in tr4.update(WHL, 1.0, 608.6, -5))
    long_name = "a" * 80 + "-cp313-win_amd64.whl"
    l9 = dp.ProgressTracker().update(long_name, 1.0, 10.0, 10)
    check("超长文件名中间省略（前 24 格 + … + 后 12 格）",
          ("↓ " + "a" * 24 + "…in_amd64.whl") in l9, l9)
    check("省略后仍保留扩展名", ".whl" in l9, l9)
    check("省略后的文件名正好 37 字符 / 37 格",
          len(dp.short_name(long_name)) == 37
          and dp.cell_width(dp.short_name(long_name)) == 37,
          f"{len(dp.short_name(long_name))} 字符 / {dp.cell_width(dp.short_name(long_name))} 格")

    # 中文名按**显示格**截断（2026-12-03 QA：按字符数截断会低估 1.71 倍宽度）
    cn_name = "中文模型文件名超长测试" * 5 + ".safetensors"
    cn_short = dp.short_name(cn_name)
    check("中文名截断后显示格 ≤37", dp.cell_width(cn_short) <= 37,
          f"{dp.cell_width(cn_short)} 格：{cn_short}")
    check("中文名截断后保留尾部扩展名（连点）",
          cn_short.endswith(".safetensors"), cn_short)
    check("中文名的字符数明显少于 37（一个汉字算 2 格）", len(cn_short) < 30,
          str(len(cn_short)))
    mixed = "千问2.5-72B-Instruct-中文-q4_k_m.gguf" * 2
    check("中英混排截断后显示格 ≤37", dp.cell_width(dp.short_name(mixed)) <= 37,
          f"{dp.cell_width(dp.short_name(mixed))} 格")
    check("中英混排截断后保留 .gguf", dp.short_name(mixed).endswith(".gguf"),
          dp.short_name(mixed))

    check("fmt_eta(3599) = 59:59", dp.fmt_eta(3599) == "59:59", dp.fmt_eta(3599))
    check("fmt_eta(3600) = >1h（不再显示 60:00）", dp.fmt_eta(3600) == ">1h",
          dp.fmt_eta(3600))
    check("fmt_eta(7260) = >1h", dp.fmt_eta(7260) == ">1h", dp.fmt_eta(7260))

    # ---- 行宽护栏（2026-12-03 QA 实测：FixDialog 默认 760×430 → 日志视口 710px，
    # 预算 viewport-8 = 702px；真 Consolas 9pt 半角 7px、汉字 12px。
    # 这里先做**字体无关**的格数护栏，像素级断言在 test_width_px（[6] 段）用真字体量）----
    # 最坏形态：文件名 36 格 + 三位百分比 + 6 字符已下/总量 + 14 格条 + 速度 + ETA
    worst = dp.ProgressTracker()
    worst.update(WHL, 100.0, 608.6, 99, now=1.0)
    l_worst = worst.update(WHL, 110.0, 608.6, 100, now=3.0)
    check("最坏形态 ≤98 字符", len(l_worst) <= 98,
          f"{len(l_worst)} 字符：{l_worst}")
    check("最坏形态里 ETA 没被自己挤掉", "ETA" in l_worst and "MB/s" in l_worst, l_worst)
    check("文件名显示格数 ≤37", dp.cell_width(dp.short_name(WHL)) <= 37,
          str(dp.cell_width(dp.short_name(WHL))))
    slow = dp.ProgressTracker()
    slow.update(WHL, 0.2, 608.6, 0, now=1.0)
    l_slow = slow.update(WHL, 0.3, 608.6, 0, now=3.0)
    check("两位小数速度也 ≤98 字符", len(l_slow) <= 98, f"{len(l_slow)}：{l_slow}")

    # 无总量（chunked 镜像）：不算 ETA、不画条，但仍是一行
    nt = dp.ProgressTracker()
    nt.update(WHL, 1.0, 0.0, 0, now=1.0)
    l_nt = nt.update(WHL, 3.0, 0.0, 0, now=3.0)
    check("无总量画不出条（不出现 [）", "[" not in l_nt, l_nt)
    check("无总量不给 ETA", "ETA" not in l_nt, l_nt)
    check("无总量仍报已下 MB 与速度", "3.0 MB" in l_nt and "1.0 MB/s" in l_nt, l_nt)
    check("无总量行前缀与 bootstrap 原始行同形",
          l_nt.startswith("↓ ") and ": 3.0 MB" in l_nt, l_nt)


# ---------------- 5. FixDialog 原地刷新 ----------------
def test_fix_dialog(dp):
    print("[5] FixDialog.add() 单行原地刷新")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from app.ui.pages.env_page import FixDialog

    dlg = FixDialog("正在修复：PyTorch CUDA")
    dlg.show()
    doc = dlg.log.document()
    # QPlainTextEdit 新建时自带 1 个空 block，第一条 appendPlainText 填满它
    # → blockCount 保持 1（2026-12-03 实测 PySide6 offscreen）
    check("新窗口 1 个空 block", doc.blockCount() == 1, str(doc.blockCount()))
    dlg.add("== 开始下载 torch（镜像 官方）")
    check("普通行照常追加", doc.blockCount() == 1
          and doc.toPlainText() == "== 开始下载 torch（镜像 官方）",
          f"blocks={doc.blockCount()} text={doc.toPlainText()!r}")
    b1 = doc.blockCount()

    for cur, pct in ((1.0, 0), (2.0, 0), (120.0, 19)):
        dlg.add(raw_line(cur, pct=pct))
    check("同一文件 3 条进度只占 1 行（原地刷新）",
          doc.blockCount() == b1 + 1, f"{doc.blockCount()} vs {b1 + 1}")
    txt = dlg.log.toPlainText()
    check("进度行含实心块字符", "█" in txt, txt[-120:])
    check("显示的是最新 MB 数（120.0）", "120.0/608.6" in txt, txt[-120:])
    check("显示的是最新百分比（19%）", "(19%)" in txt, txt[-120:])

    # 换文件 → 新起一行（两个文件各占一行）
    other = "torchvision-0.25.0+rocm7.14.0-cp313-win_amd64.whl"
    dlg.add(raw_line(1.0, total=9.1, pct=10, name=other))
    dlg.add(raw_line(8.0, total=9.1, pct=88, name=other))
    check("换文件新起一行且原地刷新（累计 2 行）",
          doc.blockCount() == b1 + 2, f"{doc.blockCount()} vs {b1 + 2}")
    check("第二个文件在下一行", other[:20] in dlg.log.toPlainText().split("\n")[-1],
          dlg.log.toPlainText().split("\n")[-1][:60])

    # 中间插普通行 → 同名进度再出现时新起一行，普通行内容完好
    b_pre = doc.blockCount()
    plain = "== 安装组件（pip install torch...）"
    dlg.add(plain)
    check("普通行添一行", doc.blockCount() == b_pre + 1, str(doc.blockCount()))
    check("普通行内容完好", doc.lastBlock().text() == plain,
          repr(doc.lastBlock().text()))
    b2 = doc.blockCount()
    dlg.add(raw_line(13.0, pct=2))          # 回到第一个文件
    check("被打断后同名进度新起一行（不盖掉普通行）",
          doc.blockCount() == b2 + 1, f"{doc.blockCount()} vs {b2 + 1}")
    check("被打断后普通行仍在", plain in doc.toPlainText(), doc.toPlainText()[-160:])

    b3 = doc.blockCount()
    check("整个日志不含 \\r", "\r" not in doc.toPlainText())
    dlg.add("")
    dlg.add(None)
    check("空行不写日志（原有行为）", doc.blockCount() == b3, str(doc.blockCount()))

    # ---- QA 复查补强（2026-12-03）：上面「只占 1 行」的断言抓到的是 blockCount，
    # 对「_rewrite_last_line 变成空操作（行被丢弃）」和「替换成倒数第 2 行」这两种
    # 变异都不敏感（blockCount 同样只涨 1）。这里用**逐 block 内容核对**补上：
    # 两条普通行 + 5 条进度 → 必须正好 3 行，且顺序是 [p1, p2, 进度行]。
    dlg2 = FixDialog("正在修复：PyTorch CUDA")
    doc2 = dlg2.log.document()
    p1 = "== 开始下载 torch（镜像 官方）"
    p2 = "== 复用本地 wheel（跳过下载）"
    dlg2.add(p1)
    dlg2.add(p2)
    for i in range(5):
        dlg2.add(raw_line(float(i + 1), pct=i))
    texts = []
    blk = doc2.begin()
    while blk.isValid():
        texts.append(blk.text())
        blk = blk.next()
    check("两条普通行 + 5 条进度 = 正好 3 行", len(texts) == 3, str(texts))
    check("第 1 条普通行逐字仍在", texts and texts[0] == p1, repr(texts[:1]))
    check("第 2 条普通行逐字仍在（没被替换错行吃掉）",
          len(texts) > 1 and texts[1] == p2, repr(texts[:2]))
    check("toPlainText 恰为 3 行且末行是进度行",
          len(doc2.toPlainText().splitlines()) == 3
          and doc2.toPlainText().splitlines()[-1].startswith("↓"),
          repr(doc2.toPlainText().splitlines()))
    check("进度行是最新值（没被空操作丢弃）",
          len(texts) > 2 and texts[2].startswith("↓") and "5.0/608.6" in texts[2],
          repr(texts[2:]))
    check("lastBlock 与 toPlainText 末行一致（双向核对）",
          doc2.lastBlock().text() == doc2.toPlainText().splitlines()[-1],
          repr(doc2.lastBlock().text()))
    dlg2.close()

    # ---- chunked 镜像（无总量）也必须原地刷新，否则换源到没 Content-Length 的
    # 镜像时「每 2 秒追加一行」的刷屏会原样回来（QA 复查 P3）----
    dlg3 = FixDialog("正在修复：PyTorch CUDA")
    doc3 = dlg3.log.document()
    for i in range(10):
        dlg3.add(f"  ↓ {WHL}: {float(i + 1):.1f} MB")
    check("无总量 10 条只占 1 行（不再刷屏）", doc3.blockCount() == 1,
          f"{doc3.blockCount()} 行：{doc3.toPlainText()[:80]}")
    check("无总量行显示最新 MB 数", "10.0 MB" in doc3.toPlainText(),
          doc3.toPlainText()[:90])
    dlg3.close()
    for _ in range(5):
        app.processEvents()


def test_width_px(dp):
    """[6] 像素级行宽护栏（2026-12-03 QA 实测口径）

    真字体、真主题、真窗口下量：FixDialog 默认 760×430 → 日志视口 710px，
    渲染行像素宽必须 ≤ viewport-8，且日志区不出现横向滚动条。

    为什么必须像素级：Consolas 9pt 半角 7px、汉字 12px（≈1.71 倍），
    按字符数算宽度会低估中文名，也会漏掉「差 5px 就超」这种边界
    （实测「名字 36 + 条 18」= 707px，正卡在 710px 边上）。
    """
    print("[6] 像素级行宽（真 Consolas + 真主题 + 真窗口）")
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QFont, QFontMetrics, QFontDatabase
    app = QApplication.instance() or QApplication(sys.argv[:1])
    # 中文字体 + Consolas 显式注册：离屏/无头环境不注册会拿到替换字体，量出来的不是真宽度
    for path in ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/consola.ttf"):
        try:
            QFontDatabase.addApplicationFont(path)
        except Exception:
            pass
    app.setFont(QFont("Microsoft YaHei UI", 9))       # 同 main.py:125
    try:
        from app.ui import theme
        theme.apply_theme(app, {"settings": {"theme": "dark"}})
    except Exception as exc:                          # 主题不是本测试的被测对象
        print(f"    （主题应用失败，忽略：{exc}）")
    from app.ui.pages.env_page import FixDialog

    dlg = FixDialog("正在修复：PyTorch CUDA")
    dlg.show()
    for _ in range(30):
        app.processEvents()
    fm = QFontMetrics(dlg.log.font())
    vp = dlg.log.viewport().width()
    budget = vp - 8
    adv = fm.horizontalAdvance("0")
    real_font = 6 <= adv <= 8                         # 真 Consolas 9pt ≈7px
    print(f"    视口={vp}px 预算={budget}px 字宽(0)={adv}px "
          f"字宽(中)={fm.horizontalAdvance('中')}px 真字体={real_font}")

    def worst(name):
        """最坏形态：100%、6 字符已下/总量、速度 + ETA 全带"""
        t = dp.ProgressTracker()
        t.update(name, 100.0, 608.6, 99, now=1.0)
        return t.update(name, 110.0, 608.6, 100, now=3.0)

    names = [("64 字符 torch wheel", WHL),
             ("中文长名", "中文模型文件名测试" * 6 + ".safetensors"),
             ("中英混排", "千问2.5-72B-Instruct-中文-q4_k_m.gguf" * 2),
             ("两位小数慢速", "vae")]      # 慢速形态单独量一次
    for label, nm in names:
        if label == "两位小数慢速":
            t = dp.ProgressTracker()
            t.update(nm, 0.2, 608.6, 0, now=1.0)
            line = t.update(nm, 0.3, 608.6, 0, now=3.0)
        else:
            line = worst(nm)
        px = fm.horizontalAdvance(line)
        check(f"{label} 行宽 {px}px ≤ {budget}px", px <= budget,
              f"{px}px > {budget}px：{line}")
        if not real_font:
            print("    （字体被替换，像素断言已按实际字宽计算，仅作参考）")

    # 真窗口落字：日志区不该出现横向滚动条，且最后一行是完整形态（含速度/ETA）
    import time as _t
    dlg.add("== 开始下载 torch（镜像 官方）")
    # 预埋 2 秒前的一个采样：真实场景里 bootstrap 每 2 秒一行，测试不能真睡，
    # 所以直接把「上一行」的时间戳往前挪，让这一行能算出速度与 ETA
    dlg._tracker.update(WHL, 490.0, 608.6, 80, now=_t.time() - 2.0)
    dlg.add(raw_line(500.0, pct=82))
    for _ in range(10):
        app.processEvents()
    hmax = dlg.log.horizontalScrollBar().maximum()
    check("日志区无横向滚动条（hscroll max = 0）", hmax == 0, str(hmax))
    last = dlg.log.toPlainText().splitlines()[-1]
    check("落字后最后一行是完整进度行（含速度+ETA）",
          "MB/s" in last and "ETA" in last, last)
    check("完整进度行像素宽也 ≤ 预算", fm.horizontalAdvance(last) <= budget,
          f"{fm.horizontalAdvance(last)}px：{last}")
    dlg.close()
    for _ in range(5):
        app.processEvents()


def main():
    from app import dl_progress as dp
    test_render_bar(dp)
    test_parse_line(dp)
    test_parsers_compat(dp)
    test_tracker(dp)
    test_fix_dialog(dp)
    test_width_px(dp)
    print(f"\nPASS {PASS} / FAIL {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
