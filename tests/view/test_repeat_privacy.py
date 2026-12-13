"""Repeated whole messages obey excerpt and identity publication controls."""
from copy import deepcopy
from pathlib import Path

import pytest

from app.declare.analysis import validate_analysis
from app.declare.privacy import schemas_for_analysis
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.identity import build_identity_index
from app.ingest.privacy import PrivacyPolicy
from tests.fixture_messages import load_export
from app.measure.analysis import AnalysisSession
from app.view.reader import reader


@pytest.fixture(scope="module")
def repeated_snapshot():
    export = load_export(str(Path("templates/_toolkit/dataset/corpus.json")))
    snapshot = AnalysisSession(export, build_identity_index(export.messages), "synthetic").run("repeat-privacy")
    person = snapshot["roster"][0]
    phrase = f"{person['name']} 联系 {person['address']}，周五靠窗那桌"
    snapshot["measures"]["meme.repeat"]["main"]["rows"] = {
        "repeat-event": {"v": 4, "x": {"label": phrase, "members": [person["pid"]],
            "senders": 1, "initiator": person["pid"], "ts": 1786206000000,
            "durationSeconds": 30.0}}}
    snapshot["measures"]["meme.repeatInitiators"]["main"]["rows"][person["pid"]] = {
        "v": 1, "x": {"text": phrase}}
    return snapshot, phrase


@pytest.mark.parametrize("hidden", ["nickname", "uin"])
def test_repeat_message_identity_is_scrubbed_without_hiding_the_message(repeated_snapshot, hidden):
    snapshot, phrase = repeated_snapshot
    original = snapshot["roster"][0]
    result = apply_analysis_privacy(snapshot, PrivacyPolicy.custom([hidden]), schemas_for_analysis(snapshot))
    validate_analysis(result)
    expected_hidden = original["name"] if hidden == "nickname" else original["address"]
    label = result["measures"]["meme.repeat"]["main"]["rows"]["repeat-event"]["x"]["label"]
    assert expected_hidden not in label
    assert "周五靠窗那桌" in label
    projected = reader(result)["outputs"]["meme.repeat::personal"]["rows"]
    examples = projected[result["roster"][0]["pid"]]["examples"]
    assert examples and examples[0]["text"] == label
    assert snapshot["measures"]["meme.repeat"]["main"]["rows"]["repeat-event"]["x"]["label"] == phrase


def test_hiding_excerpts_removes_repeat_quotes_and_keeps_counts_and_relations(repeated_snapshot):
    snapshot, phrase = repeated_snapshot
    result = apply_analysis_privacy(snapshot, PrivacyPolicy.custom(["excerpts"]), schemas_for_analysis(snapshot))
    validate_analysis(result)
    original = snapshot["measures"]["meme.repeat"]["main"]["rows"]["repeat-event"]
    row = result["measures"]["meme.repeat"]["main"]["rows"]["repeat-event"]
    assert row == {"v": original["v"], "x": {k: v for k, v in original["x"].items() if k != "label"}}
    person = snapshot["roster"][0]["pid"]
    assert result["measures"]["meme.repeatInitiators"]["main"]["rows"][person] == {"v": 1, "x": {}}
    projected = reader(result)["outputs"]["meme.repeat::personal"]["rows"]
    assert all(not {"examples", "startedExamples", "followedExamples"}.intersection(row) for row in projected.values())


def test_reader_never_regenerates_repeat_excerpts_from_unredacted_old_labels(repeated_snapshot):
    snapshot, _ = repeated_snapshot
    snapshot = deepcopy(snapshot)
    snapshot["privacy"] = {"mode": "share", "hide": ["excerpts"]}
    rows = reader(snapshot)["outputs"]["meme.repeat::personal"]["rows"]
    assert all(not {"examples", "startedExamples", "followedExamples"}.intersection(row) for row in rows.values())


