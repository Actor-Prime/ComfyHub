# -*- coding: utf-8 -*-
"""开机自启（2026-12-08）

只写 `HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run`：
不需要管理员权限、不影响其他用户、关掉时删掉即彻底干净。
不碰 HKLM、不建计划任务、不往启动文件夹塞快捷方式。

三条设计约束（都是踩过的坑）：

1. **存带引号的绝对路径** —— `"C:\\Program Files\\ComfyHub\\ComfyHub.exe" --autostart`。
   Run 键的值是按命令行解析的，路径有空格不加引号会被拆成两段，开机直接启动失败。
2. **`--autostart` 只留托盘** —— 开机时弹一个满屏窗口会打断用户手头的事；
   带这个参数启动就只驻留托盘，点图标才展开。
3. **启动时自愈路径** —— 用户把程序目录搬到别处（换盘、便携版换 U 盘）后，
   注册表里还是旧路径，表现为「设置里明明开着，开机却不启动」，极难排查。
   `sync()` 每次启动核对一次，不一致就改成当前路径。

开发模式（未打包）一律不支持：注册表会指向 python.exe，开机会弹黑框。
"""
import os
import sys

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_VALUE_NAME = "ComfyHub"
ARG = "--autostart"


def is_supported() -> bool:
    """只有打包版 + Windows 才能写（开发模式写进去会开机弹 python 黑框）"""
    return os.name == "nt" and bool(getattr(sys, "frozen", False))


def exe_path() -> str:
    return os.path.abspath(sys.executable)


def _command(exe: str | None = None) -> str:
    return '"%s" %s' % (exe or exe_path(), ARG)


def read() -> str:
    """注册表里登记的命令行；没登记返回 ""

    读用 OpenKey（**不用 CreateKeyEx**）：探测不能有副作用 —— 光打开设置页
    就往注册表里建一个空键，卸载后残留一个孤儿项。
    """
    if os.name != "nt":
        return ""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0,
                            winreg.KEY_READ) as k:
            v, _t = winreg.QueryValueEx(k, _VALUE_NAME)
        return str(v or "")
    except Exception:                       # noqa: BLE001
        return ""


def is_enabled() -> bool:
    return bool(read())


def enable() -> tuple[bool, str]:
    if not is_supported():
        return False, "开发模式不支持开机自启（打包版可用）"
    try:
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0,
                                winreg.KEY_READ | winreg.KEY_WRITE) as k:
            winreg.SetValueEx(k, _VALUE_NAME, 0, winreg.REG_SZ, _command())
        return True, ""
    except Exception as e:                  # noqa: BLE001
        return False, "%s: %s" % (type(e).__name__, e)


def disable() -> tuple[bool, str]:
    if os.name != "nt":
        return True, ""
    try:
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0,
                                winreg.KEY_READ | winreg.KEY_WRITE) as k:
            try:
                winreg.DeleteValue(k, _VALUE_NAME)
            except FileNotFoundError:
                pass                        # 本来就没开，也算成功
        return True, ""
    except Exception as e:                  # noqa: BLE001
        return False, "%s: %s" % (type(e).__name__, e)


def sync() -> bool:
    """启动自愈：开着但路径对不上 → 改成当前路径。返回是否改过

    只在「已经开着」时动手：没开就绝不去写，用户的选择不能被我们偷偷打开。
    """
    cur = read()
    if not cur:
        return False
    want = _command()
    if cur.strip().lower() == want.strip().lower():
        return False
    ok, _err = enable()
    return bool(ok)


def state_text() -> str:
    """给界面用的一句话状态（当前路径与注册表不一致时点名）"""
    cur = read()
    if not cur:
        return "未开启"
    if cur.strip().lower() != _command().strip().lower():
        return "已开启（路径待更正）"
    return "已开启"
