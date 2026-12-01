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


def test_empty_summary_is_removed_by_composer_not_theme():
    snapshot = analysis()
    for result in snapshot["results"].values():
        result["status"] = "failed"
    result = expand(template(), snapshot)
    assert not result["scenes"]
    assert result["issues"][0]["code"] == "no_display_data"


def test_required_input_still_blocks_summary_and_invalid_alias_fails():
    snapshot = analysis()
    snapshot["results"]["meme.hot"]["status"] = "failed"
    spec = template()
    spec["modules"]["summary"]["optionalInputs"] = ["messages"]
    assert not expand(spec, snapshot)["scenes"]
    spec["modules"]["summary"]["optionalInputs"] = ["unknown"]
    with pytest.raises(LayoutError, match="optionalInputs"):
        normalize_manifest(spec)
