# -*- coding: utf-8 -*-
"""导航栏高度自适应回归（2026-12-02 客户反馈「左边又出现 UI 折叠」）。

背景：v0.8.42 新增第 10 项「工具台」后，10×62+9×4=656px 超过最小窗口
（720 高）下约 600px 的导航视口 → 最后一项「系统设置」只剩图标、文字被裁，
侧栏冒出滚动条。`MainWindow._fit_nav()` 按可用高度把项高收到 46~62。

第二版（2026-12-02 客户 150% 缩小小屏二次反馈「UI 还是崩了」）：
QSS 装饰原本 margin 5 + padding 7 + border 1 = 26px，项高 52 时内容区只剩
26px（= 图标本身）→ 文字整行消失；62px 常态也是临界（26+15+26=67），
Qt 退化成「图标在左、文字在右」再省略成「…」。修法是把装饰压到 16px
（紧凑档 10px）、图标 22（紧凑档 18），并新增 compact 档。

覆盖：
  1. 默认/最小/中等/大窗口下：10 项全部在视口内、无滚动条
  2. 项高始终落在 [46, 62]，大窗口保持原 62（不放大、不抖动）
  3. **内容区容得下「图标 + 文字」两行**（防退化并排/省略号复发）
  4. 150% 缩放小屏（逻辑 1075×662）自动切 compact，文字仍两行
  5. 版本号 label 仍可见且位于导航下方（没被挤出窗口）
  6. 反复缩放（触发 resizeEvent）后仍稳定，不出现越缩越小
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}  {detail}")


def main():
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv[:1])
    from app.ui.main_window import MainWindow, NAV_ITEMS

    win = MainWindow()
    win.resize(1280, 720)
    win.show()
    for _ in range(40):
        app.processEvents()

    nav = win.nav
    check("导航项数 = NAV_ITEMS", nav.count() == len(NAV_ITEMS),
          f"{nav.count()} vs {len(NAV_ITEMS)}")

    sizes = [(1280, 720), (1200, 735), (1100, 688), (1400, 900), (1280, 720)]
    fm_h = nav.fontMetrics().height()
    for (w, h) in sizes:
        win.resize(w, h)
        for _ in range(25):
            app.processEvents()
        vp = nav.viewport().height()
        rects = [nav.visualItemRect(nav.item(i)) for i in range(nav.count())]
        ih = nav.item(0).sizeHint().height()
        sb = nav.verticalScrollBar()
        tag = f"{w}x{h}"
        check(f"[{tag}] 无滚动条", sb.maximum() == 0, f"scrollMax={sb.maximum()}")
        check(f"[{tag}] 各项完整可见",
              all(r.bottom() <= vp and r.top() >= 0 for r in rects),
              f"最后项 bottom={rects[-1].bottom()} 视口={vp}")
        check(f"[{tag}] 项高在 46~62（实际 {ih}）", 46 <= ih <= 62, str(ih))
        # 内容区必须容得下「图标 + 一行文字」，否则 Qt 退化成并排 + 省略号
        compact = bool(nav.property("compact"))
        deco = 10 if compact else 16          # margin 上下 + padding 上下 + border
        icon = 18 if compact else 22
        content = ih - deco
        need = icon + fm_h
        check(f"[{tag}] 内容区够两行（{content} ≥ {need}）", content >= need,
              f"compact={compact} 项高={ih} 内容={content} 需求={need}")

    # 150% 缩放小屏：逻辑 1075×662（客户实际窗口）应切 compact 且仍两行
    win.setMinimumSize(800, 560)          # 绕开真实最小尺寸限制
    win.resize(1075, 662)
    for _ in range(30):
        app.processEvents()
    ih = nav.item(0).sizeHint().height()
    check("[1075x662] 自动切紧凑档", bool(nav.property("compact")) is True,
          f"compact={nav.property('compact')} 项高={ih}")
    check("[1075x662] 无滚动条", nav.verticalScrollBar().maximum() == 0,
          f"scrollMax={nav.verticalScrollBar().maximum()}")
    content = ih - 10
    check(f"[1075x662] 内容区够两行（{content} ≥ {18 + fm_h}）",
          content >= 18 + fm_h, f"项高={ih}")
    check("[1075x662] 最后一项在视口内",
          nav.visualItemRect(nav.item(nav.count() - 1)).bottom()
          <= nav.viewport().height(),
          f"bottom={nav.visualItemRect(nav.item(nav.count() - 1)).bottom()} "
          f"vp={nav.viewport().height()}")
    win.setMinimumSize(1280, 720)

    # 大窗口应保持原 62 上限（不因余量而放大）
    win.resize(1600, 1000)
    for _ in range(25):
        app.processEvents()
    check("1600x1000 项高封顶 62", nav.item(0).sizeHint().height() == 62,
          str(nav.item(0).sizeHint().height()))

    # 版本号仍可见（未被挤出）
    check("版本号可见", win.lb_ver.isVisible() and win.lb_ver.height() > 0,
          f"vis={win.lb_ver.isVisible()} h={win.lb_ver.height()}")
    check("版本号在导航下方",
          win.lb_ver.mapTo(win, win.lb_ver.rect().topLeft()).y()
          > nav.mapTo(win, nav.rect().bottomLeft()).y())

    # 反复缩放稳定性：来回抖动不应把项高越缩越小
    heights = []
    for w, h in [(1280, 720), (1400, 900), (1100, 688), (1280, 720)]:
        win.resize(w, h)
        for _ in range(15):
            app.processEvents()
        heights.append(nav.item(0).sizeHint().height())
    check("来回缩放后项高可复原", heights[0] == heights[-1] and heights[1] == 62,
          str(heights))

    # 无头：close_behavior=ask 会弹模态框卡住
    win.cfg.setdefault("settings", {})["close_behavior"] = "close"
    win._quit_direct = True
    win.hide()
    for _ in range(10):
        app.processEvents()
    print(f"\n结果：{PASS} 通过，{FAIL} 失败")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
