# -*- coding: utf-8 -*-
"""PyInstaller 入口桩。

PyInstaller 需要一个可执行脚本作为入口，这里只做三件事：
1. 调 multiprocessing.freeze_support()——必须早于任何子进程创建，
   否则冻结后的多进程会无限重启（Windows spawn 语义）；
2. 把 app.main.main 暴露出去；
3. 用 sys.exit 传回退出码。

真正的逻辑全在 app/main.py，这里不写任何业务代码，避免打包态和源码态跑出两套行为。
"""

from __future__ import annotations

import multiprocessing
import sys


def _run() -> int:
    # 冻结后 multiprocessing 需要这一句；放在 import app 之前最安全
    multiprocessing.freeze_support()

    from app.main import main

    return main()


if __name__ == "__main__":
    sys.exit(_run())
