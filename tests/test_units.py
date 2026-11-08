# -*- coding: utf-8 -*-
"""设计单元（design unit）：原语 × 展示形态，18 个，覆盖 TOTAL 项分析项。

这组用例盯五件事：

* 18 个设计单元的 id 唯一、原语合法、名字与形态非空，且 rank 拆成六个形态、
  其余原语各一个；
* TOTAL 项**每一项**都登记了设计单元，一项不多一项不少，且单元的原语与该项的原语一致；
* 设计单元随规格走：InsightSpec、单位换算帮助函数（unit_of / units_for_prim /
  as_dicts）、分析项产出块、以及 GET /api/blocks 的 items 与 units 段里都有；
* 装着的主题里 accepts / inputs 只写真实存在的分析项或原语，槽位档位与内容模块对得上；
* 主题门面**不再**声明 featured / accepts，坏清单被跳过而不是让整个列表报错。

全部合成/只读真实模板目录，不跑真实分析。
"""

from __future__ import annotations

from typing import Any, Dict, Set

import pytest

from app.core.insights import base as insights_base
from app.core.insights.registry import ITEMS
from app.core.insights.units import (
    DESIGN_UNITS,
    ITEM_UNIT,
    UNIT_BY_ID,
    UNIT_IDS,
    as_dicts,
    unit_of,
    units_for_prim,
)

from app.render import blocks as blocks_module
from app.render import templates as templates_module

#: 清单条目数 —— 从唯一真源读，新增一项时测试自动跟着走。
TOTAL = len(ITEMS)


# --------------------------------------------------------------- 表本身


def test_十八个设计单元_不多不少() -> None:
    """表正好 18 行 —— 少一个就有一批项没有兜底版式。"""

    assert len(DESIGN_UNITS) == 18
    assert len(UNIT_IDS) == 18
    assert len(set(UNIT_IDS)) == 18
    assert set(UNIT_BY_ID) == set(UNIT_IDS)


def test_每个单元的原语都合法_且名字形态非空() -> None:
    """单元挂在 12 原语之一；名字与展示形态是给人看的，不许空着。"""

    for unit_id in UNIT_IDS:
        prim, name, form, why = UNIT_BY_ID[unit_id]
        assert prim in insights_base.PRIMITIVES, unit_id
        assert name and name.strip(), unit_id
        assert form and form.strip(), unit_id
        assert why and why.strip(), unit_id


def test_单元_id_形如_原语点后缀() -> None:
    """id 的第一段就是它的原语（rank.person 属于 rank）—— 引擎按这个前缀做兜底分派。"""

    for unit_id in UNIT_IDS:
        assert unit_id.split(".")[0] == UNIT_BY_ID[unit_id][0], unit_id


def test_rank_拆成六个形态_其余原语一个单元() -> None:
    """rank 有六种展示形态（人物正/负、文本、事件、比值、分组），其余原语各一个。"""

    rank_units = [unit for unit in UNIT_IDS if UNIT_BY_ID[unit][0] == "rank"]
    assert len(rank_units) == 7  #: 六个形态 + rank.record（榜单 + 冠军详情）
    assert "rank.record" in rank_units
    for prim in ("record", "person", "stat", "pairs", "dist", "graph", "series",
                 "cloud", "calendar", "compare", "meta"):
        assert [unit for unit in UNIT_IDS if UNIT_BY_ID[unit][0] == prim] == [prim], prim


# --------------------------------------------------------------- TOTAL 项登记


def test_每一项分析项都登记了设计单元() -> None:
    """TOTAL 项全覆盖，不重不漏 —— 漏一项 unit_of 就会在 import 期抛 KeyError。"""

    registered: Set[str] = set(insights_base.REGISTRY)
    assert len(registered) == TOTAL
    assert set(ITEM_UNIT) == registered


def test_登记的设计单元都存在于十八个里() -> None:
    """手写映射里写错一个字就整份报告起不来 —— 这里先把错字挡住。"""

    for insight_id, unit_id in ITEM_UNIT.items():
        assert unit_id in UNIT_BY_ID, "%s → %s" % (insight_id, unit_id)


