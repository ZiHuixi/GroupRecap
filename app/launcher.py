# -*- coding: utf-8 -*-
"""启动本地服务，在系统浏览器打开工作台。服务随退出指令、控制台关闭或服务线程结束而停止。"""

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


def _wait_ready(url: str, timeout: float = 20.0, probe_error: Optional[list] = None) -> bool:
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
                if probe_error is not None:
                    probe_error[0] = {'httpStatus': resp.status}
        except Exception as error:  # noqa: BLE001 - 服务还没起来，什么异常都正常
            if probe_error is not None:
                from .infra.diagnostics import error_evidence
                probe_error[0] = error_evidence(error)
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
            logger.debug("已在默认浏览器打开：%s", url)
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
            "  GroupRecap 已经启动 · %s" % url,
            "  退出程序：在工作台选择退出，或关闭此窗口。",
            "",
        ]
    )
    try:
        print(text, flush=True)
    except Exception:  # noqa: BLE001 - 控制台流坏掉也不该让服务起不来
        pass
    if logger is not None:
        logger.debug("访问地址：%s（关掉控制台窗口即退出）", url)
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
    update_home=None,
    restart_args=(),
    update_trial=None,
) -> int:
    """起服务并进入主循环。返回值是进程退出码。"""

    import uvicorn

    from .server import create_app
    from .infra.desktop_diagnostics import startup_failed

    #: 用 get() 而不是 init()：main.py 可能已经用 --data-dir 初始化过了
    data_paths = paths_module.get()
    desktop_dialog = open_browser and paths_module.is_frozen() and not update_trial
    try:
        data_paths.ensure()
        from .infra.process_temp import configure_temp_directory
        configure_temp_directory(data_paths.root,'server')
        logger = log_module.setup(data_paths.logs)
        bind_port = port or _free_port()
    except (OSError, ValueError, RuntimeError) as error:
        return startup_failed(
            data_paths.root, 'prepare', error=error, dialog=desktop_dialog,
            evidence={'subReason': 'port_exhausted' if isinstance(error, RuntimeError) else None,
                      'failureStage': 'desktop_prepare'},
        )
    url = "http://%s:%d" % (host, bind_port)
    _start_warm_up(logger)
    trial_event, confirm_update = update_trial or (None, None)
    server_error = [None]
    probe_error = [None]
    try:
        app = create_app(auto_check_updates=True, update_home=update_home, restart_args=restart_args,
                         trial_event=trial_event)
        config = uvicorn.Config(app, host=host, port=bind_port, log_level="warning", access_log=False)
        server = uvicorn.Server(config)
        thread = threading.Thread(target=_run_server, args=(server, server_error), name="uvicorn", daemon=True)
        thread.start()
    except Exception as error:
        logger.exception('Server initialization failed')
        return startup_failed(
            data_paths.root, 'bootstrap', error=error, dialog=desktop_dialog,
            evidence={'subReason': 'server_init_failed', 'failureStage': 'desktop_bootstrap'},
        )
    if not _wait_ready(url + "/api/health", probe_error=probe_error) or not server.started or not thread.is_alive():
        server.should_exit = True
        thread.join(timeout=5)
        if server_error[0] is not None or not thread.is_alive():
            return startup_failed(
                data_paths.root, 'ready', error=server_error[0], dialog=desktop_dialog,
                evidence={'subReason': 'server_thread_died', 'failureStage': 'desktop_ready'},
            )
        ev = dict(probe_error[0] or {})
        ev.update(subReason='health_timeout', failureStage='desktop_ready')
        return startup_failed(data_paths.root, 'ready', dialog=desktop_dialog, evidence=ev)
    if confirm_update:
        if not confirm_update():
            server.should_exit = True
            thread.join(timeout=5.0)
            return startup_failed(
                data_paths.root, 'ready',
                evidence={'subReason': 'update_confirm_failed', 'failureStage': 'update_trial'},
            )
        trial_event.set()
    logger.debug("服务已就绪：%s", url)

    # 先打印地址再开浏览器：浏览器慢/失败时，用户至少立刻知道该敲什么。
    announce(url, logger)
    _install_console_close_handler(logger)

    if open_browser:
        page = url + '/#/settings?section=about' if update_trial else url
        open_page(page, logger)

    try:
        # 三条判据，谁先成立谁赢：页面点退出 / 服务线程死了 / 控制台窗口关了。
        _wait_for_exit(logger, alive=thread.is_alive, console_alive=_console_window_alive)
    except KeyboardInterrupt:
        logger.info("收到 Ctrl+C，服务退出")
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)
        if thread.is_alive():
            from .infra.desktop_diagnostics import save_failure, show
            value, path = save_failure(data_paths.root, 'desktop.cleanup.failed', 'desktop', 'cleanup',
                                       recovery='cleanup_pending',
                                       evidence={'subReason': 'shutdown_timeout', 'failureStage': 'desktop_shutdown'})
            show(value, path)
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
            logger.debug("分词器预热完成，用时 %.2fs", seconds)
        except Exception:  # pragma: no cover - 预热失败不影响可用性
            logger.warning("分词器预热失败，第一次分析会稍慢", exc_info=True)

    threading.Thread(target=_worker, name="warm-up", daemon=True).start()


def _run_server(server, error_box=None) -> None:
    try:
        if sys.platform != "win32":
            server.run()
            return

        # Proactor can stop accepting connections in the desktop service thread (WinError 64).
        # Drive serve() directly because Server.run() can select its own loop factory.
        if hasattr(asyncio, "Runner"):
            with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
                runner.run(server.serve())
            return

        # Python 3.10's asyncio.run() creates the loop through the current policy.
        policy = asyncio.get_event_loop_policy()
        try:
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
            asyncio.run(server.serve())
        finally:
            asyncio.set_event_loop_policy(policy)
    except BaseException as error:
        if error_box is not None:
            error_box[0] = error
        raise
