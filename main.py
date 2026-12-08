# -*- coding: utf-8 -*-
"""ComfyHub - ComfyUI 多实例启动管理器 入口

支持命令行模式（不启动界面）：
    ComfyHub.exe list / start / stop / status / info / logs
无参数时启动图形界面。
"""
import sys
import os
import time
import traceback

# 高 DPI 支持（PySide6 6.4+ 默认开启，这里兜底）
os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")

# ★ CLI 模式必须在导入 PySide6 之前判断，避免无谓加载 Qt
_CLI_CMDS = {"list", "start", "stop", "status", "info", "logs", "batch", "mcp", "-h", "--help"}


def _maybe_cli() -> int | None:
    """若首个参数是 CLI 子命令 → 走命令行，返回退出码；否则返回 None 表示进 GUI"""
    if len(sys.argv) > 1 and sys.argv[1] == "mcp":
        # 方案 B（2026-11-03）：外挂 MCP server 模式，暴露 AI 助手工具层给外部 Agent
        try:
            from app.mcp_server import main as mcp_main
            return mcp_main()
        except Exception as e:
            print(f"MCP 模式执行失败: {e}", file=sys.stderr)
            return 1
    if len(sys.argv) > 1 and sys.argv[1] in _CLI_CMDS:
        try:
            from app.cli import main as cli_main
            return cli_main()
        except Exception as e:
            print(f"CLI 执行失败: {e}", file=sys.stderr)
            return 1
    return None


_cli_code = _maybe_cli()
if _cli_code is not None:
    sys.exit(_cli_code)

from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtGui import QFont, QPalette, QColor

from app.ui.theme import DARK_QSS, apply_theme
from app.ui.main_window import MainWindow

CRASH_LOG = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                         "ComfyHub", "crash.log")

# 已知无害的 Qt 警告片段（只过滤这些，其他一律照记，别把真问题一起盖掉）
_QT_NOISE = (
    "QFont::setPointSize: Point size <= 0",
    "libpng warning: iCCP",
)


def _write_crash(title: str, text: str):
    """黑匣子：任何异常落盘 %APPDATA%\\ComfyHub\\crash.log"""
    try:
        os.makedirs(os.path.dirname(CRASH_LOG), exist_ok=True)
        with open(CRASH_LOG, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {title}\n"
                    f"{text}\n{'-' * 70}\n")
    except OSError:
        pass


def _excepthook(tp, val, tb):
    """Python 层全局异常钩子（windowed 打包下 stderr 不可见，落盘保命）"""
    _write_crash("PYTHON EXCEPTION",
                 "".join(traceback.format_exception(tp, val, tb)))
    sys.__excepthook__(tp, val, tb)


def _qt_message_handler(mode, ctx, message):
    """Qt 层警告/错误收集（含 C++ 侧 critical）

    已知无害噪音直接丢弃（否则每开一次程序 crash.log 就多一行，真问题会被淹没）：
      · QFont::setPointSize: Point size <= 0 —— QSS 里 font-size 用 px，
        Qt 内部转点值时对无尺寸字体报的怨言，模型库页首次填表时触发一次，
        界面字号完全正常（2026-11-02 定位：Python 侧无任何 setPointSize 调用）。
      · libpng warning: iCCP —— 部分素材 PNG 的色度块不规范，Qt 照常解码。
    """
    for noise in _QT_NOISE:
        if noise in message:
            return
    if mode >= 1:   # Warning 及以上
        _write_crash(f"QT MSG(level={mode}) {ctx.file}:{ctx.line}", message)


def _enable_faulthandler():
    """捕获 C 层段错误（Qt/VCRUNTIME 崩溃）并写栈到 crash.log"""
    try:
        import faulthandler
        _p = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")),
                          "ComfyHub", "crash.log")
        os.makedirs(os.path.dirname(_p), exist_ok=True)
        _f = open(_p, "a", encoding="utf-8", buffering=1)
        faulthandler.enable(file=_f)
    except Exception:
        pass


