"""开机自启的回归测试（2026-12-08）

真注册表测试用**独立键路径**（Software\\ComfyHubSelfTest\\Run），
绝不动 HKCU 里真实的 Run 项 —— 跑测试不能把开发机的开机启动项改了。
"""
import os
import sys
import types
from collections import deque

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import autostart as asx

OK = []
BAD = []
TEST_KEY = r"Software\ComfyHubSelfTest\Run"


def check(name, cond, detail=""):
    if cond:
        OK.append(name)
        print("PASS  " + name)
    else:
        BAD.append(name)
        print("FAIL  %s%s" % (name, ("  << " + str(detail)[:200]) if detail else ""))


class _Patch:
    """把模块指到测试键 + 假装自己是打包版"""

    def __init__(self, exe=r"C:\Program Files\ComfyHub\ComfyHub.exe"):
        self.exe = exe

    def __enter__(self):
        self._orig = (asx._RUN_KEY, asx.is_supported, asx.exe_path)
        asx._RUN_KEY = TEST_KEY
        asx.is_supported = lambda: True
        asx.exe_path = lambda: self.exe
        return self

    def __exit__(self, *a):
        # 不在这里清注册表：t_sync / t_state_text 需要跨两段 _Patch 保留同一个值
        # （模拟「先在旧路径开启，搬目录后重新启动」）。统一在 main() 末尾 _cleanup。
        asx._RUN_KEY, asx.is_supported, asx.exe_path = self._orig


def _cleanup():
    """删掉测试键（整个 ComfyHubSelfTest 子树）"""
    try:
        import winreg
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, TEST_KEY)
    except Exception:                       # noqa: BLE001
        pass
    try:
        import winreg
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\ComfyHubSelfTest")
    except Exception:                       # noqa: BLE001
        pass


# ------------------------------------------------------------- 1. 命令拼装
def t_command():
    with _Patch() as p:
        cmd = asx._command()
        check("命令行带引号包住路径", cmd.startswith('"'), cmd)
        check("路径后面跟 --autostart", cmd.endswith(" " + asx.ARG), cmd)
        check("空格路径不被拆断",
              cmd == '"%s" %s' % (p.exe, asx.ARG), cmd)

        p.exe = r"C:\ComfyHub\ComfyHub.exe"
        check("无空格路径同样加引号（统一口径）",
              asx._command() == '"C:\\ComfyHub\\ComfyHub.exe" --autostart',
              asx._command())


# ------------------------------------------------------------- 2. 支持判定
def t_supported():
    real = asx.is_supported()
    check("开发模式（未打包）判定为不支持", real is False, real)
    check("非 Windows 一律不支持",
          asx.is_supported() is False, asx.is_supported())


# ------------------------------------------------------------- 3. 真实读写
def t_enable_disable():
    with _Patch():
        asx.disable()                        # 清干净起点
        check("初始状态未开启", asx.read() == "", asx.read())
        check("初始 is_enabled 为假", asx.is_enabled() is False)

        ok, err = asx.enable()
        check("开启成功", ok is True, err)
        check("开启后能读到值", bool(asx.read()), asx.read())
        check("读到的值就是当前命令", asx.read() == asx._command(), asx.read())
        check("is_enabled 为真", asx.is_enabled() is True)

        ok2, err2 = asx.disable()
        check("关闭成功", ok2 is True, err2)
        check("关闭后读不到值", asx.read() == "", asx.read())
        check("关闭后 is_enabled 为假", asx.is_enabled() is False)

        ok3, _e3 = asx.disable()
        check("重复关闭不报错（本来就没开）", ok3 is True)


