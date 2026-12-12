"""Closed extras prevent type/identity drift across supported revisions."""

import pytest
import json
from pathlib import Path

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
            first_revision = {'media.voice', 'media.voiceLength', 'media.call', 'share.miniApp',
                              'share.videoFeed', 'share.article', 'play.solitaire', 'play.wallet'}
            assert output.schemaRevision >= (1 if item.id in first_revision else 2)


def test_shipped_toolkit_fixture_uses_current_output_contracts():
    path = Path(__file__).resolve().parents[2] / "templates/_toolkit/dataset/analysis.json"
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    # AI, review, editor and theme tools share this example. Recompute affected
    # facts when their contract changes; relabeling old facts as current would
    # conceal incompatible semantics such as the old exclusive meme categories.
    validate_analysis(snapshot)
    evidence = snapshot["measures"]["meme.verdicts"]
    assert set(evidence["main"]["rows"]) == {"多人使用", "跨日使用", "多轮复用", "有字面变体"}
    speakers = {m["pid"] for m in snapshot["roster"] if m["messages"]}
    assert speakers
    for pid, row in evidence["personal"]["rows"].items():
        if pid not in speakers:
            # A known join with no messages has a zero projection, no derived text.
            assert row == {"n": 0, "v": 0}
            continue
        assert row["v"] == row["x"]["total"]
        assert row["d"] == "使用过 %d 种表达" % row["v"]


@pytest.mark.parametrize(
    "item_id,output_id,cell",
    [
        ("time.rhythm", "main", {"v": 0.5, "x": {"score": "0.5"}}),
        ("time.night", "main", {"v": 0.5, "x": {"undocumented": "secret"}}),
        ("time.hour", "personal", {"v": 1, "x": {"bins": [0] * 23}}),
        ("time.hour", "personal", {"v": 1, "x": {"bins": [False] * 24}}),
        ("time.hour", "personal", {"v": 1, "x": {"hoursByIndex": {"24": {}}}}),
        ("time.hour", "personal", {"v": 1, "x": {"hoursByIndex": {"0": {"members": ["missing"]}}}}),
        ("time.hour", "personal", {"v": 1, "x": {"hours": [{}] * 24}}),
        ("word.cloud", "main", {"v": 1, "x": {"topSenderPid": "missing"}}),
        ("social.focus", "main", {"v": 0.5, "x": {"target": "missing"}}),
        ("time.hour", "main", {"v": 1, "x": {"members": ["missing"]}}),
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
