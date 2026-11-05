# -*- coding: utf-8 -*-
"""程序入口：双击的就是它。

开发时：python -m app.main
打包后：GroupReport.exe（PyInstaller 的入口脚本也指向这里）

打包默认带控制台窗口（tools/build.py 的 --console）：那个黑色窗口就是程序的
开关键 —— 里面打印访问地址，关掉窗口即退出（见 app/launcher.py）。
"""

from __future__ import annotations

import argparse
import asyncio
import multiprocessing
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
    parser = argparse.ArgumentParser(prog="GroupReport", description="群聊年度报告生成器")
    parser.add_argument("--port", type=int, default=0, help="服务端口（0 = 自动挑一个空闲的）")
    parser.add_argument("--no-browser", action="store_true", help="只起服务，不开浏览器")
    parser.add_argument("--data-dir", default="", help="数据目录（默认：程序目录下的 data）")
    parser.add_argument("--version", action="store_true", help="打印版本号后退出")
    args = parser.parse_args(argv)

    if args.version:
        from . import __version__

        print(__version__)
        return 0

    _fix_console_encoding()

    # 冻结后必须在任何子进程创建之前调，否则 PyInstaller 打包的多进程会无限重启
    multiprocessing.freeze_support()

    # Windows 上先把事件循环策略换掉：Proactor 在后台线程里跑 uvicorn 会 accept 失败
    if sys.platform == "win32" and hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    if args.data_dir:
        from .infra import paths

        paths.init(override=args.data_dir)

    from .launcher import run

    return run(port=args.port, open_browser=not args.no_browser)


if __name__ == "__main__":
    sys.exit(main())
