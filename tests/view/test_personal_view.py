from copy import deepcopy
from app.declare.registry import PERSON_OUTPUTS
from app.view.personal import personal, _rank_values
from app.ingest.identity import build_identity_index
from tests.fixture_messages import load_export
from app.measure.analysis import AnalysisSession
from tests._helpers import leaderboard_fixture, write_export


def test_personal_values_vectors_and_rankings_derive_from_facts(tmp_path):
    export = load_export(str(write_export(tmp_path, leaderboard_fixture())))
    snapshot = AnalysisSession(export, build_identity_index(export.messages), "personal").run("personal")
    before = deepcopy(snapshot)
    for member in snapshot["roster"]:
        view = personal(snapshot, member["pid"])
        assert len(view["items"]) == len(PERSON_OUTPUTS)
        assert len(view["shape"]["hour"]) == 24 and len(view["shape"]["week"]) == 7
        for spec in view["items"]:
            item, output = spec['itemId'], spec['outputId']
            actual = view['cells'][item][output]
            if snapshot['results'][item]['status'] == 'skipped':
                assert actual == {'state': 'skipped', 'reasonCode': 'unsupported_capability'}
                continue
            original = snapshot['measures'][item][output]['rows'].get(member['pid'], {})
            assert actual.get("v") == original.get("v")
            assert actual.get("n") == original.get("n")
    assert snapshot == before


def test_absolute_rank_uses_magnitude_and_competition_ties():
    assert _rank_values([-5, 5, 0, None, True], "absdesc") == {"ranks": [1, 1, 3, None, None], "of": 3, "avg": 0.0}


def test_uncomputed_items_remain_explicit_in_personal_view():
    data = {"analysisId": "partial", "addressing": "uin", "roster": [{"pid": "a", "address": "a", "name": "A", "messages": 0}],
            "group": {}, "measures": {}, "results": {}}
    view = personal(data, "a")
    assert len(view["items"]) == len(PERSON_OUTPUTS)
    assert all(cell["state"] == "not_computed" for outputs in view["cells"].values() for cell in outputs.values())
