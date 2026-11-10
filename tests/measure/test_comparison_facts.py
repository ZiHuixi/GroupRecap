"""Comparison outputs keep calendar identity and typed person references."""
from app.declare.registry import ITEMS_BY_ID
from app.declare.privacy import schemas_for_analysis
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.privacy import PrivacyPolicy
from app.measure import runtime
from app.measure.context import InsightContext
from app.view.blocks import blocks
from tests._helpers import text_element, reply_element
from tests.measure.test_member_scope import message, session_for
from tests.measure.test_lifecycle_facts import stamp


def test_championships_and_stability_do_not_merge_same_month_across_years(tmp_path):
    messages = [message(1, "10001", "2025-01-01T12:00:00"), message(2, "10002", "2025-01-01T13:00:00"),
                message(3, "10001", "2025-01-01T14:00:00"), message(4, "10001", "2026-01-01T12:00:00")]
    snapshot = session_for(tmp_path, messages, {}).run("champions", item_ids=["cmp.monthlyChampion", "cmp.stability"])
    main = snapshot["measures"]["cmp.monthlyChampion"]["main"]["rows"]
    assert set(main) == {"2025-01", "2026-01"}
    assert main["2025-01"]["v"] == 2 and main["2026-01"]["v"] == 1
    assert all(row["x"]["pid"] == "10001" for row in main.values())
    assert snapshot["measures"]["cmp.monthlyChampion"]["personal"]["rows"]["10001"]["v"] == 2
    assert snapshot["measures"]["cmp.stability"]["main"]["rows"]["10001"]["v"] == 2
    shared = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode("public"), schemas_for_analysis(snapshot))
    cells = blocks(shared, items=["cmp.monthlyChampion"])["blocks"]["cmp.monthlyChampion"]["main"]["cells"]
    assert [row["date"] for row in cells] == ["2025-01", "2026-01"]
    assert all(row["label"].startswith("群友") for row in cells)


def test_confirmed_half_period_uses_selected_bounds_and_retains_metric_values(tmp_path):
    messages = [message(1, "10001", "2026-03-01T12:00:00"), message(2, "10002", "2026-03-03T12:00:00"),
                message(3, "10001", "2026-03-04T12:00:00"), message(4, "10001", "2026-03-06T12:00:00")]
    snapshot = session_for(tmp_path, messages, {"startMs": stamp("2026-03-01T00:00:00"),
                          "endMs": stamp("2026-03-06T23:59:59")}).run("halves", item_ids=["cmp.halfYear"])
    assert ITEMS_BY_ID["cmp.halfYear"].name == "前半段 vs 后半段"
    measure = snapshot["measures"]["cmp.halfYear"]["main"]
    assert measure["facts"]["firstDays"] == measure["facts"]["secondDays"] == 3
    assert measure["facts"]["middleDate"] == "2026-03-04"
    assert measure["rows"]["消息条数"]["x"] == {"metric": "消息条数", "before": 2.0, "after": 2.0, "unit": "条"}
    assert measure["rows"]["活跃人数"]["v"] == -50


def test_direct_comparisons_do_not_build_payloads_or_ledger(tmp_path, monkeypatch):
    messages = [message(1, "10001", "2026-03-01T12:00:00", text_element("怎么解决？")),
                message(2, "10002", "2026-03-01T13:00:00", text_element("这样解决"), reply_element("1", "10001", "甲")),
                message(3, "10001", "2026-03-10T12:00:00")]
    def forbidden(*args, **kwargs):
        raise AssertionError("Direct comparisons must emit facts")
    monkeypatch.setattr(InsightContext, "offer", forbidden, raising=False)
    monkeypatch.setattr(runtime, "emit_calculator_result", forbidden, raising=False)
    session = session_for(tmp_path, messages, {})
    snapshot = session.run("direct-comparisons", item_ids=["cmp.oneDayKing", "cmp.monthlyChampion", "cmp.halfYear", "cmp.qaRole", "cmp.weekly", "cmp.monthOverMonth"])
    assert all(row["status"] == "ok" for row in snapshot["results"].values()), session.engine.errors
    qa = snapshot["measures"]["cmp.qaRole"]
    assert next(iter(qa["main"]["rows"].values()))["v"] == 1
    assert qa["main"]["facts"]["fallbackToAll"]
    assert qa["personal"]["rows"]["10002"]["x"]["partner"] == "10001"
    assert "partnerName" not in qa["personal"]["rows"]["10002"]["x"]
    public = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode("public"), schemas_for_analysis(snapshot))
    assert "10001" not in str(public["measures"]["cmp.qaRole"])
    weekly = snapshot["measures"]["cmp.weekly"]["main"]["rows"]
    assert len(weekly) == 2 and sum(row["v"] for row in weekly.values()) == 3


def month_messages(entries):
    messages = []
    for date, count in entries:
        messages.extend(message(len(messages)+index+1, "10001", date) for index in range(count))
    return messages


def test_month_changes_exclude_late_first_month_and_never_invent_prior_month(tmp_path):
    messages = month_messages([("2026-02-15T12:00:00", 120), ("2026-03-01T12:00:00", 240), ("2026-04-01T12:00:00", 60)])
    session = session_for(tmp_path, messages, {"startMs": stamp("2026-01-01T00:00:00")})
    snapshot = session.run("late-first-month", item_ids=["cmp.monthOverMonth", "time.night"])
    output = snapshot["measures"]["cmp.monthOverMonth"]
    assert output["main"]["facts"]["months"] == ["2026-03", "2026-04"]
    assert output["main"]["facts"]["excludedFirstMonth"] == "2026-02"
    assert set(output["main"]["rows"]) == {"2026-03→2026-04"}
    assert output["main"]["rows"]["2026-03→2026-04"]["v"] == -75
    assert output["personal"]["rows"]["10001"]["v"] == -75
    early = session_for(tmp_path, month_messages([("2026-02-10T12:00:00", 120), ("2026-03-01T12:00:00", 240)]), {})
    before = early.run("early-first-month", item_ids=["cmp.monthOverMonth", "time.night"])
    assert before["measures"]["cmp.monthOverMonth"]["main"]["rows"]["2026-02→2026-03"]["v"] == 100
    after = early.run("strict-first-day", previous=before, item_ids=["cmp.monthOverMonth", "time.night"],
                      changes={"cmp.monthOverMonth": {"threshold.cmp.month_start_max_day": 1}})
    assert not after["measures"]["cmp.monthOverMonth"]["main"]["rows"]
    assert after["measures"]["time.night"] == before["measures"]["time.night"]


def test_empty_middle_month_is_zero_and_zero_denominator_is_not_applicable(tmp_path):
    session = session_for(tmp_path, month_messages([("2025-12-01T12:00:00", 120), ("2026-02-01T12:00:00", 240)]), {})
    snapshot = session.run("empty-middle", item_ids=["cmp.monthOverMonth"])
    rows = snapshot["measures"]["cmp.monthOverMonth"]["main"]["rows"]
    assert set(rows) == {"2025-12→2026-01", "2026-01→2026-02"}
    assert rows["2025-12→2026-01"]["v"] == -100
    assert rows["2026-01→2026-02"]["state"] == "not_applicable"
    assert rows["2026-01→2026-02"]["reasonCode"] == "zero_baseline"
    assert "v" not in rows["2026-01→2026-02"]
