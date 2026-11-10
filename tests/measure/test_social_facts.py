"""Social outputs preserve topology and references without presentation builders."""
from copy import deepcopy
from pathlib import Path

from app.declare.registry import ITEMS_BY_ID
from app.ingest.identity import build_identity_index
from app.ingest.qce import load_export
from app.measure.analysis import AnalysisSession
from app.measure.context import InsightContext
from app.measure import runtime
from app.pipeline import AnalyzeOptions, run_analysis
from app.core.insights.base import InsightContext as LegacyContext
from app.core.insights.social import _graph as legacy_graph
from app.view.blocks import blocks


def test_social_network_facts_match_original_topology_and_keep_all_community_members(monkeypatch):
    path = Path(__file__).resolve().parents[2] / "templates/_toolkit/dataset/corpus.json"
    original = run_analysis(str(path), options=AnalyzeOptions(with_avatars=False, avatar_source="none", with_candidates=False))
    export = load_export(str(path))
    session = AnalysisSession(export, build_identity_index(export.messages), "social-corpus")
    legacy_context = LegacyContext(session.preprocessing.messages({}, {}).kept, session.identity)
    items = [key for key in ITEMS_BY_ID if key.startswith("social.")]
    assert all(runtime.load_calculators()[key].direct_emit for key in items)
    def forbidden(*args, **kwargs):
        raise AssertionError("Social calculation called a presentation or ledger builder")
    monkeypatch.setattr(InsightContext, "offer", forbidden, raising=False)
    monkeypatch.setattr(InsightContext, "pair_rows", forbidden, raising=False)
    monkeypatch.setattr(runtime, "emit_calculator_result", forbidden, raising=False)
    snapshot = session.run("social-facts", item_ids=items)
    assert all(row["status"] == "ok" for row in snapshot["results"].values()), session.engine.errors
    before = deepcopy(snapshot)
    views = blocks(snapshot)
    for item_id in ("social.at", "social.reply"):
        # The old rendered graph truncated edges at 40. Compare its independent
        # complete aggregation, so a display cap cannot define canonical facts.
        expected_nodes, expected_edges = legacy_graph(legacy_context, legacy_context.at_edges if item_id == "social.at" else legacy_context.reply_edges)
        actual = snapshot["measures"][item_id]["main"]
        assert {(row["source"], row["target"]): row["v"] for row in actual["edges"]} == expected_edges
        assert {key: row["v"] for key, row in actual["rows"].items()} == {key: legacy_context.count_of(key) for key in expected_nodes}
        assert all(not row.get("x") for row in actual["rows"].values())
        names = {row["pid"]: row["name"] for row in snapshot["roster"]}
        assert all(row["name"] == names[row["key"]] for row in views["blocks"][item_id]["main"]["nodes"])
    communities = snapshot["measures"]["social.community"]["main"]["rows"]
    members = [pid for cell in communities.values() for pid in cell["x"]["members"]]
    assert len(members) == len(set(members))
    assert all(cell["v"] == len(cell["x"]["members"]) for cell in communities.values())
    for item_id in ("social.balance", "social.arrow"):
        expected = original.report["blocks"]["items"].get(item_id, {}).get("payload", {}).get("pairs", [])
        actual = snapshot["measures"][item_id]["main"]["rows"].values()
        assert {(row["x"]["a"], row["x"]["b"]): row["v"] for row in actual} == {
            (row["a"], row["b"]): row["value"] for row in expected}
    isolated = views["blocks"]["social.isolated"]["main"]["rows"]
    expected = original.report["blocks"]["items"]["social.isolated"]["payload"]["rows"]
    assert {row["key"]: row["value"] for row in isolated} == {row["key"]: row["value"] for row in expected}
    assert snapshot == before
