# -*- coding: utf-8 -*-
"""桌面壳：起本地服务 -> 开浏览器窗口 -> 等用户关掉。

为什么不是 pywebview / Electron：
* pywebview 打包后 pythonnet 加载 .NET 运行时失败（RuntimeError: Failed to
  resolve Python.Runtime.Loader.Initialize），且要多背 31.6 MiB；
* Electron 直接 100 MiB 起步。
所以这里走「本地 HTTP 服务 + 系统浏览器的 --app 模式」：
Chrome/Edge 的 --app= 能开一个没有地址栏的窗口，视觉上和桌面应用一样。
实测 Chrome 1.09 秒、Edge 1.37 秒出现窗口。

三档降级（用户第 14 条：不一定非要用 Edge）：
1. 找 Chrome / Edge，用 --app= 开无边框窗口（最好）
2. 都没有（或用户强制普通浏览器）→ webbrowser.open()，开成普通标签页
3. --app 起来后自己退出了（用户关了窗口）→ 服务跟着退出
"""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from typing import List, Optional, Tuple

from .infra import log as log_module
from .infra import paths as paths_module

#: 端口从 8765 往上试，最多试 20 个。写死一个端口会和用户其它软件打架。
BASE_PORT = 8765
PORT_PROBES = 20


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


def _browser_candidates() -> List[Tuple[str, str]]:
    """按优先级返回 (名字, 可执行文件路径)。"""

    out: List[Tuple[str, str]] = []
    local = os.environ.get("LOCALAPPDATA") or ""
    program_files = os.environ.get("ProgramFiles") or r"C:\Program Files"
    program_files_x86 = os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)"
    for name, rels in (
        ("chrome", [r"Google\Chrome\Application\chrome.exe"]),
        ("edge", [r"Microsoft\Edge\Application\msedge.exe"]),
    ):
        for base in (local, program_files, program_files_x86):
            if not base:
                continue
            for rel in rels:
                candidate = Path(base) / rel
                if candidate.exists():
                    out.append((name, str(candidate)))
                    break
    return out


def open_window(url: str, profile_dir: Path, *, prefer_plain: bool = False) -> Optional[subprocess.Popen]:
    """开一个无地址栏窗口。返回进程对象；降级到普通浏览器时返回 None。

    profile_dir 单独给一个目录：直接用用户默认 profile 会和已经开着的浏览器
    抢单实例锁，--app 的参数会被已运行的实例忽略，窗口就带着地址栏跳出来。
    """

    if not prefer_plain:
        profile_dir.mkdir(parents=True, exist_ok=True)
        for name, exe in _browser_candidates():
            args = [
                exe,
                "--app=" + url,
                "--user-data-dir=" + str(profile_dir),
                "--no-first-run",
                "--no-default-browser-check",
                "--window-size=1180,820",
            ]
            try:
                proc = subprocess.Popen(args, close_fds=True)
            except OSError:
                continue
            # 给窗口 2 秒；如果进程立刻没了（参数被拒），降级到下一档
            time.sleep(0.25)
            if proc.poll() is None:
                return proc
    webbrowser.open(url)
    return None


def run(
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    prefer_plain: bool = False,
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

    proc: Optional[subprocess.Popen] = None
    if open_browser:
        profile = data_paths.cache / "browser-profile"
        proc = open_window(url, profile, prefer_plain=prefer_plain)

    try:
        if proc is not None:
            # 用户关掉那个窗口 -> 直接退出。这是「一个窗口、关了就没了」的关键：
            # 否则服务在后台挂着，用户下次双击会起第二个实例。
            proc.wait()
        else:
            # 普通浏览器模式下没有「窗口进程」可等，只能等服务被 Ctrl+C 打断
            while thread.is_alive():
                time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)
    return 0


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