"""System-event facts share report-wide dates and member selection."""
import pytest

from app.ingest.identity import build_identity_index
from tests.fixture_messages import load_export
from app.measure.analysis import AnalysisSession
from tests._helpers import interact_fixture, write_export, TS_2026_10_27_0600Z


ITEMS = ("social.interactSent", "social.interactRecv", "social.interactVerbs", "rel.interact", "hist.system")


def calculate(path, settings=None):
    export = load_export(str(path))
    session = AnalysisSession(export, build_identity_index(export.messages), "event-scope", input_settings=settings)
    result = session.run("scoped-events", item_ids=ITEMS)
    assert all(row["status"] == "ok" for row in result["results"].values()), session.engine.errors
    return result


def test_interactions_keep_event_facts_without_counting_them_as_speech(tmp_path):
    messages = interact_fixture()
    selected_time = TS_2026_10_27_0600Z + 123_456
    event = next(row for row in messages if any(element.get("type") == "system" and
                 any(part.get("text") == "踢了踢" for part in element.get("data", {}).get("items", []))
                 for element in row["content"]["elements"]))
    event["timestamp"], event["system"] = selected_time, True
    messages.sort(key=lambda row: int(row["timestamp"]))
    path = write_export(tmp_path, messages)
    full = calculate(path)
    assert full["measures"]["social.interactSent"]["main"]["rows"]["10003"]["v"] == 2
    settings = {"startMs": selected_time, "endMs": selected_time}
    selected = calculate(path, settings)
    assert selected["group"]["analyzedMessages"] == 0
    assert selected["measures"]["social.interactSent"]["main"]["rows"]["10003"]["v"] == 1
    assert selected["measures"]["social.interactRecv"]["main"]["rows"]["10001"]["v"] == 1
    verbs = selected["measures"]["social.interactVerbs"]["main"]["rows"]
    assert set(verbs) == {"踢了踢"}
    assert sum(row["v"] for row in verbs.values()) == 1
    assert selected["measures"]["hist.system"]["main"] != full["measures"]["hist.system"]["main"]


@pytest.mark.parametrize("filters", [{"exclude_uins": ["10003"]}, {"only_uins": ["10001"]}])
def test_excluded_interaction_participants_cannot_reenter_through_raw_events(tmp_path, filters):
    selected = calculate(write_export(tmp_path, interact_fixture()), {"filters": filters})
    for item_id in ("social.interactSent", "social.interactRecv"):
        rows = selected["measures"][item_id]["main"]["rows"]
        assert "10003" not in rows
        assert not any(row.get("v", 0) for row in rows.values())
    assert not selected["measures"]["social.interactVerbs"]["main"]["rows"]
    assert not selected["measures"]["rel.interact"]["main"]["rows"]
