# -*- coding: utf-8 -*-
"""分析项的项级取舍（blocks）：规格表、归一化、套用、以及「默认值属于规格」。

三层取舍里的最上一层 —— 一个分析项要不要出现在报告里。这组用例盯六件事：

* 规格表**一项不多一项不少**：TOTAL 项全在，域分组覆盖每一项，key 不重复；
* 默认值：struct / cross / qa 三组「试验档」默认关，其余默认开；
* normalize_blocks 三种输入写法都认，认不出来的 key 丢，重复 key 以后来的为准；
* apply 只动 blocks.items / blocks.order，不新增顶层键、不碰 meta；
* 没有要改的东西时 apply 返回**入参本身**（同对象）；
* plan 里没记的项按规格默认走 —— 改默认值不影响用户表过态的选择。

全部合成数据，不读 exports/ 下的真实导出，也不跑真实分析。
"""

from __future__ import annotations

import pytest

from app.core.insights.registry import ITEMS
from app.render.blocks import (
    BLOCK_KEYS,
    BLOCK_SPECS,
    DEFAULT_OFF_DOMAINS,
    MAX_BLOCKS,
    SPEC_BY_KEY,
    apply,
    block_keys,
    block_keys_from,
    counts,
    default_on,
    describe,
    domains,
    normalize_blocks,
)
from app.render.plans import PLAN_VERSION, apply_plan, normalize_plan

#: 清单条目数 —— 从唯一真源读，新增一项时测试自动跟着走，不用改断言。
TOTAL = len(ITEMS)


# --------------------------------------------------------------- 规格表


def test_block_specs_cover_every_registered_insight_once() -> None:
    """TOTAL 项一项不多一项不少，且 key 不重复。"""

    assert len(BLOCK_SPECS) == TOTAL
    assert len(BLOCK_KEYS) == TOTAL
    assert len(set(BLOCK_KEYS)) == TOTAL
    assert set(SPEC_BY_KEY) == set(BLOCK_KEYS)


def test_every_block_belongs_to_a_known_domain() -> None:
    """域分组把 TOTAL 项全覆盖、不重不漏。"""

    assert sum(group["count"] for group in domains()) == TOTAL


def test_domain_names_are_chinese_and_unique() -> None:
    """域中文名非空、不重复 —— 取舍页拿它做分组标题。"""

    names = [group["name"] for group in domains()]
    assert all(name and name.strip() for name in names)
    assert len(set(names)) == len(names)


def test_trial_domains_default_off_and_the_rest_default_on() -> None:
    """试验档（struct / cross / qa）默认关，其余默认开。"""

    assert DEFAULT_OFF_DOMAINS == ("struct", "cross", "qa")
    for row in BLOCK_SPECS:
        expected = row["domain"] not in DEFAULT_OFF_DOMAINS
        assert row["defaultOn"] is expected, row["key"]
        assert default_on(row["key"]) is expected, row["key"]


def test_default_on_is_lenient_for_unknown_keys() -> None:
    """认不出来的 key 默认开 —— 宁可多给，不要静默丢。"""

    assert default_on("no.such.item") is True
    assert default_on("") is True


def test_describe_carries_the_whole_spec_table() -> None:
    """GET /api/blocks 的响应体：前端只靠这一份渲染，不硬编码任何分析项。"""

    payload = describe()
    assert payload["version"] == 1
    assert len(payload["items"]) == TOTAL
    assert set(payload["domains"][0]) >= {"key", "name", "defaultOn", "count"}
    for row in payload["items"]:
        assert set(row) >= {
            "key", "domain", "domainName", "name", "prim",
            "desc", "tier", "order", "scope", "attach", "layer", "cost", "defaultOn",
        }
    assert sum(group["count"] for group in payload["domains"]) == TOTAL


def test_block_keys_returns_a_copy() -> None:
    """block_keys() 返回副本 —— 调用方改了不该影响注册表顺序。"""

    first = block_keys()
    first.reverse()
    assert block_keys() == list(BLOCK_KEYS)


# --------------------------------------------------------------- 归一化


def test_normalize_accepts_list_of_entries() -> None:
    """最标准的写法：key / on 的列表。"""

    out = normalize_blocks(
        [{"key": "time.rhythm", "on": False}, {"key": "msg.latency", "on": True}]
    )
    assert out == [{"key": "time.rhythm", "on": False}, {"key": "msg.latency", "on": True}]


def test_normalize_accepts_mapping_of_bool() -> None:
    """{"time.rhythm": false} 这种最省事的写法。"""

    out = normalize_blocks({"time.rhythm": False, "msg.latency": True})
    assert {entry["key"] for entry in out} == {"time.rhythm", "msg.latency"}
    assert dict((entry["key"], entry["on"]) for entry in out)["time.rhythm"] is False


def test_normalize_accepts_blocks_envelope() -> None:
    """{"blocks": [...]} 与 {"blocks": {...}} 两种信封都认。"""

    listed = normalize_blocks({"blocks": [{"key": "time.rhythm", "on": False}]})
    assert listed == [{"key": "time.rhythm", "on": False}]
    mapped = normalize_blocks({"blocks": {"time.rhythm": False}})
    assert mapped == [{"key": "time.rhythm", "on": False}]


