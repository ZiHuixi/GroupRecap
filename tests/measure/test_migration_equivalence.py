"""Compare real calculators against the migration source on synthetic corpus."""
from pathlib import Path

from app.declare.registry import ITEMS_BY_ID
from app.ingest.identity import build_identity_index
from app.ingest.qce import load_export
from app.measure.analysis import AnalysisSession
from app.measure.emit import Emit
from app.measure import runtime
from app.pipeline import AnalyzeOptions, run_analysis


def test_existing_personal_numeric_facts_and_distributions_survive(monkeypatch):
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
    # Direct writers must preserve the entire heterogeneous check tables, not
    # just the main scalar or their row count.
    for item_id, block in original.report["blocks"]["items"].items():
        if item_id.split(".", 1)[0] not in ("group", "qa"):
            continue
        if item_id == "group.filter":
            # The old calculator read total_input from a camelCase mapping,
            # displaying 0 original messages. Compare against the actual
            # filtering facts, rather than preserving that display bug.
            checks = {row["cell"]["x"]["label"]: row["cell"] for row in snapshot["measures"][item_id]["main"]["detail"]}
            stats = original.report["meta"]["filter"]
            assert checks["原始条数"]["v"] == stats["totalInput"]
            assert checks["保留条数"]["v"] == stats["kept"]
            assert checks["剔除条数"]["v"] == stats["totalInput"] - stats["kept"]
            continue
        writer = Emit(ITEMS_BY_ID[item_id], snapshot["roster"])
        runtime.emit_calculator_result(None, writer, block["payload"])
        assert writer.commit()[0] == snapshot["measures"][item_id], item_id

    def forbidden_adapter(*args, **kwargs):
        raise AssertionError("A direct writer invoked the temporary row adapter")
    direct = [key for key, fn in runtime.load_calculators().items() if fn.direct_emit]
    assert {"group.profile", "qa.seqGap", "word.cloud"} <= set(direct)
    monkeypatch.setattr(runtime, "emit_calculator_result", forbidden_adapter)
    direct_snapshot = session.run("direct-writers", item_ids=direct)
    assert all(row["status"] == "ok" for row in direct_snapshot["results"].values()), session.engine.errors
    for key in direct:
        assert direct_snapshot["measures"][key] == snapshot["measures"][key]
