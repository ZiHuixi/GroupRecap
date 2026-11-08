# -*- coding: utf-8 -*-
"""分析项目录（app/render/blocks.py）—— 只回答「有哪些分析项、它们长什么样」。

新契约把报告数据与版式彻底解耦之后，这个模块的职责只剩一份**目录**：

* ``block_keys()`` / ``domains()`` / ``describe()`` 是编辑器左栏「分析项库」的数据源；
* ``items_and_order(report)`` 从一份报告里把分析项与推荐顺序取出来，交给
  ``layout.build()`` 去解析版式。

它**不再**做这些（旧概念已从代码里删除，这里也不许再出现）：

* 不再按候选包的取舍结果筛项 —— 哪一项进报告是主题的 ``accepts`` / ``inputs`` 说了算；
* 不再按格子 / 列切分一项的数据 —— 一项的数据怎么裁由 ``app/render/values.py``
  的值级操作管；
* 不再有「默认开 / 默认关」—— 报告里有什么就是什么。

分析项目录的真实数字（207 项 / 23 域）是**仓库事实**，不是浮动的实现细节：
``app/core/insights/registry.py`` 里加一项，这里就该跟着更新 —— 那正是我们要
被提醒的那一刻。
"""

from __future__ import annotations

from typing import Any, Dict, List

from app.core.insights import REGISTRY, spec_of
from app.core.insights.registry import DOMAIN_IDS, DOMAIN_NAMES
from app.render import blocks as blocks_module

#: 目录里一共多少项分析项、分多少个域（新增/删除分析项时这两个数字要改）。
TOTAL_ITEMS = 207
TOTAL_DOMAINS = 23

#: 一行必须带的字段（14 个）。少一个编辑器就画不出来。
ROW_FIELDS = {
    "key",
    "domain",
    "domainName",
    "name",
    "prim",
    "desc",
    "tier",
    "order",
    "scope",
    "attach",
    "layer",
    "cost",
    "designUnit",
    "trial",
}


# ------------------------------------------------------------------ key 清单


def test_block_keys_returns_the_full_catalogue() -> None:
    """block_keys() 给出全部 key，且与清单一一对应。"""

    keys = blocks_module.block_keys()
    assert isinstance(keys, list)
    assert len(keys) == TOTAL_ITEMS
    assert len(set(keys)) == TOTAL_ITEMS, "key 不许重复"
    assert all(isinstance(key, str) and key for key in keys)


def test_block_keys_follow_the_domain_order() -> None:
    """顺序 = DOMAIN_IDS 的域顺序、域内 = REGISTRY 的 order。"""

    expected: List[str] = []
    for domain, ids in DOMAIN_IDS.items():
        expected.extend(insight_id for insight_id in ids if insight_id in REGISTRY)
    assert blocks_module.block_keys() == expected


def test_block_keys_is_a_copy() -> None:
    """调用方改返回值不能污染模块级清单。"""

    first = blocks_module.block_keys()
    first.append("栽赃")
    assert "栽赃" not in blocks_module.block_keys()


def test_every_key_resolves_to_a_spec() -> None:
    for key in blocks_module.block_keys():
        spec = spec_of(key)
        assert spec.name and spec.prim, key


# ------------------------------------------------------------------ 域分组


def test_domains_covers_all_domains() -> None:
    rows = blocks_module.domains()
    assert len(rows) == TOTAL_DOMAINS
    assert sum(row["count"] for row in rows) == TOTAL_ITEMS


def test_domains_rows_carry_key_name_count_trial() -> None:
    for row in blocks_module.domains():
        assert set(row) == {"key", "name", "count", "trial"}, row["key"]
        assert isinstance(row["key"], str) and row["key"]
        assert isinstance(row["name"], str) and row["name"]
        assert isinstance(row["count"], int) and row["count"] > 0
        assert isinstance(row["trial"], bool)
        assert row["name"] == DOMAIN_NAMES.get(row["key"], row["key"])


def test_domains_only_lists_domains_that_have_items() -> None:
    """没有项的域不出现在分组里（空分组会让编辑器画一个点不开的抽屉）。"""

    for row in blocks_module.domains():
        assert row["count"] == len(
            [item for item in blocks_module.BLOCK_SPECS if item["domain"] == row["key"]]
        )


def test_trial_domains_are_marked() -> None:
    """struct / cross / qa 三组是试验档，域上要看得见。"""

    rows = {row["key"]: row for row in blocks_module.domains()}
    for domain in ("struct", "cross", "qa"):
        assert rows[domain]["trial"] is True, domain
    assert rows["msg"]["trial"] is False


# ------------------------------------------------------------------ describe


def test_describe_shape() -> None:
    payload = blocks_module.describe()
    assert set(payload) == {"version", "domains", "units", "items"}
    assert payload["version"] == 2
    assert isinstance(payload["domains"], list)
    assert isinstance(payload["units"], list)
    assert isinstance(payload["items"], list)


def test_describe_items_match_block_keys() -> None:
    payload = blocks_module.describe()
    assert len(payload["items"]) == TOTAL_ITEMS
    assert [item["key"] for item in payload["items"]] == blocks_module.block_keys()


