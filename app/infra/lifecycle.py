# -*- coding: utf-8 -*-
"""进程内「请退出」信号。

桌面壳改用系统默认浏览器的普通标签页之后，我们**拿不到浏览器进程**，也就
失去了「用户关掉窗口」这个最直接的信号。退出因此拆成两条通道：

* 页面上点「退出程序」-> `POST /api/shutdown` -> 置这里的 Event -> 桌面壳
  的等待循环在下一个 poll（0.5 秒）看到它，立刻收工；
* 用户直接把标签页关掉 -> 前端心跳（/api/alive）停下 -> 桌面壳靠静默超时退出。

为什么单独一个模块而不是塞进 heartbeat：两者语义完全不同。心跳是「页面还活着」
的**读数**，退出是「别干了」的**指令**；把指令混进读数里，测试与日志都会含糊。
和 heartbeat 一样，这里只有一个进程内的 Event，不持久化、不写文件、不引依赖。
"""

from __future__ import annotations

import threading

_shutdown = threading.Event()


def request_shutdown() -> None:
    """置位「请退出」。可以重复调用（幂等）。"""

    _shutdown.set()


def shutdown_requested() -> bool:
    """是否已经有人请求退出。"""

    return _shutdown.is_set()


def reset() -> None:
    """清空（测试用）。"""

    _shutdown.clear()
