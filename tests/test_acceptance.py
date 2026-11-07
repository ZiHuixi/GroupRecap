# -*- coding: utf-8 -*-
"""契约第 7 章「验收标准」的逐条落点（docs/THEME-CONTRACT.md:664-673）。

第 1 / 2 / 3 条验的是**主题本身**（engine.js 行数、极简主题、两份 app.js 无相同行），
靠 tools/check_theme.py 与人工核对，不是单测能表达的，放在 tests/test_themes.py
与验收记录里。这个文件承接第 4 – 8 条：它们都能用版式引擎的纯函数验证。

夹具是**合成主题**，不读 templates/ 下的真实主题 —— 真主题随版本改，
验收标准不该跟着它一起抖（与 test_layout.py 同一条理由）。
"""

from __future__ import annotations

import copy
import json
from typing import Any, Dict, List

from app.render import layout as layout_module


# --------------------------------------------------------------------------
# 夹具：三档齐全、带过渡与嵌套组的合成主题
# --------------------------------------------------------------------------


def items() -> Dict[str, Any]:
    return {
        "msg.count": {
            "prim": "rank",
            "payload": {
                "prim": "rank",
                "unit": "条",
                "rows": [
                    {"rank": 1, "key": "a", "name": "甲", "value": 9},
                    {"rank": 2, "key": "b", "name": "乙", "value": 5},
                ],
            },
        },
        "msg.chars": {
            "prim": "rank",
            "payload": {"prim": "rank", "rows": [{"rank": 1, "key": "c", "name": "丙", "value": 3}]},
        },
        "emoji.top": {
            "prim": "rank",
            "payload": {"prim": "rank", "rows": [{"rank": 1, "key": "e1", "name": "笑哭", "value": 7}]},
        },
        "face.top": {
            "prim": "rank",
            "payload": {"prim": "rank", "rows": [{"rank": 1, "key": "f1", "name": "狗头", "value": 4}]},
        },
        "word.cloud": {
            "prim": "cloud",
            "payload": {"prim": "cloud", "words": [{"key": "w", "label": "词", "value": 2}]},
        },
    }


ORDER: List[str] = ["msg.count", "msg.chars", "emoji.top", "face.top", "word.cloud"]


def manifest() -> Dict[str, Any]:
    return {
        "standard": 1,
        "id": "probe",
        "name": "探针主题",
        "layout": "book",
        "defaultTransition": "cut",
        "theme": {"accent": "#111111", "accent2": "#222222"},
        "transitions": {"cut": "硬切", "fade": "淡入", "rise": "上浮"},
        "backgrounds": {
            "split": {"tier": "half", "label": "二分"},
            "trio": {"tier": "third", "label": "三分"},
        },
        "modules": {
            "cover": {"tier": "full", "label": "封面", "uses": []},
            "rank_full": {"tier": "full", "label": "整屏榜", "uses": ["msg.count", "msg.chars"]},
            "rank_half": {
                "tier": "half",
                "label": "半屏榜",
                "uses": ["msg.count", "msg.chars"],
                "data": {"limit": 8},
            },
            "rank_third": {"tier": "third", "label": "三分榜", "uses": ["prim:rank"]},
            "cloud_half": {"tier": "half", "label": "半屏词云", "uses": ["prim:cloud"]},
            "src_half": {"tier": "half", "label": "换源榜", "uses": ["emoji.top", "face.top"]},
        },
        "groups": {
            "book": {
                "transition": "fade",
                "transitionOptions": True,
                "items": [
                    {"tier": "full", "module": "cover", "id": "cover"},
                    {"group": "part"},
                    {"tier": "full", "module": "rank_full", "id": "tail"},
                ],
            },
            "part": {
                "transition": "rise",
                "items": [
                    {
                        "tier": "half",
                        "background": "split",
                        "modules": ["rank_half", "cloud_half"],
                        "id": "two",
                    },
                    {"tier": "third", "background": "trio", "modules": ["rank_third"], "id": "three"},
                ],
            },
        },
    }


def _scene(result: Dict[str, Any], screen_id: str) -> Dict[str, Any]:
    for scene in result["scenes"]:
        if scene["id"] == screen_id:
            return scene
    raise AssertionError("没有 id 为「%s」的屏，实际有 %r" % (screen_id, [s["id"] for s in result["scenes"]]))


