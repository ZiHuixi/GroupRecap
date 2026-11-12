"""Lifecycle outputs retain full dates, independent settings and typed records."""

from datetime import datetime, timedelta, timezone

from app.declare.privacy import schema_for
from app.declare.registry import ITEMS_BY_ID
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.identity import build_identity_index
from app.ingest.privacy import PrivacyPolicy
from app.ingest.qce import load_export
from app.measure.analysis import AnalysisSession
from app.view.blocks import blocks
from tests._helpers import msg, user, text_element, write_export


def stamp(value):
    return int(
        datetime.fromisoformat(value).replace(tzinfo=timezone(timedelta(hours=8))).timestamp()
        * 1000
    )


def session_for(tmp_path, entries):
    messages = [
        msg(
            msg_id=str(index),
            seq=index,
            ts=stamp(date),
            sender=user(pid, name),
            elements=[text_element("正常发言内容")],
        )
        for index, (date, pid, name) in enumerate(entries, 1)
    ]
    export = load_export(str(write_export(tmp_path, messages)))
    return AnalysisSession(export, build_identity_index(export.messages), "lifecycle-fixture")


def test_daily_and_monthly_observations_keep_years_and_personal_month_counts(tmp_path):
    session = session_for(
        tmp_path,
        [
            ("2025-01-01T00:00:00", "10001", "甲"),
            ("2026-01-01T00:00:00", "10001", "甲"),
            ("2026-02-01T00:00:00", "10002", "乙"),
        ],
    )
    items = ["life.curve", "life.activePeople", "life.monthlyPeople", "life.phase"]
    result = session.run(
        "years", item_ids=items, changes={"life.phase": {"threshold.life.phase_min_points": 2}}
    )
    assert all(row["status"] == "ok" for row in result["results"].values()), session.engine.errors
    curve = result["measures"]["life.curve"]["main"]["rows"]
    assert curve["2025-01-01"]["v"] == curve["2026-01-01"]["v"] == 1
    assert sum(row["v"] for row in curve.values()) == 3
    assert len(curve) == (datetime(2026, 2, 1) - datetime(2025, 1, 1)).days + 1
    months = result["measures"]["life.monthlyPeople"]
    assert set(months["main"]["rows"]) == {"2025-01", "2026-01", "2026-02"}
    assert months["personal"]["rows"]["10001"]["v"] == 2
    assert len(result["measures"]["life.phase"]["main"]["rows"]) == 14
    assert result["measures"]["life.phase"]["main"]["rows"]["2025-02"]["v"] == 0
    points = blocks(result, items=["life.curve"])["blocks"]["life.curve"]["main"]["points"]
    assert points[0]["x"] == "2025-01-01" and points[-1]["x"] == "2026-02-01"


def test_silence_threshold_only_changes_its_item_and_record_names_are_derived(tmp_path):
    session = session_for(
        tmp_path,
        [
            ("2026-01-01T00:00:00", "10001", "甲"),
            ("2026-01-01T06:00:00", "10002", "乙"),
            ("2026-01-01T20:00:00", "10003", "丙"),
        ],
    )
    items = ["life.silence", "life.revival"]
    original = session.run("original", item_ids=items)
    assert all(row["status"] == "ok" for row in original["results"].values()), session.engine.errors
    cell = original["measures"]["life.silence"]["main"]["rows"]["."]
    assert cell["v"] == 14 and cell["x"]["pid"] == "10003" and cell["x"]["sourcePid"] == "10002"
    assert not ({"who", "text"} & cell["x"].keys())
    view = blocks(original, items=items)["blocks"]
    assert view["life.silence"]["main"]["who"] == "丙"
    assert view["life.silence"]["main"]["text"] == "乙 → 丙"
    (revived,) = view["life.revival"]["main"]["pairs"]
    assert revived["fromName"] == "丙" and revived["toName"] == "14.0 小时"
    updated = session.run(
        "updated",
        previous=original,
        item_ids=items,
        changes={"life.silence": {"threshold.life.silence_seconds": 24 * 3600}},
    )
    assert not updated["measures"]["life.silence"]["main"]["rows"]
    assert updated["measures"]["life.revival"] == original["measures"]["life.revival"]
    assert updated["params"]["life.revival"]["threshold.life.silence_seconds"] == 12 * 3600
    schemas = {
        (item.id, output_id): schema_for(item.id, output)
        for item in ITEMS_BY_ID.values()
        for output_id, output in item.outputs.items()
    }
    shared = apply_analysis_privacy(original, PrivacyPolicy.from_mode("public"), schemas)
    record = blocks(shared, items=["life.silence"])["blocks"]["life.silence"]["main"]
    assert (
        record["who"].startswith("群友")
        and "乙" not in record["text"]
        and "丙" not in record["text"]
    )


