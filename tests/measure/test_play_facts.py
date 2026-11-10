"""Gameplay facts keep sample units, stable ownership and complete resource IDs."""
from copy import deepcopy

from app.declare.privacy import schemas_for_analysis
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.privacy import PrivacyPolicy
from app.measure import runtime
from app.measure.context import InsightContext
from app.view.blocks import blocks
from tests._helpers import image_element, text_element
from tests.measure.test_member_scope import message, session_for
from tests.measure.test_text_alignment import assert_undercover_source_alignment


def test_undercover_uses_speech_and_word_samples_without_positional_shift(tmp_path, monkeypatch):
    messages = []
    for index in range(50):
        messages.append(message(index*2+1, "10001", "2026-02-01T12:00:00", image_element()))
        messages.append(message(index*2+2, "10002", "2026-02-01T13:00:00", text_element("苹果香蕉苹果香蕉")))
    session = session_for(tmp_path, messages, {})
    snapshot = session.run("word-ownership", item_ids=["play.undercover"])
    assert snapshot["results"]["play.undercover"]["status"] == "ok", session.engine.errors
    rows = snapshot["measures"]["play.undercover"]["main"]["rows"]
    assert rows["10001"]["state"] == "insufficient"
    assert rows["10001"]["reasonCode"] == "word_samples"
    assert rows["10001"]["n"] == 0 and rows["10001"]["x"]["messages"] == 50
    assert rows["10002"]["n"] == 50
    assert rows["10002"]["x"]["distinct"] < 50  # Distinct words are not the message sample floor.
    assert "v" in rows["10002"]
    assert_undercover_source_alignment(snapshot, session)
    # The calculation never constructs a ranking or ledger.
    def forbidden(*args, **kwargs):
        raise AssertionError("Gameplay calculations must emit facts directly")
    monkeypatch.setattr(InsightContext, "offer", forbidden, raising=False)
    monkeypatch.setattr(runtime, "emit_calculator_result", forbidden, raising=False)
    again = session.run("word-ownership-again", item_ids=["play.undercover"])
    assert again["measures"] == snapshot["measures"]


def test_sticker_pool_keeps_full_tokens_and_sender_evidence_under_privacy(tmp_path):
    tokens = ["f%031d" % index for index in range(25)]
    messages = [message(index+1, "10001", "2026-02-01T12:00:00", image_element("sticker", md5=token))
                for index, token in enumerate(tokens)]
    messages.append(message(26, "10002", "2026-02-01T13:00:00", image_element("sticker", md5=tokens[0])))
    snapshot = session_for(tmp_path, messages, {}).run("stickers", item_ids=["play.stickerCup"])
    output = snapshot["measures"]["play.stickerCup"]
    assert len(output["main"]["rows"]) == 25
    assert output["personal"]["rows"]["10001"]["x"]["token"] == tokens[0]
    assert output["main"]["rows"][tokens[0]]["x"]["senders"] == [{"pid": "10001", "count": 1}, {"pid": "10002", "count": 1}]
    before = deepcopy(snapshot)
    shared = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode("public"), schemas_for_analysis(snapshot))
    assert "10001" not in str(shared["measures"])
    rows = blocks(shared, items=["play.stickerCup"])["blocks"]["play.stickerCup"]["main"]["rows"]
    assert rows[0]["topSenderName"].startswith("群友")
    assert snapshot == before


def test_mbti_retains_axes_cutoffs_and_distinguishes_small_cohorts(tmp_path):
    messages = [message(member*5+index+1, str(10001+member), "2026-02-01T12:00:00", text_element("正常聊天内容"*(member+1)))
                for member in range(4) for index in range(5)]
    session = session_for(tmp_path, messages, {})
    snapshot = session.run("four-people", item_ids=["play.mbti"])
    measure = snapshot["measures"]["play.mbti"]["main"]
    assert measure["facts"]["cohortPeople"] == 4
    assert set(measure["facts"]["cutoffs"]) == {"EI", "SN", "TF", "JP"}
    assert all(set(row["x"]["axes"]) == {"EI", "SN", "TF", "JP"} for row in measure["rows"].values())
    payload = blocks(snapshot, items=["play.mbti"])["blocks"]["play.mbti"]["main"]
    assert sum(row["value"] for row in payload["types"]) == 4 and payload["undetermined"] == 0
    small = session_for(tmp_path, messages[:10], {}).run("small-cohort", item_ids=["play.mbti"])
    assert all(row["state"] == "not_applicable" and row["reasonCode"] == "reference_cohort_too_small"
               for row in small["measures"]["play.mbti"]["main"]["rows"].values())