# ------------------------------------------------------------- 4. 路径自愈
def t_sync():
    with _Patch(exe=r"D:\Old\ComfyHub.exe"):
        asx.disable()
        check("没开启时 sync 不动手", asx.sync() is False)
        check("没开启时注册表仍为空", asx.read() == "", asx.read())

        asx.enable()
        old = asx.read()
        check("先按旧路径开启", "D:\\Old" in old, old)

    # 换到新路径（模拟用户搬目录后重新启动）
    with _Patch(exe=r"E:\New\ComfyHub.exe"):
        check("检测到路径不一致 → 自愈返回 True", asx.sync() is True)
        check("自愈后指向新路径", "E:\\New" in asx.read(), asx.read())
        check("自愈后再调一次返回 False（已一致）", asx.sync() is False)
        check("状态文案显示已开启", asx.state_text() == "已开启", asx.state_text())


# ------------------------------------------------------------- 5. 状态文案
def t_state_text():
    with _Patch():
        asx.disable()
        check("未开启的文案", asx.state_text() == "未开启", asx.state_text())
        asx.enable()
        check("已开启的文案", asx.state_text() == "已开启", asx.state_text())

    with _Patch(exe=r"F:\Moved\ComfyHub.exe"):
        check("路径不一致时点名待更正",
              asx.state_text() == "已开启（路径待更正）", asx.state_text())


# ------------------------------------------------------------- 6. 设置页接线
def t_settings_ui():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QGroupBox
    app = QApplication.instance() or QApplication(sys.argv[:1])

    from app.ui.pages.settings_page import SettingsPage

    class W:
        procs = types.SimpleNamespace(log_buffer=deque())

    with _Patch():
        asx.disable()
        cfg = {"instances": [], "settings": {}}
        w = SettingsPage(cfg, W())
        check("设置页有「启动」分组",
              any(isinstance(g, QGroupBox) and g.title() == "启动"
                  for g in w.findChildren(QGroupBox)),
              [g.title() for g in w.findChildren(QGroupBox)])
        check("有开机自启复选框", hasattr(w, "ck_autostart"))
        check("默认未勾选（默认关闭）", w.ck_autostart.isChecked() is False,
              w.ck_autostart.isChecked())

        # 勾上并应用 → 注册表应被写入
        w.ck_autostart.setChecked(True)
        changed = w._apply_autostart()
        check("勾选后应用返回已改动", changed is True, changed)
        check("勾选后注册表真的写入了", asx.is_enabled() is True, asx.read())

        # 取消勾选并应用 → 注册表应被清掉
        w.ck_autostart.setChecked(False)
        w._apply_autostart()
        check("取消勾选后注册表被清掉", asx.is_enabled() is False, asx.read())

        # 新建页面时状态来自注册表
        asx.enable()
        w2 = SettingsPage({"instances": [], "settings": {}}, W())
        check("新开设置页反映已开启状态",
              w2.ck_autostart.isChecked() is True)
        del app


# ------------------------------------------------------------- 7. 启动参数
def t_autostart_arg():
    src = open(os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "main.py"), encoding="utf-8").read()
    check("main.py 识别 --autostart", '"--autostart" in sys.argv' in src)
    check("main.py 启动时调用 sync 自愈", "autostart" in src and "sync()" in src)
    check("托盘不可用时仍会显示窗口", "if not _boot_hidden:" in src)
    check("--autostart 不在 CLI 子命令里（否则会被当命令行模式吞掉）",
          "--autostart" not in src.split("_CLI_CMDS = {")[1].split("}")[0],
          src.split("_CLI_CMDS = {")[1].split("}")[0][:120])


def main():
    print("== 1. 命令拼装 ==")
    t_command()
    print("\n== 2. 支持判定 ==")
    t_supported()
    print("\n== 3. 真实读写 ==")
    t_enable_disable()
    print("\n== 4. 路径自愈 ==")
    t_sync()
    print("\n== 5. 状态文案 ==")
    t_state_text()
    print("\n== 6. 设置页接线 ==")
    t_settings_ui()
    print("\n== 7. 启动参数 ==")
    t_autostart_arg()
    _cleanup()
    print("\n结果：%d 通过 / %d 失败" % (len(OK), len(BAD)))
    if BAD:
        print("失败项：" + ", ".join(BAD))
    return 1 if BAD else 0


if __name__ == "__main__":
    sys.exit(main())