def test_cohort_owns_its_night_definition_and_preserves_the_middle_group(tmp_path):
    session = session_for(
        tmp_path,
        [
            ("2026-01-01T00:00:00", "10001", "甲"),
            ("2026-01-01T12:00:00", "10002", "乙"),
            ("2026-01-01T23:00:00", "10003", "丙"),
        ],
    )
    items = ["life.cohort", "time.night"]
    original = session.run("before", item_ids=items)
    cohort = original["measures"]["life.cohort"]["main"]["rows"]
    assert set(cohort) == {"left", "middle", "right"}
    assert cohort["left"]["x"]["nightShare"] == 100
    updated = session.run(
        "after", previous=original, item_ids=items, changes={"life.cohort": {"night.start_hour": 1}}
    )
    assert updated["measures"]["life.cohort"]["main"]["rows"]["left"]["x"]["nightShare"] == 0
    assert updated["measures"]["time.night"] == original["measures"]["time.night"]


def test_confirmed_span_buckets_cover_each_boundary_once(tmp_path):
    lengths = [1, 2, 7, 8, 30, 31, 90, 91, 180, 181, 365, 366, 800]
    start = datetime(2024, 1, 1)
    entries = [
        (date.isoformat(), str(10000 + index), "成员%d" % index)
        for index, length in enumerate(lengths)
        for date in (start, start + timedelta(days=length - 1))
    ]
    session = session_for(tmp_path, entries)
    snapshot = session.run("span-boundaries", item_ids=["life.span"])
    measure = snapshot["measures"]["life.span"]
    rows = measure["main"]["rows"]
    assert [row["v"] for row in rows.values()] == [1, 2, 2, 2, 2, 2, 2]
    assert sum(row["v"] for row in rows.values()) == len(lengths)
    assert rows["d366_plus"]["x"] == {"label": "366 天以上", "minDays": 366}
    view = blocks(snapshot, items=["life.span"])["blocks"]["life.span"]["main"]
    assert [row["x"] for row in view["bins"]] == [
        "1 天",
        "2–7 天",
        "8–30 天",
        "31–90 天",
        "91–180 天",
        "181–365 天",
        "366 天以上",
    ]
    assert [
        measure["personal"]["rows"][str(10000 + index)]["v"] for index in range(len(lengths))
    ] == lengths


def test_confirmed_last_active_buckets_include_zero_and_open_upper_end(tmp_path):
    quiet = [0, 1, 7, 8, 30, 31, 90, 91, 180, 181, 800]
    end = datetime(2026, 1, 1)
    session = session_for(
        tmp_path,
        [
            ((end - timedelta(days=days)).isoformat(), str(10000 + index), "成员%d" % index)
            for index, days in enumerate(quiet)
        ],
    )
    snapshot = session.run("quiet-boundaries", item_ids=["life.halfLife"])
    measure = snapshot["measures"]["life.halfLife"]
    assert [row["v"] for row in measure["main"]["rows"].values()] == [1, 2, 2, 2, 2, 2]
    assert sum(row["v"] for row in measure["main"]["rows"].values()) == len(quiet)
    assert [
        measure["personal"]["rows"][str(10000 + index)]["v"] for index in range(len(quiet))
    ] == quiet
