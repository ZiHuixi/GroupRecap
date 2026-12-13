"""Gameplay facts keep sample units, stable ownership and complete resource IDs."""
from copy import deepcopy

from app.declare.privacy import schemas_for_analysis
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.privacy import PrivacyPolicy
from app.measure import runtime
from app.measure.context import InsightContext
from app.view.blocks import blocks
from app.view.reader import reader
from tests._helpers import (
    at_element, face_element, image_element, market_face_element, reply_element, text_element,
)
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




def test_mbti_retains_axes_cutoffs_and_distinguishes_small_cohorts(tmp_path):
    messages = [message(member*5+index+1, str(10001+member), "2026-02-01T12:00:00", text_element("正常聊天内容"*(member+1)))
                for member in range(4) for index in range(5)]
    session = session_for(tmp_path, messages, {})
    snapshot = session.run("four-people", item_ids=["play.mbti"])
    measure = snapshot["measures"]["play.mbti"]["main"]
    assert measure["facts"]["cohortPeople"] == 4
    # No mentions, long messages or visual elements. Positive ties still count as high.
    assert {row["x"]["type"] for row in measure["rows"].values()} == {"ISTJ"}
    assert set(measure["facts"]["cutoffs"]) == {"EI", "SN", "TF", "JP"}
    assert all(set(row["x"]["axes"]) == {"EI", "SN", "TF", "JP"} for row in measure["rows"].values())
    payload = blocks(snapshot, items=["play.mbti"])["blocks"]["play.mbti"]["main"]
    assert sum(row["value"] for row in payload["types"]) == 4 and payload["undetermined"] == 0
    small = session_for(tmp_path, messages[:10], {}).run("small-cohort", item_ids=["play.mbti"])
    assert all(row["state"] == "not_applicable" and row["reasonCode"] == "reference_cohort_too_small"
               for row in small["measures"]["play.mbti"]["main"]["rows"].values())


def test_mbti_classifies_chat_behavior_and_counts_unicode_emoji(tmp_path):
    day1, day2, day3 = (f"2026-02-0{day}T12:00:00" for day in range(1, 4))
    long_text = text_element("长" * 30)
    short_text = text_element("短" * 29)
    mentions = at_element("10001", "成员甲")
    messages = [
        message(1, "10001", day1, short_text, at_element("", "全体成员", at_type=1)),
        *(message(index, "10001", day1, short_text) for index in range(2, 6)),
    ]
    for start, pid in ((6, "10002"), (11, "10003")):
        messages.extend([
            message(start, pid, day1, long_text, mentions),
            message(start + 1, pid, day2, text_element("👩‍💻")),
            *(message(index, pid, day1, short_text) for index in range(start + 2, start + 5)),
        ])
    messages.extend([
        message(16, "10004", day1, long_text, image_element(), mentions),
        message(17, "10004", day3, long_text, image_element("sticker"), mentions),
        message(18, "10004", day2, long_text, face_element(), reply_element("1", "10001", "成员甲")),
        message(19, "10004", day1, short_text, market_face_element()),
        message(20, "10004", day1, text_element("😂")),
    ])

    snapshot = session_for(tmp_path, messages, {}).run("mbti-directions", item_ids=["play.mbti"])
    measure = snapshot["measures"]["play.mbti"]["main"]
    assert measure["facts"]["longMessageChars"] == 30
    assert measure["facts"]["cutoffs"] == {"EI": .2, "SN": .2, "TF": .2, "JP": .6667}
    rows = {pid: row["x"] for pid, row in measure["rows"].items()}
    assert rows["10001"]["axes"] == {"EI": 0, "SN": 0, "TF": 0, "JP": .3333}
    assert rows["10004"]["axes"] == {"EI": .6, "SN": .6, "TF": 1, "JP": 1}
    assert {pid: row["type"] for pid, row in rows.items()} == {
        "10001": "ISTP", "10002": "ENFJ", "10003": "ENFJ", "10004": "ENFJ",
    }
    assert rows["10002"]["edge"]
    block = blocks(snapshot, items=["play.mbti"])["blocks"]["play.mbti"]["main"]
    assert block["longMessageChars"] == 30
    assert {row["label"]: row["value"] for row in block["types"]} == {"ENFJ": 3, "ISTP": 1}
    personal = reader(snapshot, member="10002")["outputs"]["play.mbti::main"]
    assert personal["rows"]["10002"]["type"] == "ENFJ"
    assert personal["context"]["longMessageChars"] == 30
