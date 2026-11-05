# -*- coding: utf-8 -*-
"""日志：写到 data/logs/groupreport.log，同时打到控制台。

不依赖 logging.config 文件，避免打包后找不到配置文件。
"""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

_FORMAT = "%(asctime)s %(levelname)-5s %(name)s | %(message)s"
_configured = False


def setup(log_dir: Optional[Path] = None, *, level: int = logging.INFO) -> logging.Logger:
    global _configured
    root = logging.getLogger("groupreport")
    if _configured:
        return root
    root.setLevel(level)
    root.propagate = False

    formatter = logging.Formatter(_FORMAT, datefmt="%H:%M:%S")
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(formatter)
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

    _configured = True
    return root


def get(name: str) -> logging.Logger:
    return logging.getLogger("groupreport." + name)
