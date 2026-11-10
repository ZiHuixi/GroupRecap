"""Confirmed four-category temporal scope stays identical globally and personally."""
from copy import deepcopy

from app.compose.paint import paint
from app.declare.analysis import validate_analysis
from app.declare.privacy import schemas_for_analysis
from app.declare.registry import ITEMS_BY_ID
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.identity import build_identity_index
from app.ingest.privacy import PrivacyPolicy
from app.ingest.qce import load_export
from app.measure import runtime
from app.measure.analysis import AnalysisSession
from app.measure.context import InsightContext
from app.view.blocks import blocks
from app.view.personal import personal
from tests._helpers import msg, user, text_element, image_element, face_element, market_face_element, write_export
from tests.measure.test_lifecycle_facts import stamp


def fixture_session(tmp_path):
    messages = [msg(msg_id="trio", seq=1, ts=stamp("2025-01-01T09:00:00"), sender=user("10001", "同名"),
                    elements=[face_element(), face_element(), market_face_element(), image_element("sticker")]),
                msg(msg_id="unicode", seq=2, ts=stamp("2026-01-01T10:00:00"), sender=user("10002", "同名"),
                    elements=[text_element("😀😀😁"), face_element()]),
                msg(msg_id="bare", seq=3, ts=stamp("2026-01-01T11:00:00"), sender=user("10002", "同名"),
                    elements=[text_element("😁")])]
    export = load_export(str(write_export(tmp_path, messages)))
    return AnalysisSession(export, build_identity_index(export.messages), "four-category-fixture")


def test_temporal_views_share_four_category_counts_without_emoji_source(tmp_path, monkeypatch):
    from app.measure.domains import emote
    def forbidden(*args, **kwargs):
        raise AssertionError("Temporal facts must not use the legacy emoji report or a ledger")
    monkeypatch.setattr(InsightContext, "offer", forbidden, raising=False)
    monkeypatch.setattr(runtime, "emit_calculator_result", forbidden, raising=False)
    assert not hasattr(emote, "hand")
    session = fixture_session(tmp_path)
    items = [item_id for item_id in ITEMS_BY_ID if item_id.startswith("emote.")]
    snapshot = session.run("four-categories", item_ids=items)
    assert all(row["status"] == "ok" for row in snapshot["results"].values()), session.engine.errors
    assert all(ITEMS_BY_ID[item_id].sources == ("messages",) for item_id in items)
    measures = snapshot["measures"]
    assert measures["emote.overview"]["main"]["rows"]["."]["v"] == 9
    for item_id in ("emote.mix", "emote.byHour", "emote.byMonth", "emote.byWeek", "emote.heat", "emote.ribbon"):
        assert sum(cell["v"] for cell in measures[item_id]["main"]["rows"].values()) == 9, item_id
    assert set(measures["emote.byMonth"]["main"]["rows"]) == {"2025-01", "2026-01"}
    assert len(measures["emote.byHour"]["main"]["rows"]) == 24
    assert len(measures["emote.byWeek"]["main"]["rows"]) == 7
    assert len(measures["emote.ribbon"]["main"]["rows"]) == 366
    for item_id in ("emote.byHour", "emote.byWeek", "emote.heat", "emote.ribbon"):
        assert measures[item_id]["personal"]["rows"]["10001"]["v"] == 4
        assert measures[item_id]["personal"]["rows"]["10002"]["v"] in (4, 5)
    months = measures["emote.byMonth"]["personal"]["rows"]
    assert months["10001"]["v"] == 4 and months["10001"]["x"]["month"] == "2025-01"
    assert months["10002"]["v"] == 5 and months["10002"]["x"]["month"] == "2026-01"
    assert measures["emote.bare"]["main"]["rows"]["."]["v"] == 1
    public = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode("public"), schemas_for_analysis(snapshot))
    validate_analysis(public)
    assert public["measures"]["emote.bare"]["main"]["facts"]["byPerson"][0]["pid"] != "10002"


def test_old_temporal_counts_are_labeled_with_their_original_scope(tmp_path):
    session = fixture_session(tmp_path)
    snapshot = session.run("old-scope", item_ids=["emote.byHour"])
    snapshot["results"]["emote.byHour"].update(computeRevision=1, outputRevisions={"main": 1, "personal": 1})
    # Actual initial scope: the global source counts 3 + 1 Unicode glyphs,
    # whereas the second person's old personal source counts their one QQ face.
    snapshot["measures"]["emote.byHour"]["main"]["rows"]["9"]["v"] = 0
    snapshot["measures"]["emote.byHour"]["main"]["rows"]["10"]["v"] = 3
    snapshot["measures"]["emote.byHour"]["personal"]["rows"]["10002"]["v"] = 1
    original = deepcopy(snapshot)
    validate_analysis(snapshot)
    view = blocks(snapshot, items=["emote.byHour"], output="*")
    assert "全群仅统计 Unicode emoji" in view["blocks"]["emote.byHour"]["main"]["note"]
    assert "个人仅统计 QQ 自带表情" in view["blocks"]["emote.byHour"]["personal"]["note"]
    assert sum(row["value"] for row in view["blocks"]["emote.byHour"]["main"]["bins"]) == 4
    assert personal(snapshot, "10002")["cells"]["emote.byHour"]["personal"]["v"] == 1
    assert personal(snapshot, "10001")["diagnostics"][0]["code"] == "historical_emoji_scope"
    manifest = {"modules": {"distribution": {"accepts": ["prim:dist"]}}}
    instance = paint(manifest, snapshot, {"module": "distribution", "source": {"itemId": "emote.byHour", "outputId": "main"}})
    assert "全群仅统计 Unicode emoji" in instance["payload"]["note"]
    assert snapshot == original
