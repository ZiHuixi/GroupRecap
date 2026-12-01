from copy import deepcopy

import pytest

from app.compose.expand import expand
from app.compose.paint import paint
from app.compose.manifest import LayoutError, normalize_manifest, source_ref
from app.declare.registry import ITEMS_BY_ID


def analysis():
    return {"analysisId": "one", "roster": [{"pid": key, "name": key} for key in ("a", "b", "c")],
        "results": {"msg.count": {"status": "ok", "outputRevisions": {"main": ITEMS_BY_ID["msg.count"].outputs["main"].schemaRevision}},
                    "meme.hot": {"status": "ok", "outputRevisions": {key: output.schemaRevision for key, output in ITEMS_BY_ID["meme.hot"].outputs.items()}}},
        "measures": {"msg.count": {"main": {"subject": "person", "rows": {"a": {"v": 10}, "b": {"v": 10}, "c": {"v": 2}}}},
                     "meme.hot": {"main": {"subject": "group", "rows": {"hello": {"v": 5}}},
                                  "personal": {"subject": "person", "rows": {"a": {"v": 2}}}}}}


def manifest():
    return {"version": "1.0.0", "id": "test",
        "motions": {"rise": "fade-up"},
        "modules": {"rank": {"tier": "full", "accepts": ["prim:rank", "meme.hot::personal"]}},
        "groups": {"chapter": {"items": [
            {"id": "volume", "module": "rank", "source": "msg.count::main"},
            {"id": "personal", "module": "rank", "source": "meme.hot::personal"}]}},
        "defaultPlan": [{"id": "first", "group": "chapter"},
                        {"id": "second", "group": "chapter"}]}


def test_repeated_groups_are_distinct_and_outputs_remain_explicit():
    data, template = analysis(), manifest()
    original = deepcopy(data)
    result = expand(template, data)
    assert not result["issues"]
    assert [s["sectionIndex"] for s in result["scenes"]] == [0, 0, 1, 1]
    assert [s["groupBoundary"] for s in result["scenes"]] == ["start", "end", "start", "end"]
    assert [s["id"] for s in result["scenes"]] == ["first/volume", "first/personal", "second/volume", "second/personal"]
    assert result["scenes"][1]["modules"][0]["source"] == "meme.hot::personal"
    assert [r["rank"] for r in result["scenes"][0]["modules"][0]["payload"]["rows"]] == [1, 1, 3]
    assert data == original


def test_qualified_overrides_change_only_one_group_instance():
    plan = {"theme": "test", "mode": "default",
            "overrides": {"first/volume": {"hidden": True}}}
    result = expand(manifest(), analysis(), plan)
    assert [s["id"] for s in result["scenes"]] == ["first/personal", "second/volume", "second/personal"]
    assert [s["groupBoundary"] for s in result["scenes"]] == ["cut", "start", "end"]
    ambiguous = {**plan, "overrides": {"volume": {"hidden": True}}}
    result = expand(manifest(), analysis(), ambiguous)
    assert len(result["scenes"]) == 4
    assert result["issues"][0]["code"] == "unused_override"


def test_bound_and_compatible_capabilities_can_coexist():
    template = manifest()
    template["modules"]["rank"]["inputs"] = {"other": "meme.hot::personal"}
    result = paint(normalize_manifest(template), analysis(), {"module": "rank", "source": "msg.count::main"})
    assert result["payload"]["rows"][0]["value"] == 10
    assert result["inputs"]["other"]["rows"][0]["value"] == 2


def test_custom_plan_retains_user_data_operations():
    plan = {"theme": "test", "mode": "custom", "items": [
        {"id": "old", "tier": "full", "module": "rank", "source": "msg.count::main", "data": {"drop": ["a"]}}]}
    result = expand(manifest(), analysis(), plan)
    assert not result["issues"]
    assert [r["key"] for r in result["scenes"][0]["modules"][0]["payload"]["rows"]] == ["b", "c"]


def test_unavailable_slot_cannot_discard_another_slots_available_result():
    data = analysis()
    template = manifest()
    template["slotModules"] = {"split": {"tier": "half", "slots": ["left", "right"]}}
    plan = {"theme": "test", "mode": "custom", "items": [
        {"id": "mixed", "background": "split", "modules": [ {"module": "rank", "source": "msg.count::main"},
            {"module": "rank", "source": "meme.hot::personal"}]}]}
    data["results"]["msg.count"]["status"] = "failed"
    result = expand(template, data, plan)
    assert len(result["scenes"]) == 1
    instance = result["scenes"][0]["modules"][1]
    assert instance["slot"] == "right" and instance["slotIndex"] == 1
    assert instance["source"] == "meme.hot::personal"
    assert result["issues"][0]["where"] == "mixed.0"
    assert "按消息条数" in result["issues"][0]["message"]
    data["results"]["meme.hot"]["status"] = "failed"
    assert not expand(template, data, plan)["scenes"]



def test_output_reference_requires_both_coordinates():
    assert source_ref("meme.hot::personal") == {"itemId": "meme.hot", "outputId": "personal"}
    for bad in ("msg.count", "msg.count::missing", "msg.count::main::extra", {"itemId": "msg.count", "outputId": "main"}):
        with pytest.raises(LayoutError):
            source_ref(bad)


def test_materialized_group_ids_and_empty_groups_are_stable():
    template = manifest()
    first = expand(template, analysis())
    plan = {"theme": "test", "mode": "custom", "items": [
        {"id": "first", "group": "chapter", "items": [
            {"id": "volume", "module": "rank", "source": "msg.count::main"},
            {"id": "personal", "module": "rank", "source": "meme.hot::personal"}]},
        {"id": "second", "group": "chapter", "items": []}]}
    result = expand(template, analysis(), plan)
    assert [row["id"] for row in result["scenes"]] == [row["id"] for row in first["scenes"][:2]]
    assert not result["issues"]
    plan["items"] = [{"id": "", "items": [{"id": "root", "module": "rank", "source": "msg.count::main"}]}]
    assert expand(template, analysis(), plan)["scenes"][0]["id"] == "root"


@pytest.mark.parametrize("field,value", [("version", 1), ("formatVersion", 5), ("unsupported", [])])
def test_manifest_rejects_unknown_contract_fields(field, value):
    template = manifest()
    template[field] = value
    with pytest.raises(LayoutError):
        normalize_manifest(template)


def test_manifest_cannot_silently_accept_retired_module_or_plan_fields():
    template = manifest()
    template["modules"]["rank"]["kind"] = "compatible"
    with pytest.raises(LayoutError):
        normalize_manifest(template)
    template = manifest()
    template["groups"]["chapter"]["items"][0]["ops"] = {"limit": 3}
    with pytest.raises(LayoutError):
        normalize_manifest(template)
