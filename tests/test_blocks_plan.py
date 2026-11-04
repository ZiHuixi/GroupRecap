# -*- coding: utf-8 -*-
"""blocks 的三层覆写：项级开关 / 榜级（标题·单位）/ 行级（删·置顶）/ 值级（改显示）。

与 test_blocks.py 分开：那边钉的是「项级开关 + 归一化形状」这些既有契约，
这边钉的是 2026-11 新增的两层 —— 把三级取舍从 report["leaderboards"] 迁到
report["blocks"] 之后，值级取舍只能靠这里。
"""

from __future__ import annotations

from typing import Any, Dict, List

import pytest

from app.render.blocks import (
    CELL_FIELDS,
    ROW_KEY_FIELDS,
    ROW_SLOTS,
    apply,
    normalize_blocks,
)


def _rank_report(rows: List[Dict[str, Any]], *, prim: str = "rank", slot: str = "rows") -> Dict[str, Any]:
    """一份只含一条分析项的最小报告。"""

    return {
        "version": 1,
        "meta": {"total": 10},
        "blocks": {
            "version": 1,
            "order": ["msg.count"],
            "items": {
                "msg.count": {
                    "id": "msg.count",
                    "name": "按消息条数",
                    "prim": prim,
                    "payload": {"prim": prim, slot: rows, "unit": "条", "note": ""},
                }
            },
            "errors": {},
        },
    }


def _people(counts: List[tuple]) -> List[Dict[str, Any]]:
    return [
        {"rank": index + 1, "key": key, "name": key, "uin": key, "value": value, "display": "%d 条" % value}
        for index, (key, value) in enumerate(counts)
    ]


# ------------------------------------------------------------------ 归一化


def test_normalize_keeps_only_explicit_overrides() -> None:
    """没给的字段一个都不写 —— 免得「只改个标题」把顺序也一起固定下来。"""

    out = normalize_blocks([{"key": "msg.count", "on": True, "title": "话最多的人"}])
    assert out == [{"key": "msg.count", "on": True, "title": "话最多的人"}]


def test_normalize_drops_value_from_cells() -> None:
    """值级只放行显示字段，value 永远不许被 plan 碰到。"""

    out = normalize_blocks(
        [{"key": "msg.count", "cells": {"10001": {"name": "张三", "value": 999}}}]
    )
    assert out[0]["cells"] == {"10001": {"name": "张三"}}
    assert "value" not in out[0]["cells"]["10001"]


def test_normalize_accepts_every_cell_field() -> None:
    out = normalize_blocks(
        [{"key": "msg.count", "cells": {"a": {"name": "甲", "label": "乙", "display": "丙"}}}]
    )
    assert set(out[0]["cells"]["a"]) == set(CELL_FIELDS)


def test_normalize_truncates_long_text() -> None:
    """标题与单元格文本都截断，不因为用户打了 500 字就撑爆报告。"""

    out = normalize_blocks(
        [{"key": "msg.count", "title": "长" * 200, "cells": {"a": {"display": "长" * 300}}}]
    )
    assert len(out[0]["title"]) <= 60
    assert len(out[0]["cells"]["a"]["display"]) <= 120


def test_normalize_dedupes_drop_and_pin() -> None:
    out = normalize_blocks([{"key": "msg.count", "drop": ["a", "a", "b"], "pin": ["b", "b"]}])
    assert out[0]["drop"] == ["a", "b"]
    assert out[0]["pin"] == ["b"]


def test_normalize_ignores_a_bool_order() -> None:
    """True 是 bool 不是序号 —— 别把 on 的兄弟当 order 收下。"""

    out = normalize_blocks([{"key": "msg.count", "order": True}])
    assert "order" not in out[0]


# ------------------------------------------------------------------ 行级


def test_apply_drops_rows_by_key() -> None:
    report = _rank_report(_people([("a", 30), ("b", 20), ("c", 10)]))
    out = apply(report, {"blocks": [{"key": "msg.count", "drop": ["b"]}]})
    rows = out["blocks"]["items"]["msg.count"]["payload"]["rows"]
    assert [row["key"] for row in rows] == ["a", "c"]


def test_apply_renumbers_after_dropping() -> None:
    """删行会让后面的人往前挪 —— 名次是派生值，必须重排。"""

    report = _rank_report(_people([("a", 30), ("b", 20), ("c", 10)]))
    out = apply(report, {"blocks": [{"key": "msg.count", "drop": ["a"]}]})
    rows = out["blocks"]["items"]["msg.count"]["payload"]["rows"]
    assert [row["rank"] for row in rows] == [1, 2]


def test_apply_pins_rows_to_the_front_in_plan_order() -> None:
    report = _rank_report(_people([("a", 30), ("b", 20), ("c", 10)]))
    out = apply(report, {"blocks": [{"key": "msg.count", "pin": ["c", "b"]}]})
    rows = out["blocks"]["items"]["msg.count"]["payload"]["rows"]
    assert [row["key"] for row in rows] == ["c", "b", "a"]
    assert [row["rank"] for row in rows] == [1, 2, 3]


