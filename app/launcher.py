# -*- coding: utf-8 -*-
"""桌面壳：起本地服务 -> 开一个**可见的控制台窗口** -> 在窗口里打印地址 -> 等窗口被关掉。

为什么不是 pywebview / Electron：
* pywebview 打包后 pythonnet 加载 .NET 运行时失败（RuntimeError: Failed to
  resolve Python.Runtime.Loader.Initialize），且要多背 31.6 MiB；
* Electron 直接 100 MiB 起步。

**为什么不再用 Chromium 的 --app 无边框窗口**（2026-11-02 撤掉，依据见
docs/UX-UPGRADE-PLAN.md §1.11 第 7 条）：--app 那套曾经为了「看起来像个桌面
应用」付出了四笔代价，每一笔都是真实事故换来的 ——

1. 打包成 exe 后 Chrome 会以 0x80000003（STATUS_BREAKPOINT）在进 main 之前
   死掉，唯一解是加 --no-sandbox（真实的安全降级）；
2. 加了 --no-sandbox 之后 Chrome 会在窗口顶上挂一条「您使用的是不受支持的
   命令行标记」黄色警告条，还得再补一个 --test-type 把它压掉；
3. 不能复用用户默认 profile（会和已开着的浏览器抢单实例锁，--app 参数被
   忽略），于是每个浏览器都得维护一份独立 profile，还要预置 Preferences
   挡掉 Edge 的同步确认页（它会顶掉 --app 窗口，用户看到纯白空窗）；
4. 系统默认浏览器不是 Chromium 系（Firefox 等）时整套逻辑直接失效。

所以浏览器这一侧退回到「系统默认浏览器的普通标签页」，不认浏览器、不要
profile、不要 --no-sandbox、不会有警告条。

**生命周期改由控制台窗口负责**（2026-11-05，用户反馈「双击之后没反应」）：

之前打包是 --windowed（没有控制台），退出只能靠页面心跳：页面每 10 秒敲一次
/api/alive，连着 _SILENCE_SECONDS 秒没人敲门就认定页面已关。可真实机器上
双击后浏览器确实被拉起来了，页面却一个心跳都没发，于是 180 秒后进程悄悄自杀
—— 用户看到的现象就是「双击没反应」（服务起来了、窗口没出来、三分钟后连进程
都没了）。

现在的规矩简单到用户能一眼看懂：

* 打包用 --console，双击会出一个黑色的控制台窗口；
* 窗口里大字打印访问地址（浏览器没自动起来也能手敲）；
* **关掉这个控制台窗口 = 退出程序**。Windows 关控制台会给进程发
  CTRL_CLOSE_EVENT，这里用 SetConsoleCtrlHandler 接住它、置退出信号；回调
  本身不立刻返回，而是最多等 _CLOSE_GRACE_SECONDS 秒让主循环把 uvicorn 收完
  （不等的话系统在回调返回后几秒就强杀进程，实测退出码 0xC000013A，收尾没跑）。
* 页面上的「退出程序」按钮（POST /api/shutdown）照旧有效，Ctrl+C 也照旧有效。

心跳（/api/alive）从此只作诊断读数，不再参与退出判定 —— 这也是「180 秒自动
退出」被删掉的原因。
"""

from __future__ import annotations

import asyncio
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from typing import Callable, Optional

from .infra import lifecycle
from .infra import log as log_module
from .infra import paths as paths_module

#: 端口从 8765 往上试，最多试 20 个。写死一个端口会和用户其它软件打架。
BASE_PORT = 8765
PORT_PROBES = 20

#: 控制台关闭时 Windows 给的回调事件号（WinBase.h）。
_CTRL_CLOSE_EVENT = 2
_CTRL_LOGOFF_EVENT = 5
_CTRL_SHUTDOWN_EVENT = 6

#: 必须把 SetConsoleCtrlHandler 的回调对象钉在模块级：ctypes 的回调一旦被 GC
#: 回收，Windows 再发事件时就会跳进已释放的内存（真实崩溃，不是理论问题）。
_console_handler = None

#: 关窗回调最多等这么久让主循环收工。Windows 给 CTRL_CLOSE_EVENT 的宽限约 5 秒，
#: 取 3 秒留出余量；等不到就直接返回，由系统强杀（此时也不会丢数据）。
_CLOSE_GRACE_SECONDS = 3.0

_BANNER_RULE = "=" * 60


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
    机器没有任何注册的浏览器。失败不致命：地址已经打印在控制台窗口里了，
    用户手敲即可。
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


def announce(url: str, logger=None) -> str:
    """在控制台窗口里大字打印访问地址，返回打印出去的整段文本。

    这一段是用户唯一的「程序活着」的可见证据：浏览器没自动起来、页面白屏、
    分析卡住，只要这个窗口还开着，用户就知道服务还在，并且能自己敲地址。
    """

    text = "\n".join(
        [
            "",
            _BANNER_RULE,
            "  GroupReport 已经启动",
            "",
            "  请在浏览器里打开：",
            "      %s" % url,
            "",
            "  关掉这个窗口就退出程序（数据都在这台电脑上，不联网）",
            _BANNER_RULE,
            "",
        ]
    )
    try:
        print(text, flush=True)
    except Exception:  # noqa: BLE001 - 控制台流坏掉也不该让服务起不来
        pass
    if logger is not None:
        logger.info("访问地址：%s（关掉控制台窗口即退出）", url)
    return text


