# -*- coding: utf-8 -*-
"""下载中心 UI 回归（2026-11-11 方案 B 重做）。

需求背景：任务行原来是「文件名 + 状态」挤一行，失败直接甩原始异常
（`<urlopen error [WinError 10060] ...`）被截断、看不懂、不可复制。

断言：
  A. friendly_error 把常见网络/磁盘异常翻成人话；未知错误截断但保留原文
  B. 任务行状态机：失败态出「重试」+「复制详情」+ 红色进度条；
     reset() 回排队态并清错误；完成/取消是终态
  C. 单任务可取消（排队中的直接摘除）、失败可原地重试（重新入队）
  D. clear_finished 只清终态；_maybe_clear 不清失败行（它是重试入口）
  E. 徽标与标题：进行中计数、有失败时变「⬇ !」、标题恒定（动态计数不进词表）

用法：cd F:/ComfyHub && .venv_build/Scripts/python tests/test_download_center_ui.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.ui import download_center as dc  # noqa: E402

PASS, FAIL = 0, 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok  {name}")
    else:
        FAIL += 1
        print(f" FAIL {name}  {detail}")


app = QApplication.instance() or QApplication([])

# ============================================================ A. 错误人话化
print("[A] friendly_error 错误翻译")
raw_10060 = "<urlopen error [WinError 10060] 由于连接方在一段时间后没有正确答复或连接的主机没有反应，连接尝试失败。>"
f = dc.friendly_error(raw_10060)
check("WinError 10060 → 连接超时", f.startswith("连接超时"), f)

check("10061 → 连接被拒绝",
      dc.friendly_error("[WinError 10061] 由于目标计算机积极拒绝").startswith("连接被拒绝"),
      dc.friendly_error("[WinError 10061] 由于目标计算机积极拒绝"))

check("11001 → 域名解析失败",
      dc.friendly_error("[Errno 11001] getaddrinfo failed").startswith("域名解析失败"),
      dc.friendly_error("[Errno 11001] getaddrinfo failed"))

check("HTTP 404 → 文件不存在",
      dc.friendly_error("HTTPError: 404 Client Error").startswith("文件不存在"),
      dc.friendly_error("HTTPError: 404 Client Error"))

check("证书错误 → 证书校验失败",
      dc.friendly_error("ssl.SSLCertVerificationError: certificate verify failed")
      .startswith("证书校验失败"),
      dc.friendly_error("ssl.SSLCertVerificationError: certificate verify failed"))

check("磁盘满 → 磁盘空间不足",
      dc.friendly_error("OSError: [Errno 28] No space left on device").startswith("磁盘空间不足"),
      dc.friendly_error("OSError: [Errno 28] No space left on device"))

unk = dc.friendly_error("ValueError: 某种没人预料到的错误 " + "x" * 200)
check("未知错误 → 截断不超 80 字", len(unk) <= 80, f"len={len(unk)}")
check("未知错误 → 保留原文关键片段", "没人预料到" in unk, unk)
check("空错误不崩", dc.friendly_error(None) == "", repr(dc.friendly_error(None)))

# ============================================================ B. 任务行状态机
print("[B] _TaskRow 状态机")
row = dc._TaskRow("t1", "H3-PK-Parasyste-Turbo.safetensors")
row.show()
app.processEvents()

check("初始为排队中", row.state == "排队中", row.state)
check("初始不显示复制按钮", row.b_copy.isHidden(), "b_copy 应隐藏")
check("初始动作按钮为取消", row.b_action.text() == "取消", row.b_action.text())

row.set_progress(512 * 1024 ** 2, 2048 * 1024 ** 2)
check("进度文案大文件走 GB",
      "0.5 / 2.0 GB" in row.lb_num.text() and "25%" in row.lb_num.text(),
      row.lb_num.text())
check("进度条按千分比推进", row.pb.value() == 250, row.pb.value())

row3 = dc._TaskRow("t9", "small.safetensors")
row3.show()
row3.set_progress(100 * 1048576, 400 * 1048576)
check("进度文案小文件走 MB",
      "100 / 400 MB" in row3.lb_num.text() and "25%" in row3.lb_num.text(),
      row3.lb_num.text())

row.set_state("下载中")
check("下载中 → 图标 ↓", row.lb_icon.text() == "↓", row.lb_icon.text())
check("下载中 → 状态词", row.lb_state.text() == "下载中", row.lb_state.text())
check("下载中 → 动作按钮仍是取消", row.b_action.text() == "取消", row.b_action.text())

row.set_fail(dc.friendly_error(raw_10060), raw_10060)
check("失败 → state 为失败", row.state == "失败", row.state)
check("失败 → 友好文案上屏", "连接超时" in row.lb_state.text(), row.lb_state.text())
check("失败 → 原始异常不进状态位", "WinError" not in row.lb_state.text(),
      row.lb_state.text())
check("失败 → 动作按钮变重试", row.b_action.text() == "重试", row.b_action.text())
check("失败 → 出现复制详情", not row.b_copy.isHidden(), "b_copy 应可见")
check("失败 → 原始异常进 tooltip", "WinError 10060" in row.toolTip(), row.toolTip()[:60])
check("失败 → 数值标签让位", row.lb_num.isHidden(), "lb_num 应隐藏")
check("失败 → 是终态", row.is_terminal(), row.state)

row.reset()
check("重试 reset → 回排队中", row.state == "排队中", row.state)
check("重试 reset → 清空原始错误", row.raw_error == "", row.raw_error)
check("重试 reset → 复制按钮隐藏", row.b_copy.isHidden(), "应隐藏")
check("重试 reset → 进度归零", row.pb.value() == 0, row.pb.value())

row.set_state("完成")
check("完成 → 终态", row.is_terminal(), row.state)
check("完成 → 动作按钮隐藏", row.b_action.isHidden(), "应隐藏")
check("完成 → 进度满格", row.pb.value() == row.pb.maximum(), row.pb.value())

row2 = dc._TaskRow("t2", "b.safetensors")
row2.show()
row2.set_state("已取消")
check("已取消 → 终态", row2.is_terminal(), row2.state)
check("已取消 → 提示断点保留",
      "断点保留" in row2.lb_state.text(), row2.lb_state.text())
check("已取消 → 可重试", row2.b_action.text() == "重试", row2.b_action.text())

# ============================================================ C. 队列操作
print("[C] 取消 / 重试")
center = dc.DownloadCenter()
calls = []
center._pump = lambda: calls.append("pump")      # 不打真网络

center.enqueue([("repo/a", "a.safetensors", "C:/tmp"),
                ("repo/b", "b.safetensors", "C:/tmp")])
check("入队两行", len(center._rows) == 2, len(center._rows))
check("入队两任务待跑", len(center._pending) == 2, len(center._pending))
check("入队触发 _pump", calls.count("pump") == 1, calls)
check("徽标显示进行中 2",
      center.text() == "⬇ 2" or "2" in center.text(), center.text())
check("标题恒定不含动态计数",
      center.lb_head.text() == "下载任务", center.lb_head.text())

tid_a, tid_b = list(center._rows.keys())[:2]
center._cancel_one(tid_a)
check("取消排队任务 → 从 pending 摘除",
      all(it[3] != tid_a for it in center._pending), center._pending)
check("取消排队任务 → 行变已取消",
      center._rows[tid_a].state == "已取消", center._rows[tid_a].state)
check("取消一个不影响另一个",
      center._rows[tid_b].state == "排队中", center._rows[tid_b].state)

n_pending = len(center._pending)
center._retry(tid_a)
check("重试 → 重新进队列", len(center._pending) == n_pending + 1, len(center._pending))
check("重试 → 行回到排队中",
      center._rows[tid_a].state == "排队中", center._rows[tid_a].state)

# 运行中的任务：交给 worker 标记（不真跑线程）
center._pending = []
center._rows[tid_b].set_state("下载中")


class _FakeWorker:
    running = True

    def __init__(self):
        self.cancelled = []

    def isRunning(self):
        return self.running

    def cancel_task(self, tid):
        self.cancelled.append(tid)

    def cancel_all(self):
        self.cancelled.append("*")


fw = _FakeWorker()
center._worker = fw
center._cancel_one(tid_b)
check("取消运行中任务 → 交给 worker 标记", fw.cancelled == [tid_b], fw.cancelled)

center.cancel_all()
check("cancel_all → worker 全取消", fw.cancelled[-1] == "*", fw.cancelled)

# worker 侧取消集合语义
items = [("r", "a.safetensors", "d", "t1"), ("r", "b.safetensors", "d", "t2")]
w = dc._QueueWorker(items)
w.cancel_task("t1")
check("worker 单任务取消生效", w._is_cancelled("t1") and not w._is_cancelled("t2"),
      f"{w._is_cancelled('t1')},{w._is_cancelled('t2')}")

# ============================================================ D. 终态清理
print("[D] 终态清理策略")
center2 = dc.DownloadCenter()
center2._pump = lambda: None
center2.enqueue([("r", "ok.safetensors", "d"),
                 ("r", "bad.safetensors", "d"),
                 ("r", "live.safetensors", "d")])
ids = list(center2._rows.keys())
center2._rows[ids[0]].set_state("完成")
center2._rows[ids[1]].set_fail("连接超时（网络不通或镜像站无响应）", "WinError 10060")
center2._rows[ids[2]].set_state("下载中")

center2._maybe_clear()          # 8 秒后的自动清理
check("自动清理清掉完成行", ids[0] not in center2._rows, list(center2._rows))
check("自动清理保留失败行（重试入口）", ids[1] in center2._rows,
      list(center2._rows))
check("自动清理保留进行中行", ids[2] in center2._rows, list(center2._rows))

center2.clear_finished()        # 手动清空
check("手动清空清掉失败行", ids[1] not in center2._rows, list(center2._rows))
check("手动清空保留进行中行", ids[2] in center2._rows, list(center2._rows))

# ============================================================ E. 徽标
print("[E] 徽标与标题")
center3 = dc.DownloadCenter()
center3._pump = lambda: None
check("空态徽标 ⬇ 0", center3.text() == "⬇ 0", center3.text())
check("空态标题不显示", center3._head.isHidden(), "head 应隐藏")
center3.enqueue([("r", "x.safetensors", "d")])
check("有任务显示标题", not center3._head.isHidden(), "head 应可见")
tid_x = list(center3._rows.keys())[0]
center3._on_fail(tid_x, "连接超时（网络不通或镜像站无响应）", "WinError 10060")
check("有失败 → 徽标变 ⬇ !", center3.text() == "⬇ !", center3.text())
check("有失败 → tooltip 标注失败数", "失败 1" in center3.toolTip(), center3.toolTip())
check("有失败 → 标题转红（不靠文字堆计数）",
      dc._C_ERR in center3.lb_head.styleSheet(), center3.lb_head.styleSheet())

print(f"\nPASS {PASS} / FAIL {FAIL}")
sys.exit(1 if FAIL else 0)
