from copy import deepcopy

import pytest

from app.compose.expand import expand
from app.compose.manifest import LayoutError, normalize_manifest
from tests.compose.test_named_outputs import analysis


def template():
    return {"version": "1.0.0", "id": "test", "motions": {"fade": "fade"}, "defaultMotion": "fade",
            "modules": {"summary": {"tier": "full", "renderer": "summary",
                "inputs": {"messages": "msg.count::main", "memes": "meme.hot::main"},
                "optionalInputs": ["messages", "memes"], "requiresAnyInput": True}},
            "defaultPlan": [{"id": "summary", "module": "summary"}]}


def test_sparse_summary_keeps_available_inputs_and_editor_scene():
    snapshot = analysis()
    snapshot["results"]["meme.hot"]["status"] = "failed"
    original = deepcopy(snapshot)
    result = expand(template(), snapshot)
    assert not result["issues"]
    assert list(result["scenes"][0]["modules"][0]["inputs"]) == ["messages"]
    assert snapshot == original


def test_private_composite_uses_member_keys_and_drops_unavailable_exclusions():
    snapshot = analysis()
    snapshot["privacy"] = {"hide": ["nickname", "excerpts"]}
    snapshot["results"]["meme.hot"]["status"] = "failed"
    manifest = template()
    data = {"inputDrops": {"messages": ["旧昵称"], "memes": ["旧正文"]}}
    manifest["defaultPlan"][0]["data"] = data
    layout = expand(manifest, snapshot, row_keys={"text": {"旧昵称": "正文 000001"}, "identity": {"旧昵称": "a"}})
    module = layout["scenes"][0]["modules"][0]
    assert module["ops"] == module["dataDefaults"] == {"inputDrops": {"messages": ["a"]}}
    assert [row["key"] for row in module["inputs"]["messages"]["rows"]] == ["b", "c"]
    assert data["inputDrops"]["memes"] == ["旧正文"]


def test_empty_summary_is_removed_by_composer_not_theme():
    snapshot = analysis()
    for result in snapshot["results"].values():
        result["status"] = "failed"
    result = expand(template(), snapshot)
    assert not result["scenes"]
    assert result["issues"][0]["code"] == "no_display_data"


@pytest.mark.parametrize("theme", ["standard", "emoji-pop"])
def test_sparse_group_omits_empty_stories_but_keeps_manual_layout(tmp_path, theme):
    from app.deliver.sample import read_manifest, template_root
    from app.ingest.identity import build_identity_index
    from app.measure.analysis import AnalysisSession
    from tests._helpers import msg, text_element, user, write_export
    from tests.fixture_messages import load_export

    records = [msg(msg_id=str(i), seq=i+1, ts=1793080800000+i*86400000,
                   sender=user(str(10001+i % 3), "群友"), elements=[text_element(text)])
               for i, text in enumerate(["在吗", "嗯", "没事", "明天见", "好"])]
    export = load_export(str(write_export(tmp_path, records)))
    session = AnalysisSession(export, build_identity_index(export.messages), "sparse")
    snapshot = session.run("sparse", item_ids=["msg.count", "meme.hot", "meme.stats", "life.newcomers",
        "word.habit", "word.punctPersona", "social.forward", "play.mbti", "pack.favorite", "rec.longest"])
    assert not session.engine.errors
    spec = read_manifest(template_root()/theme)
    layout = expand(spec, snapshot)
    names = {scene["id"].split("/")[-1] for scene in layout["scenes"]}
    assert names.isdisjoint({"mbti", "map", "newcomers", "forward", "habits", "details-media", "long-memes"})
    assert names.intersection({"lengths", "longreads"})
    assert [scene["index"] for scene in layout["scenes"]] == list(range(len(layout["scenes"])))
    module = "recap-forward" if theme == "standard" else "forward"
    plan = {"theme": theme, "mode": "custom", "items": [{"id": "kept", "module": module}]}
    manual = expand(spec, snapshot, plan)
    assert manual["scenes"][0]["modules"][0]["payload"]["value"] == 0


def test_positive_secondary_observation_preserves_group_page():
    from app.view.availability import has_group_content

    instance = {"inputSources": {"favorite": "pack.favorite::main", "records": "social.forward::summary"},
                "inputs": {"favorite": {"rows": [{"state": "not_applicable"}]}, "records": {"value": 0}}}
    assert not has_group_content(instance)
    instance["inputs"]["records"]["value"] = 1
    assert has_group_content(instance)


def test_required_input_still_blocks_summary_and_invalid_alias_fails():
    snapshot = analysis()
    snapshot["results"]["meme.hot"]["status"] = "failed"
    spec = template()
    spec["modules"]["summary"]["optionalInputs"] = ["messages"]
    assert not expand(spec, snapshot)["scenes"]
    spec["modules"]["summary"]["optionalInputs"] = ["unknown"]
    with pytest.raises(LayoutError, match="optionalInputs"):
        normalize_manifest(spec)