def _console_window_alive() -> bool:
    """控制台窗口还在不在。没有控制台时返回 True（没有窗口可等）。

    Windows 关掉控制台窗口时进程通常会被直接终止，所以这条判据是兜底：
    某些宿主（Windows Terminal、被重定向的控制台）会先发 CTRL_CLOSE_EVENT、
    再给几秒宽限，这期间主循环能靠它 orderly 收尾。
    """

    if sys.platform != "win32":
        return True
    try:
        import ctypes  # noqa: PLC0415 - 只有 Windows 需要

        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
    except Exception:  # noqa: BLE001 - 拿不到 win32 API 就别拦着退出
        return True

    try:
        handle = kernel32.GetConsoleWindow()
    except Exception:  # noqa: BLE001
        return True
    if not handle:
        # 没有控制台：pythonw、或 --windowed 构建。没有窗口可等，别自杀。
        return True
    try:
        return bool(user32.IsWindow(handle))
    except Exception:  # noqa: BLE001
        return True


def _install_console_close_handler(logger=None) -> bool:
    """把「关控制台 / 注销 / 关机」接到进程内的退出信号上。返回是否装上。

    Ctrl+C 刻意不接管（回调返回 False）：交给 Python 自己的 KeyboardInterrupt，
    这样开发时在控制台里按 Ctrl+C 的行为和以前一模一样。
    """

    global _console_handler
    if sys.platform != "win32":
        return False
    try:
        import ctypes  # noqa: PLC0415
        from ctypes import wintypes  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        return False

    handler_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)

    def _on_event(event: int) -> bool:
        if event in (_CTRL_CLOSE_EVENT, _CTRL_LOGOFF_EVENT, _CTRL_SHUTDOWN_EVENT):
            lifecycle.request_shutdown()
            if logger is not None:
                logger.info("控制台窗口正在关闭，服务退出")
            # Windows 在回调返回后只给几秒就强杀进程，实测退出码是
            # 0xC000013A（STATUS_CONTROL_C_EXIT）—— 那说明 finally 里的
            # server.should_exit + thread.join 压根没跑。所以这里主动等主
            # 循环收完再返回，让 uvicorn 走 orderly 收尾。
            lifecycle.wait_done(_CLOSE_GRACE_SECONDS)
            return True
        return False

    try:
        _console_handler = handler_type(_on_event)
        ok = bool(ctypes.windll.kernel32.SetConsoleCtrlHandler(_console_handler, True))
    except Exception:  # noqa: BLE001
        _console_handler = None
        return False
    return ok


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

    # 先打印地址再开浏览器：浏览器慢/失败时，用户至少立刻知道该敲什么。
    announce(url, logger)
    _install_console_close_handler(logger)

    if open_browser:
        open_page(url, logger)

    try:
        # 三条判据，谁先成立谁赢：页面点退出 / 服务线程死了 / 控制台窗口关了。
        _wait_for_exit(logger, alive=thread.is_alive, console_alive=_console_window_alive)
    except KeyboardInterrupt:
        logger.info("收到 Ctrl+C，服务退出")
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)
        # 告诉关窗回调「可以返回了」—— 它一直在 wait_done 上等着。
        lifecycle.mark_done()
    return 0


def _wait_for_exit(
    logger,
    *,
    alive: Optional[Callable[[], bool]] = None,
    console_alive: Optional[Callable[[], bool]] = None,
    poll: float = 0.5,
) -> None:
    """等到「用户不要了」为止。

    三条判据：

    1. **显式退出**（POST /api/shutdown，页面上的「退出程序」按钮；或者关控制台
       时 SetConsoleCtrlHandler 接住的 CTRL_CLOSE_EVENT）。这是唯一「秒退」的路径。
    2. **服务线程结束**（uvicorn 自己崩了/被关掉），没有等下去的意义。
    3. **控制台窗口没了**（console_alive）。打包成 --console 之后，那个黑色
       窗口就是程序的开关键；关掉它 = 退出程序。

    刻意**不再**用前端心跳判退出：真实机器上出现过「浏览器被拉起来、页面却一个
    心跳都没发」的情况，靠心跳收尸会在 180 秒后把还活着的服务悄悄杀掉，用户
    看到的现象就是「双击没反应」。心跳现在只留作诊断读数。
    """

    while True:
        if lifecycle.shutdown_requested():
            logger.info("收到退出请求，服务退出")
            return

        if alive is not None and not alive():
            logger.info("服务线程已结束，退出")
            return

        if console_alive is not None and not console_alive():
            logger.info("控制台窗口已关闭，退出")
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
            from .measure.toolkit import segment

            seconds = segment.warm_up(set(segment.load_stopwords()))
            logger.info("分词器预热完成，用时 %.2fs", seconds)
        except Exception:  # pragma: no cover - 预热失败不影响可用性
            logger.warning("分词器预热失败，第一次分析会稍慢", exc_info=True)

    threading.Thread(target=_worker, name="warm-up", daemon=True).start()


def _use_stable_event_loop() -> None:
    """Windows 上必须用 Selector 事件循环，不能用默认的 Proactor。

    实测踩到的坑：Proactor 下 uvicorn 能绑端口、日志也打「Uvicorn running on」，
    但每一个请求都超时，服务端刷一屏
    OSError: [WinError 64] 指定的网络名不再可用（accept 失败）。换成 Selector
    （IOCP 的旧实现）后同样的代码立刻正常。这个坑只在「uvicorn 跑在后台线程里」
    时出现，主线程直接跑 uvicorn.run() 不会 —— 而桌面壳正好是后台线程，所以必须显式设。
    """

    if sys.platform != "win32":
        return
    policy = getattr(asyncio, "WindowsSelectorEventLoopPolicy", None)
    if policy is not None and not isinstance(asyncio.get_event_loop_policy(), policy):
        asyncio.set_event_loop_policy(policy())