def test_normalize_drops_unknown_keys() -> None:
    """认不出来的 key 丢 —— 上一轮有的项这一轮没了，不该被 plan 重新发明。"""

    out = normalize_blocks([{"key": "no.such.item", "on": False}, {"key": "msg.latency"}])
    assert [entry["key"] for entry in out] == ["msg.latency"]


def test_normalize_ignores_junk_entries() -> None:
    """非 dict 项、空 key、超长 key、None 一律跳过，不抛异常。"""

    assert normalize_blocks(None) == []
    assert normalize_blocks("nope") == []
    assert normalize_blocks([1, "x", None, {}]) == []
    assert normalize_blocks([{"key": "   ", "on": False}]) == []
    assert normalize_blocks([{"key": "k" * 200, "on": False}]) == []


def test_normalize_keeps_last_value_for_duplicate_keys() -> None:
    """同一个 key 出现两次，以后来的为准，且只留一行。"""

    out = normalize_blocks(
        [{"key": "msg.latency", "on": True}, {"key": "msg.latency", "on": False}]
    )
    assert out == [{"key": "msg.latency", "on": False}]


def test_normalize_falls_back_to_default_when_on_is_missing() -> None:
    """on 缺省时按规格默认 —— 不是一律 True。"""

    out = normalize_blocks([{"key": "qa.seqGap"}, {"key": "msg.latency"}])
    values = dict((entry["key"], entry["on"]) for entry in out)
    assert values["qa.seqGap"] is False
    assert values["msg.latency"] is True


def test_normalize_caps_the_number_of_entries() -> None:
    """最多记 MAX_BLOCKS 条 —— 防一份手改坏的 plan 撑爆内存。"""

    payload = [{"key": key, "on": True} for key in BLOCK_KEYS]
    assert len(payload) == TOTAL
    assert len(normalize_blocks(payload)) == TOTAL
    assert MAX_BLOCKS >= TOTAL


# --------------------------------------------------------------- block_keys_from


def test_block_keys_from_reads_the_report_order() -> None:
    """取报告自己记的 order，不是注册表顺序。"""

    report = {"blocks": {"order": ["msg.latency", "time.rhythm"], "items": {}}}
    assert block_keys_from(report) == ["msg.latency", "time.rhythm"]


def test_block_keys_from_falls_back_to_items_and_tolerates_junk() -> None:
    """没有 order 就按 items 的键；两者都没有、或根本不是 dict，返回空表。"""

    assert block_keys_from({"blocks": {"items": {"a": 1, "b": 2}}}) == ["a", "b"]
    assert block_keys_from({"blocks": {}}) == []
    assert block_keys_from({}) == []
    assert block_keys_from({"blocks": []}) == []


# --------------------------------------------------------------- 套用


def _report(keys: list) -> dict:
    """一份最小报告：顶层必需键 + blocks 载荷。"""

    return {
        "version": 1,
        "meta": {"total": 10, "top_n": 10},
        "senders": [],
        "topWords": [],
        "emoji": {},
        "blocks": {
            "version": 1,
            "order": list(keys),
            "items": dict((key, {"prim": "rank", "payload": {}}) for key in keys),
            "errors": {},
        },
    }


def test_apply_drops_switched_off_items() -> None:
    """关掉的项从 items 与 order 里一起消失。"""

    #: qa.seqGap 属试验档、默认关，所以即使 plan 没提它也会被丢掉。
    report = _report(["time.rhythm", "msg.latency", "qa.seqGap"])
    plan = {"blocks": [{"key": "msg.latency", "on": False}]}
    out = apply(report, plan)
    assert list(out["blocks"]["items"]) == ["time.rhythm"]
    assert out["blocks"]["order"] == ["time.rhythm"]


def test_apply_keeps_trial_domains_off_without_a_plan() -> None:
    """没有 plan 时按规格默认走：试验档那几项被关掉，其余留着。"""

    report = _report(["time.rhythm", "qa.seqGap", "struct.zipf"])
    out = apply(report, None)
    assert list(out["blocks"]["items"]) == ["time.rhythm"]


def test_apply_respects_an_explicit_on_for_a_trial_domain() -> None:
    """试验档默认关，但用户显式打开就留着 —— 默认值可以被 plan 覆盖。"""

    report = _report(["qa.seqGap", "msg.latency"])
    plan = {"blocks": [{"key": "qa.seqGap", "on": True}]}
    out = apply(report, plan)
    assert set(out["blocks"]["items"]) == {"qa.seqGap", "msg.latency"}


def test_apply_returns_the_same_object_when_nothing_changes() -> None:
    """没有要改的东西就返回入参本身 —— 调用方与测试都靠 is 判断动没动。"""

    report = _report(["msg.latency", "time.rhythm"])
    assert apply(report, None) is report
    assert apply(report, {"blocks": []}) is report
    assert apply(report, {"blocks": [{"key": "msg.latency", "on": True}]}) is report


