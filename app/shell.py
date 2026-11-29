# -*- coding: utf-8 -*-
"""shell 原语（0.8.42 T06：自 plugins_page._trash_dir 提升）

跨页复用的「进回收站」能力：插件卸载（plugins_page）、工具台删除
（toolbench_page）都走这里，行为必须一致 —— 移入回收站可恢复，不永久删。
"""
import os


def trash_path(path: str) -> None:
    """把文件/目录移入 Windows 回收站（可恢复，不永久删）

    必须走 winsub.run 隐藏窗口：裸 subprocess.run 会弹 CMD 黑窗。
    路径不存在 → 直接返回（幂等）；PowerShell 失败 → 抛 RuntimeError。
    """
    if not path or not os.path.exists(path):
        return
    # 必须走 winsub.run 隐藏窗口：裸 subprocess.run 会弹 CMD 黑窗
    from app.winsub import run as run_hidden
    ps = (
        "Add-Type -AssemblyName Microsoft.VisualBasic; "
        "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory("
        f"'{path}', 'OnlyErrorDialogs', 'SendToRecycleBin')"
    )
    r = run_hidden(["powershell", "-NoProfile", "-Command", ps],
                   capture_output=True, timeout=60, text=True,
                   encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "回收站操作失败").strip()[:300])
