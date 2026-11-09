from copy import deepcopy

from app.ingest.identity import build_identity_index
from app.ingest.qce import load_export
from app.measure.analysis import AnalysisSession
from app.view.legacy_persons import persons
from tests._helpers import leaderboard_fixture, write_export


def test_personal_read_projection_keeps_all_values_and_vectors_without_mutation(tmp_path):
    export = load_export(str(write_export(tmp_path, leaderboard_fixture())))
    snapshot = AnalysisSession(export, build_identity_index(export.messages), "read-adapter").run("read-adapter")
    before = deepcopy(snapshot)
    projection = persons(snapshot)
    for index, member in enumerate(projection["persons"]):
        for spec in projection["items"]:
            item_id = spec["id"]
            outputs = snapshot["measures"][item_id]
            measure = outputs["main"] if outputs["main"]["subject"] == "person" else outputs["personal"]
            original = measure["rows"].get(member["key"], {})
            assert projection["cells"][item_id]["v"][index] == original.get("v"), item_id
        if str(index) in projection["shape"]:
            assert len(projection["shape"][str(index)]["hour"]) == 24
            assert len(projection["shape"][str(index)]["week"]) == 7
    assert snapshot == before


def test_hmac_addresses_rewrite_references_while_vocabulary_remains_content(tmp_path):
    export = load_export(str(write_export(tmp_path, leaderboard_fixture())))
    snapshot = AnalysisSession(export, build_identity_index(export.messages), "hmac").run("hmac")
    snapshot["measures"]["word.cloud"]["main"]["rows"] = {
        "10003": {"v": 3, "x": {"sample": "10003", "topSenderPid": "10003"}}}
    before = deepcopy(snapshot)
    projection = persons(snapshot, address="hmac", hmac_key="test-key")
    keys = {row["key"] for row in projection["persons"]}
    assert all(len(key) == 16 for key in keys)
    assert all(not row["uin"] for row in projection["persons"])
    word = projection["group_items"]["word.cloud"]["words"][0]
    assert word["key"] == word["word"] == word["sample"] == "10003"
    assert word["topSenderPid"] in keys
    for item_id in ("social.at", "social.reply"):
        graph = projection["group_items"][item_id]
        assert all(node["key"] in keys for node in graph["nodes"])
        assert all(edge["source"] in keys and edge["target"] in keys for edge in graph["edges"])
    assert all(value == "号码已隐藏" for value in projection["cells"]["person.avatar"]["d"])
    assert snapshot == before
