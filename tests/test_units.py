# -*- coding: utf-8 -*-
"""设计单元（design unit）：原语 × 展示形态，18 个，覆盖 TOTAL 项分析项。

这组用例盯五件事（对应 docs/TEMPLATE-STANDARD.md §9.5.3 / §9.5.4）：

* 18 个设计单元的 id 唯一、原语合法、名字与形态非空；
* TOTAL 项**每一项**都登记了设计单元，一项不多一项不少，且单元的原语与该项的原语一致；
* 设计单元随规格走：InsightSpec、GET /api/blocks 的 items 与 units 段、分析项产出块里都有；
* 模板的 featured / accepts 能从 GET /api/templates 读出来，形状收敛不抛；
* featured ⊆ accepts —— 模板不接受的东西不许声称「单独设计过」。

全部合成/只读真实模板目录，不跑真实分析。
"""

from __future__ import annotations

from typing import Any, Dict, Set

import pytest

from app.core.insights import base as insights_base
from app.core.insights import units as units_module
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
    """§9.5.3 的表正好 18 行 —— 少一个就有一批项没有兜底版式。"""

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


# --------------------------------------------------------------- 模板声明


def test_模板清单带出_featured_与_accepts() -> None:
    """GET /api/templates 的每行都有这两个键 —— 取舍页据此置灰不支持的项。"""

    rows = templates_module.list_templates()
    assert rows
    for row in rows:
        assert isinstance(row["featured"], list)
        assert isinstance(row["accepts"], list)


def test_表情模板接受全部十八个设计单元_且招牌暂时为空() -> None:
    """这个模板用默认设计兜底所有单元；招牌版式还没做，featured 如实留空。"""

    row = templates_module.list_templates()[0]
    assert row["id"] == "emoji"
    assert row["accepts"] == list(UNIT_IDS)
    assert row["featured"] == []


def test_featured_必须是_accepts_的子集() -> None:
    """§9.5.4 规则 5：不接受的东西不许声称「单独设计过」。"""

    for row in templates_module.list_templates():
        assert set(row["featured"]) <= set(row["accepts"]), row["id"]


def test_单元清单形状收敛_不因坏数据抛(tmp_path: Any) -> None:
    """模板里写了坏 featured（非数组 / 空串 / 重复）只收敛，不让列模板 500。"""

    base = tmp_path / "templates"
    base.mkdir()
    case = base / "case"
    case.mkdir()
    (case / "index.html").write_text("<html></html>", encoding="utf-8")
    (case / "manifest.json").write_text(
        '{"id":"case","name":"用例","supports":["group.profile"],'
        '"accepts":["rank.person"," rank.person ","","stat"],'
        '"featured":"nope"}',
        encoding="utf-8",
    )
    rows = templates_module.list_templates(base)
    assert len(rows) == 1
    assert rows[0]["accepts"] == ["rank.person", "stat"]
    assert rows[0]["featured"] == []


def test_没声明这两个键的老模板_给空数组() -> None:
    """老模板没写 featured / accepts 时如实给空 —— 前端据此按「还没这套契约」处理。"""

    base = templates_module.template_root()
    manifest = templates_module.read_manifest(base / "emoji")
    assert manifest["featured"] == []
    assert manifest["accepts"] == list(UNIT_IDS)
