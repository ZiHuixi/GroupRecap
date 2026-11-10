"""Closed extras prevent silent type/identity drift and retain explicit readers."""
from copy import deepcopy

import pytest

from app.declare.analysis import validate_analysis
from app.declare.registry import ITEMS_BY_ID
from app.declare.schemas import SCHEMAS
from app.measure.emit import Emit
from app.measure.runtime import load_calculators
from app.view.blocks import blocks


def test_every_direct_writer_has_concrete_schemas_for_all_outputs():
    for item_id, calculator in load_calculators().items():
        if calculator.direct_emit:
            for output in ITEMS_BY_ID[item_id].outputs.values():
                assert output.schema in SCHEMAS
                assert output.schemaRevision == 2


@pytest.mark.parametrize("item_id,output_id,cell", [
    ("time.rhythm", "main", {"v": .5, "x": {"score": "0.5"}}),
    ("time.night", "main", {"v": .5, "x": {"undocumented": "secret"}}),
    ("time.hour", "personal", {"v": 1, "x": {"bins": [0] * 23}}),
    ("time.hour", "personal", {"v": 1, "x": {"bins": [False] * 24}}),
    ("word.cloud", "main", {"v": 1, "x": {"topSenderPid": "missing"}}),
    ("social.focus", "main", {"v": .5, "x": {"target": "missing"}}),
    ("social.community", "main", {"v": 1, "x": {"members": ["missing"]}}),
])
def test_emit_rejects_invalid_extra_fields_before_item_commit(item_id, output_id, cell):
    writer = Emit(ITEMS_BY_ID[item_id], ["person"])
    if writer.item.outputs[output_id].subject == "person":
        writer.person(output_id, "person", **cell)
    else:
        writer.group(output_id, "word", **cell)
    with pytest.raises(ValueError):
        writer.commit()


def test_supported_historical_revision_is_readable_but_future_revision_is_diagnosed():
    item_id = "time.golden"
    item = ITEMS_BY_ID[item_id]
    historical = {"version": 2, "analysisId": "old", "roster": [{"pid": "p"}],
        "results": {item_id: {"status": "ok", "outputRevisions": {key: 1 for key in item.outputs}}},
        "measures": {item_id: {"main": {"subject": "group", "rows": {
            ".": {"v": 3, "d": "3 条", "x": {"who": "", "filename": "", "text": "旧时间", "ts": 0}}}},
            "personal": {"subject": "person", "rows": {"p": {"v": 2}}}}}}
    validate_analysis(historical)
    assert blocks(historical, items=[item_id])["blocks"][item_id]["main"]["value"] == 3
    future = deepcopy(historical)
    future["results"][item_id]["outputRevisions"]["main"] = 999
    with pytest.raises(ValueError):
        validate_analysis(future)
    assert blocks(future, items=[item_id])["diagnostics"][0]["code"] == "incompatible_revision"


def test_person_networks_reject_non_roster_nodes_and_untyped_edge_metadata():
    writer = Emit(ITEMS_BY_ID["social.at"], ["a", "b"])
    writer.group("main", "not-a-member", v=1)
    with pytest.raises(ValueError, match="person graph node"):
        writer.commit()
    writer = Emit(ITEMS_BY_ID["social.at"], ["a", "b"])
    writer.group("main", "a", v=1)
    writer.group("main", "b", v=1)
    writer.edge("main", "edge", "a", "b", v=1, x={"undocumented": "identity"})
    with pytest.raises(ValueError):
        writer.commit()
