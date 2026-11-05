# -*- coding: utf-8 -*-
"""pytest 全局夹具。

约定：
* 所有夹具**只产合成数据**，绝不读 exports/ 下的真实导出；
* 需要真数据的用例一律打 `@pytest.mark.real`，并用 GROUPREPORT_REAL_EXPORT 跳过。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, List

import pytest

TESTS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TESTS_DIR.parent
for entry in (str(PROJECT_ROOT), str(TESTS_DIR)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from tests._helpers import (  # noqa: E402  (必须在 sys.path 注入之后)
    build,
    leaderboard_fixture,
    msg,
    text_element,
    user,
    write_export,
)


@pytest.fixture()
def export_path(tmp_path: Path) -> Path:
    """一份 9 条消息的最小 QCE 导出文件。"""

    return write_export(tmp_path, leaderboard_fixture())


@pytest.fixture()
def built():
    """(归一化消息, 身份索引)，来自 14 榜夹具。"""

    return build(leaderboard_fixture())


@pytest.fixture()
def sample_messages() -> List[Dict[str, object]]:
    return leaderboard_fixture()