# ------------------------------------------------------------------ 值级


def test_apply_rewrites_display_and_name() -> None:
    report = _rank_report(_people([("a", 30)]))
    out = apply(
        report,
        {"blocks": [{"key": "msg.count", "cells": {"a": {"name": "老张", "display": "三十条"}}}]},
    )
    row = out["blocks"]["items"]["msg.count"]["payload"]["rows"][0]
    assert row["name"] == "老张"
    assert row["display"] == "三十条"


def test_apply_never_touches_value() -> None:
    """值级改显示，不改数据 —— value 必须原封不动。"""

    report = _rank_report(_people([("a", 30)]))
    out = apply(
        report,
        {"blocks": [{"key": "msg.count", "cells": {"a": {"name": "老张", "value": 999}}}]},
    )
    row = out["blocks"]["items"]["msg.count"]["payload"]["rows"][0]
    assert row["value"] == 30


def test_apply_leaves_unlisted_rows_alone() -> None:
    report = _rank_report(_people([("a", 30), ("b", 20)]))
    out = apply(report, {"blocks": [{"key": "msg.count", "cells": {"a": {"display": "改了"}}}]})
    rows = out["blocks"]["items"]["msg.count"]["payload"]["rows"]
    assert rows[1]["display"] == "20 条"


# ------------------------------------------------------------------ 榜级


def test_apply_rewrites_title_and_unit_on_the_entry() -> None:
    """标题与单位落在条目上，不落在 payload 上。"""

    report = _rank_report(_people([("a", 30)]))
    out = apply(report, {"blocks": [{"key": "msg.count", "title": "话痨榜", "unit": "句"}]})
    entry = out["blocks"]["items"]["msg.count"]
    assert entry["title"] == "话痨榜"
    assert entry["unit"] == "句"
    assert entry["payload"]["unit"] == "条"


# ------------------------------------------------------------------ 原语槽位


@pytest.mark.parametrize("prim", sorted(ROW_SLOTS))
def test_apply_finds_the_row_slot_for_every_primitive(prim: str) -> None:
    """每个声明了行槽位的原语都能被行级覆写找到那一段。"""

    slot = ROW_SLOTS[prim][0]
    rows = [{"rank": 1, "key": "a", "name": "a", "value": 5, "display": "5"}]
    report = _rank_report(rows, prim=prim, slot=slot)
    out = apply(report, {"blocks": [{"key": "msg.count", "drop": ["a"]}]})
    assert out["blocks"]["items"]["msg.count"]["payload"][slot] == []


def test_apply_ignores_rows_for_a_primitive_without_slots() -> None:
    """stat 这类没有行的原语：行级覆写安静地不生效，但标题仍然改。"""

    report = _rank_report([], prim="stat", slot="rows")
    out = apply(report, {"blocks": [{"key": "msg.count", "drop": ["a"], "title": "指标"}]})
    assert out["blocks"]["items"]["msg.count"]["title"] == "指标"


# ------------------------------------------------------------------ 寻址退化链


def test_row_key_falls_back_to_name_when_uin_is_wiped() -> None:
    """匿名档把 uin 与 sender_key 都抹空 —— 只剩假名可寻址。"""

    rows = [{"rank": 1, "sender_key": "", "uin": "", "name": "群友 01", "value": 30, "display": "30 条"}]
    report = _rank_report(rows)
    out = apply(report, {"blocks": [{"key": "msg.count", "cells": {"群友 01": {"display": "改了"}}}]})
    assert out["blocks"]["items"]["msg.count"]["payload"]["rows"][0]["display"] == "改了"


def test_row_key_prefers_key_over_uin() -> None:
    rows = [{"rank": 1, "key": "uin:10001", "uin": "10001", "name": "张三", "value": 1, "display": "1 条"}]
    report = _rank_report(rows)
    out = apply(report, {"blocks": [{"key": "msg.count", "drop": ["uin:10001"]}]})
    assert out["blocks"]["items"]["msg.count"]["payload"]["rows"] == []


def test_row_key_fields_cover_the_documented_order() -> None:
    assert ROW_KEY_FIELDS[:3] == ("key", "sender_key", "uin")


# ------------------------------------------------------------------ 不变量


def test_apply_returns_the_same_object_without_row_or_cell_changes() -> None:
    report = _rank_report(_people([("a", 30)]))
    assert apply(report, {"blocks": [{"key": "msg.count", "on": True}]}) is report


def test_apply_does_not_mutate_the_input_rows() -> None:
    report = _rank_report(_people([("a", 30), ("b", 20)]))
    apply(report, {"blocks": [{"key": "msg.count", "drop": ["a"], "pin": ["b"]}]})
    rows = report["blocks"]["items"]["msg.count"]["payload"]["rows"]
    assert [row["key"] for row in rows] == ["a", "b"]
    assert [row["rank"] for row in rows] == [1, 2]
