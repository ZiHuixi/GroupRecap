from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from app.declare.input_settings import input_settings
from app.declare.item import OutputDecl
from app.declare.registry import OUTPUTS_BY_REF
from app.server import create_app
from app.view.present import present
from tests._helpers import write_export, leaderboard_fixture


def test_omissions_backfill_beyond_default_pool_without_rewriting_rank():
    output = OutputDecl("person", "rank", "count")
    facts = {"subject": "person", "rows": {str(i): {"v": 100-i} for i in range(40)}}
    before = deepcopy(facts)
    result = present(facts, output, ops={"drop": ["0", "1", "2"]})
    assert len(result["rows"]) == 20
    assert result["rows"][0]["rank"] == 4
    assert result["rows"][-1]["key"] == "22"
    assert facts == before
    expanded = present(facts, output, ops={"drop": ["0"], "limit": 30})
    assert len(expanded["rows"]) == 30 and expanded["rows"][-1]["rank"] == 31


@pytest.mark.parametrize("words", ["word", [""], [123], ["x" * 121]])
def test_invalid_excluded_words_are_rejected(words):
    with pytest.raises(ValueError):
        input_settings({"excludedWords": words})


def test_review_candidates_marks_corrections_and_original_snapshot(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    with TestClient(create_app(str(tmp_path / "data"))) as client:
        first = client.post("/api/analysis/sync", files={"file": ("chat.json", raw)}).json()
        base = "/api/analysis/" + first["analysisId"]
        review = client.get(base + "/review").json()
        assert len(review["outputs"]) == len(OUTPUTS_BY_REF)
        assert review["checked"] == []
        assert client.put(base + "/review", json={"checked": ["msg.count::main"]}).status_code == 200
        assert client.get(base + "/review").json()["checked"] == ["msg.count::main"]
        assert client.put(base + "/review", json={"checked": ["unknown::main"]}).status_code == 400
        assert client.get(base + "/review/rows", params={"source": "../bad"}).status_code == 400
        result = client.get(base + "/review/rows", params={"source": "msg.count::main", "limit": 2}).json()
        assert result["total"] >= 2 and len(result["rows"]) == 2
        pid = result["rows"][0]["key"]
        search = client.get(base + "/review/rows", params={"source": "msg.count::main", "q": pid}).json()
        assert search["rows"][0]["key"] == pid
        words = list(first["measures"]["word.cloud"]["main"]["rows"])
        assert words
        response = client.post(base + "/reanalyze", json={"changes": {}, "inputSettings": {
            "filters": {"exclude_uins": [pid]}, "excludedWords": words[:2]}})
        assert response.status_code == 200, response.text
        second = response.json()
        assert pid not in {row["pid"] for row in second["roster"]}
        assert second["group"]["analyzedMessages"] < first["group"]["analyzedMessages"]
        assert not set(words[:2]).intersection(second["measures"]["word.cloud"]["main"]["rows"])
        assert second["provenance"]["parentAnalysisId"] == first["analysisId"]
        assert client.get("/api/analysis/" + second["analysisId"] + "/review").json()["checked"] == []
        assert client.get(base).json() == first
        assert client.get(base + "/review").json()["checked"] == ["msg.count::main"]
        # Removing the correction rebuilds the original vocabulary; facts are
        # never edited destructively after calculation.
        restored = client.post("/api/analysis/" + second["analysisId"] + "/reanalyze", json={
            "changes": {}, "inputSettings": {"excludedWords": [], "filters": {"exclude_uins": []}}}).json()
        assert restored["measures"]["word.cloud"] == first["measures"]["word.cloud"]


def test_anonymous_additive_corrections_preserve_previous_private_exclusions(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    with TestClient(create_app(str(tmp_path / "data"))) as client:
        first = client.post("/api/analysis/sync", files={"file": ("chat.json", raw)}, data={
            "privacy": '{"mode":"share","hide":["uin","nickname"]}', "input_settings": '{"filters":{"exclude_uins":["10003"]}}'}).json()
        pid = next(member["pid"] for member in first["roster"] if member["messages"] > 0)
        removed = next(member["messages"] for member in first["roster"] if member["pid"] == pid)
        response = client.post('/api/analysis/' + first['analysisId'] + '/review/corrections', json={"excludeMembers": [pid]})
        assert response.status_code == 200, response.text
        second = response.json()
        assert second["group"]["analyzedMessages"] == first["group"]["analyzedMessages"] - removed
        assert all(member["pid"].startswith("群友") for member in second["roster"])
        assert "10003" not in response.text
        base = '/api/analysis/' + first['analysisId'] + '/review/corrections'
        assert client.post(base,json={"excludeMembers": ["not-a-member"]}).status_code == 400
        assert client.post(base,json={"excludeWords": [""]}).status_code == 400
