# -*- coding: utf-8 -*-
"""程序入口：双击的就是它。

开发时：python -m app.main
打包后：GroupRecap.exe（PyInstaller 的入口脚本也指向这里）

打包默认带控制台窗口（tools/build.py 的 --console）：那个黑色窗口就是程序的
开关键 —— 里面打印访问地址，关掉窗口即退出（见 app/launcher.py）。
"""

from __future__ import annotations

import argparse
import multiprocessing
from pathlib import Path
import threading
import os
import sys


def _fix_console_encoding() -> None:
    """让 Windows 控制台按 UTF-8 输出，否则中文日志全是乱码。

    三个坑要一起处理：
    1. Windows 默认代码页是 936（GBK），中文日志在控制台里全是乱码；
    2. 没有控制台时（pythonw、或 --windowed 构建）sys.stdout 是 None，
       任何 print/logging 都会炸；
    3. PyInstaller 下 sys.stdout 可能是包装过的流，没有 reconfigure。

    默认构建是带控制台的，所以第 2 条只是兜底：真的没有控制台时才塞空写入器。
    """

    if sys.platform != "win32":
        return
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is None:
            # 没有控制台（--windowed / pythonw）：塞一个空写入器，让 logging 不至于崩
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
            continue
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="GroupRecap", description="群聊年度报告生成器")
    parser.add_argument("--port", type=int, default=0, help="服务端口（0 = 自动挑一个空闲的）")
    parser.add_argument("--no-browser", action="store_true", help="只起服务，不开浏览器")
    parser.add_argument("--data-dir", default="", help="数据目录（默认：程序目录下的 data）")
    parser.add_argument("--version", action="store_true", help="打印版本号后退出")
    parser.add_argument('--apply-desktop-update', help=argparse.SUPPRESS)
    parser.add_argument('--desktop-update-trial', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    _fix_console_encoding()

    # 冻结后必须在任何子进程创建之前调，否则 PyInstaller 打包的多进程会无限重启
    multiprocessing.freeze_support()

    from .infra import paths

    if args.version:
        from . import __version__

        version = __version__
        if sys.platform == 'win32' and paths.is_frozen():
            from .infra.update_install import active_installation, install_home
            _, state = active_installation(install_home(paths.program_dir()))
            if state:
                from .versioning import parse_release_version
                selected = state.get('version')
                if selected and parse_release_version(selected) > parse_release_version(version):
                    version = selected
        print(version)
        return 0

    if sys.platform == 'win32' and paths.is_frozen():
        try:
            return _run_desktop(args)
        except Exception as error:
            from .infra.desktop_diagnostics import startup_failed
            return startup_failed(args.data_dir or None, 'bootstrap', error=error,
                                  dialog=not args.no_browser and not args.desktop_update_trial,
                                  evidence={'subReason': 'server_init_failed', 'failureStage': 'desktop_bootstrap'})
    if args.apply_desktop_update or args.desktop_update_trial:
        return 1
    if args.data_dir:
        paths.init(override=args.data_dir)
    from .launcher import run
    return run(port=args.port, open_browser=not args.no_browser)


def _run_desktop(args):
    from . import __version__
    from .versioning import parse_release_version
    from .infra import paths
    from .infra.desktop_update import EXE, STATE_DIR, UPDATE_KEY_NAME
    from .infra import update_install
    from .launcher import run
    from .napcat.locking import Lease

    program = paths.program_dir()
    home = update_install.install_home(program)
    if args.apply_desktop_update:
        if program != home:
            return 1
        return update_install.apply_update(home, args.apply_desktop_update)

    options = (['--port', str(args.port)] if args.port else []) + (['--no-browser'] if args.no_browser else [])
    gate = None
    trial = None
    if args.desktop_update_trial:
        try:
            home, folder = update_install.verify_trial(program, args.desktop_update_trial)
        except (ValueError, OSError, KeyError) as error:
            update_install.log_failure(home, error)
            from .infra.desktop_diagnostics import startup_failed
            return startup_failed(args.data_dir or None, 'validate', error=error)
        trial = (threading.Event(), lambda: update_install.confirm_trial(home, folder))
    elif (home / STATE_DIR).exists():
        gate = Lease(home / STATE_DIR / 'apply.lock')
        if not update_install.wait_for_lease(gate, 3):
            print('GroupRecap 正在应用更新，请稍后再试。', file=sys.stderr)
            return 1

    lease = None
    installed = home if (home / UPDATE_KEY_NAME).is_file() else None
    running = None
    try:
        override = args.data_dir
        if trial is None:
            update_install.recover_pending(home)
            active, state = update_install.active_installation(home)
            if state:
                saved_data = str(home / 'data') if state.get('portable') else state['data']
                override = override or os.environ.get('GROUPREPORT_DATA_DIR') or saved_data
                if program == home and parse_release_version(__version__) >= parse_release_version(state['version']):
                    # A newer package can still be installed by hand over the original launcher.
                    (home / STATE_DIR / 'active.json').unlink()
                    active = program
            if active != program:
                if override:
                    options.extend(['--data-dir', str(Path(override).expanduser().resolve())])
                update_install.spawn(active / EXE, options)
                return 0
        if installed:
            running = Lease(home / STATE_DIR / 'run.lock')
            if not running.acquire():
                print('此安装的 GroupRecap 已在运行。', file=sys.stderr)
                return 1
        data = paths.init(override=override)
        lease = update_install.data_lease(data.root)
        if not lease.acquire():
            print('已有 GroupRecap 正在使用这个数据目录。', file=sys.stderr)
            return 1
        if gate:
            gate.release()
            gate = None
        return run(port=args.port, open_browser=not args.no_browser, update_home=installed,
                   restart_args=options, update_trial=trial)
    except Exception as error:
        if trial is None:
            raise
        update_install.log_failure(home, error)
        from .infra.desktop_diagnostics import save_failure
        save_failure(args.data_dir or None, 'update.install.failed', 'update', 'ready',
                     error=error, evidence={'subReason': 'update_trial_failed', 'failureStage': 'update_trial'})
        return 1
    finally:
        if gate:
            gate.release()
        if lease:
            lease.release()
        if running:
            running.release()


if __name__ == "__main__":
    sys.exit(main())
