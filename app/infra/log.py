# -*- coding: utf-8 -*-
"""日志：写到 data/logs/groupreport.log，同时打到控制台。

不依赖 logging.config 文件，避免打包后找不到配置文件。
"""

from __future__ import annotations

import logging
from copy import copy
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

_FORMAT = "%(asctime)s %(levelname)-5s %(name)s | %(message)s"
_configured = False


class ConsoleFormatter(logging.Formatter):
    """Keep the terminal readable; full diagnostics go to the rotating file."""
    def format(self, record):
        short = copy(record)
        short.exc_info = None
        short.exc_text = None
        short.stack_info = None
        return super().format(short)


def setup(log_dir: Optional[Path] = None, *, level: int = logging.INFO) -> logging.Logger:
    global _configured
    root = logging.getLogger("groupreport")
    if _configured:
        return root
    root.setLevel(level)
    root.propagate = False

    formatter = logging.Formatter(_FORMAT, datefmt="%Y-%m-%d %H:%M:%S")
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(ConsoleFormatter("%(asctime)s %(levelname)s · %(message)s", datefmt="%H:%M:%S"))
    root.addHandler(stream)

    if log_dir is not None:
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            rotating = RotatingFileHandler(
                log_dir / "groupreport.log", maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
            )
            rotating.setFormatter(formatter)
            root.addHandler(rotating)
        except OSError:
            root.warning("日志文件写入失败，只输出到控制台")

    # Most application modules use logging.getLogger(__name__) (app.*).
    # Route those through the same handlers instead of silently dropping INFO.
    app_logger = logging.getLogger("app")
    app_logger.setLevel(level)
    app_logger.propagate = False
    for handler in root.handlers:
        app_logger.addHandler(handler)
    _configured = True
    return root


def get(name: str) -> logging.Logger:
    return logging.getLogger("groupreport." + name)
