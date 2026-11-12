"""Topic facts preserve text identity, cross-year dates and numeric evidence."""
from copy import deepcopy

from app.declare.privacy import schemas_for_analysis
from app.declare.registry import ITEMS_BY_ID
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.privacy import PrivacyPolicy
from app.measure import runtime
from app.measure.context import InsightContext
from app.view.blocks import blocks
from tests._helpers import image_element, text_element
from tests.measure.test_member_scope import message, session_for


def test_monthly_sentiment_keeps_year_and_textless_authors_out_of_word_samples(tmp_path):
    messages = [message(1, "10001", "2025-01-01T12:00:00", image_element()),
                message(2, "10002", "2025-01-01T13:00:00", text_element("开心 " * 8)),
                message(3, "10001", "2026-01-01T12:00:00", image_element()),
                message(4, "10002", "2026-01-01T13:00:00", text_element("难过 " * 8))]
    snapshot = session_for(tmp_path, messages, {}).run("sentiment-years", item_ids=["topic.sentiment"])
    rows = snapshot["measures"]["topic.sentiment"]["main"]["rows"]
    assert set(rows) == {"2025-01", "2026-01"}
    assert rows["2025-01"]["v"] == 100 and rows["2026-01"]["v"] == 0
    assert rows["2025-01"]["x"] == {"positive": 8, "negative": 0}
    personal = snapshot["measures"]["topic.sentiment"]["personal"]["rows"]
    assert personal["10001"]["n"] == 0 and personal["10001"]["state"] == "insufficient"
    assert personal["10002"]["v"] == .5 and personal["10002"]["n"] == 16


def test_migration_separates_new_and_removed_words_and_retains_full_sets(tmp_path):
    messages = [message(1, "10001", "2025-01-01T12:00:00", text_element("苹果 香蕉")),
                message(2, "10001", "2026-01-01T12:00:00", text_element("香蕉 西瓜"))]
    snapshot = session_for(tmp_path, messages, {}).run("vocab-years", item_ids=["topic.migration"])
    output = snapshot["measures"]["topic.migration"]
    transition, = output["main"]["facts"]["transitions"]
    assert transition["from"] == "2025-01" and transition["to"] == "2026-01"
    assert transition["fresh"] == transition["removed"] == transition["shared"] == 1
    assert transition["jaccard"] == .333
    assert set(transition["beforeWords"]) == {"苹果", "香蕉"}
    assert set(transition["afterWords"]) == {"香蕉", "西瓜"}
    before = deepcopy(snapshot)
    payload = blocks(snapshot, items=["topic.migration"])["blocks"]["topic.migration"]["main"]
    assert payload["right"]["value"] == 1 and "1 个新词" in payload["delta"]
    assert payload['transitions'][0]['beforeWords'] == transition['beforeWords']
    assert payload['transitions'][0]['afterWords'] == transition['afterWords']
    assert snapshot == before


def test_surge_joins_dates_and_retains_all_candidates_with_complete_evidence(tmp_path):
    messages = [message(1, "10001", "2026-01-01T12:00:00", image_element()),
                message(2, "10002", "2026-01-10T12:00:00", text_element("苹果 香蕉 " * 40)),
                message(3, "10001", "2026-01-31T12:00:00", image_element())]
    session = session_for(tmp_path, messages, {})
    snapshot = session.run("surge-date", item_ids=["topic.surge"])
    output = snapshot["measures"]["topic.surge"]["main"]
    assert output["rows"]["."]["x"]["day"] == "2026-01-10"
    candidates = output["facts"]["candidates"]
    assert {row["word"] for row in candidates} == {"苹果", "香蕉"}
    assert all(row["count"] == row["total"] == 40 and row["deviation"] > 0 for row in candidates)
    assert "candidates" not in blocks(snapshot, items=["topic.surge"])["blocks"]["topic.surge"]["main"]


def test_all_topic_writers_bypass_payload_and_ledger_and_keep_no_response_state(tmp_path, monkeypatch):
    messages = [message(1, "10001", "2026-01-01T12:00:00", text_element("怎么解决？")),
                message(2, "10002", "2026-01-01T13:00:00", text_element("苹果 香蕉 开心"))]
    def forbidden(*args, **kwargs):
        raise AssertionError("Native topic writers must emit facts directly")
    monkeypatch.setattr(InsightContext, "offer", forbidden, raising=False)
    monkeypatch.setattr(runtime, "emit_calculator_result", forbidden, raising=False)
    session = session_for(tmp_path, messages, {})
    snapshot = session.run("direct-topics", item_ids=[item.id for item in ITEMS_BY_ID.values() if item.domain == "topic"])
    assert all(row["status"] == "ok" for row in snapshot["results"].values()), session.engine.errors
    answer = snapshot["measures"]["topic.answerRate"]["main"]
    assert answer["rows"]["."]["v"] == 0
    assert next(row for row in answer["detail"] if row["key"] == "medianDelay")["cell"]["state"] == "not_applicable"
    public = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode("public"), schemas_for_analysis(snapshot))
    assert "10001" not in str(public["measures"])
