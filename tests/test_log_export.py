# -*- coding: utf-8 -*-
"""日志导出入口回归测试（2026-12-07）

用户需求：「你有没有办法让用户自己导出日志来检查这些问题？」

之前只有设置页一个入口，客户卡在安装向导/修复窗口时根本找不到。这轮把
「一键导出」搬到失败现场，并让日志包带上「现场」（哪个界面、报了什么）。

覆盖：
  1. context_of 能从页面/弹窗爬到主窗，采到控制台内存行与实例状态
  2. build_zip 带 incident → 生成 06_现场.txt，且清单顶部有现场摘要
  3. 现场内容同样脱敏（路径/密钥）
  4. 向导日志页有常驻「导出日志」按钮（不是只在失败后出现）
  5. 修复窗口的「导出日志」默认隐藏、失败后出现、重新开始后收起
  6. 全局运行日志页有「导出日志包…」
  7. 失败现场弹窗有「导出日志包…」/「复制详情」，复制进剪贴板

跑法：QT_QPA_PLATFORM=offscreen .venv_build/Scripts/python.exe tests/test_log_export.py
"""
import os
import sys
import types
import zipfile
from collections import deque

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PASS = FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS  {name}")
    else:
        FAIL += 1
        print(f"FAIL  {name}  {extra}")


def _read_zip(zp):
    with zipfile.ZipFile(zp) as z:
        return {n: z.read(n).decode("utf-8", "replace") for n in z.namelist()}


