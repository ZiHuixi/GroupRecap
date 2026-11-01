# -*- coding: utf-8 -*-
"""桌面壳：起本地服务 -> 用系统默认浏览器打开一个普通标签页 -> 等它退出。

为什么不是 pywebview / Electron：
* pywebview 打包后 pythonnet 加载 .NET 运行时失败（RuntimeError: Failed to
  resolve Python.Runtime.Loader.Initialize），且要多背 31.6 MiB；
* Electron 直接 100 MiB 起步。

**为什么不再用 Chromium 的 --app 无边框窗口**（2026-11-02 撤掉，依据见
docs/UX-UPGRADE-PLAN.md §1.11 第 7 条「exe 不要单独窗口，用默认浏览器当普通
标签页」）：--app 那套曾经为了「看起来像个桌面应用」付出了四笔代价，每一笔
都是真实事故换来的 ——

1. 打包成 exe 后 Chrome 会以 0x80000003（STATUS_BREAKPOINT）在进 main 之前
   死掉，唯一解是加 --no-sandbox（真实的安全降级）；
2. 加了 --no-sandbox 之后 Chrome 会在窗口顶上挂一条「您使用的是不受支持的
   命令行标记」黄色警告条，还得再补一个 --test-type 把它压掉；
3. 不能复用用户默认 profile（会和已开着的浏览器抢单实例锁，--app 参数被
   忽略），于是每个浏览器都得维护一份独立 profile，还要预置 Preferences
   挡掉 Edge 的同步确认页（它会顶掉 --app 窗口，用户看到纯白空窗）；
4. 系统默认浏览器不是 Chromium 系（Firefox 等）时整套逻辑直接失效。

普通标签页把这些全部抹平：不认浏览器、不要 profile、不要 --no-sandbox、
不会有警告条，用户在哪个浏览器里看都行。

**退出机制（普通标签页没有「窗口进程」可等）**：两条判据，谁先成立谁赢 ——

1. 页面上点「退出程序」-> `POST /api/shutdown` -> 服务端置一个进程内的
   Event -> 这里立刻收工（用户感知是「秒退」）；
2. 前端心跳停了。页面每 10 秒 GET 一次 /api/alive，服务端只记一个
   monotonic 时间戳；连着 _SILENCE_SECONDS 秒没人敲门就认定页面已关。
   这条覆盖「用户直接把标签页关掉」这种最自然的退出方式。

心跳时间戳只活在进程内存里：刻意不持久化、不写文件、不引依赖。
"""

from __future__ import annotations

import asyncio
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from typing import Callable, Optional

from .infra import heartbeat
from .infra import lifecycle
from .infra import log as log_module
from .infra import paths as paths_module

#: 端口从 8765 往上试，最多试 20 个。写死一个端口会和用户其它软件打架。
BASE_PORT = 8765
PORT_PROBES = 20

#: 前端心跳（/api/alive）多久没来就认定页面已关。
#: 必须显著大于浏览器的后台节流上限：Chrome 对隐藏页面会把定时器压到一分钟
#: 甚至更久一次，所以取 300 秒。用户主动点「退出程序」不受这个阈值影响。
_SILENCE_SECONDS = 300.0

#: 一次心跳都没收到时的宽限期：页面压根没加载起来（浏览器没起来、用户把
#: 地址栏关了、或者换了个不跑 JS 的浏览器）时不能无限挂着。给到 3 分钟是因为
#: webbrowser.open() 失败时我们只能把地址打进日志，用户手敲地址需要时间。
_GRACE_SECONDS = 180.0


def _free_port(start: int = BASE_PORT, tries: int = PORT_PROBES) -> int:
    for offset in range(tries):
        port = start + offset
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError("从 %d 起连续 %d 个端口都被占用" % (start, tries))


def _wait_ready(url: str, timeout: float = 20.0) -> bool:
    """轮询 /api/health 直到服务真的能响应。

    不能只看端口通：uvicorn 绑定端口之后还要加载 app、跑 migrate，
    这中间端口是通的但请求会 500/超时。
    """

    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=0.5) as resp:
                if resp.status == 200:
                    return True
        except Exception:  # noqa: BLE001 - 服务还没起来，什么异常都正常
            time.sleep(0.05)
    return False


def open_page(url: str, logger=None) -> bool:
    """用系统默认浏览器打开一个普通标签页。返回浏览器是否接受了这次请求。

    webbrowser.open() 只是「把 URL 交给操作系统」，返回 False 通常意味着这台
    机器没有任何注册的浏览器。失败不致命：地址会写进日志，用户手动打开即可，
    _wait_for_exit 那边的宽限期会替他留住服务。
    """

    opened = False
    try:
        opened = bool(webbrowser.open(url))
    except Exception:  # noqa: BLE001 - 浏览器注册表坏了也不该让程序起不来
        opened = False

    if logger is not None:
        if opened:
            logger.info("已在默认浏览器打开：%s", url)
        else:
            logger.warning("没能自动打开浏览器，请手动访问：%s", url)
    return opened