def test_describe_every_item_has_the_full_row() -> None:
    for row in blocks_module.describe()["items"]:
        assert set(row) == ROW_FIELDS, row.get("key")
        assert isinstance(row["key"], str) and row["key"]
        assert isinstance(row["prim"], str) and row["prim"]
        assert isinstance(row["name"], str) and row["name"]
        assert isinstance(row["domain"], str) and row["domain"]
        assert isinstance(row["attach"], bool)
        assert isinstance(row["trial"], bool)
        assert isinstance(row["order"], int)


def test_describe_rows_are_copies() -> None:
    """每次调用给新对象，调用方改它不影响下一次。"""

    first = blocks_module.describe()["items"]
    first[0]["name"] = "改掉了"
    assert blocks_module.describe()["items"][0]["name"] != "改掉了"


def test_describe_item_keys_are_bounded() -> None:
    """key 长度上限 64（它会被拼进版式里的 source，太长没有意义）。"""

    assert blocks_module.MAX_KEY_CHARS == 64
    for key in blocks_module.block_keys():
        assert len(key) <= blocks_module.MAX_KEY_CHARS


def test_describe_has_no_retired_keys() -> None:
    """旧契约的字段一个都不许回来。"""

    for row in blocks_module.describe()["items"]:
        for retired in ("defaultOn", "counts", "spans", "columns", "variants"):
            assert retired not in row, (row["key"], retired)


# ------------------------------------------------------- items_and_order


def _report(items: Dict[str, Any], order: Any = None) -> Dict[str, Any]:
    block: Dict[str, Any] = {"items": items}
    if order is not None:
        block["order"] = order
    return {"blocks": block}


def test_items_and_order_reads_items_and_order() -> None:
    items = {"msg.count": {"prim": "rank"}, "msg.chars": {"prim": "rank"}}
    got_items, got_order = blocks_module.items_and_order(
        _report(items, ["msg.chars", "msg.count"])
    )
    assert got_items == items
    assert got_order == ["msg.chars", "msg.count"]


def test_items_and_order_drops_unknown_order_keys() -> None:
    """order 里指向不存在的项要被剔掉 —— 版式不能引用没数据的项。"""

    items = {"msg.count": {"prim": "rank"}}
    _got, order = blocks_module.items_and_order(
        _report(items, ["msg.count", "ghost", "msg.chars"])
    )
    assert order == ["msg.count"]


def test_items_and_order_without_order_falls_back_to_items_keys() -> None:
    items = {"msg.count": {"prim": "rank"}, "msg.chars": {"prim": "rank"}}
    got_items, order = blocks_module.items_and_order(_report(items))
    assert list(got_items) == list(items)
    assert order == list(items)


def test_items_and_order_tolerates_broken_reports() -> None:
    """坏报告不抛 —— 版式层拿空数据会自己记 issue。"""

    assert blocks_module.items_and_order({}) == ({}, [])
    assert blocks_module.items_and_order({"blocks": None}) == ({}, [])
    assert blocks_module.items_and_order({"blocks": {"items": "不是对象"}}) == ({}, [])
    assert blocks_module.items_and_order(
        {"blocks": {"items": {}, "order": "不是列表"}}
    ) == ({}, [])


def test_items_and_order_copies_the_outer_mapping() -> None:
    """外层是副本：增删一项不影响报告（嵌套块共享，版式层从不改它）。"""

    items = {"msg.count": {"prim": "rank"}}
    got, _order = blocks_module.items_and_order(_report(items, ["msg.count"]))
    assert got is not items
    got["msg.chars"] = {"prim": "rank"}
    del got["msg.count"]
    assert list(items) == ["msg.count"]


def test_items_and_order_never_mutates_the_report() -> None:
    """读一遍不能改动入参（版式层会把报告反复喂给它）。"""

    items = {"msg.count": {"prim": "rank", "payload": {"rows": []}}}
    report = _report(items, ["msg.count"])
    blocks_module.items_and_order(report)
    assert report["blocks"]["items"] == items
    assert report["blocks"]["order"] == ["msg.count"]


def test_items_and_order_keeps_items_absent_from_order() -> None:
    """order 只决定推荐次序，不会把没列进去的项删掉。"""

    items = {"msg.count": {"prim": "rank"}, "msg.chars": {"prim": "rank"}}
    got_items, order = blocks_module.items_and_order(_report(items, ["msg.count"]))
    assert set(got_items) == {"msg.count", "msg.chars"}
    assert order == ["msg.count"]


# ------------------------------------------------- 与真实报告形状对齐


def test_items_and_order_accepts_a_real_report(tmp_path) -> None:
    """跑一份真报告，确认 items_and_order 能从它里面读出东西来。"""

    from app.pipeline import run_analysis
    from tests._helpers import leaderboard_fixture, write_export

    folder = tmp_path / "case"
    folder.mkdir(parents=True, exist_ok=True)
    export = write_export(folder, leaderboard_fixture())

    result = run_analysis(str(export), output_path=str(folder / "report.json"))
    items, order = blocks_module.items_and_order(result.report)

    assert items, "真报告里必须有分析项"
    assert order, "真报告里必须有推荐顺序"
    assert set(order) <= set(items)
    assert all(item.get("prim") for item in items.values())
