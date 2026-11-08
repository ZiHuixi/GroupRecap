# -*- coding: utf-8 -*-
"""个人页台账（ledger）：分析期「人 -> 值」全量出口。

这组用例盯四件事：

* 清单里 **76 项**标了 `scope="person"`，与 `PERSON_IDS` 一一对应、顺序 = 清单顺序；
* `sort` 是闭集，且非默认 `desc` 的恰好是那 10 项（升序 / 绝对值降 / 不排名）；
* `register_item` 的 scope 从声明表取，运行期 spec 与清单一致；
* 台账通道 `ctx.offer` / `build_ledger` 的补格、置空、覆盖语义。

全部合成数据，不跑真实分析。
"""

from __future__ import annotations

from typing import Any, Dict, List

import pytest

from app.core.insights import base as insights_base
from app.core.insights.registry import (
    ITEMS,
    PERSON_IDS,
    SORTS,
    ItemDecl,
    check as registry_check,
)
from tests._helpers import TS_2026_10_27_0600Z, build, msg, text_element, user


#: 不是默认 `desc` 的项 —— 改这张表就要在计划里改，别偷偷漂。
NOT_DESC: Dict[str, str] = {
    "msg.latency": "asc",
    "msg.typing": "asc",
    "person.air": "asc",
    "social.isolated": "asc",
    "rel.cold": "asc",
    "time.weekend": "absdesc",
    "play.mbti": "none",
    "time.rhythm": "none",
    "word.punctPersona": "none",
    "word.habit": "none",
    "person.avatar": "none",
}


# --------------------------------------------------------------- 清单标记


def test_个人项正好七十六项() -> None:
    """期 1 的投影面 —— 少一项就有一类数据进不了个人页。"""

    assert len(PERSON_IDS) == 76
    assert len(set(PERSON_IDS)) == 76
    assert tuple(sorted(PERSON_IDS, key=lambda item_id: _order(item_id))) == PERSON_IDS


def test_个人项与清单的_scope_一一对应() -> None:
    """`PERSON_IDS` 不是手抄的第二真源，就是清单里 scope 的那一批。"""

    declared = tuple(item.id for item in ITEMS if item.scope == "person")
    assert declared == PERSON_IDS


def _order(item_id: str) -> int:
    return {item.id: item.order for item in ITEMS}[item_id]


def test_sort_是闭集且非默认项正好十一个() -> None:
    """排序口径必须显式声明；多一个少一个都说明有人改了名次语义。"""

    assert SORTS == ("desc", "asc", "absdesc", "none")
    for item in ITEMS:
        assert item.sort in SORTS, item.id
    actual = {item.id: item.sort for item in ITEMS if item.sort != "desc"}
    assert actual == NOT_DESC


def test_清单自检没有新增问题() -> None:
    """`check()` 的 sort / scope 校验也一起走。"""

    problems = [line for line in registry_check() if "sort" in line or "scope" in line]
    assert problems == []


def test_运行期_scope_跟着声明表走() -> None:
    """`register_item` 不写 scope 时取 `ItemDecl.scope` —— 两处真源会漂。"""

    for item_id in PERSON_IDS:
        spec, _fn = insights_base.REGISTRY[item_id]
        assert spec.scope == "person", item_id
    for item_id in ("msg.particle", "word.cloud", "group.profile"):
        spec, _fn = insights_base.REGISTRY[item_id]
        assert spec.scope == "group", item_id


# --------------------------------------------------------------- 台账通道


def _ctx_three():
    """三个人的最小 ctx —— per / keys_of / count_of 都有值，够台账用。"""

    base = TS_2026_10_27_0600Z
    messages = [
        msg(msg_id="a1", seq=1, ts=base, sender=user("10001", "甲"), elements=[text_element("一")]),
        msg(msg_id="b1", seq=2, ts=base + 1000, sender=user("10002", "乙"), elements=[text_element("二")]),
        msg(msg_id="c1", seq=3, ts=base + 2000, sender=user("10003", "丙"), elements=[text_element("三")]),
    ]
    kept, identity = build(messages)
    return insights_base.InsightContext(kept, identity)