# --------------------------------------------------------------------------
# §7.4  half 内容模块拖进 full 屏被拒绝，给出明确原因
# --------------------------------------------------------------------------


def test_7_4_half_module_in_a_full_screen_is_rejected_with_a_reason() -> None:
    """档位不匹配直接拒绝并说清原因 —— 不偷偷降级、不塞进槽里。"""

    theme = manifest()
    theme["groups"]["part"]["items"] = [
        {"tier": "full", "module": "rank_half", "id": "bad"},
    ]
    result = layout_module.build(theme, None, items(), ORDER)

    assert [issue["code"] for issue in result["issues"]] == ["tier"]
    assert "half 档模块" in result["issues"][0]["message"]
    assert "放不进 full 屏" in result["issues"][0]["message"]
    #: 被拒的那一屏不能照样画出来。
    assert all(m["module"] != "rank_half" for scene in result["scenes"] for m in scene["modules"])


# --------------------------------------------------------------------------
# §7.5 往默认版式中间插子组：子组内过渡保留，两处接缝走默认过渡
# --------------------------------------------------------------------------


def test_7_5_inserting_a_subgroup_keeps_its_inner_transition_and_reseams_the_edges() -> None:
    """子组内部两屏之间用子组的过渡；进、出两处接缝都回落到 defaultTransition。"""

    theme = manifest()
    theme["groups"]["book"]["items"] = [
        {"tier": "full", "module": "cover", "id": "cover"},
        {"group": "part"},
        {"group": "extra"},
        {"tier": "full", "module": "rank_full", "id": "tail"},
    ]
    theme["groups"]["extra"] = {
        "transition": "rise",
        "items": [
            {"tier": "half", "background": "split", "modules": ["rank_half"], "id": "x1"},
            {"tier": "half", "background": "split", "modules": ["cloud_half"], "id": "x2"},
        ],
    }
    result = layout_module.build(theme, None, items(), ORDER)

    assert [scene["id"] for scene in result["scenes"]] == [
        "cover", "two", "three", "x1", "x2", "tail",
    ]
    #: 子组内部：x2 挨着 x1，同一个 extra 组，用 extra 的 rise。
    assert _scene(result, "x2")["transition"] == "rise"
    #: 进入子组的接缝（three -> x1 跨组）：默认 cut。
    assert _scene(result, "x1")["transition"] == "cut"
    #: 离开子组的接缝（x2 -> tail 跨组）：默认 cut。
    assert _scene(result, "tail")["transition"] == "cut"


# --------------------------------------------------------------------------
# §7.6  default 模式改 limit，不切 custom，重开仍在；主题升级后新屏自动出现
# --------------------------------------------------------------------------


def test_7_6_a_limit_override_survives_a_save_load_roundtrip() -> None:
    """override 存盘再读回来，改的 limit 还在，而且**没有**被迫切成 custom。"""

    theme = manifest()
    plan = {
        "version": 3,
        "theme": "probe",
        "mode": "default",
        "overrides": {"two.0": {"data": {"limit": 1}}},
    }

    first = layout_module.build(theme, plan, items(), ORDER)
    instance = _scene(first, "two")["modules"][0]
    assert instance["ops"]["limit"] == 1
    #: 改了 limit 画面就得跟着变，不能只记 ops。
    assert len(instance["payload"]["rows"]) == 1

    #: 等价于「存盘再重开」：走一遍 normalize 再建一次。
    reloaded = layout_module.normalize_plan(plan, "probe")
    assert reloaded["mode"] == "default"
    again = layout_module.build(theme, reloaded, items(), ORDER)
    assert _scene(again, "two")["modules"][0]["ops"]["limit"] == 1


def test_7_6_a_theme_upgrade_adds_new_screens_without_losing_overrides() -> None:
    """主题升级（默认版式里多一屏）后：新屏自动出现，旧 override 照旧生效。"""

    theme = manifest()
    plan = {
        "version": 3,
        "theme": "probe",
        "mode": "default",
        "overrides": {"two.0": {"data": {"limit": 1}}},
    }

    upgraded = copy.deepcopy(theme)
    upgraded["groups"]["part"]["items"].append(
        {"tier": "half", "background": "split", "modules": ["cloud_half"], "id": "newbie"}
    )
    result = layout_module.build(upgraded, plan, items(), ORDER)

    ids = [scene["id"] for scene in result["scenes"]]
    assert "newbie" in ids
    assert ids[:2] == ["cover", "two"]
    assert _scene(result, "two")["modules"][0]["ops"]["limit"] == 1
    assert result["issues"] == []


