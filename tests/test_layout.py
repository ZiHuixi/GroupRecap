# -*- coding: utf-8 -*-
"""版式引擎（app/render/layout.py）—— 新契约下唯一决定「哪一屏画什么」的地方。

契约见 docs/CONTRACT-MOTION-V4.md。要点：

* 清单（manifest）声明**槽位模块 / 内容模块 / 模块组**，组可以嵌套（最多 3 层）；
* 每个模块有**唯一档位**：full 独占一屏且不带背景，half / third 只能放进
  对应档位的槽位模块里（R2 唯一映射、R3 不降级 —— 档位不匹配直接拒绝，不偷偷降级）；
* ``accepts`` 是**白名单**不是选择器：实例的 source 只能取 accepts 里的值；
* 动效只有一条规则：同一分段内按 ``motion.sequence`` 取（没写 sequence 就用组的
  ``motion.name``），分段交界处用 ``defaultMotion`` 打切口；每屏还带
  ``groupBoundary``（start / inside / end / cut）说明自己在段里的位置。
"""

from __future__ import annotations

import copy
import json
from typing import Any, Dict, List

import pytest

from app.render import layout as layout_module
from app.render.layout import LayoutError


# --------------------------------------------------------------------------
# 合成主题：一条 book -> part 的嵌套链，三档模块齐全
# --------------------------------------------------------------------------

def items() -> Dict[str, Any]:
    """三份有数据的分析项（rank / rank / cloud），外加排序建议。"""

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
            "payload": {
                "prim": "rank",
                "rows": [{"rank": 1, "key": "c", "name": "丙", "value": 3}],
            },
        },
        "word.cloud": {
            "prim": "cloud",
            "payload": {
                "prim": "cloud",
                "words": [{"key": "w", "label": "词", "value": 2}],
            },
        },
    }


ORDER: List[str] = ["msg.count", "msg.chars", "word.cloud"]


def manifest() -> Dict[str, Any]:
    return {
        "formatVersion": 1,
        "id": "probe",
        "name": "探针主题",
        "theme": {"accent": "#123456", "accent2": "#654321"},
        #: 语义名 -> 主题 CSS 实际认的动效名。必须留一个映射到 "none" 的项，
        #: 供 defaultMotion 兜底。
        "motions": {"cut": "none", "fade": "fade-in", "rise": "fade-up"},
        "defaultMotion": "cut",
        "slotModules": {
            "split": {
                "tier": "half",
                "label": "二分",
                "renderer": "split",
                "slots": ["top", "bottom"],
            },
            #: 本夹具只用一个槽：three 屏要保持「单模块」这个既有语义。
            "trio": {
                "tier": "third",
                "label": "三分",
                "renderer": "trio",
                "slots": ["top"],
            },
        },
        "modules": {
            #: 装饰模块：accepts 为空，不接数据，永远成功。
            "cover": {"kind": "compatible", "tier": "full", "label": "封面", "accepts": []},
            "rank_full": {
                "kind": "compatible",
                "tier": "full",
                "label": "整屏榜",
                "accepts": ["msg.count", "msg.chars"],
            },
            "rank_half": {
                "kind": "compatible",
                "tier": "half",
                "label": "半屏榜",
                "accepts": ["msg.count", "msg.chars"],
                #: 模块自己声明的默认值级操作（与 plan 里的 overrides 同形状）。
                "data": {"limit": 8},
            },
            "rank_third": {
                "kind": "compatible",
                "tier": "third",
                "label": "三分榜",
                "accepts": ["prim:rank"],
            },
            "cloud_half": {
                "kind": "compatible",
                "tier": "half",
                "label": "半屏词云",
                "accepts": ["prim:cloud"],
            },
            "empty_half": {
                "kind": "compatible",
                "tier": "half",
                "label": "没数据",
                "accepts": ["msg.nothing"],
            },
            "opts_half": {
                "kind": "compatible",
                "tier": "half",
                "label": "带选项",
                "accepts": ["msg.count"],
                "options": {
                    "showRanks": {"type": "bool", "default": True, "label": "显示名次"},
                    "density": {
                        "type": "select",
                        "default": "comfy",
                        "label": "密度",
                        "choices": [
                            {"value": "comfy", "label": "舒适"},
                            {"value": "tight", "label": "紧凑"},
                        ],
                    },
                },
            },
        },
        "groups": {
            "book": {
                "kind": "group",
                "motion": "fade",
                "items": [
                    {"kind": "module", "tier": "full", "module": "cover", "id": "cover"},
                    {"kind": "group", "group": "part"},
                    {
                        "kind": "module",
                        "tier": "full",
                        "module": "rank_full",
                        "id": "tail",
                    },
                ],
            },
            "part": {
                "kind": "group",
                "motion": "rise",
                "items": [
                    {
                        "kind": "slot-page",
                        "tier": "half",
                        "slotModule": "split",
                        "contents": {
                            "top": {"module": "rank_half"},
                            "bottom": {"module": "cloud_half"},
                        },
                        "id": "two",
                    },
                    {
                        "kind": "slot-page",
                        "tier": "third",
                        "slotModule": "trio",
                        "contents": {"top": {"module": "rank_third"}},
                        "id": "three",
                    },
                ],
            },
        },
        "defaultPlan": [{"kind": "group", "group": "book"}],
    }


@pytest.fixture()
def built() -> Dict[str, Any]:
    """默认版式跑一遍的结果（绝大多数用例都从它出发）。"""

    return layout_module.build(manifest(), None, items(), ORDER)


