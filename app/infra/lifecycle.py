# -*- coding: utf-8 -*-
"""进程内「请退出」信号。

桌面壳改用系统默认浏览器的普通标签页之后，我们**拿不到浏览器进程**，也就
失去了「用户关掉窗口」这个最直接的信号。退出因此拆成两条通道：

* 页面上点「退出程序」-> `POST /api/shutdown` -> 置这里的 Event -> 桌面壳
  的等待循环在下一个 poll（0.5 秒）看到它，立刻收工；
* 用户关掉控制台窗口 -> Windows 发 CTRL_CLOSE_EVENT -> SetConsoleCtrlHandler
  置这里的 Event，主循环在下一个 poll 收工。

2026-11-05 之后**不再**靠前端心跳判退出：真实机器上出现过「浏览器被拉起来、
页面却一个心跳都没发」的情况，靠静默超时收尸会在 180 秒后把还活着的服务
悄悄杀掉（用户看到的就是「双击没反应」）。心跳只作诊断读数。

另外有一个 `_done` 事件：Windows 发 CTRL_CLOSE_EVENT 之后只给约 5 秒宽限就
强杀进程，所以关窗回调置位 `request_shutdown()` 之后要**等主循环真的收完**
（`wait_done()`）再返回，否则 uvicorn 的 orderly 收尾根本来不及跑。

为什么单独一个模块而不是塞进 heartbeat：两者语义完全不同。心跳是「页面还活着」
的**读数**，退出是「别干了」的**指令**；把指令混进读数里，测试与日志都会含糊。
和 heartbeat 一样，这里只有一个进程内的 Event，不持久化、不写文件、不引依赖。
"""

from __future__ import annotations

import threading

_shutdown = threading.Event()
_done = threading.Event()


def request_shutdown() -> None:
    """置位「请退出」。可以重复调用（幂等）。"""

    _shutdown.set()


def shutdown_requested() -> bool:
    """是否已经有人请求退出。"""

    return _shutdown.is_set()


def mark_done() -> None:
    """标记「主循环已经收工」。关窗回调靠它判断能不能返回。"""

    _done.set()


def shutdown_done() -> bool:
    """主循环是否已经收完。"""

    return _done.is_set()


def wait_done(timeout: float) -> bool:
    """等主循环收工，最多等 timeout 秒。返回是否等到了。"""

    return _done.wait(timeout)


def reset() -> None:
    """清空（测试用）。"""

    _shutdown.clear()
    _done.clear()