def test_登记的设计单元原语与分析项的原语一致() -> None:
    """rank 的项不许登记到 record 单元：原语决定能不能画，单元决定怎么画。"""

    for insight_id, (spec, _fn) in insights_base.REGISTRY.items():
        unit_id = ITEM_UNIT[insight_id]
        assert UNIT_BY_ID[unit_id][0] == spec.prim, "%s: %s vs %s" % (
            insight_id, unit_id, spec.prim,
        )


def test_设计单元覆盖了每一类原语() -> None:
    """12 个原语每一个都至少有一项落在它上面 —— 没有空单元。"""

    used = {ITEM_UNIT[insight_id] for insight_id in ITEM_UNIT}
    assert used == set(UNIT_IDS)


def test_unit_of_读不出的分析项会抛并给出可操作的提示() -> None:
    """新增分析项忘了登记设计单元时，报错要指名去哪个文件补一行。"""

    with pytest.raises(KeyError) as caught:
        unit_of("no.such.item")
    assert "registry.py" in str(caught.value)


def test_units_for_prim_只回该原语的单元() -> None:
    assert units_for_prim("rank") == tuple(
        unit for unit in UNIT_IDS if UNIT_BY_ID[unit][0] == "rank"
    )
    assert units_for_prim("meta") == ("meta",)
    assert units_for_prim("no.such.prim") == ()


def test_as_dicts_给前端的是扁平的四字段() -> None:
    rows = as_dicts()
    assert len(rows) == 18
    for row in rows:
        assert set(row) == {"id", "prim", "name", "form", "why"}


# --------------------------------------------------------------- 随规格走


def test_规格里有设计单元字段() -> None:
    """InsightSpec 自己带着 design_unit，模板/引擎不必再去查一张表。"""

    spec = insights_base.REGISTRY["time.rhythm"][0]
    assert spec.design_unit == "rank.group"
    assert spec.as_dict()["designUnit"] == "rank.group"


def test_分析项产出块里带_designUnit(monkeypatch: pytest.MonkeyPatch) -> None:
    """build_insights 产出的每个块都带 designUnit —— 候选包里的 blocks 段靠它。"""

    class _Identity:
        senders: Dict[str, Any] = {}

        def key_of(self, sender: Any) -> str:
            return "k"

    #: 换掉这一项的实现，只验「块字典里有没有那个字段」，不牵扯真实算法
    spec = insights_base.REGISTRY["time.rhythm"][0]
    monkeypatch.setitem(
        insights_base.REGISTRY,
        "time.rhythm",
        (spec, lambda ctx: {"prim": "rank", "rows": [{"name": "甲", "value": 1}]}),
    )
    result = insights_base.build_insights([], _Identity(), only=["time.rhythm"])
    block = result.blocks["time.rhythm"]
    assert block["designUnit"] == "rank.group"
    assert result.as_report()["items"]["time.rhythm"]["designUnit"] == "rank.group"


def test_describe_带出十八个设计单元() -> None:
    """GET /api/blocks 的 units 段：前端拿它把 designUnit 翻成人话。"""

    payload = blocks_module.describe()
    assert set(payload) == {"version", "domains", "units", "items"}
    assert len(payload["units"]) == 18
    assert len(payload["items"]) == TOTAL
    assert set(payload["units"][0]) == {"id", "prim", "name", "form", "why"}


def test_describe_的每一项都带_designUnit() -> None:
    """前端逐行渲染时直接读这一格，不再查表。"""

    for row in blocks_module.describe()["items"]:
        assert row["designUnit"] in UNIT_BY_ID, row["key"]
        assert UNIT_BY_ID[row["designUnit"]][0] == row["prim"], row["key"]


# --------------------------------------------------------------- 模板能看到哪些单元