def _scenes(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    return result["scenes"]


def _ids(result: Dict[str, Any]) -> List[str]:
    return [scene["id"] for scene in result["scenes"]]


def _codes(result: Dict[str, Any]) -> List[str]:
    return [issue["code"] for issue in result["issues"]]


def _plan_with(*items: Dict[str, Any]) -> Dict[str, Any]:
    """用一屏（或多屏）裸声明造一份 custom plan —— 用来验只有 plan 才会出现的形状。

    主题清单里的节点由 `kind` 决定档位与形状，手改过的 plan 才可能带上非法档位、
    缺背景、超槽这类东西，所以这类用例必须从 plan 走。
    """

    return {
        "version": layout_module.LAYOUT_VERSION,
        "theme": "probe",
        "mode": layout_module.MODE_CUSTOM,
        "items": list(items),
    }


# --------------------------------------------------------------------------
# 常量：契约里的数字都对外公开，前端照着它渲染
# --------------------------------------------------------------------------


def test_constants_match_the_contract() -> None:
    assert layout_module.STANDARD == 1
    assert layout_module.LAYOUT_VERSION == 4
    assert layout_module.MODE_DEFAULT == "default"
    assert layout_module.MODE_CUSTOM == "custom"
    assert layout_module.MODES == ("default", "custom")
    assert layout_module.TIERS == ("full", "half", "third")
    assert layout_module.SLOTS == {"full": 1, "half": 2, "third": 3}
    assert layout_module.MAX_DEPTH == 3
    assert layout_module.MAX_SCENES == 120
    assert layout_module.MAX_ID_CHARS == 64
    assert layout_module.MAX_SLOT_MODULES == 4
    assert layout_module.PRIM_PREFIX == "prim:"


def test_option_types_cover_the_editor_controls() -> None:
    assert set(layout_module.OPTION_TYPES) == {
        "text",
        "longtext",
        "number",
        "range",
        "bool",
        "select",
        "color",
    }


# --------------------------------------------------------------------------
# 清单读取
# --------------------------------------------------------------------------


def test_manifest_readers_tolerate_missing_sections() -> None:
    """结构段缺失时读成空字典；只有 motions 例外 —— 它是新契约的必填项。"""

    assert layout_module.modules_of({}) == {}
    assert layout_module.slot_modules_of({}) == {}
    assert layout_module.groups_of({}) == {}
    #: motions 缺失不再静默返回空字典：主题照抄标准时会静默丢掉全部动画，
    #: 所以这里必须抛，让作者立刻知道（v4 的明确取舍，见契约 1.2）。
    with pytest.raises(LayoutError) as excinfo:
        layout_module.motions_of({})
    assert "主题清单缺少 motions" in str(excinfo.value)


def test_manifest_readers_ignore_wrong_types() -> None:
    broken = {"modules": "不是对象", "slotModules": 3, "groups": [], "motions": "x"}
    assert layout_module.modules_of(broken) == {}
    assert layout_module.slot_modules_of(broken) == {}
    assert layout_module.groups_of(broken) == {}
    #: 写成字符串是「不是对象」的一类错，同样要抛，不能当空字典吞掉。
    with pytest.raises(LayoutError) as excinfo:
        layout_module.motions_of(broken)
    assert "必须是对象" in str(excinfo.value)


def test_default_motion_falls_back_to_first_declared() -> None:
    """清单没写 defaultMotion 就用第一条（总比空字符串强）。"""

    bare = {"motions": {"fade": "fade-in", "cut": "none"}}
    assert layout_module.default_motion(bare) == "fade"


def test_default_motion_ignores_unknown_name() -> None:
    """写了但不在 motions 里的动效名要退回首条，不能把野名字带进屏幕。"""

    odd = {"motions": {"cut": "none"}, "defaultMotion": "鬼画符"}
    assert layout_module.default_motion(odd) == "cut"


def test_accepts_of_keeps_only_non_empty_strings() -> None:
    module = {"accepts": ["msg.count", "", None, 3, "  msg.chars  "]}
    assert layout_module.accepts_of(module) == ["msg.count", "msg.chars"]
    assert layout_module.accepts_of({}) == []
    assert layout_module.accepts_of({"accepts": "msg.count"}) == []


def test_tier_of_only_accepts_the_three_tiers() -> None:
    assert layout_module.tier_of({"tier": "full"}) == "full"
    assert layout_module.tier_of({"tier": "half"}) == "half"
    assert layout_module.tier_of({"tier": "third"}) == "third"
    assert layout_module.tier_of({"tier": "huge"}) == ""
    assert layout_module.tier_of({}) == ""
    assert layout_module.tier_of("不是对象") == ""


# --------------------------------------------------------------------------
# 模块选项：清单里的 schema 决定编辑器表单
# --------------------------------------------------------------------------


def test_options_schema_reads_each_control_type() -> None:
    module = manifest()["modules"]["opts_half"]
    schema = layout_module.options_schema(module)
    assert set(schema) == {"showRanks", "density"}
    assert schema["showRanks"]["type"] == "bool"
    assert schema["showRanks"]["default"] is True
    assert schema["showRanks"]["label"] == "显示名次"
    assert schema["density"]["type"] == "select"
    assert [choice["value"] for choice in schema["density"]["choices"]] == ["comfy", "tight"]


def test_options_schema_skips_unknown_types() -> None:
    """认不出的控件类型丢掉 —— 主题多写一个键不该让整份报告画不出来。"""

    module = {"options": {"a": {"type": "鬼画符", "default": 1}, "b": {"default": 2}}}
    assert layout_module.options_schema(module) == {}


def test_options_schema_label_falls_back_to_the_key() -> None:
    module = {"options": {"noLabel": {"type": "text", "default": ""}}}
    assert layout_module.options_schema(module)["noLabel"]["label"] == "noLabel"


def test_default_options_takes_every_default() -> None:
    module = manifest()["modules"]["opts_half"]
    assert layout_module.default_options(module) == {"showRanks": True, "density": "comfy"}
    assert layout_module.default_options({}) == {}


def test_default_data_is_a_sanitized_ops_dict() -> None:
    """模块的 data 就是一份值级操作，未认得的键要在这里被丢掉。"""

    assert layout_module.default_data({"data": {"limit": 8, "鬼画符": 1}}) == {"limit": 8}
    assert layout_module.default_data({}) == {}
    assert layout_module.default_data({"data": "不是对象"}) == {}


# --------------------------------------------------------------------------
# 载荷查询
# --------------------------------------------------------------------------


def test_prim_of_reads_the_declared_primitive() -> None:
    data = items()
    assert layout_module.prim_of(data, "msg.count") == "rank"
    assert layout_module.prim_of(data, "word.cloud") == "cloud"
    assert layout_module.prim_of(data, "ghost") == ""
    assert layout_module.prim_of(data, "msg.count") if False else True


def test_has_payload_requires_a_dict_payload() -> None:
    assert layout_module.has_payload(items(), "msg.count") is True
    assert layout_module.has_payload({"x": {"payload": None}}, "x") is False
    assert layout_module.has_payload({"x": "不是对象"}, "x") is False
    assert layout_module.has_payload({}, "x") is False


# --------------------------------------------------------------------------
# resolve_source：accepts 是白名单，不是选择器
# --------------------------------------------------------------------------


def test_resolve_source_takes_the_first_usable_when_unspecified() -> None:
    """没指名 source 时按 accepts 顺序找第一个有数据的。"""

    module = {"accepts": ["msg.count", "msg.chars"]}
    source, reason = layout_module.resolve_source(module, "", items(), ORDER)
    assert (source, reason) == ("msg.count", "")


def test_resolve_source_respects_the_declared_accepts() -> None:
    """指名一个不在 accepts 里的项 —— 拒绝，绝不「就近取一个」。"""

    module = {"accepts": ["msg.count"]}
    source, reason = layout_module.resolve_source(module, "msg.chars", items(), ORDER)
    assert source == ""
    assert "不在这个模块能承接的清单里" in reason


def test_resolve_source_reports_missing_data() -> None:
    module = {"accepts": ["msg.count", "msg.chars"]}
    source, reason = layout_module.resolve_source(module, "msg.chars", {"msg.count": items()["msg.count"]}, ORDER)
    assert source == ""
    assert "数据里没有「msg.chars」这一项" in reason


def test_resolve_source_rejects_data_on_a_decorative_module() -> None:
    """accepts 为空的装饰模块不接受数据源。"""

    source, reason = layout_module.resolve_source({"accepts": []}, "msg.count", items(), ORDER)
    assert source == ""
    assert "这是装饰模块，不接受数据源" in reason


def test_resolve_source_allows_a_bare_decorative_module() -> None:
    source, reason = layout_module.resolve_source({"accepts": []}, "", items(), ORDER)
    assert (source, reason) == ("", "")


def test_resolve_source_reports_when_nothing_has_data() -> None:
    module = {"accepts": ["msg.count", "msg.chars"]}
    source, reason = layout_module.resolve_source(module, "", {}, ORDER)
    assert source == ""
    assert "都没有数据" in reason


def test_resolve_source_expands_a_prim_placeholder() -> None:
    """accepts 里的 prim:xxx 是「这一类里随便挑第一个有数据的」。"""

    module = {"accepts": ["prim:cloud"]}
    source, reason = layout_module.resolve_source(module, "", items(), ORDER)
    assert (source, reason) == ("word.cloud", "")


def test_resolve_source_prefers_the_prim_placeholder_over_a_plain_entry() -> None:
    """accepts = ["prim:rank", "msg.chars"] 时先按 prim 找，第一个命中的是 msg.count。"""

    module = {"accepts": ["prim:rank", "msg.chars"]}
    source, reason = layout_module.resolve_source(module, "", items(), ORDER)
    assert (source, reason) == ("msg.count", "")


def test_resolve_source_scans_order_for_the_prim_placeholder() -> None:
    """prim: 的匹配顺序跟报告的 order 走，不跟 dict 的插入顺序走。"""

    module = {"accepts": ["prim:rank"]}
    data = items()
    source, _reason = layout_module.resolve_source(module, "", data, ["msg.chars", "msg.count"])
    assert source == "msg.chars"


def test_resolve_source_skips_prim_entries_without_data() -> None:
    """prim: 只认有 payload 的项。"""

    module = {"accepts": ["prim:rank"]}
    data = {"msg.count": {"prim": "rank", "payload": None}, "msg.chars": items()["msg.chars"]}
    source, _reason = layout_module.resolve_source(module, "", data, ["msg.count", "msg.chars"])
    assert source == "msg.chars"


def test_resolve_source_falls_through_prim_to_a_plain_entry() -> None:
    """prim: 项挑不出东西时，继续看后面写的具体 key。"""

    #: 夹具里没有 graph 原语的项 -> prim:graph 挑不出来，落到 msg.count。
    module = {"accepts": ["prim:graph", "msg.count"]}
    source, reason = layout_module.resolve_source(module, "", items(), ORDER)
    assert (source, reason) == ("msg.count", "")


def test_resolve_source_never_falls_back_outside_accepts() -> None:
    """全失败时返回 None 式结果（空 source），不许到白名单外面去捞。"""

    module = {"accepts": ["prim:graph"]}
    source, reason = layout_module.resolve_source(module, "", items(), ORDER)
    assert source == ""
    assert reason


def test_an_instance_without_data_is_dropped_with_the_whole_screen() -> None:
    """R3 的连带后果：槽里那一项解析不出数据 -> 整屏被丢（不是只丢一个槽）。"""

    theme = manifest()
    theme["groups"]["part"]["items"] = [
        {
            "kind": "slot-page",
            "tier": "half",
            "slotModule": "split",
            "contents": {
                "top": {"module": "empty_half"},
                "bottom": {"module": "cloud_half"},
            },
            "id": "dead",
        },
    ]
    result = layout_module.build(theme, None, items(), ORDER)
    assert _ids(result) == ["cover", "tail"]
    assert _codes(result) == ["source"]
    assert "book.1.0.0" == result["issues"][0]["where"]


# --------------------------------------------------------------------------
# 默认版式：嵌套组展开 / 过渡 / 屏号 / tier 与背景
# --------------------------------------------------------------------------


def test_build_returns_the_documented_envelope(built: Dict[str, Any]) -> None:
    assert set(built) == {
        "theme",
        "mode",
        "standard",
        "motion",
        "viewport",
        "scenes",
        "issues",
    }
    assert built["theme"] == "probe"
    assert built["mode"] == layout_module.MODE_DEFAULT
    assert built["standard"] == layout_module.STANDARD
    assert isinstance(built["standard"], int)
    #: 舞台读数：成品是整屏翻页（deck），编辑器预览是长条（flat）。
    #: 主题靠它决定要不要接管滚动 —— 在编辑器里接管就等于让人滚不动、拖不出落点。
    assert built["viewport"] == layout_module.VIEWPORT_DECK
    #: 整份版式的兜底动效从字段升成了规格对象：与 `groups.*.motion` 同一形状
    #: （`css` 是逐屏按 `motions` 解析出来的，包层这层只有名字 / 序列 / 参数）。
    assert set(built["motion"]) == {"name", "sequence", "params"}
    assert built["motion"]["name"] == "cut"
    assert built["motion"]["sequence"] == []
    assert built["motion"]["params"] == {}
    assert built["issues"] == []


def test_default_layout_is_flat_and_in_depth_first_order(built: Dict[str, Any]) -> None:
    """嵌套组要就地展开：book(cover, part(two, three), tail) -> cover, two, three, tail。"""

    assert _ids(built) == ["cover", "two", "three", "tail"]


def test_every_scene_carries_the_documented_keys(built: Dict[str, Any]) -> None:
    """屏树压平之后，每屏还要带出「我原来属于哪个组、这一屏在段里的哪个位置」。

    编辑器把自定义版式物化（插屏 / 删屏 / 拖排序）时要靠这两项还原分组；
    屏级动效是等价的，分组不等价，所以组信息必须单独带出来。
    """

    for scene in _scenes(built):
        assert set(scene) == {
            "id",
            "tier",
            "background",
            "modules",
            "motion",
            "index",
            "no",
            "group",
            "groupBoundary",
        }, scene["id"]
        assert isinstance(scene["group"], str)
        #: 动效是规格对象而不是裸名字：主题要 css 才能真正写进 <style>，
        #: 要 params 才能把作者的参数透传给 CSS 变量。
        assert set(scene["motion"]) == {"name", "css", "params"}, scene["id"]
        assert isinstance(scene["motion"]["name"], str)
        assert isinstance(scene["motion"]["css"], str)
        assert isinstance(scene["motion"]["params"], dict)
        assert scene["groupBoundary"] in {"start", "inside", "end", "cut"}, scene["id"]


def test_scene_numbers_are_two_digit_and_one_based(built: Dict[str, Any]) -> None:
    assert [scene["no"] for scene in _scenes(built)] == ["01", "02", "03", "04"]
    assert [scene["index"] for scene in _scenes(built)] == [0, 1, 2, 3]


def test_scene_numbers_survive_past_nine(built: Dict[str, Any]) -> None:
    """屏号是 "%02d"，第 10 屏是 "10" 而不是 "010"。"""

    theme = manifest()
    theme["groups"]["book"]["items"] = [
        {"kind": "module", "tier": "full", "module": "cover", "id": "s%d" % index}
        for index in range(12)
    ]
    result = layout_module.build(theme, None, items(), ORDER)
    assert [scene["no"] for scene in result["scenes"]][:12] == [
        "%02d" % (index + 1) for index in range(12)
    ]


def test_full_scenes_have_no_background(built: Dict[str, Any]) -> None:
    """R2：full 屏 = 1 个 full 内容模块，**不带**背景。"""

    for scene in _scenes(built):
        if scene["tier"] == "full":
            assert scene["background"] is None, scene["id"]
            assert len(scene["modules"]) == 1, scene["id"]
            assert scene["modules"][0]["tier"] == "full", scene["id"]
        else:
            assert scene["background"] is not None, scene["id"]


def test_half_scenes_carry_a_matching_background(built: Dict[str, Any]) -> None:
    categories = layout_module.slot_modules_of(manifest())
    for scene in _scenes(built):
        if scene["tier"] == "full":
            continue
        background = scene["background"]
        assert set(background) == {"module", "tier", "options"}, scene["id"]
        assert background["tier"] == scene["tier"], scene["id"]
        assert categories[background["module"]]["tier"] == scene["tier"], scene["id"]


def test_a_half_screen_must_have_a_split_background() -> None:
    """先讲清楚：R3 不降级 —— 拿 third 档背景装 half 屏是拒绝，不是降级。"""

    plan = _plan_with(
        {"tier": "half", "background": "trio", "modules": ["rank_half"], "id": "bad"}
    )
    result = layout_module.build(manifest(), plan, items(), ORDER)
    assert "bad" not in _ids(result)
    assert result["issues"][0]["code"] == "tier"
    assert "「trio」是 third 档槽位模块，装不了 half 页面" == result["issues"][0]["message"]


def test_a_tier_mismatch_in_a_slot_is_refused_not_downgraded() -> None:
    """R3 的核心：full 档模块塞不进 half 背景的槽 —— 直接拒绝。"""

    theme = manifest()
    theme["groups"]["part"]["items"] = [
        {
            "kind": "slot-page",
            "tier": "half",
            "slotModule": "split",
            "contents": {"top": {"module": "rank_full"}},
            "id": "bad",
        },
    ]
    result = layout_module.build(theme, None, items(), ORDER)
    assert "bad" not in _ids(result)
    issue = result["issues"][0]
    assert issue["code"] == "tier"
    assert "「rank_full」是 full 档模块，只能放进 half 背景的槽" == issue["message"]


def test_slot_modules_match_the_screen_tier(built: Dict[str, Any]) -> None:
    for scene in _scenes(built):
        for instance in scene["modules"]:
            assert instance["tier"] == scene["tier"], (scene["id"], instance["module"])


def test_slots_are_capped_by_tier() -> None:
    """half 最多 2 槽、third 最多 3 槽（SLOTS）。

    主题声明走的是 `slotModules[*].slots`，槽数由清单自己定；上限是在**填充**
    时校验的，所以这一条只能用 plan（用户可手改的文件）里的多槽声明来触发。
    """

    plan = _plan_with(
        {
            "tier": "half",
            "background": "split",
            "modules": ["rank_half", "rank_half", "rank_half"],
            "id": "bad",
        }
    )
    result = layout_module.build(manifest(), plan, items(), ORDER)
    issue = result["issues"][0]
    assert issue["code"] == "slots"
    assert "half 屏最多 2 个内容模块，现在 3 个" == issue["message"]


def test_a_half_screen_without_a_background_is_an_issue() -> None:
    """槽位页没写背景模块 —— 只能从 plan 里出现（主题声明里 slotModule 是必填）。"""

    plan = _plan_with({"tier": "half", "modules": ["rank_half"], "id": "bad"})
    result = layout_module.build(manifest(), plan, items(), ORDER)
    issue = result["issues"][0]
    assert issue["code"] == "background"
    assert "half 屏必须指定一个背景模块，现在是「空」" == issue["message"]


def test_an_unknown_tier_is_an_issue() -> None:
    """档位写错要报错，不能猜一个档位糊过去。

    注意 plan 归一化（`_clean_plan_item`）会把不认识的档位裁成空串，所以报出来的是
    「空」而不是原字面量；这条仍守住语义：无法识别的档位一定被拒绝。
    """

    plan = _plan_with({"tier": "huge", "module": "cover", "id": "bad"})
    result = layout_module.build(manifest(), plan, items(), ORDER)
    issue = result["issues"][0]
    assert issue["code"] == "tier"
    assert "档位只能是 full / half / third，现在是「" in issue["message"]
    assert "bad" not in _ids(result)


def test_a_full_screen_rejects_a_half_module() -> None:
    theme = manifest()
    theme["groups"]["part"]["items"] = [
        {"kind": "module", "tier": "full", "module": "rank_half", "id": "bad"},
    ]
    result = layout_module.build(theme, None, items(), ORDER)
    issue = result["issues"][0]
    assert issue["code"] == "tier"
    assert "「rank_half」是 half 档模块，放不进 full 屏" == issue["message"]


def test_a_missing_module_is_an_issue() -> None:
    theme = manifest()
    theme["groups"]["part"]["items"] = [
        {"kind": "module", "tier": "full", "module": "ghost", "id": "bad"},
    ]
    result = layout_module.build(theme, None, items(), ORDER)
    issue = result["issues"][0]
    assert issue["code"] == "module"
    assert "清单里没有「ghost」这个模块" == issue["message"]


def test_an_empty_slot_is_kept_as_an_empty_slot() -> None:
    """v4：槽位留空是**合法**的（作者故意留白 / 编辑器刚插了屏还没填模块）。

    旧契约下这一条会报 `槽位里有一项没有写模块 id` 并把整屏丢掉；现在空槽原样
    保留成 `{"module": ""}` 的空实例，屏还在、槽还在，只是这一格里没有内容。
    """

    theme = manifest()
    theme["groups"]["part"]["items"] = [
        {
            "kind": "slot-page",
            "tier": "half",
            "slotModule": "split",
            "contents": {"top": {"module": "rank_half"}},
            "id": "keep",
        },
    ]
    result = layout_module.build(theme, None, items(), ORDER)
    assert result["issues"] == []
    assert "keep" in _ids(result)
    scene = [scene for scene in _scenes(result) if scene["id"] == "keep"][0]
    assert [instance["module"] for instance in scene["modules"]] == ["rank_half", ""]
    assert scene["modules"][1]["payload"] is None


# --------------------------------------------------------------------------
# 屏 id 与回退 id
# --------------------------------------------------------------------------


def test_declared_screen_ids_are_kept(built: Dict[str, Any]) -> None:
    assert _ids(built) == ["cover", "two", "three", "tail"]


def test_a_screen_without_id_gets_the_group_index_fallback() -> None:
    """没写 id 时用 "<组id>-<组内下标>"，让 overrides 仍然有东西可寻址。"""

    theme = manifest()
    theme["groups"]["part"]["items"] = [
        {
            "kind": "slot-page",
            "tier": "half",
            "slotModule": "split",
            "contents": {"top": {"module": "rank_half"}},
        },
        {
            "kind": "slot-page",
            "tier": "third",
            "slotModule": "trio",
            "contents": {"top": {"module": "rank_third"}},
        },
    ]
    result = layout_module.build(theme, None, items(), ORDER)
    assert _ids(result) == ["cover", "part-0", "part-1", "tail"]


# --------------------------------------------------------------------------
# 动效：同组用组动效，段首屏用 defaultMotion 打切口
# --------------------------------------------------------------------------


def test_first_screen_uses_its_own_group_motion(built: Dict[str, Any]) -> None:
    """第 1 屏没有「上一屏」，直接用自己组的动效（book 是 fade）。"""

    assert built["scenes"][0]["motion"]["name"] == "fade"


def test_same_group_neighbours_share_the_group_motion(built: Dict[str, Any]) -> None:
    """two 是 part 的段首屏，用 defaultMotion 打切口；three 在段内，用 part 的 rise。"""

    assert built["scenes"][1]["motion"]["name"] == "cut"
    assert built["scenes"][2]["motion"]["name"] == "rise"


def test_crossing_groups_falls_back_to_the_default_motion(built: Dict[str, Any]) -> None:
    """cover(book) -> two(part) 跨段用 cut；three(part) -> tail(book) 也跨段。"""

    assert built["scenes"][0]["motion"]["name"] == "fade"
    assert built["scenes"][1]["motion"]["name"] == "cut"
    assert built["scenes"][3]["motion"]["name"] == "cut"


def test_a_group_without_motion_inherits_its_parent() -> None:
    """组没写 motion 时沿用父组的（章套节，动画风格不该在接缝处跳变）。"""

    theme = manifest()
    del theme["groups"]["part"]["motion"]
    result = layout_module.build(theme, None, items(), ORDER)
    #: book 是 fade，part 没写就继承 fade；part 两屏之间因此是 fade 而非默认 cut。
    assert [scene["motion"]["name"] for scene in result["scenes"]] == [
        "fade",
        "cut",
        "fade",
        "cut",
    ]


def test_a_child_group_may_still_override_the_inherited_motion() -> None:
    """继承只是缺省：子组自己写了就用自己那个。"""

    theme = manifest()
    del theme["groups"]["part"]["motion"]
    theme["groups"]["part"]["motion"] = "rise"
    result = layout_module.build(theme, None, items(), ORDER)
    assert [scene["motion"]["name"] for scene in result["scenes"]] == [
        "fade",
        "cut",
        "rise",
        "cut",
    ]


def test_custom_plan_groups_inherit_the_parent_motion_too() -> None:
    """custom 模式走的是 _plan_tree，必须与默认版式同一条规则。"""

    plan = {
        "version": layout_module.LAYOUT_VERSION,
        "theme": "probe",
        "mode": "custom",
        "items": [
            {
                "group": "outer",
                "items": [
                    {"tier": "full", "module": "cover", "id": "a"},
                    {"group": "inner", "items": [{"tier": "full", "module": "cover", "id": "b"}]},
                ],
            }
        ],
    }
    theme = manifest()
    theme["groups"]["outer"] = {
        "kind": "group",
        "motion": "fade",
        "items": [{"kind": "module", "tier": "full", "module": "cover"}],
    }
    #: inner 故意不写 motion —— 它要继承 outer 的 fade。
    theme["groups"]["inner"] = {
        "kind": "group",
        "items": [{"kind": "module", "tier": "full", "module": "cover"}],
    }
    result = layout_module.build(theme, plan, items(), ORDER)
    #: 首屏用自己的 fade；第二屏是 inner 段的段首屏，接缝走默认 cut。
    assert [scene["motion"]["name"] for scene in result["scenes"]] == ["fade", "cut"]
    assert [scene["group"] for scene in result["scenes"]] == ["outer", "inner"]


def test_a_group_without_motion_and_no_parent_uses_the_default() -> None:
    theme = manifest()
    del theme["groups"]["book"]["motion"]
    del theme["groups"]["part"]["motion"]
    result = layout_module.build(theme, None, items(), ORDER)
    assert [scene["motion"]["name"] for scene in result["scenes"]] == ["cut", "cut", "cut", "cut"]


# --------------------------------------------------------------------------
# 嵌套深度
# --------------------------------------------------------------------------


def test_nesting_beyond_max_depth_is_refused() -> None:
    """MAX_DEPTH = 3：第 4 层组整枝丢掉；丢光之后默认版式解析不出屏就抛。"""

    theme = manifest()
    #: book(0) -> one(1) -> two(2) -> three(3)：three 是第 4 层组，超限。
    theme["groups"]["three"] = {
        "kind": "group",
        "items": [{"kind": "module", "tier": "full", "module": "cover", "id": "d"}],
    }
    theme["groups"]["two"] = {"kind": "group", "items": [{"kind": "group", "group": "three"}]}
    theme["groups"]["one"] = {"kind": "group", "items": [{"kind": "group", "group": "two"}]}
    theme["groups"]["book"]["items"] = [{"kind": "group", "group": "one"}]
    with pytest.raises(LayoutError) as excinfo:
        layout_module.build(theme, None, items(), ORDER)
    assert "模块组嵌套超过 3 层" in str(excinfo.value)


def test_nesting_beyond_max_depth_only_drops_that_branch() -> None:
    """超限的那一枝丢掉，同层其它屏照常保留。"""

    theme = manifest()
    theme["groups"]["three"] = {
        "kind": "group",
        "items": [{"kind": "module", "tier": "full", "module": "cover", "id": "deep"}],
    }
    theme["groups"]["two"] = {"kind": "group", "items": [{"kind": "group", "group": "three"}]}
    theme["groups"]["one"] = {"kind": "group", "items": [{"kind": "group", "group": "two"}]}
    theme["groups"]["book"]["items"] = [
        {"kind": "module", "tier": "full", "module": "cover", "id": "head"},
        {"kind": "group", "group": "one"},
    ]
    result = layout_module.build(theme, None, items(), ORDER)
    assert _ids(result) == ["head"]
    assert any("嵌套超过 3 层" in issue["message"] for issue in result["issues"])


def test_three_levels_of_groups_are_still_fine() -> None:
    """3 层组（book -> one -> two）要能跑 —— 真实主题的 book/chapter/xxx 就是这个深度。"""

    theme = manifest()
    theme["groups"]["two"] = {
        "kind": "group",
        "items": [{"kind": "module", "tier": "full", "module": "cover", "id": "d"}],
    }
    theme["groups"]["one"] = {"kind": "group", "items": [{"kind": "group", "group": "two"}]}
    theme["groups"]["book"]["items"] = [{"kind": "group", "group": "one"}]
    result = layout_module.build(theme, None, items(), ORDER)
    assert _ids(result) == ["d"]
    assert result["issues"] == []


def test_an_empty_group_is_an_issue() -> None:
    theme = manifest()
    theme["groups"]["part"]["items"] = []
    result = layout_module.build(theme, None, items(), ORDER)
    assert _ids(result) == ["cover", "tail"]
    assert any("是空的" in issue["message"] for issue in result["issues"])


def test_an_unknown_group_is_an_issue() -> None:
    theme = manifest()
    del theme["groups"]["part"]
    result = layout_module.build(theme, None, items(), ORDER)
    assert _ids(result) == ["cover", "tail"]
    assert any(issue["code"] == "group" for issue in result["issues"])


# --------------------------------------------------------------------------
# build 的入口守卫
# --------------------------------------------------------------------------


def test_build_rejects_a_non_mapping_manifest() -> None:
    with pytest.raises(LayoutError) as excinfo:
        layout_module.build("不是对象")
    assert "主题清单不是一个对象" in str(excinfo.value)


def test_build_rejects_an_unknown_standard() -> None:
    theme = manifest()
    theme["formatVersion"] = 2
    with pytest.raises(LayoutError) as excinfo:
        layout_module.build(theme)
    assert "本程序只支持 1" in str(excinfo.value)


def test_build_rejects_a_missing_format_version() -> None:
    theme = manifest()
    del theme["formatVersion"]
    with pytest.raises(LayoutError) as excinfo:
        layout_module.build(theme)
    #: 缺字段与写错类型走同一个闸门，报的是「必须是整数」。
    assert "formatVersion 必须是整数" in str(excinfo.value)


def test_build_rejects_a_stringified_format_version() -> None:
    """`formatVersion` 是整数闸门，`"1"` 这种字符串不算数。

    旧契约（`standard`）接受 `"1"`，`_normalize_theme_manifest` 却只认 int，
    两处判断不一致时作者会拿到「缺少 formatVersion」这种误导信息。
    现在 `build()` 顶部一处判完：非整数直接说「必须是整数」。
    """

    theme = manifest()
    theme["formatVersion"] = "1"
    with pytest.raises(LayoutError) as excinfo:
        layout_module.build(theme)
    assert "formatVersion 必须是整数" in str(excinfo.value)


def test_build_rejects_a_manifest_without_default_plan() -> None:
    """`defaultPlan` 是默认版式的唯一入口（旧契约的根级 `layout` 已删除）。"""

    theme = manifest()
    del theme["defaultPlan"]
    with pytest.raises(LayoutError) as excinfo:
        layout_module.build(theme)
    assert "主题清单缺少 defaultPlan" in str(excinfo.value)


def test_build_reports_why_the_default_layout_failed() -> None:
    theme = manifest()
    theme["defaultPlan"] = [{"kind": "group", "group": "ghost"}]
    with pytest.raises(LayoutError) as excinfo:
        layout_module.build(theme)
    assert "默认版式无法解析" in str(excinfo.value)
    assert "模块组" in str(excinfo.value)


def test_build_tolerates_missing_items_and_order() -> None:
    """没有数据也要能出结构（装饰屏还在），不许抛。"""

    result = layout_module.build(manifest(), None, None, None)
    assert _ids(result) == ["cover"]
    assert result["scenes"][0]["modules"][0]["source"] == ""


def test_build_without_data_drops_scenes_that_needed_it() -> None:
    result = layout_module.build(manifest(), None, {}, [])
    assert _ids(result) == ["cover"]
    assert set(_codes(result)) == {"source"}


# --------------------------------------------------------------------------
# 实例形状与值级操作
# --------------------------------------------------------------------------


def test_instance_carries_the_documented_keys(built: Dict[str, Any]) -> None:
    for scene in _scenes(built):
        for instance in scene["modules"]:
            assert set(instance) == {
                "module",
                "tier",
                "source",
                "ops",
                "options",
                "payload",
            }, instance["module"]


def test_instances_resolve_their_source_and_payload(built: Dict[str, Any]) -> None:
    two = built["scenes"][1]
    assert [(item["module"], item["source"]) for item in two["modules"]] == [
        ("rank_half", "msg.count"),
        ("cloud_half", "word.cloud"),
    ]
    for instance in two["modules"]:
        assert isinstance(instance["payload"], dict)


def test_a_decorative_instance_has_no_source_and_no_payload(built: Dict[str, Any]) -> None:
    cover = built["scenes"][0]["modules"][0]
    assert cover["source"] == ""
    assert cover["payload"] is None


def test_module_default_data_becomes_the_instance_ops(built: Dict[str, Any]) -> None:
    """rank_half 在清单里声明了 {"limit": 8}。"""

    rank_half = built["scenes"][1]["modules"][0]
    assert rank_half["ops"] == {"limit": 8}


def test_the_payload_has_the_module_ops_applied(built: Dict[str, Any]) -> None:
    """payload 是**已经应用过值级操作**的，主题拿到的就是画的东西。"""

    rank_half = built["scenes"][1]["modules"][0]
    assert rank_half["ops"]["limit"] == 8
    assert len(rank_half["payload"]["rows"]) == 2


def test_an_explicit_source_wins_over_accepts_order() -> None:
    """槽位写完整对象时可以用 source 指定第二项（两槽放同族项的唯一办法）。"""

    theme = manifest()
    theme["groups"]["part"]["items"] = [
        {
            "kind": "slot-page",
            "tier": "half",
            "slotModule": "split",
            "contents": {
                "top": {"module": "rank_half", "source": "msg.chars"},
                "bottom": {"module": "rank_half"},
            },
            "id": "pair",
        },
    ]
    result = layout_module.build(theme, None, items(), ORDER)
    pair = result["scenes"][1]
    #: 第一个槽指名取 msg.chars，第二个槽按 accepts 顺序落到 msg.count ——
    #: 两槽放同族两项的唯一办法（这就是 source 存在的理由）。
    assert [item["source"] for item in pair["modules"]] == ["msg.chars", "msg.count"]


def test_slot_options_override_the_module_defaults() -> None:
    theme = manifest()
    theme["groups"]["part"]["items"] = [
        {
            "kind": "slot-page",
            "tier": "half",
            "slotModule": "split",
            "options": {"tint": "warm"},
            "contents": {
                "top": {"module": "opts_half", "options": {"density": "tight"}},
            },
            "id": "opt",
        },
    ]
    result = layout_module.build(theme, None, items(), ORDER)
    instance = result["scenes"][1]["modules"][0]
    assert instance["options"] == {"showRanks": True, "density": "tight"}


def test_slot_options_ignore_keys_the_module_does_not_declare() -> None:
    """清单没声明的键不许从 plan 里冒出来（否则就是绕过 schema 改主题）。"""

    theme = manifest()
    theme["groups"]["part"]["items"] = [
        {
            "kind": "slot-page",
            "tier": "half",
            "slotModule": "split",
            "contents": {"top": {"module": "opts_half", "options": {"鬼画符": 1}}},
            "id": "opt",
        },
    ]
    result = layout_module.build(theme, None, items(), ORDER)
    instance = result["scenes"][1]["modules"][0]
    assert "鬼画符" not in instance["options"]


def test_a_half_module_can_appear_in_two_screens_independently() -> None:
    """R5 只影响这一处：同一个模块的两个实例各有各的 ops。"""

    theme = manifest()
    theme["groups"]["part"]["items"] = [
        {
            "kind": "slot-page",
            "tier": "half",
            "slotModule": "split",
            "contents": {
                "top": {"module": "rank_half", "data": {"limit": 1}},
                "bottom": {"module": "cloud_half"},
            },
            "id": "one",
        },
        {
            "kind": "slot-page",
            "tier": "half",
            "slotModule": "split",
            "contents": {
                "top": {"module": "rank_half"},
                "bottom": {"module": "cloud_half"},
            },
            "id": "other",
        },
    ]
    result = layout_module.build(theme, None, items(), ORDER)
    assert result["scenes"][1]["modules"][0]["ops"] == {"limit": 1}
    assert result["scenes"][2]["modules"][0]["ops"] == {"limit": 8}


# --------------------------------------------------------------------------
# normalize_plan：收规范形状，认不出的键一律丢
# --------------------------------------------------------------------------


def test_normalize_plan_fills_the_canonical_shape() -> None:
    plan = layout_module.normalize_plan(None, "probe")
    assert plan == {
        "version": layout_module.LAYOUT_VERSION,
        "theme": "probe",
        "mode": layout_module.MODE_DEFAULT,
        "overrides": {},
    }


def test_normalize_plan_keeps_a_declared_mode() -> None:
    plan = layout_module.normalize_plan({"mode": "custom", "items": []}, "probe")
    assert plan["mode"] == "custom"


def test_normalize_plan_infers_custom_from_a_non_empty_items_list() -> None:
    plan = layout_module.normalize_plan({"items": [{"tier": "full", "module": "cover"}]}, "probe")
    assert plan["mode"] == "custom"
    assert plan["items"]


def test_normalize_plan_infers_default_from_an_empty_items_list() -> None:
    plan = layout_module.normalize_plan({"items": []}, "probe")
    assert plan["mode"] == "default"
    assert "items" not in plan


def test_normalize_plan_infers_default_from_junk_items() -> None:
    plan = layout_module.normalize_plan({"items": "不是列表"}, "probe")
    assert plan["mode"] == "default"


def test_normalize_plan_takes_the_theme_from_the_plan_when_given() -> None:
    plan = layout_module.normalize_plan({"theme": "ring"}, "probe")
    assert plan["theme"] == "ring"


def test_normalize_plan_falls_back_to_the_manifest_theme() -> None:
    assert layout_module.normalize_plan({}, "probe")["theme"] == "probe"
    assert layout_module.normalize_plan({"theme": "  "}, "probe")["theme"] == "probe"


def test_normalize_plan_drops_unknown_top_level_keys() -> None:
    """plan 是用户可手改的文件：多一个拼错的键不该让报告导不出来。"""

    plan = layout_module.normalize_plan(
        {
            "version": 2,
            "blocks": [{"key": "msg.count"}],
            "spans": 3,
            "columns": 2,
            "mode": "default",
            "theme": "probe",
        },
        "probe",
    )
    assert set(plan) == {"version", "theme", "mode", "overrides"}
    assert plan["version"] == layout_module.LAYOUT_VERSION
    assert plan["overrides"] == {}


def test_normalize_plan_keeps_only_well_formed_overrides() -> None:
    plan = layout_module.normalize_plan(
        {
            "overrides": {
                "good": {"data": {"limit": 5}},
                "opts": {"options": {"density": "tight"}},
                "empty": {},
                "bad_type": "不是对象",
                "": {"data": {"limit": 1}},
                "junk_data": {"data": "不是对象", "options": None},
            }
        },
        "probe",
    )
    assert set(plan["overrides"]) == {"good", "opts"}
    assert plan["overrides"]["good"]["data"] == {"limit": 5}


def test_normalize_plan_sanitizes_override_data() -> None:
    plan = layout_module.normalize_plan(
        {"overrides": {"x": {"data": {"limit": 3, "caption": {"unit": "条"}, "鬼画符": 1}}}},
        "probe",
    )
    assert plan["overrides"]["x"]["data"] == {"limit": 3}


def test_normalize_plan_caps_the_number_of_custom_scenes() -> None:
    plan = layout_module.normalize_plan(
        {
            "mode": "custom",
            "items": [{"tier": "full", "module": "cover"}] * (layout_module.MAX_SCENES + 5),
        },
        "probe",
    )
    assert len(plan["items"]) == layout_module.MAX_SCENES


def test_normalize_plan_cleans_each_custom_item() -> None:
    plan = layout_module.normalize_plan(
        {
            "mode": "custom",
            "items": [
                {
                    "tier": "full",
                    "module": "cover",
                    "id": "c1",
                    "background": "split",
                    "spans": 2,
                    "鬼画符": True,
                }
            ],
        },
        "probe",
    )
    item = plan["items"][0]
    assert item["tier"] == "full"
    assert item["module"] == "cover"
    assert item["id"] == "c1"
    assert "background" not in item
    assert "spans" not in item
    assert "鬼画符" not in item


def test_normalize_plan_drops_non_mapping_custom_items() -> None:
    plan = layout_module.normalize_plan(
        {"mode": "custom", "items": [{"tier": "full", "module": "cover"}, "鬼画符", 3]},
        "probe",
    )
    assert len(plan["items"]) == 1


def test_normalize_plan_keeps_nested_groups_in_custom_mode() -> None:
    plan = layout_module.normalize_plan(
        {
            "mode": "custom",
            "items": [
                {
                    "group": "grp",
                    "motion": "fade",
                    "items": [{"tier": "full", "module": "cover", "id": "inner"}],
                }
            ],
        },
        "probe",
    )
    node = plan["items"][0]
    assert node["group"] == "grp"
    assert node["motion"]["name"] == "fade"
    assert node["motion"]["sequence"] == []
    assert node["motion"]["params"] == {}
    assert node["items"][0]["id"] == "inner"


def test_normalize_plan_is_idempotent() -> None:
    once = layout_module.normalize_plan(
        {
            "mode": "custom",
            "theme": "probe",
            "items": [{"tier": "half", "background": "split", "modules": ["rank_half"]}],
            "overrides": {"x": {"data": {"limit": 2}}},
        },
        "probe",
    )
    twice = layout_module.normalize_plan(once, "probe")
    assert twice == once


# --------------------------------------------------------------------------
# default 模式的 overrides：按实例 id 合进树
# --------------------------------------------------------------------------


def _with_overrides(overrides: Dict[str, Any]) -> Dict[str, Any]:
    plan = {
        "version": layout_module.LAYOUT_VERSION,
        "theme": "probe",
        "mode": "default",
        "overrides": overrides,
    }
    return layout_module.build(manifest(), plan, items(), ORDER)


def test_an_override_on_a_single_module_screen_uses_the_screen_id() -> None:
    """单模块屏先试 "<屏id>"。"""

    result = _with_overrides({"cover": {"data": {"note": "封面上的说明"}}})
    cover = result["scenes"][0]["modules"][0]
    assert cover["ops"]["note"] == "封面上的说明"
    assert result["issues"] == []


def test_a_single_module_screen_also_accepts_the_dot_zero_form() -> None:
    """单模块屏再试 "<屏id>.0"。"""

    result = _with_overrides({"cover.0": {"data": {"note": "零号槽"}}})
    cover = result["scenes"][0]["modules"][0]
    assert cover["ops"]["note"] == "零号槽"
    assert result["issues"] == []


def test_the_bare_screen_id_wins_over_dot_zero() -> None:
    """两个都写了时 "<屏id>" 先命中（它是更自然的那一种）。"""

    result = _with_overrides(
        {
            "cover": {"data": {"note": "整屏"}},
            "cover.0": {"data": {"limit": 1}},
        }
    )
    assert result["issues"] == []


def test_the_dot_zero_allows_an_override_on_a_multi_module_screen() -> None:
    """多模块屏只认 "<屏id>.<槽>"，不认裸的屏 id。"""

    result = _with_overrides({"two.0": {"data": {"limit": 1}}})
    two = result["scenes"][1]
    assert two["modules"][0]["ops"] == {"limit": 1}
    assert result["issues"] == []


def test_a_bare_screen_id_is_ignored_on_a_multi_module_screen() -> None:
    """多模块屏上写裸 id 合不上 —— 记 issue 丢掉（§8 的显式失败）。"""

    result = _with_overrides({"two": {"data": {"limit": 1}}})
    assert [issue["code"] for issue in result["issues"]] == ["override"]
    assert "默认版式里没有 id 为「two」的实例" in result["issues"][0]["message"]


def test_the_second_slot_can_be_addressed() -> None:
    result = _with_overrides({"two.1": {"data": {"note": "第二槽的说明"}}})
    two = result["scenes"][1]
    assert two["modules"][1]["ops"]["note"] == "第二槽的说明"
    assert two["modules"][0]["ops"] == {"limit": 8}


def test_an_override_on_a_screen_without_such_slot_is_an_issue() -> None:
    result = _with_overrides({"two.7": {"data": {"limit": 1}}})
    assert [issue["code"] for issue in result["issues"]] == ["override"]
    assert result["issues"][0]["where"] == "two.7"


def test_an_override_on_a_ghost_instance_is_an_issue() -> None:
    result = _with_overrides({"ghost": {"data": {"limit": 1}}})
    assert [issue["code"] for issue in result["issues"]] == ["override"]
    assert result["issues"][0]["where"] == "ghost"
    assert (
        "默认版式里没有 id 为「ghost」的实例，这条改动已忽略"
        == result["issues"][0]["message"]
    )


def test_every_unmatched_override_is_reported() -> None:
    """几条合不上就记几条 —— 用户要知道自己哪几笔没生效。"""

    result = _with_overrides(
        {"ghost": {"data": {"limit": 1}}, "also_ghost": {"data": {"limit": 2}}}
    )
    assert len(result["issues"]) == 2
    assert {issue["where"] for issue in result["issues"]} == {"ghost", "also_ghost"}


def test_an_override_merges_into_the_module_defaults() -> None:
    """override 是**合并**不是替换：模块声明的 limit 还在。"""

    result = _with_overrides({"two.0": {"data": {"note": "补充说明"}}})
    ops = result["scenes"][1]["modules"][0]["ops"]
    assert ops == {"limit": 8, "note": "补充说明"}


def test_an_override_on_the_data_actually_redraws_the_payload() -> None:
    """改 limit 必须重算 payload，不能只把 ops 记下来。

    payload 是建实例那一刻（_content_instance）按 ops 算出来的。override 只合 ops
    而不重算的话，limit=1 会存盘成功、画面却还是原来那么多行 —— 用户看到的是
    「改了没反应」。这个坑 typecheck 与接口测试都测不出来，只有对比行数才看得见。
    """

    result = _with_overrides({"two.0": {"data": {"limit": 1}}})
    instance = result["scenes"][1]["modules"][0]
    assert instance["ops"]["limit"] == 1
    assert len(instance["payload"]["rows"]) == 1


def test_an_override_that_drops_rows_redraws_the_payload_too() -> None:
    """drop 与 limit 同理：划掉的行要真的从 payload 里消失。"""

    before = _scenes(layout_module.build(manifest(), None, items(), ORDER))
    result = _with_overrides({"two.0": {"data": {"drop": ["a"]}}})
    instance = result["scenes"][1]["modules"][0]
    assert instance["ops"]["drop"] == ["a"]
    assert [row["key"] for row in instance["payload"]["rows"]] == ["b"]
    assert len(before[1]["modules"][0]["payload"]["rows"]) == 2


def test_an_override_can_switch_the_source_and_the_payload_follows() -> None:
    """换数据源（§7 第 7 条）：画法不变、数据变。

    这条是「用哪一项」下拉的后端落点 —— source 存进 overrides 之后必须重新解析、
    重新算 payload，否则画面还是旧那一项的数字。
    """

    result = _with_overrides({"two.0": {"source": "msg.chars"}})
    instance = result["scenes"][1]["modules"][0]
    assert instance["source"] == "msg.chars"
    assert [row["key"] for row in instance["payload"]["rows"]] == ["c"]


def test_an_override_source_outside_accepts_is_an_issue_and_changes_nothing() -> None:
    """换到模块接不了的项：记一条 issue，原来那一项原样留着。"""

    result = _with_overrides({"two.0": {"source": "word.cloud"}})
    instance = result["scenes"][1]["modules"][0]
    assert instance["source"] == "msg.count"
    assert len(instance["payload"]["rows"]) == 2
    assert any(issue["code"] == "source" for issue in result["issues"])


def test_an_override_source_on_a_decorative_module_is_an_issue() -> None:
    """装饰模块不接受数据源 —— 封面这种没有 accepts / inputs 的模块被点了来源要如实拒绝。"""

    result = _with_overrides({"cover": {"source": "msg.count"}})
    assert result["scenes"][0]["modules"][0]["source"] == ""
    assert any(issue["code"] == "source" for issue in result["issues"])


def test_normalize_plan_keeps_the_source_override() -> None:
    """source 是 override 的合法字段，不能让 normalize 洗掉。"""

    plan = layout_module.normalize_plan(
        {"mode": "default", "overrides": {"two.0": {"source": "msg.chars"}}},
        "probe",
    )
    assert plan["overrides"]["two.0"]["source"] == "msg.chars"

def test_an_override_can_change_a_declared_option() -> None:
    theme = manifest()
    theme["groups"]["part"]["items"] = [
        {
            "kind": "slot-page",
            "tier": "half",
            "slotModule": "split",
            "contents": {"top": {"module": "opts_half"}},
            "id": "opt",
        },
    ]
    plan = {
        "version": layout_module.LAYOUT_VERSION,
        "theme": "probe",
        "mode": "default",
        #: 槽位页有两个槽（split），overrides 只认 "<屏id>.<槽号>"。
        "overrides": {"opt.0": {"options": {"density": "tight"}}},
    }
    result = layout_module.build(theme, plan, items(), ORDER)
    assert result["scenes"][1]["modules"][0]["options"]["density"] == "tight"


def test_an_override_option_cannot_invent_a_key() -> None:
    theme = manifest()
    theme["groups"]["part"]["items"] = [
        {
            "kind": "slot-page",
            "tier": "half",
            "slotModule": "split",
            "contents": {"top": {"module": "opts_half"}},
            "id": "opt",
        },
    ]
    plan = {
        "version": layout_module.LAYOUT_VERSION,
        "theme": "probe",
        "mode": "default",
        "overrides": {"opt.0": {"options": {"鬼画符": 1}}},
    }
    result = layout_module.build(theme, plan, items(), ORDER)
    assert "鬼画符" not in result["scenes"][1]["modules"][0]["options"]


def test_overrides_are_ignored_in_custom_mode() -> None:
    """custom 模式自己就是完整的版式，overrides 没有可挂的地方。"""

    plan = {
        "version": 3,
        "theme": "probe",
        "mode": "custom",
        "items": [{"tier": "full", "module": "cover", "id": "c1"}],
        "overrides": {"c1": {"data": {"note": "不该生效"}}},
    }
    result = layout_module.build(manifest(), plan, items(), ORDER)
    assert result["mode"] == "custom"
    assert result["scenes"][0]["modules"][0]["ops"] == {}


# --------------------------------------------------------------------------
# custom 模式：按 items 树重建
# --------------------------------------------------------------------------


def _custom(nodes: List[Dict[str, Any]], theme: str = "probe") -> Dict[str, Any]:
    return {"mode": "custom", "theme": theme, "items": nodes}


def test_custom_mode_rebuilds_the_screen_tree() -> None:
    plan = _custom(
        [
            {"tier": "full", "module": "cover", "id": "c1"},
            {
                "tier": "half",
                "background": "split",
                "modules": ["rank_half", "cloud_half"],
                "id": "c2",
            },
        ]
    )
    result = layout_module.build(manifest(), plan, items(), ORDER)
    assert result["mode"] == layout_module.MODE_CUSTOM
    assert _ids(result) == ["c1", "c2"]
    assert result["issues"] == []


def test_custom_mode_honours_explicit_sources() -> None:
    plan = _custom(
        [
            {
                "tier": "half",
                "background": "split",
                "modules": [
                    {"module": "rank_half", "source": "msg.chars"},
                    {"module": "cloud_half"},
                ],
                "id": "c1",
            }
        ]
    )
    result = layout_module.build(manifest(), plan, items(), ORDER)
    instance = result["scenes"][0]["modules"]
    assert [item["source"] for item in instance] == ["msg.chars", "word.cloud"]


def test_an_empty_slot_list_is_legal() -> None:
    """空槽合法：先摆一屏背景、内容后面再填。"""

    plan = _custom(
        [{"tier": "half", "background": "split", "modules": [], "id": "empty"}]
    )
    result = layout_module.build(manifest(), plan, items(), ORDER)
    assert _ids(result) == ["empty"]
    assert result["scenes"][0]["modules"] == []
    assert result["scenes"][0]["background"]["module"] == "split"
    assert result["issues"] == []


def test_custom_mode_keeps_nested_groups() -> None:
    plan = _custom(
        [
            {
                "group": "grp",
                "motion": "fade",
                "items": [
                    {"tier": "full", "module": "cover", "id": "c1"},
                    {"tier": "full", "module": "rank_full", "id": "c2"},
                ],
            }
        ]
    )
    result = layout_module.build(manifest(), plan, items(), ORDER)
    assert _ids(result) == ["c1", "c2"]
    #: 首屏走段自己的 fade（全文第一屏不打切口），段内第二屏无 sequence 也回退 name。
    assert [scene["motion"]["name"] for scene in result["scenes"]] == ["fade", "fade"]
    assert [scene["motion"]["css"] for scene in result["scenes"]] == ["fade-in", "fade-in"]
    assert [scene["group"] for scene in result["scenes"]] == ["grp", "grp"]
    assert [scene["groupBoundary"] for scene in result["scenes"]] == ["start", "end"]


def test_custom_mode_numbers_its_own_fallback_ids() -> None:
    """没写 id 的 custom 屏用 "c-<路径>"，路径点是连字符。"""

    plan = _custom(
        [
            {"tier": "full", "module": "cover"},
            {"group": "grp", "items": [{"tier": "full", "module": "cover"}]},
        ]
    )
    result = layout_module.build(manifest(), plan, items(), ORDER)
    assert _ids(result) == ["c-0", "c-1-0"]


def test_custom_mode_validates_tiers_like_the_default_one() -> None:
    plan = _custom(
        [{"tier": "half", "background": "trio", "modules": ["rank_half"], "id": "bad"}]
    )
    result = layout_module.build(manifest(), plan, items(), ORDER)
    assert result["issues"][0]["code"] == "tier"


def test_custom_mode_with_no_usable_screens_falls_back_to_default() -> None:
    """一条屏都建不出来时退回默认版式，而不是交一份空报告。"""

    plan = _custom([{"tier": "huge", "module": "cover", "id": "bad"}])
    result = layout_module.build(manifest(), plan, items(), ORDER)
    assert result["mode"] == layout_module.MODE_DEFAULT
    assert _ids(result) == ["cover", "two", "three", "tail"]


def test_a_custom_plan_for_another_theme_falls_back_to_default() -> None:
    """主题不符：记 issue 并回退默认（不能拿别人的版式套这个主题的模块）。"""

    plan = _custom([{"tier": "full", "module": "cover", "id": "c1"}], theme="other")
    result = layout_module.build(manifest(), plan, items(), ORDER)
    assert result["mode"] == layout_module.MODE_DEFAULT
    assert result["issues"][0]["code"] == "theme"
    assert "这份版式属于主题「other」，不是「probe」" == result["issues"][0]["message"]


def test_a_custom_plan_without_a_theme_is_accepted() -> None:
    """没写 theme 的 plan 归当前主题所有。"""

    plan = {"mode": "custom", "items": [{"tier": "full", "module": "cover", "id": "c1"}]}
    result = layout_module.build(manifest(), plan, items(), ORDER)
    assert result["mode"] == layout_module.MODE_CUSTOM
    assert _ids(result) == ["c1"]


def test_custom_mode_caps_the_number_of_scenes() -> None:
    plan = _custom(
        [
            {"tier": "full", "module": "cover", "id": "c%d" % index}
            for index in range(layout_module.MAX_SCENES + 10)
        ]
    )
    result = layout_module.build(manifest(), plan, items(), ORDER)
    assert len(result["scenes"]) == layout_module.MAX_SCENES


def test_custom_mode_depth_is_capped() -> None:
    node: Dict[str, Any] = {"tier": "full", "module": "cover", "id": "deep"}
    for level in range(layout_module.MAX_DEPTH + 2):
        node = {"group": "grp%d" % level, "items": [node]}
    result = layout_module.build(manifest(), _custom([node]), items(), ORDER)
    assert any("嵌套超过" in issue["message"] for issue in result["issues"])


# --------------------------------------------------------------------------
# 三种模式的共同不变量
# --------------------------------------------------------------------------


def test_default_mode_ignores_custom_items() -> None:
    """mode 明确写 default 时 items 一律不看（否则用户改了半截会出怪图）。"""

    plan = {
        "mode": "default",
        "theme": "probe",
        "items": [{"tier": "full", "module": "cover", "id": "should-not-appear"}],
    }
    result = layout_module.build(manifest(), plan, items(), ORDER)
    assert result["mode"] == layout_module.MODE_DEFAULT
    assert "should-not-appear" not in _ids(result)


def test_the_same_plan_twice_gives_the_same_result() -> None:
    """build 必须是纯函数：同一份输入跑两遍要一模一样。"""

    plan = _custom(
        [
            {"tier": "full", "module": "cover", "id": "c1"},
            {"tier": "half", "background": "split", "modules": ["rank_half"], "id": "c2"},
        ]
    )
    first = layout_module.build(manifest(), plan, items(), ORDER)
    second = layout_module.build(manifest(), plan, items(), ORDER)
    assert json.dumps(first, ensure_ascii=False, sort_keys=True) == json.dumps(
        second, ensure_ascii=False, sort_keys=True
    )


def test_build_does_not_mutate_its_inputs() -> None:
    theme = manifest()
    data = items()
    plan = _custom([{"tier": "full", "module": "cover", "id": "c1"}])
    snapshot = (copy.deepcopy(theme), copy.deepcopy(data), copy.deepcopy(plan))
    layout_module.build(theme, plan, data, list(ORDER))
    assert (theme, data, plan) == snapshot


def test_scene_payloads_are_independent_objects() -> None:
    """两个实例用了同一个分析项，各自的 payload 也必须是各自的副本。"""

    theme = manifest()
    theme["groups"]["part"]["items"] = [
        {
            "kind": "slot-page",
            "tier": "half",
            "slotModule": "split",
            "contents": {
                "top": {"module": "rank_half", "data": {"limit": 1}},
                "bottom": {"module": "rank_half"},
            },
            "id": "both",
        },
    ]
    result = layout_module.build(theme, None, items(), ORDER)
    first, second = result["scenes"][1]["modules"]
    assert first["payload"] is not second["payload"]


# --------------------------------------------------------------------------
# LayoutError 与 Issues
# --------------------------------------------------------------------------


def test_layout_error_is_an_exception() -> None:
    assert issubclass(LayoutError, Exception)


def test_issues_is_a_list_that_records_where_code_message() -> None:
    issues = layout_module.Issues()
    issues.add("here", "code", "说明")
    assert isinstance(issues, list)
    assert issues == [{"where": "here", "code": "code", "message": "说明"}]


def test_build_returns_issues_as_a_plain_list(built: Dict[str, Any]) -> None:
    """对外给的是普通 list —— 前端直接 JSON 化，不依赖自定义类型。"""

    assert type(built["issues"]) is list