def run(
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    open_browser: bool = True,
) -> int:
    """起服务并进入主循环。返回值是进程退出码。"""

    import uvicorn

    from .server import create_app

    _use_stable_event_loop()
    #: 用 get() 而不是 init()：main.py 可能已经用 --data-dir 初始化过了
    data_paths = paths_module.get()
    data_paths.ensure()
    logger = log_module.setup(data_paths.logs)
    bind_port = port or _free_port()
    url = "http://%s:%d" % (host, bind_port)
    _start_warm_up(logger)
    app = create_app()
    config = uvicorn.Config(app, host=host, port=bind_port, log_level="warning", access_log=False)
    server = uvicorn.Server(config)

    thread = threading.Thread(target=server.run, name="uvicorn", daemon=True)
    thread.start()
    if not _wait_ready(url + "/api/health"):
        logger.error("服务没能在 20 秒内起来，端口 %d", bind_port)
        return 1
    logger.info("服务已就绪：%s", url)

    if open_browser:
        open_page(url, logger)

    try:
        if open_browser:
            # 页面点「退出」或心跳停了 -> 直接退出。否则服务会在后台挂着，
            # 用户下次双击会起第二个实例（端口会被 _free_port 顺延，多开无害
            # 但会留下好几个进程）。
            _wait_for_exit(logger, alive=thread.is_alive)
        else:
            # --no-browser：只起服务，靠 Ctrl+C 或 /api/shutdown 结束
            while thread.is_alive() and not lifecycle.shutdown_requested():
                time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)
    return 0


def _wait_for_exit(
    logger,
    *,
    alive: Optional[Callable[[], bool]] = None,
    silence: float = _SILENCE_SECONDS,
    grace: float = _GRACE_SECONDS,
    poll: float = 0.5,
) -> None:
    """等到「用户不要了」为止。

    两条判据同时用，谁先成立谁赢：

    1. **显式退出**（`POST /api/shutdown`）。页面上那个「退出程序」按钮打的
       就是它，服务端只置一个进程内的 Event。这是唯一「秒退」的路径。
    2. **前端心跳停了**。页面每 10 秒 GET 一次 /api/alive，服务端只记一个
       时间戳；连着 silence 秒没人敲门就认定页面已关。普通标签页模式下这是
       覆盖「用户直接把标签页关掉」的唯一判据 —— 我们拿不到浏览器进程。

    注意 silence 必须显著大于浏览器对后台标签页的定时器节流上限（隐藏久了
    Chrome 会压到一分钟甚至更久一次），所以取 300 秒。页面在前台时心跳是
    10 秒一次；用户主动退出走第 1 条，感知是「秒退」。
    """

    beat = heartbeat.last
    #: 心跳时间戳是 time.monotonic()，这里必须用同一个时钟比 —— 混用
    #: time.time() 会让差值变成「墙钟减开机时长」，正负都毫无意义。
    started = time.monotonic()
    seen_beat = False

    while True:
        if lifecycle.shutdown_requested():
            logger.info("收到退出请求，服务退出")
            return

        if not seen_beat and beat() > 0.0:
            seen_beat = True
        last = beat()

        now = time.monotonic()
        if seen_beat and now - last >= silence:
            logger.info("前端心跳已停 %.0f 秒，认定页面已关，服务退出", now - last)
            return
        if not seen_beat and now - started >= grace:
            # 一次心跳都没收到：可能是浏览器没起来 / 页面没加载出来。
            # 没有进程可等，不能无限挂住，给一次明确的放弃。
            logger.warning("前端 %.0f 秒内没有心跳，服务退出", grace)
            return
        if alive is not None and not alive():
            logger.info("服务线程已结束，退出")
            return
        time.sleep(poll)


def _start_warm_up(logger) -> None:
    """在后台线程里预热分词器，别挡住服务就绪。

    实测冷启动的第一次分析 12.7s，其中 1.7s 花在 jieba 词典加载与首次切词上；
    预热过的同一份数据 10.8s。这 1.7s 完全可以和 uvicorn 起服务、用户挑文件
    并行掉 —— 所以放到守护线程里，谁也不用等谁。预热与真正的分析如果撞上，
    由 segment 模块里的 _INIT_LOCK 串行化，不会两个线程一起建词典。
    """

    def _worker() -> None:
        try:
            from .core import segment

            seconds = segment.warm_up(set(segment.load_stopwords()))
            logger.info("分词器预热完成，用时 %.2fs", seconds)
        except Exception:  # pragma: no cover - 预热失败不影响可用性
            logger.warning("分词器预热失败，第一次分析会稍慢", exc_info=True)

    threading.Thread(target=_worker, name="warm-up", daemon=True).start()


def _use_stable_event_loop() -> None:
    """Windows 上必须用 Selector 事件循环，不能用默认的 Proactor。

    实测踩到的坑：Proactor 下 uvicorn 能绑端口、日志也打「Uvicorn running on」，
    但每一个请求都超时，服务端刷一屏
    `OSError: [WinError 64] 指定的网络名不再可用`（accept 失败）。换成 Selector
    （IOCP 的旧实现）后同样的代码立刻正常。这个坑只在「uvicorn 跑在后台线程里」
    时出现，主线程直接跑 uvicorn.run() 不会 —— 而桌面壳正好是后台线程，所以必须显式设。
    """

    if sys.platform != "win32":
        return
    policy = getattr(asyncio, "WindowsSelectorEventLoopPolicy", None)
    if policy is not None and not isinstance(asyncio.get_event_loop_policy(), policy):
        asyncio.set_event_loop_policy(policy())
