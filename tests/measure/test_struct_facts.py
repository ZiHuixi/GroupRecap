"""Structural statistics retain full scalars, details and fit observations."""
from copy import deepcopy
from pathlib import Path

from app.declare.registry import ITEMS_BY_ID
from app.ingest.identity import build_identity_index
from app.ingest.qce import load_export
from app.measure.analysis import AnalysisSession
from app.measure.emit import Emit
from app.measure.context import InsightContext
from app.measure import runtime
from app.view.blocks import blocks


def test_structural_facts_match_original_details_and_keep_all_fit_observations(monkeypatch):
    path = Path(__file__).resolve().parents[2] / "templates/_toolkit/dataset/corpus.json"
    export = load_export(str(path))
    session = AnalysisSession(export, build_identity_index(export.messages), "struct-corpus")
    items = [key for key in ITEMS_BY_ID if key.startswith("struct.")]
    snapshot = session.run("struct-facts", item_ids=items)
    assert all(row["status"] == "ok" for row in snapshot["results"].values()), session.engine.errors
    zipf = snapshot["measures"]["struct.zipf"]["main"]
    values = [row["v"] for row in zipf["rows"].values()]
    assert len(values) > 30
    assert values == sorted(values, reverse=True)
    assert set(zipf["facts"]) >= {"slope", "intercept", "note"}
    before = deepcopy(snapshot)
    default = blocks(snapshot, items=["struct.zipf"])["blocks"]["struct.zipf"]["main"]
    expanded = blocks(snapshot, items=["struct.zipf"], rule={"top": 200})["blocks"]["struct.zipf"]["main"]
    assert len(default["bins"]) == 30 and len(expanded["bins"]) == min(200, len(values))
    assert [row["key"] for row in expanded["bins"]] == [f"第 {index + 1} 名" for index in range(len(expanded["bins"]))]
    assert snapshot == before
    def forbidden(*args, **kwargs):
        raise AssertionError("Structural calculation used a presentation/ledger adapter")
    monkeypatch.setattr(InsightContext, "offer", forbidden, raising=False)
    monkeypatch.setattr(runtime, "emit_calculator_result", forbidden, raising=False)
    assert all(row["status"] == "ok" for row in session.run("independent-struct", item_ids=items)["results"].values())
