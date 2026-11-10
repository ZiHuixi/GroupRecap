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
from tests.measure.legacy_adapter import emit_calculator_result
from app.pipeline import AnalyzeOptions, RunCache, run_analysis
from app.view.blocks import blocks


def test_structural_facts_match_original_details_and_keep_all_fit_observations(monkeypatch):
    path = Path(__file__).resolve().parents[2] / "templates/_toolkit/dataset/corpus.json"
    cache = RunCache()
    original = run_analysis(str(path), cache=cache, options=AnalyzeOptions(with_avatars=False, avatar_source="none", with_candidates=False))
    export = load_export(str(path))
    session = AnalysisSession(export, build_identity_index(export.messages), "struct-corpus")
    items = [key for key in ITEMS_BY_ID if key.startswith("struct.")]
    snapshot = session.run("struct-facts", item_ids=items)
    assert all(row["status"] == "ok" for row in snapshot["results"].values()), session.engine.errors
    for key in items:
        if key in ("struct.zipf", "struct.repeatPower"):
            continue
        writer = Emit(ITEMS_BY_ID[key], snapshot["roster"])
        payload = original.report["blocks"]["items"][key]["payload"]
        emit_calculator_result(None, writer, payload)
        assert snapshot["measures"][key] == writer.commit()[0], key
    values = sorted(cache.mining.word_freq.items(), key=lambda row: (-row[1], row[0]))[:500]
    zipf = snapshot["measures"]["struct.zipf"]["main"]
    assert len(zipf["rows"]) == len(values) > 30
    assert [(zipf["rows"][f"第 {index + 1} 名"]["x"]["word"], zipf["rows"][f"第 {index + 1} 名"]["v"])
            for index in range(len(values))] == values
    expected = original.report["blocks"]["items"]["struct.zipf"]["payload"]
    assert zipf["facts"] == {key: expected[key] for key in ("slope", "intercept", "note")}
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
