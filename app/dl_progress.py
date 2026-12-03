# -*- coding: utf-8 -*-
"""下载进度的「命令行进度条」渲染（纯函数 + 一个状态类，不依赖 Qt）

2026-12-03 客户反馈：修复窗口里下载 608MB 的 ROCm torch wheel，日志区每 2 秒
追加一行，10 分钟就是几百行 ——

    ↓ torch-2.10.0+rocm7.14.0a20260611-cp313-cp313-win_amd64.whl: 1.0/608.6 MB (0%)
    ↓ torch-2.10.0+rocm7.14.0a20260611-cp313-cp313-win_amd64.whl: 2.0/608.6 MB (0%)
    ...

前期一直是 0%（608MB 的 1~2MB 连 1% 都不到），用户以为「卡住了 / 死了」，实际在下。
要求做成命令行那种单行原地刷新的进度条。

**铁律：渲染后的行必须仍然以 `↓ {文件名}: {已下}/{总量} MB ({pct}%)` 开头。**
因为有三处在正则解析这行（都不能改）：

  1. `app/ui/pages/env_page.py` 的 `FixWorker._DL_RE` —— 驱动修复窗口总体百分比；
  2. `app/ui/pages/component_card.py` 的 `_on_log()` —— 挑 `startswith("↓")` 的行显示；
  3. `app/ui/pages/env_page.py` 的 `FixWorker._track()` —— 阶段关键词判断。

所以进度条、速度、ETA 全部**追加在括号后面**，前缀一个字节都不动；
`app/bootstrap.py` 的日志格式也不动（它是数据源，一行纯文本，三个解析器都能吃下）。
本模块只做「怎么显示」，不碰任何下载逻辑 —— 显示错了顶多难看，不会坏下载。
"""
import re
import time
import unicodedata
from collections import deque

# 数据源（app/bootstrap.py）实际输出两种：
#   "  ↓ torch-2.10.0+rocm7...whl: 12.3/608.6 MB (2%) ×8 线程"     ← 有 Content-Length
#   "  ↓ torch-2.10.0+rocm7...whl: 12.3 MB"                        ← 镜像 chunked，没有总量
# 行尾可能还有 ×8 线程 / 空 等尾巴，所以只锚定前缀，不要求整行匹配。
# total / pct 整段可选：2026-12-03 QA 复查发现 chunked 源（bootstrap.py:994）只报已下载
# MB，不认这种行就仍会「每 2 秒追加一行」，客户遇到没 Content-Length 的镜像时刷屏会回来。
LINE_RE = re.compile(
    r"^\s*↓\s*(?P<name>[^:：]+?)\s*[:：]\s*(?P<cur>[\d.]+)\s*"
    r"(?:/\s*(?P<total>[\d.]+)\s*)?MB\s*"
    r"(?:\((?P<pct>\d+)%\))?")

# 进度条用实心/浅色方块（U+2588 / U+2591）。不用 "="/"-"：
# 等宽字体下块字符才是连续的，否则一眼看过去像一行分隔线。
BAR_FULL = "█"
BAR_EMPTY = "░"
# 2026-12-03 QA 实测（真窗口、真 Consolas 9pt、FixDialog 默认 760×430）：
#   log.viewport().width() = 710px，预算 viewport-8 = 702px；
#   Consolas 9pt 半角 7px/字符，汉字 12px（≈1.71 倍）→ 中文名按字符数截断会低估宽度。
# 初版 18 格条 + 55 字符名 = 120 字符 840px，会被横向裁掉，**恰好裁掉新加的速度/ETA**，
# 并让日志区多出一条横向滚动条（改动前的原始行 90 字符 630px 本来不超）。
# 现在：文件名 ≤37 显示格（见 short_name）、条 14 格 → 最坏形态 98 字符 686px ≤ 702px。
# 试过 name 37 + 条 18 = 714px，超预算 12px，所以条收到 14。
BAR_WIDTH = 14


