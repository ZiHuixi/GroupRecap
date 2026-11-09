"""Compare real calculators against the migration source on synthetic corpus."""
from pathlib import Path

from app.declare.registry import ITEMS_BY_ID
from app.ingest.identity import build_identity_index
from app.ingest.qce import load_export
from app.measure.analysis import AnalysisSession
from app.pipeline import AnalyzeOptions, run_analysis


def test_existing_personal_numeric_facts_and_distributions_survive():
    path = Path(__file__).resolve().parents[2] / "templates/_toolkit/dataset/corpus.json"
    original = run_analysis(str(path), options=AnalyzeOptions(with_avatars=False, avatar_source="none", with_candidates=False))
    export = load_export(str(path))
    session = AnalysisSession(export, build_identity_index(export.messages), "synthetic-corpus")
    snapshot = session.run("migration-equivalence")
    assert len(snapshot["results"]) == 207
    assert all(row["status"] == "ok" for row in snapshot["results"].values()), session.engine.errors
    for item_id, ledger in original.ledger.items():
        item = ITEMS_BY_ID[item_id]
        output_id = "main" if item.outputs["main"].subject == "person" else "personal"
        rows = snapshot["measures"][item_id][output_id]["rows"]
        for pid, value in ledger.get("v", {}).items():
            if value is not None:
                assert rows[pid].get("v") == value, (item_id, pid)
    for pid, shape in original.shape.items():
        for item_id, key in (("time.hour", "hour"), ("time.weekday", "week")):
            assert snapshot["measures"][item_id]["personal"]["rows"][pid]["x"]["bins"] == shape[key]