def main():
    sys.excepthook = _excepthook
    try:
        from PySide6.QtCore import qInstallMessageHandler
        qInstallMessageHandler(_qt_message_handler)
    except Exception:
        pass

    app = QApplication(sys.argv)
    from PySide6.QtGui import QIcon
    _assets = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
    _icon = QIcon(os.path.join(_assets, "icon.ico"))
    if _icon.isNull():
        _icon = QIcon(os.path.join(_assets, "logo.png"))
    app.setWindowIcon(_icon)
    app.setApplicationName("ComfyHub")
    app.setOrganizationName("ComfyHub")
    # 中文界面统一字体
    font = QFont("Microsoft YaHei UI", 9)
    app.setFont(font)
    # 主题（2026-11-01）：深色/浅色/跟随系统/自定义统一由 theme.apply_theme 处理
    # （QSS + 回落调色板一起给值；旧实现只设 DARK_QSS + 深色调色板，浅色下单元格会变黑）
    try:
        from app.config import load_config as _load_cfg
        apply_theme(app, _load_cfg())
    except Exception:
        app.setStyleSheet(DARK_QSS)     # 配置读不出来也不能白屏，退回深色

    # 共享外挂模型库（2026-11-08）：启动时按配置自愈一次托管 yaml
    # （用户直接从别的机器拷配置、或手滑删了文件时，模型库页才不会漏掉外挂模型）
    try:
        from app.config import load_config as _load_cfg2
        from app import model_paths as _mp
        _st = (_load_cfg2().get("settings") or {})
        _mp.sync_shared_config(str(_st.get("shared_models_root") or ""),
                               bool(_st.get("shared_models_enabled")))
    except Exception:
        pass

    # 单实例守卫（2026-11-01）：已有实例时把它的窗口唤到前台并退出本进程，
    # 避免重复双击堆出一串托盘图标、两套管理器抢同一批 ComfyUI 实例。
    # 注意：第二个实例**不弹模态框**——弹了它自己就卡成一个进程等用户点确定，
    # 反而变成"两个进程"。提示交给主实例：窗口置前 + 托盘气泡（非阻塞）。
    from app.single_instance import SingleInstance
    _guard = SingleInstance()
    if not _guard.try_acquire():
        return 0

    # 开机自启路径自愈（2026-12-08）：用户把程序目录搬到别处后，注册表里还是旧路径，
    # 表现就是「设置里明明开着，开机却不启动」，几乎查不出来。每次启动核对一次。
    # 只在「已经开着」时动手，绝不替用户打开。
    try:
        from app import autostart as _autostart
        _autostart.sync()
    except Exception:
        pass

    # 运行记录（2026-11-06）：会话流水 + 上次是否异常退出 + 卡死看门狗
    try:
        from app import runtime_log
        from app.config import APP_VERSION as _ver
        runtime_log.session_start(_ver)
        runtime_log.start_watchdog()
    except Exception:
        runtime_log = None

    try:
        win = MainWindow()

        def _on_second_instance():
            """又有人双击了 exe：把窗口拉回前台，并在托盘提示一句"""
            win._restore_from_tray()
            tray = getattr(win, "tray", None)
            if tray is not None:
                try:
                    tray.showMessage(
                        "ComfyHub", "ComfyHub 已在运行，已切换到当前窗口",
                        tray.MessageIcon.Information, 3000)
                except Exception:
                    pass

        _guard.activated.connect(_on_second_instance)
        # 开机自启（2026-12-08）：带 --autostart 启动时只留托盘图标，不弹窗口。
        # 开机就甩一个满屏窗口出来会打断用户手头的事，行业惯例也是静默驻留。
        # 托盘不可用（极端环境/无桌面会话）就退回正常显示 —— 绝不能出现
        # 「进程在跑，但用户找不到窗口也找不到图标」。
        _boot_hidden = False
        if "--autostart" in sys.argv:
            try:
                from PySide6.QtWidgets import QSystemTrayIcon
                _boot_hidden = (QSystemTrayIcon.isSystemTrayAvailable()
                                and getattr(win, "tray", None) is not None
                                and win.tray.isVisible())
            except Exception:
                _boot_hidden = False
        if not _boot_hidden:
            win.show()
        else:
            try:
                win.tray.showMessage(
                    "ComfyHub", "已在后台启动，点托盘图标打开",
                    win.tray.MessageIcon.Information, 4000)
            except Exception:
                pass
        code = app.exec()
    except SystemExit:
        raise
    except Exception:
        _write_crash("FATAL IN MAINLOOP", traceback.format_exc())
        try:
            from app import runtime_log as _rl
            _rl.mark_crash("主循环致命异常")
        except Exception:
            pass
        QMessageBox.critical(None, "ComfyHub 遇到错误",
                             "程序遇到未处理的错误已退出。\n"
                             f"详细日志：{CRASH_LOG}")
        return 1
    try:                       # 正常退出：记账 + 清哨兵
        from app import runtime_log as _rl
        _rl.session_end()
    except Exception:
        pass
    return code


if __name__ == "__main__":
    sys.exit(main())