def test_offer_给缺席者补零() -> None:
    """台账的第一条不变量：一格不空。没上榜的人也要有格子。"""

    ctx = _ctx_three()
    ctx.current_item = "msg.count"
    ctx.offer({"10001": 5}, unit="条")
    entry = ctx.build_ledger()["msg.count"]
    assert entry["v"] == {"10001": 5, "10002": 0.0, "10003": 0.0}
    assert "n" not in entry


def test_offer_按最小样本量置空() -> None:
    """相对量项：n < min_n 的人不给值，但格子留着、n 照样记。"""

    ctx = _ctx_three()
    ctx.current_item = "msg.short"
    ctx.offer({"10001": 0.5}, min_n=10, n_of=lambda key: 3)
    entry = ctx.build_ledger()["msg.short"]
    assert entry["v"] == {"10001": None, "10002": None, "10003": None}
    assert entry["n"] == {"10001": 3, "10002": 3, "10003": 3}


def test_offer_过门槛的人保留原值() -> None:
    ctx = _ctx_three()
    ctx.current_item = "msg.short"
    ctx.offer({"10001": 0.5}, min_n=2, n_of=lambda key: 3 if key == "10001" else 1)
    entry = ctx.build_ledger()["msg.short"]
    assert entry["v"]["10001"] == 0.5
    assert entry["v"]["10002"] is None
    assert entry["n"]["10001"] == 3


def test_offer_同名项后写覆盖() -> None:
    """一项最多一个出口；第二遍调用是**整项**替换，不是合并。"""

    ctx = _ctx_three()
    ctx.current_item = "msg.count"
    ctx.offer({"10001": 1})
    ctx.offer({"10002": 2})
    entry = ctx.build_ledger()["msg.count"]
    assert entry["v"] == {"10001": 0.0, "10002": 2, "10003": 0.0}


def test_offer_只写_roster_里的人() -> None:
    """筛人的项（空气人 / 孤立者）可以收窄名单，格子仍由 offer 自己补。"""

    ctx = _ctx_three()
    ctx.current_item = "person.air"
    ctx.offer({"10001": 1, "10002": 2}, roster=["10001"])
    assert ctx.build_ledger()["person.air"]["v"] == {"10001": 1}


def test_offer_的_d_只存与默认格式不同的格() -> None:
    """差量列 d：默认格式能拼出来的就不存，省体积。"""

    ctx = _ctx_three()
    ctx.current_item = "msg.short"
    ctx.offer({"10001": 0.5, "10002": 0.25}, unit="", fmt=lambda value: "%.1f%%" % (value * 100.0))
    entry = ctx.build_ledger()["msg.short"]
    assert entry["d"] == {"10001": "50.0%", "10002": "25.0%", "10003": "0.0%"}

    ctx.current_item = "msg.count"
    ctx.offer({"10001": 5, "10002": 3, "10003": 2}, unit="条", fmt=lambda value: "%s条" % value)
    assert "d" not in ctx.build_ledger()["msg.count"]


def test_offer_的_x_收集附加字段() -> None:
    """一格装不下的东西（最长连发 / 最爱那张 / 名字表）走稀疏 x。"""

    ctx = _ctx_three()
    ctx.current_item = "msg.flood"
    ctx.offer({"10001": 2}, extra_of=lambda key: {"longest": 3} if key == "10001" else {})
    assert ctx.build_ledger()["msg.flood"]["x"] == {"10001": {"longest": 3}}


def test_未指定_current_item_时_offer_是空操作() -> None:
    """非个人项的 rank_rows 也会走 offer，不能污染台账。"""

    ctx = _ctx_three()
    ctx.offer({"10001": 1})
    assert ctx.build_ledger() == {}


def test_build_ledger_按清单顺序返回() -> None:
    """键序必须稳定，否则落盘后的 json 每次都不一样。"""

    ctx = _ctx_three()
    ctx.current_item = "msg.count"
    ctx.offer({"10001": 1})
    ctx.current_item = "time.night"
    ctx.offer({"10001": 0.2})
    assert list(ctx.build_ledger()) == ["time.night", "msg.count"]
