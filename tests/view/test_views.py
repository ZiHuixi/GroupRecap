from copy import deepcopy

import pytest

from app.declare.item import OutputDecl, PRIMITIVES
from app.view.present import present
from app.declare.registry import ITEMS_BY_ID


def test_ranks_ties_negative_values_and_request_top_are_consistent():
    output = OutputDecl("person", "rank", "test", rule={"rank": "absdesc", "filter": "nonzero", "top": 2})
    measure = {"subject": "person", "rows": {"a": {"v": -8}, "b": {"v": 8}, "c": {"v": 2}, "d": {"v": 0}}}
    before = deepcopy(measure)
    result = present(measure, output, rule={"top": 3})
    assert [row["rank"] for row in result["rows"]] == [1, 1, 3]
    assert [row["value"] for row in result["rows"]] == [-8, 8, 2]
    assert measure == before
    trimmed = present(measure, output, ops={"drop": ["a"]})
    assert [row["key"] for row in trimmed["rows"]] == ["b", "c"]
    assert [row["rank"] for row in trimmed["rows"]] == [1, 3]


def test_numeric_axis_and_graph_edges_stay_valid():
    dist = OutputDecl("group", "dist", "hours", format={"axis": "number"})
    measure = {"subject": "group", "rows": {"10": {"v": 1}, "2": {"v": 2}, "0": {"v": 0}}}
    assert [r["key"] for r in present(measure, dist)["bins"]] == ["0", "2", "10"]
    graph = OutputDecl("group", "graph", "graph")
    measure = {"subject": "group", "rows": {"a": {"v": 5}, "b": {"v": 2}}, "edges": [{"key": "e", "source": "a", "target": "b", "v": 3}]}
    assert not present(measure, graph, rule={"top": 1})["edges"]


def test_labeled_ordinal_axis_is_numeric_and_reads_initial_labels():
    output = OutputDecl("group", "dist", "ordered", format={"axis": "natural"})
    measure = {"subject": "group", "rows": {f"第 {key} 名": {"v": key} for key in (10, 2, 1)}}
    assert [row["value"] for row in present(measure, output)["bins"]] == [1, 2, 10]


def test_non_numeric_checks_and_sample_states_have_meaningful_displays():
    meta = OutputDecl("group", "meta", "check")
    measure = {"subject": "group", "rows": {}, "detail": [{"key": "check", "cell": {"x": {"value": True}}}]}
    assert present(measure, meta)["checks"][0]["display"] == "是"
    person = OutputDecl("person", "person", "sample", rule={"rank": "none"})
    measure = {"subject": "person", "rows": {"a": {"state": "insufficient", "n": 3, "minN": 5}}}
    assert present(measure, person)["rows"][0]["display"] == "需要 5 个样本，目前 3 个"


def test_insufficient_cells_are_not_ranked_as_winners_and_old_series_remains_readable():
    output = OutputDecl("person", "rank", "rank")
    facts = {"subject": "person", "rows": {"one": {"v": 3}, "missing": {"state": "insufficient", "n": 1, "minN": 5},
            "none": {"state": "not_applicable"}}}
    assert [row["key"] for row in present(facts, output)["rows"]] == ["one"]
    series = OutputDecl("group", "series", "old")
    facts = {"subject": "group", "rows": {"10-27": {"x": {"x": "10-27", "y": 7}}}}
    before = deepcopy(facts)
    assert present(facts, series)["points"][0]["value"] == 7
    assert facts == before


@pytest.mark.parametrize("prim", PRIMITIVES)
def test_every_primitive_has_a_pure_presenter(prim):
    output = OutputDecl("group", prim, "test")
    measure = {"subject": "group", "rows": {".": {"v": 4}}, "detail": [{"key": "check", "cell": {"x": {"value": True, "ok": True}}}]}
    before = deepcopy(measure)
    first = present(measure, output)
    assert first == present(measure, output)
    assert first["prim"] == prim
    assert before == measure


def test_community_names_are_derived_from_members_and_initial_labels_remain_readable():
    output = ITEMS_BY_ID["social.community"].outputs["main"]
    roster = [{"pid": "a", "name": "甲", "messages": 2}, {"pid": "b", "name": "乙", "messages": 5}]
    measure = {"subject": "group", "rows": {"a": {"v": 2, "x": {"members": ["a", "b"]}}}}
    before = deepcopy(measure)
    assert present(measure, output, roster)["nodes"][0]["name"] == "乙、甲"
    assert measure == before
    old = {"subject": "group", "rows": {"a": {"v": 2, "x": {"name": "旧社区标签"}}}}
    assert present(old, output, roster)["nodes"][0]["name"] == "旧社区标签"