def test_装着的主题_accepts_只写真实存在的项() -> None:
    """accepts 是白名单，写错一个 key 的结果是那个模块永远注不满数据。

    契约 §1.6 / §3.4：accepts 里的每一项要么是 "prim:<原语>"（按原语整批承接），
    要么是分析项目录里的一个 key。写成不存在的东西不会报错，只会在运行时安静地
    少一屏 —— 所以这条只能靠测试守住。模板模块走固定 inputs（`inputs`），
    它的每一条也必须落在同一份白名单里。
    """

    known_keys = {row["key"] for row in blocks_module.describe()["items"]}
    for row in templates_module.list_templates():
        catalog = templates_module.template_detail(row["id"])["catalog"]
        for module in catalog["modules"]:
            for entry in list(module["accepts"]) + list(module["inputs"].values()):
                if entry.startswith("prim:"):
                    assert entry[len("prim:"):] in insights_base.PRIMITIVES, (
                        module["id"],
                        entry,
                    )
                else:
                    assert entry in known_keys, (module["id"], entry)


def test_装着的主题模块档位合法() -> None:
    """模块的 tier 只能是三档之一 —— 别的值在 layout.build 里会被整屏拒绝。"""

    catalog = templates_module.template_detail(templates_module.list_templates()[0]["id"])[
        "catalog"
    ]
    for module in catalog["modules"]:
        assert module["tier"] in ("full", "half", "third"), module["id"]


def test_装着的主题槽位档位与内容模块对得上() -> None:
    """槽位模块开几槽、槽里放几档模块，是同一件事的两面（契约 §1.1 / 校验器规则）。"""

    catalog = templates_module.template_detail(templates_module.list_templates()[0]["id"])[
        "catalog"
    ]
    slot_tiers = {row["tier"] for row in catalog["slotModules"]}
    content_tiers = {row["tier"] for row in catalog["modules"]}
    assert slot_tiers, "主题至少要声明一个槽位模块"
    #: 每个槽位档位都得有同档的内容模块可以塞进它的槽，否则那屏永远填不满。
    assert slot_tiers <= content_tiers


def test_主题门面不再声明_featured_与_accepts() -> None:
    """这两个键属于已经删掉的「模板声明支持哪些设计单元」那套契约。

    现在「能画什么」由每个模块自己的 accepts 白名单说，粒度从模板降到模块 ——
    一个主题里不同模块承接不同项，不再需要一份全模板级的清单。
    """

    for row in templates_module.list_templates():
        assert "featured" not in row, row["id"]
        assert "accepts" not in row, row["id"]


def test_单元清单形状收敛_不因坏模板抛(tmp_path: Any) -> None:
    """一个坏主题不该让列主题 500 —— 读不出清单的目录直接跳过。"""

    base = tmp_path / "templates"
    base.mkdir()
    case = base / "case"
    case.mkdir()
    (case / "index.html").write_text("<html></html>", encoding="utf-8")
    (case / "manifest.json").write_text("{not json at all", encoding="utf-8")

    assert templates_module.list_templates(base) == []


def test_坏模板被跳过而不是让列表报错(tmp_path: Any) -> None:
    """同一个目录里放一份好的、一份坏的：好的照常列出来，坏的不出现。"""

    base = tmp_path / "templates"
    base.mkdir()
    broken = base / "broken"
    broken.mkdir()
    (broken / "index.html").write_text("<html></html>", encoding="utf-8")
    (broken / "manifest.json").write_text("{not json", encoding="utf-8")

    good = base / "good"
    good.mkdir()
    #: 三件缺一件都渲染不出来，所以「好模板」得把缺省的入口 / 样式 / 脚本都摆齐
    #: （清单没写 entry 时，缺省名就是这三个）。
    (good / "index.html").write_text("<html></html>", encoding="utf-8")
    (good / "style.css").write_text(".x{}", encoding="utf-8")
    (good / "renderers.js").write_text("var X = 1;", encoding="utf-8")
    (good / "manifest.json").write_text(
        '{"standard":1,"id":"good","name":"好模板"}', encoding="utf-8"
    )

    rows = templates_module.list_templates(base)
    assert [row["id"] for row in rows] == ["good"]
    assert rows[0]["scenes"] == 0
    assert rows[0]["modules"] == 0
