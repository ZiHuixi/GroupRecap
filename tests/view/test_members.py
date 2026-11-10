from copy import deepcopy
from app.ingest.identity import build_identity_index
from app.ingest.qce import load_export
from app.measure.analysis import AnalysisSession
from app.view.addressing import addressed, members, address_for_input
from app.view.personal import personal
from tests._helpers import leaderboard_fixture, write_export


def test_hmac_rewrites_typed_references_and_keeps_vocabulary(tmp_path):
    export = load_export(str(write_export(tmp_path, leaderboard_fixture())))
    snapshot = AnalysisSession(export, build_identity_index(export.messages), "hmac").run("hmac")
    snapshot["measures"]["word.cloud"]["main"]["rows"] = {"10003": {"v": 3, "x": {"sample": "10003", "topSenderPid": "10003"}}}
    before = deepcopy(snapshot)
    result = addressed(snapshot, address="hmac", hmac_key="test-key")
    listing = members(result)["members"]
    keys = {row["pid"] for row in listing}
    assert all(len(key) == 16 and row["address"] == row["pid"] for row in listing for key in (row["pid"],))
    assert address_for_input("10003", address="hmac", hmac_key="test-key") in keys
    view = personal(result, listing[0]["pid"])
    word = view["groupItems"]["word.cloud"]["words"][0]
    assert word["key"] == word["word"] == word["sample"] == "10003"
    assert word["topSenderPid"] in keys
    for item_id in ("social.at", "social.reply"):
        graph = view["groupItems"][item_id]
        assert all(node["key"] in keys for node in graph["nodes"])
        assert all(edge["source"] in keys and edge["target"] in keys for edge in graph["edges"])
    assert view["cells"]["person.avatar"]["main"]["d"] == "号码已隐藏"
    assert snapshot == before
