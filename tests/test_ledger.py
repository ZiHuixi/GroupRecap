# -*- coding: utf-8 -*-
"""个人页台账（ledger）：分析期「人 -> 值」全量出口。

这组用例盯四件事：

* 清单里 **165 项**标了 `scope="person"`，与 `PERSON_IDS` 一一对应、顺序 = 清单顺序；
* `sort` 是闭集，且非默认 `desc` 的恰好是那 11 项（升序 / 绝对值降 / 不排名）；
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
    "person.twin": "asc",
    "social.isolated": "asc",
    "time.weekend": "absdesc",
    "play.mbti": "none",
    "time.rhythm": "none",
    "word.punctPersona": "none",
    "word.habit": "none",
    "person.avatar": "none",
}




def _three_messages():
    """三个人各一条文本消息 —— build_insights 端到端用例的输入。"""

    messages = [
        msg(msg_id="m1", seq=1, ts=TS_2026_10_27_0600Z, sender=user("10001", "甲"), elements=[text_element("早")]),
        msg(msg_id="m2", seq=2, ts=TS_2026_10_27_0600Z, sender=user("10002", "乙"), elements=[text_element("中")]),
        msg(msg_id="m3", seq=3, ts=TS_2026_10_27_0600Z, sender=user("10003", "丙"), elements=[text_element("晚")]),
    ]
    return build(messages)

# --------------------------------------------------------- rank_rows 自动收


def test_rank_rows_把整张表交给台账() -> None:
    """榜单只留前 top 名，台账要每一个人 ——「没发过 = 0」不是缺失。"""

    ctx = _ctx_three()
    ctx.current_item = "msg.count"
    rows = insights_base.rank_rows(ctx, {"10001": 5, "10002": 3, "10003": 0}, unit="条", top=1)
    assert len(rows) == 1
    entry = ctx.build_ledger()["msg.count"]
    assert entry["v"] == {"10001": 5, "10002": 3, "10003": 0}
    assert "n" not in entry


def test_rank_rows_补齐_scored_里没有的人() -> None:
    """传进来的 scored 漏了人也照样补 0 —— 台账的名单是 ctx 全员。"""

    ctx = _ctx_three()
    ctx.current_item = "msg.count"
    insights_base.rank_rows(ctx, {"10001": 5})
    assert ctx.build_ledger()["msg.count"]["v"] == {"10001": 5, "10002": 0.0, "10003": 0.0}


def test_rank_rows_的_fmt_进了_d_列() -> None:
    """榜单与人页用同一份格式化函数，d 列只在和默认拼法不同时存。"""

    ctx = _ctx_three()
    ctx.current_item = "time.night"
    insights_base.rank_rows(ctx, {"10001": 0.5, "10002": 0.25, "10003": 0.0}, unit="", fmt=insights_base.pct)
    entry = ctx.build_ledger()["time.night"]
    assert entry["d"]["10001"] == "50.0%"
    assert entry["d"]["10003"] == "0.0%"


def test_群级项不写台账() -> None:
    """current_item 不是个人向时 rank_rows 的 offer 必须是空操作。"""

    ctx = _ctx_three()
    insights_base.rank_rows(ctx, {"10001": 5})
    assert ctx.build_ledger() == {}


def test_真跑一遍个人项_台账里有全部人() -> None:
    """端到端：真跑 msg.count，台账必须覆盖全部三个人、且与榜单前名对得上。"""

    kept, identity = _three_messages()
    result = insights_base.build_insights(kept, identity, only=["msg.count"])
    assert result.order == ["msg.count"]
    entry = result.ledger["msg.count"]
    assert set(entry["v"]) == {"10001", "10002", "10003"}
    rows = result.blocks["msg.count"]["payload"]["rows"]
    for row in rows:
        assert entry["v"][row["key"]] == row["value"]


def test_跑群级项时台账是空的() -> None:
    """群级项照样出榜，但一格也不该进台账。"""

    kept, identity = _three_messages()
    result = insights_base.build_insights(kept, identity, only=["group.profile"])
    assert result.ledger == {}


def test_跑一遍全部个人项_一百六十五项一项不少() -> None:
    """C1「一格不空」的台账侧保证：个人项一个都不许在台账里缺席。

    这个数据集小到大多数项都算不出东西（有的直接 return None），
    所以它真正测的是兜底：算不出的项也要有全员格子，只是值为 0 或 null。
    """

    kept, identity = _three_messages()
    result = insights_base.build_insights(kept, identity)
    assert set(result.ledger) == set(PERSON_IDS)
    people = {"10001", "10002", "10003"}
    for item_id, entry in result.ledger.items():
        assert set(entry["v"]) == people, item_id
        assert "minN" in entry, item_id


def test_台账里每个格子都有值_要么数字要么_null() -> None:
    """v 是唯一必填列：不能缺键，也不许出现 undefined 之外的第三种状态。"""

    kept, identity = _three_messages()
    result = insights_base.build_insights(kept, identity)
    for item_id, entry in result.ledger.items():
        for key, value in entry["v"].items():
            assert value is None or isinstance(value, (int, float)), (item_id, key)
            assert not isinstance(value, bool), (item_id, key)


def test_门槛项在样本不足时全写成_null() -> None:
    """三个人各一条消息，远不够 sample_min —— 相对量项必须如实写「数据不足」。"""

    kept, identity = _three_messages()
    result = insights_base.build_insights(kept, identity)
    for item_id in ("msg.short", "time.night", "social.cited", "rel.pet"):
        entry = result.ledger[item_id]
        assert entry["minN"] > 0, item_id
        assert all(value is None for value in entry["v"].values()), item_id
        assert set(entry["n"]) == set(entry["v"]), item_id


def test_绝对量项不设门槛_没发过就是零() -> None:
    """用户原话：「没有发过就是没有数据就是 0，然后所有 0 都是倒数第一名」。"""

    kept, identity = _three_messages()
    result = insights_base.build_insights(kept, identity)
    entry = result.ledger["msg.count"]
    assert entry["minN"] == 0
    assert all(isinstance(value, (int, float)) for value in entry["v"].values())


def test_不参与排名的项_value_恒为空() -> None:
    """MBTI / 口头禅 / 标点人格这类是类别不是量，v 留空、内容进 d 与 x。"""

    kept, identity = _three_messages()
    result = insights_base.build_insights(kept, identity)
    for item_id in ("play.mbti", "time.rhythm", "word.habit", "word.punctPersona"):
        assert all(value is None for value in result.ledger[item_id]["v"].values()), item_id


# --------------------------------------------------------------- 清单标记


def test_个人项正好一百六十五项() -> None:
    """期 1 的投影面 —— 少一项就有一类数据进不了个人页。"""

    assert len(PERSON_IDS) == 165
    assert len(set(PERSON_IDS)) == 165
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


# ------------------------------------------------- 流水线：台账的搬运与复用


def _pipeline_run(tmp_path, name, *, cache=None, report_id="ledger-rid", **option_kwargs):
    """在独立子目录里跑一次完整流水线。"""

    from app.pipeline import AnalyzeOptions, run_analysis
    from tests._helpers import leaderboard_fixture, write_export

    folder = tmp_path / name
    folder.mkdir(parents=True, exist_ok=True)
    export = write_export(folder, leaderboard_fixture(), name="测试群")
    return run_analysis(
        str(export),
        options=AnalyzeOptions(**option_kwargs),
        report_id=report_id,
        output_path=str(folder / "report.json"),
        cache=cache,
    )


def test_流水线把台账带回来_一百六十五项一项不少(tmp_path) -> None:
    """分析完必须拿到台账 —— 报告里只有榜单前 N 名，个人页要的是全量表。"""

    result = _pipeline_run(tmp_path, "ledger")

    assert set(result.ledger) == set(PERSON_IDS)
    for item_id, entry in result.ledger.items():
        assert set(entry) >= {"v", "minN"}
        assert isinstance(entry["v"], dict)


def test_台账里每个人都有一格(tmp_path) -> None:
    """一格不空：数据再少的人也要在每一项里占一个位置。"""

    result = _pipeline_run(tmp_path, "cells")

    people = {row["key"] for row in result.report["senders"]}
    for item_id, entry in result.ledger.items():
        assert set(entry["v"]) == people, item_id


def test_台账在只重跑_render_时原样搬回来(tmp_path) -> None:
    """改一个只影响渲染的参数，台账必须与上一轮**逐字段相同**。

    这条钉的是流水线里 ledger 与 blocks 同生命周期：整层复用分支忘了搬的话，
    「只改群名再跑一次」就会把 165 项个人数据悄无声息地丢成空表。
    """

    from app.core import params as params_module
    from app.pipeline import AnalyzeOptions, RunCache

    cache = RunCache()
    first = _pipeline_run(tmp_path, "reuse", cache=cache)
    assert first.layers == list(params_module.LAYER_KEYS)

    bumped = params_module.apply(AnalyzeOptions(), {"analyze.top_n": 5})
    cache.prepare(params_module.layers_for(["analyze.top_n"]))
    second = _pipeline_run(tmp_path, "reuse", cache=cache)

    assert second.layers == ["render"]
    assert second.ledger == first.ledger


def test_台账在只重算梗参数时与全新跑一致(tmp_path) -> None:
    """项级复用：没变的数据源那些项直接从上一轮台账搬，结果必须与全新跑相同。"""

    from app.core import params as params_module
    from app.pipeline import AnalyzeOptions, RunCache

    cache = RunCache()
    first = _pipeline_run(tmp_path, "meme", cache=cache)

    bumped = params_module.apply(AnalyzeOptions(), {"analyze.meme_min_len": 6})
    cache.prepare(params_module.layers_for(["analyze.meme_min_len"]))
    cached = _pipeline_run(tmp_path, "meme", cache=cache)
    fresh = _pipeline_run(tmp_path, "meme_fresh", **{"meme_min_len": 6})

    assert cached.layers == ["memes2", "render"]
    assert cached.ledger == fresh.ledger


def test_台账落盘与读盘(tmp_path) -> None:
    """台账单独落 ledger.json（不进报告 JSON），读回来与内存里逐字段相同。"""

    from app.render import ledger as ledger_module

    result = _pipeline_run(tmp_path, "disk")
    written = ledger_module.write_ledger(tmp_path, result.report_id, result.ledger)

    assert written.name == "ledger.json"
    assert ledger_module.read_ledger(tmp_path, result.report_id) == result.ledger


def test_没有台账文件时读回_none(tmp_path) -> None:
    """None = 这份报告没算过台账（v3 老报告）；{} = 算过但一项都没有。"""

    from app.render import ledger as ledger_module

    assert ledger_module.read_ledger(tmp_path, "no-such-report") is None

def test_作息向量落盘与读盘(tmp_path) -> None:
    """向量单独落 shape.json：它不能进台账（台账一格必须是可排序标量）。"""

    from app.render import ledger as ledger_module

    result = _pipeline_run(tmp_path, "shape")
    shape = result.shape
    written = ledger_module.write_shape(tmp_path, result.report_id, shape)

    assert written.name == "shape.json"
    assert ledger_module.read_shape(tmp_path, result.report_id) == shape
    #: 台账里绝不该出现向量：键仍是分析项 id，值仍是标量格
    assert set(result.ledger) == set(PERSON_IDS)
    for entry in result.ledger.values():
        assert isinstance(entry.get("v"), dict)
        for value in entry["v"].values():
            assert value is None or isinstance(value, (int, float))


def test_没有向量文件时读回_none(tmp_path) -> None:
    """None = 这份报告没有向量（个人页少一张热力图，其余照常）。"""

    from app.render import ledger as ledger_module

    assert ledger_module.read_shape(tmp_path, "no-such-report") is None
