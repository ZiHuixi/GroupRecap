"""Compare real calculators against the migration source on synthetic corpus."""
from pathlib import Path
from types import SimpleNamespace

from app.declare.registry import ITEMS_BY_ID
from app.ingest.identity import build_identity_index
from app.ingest.qce import load_export
from app.measure.analysis import AnalysisSession
from app.measure.emit import Emit
from app.measure import runtime
from tests.measure.legacy_adapter import emit_calculator_result
from app.declare.schemas import SCHEMAS
from app.pipeline import AnalyzeOptions, run_analysis
from tests.measure.test_text_alignment import CORRECTED_WORD_ITEMS, assert_word_source_alignment


def test_existing_personal_numeric_facts_and_distributions_survive(monkeypatch):
    path = Path(__file__).resolve().parents[2] / "templates/_toolkit/dataset/corpus.json"
    original = run_analysis(str(path), options=AnalyzeOptions(with_avatars=False, avatar_source="none", with_candidates=False))
    export = load_export(str(path))
    session = AnalysisSession(export, build_identity_index(export.messages), "synthetic-corpus")
    snapshot = session.run("migration-equivalence")
    assert len(snapshot["results"]) == 207
    assert all(row["status"] == "ok" for row in snapshot["results"].values()), session.engine.errors
    for item_id, ledger in original.ledger.items():
        if item_id in CORRECTED_WORD_ITEMS or item_id in {"emote.byHour", "emote.byMonth", "emote.byWeek", "emote.heat", "emote.ribbon"}:
            # The old positional join attributed text tokens to image senders.
            # Word values are checked against source identities below; the five
            # temporal emote items now intentionally use the confirmed four-kind scope.
            continue
        item = ITEMS_BY_ID[item_id]
        output_id = "main" if item.outputs["main"].subject == "person" else "personal"
        rows = snapshot["measures"][item_id][output_id]["rows"]
        for pid, value in ledger.get("v", {}).items():
            if value is not None:
                assert rows[pid].get("v") == value, (item_id, pid)
    assert_word_source_alignment(snapshot, session)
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
        emit_calculator_result(None, writer, block["payload"])
        expected = writer.commit()[0]
        actual = snapshot["measures"][item_id]
        if item_id == "group.profile":
            # Speaker count is the selected speech population; raw identity
            # diagnostics retain their separate full-input count.
            speakers = sum(member["messages"] > 0 for member in snapshot["roster"])
            checks = {row["cell"]["x"]["label"]: row["cell"] for row in actual["main"]["detail"]}
            assert checks["发言人数"]["v"] == speakers
            if "发言覆盖率" in checks:
                assert checks["发言覆盖率"]["v"] == round(speakers/export.chat_info.member_count*100, 1)
            def metadata_without_population(output):
                return {**output, "main": {**output["main"], "detail": [row for row in output["main"]["detail"]
                        if row["cell"]["x"]["label"] not in ("发言人数", "发言覆盖率")]}}
            assert metadata_without_population(expected) == metadata_without_population(actual)
            continue
        assert expected == actual, item_id

    def forbidden_adapter(*args, **kwargs):
        raise AssertionError("A direct writer invoked the temporary row adapter")
    direct = [key for key, fn in runtime.load_calculators().items() if fn.direct_emit]
    assert {"group.profile", "qa.seqGap", "word.cloud"} <= set(direct)
    monkeypatch.setattr(runtime, "emit_calculator_result", forbidden_adapter, raising=False)
    direct_snapshot = session.run("direct-writers", item_ids=direct)
    assert all(row["status"] == "ok" for row in direct_snapshot["results"].values()), session.engine.errors
    for key in direct:
        assert direct_snapshot["measures"][key] == snapshot["measures"][key]


def test_simple_personal_writers_preserve_cells_without_payload_or_ledger_helpers(monkeypatch):
    import importlib
    from app.measure.context import InsightContext
    path = Path(__file__).resolve().parents[2] / "templates/_toolkit/dataset/corpus.json"
    original = run_analysis(str(path), options=AnalyzeOptions(with_avatars=False, avatar_source="none", with_candidates=False))
    export = load_export(str(path))
    session = AnalysisSession(export, build_identity_index(export.messages), "synthetic-corpus")
    items = [item.id for item in ITEMS_BY_ID.values() if item.outputs["main"].schema in SCHEMAS
             and len(item.outputs) == 1 and SCHEMAS[item.outputs["main"].schema].facts.fields == SCHEMAS["social.forward/main"].facts.fields
             and not SCHEMAS[item.outputs["main"].schema].extra.fields
             and item.domain not in ("time", "msg", "group", "qa", "word")]
    # Word ownership corrections have independent source-identity fixtures;
    # they intentionally differ from the old positional join.
    # The old report's sender message_count includes messages later filtered out;
    # default n was taken from the calculator's selected message set instead.
    counts = {row["pid"]: row["messages"] for row in session.roster() if row["messages"]}
    context = SimpleNamespace(_ledger=original.ledger, _floors={}, keys_of=lambda: list(counts),
                              count_of=lambda key: counts.get(key, 0))
    snapshot = session.run("simple-person-facts", item_ids=items)
    for item_id in items:
        writer = Emit(ITEMS_BY_ID[item_id], snapshot["roster"])
        payload = original.report["blocks"]["items"].get(item_id, {}).get("payload")
        emit_calculator_result(context, writer, payload)
        expected = writer.commit()[0]
        if item_id == "cmp.dayNight":
            # This explanatory string now reflects effective hours; cells and
            # the participant count must still match the original calculation.
            note = snapshot["measures"][item_id]["main"]["facts"]["note"]
            assert note.startswith("0–6 点（终点不含）")
            expected["main"]["facts"]["note"] = note
        if item_id == "emote.count":
            # Unicode emoji are aligned by stable identity, not a display name.
            expected["main"]["facts"]["note"] = snapshot["measures"][item_id]["main"]["facts"]["note"]
        assert snapshot["measures"][item_id] == expected, item_id

    def forbidden(*args, **kwargs):
        raise AssertionError("Direct personal calculations must not build rankings or a ledger")
    monkeypatch.setattr(InsightContext, "offer", forbidden, raising=False)
    monkeypatch.setattr(runtime, "emit_calculator_result", forbidden, raising=False)
    for domain in {key.split(".")[0] for key in items}:
        module = importlib.import_module("app.measure.domains." + domain)
        for name in ("rank_rows", "rank_payload"):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, forbidden)
    independent = session.run("independent-simple-person-facts", item_ids=items)
    assert all(value["status"] == "ok" for value in independent["results"].values()), session.engine.errors