def parse_line(text):
    """解析一行下载进度；不是进度行返回 None。

    返回 {"name": str, "cur": float, "total": float, "pct": int}，
    cur/total 是 MB（浮点）。pct 按数据源给的整数百分比原样带出。

    **没有总量**的形态（chunked 镜像只报已下载 MB）返回 total=0.0、pct=0 ——
    调用方据此只显示「已下 MB + 速度」，画不出条也算不出 ETA。
    """
    if not text:
        return None
    m = LINE_RE.match(str(text))
    if not m:
        return None
    try:
        cur = float(m.group("cur"))
        total = float(m.group("total")) if m.group("total") else 0.0
    except (TypeError, ValueError):
        return None
    try:
        pct = int(m.group("pct")) if m.group("pct") else 0
    except (TypeError, ValueError):
        pct = 0
    return {"name": m.group("name").strip(), "cur": cur,
            "total": total, "pct": pct}


def render_bar(frac, width=BAR_WIDTH):
    """把 0..1 的进度渲染成块字符进度条（不含方括号）。

    frac 越界钳制（换源重下时 cur 可能短暂 > total）；width < 1 按 1 算，
    避免算出空条或者负数个方块。
    """
    try:
        width = int(width)
    except (TypeError, ValueError):
        width = BAR_WIDTH
    width = max(1, width)
    try:
        f = float(frac)
    except (TypeError, ValueError):
        f = 0.0
    if f != f:                      # NaN（0/0 之类的意外）当 0 处理
        f = 0.0
    f = max(0.0, min(1.0, f))
    n = int(round(f * width))
    n = max(0, min(width, n))
    return BAR_FULL * n + BAR_EMPTY * (width - n)


def cell_width(text):
    """按「显示格数」算宽度：东亚全宽（W/F，汉字/全角标点）计 2，其余计 1

    2026-12-03 QA 指出：中文文件名按**字符数**截断会低估宽度（汉字 ≈ ASCII 的
    1.71 倍，Consolas 9pt 下汉字 12px、半角 7px），中英混排的长名字仍会撑破窗口。
    所以截断一律按显示格数（等宽字体口径）而不是 len()。
    """
    w = 0
    for ch in str(text or ""):
        w += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return w


def _fit_prefix(text, budget):
    """从前往后按显示格数取，累计超过 budget 就停"""
    out, used = [], 0
    for ch in str(text or ""):
        cw = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        if used + cw > budget:
            break
        out.append(ch)
        used += cw
    return "".join(out)


def _fit_suffix(text, budget):
    """从后往前按显示格数取（保持原顺序），累计超过 budget 就停"""
    out, used = [], 0
    for ch in reversed(str(text or "")):
        cw = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        if used + cw > budget:
            break
        out.append(ch)
        used += cw
    out.reverse()
    return "".join(out)


def short_name(name, head=24, tail=12):
    """文件名过长时中间省略：前 head 格 + "…" + 后 tail 格，合计 ≤ head+tail+1=37 格。

    尾部 12 格保证扩展名连点一起留着（`.safetensors` 正好 12 字符，`.whl` 更短）——
    切掉了就分不清在下哪个包或哪种权重（客户截图里全是 torch 的 wheel，
    名字前半段一模一样；模型库那边 `.safetensors` / `.gguf` 更是混着下）。
    开头 24 格够看出「torch-2.10.0+rocm7.14.0a2」= 包名 + 版本 + 加速后端。

    长度上限 37 格是从行宽反推的（见 BAR_WIDTH 处实测数据，37 格 + 14 格条 = 686px
    ≤ 702px 预算），**按显示格数而不是字符数**，中英混排（汉字算 2 格）同样不撑破窗口。
    """
    s = str(name or "")
    budget = head + tail + 1
    if cell_width(s) <= budget:
        return s
    return _fit_prefix(s, head) + "…" + _fit_suffix(s, tail)


def fmt_eta(seconds):
    """"mm:ss" / ">1h" —— 只在有速度时才调用

    边界：>= 3600 秒直接给 `>1h`（2026-12-03 QA 复查：原来用 `> 3600`，
    3600 会显示成没意义的 `60:00`）；3599 → `59:59`。
    """
    try:
        sec = float(seconds)
    except (TypeError, ValueError):
        return ">1h"
    if sec != sec or sec < 0:        # NaN / 负数
        return ">1h"
    if sec >= 3600:
        return ">1h"
    m = int(sec) // 60
    s = int(sec) % 60
    return f"{m:02d}:{s:02d}"


