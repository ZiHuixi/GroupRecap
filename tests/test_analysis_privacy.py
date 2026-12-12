"""Privacy is applied to stored canonical facts, with consistent identity links."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from app.declare.analysis import validate_analysis
from app.declare.privacy import schema_for
from app.declare.registry import ITEMS_BY_ID
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.identity import build_identity_index
from app.ingest.privacy import PrivacyPolicy
from tests.fixture_messages import load_export
from app.measure.analysis import AnalysisSession
from tests._helpers import msg, user, text_element, write_export, TS_2026_10_27_0600Z


SCHEMAS = {(item.id, key): schema_for(item.id, output)
           for item in ITEMS_BY_ID.values() for key, output in item.outputs.items()}


@pytest.fixture(scope="module")
def snapshot():
    # The toolkit ships the private result for this corpus. Exercise every
    # current privacy schema without rerunning all calculators for this module.
    path = Path(__file__).resolve().parents[1] / "templates/_toolkit/dataset/analysis.json"
    data = json.loads(path.read_bytes())
    assert not data["privacy"]["hide"]
    assert data["results"].keys() == ITEMS_BY_ID.keys()
    validate_analysis(data)
    return data


def test_reuse_only_consumes_unredacted_reports(snapshot):
    private = PrivacyPolicy.from_mode("private")
    source = deepcopy(snapshot)
    assert apply_analysis_privacy(source, private, SCHEMAS, reuse_unredacted=True) is source
    hidden = apply_analysis_privacy(source, PrivacyPolicy.from_mode("public"), SCHEMAS, reuse_unredacted=True)
    assert source == snapshot
    restored = apply_analysis_privacy(hidden, private, SCHEMAS, reuse_unredacted=True)
    assert restored is not hidden and restored["privacy"]["hide"] == hidden["privacy"]["hide"]
    assert restored["measures"] == hidden["measures"]
    restored["measures"]["time.hour"]["main"]["rows"]["0"]["x"]["members"].append("other")
    assert restored["measures"] != hidden["measures"]


@pytest.mark.parametrize("mode", ["private", "share", "public"])
def test_all_named_outputs_preserve_integrity_after_privacy(snapshot, mode):
    before = deepcopy(snapshot)
    result = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode(mode), SCHEMAS)
    validate_analysis(result)
    assert snapshot == before
    if mode in ("private", "share"):
        assert result == {**snapshot, "privacy": {"mode": mode, "hide": []}}
        return
    identities = {row["pid"] for row in result["roster"]}
    originals = {after["pid"]: before["pid"] for before, after in zip(snapshot["roster"], result["roster"])}
    assert all(pid.startswith("群友") for pid in identities)
    assert all(row["address"] == row["pid"] == row["name"] and not row["aliases"] for row in result["roster"])
    assert result["group"]["id"] == ""
    for item_id, outputs in result["measures"].items():
        for output_id, measure in outputs.items():
            schema = SCHEMAS[item_id, output_id]
            if schema.person_keys or schema.graph_person_keys:
                assert set(measure["rows"]) <= identities, item_id
            for key, cell in measure["rows"].items():
                if schema.person_keys:
                    # Privacy must never change numerical facts or sample states.
                    original = snapshot["measures"][item_id][output_id]["rows"][originals[key]]
                    for field in ("v", "n", "minN", "state"):
                        assert cell.get(field) == original.get(field), (item_id, key, field)
            if item_id == "word.cloud":
                for word, cell in measure["rows"].items():
                    assert cell["v"] == snapshot["measures"][item_id][output_id]["rows"][word]["v"]
                    assert cell.get("x", {}).get("topSenderPid", "") in identities | {""}
    if mode == "public":
        assert result["group"]["name"] == ""
        assert "T" not in result["createdAt"]


def test_typed_identity_fields_are_distinct_from_vocabulary(snapshot):
    raw = deepcopy(snapshot)
    pid = raw["roster"][0]["pid"]
    name = raw["roster"][0]["name"]
    raw["roster"][0]["aliases"] = ["群"]  # Cannot rewrite newly generated aliases.
    raw["measures"]["word.cloud"]["main"]["rows"] = {
        name: {"v": 3, "x": {"word": name, "sample": name, "topSenderPid": pid}}}
    raw["measures"]["media.fileSize"]["main"]["rows"][pid] = {
        "v": 12, "d": "12 B · secret.pdf", "x": {"filename": "secret.pdf"}}
    raw["measures"]["rec.longest"]["main"]["rows"] = {
        ".": {"v": 4, "x": {"who": name, "text": name, "ts": 1793080800000, "start_ms": 0}}}
    raw["measures"]["rec.longest"]["main"]["facts"] = {"note": name + " 连发最多"}
    result = apply_analysis_privacy(raw, PrivacyPolicy.from_mode("public"), SCHEMAS)
    alias = result["roster"][0]["pid"]
    word = result["measures"]["word.cloud"]["main"]["rows"][name]
    assert word["x"] == {"word": name, "topSenderPid": alias}
    file = result["measures"]["media.fileSize"]["main"]["rows"][alias]
    assert file == {"v": 12, "x": {"filename": ""}}
    record = result["measures"]["rec.longest"]["main"]
    assert record["rows"]["."]["x"]["who"] == alias
    assert "text" not in record["rows"]["."]["x"]
    assert record["rows"]["."]["x"]["ts"] % 86400000 == 57600000
    assert record["rows"]["."]["x"]["start_ms"] == 0
    assert record["facts"]["note"] == alias + " 连发最多"


def test_redacted_configuration_is_explicit(snapshot):
    raw = deepcopy(snapshot)
    pid = raw["roster"][0]["address"]
    raw["provenance"]["inputSettings"] = {"filters": {"exclude_uins": [pid]}, "startMs": 1793080800000}
    raw["params"]["word.cloud"]["segment.user_dict_paths"] = ["C:/private/name.txt"]
    result = apply_analysis_privacy(raw, PrivacyPolicy.from_mode("public"), SCHEMAS)
    assert result["provenance"]["inputSettingsRedacted"]
    assert result["provenance"]["redactedParams"] == [{"itemId": "word.cloud", "key": "segment.user_dict_paths"}]
    assert result["params"]["word.cloud"]["segment.user_dict_paths"] == []
    assert "C:/private" not in json.dumps(result)


def test_privacy_can_tighten_without_rekeying_or_restoring_removed_values(snapshot):
    share = apply_analysis_privacy(snapshot, PrivacyPolicy.custom(["group_id", "uin", "nickname", "filename"], mode="share"), SCHEMAS)
    assert apply_analysis_privacy(share, PrivacyPolicy.custom(["group_id", "uin", "nickname", "filename"], mode="share"), SCHEMAS) == share
    public = apply_analysis_privacy(share, PrivacyPolicy.from_mode("public"), SCHEMAS)
    assert public["roster"] == share["roster"]
    assert apply_analysis_privacy(public, PrivacyPolicy.from_mode("public"), SCHEMAS) == public
    relaxed = apply_analysis_privacy(public, PrivacyPolicy.from_mode("private"), SCHEMAS)
    assert relaxed["privacy"]["hide"] == public["privacy"]["hide"]
    assert relaxed["measures"] == public["measures"]
    assert relaxed["group"]["name"] == relaxed["group"]["id"] == ""


def test_repeat_network_uses_identity_keys_even_when_nicknames_match(tmp_path):
    messages = [msg(msg_id=str(index), seq=index, ts=TS_2026_10_27_0600Z + index * 1000,
                    sender=user(str(10000 + index), "同名"), elements=[text_element("一起复读吧")])
                for index in range(1, 4)]
    export = load_export(str(write_export(tmp_path, messages)))
    raw = AnalysisSession(export, build_identity_index(export.messages), "same-names").run(
        "repeat", item_ids=["cross.repeatNet", "social.repeatFaction"])
    measure = raw["measures"]["cross.repeatNet"]["main"]
    faction = raw["measures"]["social.repeatFaction"]
    assert len(faction["main"]["rows"]) == 3
    assert all(cell["v"] == 1 for cell in faction["personal"]["rows"].values())
    assert set(measure["rows"]) == {row["pid"] for row in raw["roster"]}
    assert len(measure["rows"]) == len(measure["edges"]) == 3
    result = apply_analysis_privacy(raw, PrivacyPolicy.custom(["group_id", "uin", "nickname", "filename"], mode="share"), SCHEMAS)
    for pid, cell in result["measures"]["cross.repeatNet"]["main"]["rows"].items():
        assert pid.startswith("群友") and cell["v"] == 1
        assert "x" not in cell  # Names and IDs are derived by the graph view.
    from app.view.blocks import blocks
    graph = blocks(result, items=["cross.repeatNet"])["blocks"]["cross.repeatNet"]["main"]
    assert {node["id"] for node in graph["nodes"]} == {row["pid"] for row in result["roster"]}
    assert all(node["label"] == node["id"] for node in graph["nodes"])
    validate_analysis(result)


def test_structured_identity_and_time_fields_are_clean(snapshot):
    result = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode("public"), SCHEMAS)
    raw_people = {row["pid"] for row in snapshot["roster"]}
    raw_names = {name for row in snapshot["roster"] for name in [row["name"], *row["aliases"]]}

    def inspect(value, schema, field=""):
        role = schema.role(field)
        if isinstance(value, dict):
            for key, child in value.items():
                inspect(child, schema, key)
        elif isinstance(value, list):
            for child in value:
                inspect(child, schema, field)
        elif isinstance(value, str):
            if role in ("person_ref", "person_name"):
                assert value not in raw_people | raw_names, (field, value)
            if role in ("account", "filename"):
                assert value == "", (field, value)
            if role == "precise_time":
                assert ":" not in value, (field, value)
        elif type(value) in (int, float) and value:
            if role in ("precise_time", "time_seconds", "time_minutes"):
                scale = {"precise_time": 1, "time_seconds": 1000, "time_minutes": 60000}[role]
                assert (value * scale + 28800000) % 86400000 == 0, (field, value)

    for item_id, outputs in result["measures"].items():
        for output_id, measure in outputs.items():
            inspect(measure, SCHEMAS[item_id, output_id])


def test_recall_facts_follow_report_scope_and_member_selection(tmp_path):
    base = TS_2026_10_27_0600Z
    messages = [msg(msg_id=str(index), seq=index, ts=base + index * 1000,
                    sender=user(str(10000 + index), "成员" + str(index)),
                    elements=[text_element("撤回")], recalled=True) for index in range(1, 4)]
    export = load_export(str(write_export(tmp_path, messages)))
    def run(settings):
        return AnalysisSession(export, build_identity_index(export.messages), "recalls",
                               input_settings=settings).run("recalls", item_ids=["msg.recall"])
    result = run({"startMs": base + 2000, "endMs": base + 3000,
                  "filters": {"exclude_uins": ["10003"]}})
    rows = result["measures"]["msg.recall"]["main"]["rows"]
    assert rows == {"10002": {"v": 1.0, "n": 0}}
    result = run({"filters": {"only_uins": ["10001"]}})
    assert set(result["measures"]["msg.recall"]["main"]["rows"]) == {"10001"}


def test_excluded_members_are_not_reintroduced_by_incoming_links(tmp_path):
    from tests._helpers import leaderboard_fixture
    export = load_export(str(write_export(tmp_path, leaderboard_fixture())))
    session = AnalysisSession(export, build_identity_index(export.messages), "excluded-links",
                              input_settings={"filters": {"exclude_uins": ["10004"]}})
    result = session.run("excluded", item_ids=["msg.count", "social.at", "social.reply"])
    assert "10004" not in result["measures"]["msg.count"]["main"]["rows"]
    for item_id in ("social.at", "social.reply"):
        assert "10004" not in result["measures"][item_id]["main"]["rows"]
        assert not result["measures"][item_id]["main"].get("edges")


def test_member_selection_uses_resolved_identity_for_missing_qq_numbers(tmp_path):
    messages = [msg(msg_id="1", seq=1, ts=TS_2026_10_27_0600Z, sender=user("10001", "甲", uid="shared"), elements=[text_element("第一条")]),
                msg(msg_id="2", seq=2, ts=TS_2026_10_27_0600Z + 1000, sender=user("0", "甲", uid="shared"), elements=[text_element("缺号但同人")]),
                msg(msg_id="3", seq=3, ts=TS_2026_10_27_0600Z + 2000, sender=user("0", "乙", uid="uid-only"), elements=[text_element("只有 UID")])]
    export = load_export(str(write_export(tmp_path, messages)))
    identity = build_identity_index(export.messages)
    uid_only = identity.key_of(export.messages[2].sender)
    def run(filters):
        return AnalysisSession(export, identity, "selection", input_settings={"filters": filters}).run(
            "selection", item_ids=["msg.count"])
    result = run({"exclude_uins": ["10001"]})
    assert result["group"]["analyzedMessages"] == 1
    assert set(result["measures"]["msg.count"]["main"]["rows"]) == {uid_only}
    result = run({"only_uins": [uid_only]})
    assert result["group"]["analyzedMessages"] == 1
    assert set(result["measures"]["msg.count"]["main"]["rows"]) == {uid_only}


def test_duplicate_partner_names_follow_typed_reference_and_derived_views(snapshot):
    from app.view.blocks import blocks
    from app.view.personal import personal
    raw = deepcopy(snapshot)
    owner, target = [row["pid"] for row in raw["roster"][:2]]
    for row in raw["roster"][:2]:
        row["name"], row["aliases"] = "同名", ["同名"]
    raw["measures"]["rel.oneArrow"]["personal"]["rows"][owner] = {
        "v": 12, "n": 12, "d": "12 分", "x": {"to": target, "back": 0, "forward": 12}}
    raw["measures"]["social.focus"]["main"]["rows"] = {
        owner: {"v": .9, "n": 12, "x": {"target": target}}}
    result = apply_analysis_privacy(raw, PrivacyPolicy.custom(["group_id", "uin", "nickname", "filename"], mode="share"), SCHEMAS)
    validate_analysis(result)
    aliases = {before["pid"]: after["pid"] for before, after in zip(raw["roster"], result["roster"])}
    cell = result["measures"]["rel.oneArrow"]["personal"]["rows"][aliases[owner]]
    assert cell["x"]["to"] == aliases[target]
    assert cell["d"] == "12 分"
    focused = blocks(result, items=["social.focus"])["blocks"]["social.focus"]["main"]["rows"]
    view = next(row for row in focused if row["key"] == aliases[owner])
    assert view["targetName"] == aliases[target]
    assert personal(result, aliases[owner])["cells"]["social.focus"]["main"]["x"]["targetName"] == aliases[target]
    assert "targetName" not in result["measures"]["social.focus"]["main"]["rows"][aliases[owner]]["x"]
