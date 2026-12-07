# -*- coding: utf-8 -*-
"""状态条三态用例（2026-12-07 客户：安装阶段整块区域是空的）

现场截图：向导停在 `Installing collected packages: torch`，界面一动不动几分钟
（torch 2GB 解压写入，pip 这一段**不输出任何百分比**）。之前只有「下载」会点亮
状态条，安装阶段条是隐藏的 → 用户判断「卡死了」。

这条用例钉三件事：
  A. set_busy：不确定态（range 0,0）+ 秒表，且秒表真的在走
  B. 日志识别：`Installing collected packages:` → busy；`Successfully installed` → 完成
  C. set_download / set_done / set_idle 的态切换互不残留（定时器必须停）

用法：cd F:/ComfyHub && .venv_build/Scripts/python tests/test_dl_strip_states.py
"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("  [PASS] " if cond else "  [FAIL] ") + name +
          ("" if cond else "   ← " + str(detail)[:140]))


def main():
    app = QApplication.instance() or QApplication([])
    from app import i18n
    i18n.set_lang("zh")
    from app.ui.dl_strip import DownloadStrip

    # ---------- A. busy 三件套 ----------
    s = DownloadStrip()
    check("A1 初始是隐藏的（没活干不占版面）", not s.isVisible())
    s.show()
    s.set_busy("torch", "解压写入")
    app.processEvents()
    check("A2 set_busy 后可见", s.isVisible())
    check("A3 标签是「安装中」", s.lb_tag.text() == "安装中", s.lb_tag.text())
    check("A4 包名显示出来", "torch" in s.lb_name.text(), s.lb_name.text())
    check("A5 进度条切不确定态（range 0,0）",
          (s.pb.minimum(), s.pb.maximum()) == (0, 0),
          (s.pb.minimum(), s.pb.maximum()))
    t0 = s.lb_info.text()
    check("A6 立刻就有「已用 mm:ss」", "已用" in t0, t0)
    time.sleep(1.2)
    app.processEvents()
    check("A7 秒表在走（1.2 秒后数字变了）", s.lb_info.text() != t0,
          f"{t0} → {s.lb_info.text()}")
    check("A8 定时器已启动", s._timer is not None and s._timer.isActive())

    # ---------- B. 下载态 / 完成态 ----------
    s.set_download("torch", 34.2, 126.7, 27, 3.4, "00:27")
    app.processEvents()
    check("B1 下载态：确定态刻度", (s.pb.minimum(), s.pb.maximum()) == (0, 1000))
    check("B2 下载态：27% → 270", s.pb.value() == 270, s.pb.value())
    check("B3 下载态：数字/速度/ETA 都在",
          "34.2 MB" in s.lb_info.text() and "27%" in s.lb_info.text()
          and "ETA" in s.lb_info.text(), s.lb_info.text())
    check("B4 切下载态时秒表已停（不残留计时）",
          s._timer is None or not s._timer.isActive())
    s.set_done()
    check("B5 完成态：满格", s.pb.value() == s.pb.maximum() == 1000)
    check("B6 完成态：标签「完成」", s.lb_tag.text() == "完成", s.lb_tag.text())
    s.set_idle()
    check("B7 空闲：整条隐藏", not s.isVisible())

    # ---------- C. 日志识别（真走一遍 _LogPage） ----------
    from app.ui.setup_wizard import _LogPage
    p = _LogPage()
    p.show()
    p.state = {"target_dir": os.path.join(ROOT, "_t"), "total": 3}
    p.cur = 2
    p._on_log("Requirement already satisfied: numpy>=1.23.5 in C:/py/Lib/site-packages")
    app.processEvents()
    check("C1 普通输出不点亮状态条", not p.dl.isVisible())
    p._on_log("Installing collected packages: torch")
    app.processEvents()
    check("C2 「Installing collected packages」→ 安装中", p.dl.isVisible()
          and p.dl.lb_tag.text() == "安装中", p.dl.lb_tag.text())
    check("C3 不确定态 + 有提示", p.dl.pb.maximum() == 0
          and "1~3 分钟" in p.dl.lb_info.text(), p.dl.lb_info.text())
    p._on_log("Successfully installed torch-2.15.0 torchvision-0.29.2")
    app.processEvents()
    check("C4 「Successfully installed」→ 完成", p.dl.lb_tag.text() == "完成",
          p.dl.lb_tag.text())

    bad = [r for r in RESULTS if not r[1]]
    print("结果：%d/%d 通过" % (len(RESULTS) - len(bad), len(RESULTS)))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
