"""Useful readouts survive retired independent recipes without aliases."""

from app.declare.registry import ITEMS_BY_ID
from app.declare.privacy import schemas_for_analysis
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.privacy import PrivacyPolicy
from tests._helpers import msg, user, text_element, image_element, write_export
from tests.measure.test_pack_facts import session_for
from tests.measure.test_lifecycle_facts import stamp


def test_calendar_supplements_keep_scope_types_and_personal_streak(tmp_path):
    messages = [
        msg(
            msg_id=str(i),
            seq=i + 1,
            ts=stamp(date),
            sender=user("10001", "甲"),
            elements=[text_element("😀"), image_element("image")],
        )
        for i, date in enumerate(
            [
                "2026-02-15T12:00:00",
                "2026-03-01T12:00:00",
                "2026-03-02T12:00:00",
                "2026-05-01T12:00:00",
            ]
        )
    ]
    session = session_for(tmp_path, messages)
    snapshot = session.run(
        "supplements",
        item_ids=[
            "time.hour",
            "time.month",
            "life.activePeople",
            "life.revival",
            "msg.avgChars",
            "emote.count",
        ],
        changes={
            "time.month": {
                "threshold.cmp.change_min_month": 0,
                "threshold.cmp.change_min_total": 0,
            },
            "msg.avgChars": {"samples.minimum": 1},
        },
    )
    assert not session.engine.errors
    months = snapshot["measures"]["time.month"]["main"]
    assert months["facts"]["excludedFirstMonth"] == "2026-02"
    assert "change" not in months["rows"]["2026-03"]["x"]
    assert months["rows"]["2026-04"]["x"]["change"]["percent"] == -100
    assert months["rows"]["2026-05"]["x"]["change"]["reason"] == "zero_baseline"
    hour = snapshot["measures"]["time.hour"]["main"]["rows"]["12"]["x"]
    assert hour["images"] == hour["expressions"] == 4
    assert hour["people"] == 1 and hour["members"] == ["10001"]
    assert sum(row["count"] for row in hour["types"]) == 4
    extra = snapshot["measures"]["time.hour"]["personal"]["rows"]["10001"]["x"]
    assert extra["hoursByIndex"] == {"12": {
        key: hour[key] for key in ("images", "expressions", "people", "members", "types")
    }}
    active = snapshot["measures"]["life.activePeople"]["personal"]["rows"]["10001"]["x"]
    assert active["streakDays"] == 2 and active["streakEnd"] - active["streakStart"] == 1
    returns = snapshot["measures"]["life.revival"]["personal"]["rows"]["10001"]["x"]
    assert returns["personalReturnCount"] >= 1
    lengths = snapshot["measures"]["msg.avgChars"]["main"]["facts"]["lengthBins"]
    assert sum(row["count"] for row in lengths) == 4
    public = apply_analysis_privacy(
        snapshot, PrivacyPolicy.from_mode("public"), schemas_for_analysis(snapshot)
    )
    assert "10001" not in str(public["measures"]["time.hour"])
    assert extra["hoursByIndex"]["12"]["members"] == ["10001"]


def test_removed_entries_are_not_supported_and_retained_catalog_is_complete():
    assert ITEMS_BY_ID and len(ITEMS_BY_ID) == len(set(ITEMS_BY_ID))
    assert (
        not set(
            ["time.drift", "meme.short", "person.ghost", "cmp.monthOverMonth", "cross.emojiHour"]
        )
        & ITEMS_BY_ID.keys()
    )
