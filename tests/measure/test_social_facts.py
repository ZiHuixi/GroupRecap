"""Social outputs preserve topology and references without presentation builders."""

from copy import deepcopy
from pathlib import Path

from app.declare.registry import ITEMS_BY_ID
from app.ingest.identity import build_identity_index
from app.ingest.qce import load_export
from app.measure.analysis import AnalysisSession
from app.measure.context import InsightContext
from app.measure import runtime
from app.view.blocks import blocks


def test_social_network_facts_match_original_topology_and_keep_all_community_members(monkeypatch):
    path = Path(__file__).resolve().parents[2] / "templates/_toolkit/dataset/corpus.json"
    export = load_export(str(path))
    session = AnalysisSession(export, build_identity_index(export.messages), "social-corpus")
    items = [key for key in ITEMS_BY_ID if key.startswith("social.")]
    from app.declare.recipes import RECIPES

    assert all(key in RECIPES for key in items)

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
        from collections import Counter

        edges = Counter()
        messages = session.preprocessing.messages({}, {}).kept
        for message in messages:
            targets = (
                [m.uin for m in message.mentions if m.at_type != 1]
                if item_id == "social.at"
                else [message.reply_to.sender_uin]
                if message.reply_to
                else []
            )
            for target in targets:
                if (
                    target in {row["pid"] for row in snapshot["roster"]}
                    and target != message.sender.uin
                ):
                    edges[(message.sender.uin, target)] += 1
        expected_edges = dict(edges)
        actual = snapshot["measures"][item_id]["main"]
        assert {
            (row["source"], row["target"]): row["v"] for row in actual["edges"]
        } == expected_edges
        assert all(not row.get("x") for row in actual["rows"].values())
        names = {row["pid"]: row["name"] for row in snapshot["roster"]}
        assert all(
            row["name"] == names[row["key"]] for row in views["blocks"][item_id]["main"]["nodes"]
        )
    communities = snapshot["measures"]["social.community"]["main"]["rows"]
    members = [pid for cell in communities.values() for pid in cell["x"]["members"]]
    assert len(members) == len(set(members))
    assert all(cell["v"] == len(cell["x"]["members"]) for cell in communities.values())
    for item_id in ("social.balance", "social.arrow"):
        for cell in snapshot["measures"][item_id]["main"]["rows"].values():
            assert cell["x"]["a"] in {row["pid"] for row in snapshot["roster"]}
            assert cell["x"]["b"] in {row["pid"] for row in snapshot["roster"]}
    assert snapshot == before
