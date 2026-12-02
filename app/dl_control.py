# -*- coding: utf-8 -*-
"""下载的「暂停 / 取消」信号（2026-12-02 客户要求）

客户原话：「这个下载能不能加个取消下载，不然开始下载之后不能停止」。
模型动辄 3~30GB，点完「下载模型」只能等，反悔了只能关软件。

两种语义必须分开（磁盘后果完全不同）：
    · 暂停 pause  ：只停传输，`.part` 原样留着 → 下次点「继续下载」按 Range 续传。
                    软件闪退 / 断电留下的 `.part` 走的也是这条续传路径，
                    所以「暂停」不是暂停按钮专属的，崩溃本身就是一次暂停。
    · 取消 cancel ：停传输 + 由调用方删掉 `.part`（取消 = 连残留一起清）。

为什么用协作式信号，而不是 QThread.terminate()：
下载线程正在写文件，强杀会留下「长度对得上、内容错位」的半块写入，
下次续传 sha256 校验必失败、又得从 0 重来。协作式 = 线程自己看到信号后
关掉连接与文件句柄再退出。

**每次下载新建一个实例**，不做模块级全局 Event：组件包 / 模型 / torch
可能在不同线程里同时下，一个全局信号会让「暂停模型」顺手掐掉别人的 torch。
"""
import threading


class DownloadControl:
    """一次下载的停止信号（duck-typing：bootstrap 只调 stopped()，不 import 本类）"""

    def __init__(self):
        self._ev = threading.Event()
        self.reason = ""            # ""（跑着）/ "pause" / "cancel"

    # ---- 控制侧（UI 线程调用）----
    def stop(self, reason: str = "pause") -> None:
        """叫停。reason 只认 pause / cancel，其它值按 pause 处理（宁可保断点）"""
        self.reason = reason if reason in ("pause", "cancel") else "pause"
        self._ev.set()

    # ---- 下载侧（worker 线程调用，必须无锁无阻塞）----
    def stopped(self) -> bool:
        return self._ev.is_set()

    def clear(self) -> None:
        """撤销信号（同一对象复用时用；正常流程是每次新建）"""
        self.reason = ""
        self._ev.clear()

    @property
    def paused(self) -> bool:
        return self.reason == "pause" and self._ev.is_set()

    @property
    def cancelled(self) -> bool:
        return self.reason == "cancel" and self._ev.is_set()
