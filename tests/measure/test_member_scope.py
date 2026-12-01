"""A report has one selected participant universe across facts and read views."""
from app.ingest.identity import build_identity_index
from tests.fixture_messages import load_export
from app.measure.analysis import AnalysisSession
from app.declare.registry import ITEMS_BY_ID
from app.view.reader import reader
from tests._helpers import msg, user, text_element, at_element, reply_element, interact_element, write_export
from tests.measure.test_lifecycle_facts import stamp


def session_for(tmp_path, messages, settings):
    export = load_export(str(write_export(tmp_path, messages)))
    return AnalysisSession(export, build_identity_index(export.messages), "selected-members", input_settings=settings)


def message(index, pid, date, *elements, system=False):
    return msg(msg_id=str(index), seq=index, ts=stamp(date), sender=user(pid, "成员"+pid),
               elements=list(elements) or [text_element("正常聊天内容")], system=system)


def run_all(session):
    snapshot = session.run("scoped-members")
    assert len(snapshot["results"]) == len(ITEMS_BY_ID)
    assert all(row["status"] == "ok" for row in snapshot["results"].values()), session.engine.errors
    return snapshot


def test_dates_members_and_read_surfaces_share_selected_scope(tmp_path):
    messages = [message(1, "10000", "2026-01-01T12:00:00"),
                message(2, "10001", "2026-02-01T12:00:00"),
                message(3, "10002", "2026-02-01T13:00:00"),
                message(4, "10003", "2026-02-02T12:00:00"),
                message(5, "10001", "2026-02-02T13:00:00", text_element("正常回复内容"),
                        at_element("10003", "被排除的人"), reply_element("4", "10003", "被排除的人"))]
    session = session_for(tmp_path, messages, {"startMs": stamp("2026-02-01T00:00:00"),
                          "endMs": stamp("2026-02-03T23:59:59"), "filters": {"exclude_uins": ["10003"]}})
    snapshot = run_all(session)
    assert {row["pid"] for row in snapshot["roster"]} == {"10001", "10002"}
    assert snapshot["group"]["totalMessages"] == 5
    assert snapshot["group"]["scopeMessages"] == 4
    assert snapshot["group"]["analyzedMessages"] == 3
    assert snapshot["group"]["selectedDays"] == 3
    assert snapshot["group"]["selectedRange"] == ["2026-02-01", "2026-02-03"]
    assert snapshot["measures"]["life.curve"]["main"]["rows"]["2026-02-03"]["v"] == 0
    for item in ("social.atRecv", "social.replyRecv"):
        assert set(snapshot["measures"][item]["main"]["rows"]) == {"10001", "10002"}
        assert not any(row.get("v", 0) for row in snapshot["measures"][item]["main"]["rows"].values())
    checks = {row["cell"]["x"]["label"]: row["cell"].get("v") for row in snapshot["measures"]["group.profile"]["main"]["detail"]}
    assert checks["发言人数"] == 2
    assert len(session.preprocessing.identity.senders) == 4  # Raw identity diagnostics remain independent.
    personal = reader(snapshot)
    assert set(personal["outputs"]["msg.count::main"]["rows"]) == {"10001", "10002"}


def test_event_only_participants_have_zero_speech_and_complete_personal_states(tmp_path):
    messages = [message(1, "10001", "2026-01-01T12:00:00"),
                message(2, "10002", "2026-01-01T13:00:00"),
                message(3, "10003", "2026-01-01T14:00:00"),
                message(4, "0", "2026-02-01T12:00:00",
                        interact_element("拍了拍", "10003", "丙", "10001", "甲"), system=True)]
    selected = stamp("2026-02-01T12:00:00")
    snapshot = run_all(session_for(tmp_path, messages, {"startMs": selected, "endMs": selected}))
    assert {row["pid"] for row in snapshot["roster"]} == {"10001", "10003"}
    assert not any(row["messages"] for row in snapshot["roster"])
    assert snapshot["group"]["analyzedMessages"] == 0
    assert snapshot["measures"]["social.interactSent"]["main"]["rows"]["10003"]["v"] == 1
    assert snapshot["measures"]["social.interactRecv"]["main"]["rows"]["10001"]["v"] == 1
    for pid in ("10001", "10003"):
        assert snapshot["measures"]["msg.count"]["main"]["rows"][pid]["v"] == 0
        assert snapshot["measures"]["msg.avgChars"]["main"]["rows"][pid]["state"] == "insufficient"
        assert snapshot["measures"]["person.roster"]["main"]["rows"][pid]["x"]["first"] == ""


def test_empty_selected_window_cannot_reintroduce_outside_members(tmp_path):
    session = session_for(tmp_path, [message(1, "10001", "2026-01-01T12:00:00")],
                          {"startMs": stamp("2026-02-01T00:00:00"), "endMs": stamp("2026-02-03T23:59:59")})
    snapshot = run_all(session)
    assert snapshot["roster"] == []
    assert snapshot["group"]["scopeMessages"] == snapshot["group"]["analyzedMessages"] == 0
    assert snapshot["group"]["selectedDays"] == 3
    assert not reader(snapshot)["outputs"]["msg.count::main"]["rows"]


def test_system_sender_is_not_a_zero_message_member(tmp_path):
    notice = message(2, "0", "2026-02-01T13:00:00", system=True)
    notice["sender"] = {"uin": "0", "name": "系统信息"}
    anonymous = message(3, "0", "2026-02-01T14:00:00")
    anonymous["sender"] = {"uin": None, "uid": None}
    anonymous["content"]["elements"] = []
    session = session_for(tmp_path, [message(1, "10001", "2026-02-01T12:00:00"), notice, anonymous],
                          {"filters": {"drop_system": False}})
    assert {row["pid"] for row in session.roster()} == {"10001"}
    filtered = session.preprocessing.messages({}, {})
    assert filtered.stats.dropped_system == 2
    assert all(session.preprocessing.identity.key_of(row.sender) != "unknown" for row in filtered.kept)
