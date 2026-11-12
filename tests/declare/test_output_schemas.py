"""Closed extras prevent type/identity drift; only current revisions are accepted."""

import pytest

from app.declare.analysis import validate_analysis
from app.declare.registry import ITEMS_BY_ID
from app.declare.schemas import SCHEMAS
from app.measure.emit import Emit
from app.measure.runtime import validate_runtime
from app.view.blocks import blocks


def test_every_direct_writer_has_concrete_schemas_for_all_outputs():
    validate_runtime()
    for item in ITEMS_BY_ID.values():
        for output in item.outputs.values():
            assert output.schema in SCHEMAS
            assert output.schemaRevision >= 2


@pytest.mark.parametrize(
    "item_id,output_id,cell",
    [
        ("time.rhythm", "main", {"v": 0.5, "x": {"score": "0.5"}}),
        ("time.night", "main", {"v": 0.5, "x": {"undocumented": "secret"}}),
        ("time.hour", "personal", {"v": 1, "x": {"bins": [0] * 23}}),
        ("time.hour", "personal", {"v": 1, "x": {"bins": [False] * 24}}),
        ("word.cloud", "main", {"v": 1, "x": {"topSenderPid": "missing"}}),
        ("social.focus", "main", {"v": 0.5, "x": {"target": "missing"}}),
        ("social.community", "main", {"v": 1, "x": {"members": ["missing"]}}),
    ],
)
def test_emit_rejects_invalid_extra_fields_before_item_commit(item_id, output_id, cell):
    writer = Emit(ITEMS_BY_ID[item_id], ["person"])
    if writer.item.outputs[output_id].subject == "person":
        writer.person(output_id, "person", **cell)
    else:
        writer.group(output_id, "word", **cell)
    with pytest.raises(ValueError):
        writer.commit()


@pytest.mark.parametrize("revision", [1, 999])
def test_non_current_revision_is_rejected(revision):
    item_id = "time.golden"
    item = ITEMS_BY_ID[item_id]
    historical = {
        "version": 2,
        "analysisId": "old",
        "roster": [{"pid": "p"}],
        "results": {
            item_id: {"status": "ok", "outputRevisions": {key: revision for key in item.outputs}}
        },
        "measures": {
            item_id: {
                "main": {
                    "subject": "group",
                    "rows": {
                        ".": {
                            "v": 3,
                            "d": "3 条",
                            "x": {"who": "", "filename": "", "text": "旧时间", "ts": 0},
                        }
                    },
                },
                "personal": {"subject": "person", "rows": {"p": {"v": 2}}},
            }
        },
    }
    with pytest.raises(ValueError):
        validate_analysis(historical)
    view = blocks(historical, items=[item_id])
    assert not view["blocks"]
    assert view["diagnostics"][0]["code"] == "incompatible_revision"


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
