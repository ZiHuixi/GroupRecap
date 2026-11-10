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
    return {"id": "test", "formatVersion": 5,
        "motions": {"rise": "fade-up"},
        "modules": {"rank": {"span": "full", "accepts": ["prim:rank", {"itemId": "meme.hot", "outputId": "personal"}]}},
        "groups": {"chapter": {"items": [
            {"kind": "module", "id": "volume", "module": "rank", "source": {"itemId": "msg.count", "outputId": "main"}},
            {"kind": "module", "id": "personal", "module": "rank", "source": {"itemId": "meme.hot", "outputId": "personal"}}]}},
        "defaultPlan": [{"kind": "group", "id": "first", "group": "chapter"},
                        {"kind": "group", "id": "second", "group": "chapter"}]}


def test_repeated_groups_are_distinct_and_outputs_remain_explicit():
    data, template = analysis(), manifest()
    original = deepcopy(data)
    result = expand(template, data)
    assert not result["issues"]
    assert [s["sectionIndex"] for s in result["scenes"]] == [0, 0, 1, 1]
    assert [s["boundary"] for s in result["scenes"]] == ["start", "end", "start", "end"]
    assert [s["id"] for s in result["scenes"]] == ["first/volume", "first/personal", "second/volume", "second/personal"]
    assert result["scenes"][1]["instances"][0]["source"] == {"itemId": "meme.hot", "outputId": "personal"}
    assert [r["rank"] for r in result["scenes"][0]["instances"][0]["payload"]["rows"]] == [1, 1, 3]
    assert data == original


def test_qualified_overrides_change_only_one_group_instance():
    plan = {"version": 5, "template": "test", "mode": "default",
            "overrides": {"first/volume": {"hidden": True}}}
    result = expand(manifest(), analysis(), plan)
    assert [s["id"] for s in result["scenes"]] == ["first/personal", "second/volume", "second/personal"]
    assert [s["boundary"] for s in result["scenes"]] == ["cut", "start", "end"]
    ambiguous = {**plan, "overrides": {"volume": {"hidden": True}}}
    result = expand(manifest(), analysis(), ambiguous)
    assert len(result["scenes"]) == 4
    assert result["issues"][0]["code"] == "unused_override"


def test_bound_and_compatible_capabilities_can_coexist():
    template = manifest()
    template["modules"]["rank"]["inputs"] = {"other": {"itemId": "meme.hot", "outputId": "personal"}}
    result = paint(normalize_manifest(template), analysis(), {"module": "rank", "source": {"itemId": "msg.count", "outputId": "main"}})
    assert result["payload"]["rows"][0]["value"] == 10
    assert result["inputs"]["other"]["rows"][0]["value"] == 2


def test_v4_custom_plan_retains_user_data_operations():
    plan = {"version": 4, "theme": "test", "mode": "custom", "items": [
        {"id": "old", "tier": "full", "module": "rank", "source": "msg.count", "data": {"drop": ["a"]}}]}
    result = expand(manifest(), analysis(), plan)
    assert not result["issues"]
    assert [r["key"] for r in result["scenes"][0]["instances"][0]["payload"]["rows"]] == ["b", "c"]


def test_unavailable_slot_cannot_discard_another_slots_available_result():
    data = analysis()
    template = manifest()
    template["slotModules"] = {"split": {"span": "half", "slots": ["left", "right"]}}
    plan = {"version": 5, "template": "test", "mode": "custom", "nodes": [
        {"id": "mixed", "kind": "slot-page", "slotModule": "split", "contents": {
            "left": {"module": "rank", "source": {"itemId": "msg.count", "outputId": "main"}},
            "right": {"module": "rank", "source": {"itemId": "meme.hot", "outputId": "personal"}}}}]}
    data["results"]["msg.count"]["status"] = "failed"
    result = expand(template, data, plan)
    assert len(result["scenes"]) == 1
    instance, = result["scenes"][0]["instances"]
    assert instance["slot"] == "right" and instance["slotIndex"] == 1
    assert instance["source"] == {"itemId": "meme.hot", "outputId": "personal"}
    assert result["issues"][0]["id"] == "mixed.0"
    assert "按消息条数" in result["issues"][0]["message"]
    data["results"]["meme.hot"]["status"] = "failed"
    assert not expand(template, data, plan)["scenes"]


def test_editor_source_token_preserves_named_output_while_legacy_ids_use_main():
    assert source_ref("msg.count", legacy=True) == {"itemId": "msg.count", "outputId": "main"}
    assert source_ref("meme.hot::personal", legacy=True) == {
        "itemId": "meme.hot", "outputId": "personal"
    }
    with pytest.raises(LayoutError):
        source_ref("meme.hot::missing", legacy=True)
