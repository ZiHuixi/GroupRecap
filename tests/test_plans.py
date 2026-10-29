# -*- coding: utf-8 -*-
"""取舍计划（plan）：读写、归一化、套用、以及「plan 丢了等于没改过」。

plan 是 analyze / select / render 三段流水线中间那一段的产物 —— 用户选了什
么、删了什么、把哪个人名改成了外号，全在这里。这组用例盯五件事：

* 写读回环，且原子写不留 .tmp；
* 读不到 / 坏 JSON / 不是 dict 一律返回 None（**不抛**）—— 一份读不出来的
  取舍偏好不该让报告打不开；
* normalize 把任意形状裁成 v1，未知榜丢弃、order 确定、值截断；
* apply 只改**显示层**：title / unit / name / display / 顺序，绝不动 value；
* plan 为空时原样返回入参（等价 v2 全量），顶层 8 键一个不多一个不少。

全部合成数据，不读 exports/ 下的真实导出。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.render.plans import (
    CELL_FIELDS,
    PLAN_VERSION,
    apply_plan,
    board_keys_from,
    normalize_plan,
    plan_path,
    read_plan,
    remove_plan,
    write_plan,
)


# --------------------------------------------------------------- 本文件自用工具


def _board(title: str, unit: str, rows: int = 3) -> dict:
    """一个 entries 型榜：sender_key 用 10001、10002…"""
    return {
        "title": title,
        "unit": unit,
        "entries": [
            {
                "rank": index + 1,
                "name": "群友%d" % (index + 1),
                "uin": str(10001 + index),
                "sender_key": str(10001 + index),
                "value": 100.0 - index,
                "display": "%.1f %s" % (100.0 - index, unit),
                "message_count": 10 - index,
            }
            for index in range(rows)
        ],
    }


def _items_board(title: str) -> dict:
    """一个 items 型榜（接龙 / 复读 / 梗 / 单文件最大）：行里没有 sender_key。"""
    return {
        "title": title,
        "unit": "次",
        "items": [{"text": "哈哈哈", "count": 9, "senders": 4}],
    }


def _report() -> dict:
    """一份最小的、结构等同正式报告的字典（顶层 8 键）。"""
    return {
        "meta": {"top_n": 10, "group_name": "测试群"},
        "leaderboards": {
            "talkative": _board("按发言条数", "条"),
            "night_owl": _board("按深夜活跃度", "分", rows=2),
            "chain": _items_board("按接龙次数"),
            "biggest_file": _items_board("按单文件体积"),
        },
        "topWords": [],
        "hourDistribution": [],
        "monthDistribution": [],
        "weekdayDistribution": [],
        "avatars": {},
        "senders": [],
    }


# ============================================================ 1. 读写


def test_write_and_read_roundtrip(tmp_path: Path) -> None:
    root = tmp_path / "plans"
    payload = {"version": PLAN_VERSION, "boards": [{"key": "话痨", "on": True}]}
    path = write_plan(root, "rid", payload)

    assert path == root / "rid.json"
    assert json.loads(path.read_text(encoding="utf-8")) == payload
    assert read_plan(root, "rid") == payload


def test_write_leaves_no_tmp_file(tmp_path: Path) -> None:
    root = tmp_path / "plans"
    write_plan(root, "rid", {"version": PLAN_VERSION, "boards": []})
    names = sorted(item.name for item in root.iterdir())
    assert names == ["rid.json"]


def test_write_creates_parent_dirs(tmp_path: Path) -> None:
    root = tmp_path / "a" / "b" / "plans"
    write_plan(root, "rid", {"boards": []})
    assert (root / "rid.json").is_file()


def test_read_missing_returns_none(tmp_path: Path) -> None:
    """没有 plan 不是错误 —— 用户还没改过任何东西。"""
    assert read_plan(tmp_path / "plans", "nope") is None


def test_read_bad_json_returns_none(tmp_path: Path) -> None:
    """坏 JSON 也返回 None：宁可当没改过，也不能让报告打不开。"""
    root = tmp_path / "plans"
    root.mkdir()
    (root / "rid.json").write_text("{ 这不是 JSON", encoding="utf-8")
    assert read_plan(root, "rid") is None


def test_read_non_dict_returns_none(tmp_path: Path) -> None:
    root = tmp_path / "plans"
    root.mkdir()
    (root / "rid.json").write_text("[1, 2, 3]", encoding="utf-8")
    assert read_plan(root, "rid") is None


def test_plan_path_matches_delete_report(tmp_path: Path) -> None:
    """删报告时清的是 plans/<rid>.json —— 路径必须逐字一致。"""
    assert plan_path(tmp_path, "abc-123") == tmp_path / "abc-123.json"


def test_remove_plan(tmp_path: Path) -> None:
    root = tmp_path / "plans"
    write_plan(root, "rid", {"boards": []})
    assert remove_plan(root, "rid") is True
    assert read_plan(root, "rid") is None
    #: 已经没了：返回 False 而不是抛。
    assert remove_plan(root, "rid") is False


# ============================================================ 2. 归一化


def test_normalize_accepts_versioned_shape() -> None:
    plan = normalize_plan(
        {"version": 99, "boards": [{"key": "talkative", "title": " 话痨 "}]},
        ["talkative"],
    )
    assert plan["version"] == PLAN_VERSION
    assert plan["boards"] == [
        {
            "key": "talkative",
            "on": True,
            "title": "话痨",
            "unit": "",
            "drop": [],
            "pin": [],
            "cells": {},
        }
    ]


def test_normalize_accepts_bare_list() -> None:
    plan = normalize_plan([{"key": "talkative", "unit": "条"}], ["talkative"])
    assert len(plan["boards"]) == 1
    assert plan["boards"][0]["unit"] == "条"


def test_normalize_accepts_key_indexed_dict() -> None:
    plan = normalize_plan(
        {"talkative": {"title": "话痨"}, "night_owl": {"on": False}},
        ["talkative", "night_owl"],
    )
    titles = {item["key"]: item["title"] for item in plan["boards"]}
    assert titles == {"talkative": "话痨", "night_owl": ""}


def test_normalize_drops_unknown_board_keys() -> None:
    """上一轮有这个榜、这一轮没了 —— 记住选择不能变成崩。"""
    plan = normalize_plan(
        {"boards": [{"key": "talkative", "title": "话痨"}, {"key": "已经不存在了", "title": "x"}]},
        ["talkative"],
    )
    assert [item["key"] for item in plan["boards"]] == ["talkative"]


def test_normalize_keeps_unknown_keys_when_no_whitelist() -> None:
    """不给 board_keys 就只做形状裁剪（接口层读不到候选包时的退路）。"""
    plan = normalize_plan({"boards": [{"key": "whatever", "title": "x"}]})
    assert [item["key"] for item in plan["boards"]] == ["whatever"]


def test_normalize_drops_empty_specs() -> None:
    """一条都不覆写的榜不进 plan —— 别存空壳。"""
    plan = normalize_plan({"boards": [{"key": "talkative"}, {"key": "night_owl", "on": True}]})
    assert plan["boards"] == []


def test_normalize_keeps_disabled_board() -> None:
    """on=False 本身就是一个覆写，必须留下来。"""
    plan = normalize_plan({"boards": [{"key": "talkative", "on": False}]})
    assert len(plan["boards"]) == 1
    assert plan["boards"][0]["on"] is False


def test_normalize_cells_whitelist() -> None:
    """值级只放行 name / display：value 不许进来。"""
    plan = normalize_plan(
        {
            "boards": [
                {
                    "key": "talkative",
                    "cells": {
                        "10001": {"name": "老王", "display": "4,363 条", "value": 99999},
                    },
                }
            ]
        }
    )
    cell = plan["boards"][0]["cells"]["10001"]
    assert cell == {"name": "老王", "display": "4,363 条"}
    assert "value" not in cell
    assert set(CELL_FIELDS) == {"name", "display"}


def test_normalize_cells_drops_empty_cells() -> None:
    plan = normalize_plan({"boards": [{"key": "talkative", "cells": {"10001": {}, "10002": {"name": "   "}}}]})
    assert plan["boards"] == []


def test_normalize_truncates_long_text() -> None:
    plan = normalize_plan({"boards": [{"key": "talkative", "title": "字" * 500}]})
    assert len(plan["boards"][0]["title"]) < 500
    assert plan["boards"][0]["title"].startswith("字")


def test_normalize_dedupe_pin_and_drop() -> None:
    plan = normalize_plan(
        {"boards": [{"key": "talkative", "drop": ["a", "a", "b"], "pin": ["c", "c"]}]},
    )
    assert plan["boards"][0]["drop"] == ["a", "b"]
    assert plan["boards"][0]["pin"] == ["c"]


def test_normalize_drop_single_string() -> None:
    """前端只勾了一个人时可能直接给字符串，不该整条丢掉。"""
    plan = normalize_plan({"boards": [{"key": "talkative", "drop": "10001"}]})
    assert plan["boards"][0]["drop"] == ["10001"]


def test_normalize_orders_are_deterministic() -> None:
    """显式 order 排最前，其余按候选包顺序跟在后面。

    order 只在**显式给过**时才落进 plan —— 给没排序的榜补序号会让
    「只改个标题」的榜在导出时被拽到第一位。
    """
    plan = normalize_plan(
        {
            "boards": [
                {"key": "night_owl", "title": "夜猫子", "order": 1},
                {"key": "talkative", "title": "话痨"},
            ]
        },
        ["talkative", "night_owl"],
    )
    assert [item["key"] for item in plan["boards"]] == ["night_owl", "talkative"]
    assert plan["boards"][0]["order"] == 1
    assert "order" not in plan["boards"][1]


def test_normalize_never_invents_order_for_unsorted_boards() -> None:
    """没排过序的榜不写 order，否则导出会把它拽到第一位。"""
    plan = normalize_plan(
        {"boards": [{"key": "night_owl", "title": "夜猫子"}]},
        ["talkative", "night_owl", "chain"],
    )
    assert plan["boards"] == [
        {
            "key": "night_owl",
            "on": True,
            "title": "夜猫子",
            "unit": "",
            "drop": [],
            "pin": [],
            "cells": {},
        }
    ]


def test_apply_keeps_board_order_when_plan_only_retitles() -> None:
    """只改标题时榜序原样不动 —— 这是那条 bug 的回归用例。"""
    report = _report()
    plan = normalize_plan(
        {"boards": [{"key": "night_owl", "title": "夜猫子"}]},
        list(report["leaderboards"]),
    )
    out = apply_plan(report, plan)
    assert list(out["leaderboards"]) == list(report["leaderboards"])
    assert out["leaderboards"]["night_owl"]["title"] == "夜猫子"


def test_normalize_duplicate_key_last_wins() -> None:
    plan = normalize_plan(
        {"boards": [{"key": "talkative", "title": "甲"}, {"key": "talkative", "title": "乙"}]}
    )
    assert len(plan["boards"]) == 1
    assert plan["boards"][0]["title"] == "乙"


def test_normalize_garbage_returns_empty_plan() -> None:
    for payload in (None, 3, "x", {}, {"boards": "nope"}):
        assert normalize_plan(payload) == {"version": PLAN_VERSION, "boards": []}


# ============================================================ 3. 套用


def test_apply_none_returns_same_object() -> None:
    """plan 缺失 = 全量导出 = v2 的行为：**同一个对象**，不是复制品。"""
    report = _report()
    assert apply_plan(report, None) is report
    assert apply_plan(report, {}) is report
    assert apply_plan(report, {"boards": []}) is report


def test_apply_does_not_mutate_input() -> None:
    report = _report()
    before = json.dumps(report, sort_keys=True)
    plan = normalize_plan({"boards": [{"key": "talkative", "title": "话痨"}]})
    apply_plan(report, plan)
    assert json.dumps(report, sort_keys=True) == before


def test_apply_top_level_keys_unchanged() -> None:
    """顶层 8 键是钉死的契约，plan 不许往里加东西。"""
    report = _report()
    plan = normalize_plan({"boards": [{"key": "talkative", "title": "话痨"}]})
    out = apply_plan(report, plan)
    assert set(out) == set(report)
    assert out["meta"]["top_n"] == 10


def test_apply_overrides_title_and_unit() -> None:
    plan = normalize_plan({"boards": [{"key": "talkative", "title": "话痨", "unit": "句"}]})
    out = apply_plan(_report(), plan)
    assert out["leaderboards"]["talkative"]["title"] == "话痨"
    assert out["leaderboards"]["talkative"]["unit"] == "句"


def test_apply_empty_title_keeps_default() -> None:
    """空串 = 不改。别把用户没填的输入框当成「清空标题」。"""
    plan = normalize_plan({"boards": [{"key": "talkative", "cells": {"10002": {"name": "老王"}}}]})
    out = apply_plan(_report(), plan)
    assert out["leaderboards"]["talkative"]["title"] == "按发言条数"


def test_apply_drop_removes_rows() -> None:
    plan = normalize_plan({"boards": [{"key": "talkative", "drop": ["10002"]}]})
    rows = apply_plan(_report(), plan)["leaderboards"]["talkative"]["entries"]
    assert [row["sender_key"] for row in rows] == ["10001", "10003"]


def test_apply_drop_renumbers_rank() -> None:
    plan = normalize_plan({"boards": [{"key": "talkative", "drop": ["10001"]}]})
    rows = apply_plan(_report(), plan)["leaderboards"]["talkative"]["entries"]
    assert [row["rank"] for row in rows] == [1, 2]


def test_apply_pin_moves_rows_to_front() -> None:
    plan = normalize_plan({"boards": [{"key": "talkative", "pin": ["10003", "10001"]}]})
    rows = apply_plan(_report(), plan)["leaderboards"]["talkative"]["entries"]
    assert [row["sender_key"] for row in rows] == ["10003", "10001", "10002"]
    assert [row["rank"] for row in rows] == [1, 2, 3]


def test_apply_pin_then_drop() -> None:
    """同时置顶又被删：删优先。"""
    plan = normalize_plan({"boards": [{"key": "talkative", "drop": ["10003"], "pin": ["10003"]}]})
    rows = apply_plan(_report(), plan)["leaderboards"]["talkative"]["entries"]
    assert [row["sender_key"] for row in rows] == ["10001", "10002"]


def test_apply_cells_override_name_and_display() -> None:
    plan = normalize_plan(
        {
            "boards": [
                {
                    "key": "talkative",
                    "cells": {"10002": {"name": "老王", "display": "4,363 条"}},
                }
            ]
        }
    )
    rows = apply_plan(_report(), plan)["leaderboards"]["talkative"]["entries"]
    row = [item for item in rows if item["sender_key"] == "10002"][0]
    assert row["name"] == "老王"
    assert row["display"] == "4,363 条"
    #: value 不许被 plan 碰到。
    assert row["value"] == 99.0


def test_apply_never_touches_value() -> None:
    """就算 plan 里硬塞了 value，也进不来（normalize 已经拦掉了）。"""
    raw = {"boards": [{"key": "talkative", "cells": {"10001": {"value": 1.0}}}]}
    plan = normalize_plan(raw)
    out = apply_plan(_report(), plan)
    assert out["leaderboards"]["talkative"]["entries"][0]["value"] == 100.0


def test_apply_hides_board() -> None:
    plan = normalize_plan({"boards": [{"key": "night_owl", "on": False}]})
    boards = apply_plan(_report(), plan)["leaderboards"]
    assert "night_owl" not in boards
    assert "talkative" in boards


def test_apply_reorders_boards() -> None:
    plan = normalize_plan(
        {"boards": [{"key": "biggest_file", "order": 1}, {"key": "talkative", "order": 2}]}
    )
    out = apply_plan(_report(), plan)["leaderboards"]
    #: plan 里的两个排前面，没进 plan 的按原顺序跟在后面。
    assert list(out) == ["biggest_file", "talkative", "night_owl", "chain"]


def test_apply_items_board_supports_title() -> None:
    """items 型四个榜只到榜级：标题能改，行不许动。"""
    plan = normalize_plan({"boards": [{"key": "chain", "title": "接力", "drop": ["x"]}]})
    board = apply_plan(_report(), plan)["leaderboards"]["chain"]
    assert board["title"] == "接力"
    assert board["items"] == _items_board("按接龙次数")["items"]


def test_apply_unknown_board_key_is_noop() -> None:
    plan = {"version": PLAN_VERSION, "boards": [{"key": "no_such_board", "title": "x", "on": False}]}
    out = apply_plan(_report(), plan)
    assert list(out["leaderboards"]) == ["talkative", "night_owl", "chain", "biggest_file"]


def test_apply_garbage_plan_returns_input() -> None:
    report = _report()
    for plan in ({"boards": "nope"}, {"boards": [1, 2]}, [], {"version": 1}):
        assert apply_plan(report, plan) is report


def test_apply_board_not_a_dict_is_preserved() -> None:
    report = {"leaderboards": {"talkative": "坏数据"}, "meta": {}}
    plan = normalize_plan({"boards": [{"key": "talkative", "title": "话痨"}]})
    assert apply_plan(report, plan)["leaderboards"]["talkative"] == "坏数据"


def test_apply_cells_on_missing_sender_key_ignored() -> None:
    plan = normalize_plan({"boards": [{"key": "talkative", "cells": {"99999": {"name": "查无此人"}}}]})
    rows = apply_plan(_report(), plan)["leaderboards"]["talkative"]["entries"]
    assert [row["name"] for row in rows] == ["群友1", "群友2", "群友3"]


# ============================================================ 4. 与报告契约


def test_board_keys_from_reads_order() -> None:
    assert board_keys_from(_report()) == ["talkative", "night_owl", "chain", "biggest_file"]


def test_board_keys_from_garbage() -> None:
    assert board_keys_from({}) == []
    assert board_keys_from({"leaderboards": "nope"}) == []


def test_apply_keeps_non_leaderboard_content() -> None:
    """plan 只碰 leaderboards，别的键原样带过去。"""
    report = _report()
    report["meta"]["group_name"] = "某个群"
    out = apply_plan(report, normalize_plan({"boards": [{"key": "talkative", "title": "话痨"}]}))
    assert out["meta"]["group_name"] == "某个群"
    assert out["senders"] == report["senders"]


def test_row_key_prefers_sender_key_then_uin_then_name() -> None:
    """plan 的寻址键：sender_key → uin → name 依次退化。

    隐私档 share/public 下 apply_privacy 会把 uin 与 sender_key 一起清空
    （tests/test_privacy.py:133 钉住了这条），行上还能用来寻址的只剩假名。
    """

    from app.render.plans import _row_key

    assert _row_key({"sender_key": "10001", "uin": "999", "name": "甲"}) == "10001"
    assert _row_key({"sender_key": "", "uin": "10001", "name": "甲"}) == "10001"
    assert _row_key({"sender_key": "", "uin": "", "name": "群友 01"}) == "群友 01"
    assert _row_key({}) == ""
    assert _row_key({"sender_key": 123, "name": "甲"}) == "甲"


def test_apply_cells_work_on_anonymised_rows() -> None:
    """匿名档下 sender_key 是空串，cells 仍要能按假名改到那一格。"""

    report = {
        "meta": {},
        "leaderboards": {
            "talkative": {
                "title": "按发言条数",
                "unit": "条",
                "entries": [
                    {"rank": 1, "sender_key": "", "uin": "", "name": "群友 01", "value": 9},
                    {"rank": 2, "sender_key": "", "uin": "", "name": "群友 02", "value": 5},
                ],
            }
        },
    }
    plan = normalize_plan({"boards": [{"key": "talkative", "cells": {"群友 02": {"name": "老王"}}}]})
    rows = apply_plan(report, plan)["leaderboards"]["talkative"]["entries"]
    assert rows[1]["name"] == "老王"
    assert rows[0]["name"] == "群友 01"


def test_apply_drop_and_pin_work_on_anonymised_rows() -> None:
    report = {
        "meta": {},
        "leaderboards": {
            "talkative": {
                "title": "按发言条数",
                "unit": "条",
                "entries": [
                    {"rank": 1, "sender_key": "", "uin": "", "name": "群友 01"},
                    {"rank": 2, "sender_key": "", "uin": "", "name": "群友 02"},
                    {"rank": 3, "sender_key": "", "uin": "", "name": "群友 03"},
                ],
            }
        },
    }
    plan = normalize_plan(
        {"boards": [{"key": "talkative", "drop": ["群友 01"], "pin": ["群友 03"]}]}
    )
    rows = apply_plan(report, plan)["leaderboards"]["talkative"]["entries"]
    assert [row["name"] for row in rows] == ["群友 03", "群友 02"]
    assert [row["rank"] for row in rows] == [1, 2]

