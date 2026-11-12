"""Group rankings and their personal projections have separate durable addresses."""

from pathlib import Path

import pytest

from app.declare.analysis import validate_analysis
from app.declare.params import effective_values
from app.declare.privacy import schema_for
from app.declare.registry import ITEMS_BY_ID
from app.declare.sources import effective_keys
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.identity import build_identity_index
from app.ingest.privacy import PrivacyPolicy
from app.ingest.qce import load_export
from app.measure import runtime
from app.measure.analysis import AnalysisSession
from app.measure.engine import Context
from app.measure.emit import Emit
from app.measure.toolkit.chains import Chain
from app.measure.toolkit.shortmeme import ShortMeme, ShortMemeResult, NumericString, NumericResult
from tests.measure.test_unicode_facts import session_for


DUAL = [
    "emoji.top",
    "market.top",
    "media.cards",
    "media.links",
    "meme.short",
    "meme.numeric",
    "meme.chain",
]


@pytest.mark.parametrize("item_id", DUAL)
def test_initial_person_only_contract_is_rejected(tmp_path, item_id):
    session = session_for(tmp_path, [("10001", "普通内容"), ("10002", "另一条内容")])
    historical = session.run("old", item_ids=["emoji.count"])
    historical["results"] = {
        item_id: {"status": "ok", "computeRevision": 1, "outputRevisions": {"main": 1}}
    }
    historical["measures"] = {
        item_id: {"main": {"subject": "person", "rows": {"10001": {"v": 2}, "10002": {"v": 1}}}}
    }
    with pytest.raises(ValueError):
        validate_analysis(historical)


def test_full_candidate_pool_and_repeated_chain_texts_are_preserved(tmp_path):
    # Personal best hits must include candidates beyond the default 30-row view.
    session = session_for(tmp_path, [("10001", "候选31 9031"), ("10002", "普通内容")])
    from app.measure.recipes import execute
    from app.declare.recipes import RECIPES
    from app.measure.datasets.culture import CultureDataset

    for item_id in ("meme.short", "meme.numeric", "meme.chain"):
        item = ITEMS_BY_ID[item_id]
        params = effective_values(effective_keys(item))
        sources, _ = session.preprocessing.graph.resolve(item.sources, params, "fixture")
        ctx = session.preprocessing.context(Context(item_id, params, sources))
        ctx.current_item = item_id
        if item_id == "meme.short":
            ctx.short_memes = ShortMemeResult(
                [
                    ShortMeme("候选%02d" % index, 100 - index, 2, 0.5, "◇", False, 0, 0)
                    for index in range(32)
                ]
            )
        elif item_id == "meme.numeric":
            ctx.numerics = NumericResult(
                [NumericString(str(9000 + index), 100 - index, 2, 3, 0.25) for index in range(32)]
            )
        else:
            ctx.chains = [
                Chain(
                    "重复正文",
                    5,
                    ["同名"],
                    60,
                    1793080800000 + index * 60000,
                    "同名",
                    "10001",
                    "10001",
                    index,
                )
                for index in range(2)
            ]
        writer = Emit(item, session.roster())
        if item_id == "meme.short":
            ctx.short_meme_facts = CultureDataset.build(ctx.short_memes, ctx.message_facts, "short")
        elif item_id == "meme.numeric":
            ctx.numeric_facts = CultureDataset.build(ctx.numerics, ctx.message_facts, "numeric")
        execute(RECIPES[item_id], ctx, writer)
        measures, _ = writer.commit()
        if item_id == "meme.chain":
            assert len(measures["main"]["rows"]) == 2
            assert measures["personal"]["rows"]["10001"]["v"] == 2
            assert all(
                row["x"]["initiator"] == "10001" for row in measures["main"]["rows"].values()
            )
            snapshot = session.run("privacy", item_ids=["emoji.count"])
            snapshot["results"] = {
                item_id: {"status": "ok", "outputRevisions": {key: 2 for key in item.outputs}}
            }
            snapshot["measures"] = {item_id: measures}
            schemas = {
                (item_id, output_id): schema_for(item_id, output)
                for output_id, output in item.outputs.items()
            }
            public = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode("public"), schemas)
            assert all(
                row["x"]["initiator"] != "10001"
                for row in public["measures"][item_id]["main"]["rows"].values()
            )
            validate_analysis(public)
        else:
            assert len(measures["main"]["rows"]) == 32
            assert measures["personal"]["rows"]["10001"]["v"] == 1
            assert measures["personal"]["rows"]["10001"]["x"]["candidates"] == 32


def test_dual_rank_calculators_do_not_build_presentations_or_ledger(monkeypatch):
    import importlib
    from app.measure.context import InsightContext

    def forbidden(*args, **kwargs):
        raise AssertionError("Group and personal facts must be written directly")

    monkeypatch.setattr(InsightContext, "offer", forbidden, raising=False)
    monkeypatch.setattr(runtime, "emit_calculator_result", forbidden, raising=False)
    for domain in ("emoji", "market", "media", "meme"):
        module = importlib.import_module(
            "app.measure.recipe_culture"
            if domain == "meme"
            else "app.measure.recipe_resources"
            if domain == "media"
            else "app.measure.recipe_" + domain
            if domain in ("emoji", "market")
            else "app.measure.domains." + domain
        )
        for name in ("hand", "rank_payload", "keyed_rows", "_text_rows"):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, forbidden)
    path = Path(__file__).resolve().parents[2] / "templates/_toolkit/dataset/corpus.json"
    export = load_export(str(path))
    session = AnalysisSession(export, build_identity_index(export.messages), "dual-corpus")
    snapshot = session.run("dual", item_ids=DUAL)
    assert all(row["status"] == "ok" for row in snapshot["results"].values()), session.engine.errors
    assert all(set(outputs) == {"main", "personal"} for outputs in snapshot["measures"].values())
    assert snapshot["measures"]["media.cards"]["main"]["rows"]
    assert snapshot["measures"]["market.top"]["main"]["rows"]