def test_apply_does_not_mutate_the_input() -> None:
    """纯函数：入参的 items / order 一个不少。"""

    report = _report(["time.rhythm", "msg.latency"])
    before_order = list(report["blocks"]["order"])
    before_items = set(report["blocks"]["items"])
    apply(report, {"blocks": [{"key": "msg.latency", "on": False}]})
    assert report["blocks"]["order"] == before_order
    assert set(report["blocks"]["items"]) == before_items


def test_apply_never_adds_top_level_keys() -> None:
    """顶层键一个不多一个不少 —— 8 键是钉死在测试里的契约。"""

    report = _report(["time.rhythm", "msg.latency"])
    out = apply(report, {"blocks": [{"key": "msg.latency", "on": False}]})
    assert set(out) == set(report)
    assert out["meta"] is report["meta"]


def test_apply_tolerates_a_report_without_blocks() -> None:
    """没有 blocks 载荷的报告原样返回，不抛。"""

    report = {"version": 1}
    assert apply(report, {"blocks": [{"key": "msg.latency", "on": False}]}) is report
    assert apply(report, None) is report


def test_apply_tolerates_a_malformed_blocks_payload() -> None:
    """items / order 形状不对就原样返回，不抛。"""

    for bad in ({"items": [], "order": []}, {"items": {}, "order": "x"}, {"order": ["a"]}):
        report = {"version": 1, "blocks": bad}
        assert apply(report, {"blocks": [{"key": "msg.latency", "on": False}]}) is report


def test_apply_ignores_unknown_keys_in_the_plan() -> None:
    """plan 里的陌生 key 一律忽略 —— 不因为它在 plan 里就多产出一项。"""

    report = _report(["msg.latency"])
    plan = {"blocks": [{"key": "no.such.item", "on": False}]}
    assert apply(report, plan) is report


# --------------------------------------------------------------- 与 plans 合体


def test_plan_without_overrides_is_only_a_version() -> None:
    """没有任何取舍时 plan 只有一个 version —— 连 blocks 键都不写。

    写成 {"version":2,"blocks":[]} 也能跑，但「空」有两种写法就会让前端与
    后端各记一套，判「用户改过没有」时会得出不同答案。
    """

    plan = normalize_plan({"blocks": []}, [], [])
    assert set(plan) == {"version"}
    assert plan["version"] == PLAN_VERSION


def test_normalize_plan_drops_blocks_missing_from_the_candidate() -> None:
    """候选包里没有的项不该被 plan 重新发明出来。"""

    plan = normalize_plan(
        {"blocks": [{"key": "msg.latency", "on": False}, {"key": "time.rhythm", "on": False}]},
        [],
        ["msg.latency"],
    )
    assert [entry["key"] for entry in plan["blocks"]] == ["msg.latency"]


def test_normalize_plan_keeps_blocks_when_keys_are_unknown() -> None:
    """读不到候选包（block_keys 为空）时退化成只做形状裁剪，不丢项。"""

    plan = normalize_plan({"blocks": [{"key": "msg.latency", "on": False}]}, [], [])
    assert plan["blocks"] == [{"key": "msg.latency", "on": False}]


def test_apply_plan_runs_item_level_and_row_level() -> None:
    """项级（on=false）与行级（drop）在同一次 apply 里各自只动自己那块。"""

    report = _report(["time.rhythm", "msg.latency"])
    report["blocks"]["items"]["time.rhythm"]["payload"] = {
        "prim": "rank",
        "rows": [
            {"key": "10001", "name": "甲", "value": 3.0, "display": "3条", "rank": 1},
            {"key": "10002", "name": "乙", "value": 1.0, "display": "1条", "rank": 2},
        ],
        "unit": "条",
    }
    plan = {
        "version": 2,
        "blocks": [
            {"key": "msg.latency", "on": False},
            {"key": "time.rhythm", "drop": ["10002"]},
        ],
    }
    out = apply_plan(report, plan)
    assert list(out["blocks"]["items"]) == ["time.rhythm"]
    assert [row["key"] for row in out["blocks"]["items"]["time.rhythm"]["payload"]["rows"]] == ["10001"]
    assert set(out) == set(report)


def test_apply_plan_returns_the_same_object_when_plan_is_empty() -> None:
    """空 plan 原样返回入参 —— 等价 v2 全量。"""

    report = _report(["msg.latency"])
    assert apply_plan(report, None) is report
    assert apply_plan(report, {}) is report


# --------------------------------------------------------------- counts


def test_counts_reports_the_number_of_items() -> None:
    """导出摘要与冒烟用：读一份报告里 blocks 的条数。"""

    assert counts(_report(["a", "b"])) == {"blocks": 2}
    assert counts({}) == {"blocks": 0}
    assert counts({"blocks": {"items": []}}) == {"blocks": 0}


@pytest.mark.parametrize("domain", ["struct", "cross", "qa"])
def test_trial_domain_has_no_default_on_item(domain: str) -> None:
    """试验档的每一项都默认关 —— 一组里不该混进默认开的项。"""

    rows = [row for row in BLOCK_SPECS if row["domain"] == domain]
    assert rows
    assert not any(row["defaultOn"] for row in rows)
