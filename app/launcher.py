# -*- coding: utf-8 -*-
"""桌面壳：起本地服务 -> 开浏览器窗口 -> 等用户关掉。

为什么不是 pywebview / Electron：
* pywebview 打包后 pythonnet 加载 .NET 运行时失败（RuntimeError: Failed to
  resolve Python.Runtime.Loader.Initialize），且要多背 31.6 MiB；
* Electron 直接 100 MiB 起步。
所以这里走「本地 HTTP 服务 + 系统浏览器的 --app 模式」：
Chrome/Edge 的 --app= 能开一个没有地址栏的窗口，视觉上和桌面应用一样。
实测 Chrome 1.09 秒、Edge 1.37 秒出现窗口。

四档降级（用户第 14 条：不一定非要用 Edge；实测教训：要用**系统默认浏览器**）：
1. 读注册表拿系统默认浏览器，若它是 Chromium 系（Chrome / Edge / Brave /
   Vivaldi / Opera / Thorium …）就用它自己的 exe 开 --app 窗口；
2. 默认浏览器不是 Chromium 系（比如 Firefox）→ 退到本机装着的 Chrome / Edge；
3. 都没有（或用户强制普通浏览器）→ webbrowser.open()，开成普通标签页；
4. --app 起来后自己退出了（用户关了窗口）→ 服务跟着退出。

**打包成 exe 后 Chrome 必须加 --no-sandbox 才起得来**（2026-10-29 查明）：
同一个进程、同一份参数，PyInstaller 打出来的 exe 里 Popen 起 chrome 会在 0.2 秒内
以 0x80000003（STATUS_BREAKPOINT）死掉，profile 目录只落 7 个文件就停；而
python.exe 直接跑同一段代码则一切正常。让 chrome 自己写 --log-file 一个字都收不到，
说明它死在进 main 之前、且与沙箱初始化强相关 —— 关掉沙箱立刻活（profile 488 个文件、
窗口真的画出来）。以下五条**实测都是死的、别再试**：cmd.exe /c start（命令返回 0 但
没有 chrome 起来，之前那句「能起」是看错了，看到的是用户本来就开着的 chrome）、
explorer.exe 直起、ShellExecuteExW、explorer 的 Shell.Application.ShellExecute（VBS）、
WMI Win32_Process.Create（PermissionDenied）。所以：**冻结环境里第一次起不来就用
--no-sandbox 重试同一个候选**（同一个 profile 目录能直接重试成功，不用换目录）。
这是真实的安全降级，只在前一次真的失败后才做，并且写进日志。

为什么固定用一个独立 profile（data/cache/browser-profile/<exe 名>）：
直接复用用户默认 profile 会和已经开着的浏览器抢单实例锁，--app 的参数
会被已运行实例忽略，窗口就带着地址栏跳出来；而且我们不该往用户 profile
里塞任何东西。代价是「全新 profile 的首次启动引导」—— 详见
_SUPPRESS_FLAGS 与 _seed_profile_prefs()：实测 Edge 会在全新 profile 上
弹出「在所有设备上同步你的浏览数据」确认页，把 --app 窗口顶掉，
用户看到的就是一个纯白空窗（本文件 2026-10-29 修复的就是这个）。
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
from typing import Callable, Dict, List, Optional, Tuple

from .infra import heartbeat
from .infra import log as log_module
from .infra import paths as paths_module

#: 端口从 8765 往上试，最多试 20 个。写死一个端口会和用户其它软件打架。
BASE_PORT = 8765
PORT_PROBES = 20

#: 前端心跳（/api/alive）多久没来就认定窗口已关。
#: 必须显著大于浏览器的后台节流上限：Chrome 对隐藏页面会压到 1 分钟一次，
#: 对「隐藏超过 5 分钟」的页面还有 intensive throttling，所以取 300 秒。
_SILENCE_SECONDS = 300.0

#: 一次心跳都没收到时的宽限期：页面压根没加载起来（或用户换了个不跑 JS 的
#: 浏览器）时，没进程可等就不能无限挂着。
_GRACE_SECONDS = 90.0

#: 起一个浏览器后观察多久再判定「窗口立住了」。
#: 0.25 秒会误判：PyInstaller 的 --windowed 环境里 Chrome 会先起一个引导进程
#: 再自己退掉，父进程不是它，poll() 立刻就不为 None，于是默认浏览器是 Chrome
#: 的机器降级到了 Edge。
_WINDOW_SETTLE_SECONDS = 2.0

#: chrome 在冻结环境里被拒绝启动时的退出码：0x80000003 = STATUS_BREAKPOINT。
#: 只用来把日志写得明确些（判据是「进程没立住」，不是死抠这个码）。
_CHROME_BREAKPOINT_EXIT = 0x80000003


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


#: Chromium 系浏览器的可执行文件名（小写）。只有这一类才认 --app= 参数。
_CHROMIUM_EXES = frozenset(
    {
        "chrome.exe",
        "chrome_proxy.exe",
        "msedge.exe",
        "msedge_proxy.exe",
        "brave.exe",
        "vivaldi.exe",
        "thorium.exe",
        "opera.exe",
        "opera_gx.exe",
        "chromium.exe",
        "yandex.exe",
        "360chrome.exe",  # 360 极速浏览器
        "qqbrowser.exe",  # QQ 浏览器（Chromium 内核）
    }
)

#: 已知安装位置，按 (浏览器名, [相对 Program Files 的路径]) 排列。
#: 只在「默认浏览器不是 Chromium 系」或读不到默认浏览器时才用得上。
_KNOWN_LOCATIONS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("chrome", (r"Google\Chrome\Application\chrome.exe",)),
    ("edge", (r"Microsoft\Edge\Application\msedge.exe",)),
    ("brave", (r"BraveSoftware\Brave-Browser\Application\brave.exe",)),
    ("vivaldi", (r"Vivaldi\Application\vivaldi.exe",)),
)

#: 关掉一切「首次运行」打扰。逐条都对应实测见过的坑：
#: * no-first-run / no-default-browser-check：导入书签、设为默认的引导页；
#: * disable-sync：Edge 在全新 profile 上会弹「在所有设备上同步你的浏览数据」
#:   确认页，它会把 --app 窗口顶掉，用户看到的就是纯白空窗；
#: * disable-background-mode：不加这条，关掉窗口后浏览器进程仍在后台活着，
#:   proc.wait() 不返回，服务就跟着挂住（用户报的「关了窗口服务还在」）。
#: * test-type：**这条专治顶部那条「您使用的是不受支持的命令行标记：
#:   --no-sandbox」的黄色警告条**。冻结环境里 Chrome 必须 --no-sandbox 才起得来
#:   （见模块 docstring），而 Chrome 一旦看到 --no-sandbox 就会在窗口顶上挂一条
#:   警告条，把 --app 窗口压得很难看。--test-type 是 Chromium 官方认的「测试模式」
#:   标记，它会把这类「不推荐使用的标记」提示全部按测试模式放行。
#:   实测（PrintWindow 逐像素对比）：只有 --no-sandbox 时顶部 20 行差异，
#:   再加 --test-type 后与「没有任何降级标记」的基线 diff_rows=0；
#:   单独用 --test-type 不产生任何视觉变化，所以可以无条件常带。
_COMMON_FLAGS: Tuple[str, ...] = (
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-sync",
    "--disable-background-mode",
    "--disable-backgrounding-occluded-windows",
    "--disable-renderer-backgrounding",
    "--window-size=1180,820",
    "--test-type",
)

#: 按浏览器追加的抑制项。Edge 那几个 feature 名字是实测从 edge://version
#: 与同步弹窗 URL（edge://sync-confirmation-dialog/）反推出来的。
_EXTRA_FLAGS: Dict[str, Tuple[str, ...]] = {
    "msedge.exe": (
        "--disable-features=msEdgeSyncPromo,EdgeSyncConfirmation,msImplicitSignin,"
        "EdgeCollectionsInstantAnswers,msEdgeIdentityExperience",
    ),
    "chrome.exe": ("--disable-features=SigninPromo,SignInProfileCreation,ChromeSignin",),
}


def _exe_name(path: str) -> str:
    return os.path.basename(path).strip().lower()


def is_chromium(path: str) -> bool:
    """这个 exe 能不能吃 --app=（只有 Chromium 系认）。"""

    return _exe_name(path) in _CHROMIUM_EXES


def default_browser() -> str:
    """系统默认浏览器（http 协议）的 exe 绝对路径；读不到返回空串。

    走的是 Windows 自己的关联查询 AssocQueryStringW，比自己拼注册表键可靠：
    UserChoice 的 ProgId 可能是 ChromeHTML / MSEdgeHTM / 各种厂牌拼法，
    层层 desc 下去容易漏。ctypes 直连 shlwapi，失败就安静返回空串。
    """

    if sys.platform != "win32":
        return ""
    try:
        import ctypes
        from ctypes import wintypes

        shlwapi = ctypes.WinDLL("shlwapi", use_last_error=True)
        assoc_query = shlwapi.AssocQueryStringW
        assoc_query.argtypes = [
            wintypes.DWORD,  # flags
            ctypes.c_int,  # str
            wintypes.LPCWSTR,  # pszAssoc
            wintypes.LPCWSTR,  # pszExtra
            wintypes.LPWSTR,  # pszOut
            ctypes.POINTER(wintypes.DWORD),  # pcchOut
        ]
        assoc_query.restype = ctypes.c_long

        ASSCF_NONE = 0
        ASSOCSTR_EXECUTABLE = 2
        S_OK = 0
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        code = assoc_query(ASSCF_NONE, ASSOCSTR_EXECUTABLE, "http", "open", buffer, ctypes.byref(size))
        if code != S_OK:
            return ""
        candidate = (buffer.value or "").strip().strip('"')
        return candidate if candidate and Path(candidate).exists() else ""
    except Exception:  # noqa: BLE001 - 读不到默认浏览器不是错误，走候选列表
        return ""


def _browser_candidates() -> List[Tuple[str, str]]:
    """按优先级返回 (名字, 可执行文件路径)，**系统默认浏览器排第一**。

    以前这里是写死的 Chrome -> Edge 顺序，于是「默认浏览器是 Chrome 的机器
    却拉起 Edge」—— 用户明确要求以系统默认浏览器为准。
    """

    out: List[Tuple[str, str]] = []
    seen: set = set()

    preferred = default_browser()
    if preferred and is_chromium(preferred):
        name = Path(preferred).stem.lower()
        out.append((name, preferred))
        seen.add(os.path.normcase(str(Path(preferred))))

    local = os.environ.get("LOCALAPPDATA") or ""
    program_files = os.environ.get("ProgramFiles") or r"C:\Program Files"
    program_files_x86 = os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)"
    for name, rels in _KNOWN_LOCATIONS:
        for base in (local, program_files, program_files_x86):
            if not base:
                continue
            for rel in rels:
                candidate = Path(base) / rel
                key = os.path.normcase(str(candidate))
                if candidate.exists() and key not in seen:
                    out.append((name, str(candidate)))
                    seen.add(key)
                    break
    return out


def _profile_for(profile_root: Path, exe: str) -> Path:
    """每个浏览器一个独立 profile 目录。

    不能共用一个：profile 里有浏览器自己的单实例锁与状态文件，Chrome 与 Edge
    的格式也并不通用，换浏览器时复用同一个目录会把两者都搞坏。
    """

    return profile_root / (Path(exe).stem.lower() or "browser")


def _seed_profile_prefs(profile_dir: Path) -> None:
    """给全新 profile 预置一份 Preferences，把同步/登录/后台运行都关掉。

    命令行开关能挡掉大部分引导页，但 Edge 的同步确认页是由 profile 里的
    账号状态触发的，光靠 flag 不保险 —— 预置 Preferences 才是确定性的。
    已存在就**一个字都不改**（用户可能已经在这个 profile 里积累了点东西，
    而重复启动也不该每次重写文件）。
    """

    import json as json_module

    default_dir = profile_dir / "Default"
    prefs = default_dir / "Preferences"
    if prefs.exists():
        return
    try:
        default_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "browser": {"has_seen_welcome_page": True, "check_default_browser": False},
            "signin": {"allowed": False, "allowed_on_next_startup": False},
            "sync": {"disabled": True, "suppress_start": True},
            "profile": {"exit_type": "Normal", "exited_cleanly": True},
        }
        prefs.write_text(json_module.dumps(payload), encoding="utf-8")
    except OSError:
        # 写不进去就算了：flag 已经在挡，这里只是加固
        pass


def _build_args(
    exe: str,
    url: str,
    profile_dir: Path,
    *,
    no_sandbox: bool = False,
) -> List[str]:
    """拼命令行。no_sandbox 只在冻结环境里上一次启动失败后才置 True（见模块 docstring）。"""

    name = _exe_name(exe)
    args = [exe, "--app=" + url, "--user-data-dir=" + str(profile_dir)]
    args.extend(_COMMON_FLAGS)
    args.extend(_EXTRA_FLAGS.get(name, ()))
    if no_sandbox:
        args.append("--no-sandbox")
    return args


def _is_frozen() -> bool:
    """是不是 PyInstaller 打出来的 exe。冻结环境里 chrome 才需要 --no-sandbox。"""

    return bool(getattr(sys, "frozen", False))


def _launch_once(
    exe: str,
    url: str,
    profile_dir: Path,
    *,
    no_sandbox: bool,
    logger,
) -> Optional[subprocess.Popen]:
    """起一次窗口，等它立住。立住返回进程对象，否则（含 Popen 抛错）返回 None。"""

    try:
        proc = subprocess.Popen(
            _build_args(exe, url, profile_dir, no_sandbox=no_sandbox),
            close_fds=True,
        )
    except OSError as exc:
        if logger is not None:
            logger.warning(
                "起不了窗口（%s）：%s（%s）",
                "已降级沙箱" if no_sandbox else "默认",
                exe,
                exc,
            )
        return None

    # 给浏览器 2 秒：正常情况下 0.25 秒就够它立住，但实测在 PyInstaller 的
    # --windowed 环境里 Chrome 会先起一个引导进程再自己退掉（父进程不是它），
    # 只看 0.25 秒会把它误判成「参数被拒」，于是明明默认浏览器是 Chrome 却
    # 降级到了 Edge —— 用户看到的就是「凭什么不是我的 Chrome」。所以这里等到
    # 2 秒，并且把真实退出码写进日志，下次再猜错时日志里有据可查。
    deadline = time.monotonic() + _WINDOW_SETTLE_SECONDS
    while time.monotonic() < deadline:
        time.sleep(0.1)
        if proc.poll() is not None:
            break
    if proc.poll() is None:
        return proc

    if logger is not None:
        detail = ""
        if proc.returncode == _CHROME_BREAKPOINT_EXIT:
            detail = "，0x%X = STATUS_BREAKPOINT（冻结环境里被沙箱初始化拒绝的特征）" % _CHROME_BREAKPOINT_EXIT
        logger.warning(
            "窗口进程立刻退出了（exit=%s%s，profile=%s）：%s",
            proc.returncode,
            detail,
            profile_dir,
            exe,
        )
    return None


def open_window(
    url: str,
    profile_root: Path,
    *,
    prefer_plain: bool = False,
    logger=None,
) -> Optional[subprocess.Popen]:
    """开一个无地址栏窗口。返回进程对象；降级到普通浏览器时返回 None。

    profile_root 是**根目录**，每个浏览器在下面用自己的子目录（见 _profile_for）：
    直接用用户默认 profile 会和已经开着的浏览器抢单实例锁，--app 的参数会被
    已运行的实例忽略，窗口就带着地址栏跳出来。

    每个候选都是「先按默认参数起一次；打包成 exe 时有且仅有这一次失败才用
    --no-sandbox 重试同一个 profile」。为什么只能在冻结环境里重试、以及为什么
    非重试不可，见模块 docstring 的实测记录。
    """

    frozen = _is_frozen()
    if not prefer_plain:
        for _name, exe in _browser_candidates():
            profile_dir = _profile_for(profile_root, exe)
            try:
                profile_dir.mkdir(parents=True, exist_ok=True)
            except OSError:
                continue
            _seed_profile_prefs(profile_dir)

            proc = _launch_once(exe, url, profile_dir, no_sandbox=False, logger=logger)
            if proc is not None:
                if logger is not None:
                    logger.info("窗口已打开：%s（pid %s）", exe, proc.pid)
                return proc

            if frozen:
                if logger is not None:
                    logger.warning(
                        "打包环境里第一次没起来，用 --no-sandbox 重试同一个 profile（已降级沙箱）：%s",
                        exe,
                    )
                proc = _launch_once(exe, url, profile_dir, no_sandbox=True, logger=logger)
                if proc is not None:
                    if logger is not None:
                        logger.warning(
                            "窗口已打开（已降级沙箱，仅本机页面）：%s（pid %s）", exe, proc.pid
                        )
                    return proc
            if logger is not None:
                logger.warning("换下一个浏览器：%s", exe)
    if logger is not None:
        logger.warning("没有可用的 Chromium 系浏览器，降级到系统默认的普通标签页")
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
        proc = open_window(url, profile, prefer_plain=prefer_plain, logger=logger)

    try:
        if open_browser:
            # 用户关掉窗口 -> 直接退出。这是「一个窗口、关了就没了」的关键：
            # 否则服务在后台挂着，用户下次双击会起第二个实例。
            _wait_for_window(proc, logger, alive=thread.is_alive)
        else:
            # --no-browser：只起服务，靠 Ctrl+C 结束
            while thread.is_alive():
                time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)
    return 0


def _wait_for_window(
    proc: Optional[subprocess.Popen],
    logger,
    *,
    alive: Optional[Callable[[], bool]] = None,
    silence: float = _SILENCE_SECONDS,
    grace: float = _GRACE_SECONDS,
    poll: float = 0.5,
) -> None:
    """等到「窗口没了」为止。

    两条判据同时用，谁先成立谁赢：

    1. **浏览器进程退出**（proc.wait）。--app 窗口是我们自己起的独立进程
       （独立 --user-data-dir，不和用户已开的浏览器合并实例），关掉窗口它就退出。
       但有些情况进程会赖着不走——加了扩展、后台任务、或者用户装了会驻留的
       浏览器——所以还有第 2 条兜底。
    2. **前端心跳停了**。页面里每 10 秒 GET 一次 /api/alive，服务端只记一个
       时间戳；连着 silence 秒没人敲门就认定窗口已关。这条对「普通标签页」
       模式是唯一的判据（那种模式下根本拿不到进程对象），对 --app 则用来
       收尸赖着不走的进程。

    注意 silence 必须显著大于浏览器对后台标签页的定时器节流上限（Chrome 对
    隐藏超过 5 分钟的页面会节流到 5 分钟一次）—— 所以取 300 秒。窗口在前台时
    心跳是 10 秒一次，进程退出那条判据会先把我们叫醒，用户感知是「秒退」。
    """

    beat = heartbeat.last
    #: 心跳时间戳是 time.monotonic()，这里必须用同一个时钟比 —— 混用
    #: time.time() 会让差值变成「墙钟减开机时长」，正负都毫无意义。
    started = time.monotonic()
    seen_beat = False

    while True:
        if not seen_beat and beat() > 0.0:
            seen_beat = True
        last = beat()

        if proc is not None and proc.poll() is not None:
            logger.info("浏览器窗口已关闭，服务退出")
            return

        now = time.monotonic()
        if seen_beat and now - last >= silence:
            logger.info("前端心跳已停 %.0f 秒，认定窗口关闭，服务退出", now - last)
            return
        if not seen_beat and now - started >= grace:
            # 一次心跳都没收到：可能是浏览器不支持 / 页面没加载出来。
            # 没有进程可等时不能无限挂住，给一次明确的放弃；有进程则继续等它。
            if proc is None:
                logger.warning("前端 %0.f 秒内没有心跳，且没有窗口进程可等，服务退出", grace)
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