# -*- coding: utf-8 -*-
"""期 2 投影：time 域六项。

每一项都断言**具体的人拿到具体的值**，而不是「有值且不是 null」—— 兜底逻辑会给
未投影的项写全 0.0，那种断言在假完成时照样能绿（正是用户警告过的「最表浅部分」）。
这里每个人在不同维度上各有第一，值写错或者说所有人都算成同一个值都会立刻失败。
"""

from __future__ import annotations

from typing import Any, Dict

import pytest

from app.core.insights import build_insights
from tests._helpers import build, ledger_fixture


@pytest.fixture(scope="module")
def base() -> Dict[str, Any]:
    kept, identity = build(ledger_fixture())
    return {"kept": kept, "identity": identity}


def run(base: Dict[str, Any], item_id: str) -> Dict[str, Any]:
    result = build_insights(base["kept"], base["identity"], only=[item_id])
    assert item_id in result.ledger, item_id
    return result.ledger[item_id]


# ------------------------------------------------------------------ 绝对量


def test_黄金十五分钟取他自己最密集的一刻钟(base: Dict[str, Any]) -> None:
    """个人版不是「群最密集的那一段」，是「他自己最密集的那一段」。"""

    entry = run(base, "time.golden")
    assert entry["minN"] == 0
    # 话痨在 14:00–14:09 连发 10 条 —— 他自己的窗口。
    assert entry["v"]["10003"] == 10
    # 夜猫每个夜晚只连发 4 条，窗口就是 4；他的 14 条分散在 3 个夜晚。
    assert entry["v"]["10001"] == 4
    # 早起每天 3 条，窗口 3。
    assert entry["v"]["10002"] == 3
    assert "%s" % entry["d"]["10001"] == "10-25 00:30 – 00:33"
    assert entry["x"]["10003"]["start"] == entry["x"]["10004"]["start"]


def test_小时分布取他自己最吵的那一个小时(base: Dict[str, Any]) -> None:
    """群级是「全群 24 桶」，个人版是「他在同样的 24 桶上自己的峰」。"""

    entry = run(base, "time.hour")
    assert entry["v"]["10001"] == 12
    assert entry["x"]["10001"]["hour"] == 0
    assert entry["x"]["10001"]["total"] == 14
    assert entry["v"]["10002"] == 12
    assert entry["x"]["10002"]["hour"] == 7
    # 话痨 10 条在 10 月的 14 点、10 条在 11 月的 20 点 —— 并列时取早的那个小时。
    assert entry["x"]["10003"]["hour"] == 14
    assert entry["v"]["10003"] == 10
    assert entry["d"]["10003"].startswith("14 "), entry["d"]["10003"]


def test_星期分布取他自己最吵的那一天(base: Dict[str, Any]) -> None:
    """夜猫的三个夜晚落在周日/周一/周二，加上周二白天的两条 → 周二最多。"""

    entry = run(base, "time.weekday")
    assert entry["x"]["10001"]["weekday"] == 1
    assert entry["v"]["10001"] == 6
    assert entry["x"]["10002"]["weekday"] == 0
    assert entry["v"]["10002"] == 3
    assert entry["x"]["10004"]["total"] == 12


def test_月份分布取他自己最吵的那一个月(base: Dict[str, Any]) -> None:
    """跨月的人（话痨）按他自己两个月里的条数取峰；不跨月的人峰就是全部条数。"""

    entry = run(base, "time.month")
    assert entry["x"]["10003"]["month"] == 10
    assert entry["v"]["10003"] == 10
    assert entry["x"]["10003"]["total"] == 20
    assert entry["x"]["10002"]["month"] == 10
    assert entry["v"]["10002"] == 12


# -------------------------------------------------------------------- 门槛


def test_熬夜代价按他自己的熬夜日算_样本不够写_null(base: Dict[str, Any]) -> None:
    """夜猫有 3 个熬夜日（够 NIGHT_MIN_DAYS=3）；别人没有熬夜日，必须写 null。

    这一条同时钉住两件事：① 门槛项的 n 与 v 的 null 严格对应（spec §3.2 不变量②）；
    ② 被门槛挡掉的人不该还挂着一句「熬夜后 0.0 条」的假结论。
    """

    entry = run(base, "time.allNight")
    assert entry["minN"] == 3
    assert entry["n"]["10001"] == 3
    assert entry["v"]["10001"] == pytest.approx(0.25)
    for key in ("10002", "10003", "10004", "10005", "10006"):
        assert entry["v"][key] is None, key
        assert entry["n"][key] == 0, key
        assert key not in entry.get("d", {}), key
        assert key not in entry.get("x", {}), key
    assert set(entry["n"]) == set(entry["v"])


def test_作息漂移按他自己相邻月算(base: Dict[str, Any]) -> None:
    """话痨跨 10/11 月且两个月作息不同（14 点 vs 20 点）→ JS 散度吃到 1.0。"""

    entry = run(base, "time.drift")
    assert entry["minN"] == 2
    assert entry["n"]["10003"] == 2
    assert entry["v"]["10003"] == pytest.approx(1.0)
    assert entry["x"]["10003"]["months"] == 2
    # 只有一个 10 月的人没有「相邻月」可比，如实写 null。
    assert entry["v"]["10002"] is None
    assert entry["n"]["10002"] == 0


def test_六项在极稀疏数据上也一格不空() -> None:
    """三条消息的极端数据集：值可以是 0 或 null，但**每个人每项都必须有格**。"""

    from tests.test_ledger import _three_messages

    kept, identity = _three_messages()
    result = build_insights(kept, identity)
    people = {"10001", "10002", "10003"}
    for item_id in ("time.golden", "time.hour", "time.weekday", "time.month", "time.allNight", "time.drift"):
        entry = result.ledger[item_id]
        assert set(entry["v"]) == people, item_id
