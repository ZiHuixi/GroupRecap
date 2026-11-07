# -*- coding: utf-8 -*-
"""值级「只读视图」的回归测试。

被测对象：app/render/values.py 的 outline()。

编辑器齿轮面板的「数据」页要列出某个实例画了哪几行（好让用户勾掉其中一行），
但它**不该拿到数值**：R6 规定编辑器改不了数值，回了只会诱使前端去显示它。
outline() 就是这条边界的具体实现 —— 只回 key 与显示文字，且带截断。

本文件只测这一件事。apply / sanitize / merge_ops 的行为由 tests/test_layout.py
与 tests/test_api.py 从版式那条链路间接覆盖。
"""

from __future__ import annotations

import pytest

from app.render.values import ROW_SLOTS, outline


# --------------------------------------------------------------- 基本形状


def test_rank_payload_lists_every_row():
    payload = {
        "rows": [
            {"key": "10001", "name": "甲", "value": 9},
            {"key": "10002", "name": "乙", "value": 5},
            {"key": "10003", "name": "丙", "value": 3},
        ]
    }
    got = outline(payload, "rank")

    assert got["slot"] == "rows"
    assert got["count"] == 3
    assert [row["key"] for row in got["rows"]] == ["10001", "10002", "10003"]
    assert [row["label"] for row in got["rows"]] == ["甲", "乙", "丙"]


def test_rows_carry_only_key_and_label():
    """数值一个都不许回 —— 每行只能有 key 与 label 两个键。"""

    payload = {"rows": [{"key": "10001", "name": "甲", "value": 9, "uin": "10001"}]}
    row = outline(payload, "rank")["rows"][0]

    assert set(row) == {"key", "label"}
    assert row == {"key": "10001", "label": "甲"}


def test_label_falls_back_through_the_field_list():
    """行上未必有 name：按 label → name → word → text → title 依次找。"""

    assert outline({"rows": [{"key": "a", "label": "甲"}]}, "rank")["rows"][0]["label"] == "甲"
    assert outline({"rows": [{"key": "a", "name": "甲"}]}, "rank")["rows"][0]["label"] == "甲"
    assert outline({"rows": [{"key": "a"}]}, "rank")["rows"][0]["label"] == ""


def test_row_key_falls_back_through_the_field_list():
    payload = {"rows": [{"sender_key": "sk", "name": "匿名甲"}]}
    assert outline(payload, "rank")["rows"][0]["key"] == "sk"


# --------------------------------------------------------------- 没有序列的原语


@pytest.mark.parametrize("prim", ["stat", "record", "compare", "meta"])
def test_primitive_without_a_row_slot_gives_an_empty_view(prim):
    """这四个原语没有「单条」，只能改标题与附注 —— 行清单恒为空。"""

    got = outline({"rows": [{"key": "a", "name": "甲"}]}, prim)

    assert got == {"slot": "", "count": 0, "rows": []}


def test_unknown_primitive_gives_an_empty_view():
    assert outline({"rows": [{"key": "a"}]}, "没有这个原语") == {
        "slot": "",
        "count": 0,
        "rows": [],
    }


# --------------------------------------------------------------- 坏输入


def test_none_payload_is_not_an_error():
    assert outline(None, "rank") == {"slot": "", "count": 0, "rows": []}


@pytest.mark.parametrize("payload", [[], "文本", 42, 3.5, True])
def test_non_dict_payload_is_not_an_error(payload):
    assert outline(payload, "rank") == {"slot": "", "count": 0, "rows": []}


def test_slot_that_is_not_a_list_is_not_an_error():
    """载荷里有这个槽但形状不对（比如被写成了字符串）：如实报 0 行。"""

    got = outline({"rows": "不是列表"}, "rank")

    assert got["slot"] == "rows"
    assert got["count"] == 0
    assert got["rows"] == []


def test_missing_slot_is_not_an_error():
    got = outline({"别的键": 1}, "rank")
    assert got == {"slot": "rows", "count": 0, "rows": []}


def test_rows_without_a_key_are_skipped():
    """没有地址字段的行勾不掉，列出来也没用 —— 跳过它们。

    地址字段是 ROW_KEY_FIELDS：key / sender_key / uin / name / label / word / x。
    只有这些全都没有的行（例如只剩一个 value 的残行）才真的寻址不了。
    """

    payload = {
        "rows": [
            {"value": 3},
            {"key": "10001", "name": "甲"},
            "不是对象",
            {},
        ]
    }
    got = outline(payload, "rank")

    #: count 是载荷里的总行数（含跳过的），rows 只留有地址的那一条
    assert got["count"] == 4
    assert got["rows"] == [{"key": "10001", "label": "甲"}]


# --------------------------------------------------------------- 截断


def test_rows_are_truncated_but_count_is_not():
    payload = {"rows": [{"key": "k%02d" % i, "name": "第 %d 行" % i} for i in range(90)]}
    got = outline(payload, "rank")

    assert got["count"] == 90
    assert len(got["rows"]) == 60, "默认截到 60 条"
    assert got["rows"][0]["key"] == "k00"
    assert got["rows"][-1]["key"] == "k59"


def test_limit_is_honoured():
    payload = {"rows": [{"key": "k%02d" % i} for i in range(10)]}

    assert len(outline(payload, "rank", limit=2)["rows"]) == 2
    assert outline(payload, "rank", limit=2)["count"] == 10
    assert outline(payload, "rank", limit=0) == {"slot": "rows", "count": 10, "rows": []}


# --------------------------------------------------------------- 各原语的槽名


@pytest.mark.parametrize("prim,slot", sorted(ROW_SLOTS.items()))
def test_every_primitive_reads_its_own_slot(prim, slot):
    payload = {slot: [{"key": "k1", "label": "第一行"}]}
    got = outline(payload, prim)

    assert got["slot"] == slot
    assert got["count"] == 1
    assert got["rows"] == [{"key": "k1", "label": "第一行"}]


def test_outline_does_not_mutate_the_payload():
    payload = {"rows": [{"key": "k1", "name": "甲", "value": 9}]}
    before = [dict(row) for row in payload["rows"]]

    outline(payload, "rank")

    assert payload["rows"] == before