class ProgressTracker:
    """把一个文件的连续进度样本换算成「进度条 + 速度 + ETA」整行文本。

    速度取最近 maxlen=6 个采样里「最新 - 最旧」除以时间差（滑动窗口），
    比逐点差分稳（逐点差分遇上 2 秒一次的日志抖动会跳成 0 或翻倍）。

    三个必须处理的异常：
      · 换文件 → 清空采样，不然上一个 600MB 包的速度会扣到新包头上；
      · cur 回落 → 换源重下/重试，清空采样重来，绝不显示负速度；
      · 速度 > 100MB/s → 换源后的跳变噪声（预分配 + 分段写盘），丢弃旧采样。
    """

    MAX_SAMPLES = 6          # 最近 6 个采样 ≈ 12 秒（数据源 2 秒一行）
    NOISE_MBPS = 100.0       # 超过这个速度必然是噪声，不是真的下载

    def __init__(self, width=BAR_WIDTH):
        self.width = width
        self._name = ""
        self._samples = deque(maxlen=self.MAX_SAMPLES)

    # ---------- 内部 ----------
    def reset(self):
        """清空采样（换文件 / 换源时由外部显式调用也行）"""
        self._name = ""
        self._samples.clear()

    def _restart_with(self, sample):
        """丢弃历史采样，只留当前这一个（下一次采样重新起算速度）"""
        self._samples.clear()
        self._samples.append(sample)

    def _speed(self):
        """MB/s；样本不足或判为噪声返回 None"""
        if len(self._samples) < 2:
            return None
        t0, c0 = self._samples[0]
        t1, c1 = self._samples[-1]
        dt = t1 - t0
        if dt <= 0:                     # 时间没走（同一时刻重复灌同一行）
            self._restart_with((t1, c1))
            return None
        sp = (c1 - c0) / dt
        if sp < 0:                      # 换源重下：进度回退，旧样本作废
            self._restart_with((t1, c1))
            return None
        if sp > self.NOISE_MBPS:        # 跳变噪声：同上
            self._restart_with((t1, c1))
            return None
        return sp

    # ---------- 对外 ----------
    def update(self, name, cur_mb, total_mb, pct, now=None):
        """喂一次采样，返回要显示的那一整行（已含可解析前缀）"""
        name = str(name or "")
        try:
            cur = float(cur_mb)
        except (TypeError, ValueError):
            cur = 0.0
        try:
            total = float(total_mb)
        except (TypeError, ValueError):
            total = 0.0
        try:
            pct = int(pct)
        except (TypeError, ValueError):
            pct = 0
        pct = max(0, min(100, pct))
        t = time.time() if now is None else float(now)

        # 换文件：采样必须清空，否则速度按上一个文件算
        if name != self._name:
            self._name = name
            self._samples.clear()
        # 进度回退（换源/重试）：先清空，再由 _speed 重新起算
        if self._samples and cur < self._samples[-1][1]:
            self._samples.clear()
        self._samples.append((t, cur))

        speed = self._speed()
        nm = short_name(name)
        if total > 0:
            frac = cur / total
            line = (f"↓ {nm}: {cur:.1f}/{total:.1f} MB ({pct}%) "
                    f"[{render_bar(frac, self.width)}]")
        else:
            # 没有总量（chunked 镜像）：画不出条也算不出 ETA，只报已下 + 速度。
            # 前缀保留 `↓ 文件名: 12.3 MB`（与 bootstrap:994 的原始行一致），
            # 这样原地刷新能生效、又不影响任何既有解析（_DL_RE 本来不认这行）。
            line = f"↓ {nm}: {cur:.1f} MB"
        if speed is not None:
            # 极慢（<0.05MB/s，镜像抽风）给两位小数，否则一位就够
            sp_txt = f"{speed:.2f}" if speed < 0.05 else f"{speed:.1f}"
            line += f" {sp_txt} MB/s"
            if total > 0:
                remain = max(0.0, total - cur)
                eta = fmt_eta(remain / speed) if speed > 0 else ">1h"
                line += f" ETA {eta}"
        return line
