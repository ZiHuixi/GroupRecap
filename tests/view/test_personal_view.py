from copy import deepcopy

from app.ingest.identity import build_identity_index
from app.ingest.qce import load_export
from app.measure.analysis import AnalysisSession
from app.render.persons import person_cells
from app.view.legacy_persons import persons
from app.view.personal import personal
from tests._helpers import leaderboard_fixture, write_export


def test_native_personal_view_matches_legacy_values_ranks_and_vectors(tmp_path):
    export = load_export(str(write_export(tmp_path, leaderboard_fixture())))
    snapshot = AnalysisSession(export, build_identity_index(export.messages), "personal-view").run("personal-view")
    before = deepcopy(snapshot)
    legacy = persons(snapshot)
    legacy_group = legacy["group"]

    for index, member in enumerate(legacy["persons"]):
        expected = person_cells(legacy, member["address"])
        actual = personal(snapshot, member["key"])
        assert len(actual["items"]) == len(expected["items"]) == 165
        for field in ("name", "id", "analyzedMessages", "totalMessages", "people"):
            assert actual["group"][field] == legacy_group[
                {"analyzedMessages": "analyzed_messages", "totalMessages": "input_messages"}.get(field, field)
            ]
        assert actual["groupItems"] == legacy["group_items"]
        assert actual["shape"] == legacy["shape"][str(index)]
        expected_cells = {cell["id"]: cell for cell in expected["cells"]}
        expected_items = {item["id"]: item for item in expected["items"]}
        actual_cells = {item["itemId"]: {
            "id": item["itemId"], **actual["cells"][item["itemId"]][item["outputId"]],
            **(actual["rankings"].get(item["itemId"], {}).get(item["outputId"], {})
               if actual["rankings"].get(item["itemId"], {}).get(item["outputId"], {}).get("rank") is not None else {})}
            for item in actual["items"]}
        for spec in actual["items"]:
            item_id = spec["itemId"]
            expected_spec = expected_items[item_id]
            assert spec["name"] == expected_spec["name"]
            assert spec["unit"] == expected_spec["unit"]
            assert spec["sort"] == expected_spec["sort"]
            assert spec["domainName"] == expected_spec["domain_name"]
            expected_cell = expected_cells[item_id]
            actual_cell = actual_cells[item_id]
            for field in ("v", "n", "d", "x", "rank", "of", "avg"):
                assert actual_cell.get(field) == expected_cell.get(field), (member["key"], item_id, field)

    assert snapshot == before