# --------------------------------------------------------------------------
# §7.7  同一个 top-rank 模块，source 从 emoji.top 换成 face.top：画法不变、数据变
# --------------------------------------------------------------------------


def test_7_7_switching_the_source_keeps_the_drawing_and_changes_the_numbers() -> None:
    """「用哪一项」换掉之后：模块还是那个模块、原语还是那个原语，只是数据换了。"""

    theme = manifest()
    theme["groups"]["part"]["items"] = [
        {"tier": "half", "background": "split", "modules": ["src_half"], "id": "sw"},
    ]

    before = _scene(layout_module.build(theme, None, items(), ORDER), "sw")["modules"][0]
    assert before["source"] == "emoji.top"

    plan = {
        "version": 3,
        "theme": "probe",
        "mode": "default",
        "overrides": {"sw": {"source": "face.top"}},
    }
    after = _scene(layout_module.build(theme, plan, items(), ORDER), "sw")["modules"][0]

    assert after["source"] == "face.top"
    assert after["module"] == before["module"]
    #: 画法 = payload 的原语名，换源不能连画法一起换掉。
    assert after["payload"]["prim"] == before["payload"]["prim"]
    assert [row["key"] for row in after["payload"]["rows"]] == ["f1"]


# --------------------------------------------------------------------------
# §7.8  custom 版式存盘后重开，结构逐字节相同
# --------------------------------------------------------------------------


def test_7_8_a_custom_plan_round_trips_byte_for_byte() -> None:
    """custom 模式存完整树：规范化两遍必须产出同一串字节（否则重开就漂）。"""

    custom = {
        "version": 3,
        "theme": "probe",
        "mode": "custom",
        "items": [
            {"tier": "full", "module": "cover", "id": "c1"},
            {
                "group": "part",
                "items": [
                    {"tier": "half", "background": "split", "modules": ["rank_half"], "id": "c0"},
                ],
            },
            {
                "tier": "full",
                "module": "rank_full",
                "id": "c2",
                "source": "msg.chars",
                "data": {"limit": 2},
            },
            {
                "tier": "half",
                "background": "split",
                "id": "c3",
                "modules": [
                    {"module": "rank_half", "source": "msg.count", "data": {"limit": 1}},
                    {"module": "cloud_half"},
                ],
            },
        ],
    }

    once = layout_module.normalize_plan(custom, "probe")
    first = json.dumps(once, sort_keys=True, ensure_ascii=False)
    twice = layout_module.normalize_plan(json.loads(first), "probe")
    second = json.dumps(twice, sort_keys=True, ensure_ascii=False)

    assert first == second
    assert once["mode"] == "custom"


def test_7_8_a_restored_custom_plan_still_builds_every_screen() -> None:
    """逐字节相同还不够 —— 重建出来的树也得是用户当初那四屏。"""

    custom = {
        "version": 3,
        "theme": "probe",
        "mode": "custom",
        "items": [
            {"tier": "full", "module": "cover", "id": "c1"},
            {
                "group": "part",
                "items": [
                    {"tier": "half", "background": "split", "modules": ["rank_half"], "id": "c0"},
                ],
            },
            {
                "tier": "full",
                "module": "rank_full",
                "id": "c2",
                "source": "msg.chars",
                "data": {"limit": 2},
            },
            {
                "tier": "half",
                "background": "split",
                "id": "c3",
                "modules": [
                    {"module": "rank_half", "source": "msg.count", "data": {"limit": 1}},
                    {"module": "cloud_half"},
                ],
            },
        ],
    }
    theme = manifest()
    theme["groups"]["book"]["items"] = [{"tier": "full", "module": "cover", "id": "cover"}]

    plan = layout_module.normalize_plan(custom, "probe")
    result = layout_module.build(theme, plan, items(), ORDER)

    assert [scene["id"] for scene in result["scenes"]] == ["c1", "c0", "c2", "c3"]
    assert _scene(result, "c2")["modules"][0]["source"] == "msg.chars"
    #: custom 里内联的 data 也要真的重算 payload。
    assert len(_scene(result, "c2")["modules"][0]["payload"]["rows"]) == 1