def main():
    from PySide6.QtWidgets import QApplication, QPushButton
    app = QApplication.instance() or QApplication(sys.argv[:1])

    from app.ui import log_export as le

    # ---------------- 1. 上下文采集 ----------------
    class _Procs:
        log_buffer = deque([("inst_a", "line-from-console")])

        def is_own(self, inst):
            return inst.get("id") == "inst_a"

        def is_running(self, inst):
            return False

    class _MainWin:
        cfg = {"instances": [{"id": "inst_a"}, {"id": "inst_b"}]}
        procs = _Procs()

    # (a) parent 链：页面挂在主窗下
    from PySide6.QtWidgets import QWidget
    mw = QWidget()
    mw.cfg = _MainWin.cfg
    mw.procs = _MainWin.procs
    page = QWidget(mw)
    c = le.context_of(page)
    check("parent 链能爬到主窗拿到 procs", c["procs"] is _MainWin.procs)
    check("控制台内存行已采集", c["lines"] == [("inst_a", "line-from-console")], str(c["lines"]))
    check("实例运行状态已采集",
          c["states"] == {"inst_a": "运行中（本程序启动）", "inst_b": "未运行"},
          str(c["states"]))
    check("cfg 是深拷贝（不与原对象共享）", c["cfg"] is not mw.cfg)

    # (b) parent 链断掉（测试/独立弹窗）→ 用页面自己的 .mainwin
    class _StubPage:
        cfg = _MainWin.cfg
        mainwin = _MainWin()

    c2 = le.context_of(_StubPage())
    check("parent 断链时用 .mainwin 兜底", c2["procs"] is _MainWin.procs)
    check("兜底路径也能采到控制台行", c2["lines"] == [("inst_a", "line-from-console")])

    # ---------------- 2. 现场写进包里 ----------------
    from app import diag_export
    out = os.path.join(os.environ.get("TEMP", "."), "_le_test.zip")
    if os.path.isfile(out):
        os.remove(out)
    incident = {
        "where": "一键安装向导 · 第 2/4 步：下载 ComfyUI 源码",
        "summary": "❌ 执行失败：几个源都无法使用",
        "detail": "Traceback...\n  ConnectionError: all mirrors down",
        "extra": {"镜像": "hf-mirror", "代理": "无"},
    }
    info = diag_export.build_zip(out, cfg={"instances": []}, procs=None,
                                 console_lines=[], incident=incident,
                                 log=lambda *a: None)
    entries = _read_zip(out)
    check("包内生成 06_现场.txt", "06_现场.txt" in entries, str(sorted(entries)))
    inc = entries.get("06_现场.txt", "")
    check("现场写明位置", "第 2/4 步：下载 ComfyUI 源码" in inc, inc[:150])
    check("现场写明现象", "几个源都无法使用" in inc)
    check("现场带完整报错", "ConnectionError: all mirrors down" in inc)
    check("现场带当时参数", "hf-mirror" in inc and "代理" in inc)
    man = entries.get("00_清单.txt", "")
    check("清单顶部有现场摘要", "一键安装向导 · 第 2/4 步" in man, man[:200])
    check("清单指明详见 06", "06_现场.txt" in man)

    # 无 incident 时不应凭空造现场文件
    out2 = out.replace(".zip", "_noinc.zip")
    if os.path.isfile(out2):
        os.remove(out2)
    diag_export.build_zip(out2, cfg={"instances": []}, procs=None,
                          console_lines=[], log=lambda *a: None)
    e2 = _read_zip(out2)
    check("没传现场就不生成 06_现场.txt", "06_现场.txt" not in e2)

    # ---------------- 3. 现场也脱敏 ----------------
    out3 = out.replace(".zip", "_mask.zip")
    if os.path.isfile(out3):
        os.remove(out3)
    diag_export.build_zip(
        out3, cfg={"instances": []}, procs=None, console_lines=[],
        incident={"where": "测试", "summary": "boom",
                  "detail": r"C:\Users\10696\ComfyUI\main.py  api_key=SECRET_ABC"},
        log=lambda *a: None)
    inc3 = _read_zip(out3).get("06_现场.txt", "")
    check("现场里的用户名已脱敏", "10696" not in inc3, inc3[:200])
    check("现场里的密钥已脱敏", "SECRET_ABC" not in inc3, inc3[:200])

    # ---------------- 4. 向导：常驻导出按钮 ----------------
    from app.ui.setup_wizard import _LogPage
    lp = _LogPage()
    labels = [b.text() for b in lp.findChildren(QPushButton)]
    check("向导日志页有「导出日志」按钮", "导出日志" in labels, str(labels)[:200])
    check("该按钮一开始就可见（不是失败后才出现）", lp.b_logs.isVisible() or
          not lp.isVisible())   # 页面本身没 show，isVisible 恒 False，看 hide 状态
    check("按钮未被 hide()", not lp.b_logs.isHidden())

    # 现场内容随当前步骤走
    lp.plan = [{"title": "下载 ComfyUI 源码", "detect": None, "install": None}]
    lp.cur = 0
    lp.lb_state.setText("❌ 执行失败：几个源都无法使用")
    lp.log.setPlainText("line1\nline2")
    check("导出按钮已接线（槽存在）",
          callable(getattr(lp, "_on_export_logs", None)))

    # ---------------- 5. 修复窗口：失败才露出 ----------------
    from app.ui.pages.env_page import FixDialog
    fd = FixDialog("正在修复：PyTorch")
    check("修复窗口的导出按钮默认隐藏", fd.b_logs.isHidden(), "未隐藏")
    fd.finish(False, "torch 安装失败")
    check("修复失败后露出导出按钮", not fd.b_logs.isHidden())
    fd.reset_running()
    check("重新开始修复后收起导出按钮", fd.b_logs.isHidden())
    fd.finish(True, "完成")
    check("修复成功后不显示导出按钮", fd.b_logs.isHidden())

    # ---------------- 6. 控制台页 ----------------
    from app.ui.pages.console_page import ConsolePage
    cp = ConsolePage({"instances": []}, _MainWin())
    labels2 = [b.text() for b in cp.findChildren(QPushButton)]
    check("控制台页有「导出日志包…」", "导出日志包…" in labels2, str(labels2)[:200])

    # ---------------- 7. 失败现场弹窗 ----------------
    from app.ui.log_export import ErrorDialog
    dlg = ErrorDialog(None, "安装失败", "ComfyUI 环境没有装完。",
                      "Traceback: boom\nsecond line",
                      hint="可以点「< 上一步」重试", incident={"where": "x"})
    labels3 = [b.text() for b in dlg.findChildren(QPushButton)]
    check("现场弹窗有导出按钮", "导出日志包…" in labels3, str(labels3))
    check("现场弹窗有复制详情", "复制详情" in labels3)
    check("现场弹窗展示了完整报错", "Traceback: boom" in dlg.ed.toPlainText())
    dlg._copy()
    check("复制详情进剪贴板",
          QApplication.clipboard().text().startswith("Traceback: boom"),
          QApplication.clipboard().text()[:60])
    from PySide6.QtWidgets import QLabel
    check("弹窗里有隐私说明",
          any("已脱敏" in lb.text() for lb in dlg.findChildren(QLabel)),
          str([lb.text()[:20] for lb in dlg.findChildren(QLabel)]))

    print(f"\n结果：{PASS} 通过，{FAIL} 失败")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
