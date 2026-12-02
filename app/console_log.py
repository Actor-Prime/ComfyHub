# -*- coding: utf-8 -*-
"""控制台日志落盘（2026-12-02）

为什么要有：控制台页的日志只在 `ProcManager.log_buffer` 里（内存 4000 行），
程序一退出就没了。客户遇到问题时通常的操作是「关掉软件 → 重开 → 想发日志」，
此时手里什么都拿不到 —— 之前只能靠 app.log（只有防御性 except 的痕迹），
ComfyUI 自己的报错（缺包、显存不足、节点崩）全丢。

落盘策略：
  · 位置：<数据根>/logs/console_YYYYMMDD.log（按天分文件，便于只带最近几天）
  · 单文件超过 MAX_BYTES 时轮转一份 .1（保留上一份，不无限长）
  · 写失败/磁盘满一律静默：排障工具绝不能成为新的故障源
  · 只写「实例 id + 原文」，不额外采集任何用户信息
"""
import os
import threading
import time

from app.paths import data_root

MAX_BYTES = 8 * 1024 * 1024       # 单文件上限
KEEP_DAYS = 7                      # diag_export 只带最近 7 天（这个常量给它用）

_lock = threading.Lock()
_fh = None          # 当前打开的日志句柄
_day = ""           # 句柄对应的日期（跨天要换文件）
_size = 0           # 已写字节数（用于轮转判断，避免每次都 stat）


def _logs_dir() -> str:
    d = os.path.join(data_root(), "logs")
    os.makedirs(d, exist_ok=True)
    return d


def path_for(day: str = "") -> str:
    """某天的日志路径；day 形如 20261202（默认今天）"""
    day = day or time.strftime("%Y%m%d")
    return os.path.join(_logs_dir(), f"console_{day}.log")


def _open(day: str):
    """打开（或切换到）当天文件；返回 (句柄, 初始大小)"""
    p = path_for(day)
    fh = open(p, "a", encoding="utf-8", errors="replace", buffering=1)
    try:
        size = os.path.getsize(p)
    except OSError:
        size = 0
    return fh, size


def _close():
    global _fh, _size
    if _fh is not None:
        try:
            _fh.close()
        except Exception:
            pass
    _fh, _size = None, 0


def _rotate(p: str):
    """把当前文件挪成 .1（覆盖旧的 .1），失败就继续往原文件写"""
    try:
        if os.path.isfile(p):
            os.replace(p, p + ".1")
    except Exception:
        pass


def append(inst_id: str, line: str, ts: float | None = None) -> None:
    """追加一行。**永不抛异常**（被 UI 日志路径每行调用）。"""
    global _fh, _day, _size
    try:
        if not isinstance(line, str):
            line = str(line)
        day = time.strftime("%Y%m%d", time.localtime(ts or time.time()))
        with _lock:
            if _fh is None or _day != day:
                _close()
                _day = day
                _fh, _size = _open(day)
            if _fh is None:
                return
            if _size >= MAX_BYTES:
                p = path_for(_day)
                _close()
                _rotate(p)
                _fh, _size = _open(_day)
                if _fh is None:
                    return
            stamp = time.strftime("%H:%M:%S", time.localtime(ts or time.time()))
            text = f"[{stamp}] [{inst_id}] {line}\n"
            _fh.write(text)
            _size += len(text.encode("utf-8", "replace"))
    except Exception:
        # 关掉句柄避免下次继续往坏文件写；下一次 append 会重开
        try:
            _close()
        except Exception:
            pass


def files(days: int = KEEP_DAYS) -> list:
    """最近 days 天的日志文件（新的在前）；读不动返回空表"""
    out = []
    try:
        d = _logs_dir()
        cutoff = time.time() - max(1, days) * 86400
        for name in os.listdir(d):
            if not (name.startswith("console_") and name.endswith(".log")):
                continue
            p = os.path.join(d, name)
            try:
                if os.path.getmtime(p) < cutoff:
                    continue
            except OSError:
                continue
            out.append(p)
        out.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    except Exception:
        return []
    return out


def close() -> None:
    """退出时收尾（不调也不会丢数据：每行都是 flush 的）"""
    with _lock:
        _close()
