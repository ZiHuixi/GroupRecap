# -*- coding: utf-8 -*-
"""取舍计划（plan）：读写、归一化、套用、以及「plan 丢了等于没改过」。

plan 是 analyze / select / render 三段流水线中间那一段的产物 —— 用户选了什
么、删了什么、把哪个人名改成了外号，全在这里。旧榜体系退场后 plan 只剩一
层 blocks（v2），榜级 / 行级 / 值级 / 项级开关全部落在同一个条目里。

这组用例盯五件事：

* 写读回环，且原子写不留 .tmp；
* 读不到 / 坏 JSON / 不是 dict 一律返回 None（**不抛**）—— 一份读不出来的
  取舍偏好不该让报告打不开；
* normalize 把任意形状裁成 v2：未知 key 丢弃、order 只在显式给过时落盘、
  值截断、值级只放行 name / label / display；
* apply 只改**显示层**：title / unit / name / display / 顺序，绝不动 value；
* plan 为空时原样返回入参（同一个对象），顶层键一个不多一个不少。

全部合成数据，不读 exports/ 下的真实导出。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import List

import pytest

from app.render.blocks import _row_key
from app.render.plans import (
    CELL_FIELDS,
    MAX_PAGE_BLOCKS,
    MAX_PAGE_COLUMNS,
    MAX_PAGES,
    PAGE_ID_RE,
    MODE_CUSTOM,
    MODE_STANDARD,
    PLAN_MODES,
    PLAN_VERSION,
    apply_plan,
    board_keys_from,
    block_keys_from,
    expand_plan,
    mode_defaults,
    normalize_plan,
    plan_mode,
    plan_pages,
    plan_path,
    plan_template,
    read_plan,
    remove_plan,
    write_plan,
)


# --------------------------------------------------------------- 本文件自用工具

#: 这几个 id 都是真的注册过的分析项（见 app/core/insights/registry.py），
#: normalize 会用 SPEC_BY_KEY 过滤，编造的 key 一律进不来。
COUNT = "msg.count"
NIGHT = "time.night"
CHAIN = "meme.chain"
BIGGEST = "media.biggest"


def _rows(count: int = 3) -> list:
    """人物榜的行：sender_key 用 10001、10002…"""
    return [
        {
            "rank": index + 1,
            "key": str(10001 + index),
            "name": "群友%d" % (index + 1),
            "uin": str(10001 + index),
            "sender_key": str(10001 + index),
            "value": 100.0 - index,
            "display": "%.1f 条" % (100.0 - index),
        }
        for index in range(count)
    ]


def _block(key: str, name: str, unit: str = "条", rows: int = 3, prim: str = "rank") -> dict:
    """一个分析项条目：与 app/render/blocks.py 产出的形状一致。"""
    payload = {"prim": prim, "unit": unit, "note": ""}
    if prim == "rank":
        payload["rows"] = _rows(rows)
    elif prim == "stat":
        payload["value"] = 3
        payload["display"] = "3 条"
    return {
        "id": key,
        "name": name,
        "prim": prim,
        "desc": "",
        "scope": "group",
        "attach": True,
        "tier": "一档",
        "designUnit": "rank.person" if prim == "rank" else "stat",
        "payload": payload,
    }


def _report() -> dict:
    """一份最小的、结构等同正式报告的字典（只带 blocks 那一层）。"""
    return {
        "meta": {"top_n": 10, "group_name": "测试群"},
        "blocks": {
            "version": 1,
            "order": [COUNT, NIGHT, CHAIN, BIGGEST],
            "items": {
                COUNT: _block(COUNT, "按消息条数"),
                NIGHT: _block(NIGHT, "按深夜梯度", rows=2),
                CHAIN: _block(CHAIN, "按接龙次数", unit="次", prim="stat"),
                BIGGEST: _block(BIGGEST, "按单文件体积", unit="MB", prim="stat"),
            },
            "errors": {},
        },
        "topWords": [],
        "hourDistribution": [],
        "monthDistribution": [],
        "weekdayDistribution": [],
        "avatars": {},
        "senders": [],
    }


#: 一个**不在** emoji 模板 standard_items 里的真实分析项。用它验证模式展开的
#: 区分度：标准模式摘掉它、自定义模式靠兜底留下它。
OUTSIDE = "qa.seqGap"


def _report_with_extra(extra: str) -> dict:
    """在 _report() 上再挂一项（顺序跟着挂到末尾）。"""

    report = _report()
    report["blocks"]["order"].append(extra)
    report["blocks"]["items"][extra] = _block(extra, "按序号缺口", prim="stat")
    return report

def _items(out: dict) -> dict:
    return out["blocks"]["items"]


def _rows_of(out: dict, key: str) -> list:
    return _items(out)[key]["payload"]["rows"]


# ============================================================ 1. 读写


def test_write_and_read_roundtrip(tmp_path: Path) -> None:
    root = tmp_path / "plans"
    payload = {"version": PLAN_VERSION, "blocks": [{"key": COUNT, "on": True}]}
    path = write_plan(root, "rid", payload)

    assert path == root / "rid.json"
    assert json.loads(path.read_text(encoding="utf-8")) == payload
    assert read_plan(root, "rid") == payload


def test_write_leaves_no_tmp_file(tmp_path: Path) -> None:
    root = tmp_path / "plans"
    write_plan(root, "rid", {"version": PLAN_VERSION, "blocks": []})
    names = sorted(item.name for item in root.iterdir())
    assert names == ["rid.json"]


def test_write_creates_parent_dirs(tmp_path: Path) -> None:
    root = tmp_path / "a" / "b" / "plans"
    write_plan(root, "rid", {"version": PLAN_VERSION})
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
    write_plan(root, "rid", {"version": PLAN_VERSION})
    assert remove_plan(root, "rid") is True
    assert read_plan(root, "rid") is None
    #: 已经没了：返回 False 而不是抛。
    assert remove_plan(root, "rid") is False


# ============================================================ 2. 归一化


def test_normalize_accepts_versioned_shape() -> None:
    plan = normalize_plan(
        {"version": 99, "blocks": [{"key": COUNT, "title": " 话痨 "}]},
        [COUNT],
    )
    assert plan["version"] == PLAN_VERSION
    #: 只写了 title 的条目：其余覆写字段（unit / drop / pin / cells）不许被补空值，
    #: 否则「只改个标题」会把顺序与行集合一起固定下来。
    assert plan["blocks"] == [{"key": COUNT, "on": True, "title": "话痨"}]


def test_normalize_accepts_bare_list() -> None:
    plan = normalize_plan([{"key": COUNT, "unit": "句"}], [COUNT])
    assert len(plan["blocks"]) == 1
    assert plan["blocks"][0]["unit"] == "句"


def test_normalize_accepts_key_indexed_dict() -> None:
    plan = normalize_plan(
        {COUNT: {"title": "话痨"}, NIGHT: {"on": False}},
        [COUNT, NIGHT],
    )
    titles = {item["key"]: item.get("title", "") for item in plan["blocks"]}
    assert titles == {COUNT: "话痨", NIGHT: ""}


def test_normalize_drops_unknown_keys() -> None:
    """上一轮有这个项、这一轮没了 —— 记住选择不能变成崩。"""
    plan = normalize_plan(
        {"blocks": [{"key": COUNT, "title": "话痨"}, {"key": "已经不存在了", "title": "x"}]},
        [COUNT],
    )
    assert [item["key"] for item in plan["blocks"]] == [COUNT]


def test_normalize_always_drops_unregistered_keys() -> None:
    """不在注册表里的 key 连形状都进不来（normalize_blocks 拿 SPEC_BY_KEY 过滤）。"""
    plan = normalize_plan({"blocks": [{"key": "no.such.item", "title": "x"}]})
    #: 空 plan 的规范形状只有 version 一个键（连 blocks 都不写）。
    assert plan == {"version": PLAN_VERSION}


def test_normalize_drops_empty_specs() -> None:
    """一条都不覆写的项不进 plan —— 别存空壳。"""
    plan = normalize_plan({"blocks": [{"key": COUNT}, {"key": NIGHT, "on": True}]})
    assert "blocks" not in plan


def test_normalize_keeps_disabled_item() -> None:
    """on=False 本身就是一个覆写，必须留下来。"""
    plan = normalize_plan({"blocks": [{"key": COUNT, "on": False}]})
    assert len(plan["blocks"]) == 1
    assert plan["blocks"][0]["on"] is False


def test_normalize_cells_whitelist() -> None:
    """值级只放行 name / label / display：value 不许进来。"""
    plan = normalize_plan(
        {
            "blocks": [
                {
                    "key": COUNT,
                    "cells": {
                        "10001": {"name": "老王", "display": "4,363 条", "value": 99999},
                    },
                }
            ]
        }
    )
    cell = plan["blocks"][0]["cells"]["10001"]
    assert cell == {"name": "老王", "display": "4,363 条"}
    assert "value" not in cell
    assert set(CELL_FIELDS) == {"name", "label", "display"}


def test_normalize_cells_drops_empty_cells() -> None:
    plan = normalize_plan({"blocks": [{"key": COUNT, "cells": {"10001": {}, "10002": {"name": "   "}}}]})
    assert "blocks" not in plan


def test_normalize_truncates_long_text() -> None:
    plan = normalize_plan({"blocks": [{"key": COUNT, "title": "字" * 500}]})
    assert len(plan["blocks"][0]["title"]) < 500
    assert plan["blocks"][0]["title"].startswith("字")


def test_normalize_dedupe_pin_and_drop() -> None:
    plan = normalize_plan(
        {"blocks": [{"key": COUNT, "drop": ["a", "a", "b"], "pin": ["c", "c"]}]},
    )
    assert plan["blocks"][0]["drop"] == ["a", "b"]
    assert plan["blocks"][0]["pin"] == ["c"]


def test_normalize_drop_single_string() -> None:
    """前端只勾了一个人时可能直接给字符串，不该整条丢掉。"""
    plan = normalize_plan({"blocks": [{"key": COUNT, "drop": "10001"}]})
    assert plan["blocks"][0]["drop"] == ["10001"]


def test_normalize_orders_are_deterministic() -> None:
    """显式 order 落进 plan；没给 order 的项不许被补序号。

    order 只在**显式给过**时才落盘 —— 给没排序的项补序号会让「只改个标题」
    的项在导出时被拽到第一位（真踩过的 bug）。
    """
    plan = normalize_plan(
        {
            "blocks": [
                {"key": NIGHT, "title": "夜猫子", "order": 1},
                {"key": COUNT, "title": "话痨"},
            ]
        },
        [COUNT, NIGHT],
    )
    assert [item["key"] for item in plan["blocks"]] == [NIGHT, COUNT]
    assert plan["blocks"][0]["order"] == 1
    assert "order" not in plan["blocks"][1]


def test_normalize_never_invents_order_for_unsorted_items() -> None:
    """没排过序的项不写 order，否则导出会把它拽到第一位。"""
    plan = normalize_plan(
        {"blocks": [{"key": NIGHT, "title": "夜猫子"}]},
        [COUNT, NIGHT, CHAIN],
    )
    assert plan["blocks"] == [{"key": NIGHT, "on": True, "title": "夜猫子"}]


def test_apply_keeps_order_when_plan_only_retitles() -> None:
    """只改标题时项序原样不动 —— 这是那条 bug 的回归用例。"""
    report = _report()
    plan = normalize_plan(
        {"blocks": [{"key": NIGHT, "title": "夜猫子"}]},
        list(report["blocks"]["order"]),
    )
    out = apply_plan(report, plan)
    assert list(out["blocks"]["order"]) == list(report["blocks"]["order"])
    assert _items(out)[NIGHT]["title"] == "夜猫子"


def test_normalize_duplicate_key_last_wins() -> None:
    plan = normalize_plan(
        {"blocks": [{"key": COUNT, "title": "甲"}, {"key": COUNT, "title": "乙"}]}
    )
    assert len(plan["blocks"]) == 1
    assert plan["blocks"][0]["title"] == "乙"


def test_normalize_garbage_returns_empty_plan() -> None:
    """认不出来就返回空 plan —— 规范形状只有 version 一个键。"""
    for payload in (None, 3, "x", {}, {"blocks": "nope"}):
        assert normalize_plan(payload) == {"version": PLAN_VERSION}


# ============================================================ 3. 套用


def test_apply_none_returns_same_object() -> None:
    """plan 缺失 = 全量导出：**同一个对象**，不是复制品。"""
    report = _report()
    assert apply_plan(report, None) is report
    assert apply_plan(report, {}) is report
    assert apply_plan(report, {"blocks": []}) is report


def test_apply_does_not_mutate_input() -> None:
    report = _report()
    before = json.dumps(report, sort_keys=True)
    plan = normalize_plan({"blocks": [{"key": COUNT, "title": "话痨"}]})
    apply_plan(report, plan)
    assert json.dumps(report, sort_keys=True) == before


def test_apply_top_level_keys_unchanged() -> None:
    """顶层键是钉死的契约，plan 不许往里加东西。"""
    report = _report()
    plan = normalize_plan({"blocks": [{"key": COUNT, "title": "话痨"}]})
    out = apply_plan(report, plan)
    assert set(out) == set(report)
    assert out["meta"]["top_n"] == 10
    assert out["meta"] is report["meta"]


def test_apply_overrides_title_and_unit() -> None:
    plan = normalize_plan({"blocks": [{"key": COUNT, "title": "话痨", "unit": "句"}]})
    out = apply_plan(_report(), plan)
    assert _items(out)[COUNT]["title"] == "话痨"
    assert _items(out)[COUNT]["unit"] == "句"


def test_apply_empty_title_keeps_default() -> None:
    """空串 = 不改。别把用户没填的输入框当成「清空标题」。"""
    plan = normalize_plan({"blocks": [{"key": COUNT, "cells": {"10002": {"name": "老王"}}}]})
    out = apply_plan(_report(), plan)
    assert "title" not in _items(out)[COUNT]
    assert _items(out)[COUNT]["name"] == "按消息条数"


def test_apply_drop_removes_rows() -> None:
    plan = normalize_plan({"blocks": [{"key": COUNT, "drop": ["10002"]}]})
    rows = _rows_of(apply_plan(_report(), plan), COUNT)
    assert [row["sender_key"] for row in rows] == ["10001", "10003"]


def test_apply_drop_renumbers_rank() -> None:
    plan = normalize_plan({"blocks": [{"key": COUNT, "drop": ["10001"]}]})
    rows = _rows_of(apply_plan(_report(), plan), COUNT)
    assert [row["rank"] for row in rows] == [1, 2]


def test_apply_pin_moves_rows_to_front() -> None:
    plan = normalize_plan({"blocks": [{"key": COUNT, "pin": ["10003", "10001"]}]})
    rows = _rows_of(apply_plan(_report(), plan), COUNT)
    assert [row["sender_key"] for row in rows] == ["10003", "10001", "10002"]
    assert [row["rank"] for row in rows] == [1, 2, 3]


def test_apply_pin_then_drop() -> None:
    """同时置顶又被删：删优先。"""
    plan = normalize_plan({"blocks": [{"key": COUNT, "drop": ["10003"], "pin": ["10003"]}]})
    rows = _rows_of(apply_plan(_report(), plan), COUNT)
    assert [row["sender_key"] for row in rows] == ["10001", "10002"]


def test_apply_cells_override_name_and_display() -> None:
    plan = normalize_plan(
        {
            "blocks": [
                {
                    "key": COUNT,
                    "cells": {"10002": {"name": "老王", "display": "4,363 条"}},
                }
            ]
        }
    )
    rows = _rows_of(apply_plan(_report(), plan), COUNT)
    row = [item for item in rows if item["sender_key"] == "10002"][0]
    assert row["name"] == "老王"
    assert row["display"] == "4,363 条"
    #: value 不许被 plan 碰到。
    assert row["value"] == 99.0


def test_apply_never_touches_value() -> None:
    """就算 plan 里硬塞了 value，也进不来（normalize 已经拦掉了）。"""
    raw = {"blocks": [{"key": COUNT, "cells": {"10001": {"value": 1.0}}}]}
    plan = normalize_plan(raw)
    out = apply_plan(_report(), plan)
    assert _rows_of(out, COUNT)[0]["value"] == 100.0


def test_apply_hides_item() -> None:
    plan = normalize_plan({"blocks": [{"key": NIGHT, "on": False}]})
    out = apply_plan(_report(), plan)
    assert NIGHT not in _items(out)
    assert NIGHT not in out["blocks"]["order"]
    assert COUNT in _items(out)


def test_apply_reorders_items() -> None:
    plan = normalize_plan(
        {"blocks": [{"key": BIGGEST, "order": 1}, {"key": COUNT, "order": 2}]}
    )
    out = apply_plan(_report(), plan)["blocks"]["order"]
    #: plan 里的两个排前面，没进 plan 的按原顺序跟在后面。
    assert list(out) == [BIGGEST, COUNT, NIGHT, CHAIN]


def test_apply_non_row_primitive_ignores_row_ops() -> None:
    """stat 型（没有行数组）只到项级：标题能改，drop / cells 无处可落，忽略。"""
    plan = normalize_plan({"blocks": [{"key": CHAIN, "title": "接力", "drop": ["x"]}]})
    out = apply_plan(_report(), plan)
    assert _items(out)[CHAIN]["title"] == "接力"
    assert _items(out)[CHAIN]["payload"] == _report()["blocks"]["items"][CHAIN]["payload"]


def test_apply_unknown_key_is_noop() -> None:
    plan = {"version": PLAN_VERSION, "blocks": [{"key": "no.such.item", "title": "x", "on": False}]}
    report = _report()
    assert apply_plan(report, plan) is report


def test_apply_garbage_plan_returns_input() -> None:
    report = _report()
    for plan in ({"blocks": "nope"}, {"blocks": [1, 2]}, [], {"version": 1}):
        assert apply_plan(report, plan) is report


def test_apply_cells_on_missing_key_ignored() -> None:
    plan = normalize_plan({"blocks": [{"key": COUNT, "cells": {"99999": {"name": "查无此人"}}}]})
    rows = _rows_of(apply_plan(_report(), plan), COUNT)
    assert [row["name"] for row in rows] == ["群友1", "群友2", "群友3"]


# ============================================================ 4. 与报告契约


def test_block_keys_from_reads_order() -> None:
    assert block_keys_from(_report()) == [COUNT, NIGHT, CHAIN, BIGGEST]


def test_board_keys_from_is_an_alias() -> None:
    """老名字保留，行为与 block_keys_from 一致。"""
    assert board_keys_from(_report()) == block_keys_from(_report())


def test_block_keys_from_garbage() -> None:
    assert block_keys_from({}) == []
    assert block_keys_from({"blocks": "nope"}) == []


def test_apply_keeps_non_block_content() -> None:
    """plan 只碰 blocks，别的键原样带过去。"""
    report = _report()
    report["meta"]["group_name"] = "某个群"
    out = apply_plan(report, normalize_plan({"blocks": [{"key": COUNT, "title": "话痨"}]}))
    assert out["meta"]["group_name"] == "某个群"
    assert out["senders"] == report["senders"]


def test_row_key_prefers_key_then_sender_key_then_uin_then_name() -> None:
    """plan 的寻址键：key → sender_key → uin → name 依次退化。

    隐私档 share/public 下 apply_privacy 会把 uin 与 sender_key 一起清空
    （tests/test_privacy.py:133 钉住了这条），行上还能用来寻址的只剩假名。
    """

    assert _row_key({"key": "10001", "sender_key": "10001", "uin": "999", "name": "甲"}) == "10001"
    assert _row_key({"sender_key": "10001", "uin": "999", "name": "甲"}) == "10001"
    assert _row_key({"sender_key": "", "uin": "10001", "name": "甲"}) == "10001"
    assert _row_key({"sender_key": "", "uin": "", "name": "群友 01"}) == "群友 01"
    assert _row_key({}) == ""
    assert _row_key({"sender_key": 123, "name": "甲"}) == "甲"
    #: 非人物行：分布桶用 x、词云用 word、日历格用 label。
    assert _row_key({"x": "03 点"}) == "03 点"
    assert _row_key({"word": "梗"}) == "梗"


def test_apply_cells_work_on_anonymised_rows() -> None:
    """匿名档下 sender_key 是空串，cells 仍要能按假名改到那一格。"""

    report = {
        "meta": {},
        "blocks": {
            "version": 1,
            "order": [COUNT],
            "items": {
                COUNT: {
                    "id": COUNT,
                    "name": "按消息条数",
                    "prim": "rank",
                    "payload": {
                        "prim": "rank",
                        "unit": "条",
                        "rows": [
                            {"rank": 1, "key": "群友 01", "sender_key": "", "uin": "", "name": "群友 01", "value": 9},
                            {"rank": 2, "key": "群友 02", "sender_key": "", "uin": "", "name": "群友 02", "value": 5},
                        ],
                    },
                }
            },
            "errors": {},
        },
    }
    plan = normalize_plan({"blocks": [{"key": COUNT, "cells": {"群友 02": {"name": "老王"}}}]})
    rows = _rows_of(apply_plan(report, plan), COUNT)
    assert rows[1]["name"] == "老王"
    assert rows[0]["name"] == "群友 01"


def test_apply_drop_and_pin_work_on_anonymised_rows() -> None:
    report = {
        "meta": {},
        "blocks": {
            "version": 1,
            "order": [COUNT],
            "items": {
                COUNT: {
                    "id": COUNT,
                    "name": "按消息条数",
                    "prim": "rank",
                    "payload": {
                        "prim": "rank",
                        "unit": "条",
                        "rows": [
                            {"rank": 1, "key": "群友 01", "sender_key": "", "uin": "", "name": "群友 01"},
                            {"rank": 2, "key": "群友 02", "sender_key": "", "uin": "", "name": "群友 02"},
                            {"rank": 3, "key": "群友 03", "sender_key": "", "uin": "", "name": "群友 03"},
                        ],
                    },
                }
            },
            "errors": {},
        },
    }
    plan = normalize_plan(
        {"blocks": [{"key": COUNT, "drop": ["群友 01"], "pin": ["群友 03"]}]}
    )
    rows = _rows_of(apply_plan(report, plan), COUNT)
    assert [row["name"] for row in rows] == ["群友 03", "群友 02"]
    assert [row["rank"] for row in rows] == [1, 2]


def blocks_default_on(key: str) -> bool:
    """规格默认值（``blocks.default_on``）。"""

    from app.render import blocks as blocks_module

    return blocks_module.default_on(key)


def blocks_standard_items(template_id: str) -> List[str]:
    """模板的白名单集合。"""

    from app.render import templates as templates_module

    return list(templates_module.template_detail(template_id).get("standard_items") or ())


# --------------------------------------------------------------- 两种模式

#: 真实模板（templates/emoji 已随仓库发布，读得到）。用它而不是造假 manifest，
#: 因为模式展开的全部意义就是「按模板自己的白名单算集合」。
REAL_TEMPLATE = "emoji"


def test_plan_mode_only_accepts_the_closed_set() -> None:
    """模式是闭集：认不出来的值一律当成「没写」，不报错也不猜。"""

    assert PLAN_MODES == (MODE_STANDARD, MODE_CUSTOM)
    assert plan_mode(None) == ""
    assert plan_mode({}) == ""
    assert plan_mode({"version": 2}) == ""
    assert plan_mode({"mode": "Standard"}) == MODE_STANDARD
    assert plan_mode({"mode": "CUSTOM"}) == MODE_CUSTOM
    assert plan_mode({"mode": "乱七八糟"}) == ""
    assert plan_mode({"mode": 3}) == ""


def test_plan_template_only_keeps_a_well_formed_id() -> None:
    """模板 id 会拼进文件路径，所以只留形状合规的那些。"""

    assert plan_template(None) == ""
    assert plan_template({}) == ""
    assert plan_template({"template": "emoji"}) == "emoji"
    assert plan_template({"template": "  emoji  "}) == "emoji"


def test_normalize_keeps_template_and_mode() -> None:
    """两个顶层字段要活下来 —— 丢了用户每次打开取舍页都得重选模板。"""

    plan = normalize_plan(
        {"version": 2, "template": "emoji", "mode": "standard", "blocks": []},
        [],
        [COUNT],
    )
    assert plan == {"version": 2, "template": "emoji", "mode": "standard"}


def test_normalize_drops_a_bad_template_id() -> None:
    """形状不合规的模板 id 直接丢，不写进 plan。"""

    plan = normalize_plan({"template": "../etc/passwd"}, [], [COUNT])
    assert plan == {"version": PLAN_VERSION}


def test_normalize_with_mode_keeps_on_equal_to_spec_default() -> None:
    """有 mode 时不做「空壳」过滤。

    自定义模式下「on 等于规格默认值」也可能是用户相对模板基线的显式选择
    （模板的 standard_items 与规格的 defaultOn 是两套口径），按规格默认值判空
    会把它误删，用户勾了等于没勾。
    """

    spec_default = blocks_default_on(COUNT)
    plan = normalize_plan(
        {"version": 2, "mode": "custom", "blocks": [{"key": COUNT, "on": spec_default}]},
        [],
        [COUNT],
    )
    assert plan["mode"] == MODE_CUSTOM
    assert plan["blocks"] == [{"key": COUNT, "on": spec_default}]


def test_mode_defaults_standard_uses_template_standard_items() -> None:
    """标准模式 = 模板 standard_items 定义的集合，别的项一律不进。"""

    known = ["group.profile", "msg.count", "word.pairs", "qa.seqGap"]
    out = mode_defaults(MODE_STANDARD, REAL_TEMPLATE, known)
    assert out["group.profile"] is True
    assert out["msg.count"] is True
    #: word.pairs 在这份模板的 unsupported 里 —— 明确拒绝，两种模式都是 False。
    assert out["word.pairs"] is False
    #: qa.seqGap 不在 standard_items 里 —— 标准模式不许自己把它加进去。
    assert out["qa.seqGap"] is False


def test_mode_defaults_custom_adds_fallback_items() -> None:
    """自定义模式 = standard_items ∪ 兜底 − unsupported。"""

    known = ["group.profile", "msg.count", "word.pairs", "qa.seqGap"]
    out = mode_defaults(MODE_CUSTOM, REAL_TEMPLATE, known)
    assert out["group.profile"] is True
    assert out["word.pairs"] is False
    #: 模板声明了 fallback，所以白名单之外的项在自定义模式下算兜底项。
    assert out["qa.seqGap"] is True


def test_mode_defaults_returns_empty_without_a_mode() -> None:
    """没有模式就不算缺省值 —— 那走 v2 的逐项覆写规矩。"""

    assert mode_defaults("", REAL_TEMPLATE, [COUNT]) == {}
    assert mode_defaults("bogus", REAL_TEMPLATE, [COUNT]) == {}


def test_mode_defaults_returns_empty_when_template_is_missing() -> None:
    """模板读不出来时返回空 dict，**不**退化成「全部关掉」。

    取舍页此时该报错 —— 静默全关会让用户以为模板把内容都吃了。
    """

    assert mode_defaults(MODE_STANDARD, "no-such-template", [COUNT]) == {}


def test_expand_plan_fills_in_mode_defaults() -> None:
    """展开只补没写过的项；写过的永远优先。"""

    known = ["group.profile", "msg.count", "qa.seqGap"]
    plan = {
        "version": 2,
        "template": REAL_TEMPLATE,
        "mode": MODE_CUSTOM,
        "blocks": [{"key": "qa.seqGap", "on": False, "title": "我关了"}],
    }
    out = expand_plan(plan, known)
    keys = {entry["key"]: entry for entry in out["blocks"]}
    #: 显式写过的 on 不能被模板缺省值覆盖。
    assert keys["qa.seqGap"] == {"key": "qa.seqGap", "on": False, "title": "我关了"}
    assert keys["group.profile"]["on"] is True
    assert keys["msg.count"]["on"] is True


def test_expand_plan_leaves_a_plan_without_mode_alone() -> None:
    """没有 mode 的 plan 原样返回（v2 的逐项覆写规矩）。"""

    plan = {"version": 2, "blocks": [{"key": COUNT, "on": True}]}
    assert expand_plan(plan, [COUNT]) == plan


def test_expand_plan_standard_mode_turns_off_everything_else() -> None:
    """标准模式：模板没点名的项被显式关掉，点名的开。"""

    known = ["group.profile", "msg.count", "qa.seqGap"]
    plan = {"version": 2, "template": REAL_TEMPLATE, "mode": MODE_STANDARD}
    out = expand_plan(plan, known)
    keys = {entry["key"]: entry["on"] for entry in out["blocks"]}
    assert keys["group.profile"] is True
    assert keys["msg.count"] is True
    assert keys["qa.seqGap"] is False


def test_apply_plan_expands_the_mode_before_applying() -> None:
    """apply_plan 端到端：标准模式把模板外的项从报告里去掉。

    报告里故意混进一个模板**没点名**的项（``qa.seqGap``），标准模式必须把它
    摘掉 —— 否则「标准模式 = 模板 standard_items」这条就是空话。
    """

    report = _report_with_extra(OUTSIDE)
    plan = {"version": 2, "template": REAL_TEMPLATE, "mode": MODE_STANDARD}
    out = apply_plan(report, plan)
    kept = set(out["blocks"]["items"])
    assert OUTSIDE not in kept
    assert kept <= set(blocks_standard_items(REAL_TEMPLATE))
    assert len(kept) < len(report["blocks"]["items"])


def test_apply_plan_custom_mode_keeps_fallback_items() -> None:
    """自定义模式：同一个模板外项因为走兜底而留下来。"""

    report = _report_with_extra(OUTSIDE)
    plan = {"version": 2, "template": REAL_TEMPLATE, "mode": MODE_CUSTOM}
    out = apply_plan(report, plan)
    assert OUTSIDE in set(out["blocks"]["items"])


def test_apply_plan_without_mode_is_unchanged() -> None:
    """没有 mode 时行为与 v2 完全一致（同对象返回）。"""

    report = _report()
    assert apply_plan(report, None) is report
    assert apply_plan(report, {"version": 2}) is report


# --------------------------------------------------------------- 模块化编辑器（§5.3）

#: 一屏最少要两个字段：id 与 blocks。别的都是可选的「长相」。
PAGE_HEAD = {"id": "cover", "blocks": [COUNT]}


def test_plan_pages_reads_the_whole_row() -> None:
    """四个字段全部读出来，且 weight 收成 int。"""

    out = plan_pages({"pages": [dict(PAGE_HEAD, columns=3, weight=7, label="封面")]})
    assert out == [{"id": "cover", "blocks": [COUNT], "columns": 3, "weight": 7, "label": "封面"}]


def test_plan_pages_keeps_unknown_blocks() -> None:
    """块清单是纯排版，认不出来的块**保留原文**。

    编辑器可能在候选包还没读到的时候就把屏改好；真正的「这块有没有数据」由
    渲染端按 blockAvailable 判，后端不该在这里替它删。
    """

    out = plan_pages({"pages": [{"id": "cover", "blocks": ["msg.count", "不存在.的块"]}]})
    assert out[0]["blocks"] == ["msg.count", "不存在.的块"]


def test_plan_pages_drops_ids_that_are_not_shaped_like_a_scene() -> None:
    """id 会被拼进 DOM id，形状不合规的一律丢；重复的只留第一屏。"""

    out = plan_pages(
        {
            "pages": [
                {"id": "Cover", "blocks": []},
                {"id": "有中文", "blocks": []},
                {"id": "cover", "blocks": [COUNT]},
                {"id": "cover", "blocks": [NIGHT]},
            ]
        }
    )
    assert [row["id"] for row in out] == ["cover"]
    assert out[0]["blocks"] == [COUNT]


def test_plan_pages_dedups_blocks_and_caps_them() -> None:
    """屏内块去重、上限 MAX_PAGE_BLOCKS；屏数上限 MAX_PAGES。"""

    blocks = [COUNT] * 3 + [str(i) for i in range(MAX_PAGE_BLOCKS + 5)]
    row = plan_pages({"pages": [{"id": "cover", "blocks": blocks}]})[0]
    assert len(row["blocks"]) == MAX_PAGE_BLOCKS
    assert row["blocks"][0] == COUNT

    many = [{"id": "s%d" % i, "blocks": []} for i in range(MAX_PAGES + 10)]
    assert len(plan_pages({"pages": many})) == MAX_PAGES


def test_plan_pages_only_accepts_a_legal_column_count() -> None:
    """列数只认 1–MAX_PAGE_COLUMNS 的整数，别的当没写（渲染端自己兜底成 1）。"""

    for bad in (0, MAX_PAGE_COLUMNS + 1, True, "3", 2.5):
        row = plan_pages({"pages": [dict(PAGE_HEAD, columns=bad)]})[0]
        assert "columns" not in row, bad


def test_plan_pages_empty_list_is_not_the_same_as_absent() -> None:
    """空数组 = 用户把屏全删了，是显式状态；返回空列表而不是 None。"""

    assert plan_pages({"pages": []}) == []
    assert plan_pages({}) == []
    assert plan_pages(None) == []


def test_normalize_keeps_pages_only_when_the_key_was_given() -> None:
    """按「有没有给这个键」判，不按长度判 —— 删光所有屏也要落盘。"""

    with_pages = normalize_plan({"version": 2, "pages": [dict(PAGE_HEAD)]}, [], [COUNT])
    assert with_pages["pages"] == [{"id": "cover", "blocks": [COUNT]}]

    emptied = normalize_plan({"version": 2, "pages": []}, [], [COUNT])
    assert emptied == {"version": 2, "pages": []}

    without = normalize_plan({"version": 2}, [], [COUNT])
    assert "pages" not in without


def test_normalize_pages_does_not_survive_a_broken_shape() -> None:
    """pages 给了但不是数组 → 当成空列表（不是「没写」）。"""

    plan = normalize_plan({"version": 2, "pages": "不是数组"}, [], [COUNT])
    assert plan["pages"] == []


def test_page_id_re_is_the_one_the_editor_uses() -> None:
    """前后端同一个形状：小写字母开头、字母数字与连字符、不超过 32 位。"""

    assert PAGE_ID_RE.pattern == r"^[a-z][a-z0-9-]{0,31}$"

def test_plan_pages_keeps_spans() -> None:
    """占比是 PLAN-SELECT §2.2 的可选契约：给了就原样留下来。

    没说占比的块不补默认值 —— 缺省就是 1 列，写出来只是噪音，还会让老 plan 的
    输出多一个键（老 plan 必须逐字节不变）。
    """

    row = plan_pages(
        {
            "pages": [
                dict(PAGE_HEAD, blocks=[COUNT, NIGHT, CHAIN], columns=3, spans={COUNT: 3, NIGHT: 2})
            ]
        }
    )[0]
    assert row["spans"] == {COUNT: 3, NIGHT: 2}

    #: span = 1 是显式写的「就一列」，与「没写」在语义上等价，但用户给了就留着。
    one = plan_pages({"pages": [dict(PAGE_HEAD, spans={COUNT: 1})]})[0]
    assert one["spans"] == {COUNT: 1}


def test_spans_cannot_exceed_columns() -> None:
    """span 落在 1..columns 之外一律丢；整屏没有合法占比时不写这个键。

    列数没写 / 不合法时按 1 列算 —— 那时只有 span = 1 站得住，与「没写列数就排
    1 列」的渲染行为一致。bool 不算 int（Python 里 True 就是 1）。
    """

    over = plan_pages({"pages": [dict(PAGE_HEAD, columns=2, spans={COUNT: 3})]})[0]
    assert "spans" not in over

    #: 越界的那条丢掉，合法的邻居留着 —— 不因为是同一屏就连坐。
    mixed = plan_pages(
        {
            "pages": [
                dict(
                    PAGE_HEAD,
                    blocks=[COUNT, NIGHT],
                    columns=2,
                    spans={COUNT: 2, NIGHT: 7},
                )
            ]
        }
    )[0]
    assert mixed["spans"] == {COUNT: 2}

    for bad in (0, -1, MAX_PAGE_COLUMNS + 1, True, "2", 2.5):
        row = plan_pages({"pages": [dict(PAGE_HEAD, columns=2, spans={COUNT: bad})]})[0]
        assert "spans" not in row, bad

    #: 没写列数（= 1 列）时 span = 2 站不住，但 span = 1 还在。
    implicit = plan_pages({"pages": [dict(PAGE_HEAD, spans={COUNT: 2})]})[0]
    assert "spans" not in implicit
    kept = plan_pages({"pages": [dict(PAGE_HEAD, spans={COUNT: 1})]})[0]
    assert kept["spans"] == {COUNT: 1}


def test_spans_drops_unknown_blocks() -> None:
    """占比的 key 必须真的在这一屏的 blocks 里 —— 块被删了，占比自然失效。

    这里与「块清单保留原文」不同：块清单是纯排版、认不出来的先留着，而占比是
    对**这一屏已有块**的修饰，指不到块就没意义（渲染端也只会按 blockId 取）。
    """

    row = plan_pages(
        {
            "pages": [
                dict(
                    PAGE_HEAD,
                    blocks=[COUNT, NIGHT],
                    columns=2,
                    spans={COUNT: 2, "不存在.的块": 2, "": 1},
                )
            ]
        }
    )[0]
    assert row["spans"] == {COUNT: 2}

    #: 全都指不到块 → 整个键不落（不是留一个空 dict）。
    none = plan_pages({"pages": [dict(PAGE_HEAD, columns=2, spans={"zzz": 2})]})[0]
    assert "spans" not in none

    #: spans 不是 Mapping 时当没写。
    for junk in ([], "2", 3, None):
        assert "spans" not in plan_pages({"pages": [dict(PAGE_HEAD, spans=junk)]})[0], junk


def test_spans_survive_roundtrip(tmp_path: Path) -> None:
    """裁形 → 落盘 → 读回，占比一个字节都不丢。

    这条盯的是「前端能存、后端读丢」那类静默丢字段：normalize_plan 只要把 spans
    漏掉，用户在编辑器里拖过的宽度下次打开就没了，而且不报错。
    """

    pages = [
        dict(PAGE_HEAD, blocks=[COUNT, NIGHT], columns=3, spans={COUNT: 3, NIGHT: 2}),
        {"id": "detail", "blocks": [CHAIN], "spans": {CHAIN: 1}},
    ]
    plan = normalize_plan({"version": 2, "pages": pages}, [], [COUNT, NIGHT, CHAIN])
    assert plan["pages"][0]["spans"] == {COUNT: 3, NIGHT: 2}
    assert plan["pages"][1]["spans"] == {CHAIN: 1}

    root = tmp_path / "plans"
    write_plan(root, "rid", plan)
    assert read_plan(root, "rid") == plan


# --------------------------------------------------------------- 逐模块配置（§2.3）


def test_plan_pages_keeps_specs() -> None:
    """逐模块配置是 PLAN-SELECT §2.3 的可选契约：给了就原样留下来。

    渲染端目前只消费 unit（primitives.js 的 unitOf），title 一起带着是为了将来
    不必再加一次契约。没说配置的块不补默认值 —— 缺省就是块自带的值。
    """

    row = plan_pages(
        {
            "pages": [
                dict(
                    PAGE_HEAD,
                    blocks=[COUNT, NIGHT],
                    specs={COUNT: {"unit": "条", "title": "总消息数"}},
                )
            ]
        }
    )[0]
    assert row["specs"] == {COUNT: {"unit": "条", "title": "总消息数"}}

    #: 只给一个字段也行；另一个字段不补空串。
    one = plan_pages({"pages": [dict(PAGE_HEAD, specs={COUNT: {"unit": "次"}})]})[0]
    assert one["specs"] == {COUNT: {"unit": "次"}}


def test_specs_drops_unknown_blocks() -> None:
    """配置的 key 必须真的在这一屏的 blocks 里 —— 块被删了，配置自然失效。

    与「块清单保留原文」不同：块清单是纯排版、认不出来的先留着，而逐模块配置
    是对**这一屏已有块**的修饰，指不到块就没意义（渲染端也只按 blockId 取）。
    整屏一个都指不到时不落这个键（不是留一个空 dict）。
    """

    row = plan_pages(
        {
            "pages": [
                dict(
                    PAGE_HEAD,
                    blocks=[COUNT, NIGHT],
                    specs={
                        COUNT: {"unit": "条"},
                        "不存在.的块": {"unit": "条"},
                        "": {"unit": "条"},
                    },
                )
            ]
        }
    )[0]
    assert row["specs"] == {COUNT: {"unit": "条"}}

    none = plan_pages({"pages": [dict(PAGE_HEAD, specs={"zzz": {"unit": "条"}})]})[0]
    assert "specs" not in none


def test_specs_drops_empty_values_and_wrong_types() -> None:
    """空值与错误类型都丢掉；一条裁完什么都不剩就整条丢，整屏为空则不落键。

    这一条盯的是「存进去一个空壳、渲染端拿它盖掉块自带的值」那类事故：specs 空
    字符串必须当没写，而不是当「覆写成空」。
    """

    for junk in ({}, {"unit": ""}, {"unit": "   "}, {"unit": None}, {"unit": 5}):
        row = plan_pages({"pages": [dict(PAGE_HEAD, specs={COUNT: junk})]})[0]
        assert "specs" not in row, junk

    #: unit 坏但 title 好 → 只留 title，不整条丢。
    partial = plan_pages(
        {"pages": [dict(PAGE_HEAD, specs={COUNT: {"unit": 5, "title": "总消息数"}})]}
    )[0]
    assert partial["specs"] == {COUNT: {"title": "总消息数"}}

    #: 不认识的字段一律丢（渲染端只认 unit / title）。
    extra = plan_pages(
        {"pages": [dict(PAGE_HEAD, specs={COUNT: {"unit": "条", "limits": {"a": 1}}})]}
    )[0]
    assert extra["specs"] == {COUNT: {"unit": "条"}}

    #: specs 不是 Mapping（数组 / 字符串 / 数字 / None）时当没写。
    for junk in ([], [{"unit": "条"}], "条", 3, None):
        assert "specs" not in plan_pages({"pages": [dict(PAGE_HEAD, specs=junk)]})[0], junk

    #: 单条文本截到上限，且收首尾空白。
    long = "字" * 100
    capped = plan_pages({"pages": [dict(PAGE_HEAD, specs={COUNT: {"unit": " " + long + " "}})]})[0]
    assert len(capped["specs"][COUNT]["unit"]) == 60
    assert capped["specs"][COUNT]["unit"] == "字" * 60


def test_specs_survive_roundtrip(tmp_path: Path) -> None:
    """裁形 → 落盘 → 读回，逐模块配置一个字节都不丢。

    这条盯的是「前端能存、后端读丢」那类静默丢字段：plan_pages 只要把 specs 漏
    掉，用户在编辑器里配的单位下次打开就没了，而且不报错。
    """

    pages = [
        dict(
            PAGE_HEAD,
            blocks=[COUNT, NIGHT],
            specs={COUNT: {"unit": "条", "title": "总消息数"}, NIGHT: {"unit": "次"}},
        ),
        {"id": "detail", "blocks": [CHAIN], "specs": {CHAIN: {"title": "接龙"}}},
    ]
    plan = normalize_plan({"version": 2, "pages": pages}, [], [COUNT, NIGHT, CHAIN])
    assert plan["pages"][0]["specs"] == {
        COUNT: {"unit": "条", "title": "总消息数"},
        NIGHT: {"unit": "次"},
    }
    assert plan["pages"][1]["specs"] == {CHAIN: {"title": "接龙"}}

    root = tmp_path / "plans"
    write_plan(root, "rid", plan)
    assert read_plan(root, "rid") == plan

    #: 没有 specs 的老 plan 读回来也不能凭空多出这个键。
    plain = normalize_plan({"version": 2, "pages": [PAGE_HEAD]}, [], [COUNT])
    assert "specs" not in plain["pages"][0]
