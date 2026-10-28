# -*- coding: utf-8 -*-
"""前端心跳：判断「浏览器窗口还在不在」。

为什么要这个东西：桌面壳把服务起在本机、用浏览器开一个窗口。--app 模式下
我们能拿到那个窗口的进程，关掉它就退出；但两种情况下等不到进程：

* 用户用的是普通标签页（Firefox / 或者加了 --plain-browser）；
* 浏览器进程赖着不走（扩展、后台任务、驻留型浏览器）。

所以再加一条与浏览器无关的判据：页面里每 10 秒 GET 一次 /api/alive，
服务端只把「最近一次敲门时间」记在内存里。连着几分钟没人敲门，就认定
窗口已经关了。这里刻意不做任何持久化、不写文件、不引依赖 —— 它只是
一个进程内的 float。
"""

from __future__ import annotations

import threading
import time

#: 最近一次心跳的单调时间戳（秒）。0 表示这一进程还没收到过心跳。
_last: float = 0.0
_lock = threading.Lock()


def touch() -> float:
    """记一次心跳，返回当前时间戳。"""

    global _last
    now = time.monotonic()
    with _lock:
        _last = now
    return now


def last() -> float:
    """最近一次心跳的 monotonic 时间戳；从没收到过返回 0.0。"""

    with _lock:
        return _last


def reset() -> None:
    """清空（测试用）。"""

    global _last
    with _lock:
        _last = 0.0