def test_hiding_excerpts_preserves_message_counters_in_newcomers_and_forwarding(repeated_snapshot):
    snapshot, _ = repeated_snapshot
    result = apply_analysis_privacy(snapshot, PrivacyPolicy.custom(["excerpts"]), schemas_for_analysis(snapshot))
    validate_analysis(result)
    checked = set()
    for item_id in ("life.newcomers", "social.forward", "time.rhythm", "social.isolated"):
        for output_id, original in snapshot["measures"][item_id].items():
            for key, cell in original.get("rows", {}).items():
                if "messages" in cell.get("x", {}):
                    actual = result["measures"][item_id][output_id]["rows"][key]
                    assert actual["x"]["messages"] == cell["x"]["messages"]
                    checked.add(item_id)
    assert checked == {"life.newcomers", "social.forward", "time.rhythm", "social.isolated"}
    assert any("text" in row.get("x", {}) for row in snapshot["measures"]["rec.longest"]["main"]["rows"].values())
    assert all("text" not in row.get("x", {}) for row in result["measures"]["rec.longest"]["main"]["rows"].values())


@pytest.mark.parametrize('hidden', ['excerpts', 'nickname', 'uin', 'public'])
def test_repeated_body_keys_and_old_copy_notes_follow_privacy(repeated_snapshot, hidden, monkeypatch):
    from app.compose.expand import expand
    from app.deliver.html import read_manifest, template_dir
    from app.deliver.analysis import render_analysis

    original, phrase = repeated_snapshot
    snapshot = deepcopy(original)
    person = snapshot['roster'][0]
    output = snapshot['measures']['rec.topText']
    raw = [phrase + '甲', phrase + '乙']
    output['main']['rows'] = {text: {'v': i, 'x': {'label': text[:40]}} for i, text in enumerate(raw, 2)}
    output['personal']['rows'][person['pid']] = {'v': 1, 'x': {'text': phrase}, 'd': phrase}
    snapshot['measures']['rec.copyPaste']['main']['facts'] = {'note': '最大一组 3 条「' + phrase + '」'}
    policy = PrivacyPolicy.from_mode('public') if hidden == 'public' else PrivacyPolicy.custom([hidden])
    result = apply_analysis_privacy(snapshot, policy, schemas_for_analysis(snapshot))
    validate_analysis(result)
    safe = result['measures']['rec.topText']
    rows = safe['main']['rows']
    assert [row['v'] for row in rows.values()] == [2, 3]
    assert phrase not in str(safe)
    assert phrase not in result['measures']['rec.copyPaste']['main']['facts']['note']
    assert list(output['main']['rows']) == raw
    if policy.hides('excerpts'):
        assert '周五靠窗那桌' not in str(safe)
    else:
        assert '周五靠窗那桌' in str(safe)
    plan = {'theme': 'standard', 'mode': 'custom', 'items': [
        {'id': 'quotes', 'module': 'rec-topText', 'data': {'drop': [raw[0]]}}]}
    manifest = read_manifest(template_dir('standard'))
    layout = expand(manifest, result, plan, row_keys={"text": dict(zip(raw, rows))})
    assert [r['value'] for r in layout['scenes'][0]['modules'][0]['payload']['rows']] == [3]
    assert phrase not in str(layout['scenes'])
    monkeypatch.setattr('app.deliver.raster_avatars.group_avatar', lambda *args: None)
    monkeypatch.setattr('app.deliver.raster_avatars.prepare', lambda *args, **kwargs: {})
    assert phrase not in str(render_analysis(result, layout))


def test_private_scene_resolves_hidden_text_before_matching_nicknames(repeated_snapshot, monkeypatch):
    import json
    from app.api import analysis as api

    snapshot = deepcopy(repeated_snapshot[0])
    name = snapshot['roster'][0]['name']
    phrase = '同桌带了两块方糖'
    keys = [name, phrase, '约在星期五']
    snapshot['measures']['rec.topText']['main']['rows'] = {
        text: {'v': i, 'x': {'label': text}} for i, text in enumerate(keys, 2)}
    monkeypatch.setattr(api, '_load', lambda *args: snapshot)
    plan = {'theme': 'standard', 'mode': 'custom', 'items': [
        {'id': 'quotes', 'module': 'rec-topText', 'data': {'drop': keys[:2]}}]}
    body = {'plan': plan, 'privacy': {'hide': ['nickname', 'excerpts']}}
    layout = json.loads(api.preview_scene(None, 'synthetic', body).body)
    module = layout['scenes'][0]['modules'][0]
    assert [r['value'] for r in module['payload']['rows']] == [4]
    assert phrase not in str(layout)
    assert plan['items'][0]['data']['drop'] == keys[:2]
