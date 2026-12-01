"""Unicode facts preserve identities and the full glyph pool before presentation."""
from copy import deepcopy
import pytest
from app.declare.analysis import validate_analysis
from app.declare.registry import ITEMS_BY_ID
from app.ingest.identity import build_identity_index
from tests.fixture_messages import load_export
from app.measure.analysis import AnalysisSession
from app.measure.emit import Emit
from app.view.blocks import blocks
from tests._helpers import msg, user, text_element, face_element, write_export
ITEMS = ['emoji.count', 'emoji.top', 'emoji.mood', 'emote.count']

def session_for(tmp_path, texts):
    messages = [msg(msg_id=str(index), seq=index, ts=1793080800000 + index * 60000, sender=user(pid, '同名'), elements=[text_element(text), face_element()]) for index, (pid, text) in enumerate(texts, 1)]
    export = load_export(str(write_export(tmp_path, messages)))
    return AnalysisSession(export, build_identity_index(export.messages), 'unicode-fixture')

def test_same_names_do_not_merge_and_non_users_retain_zero(tmp_path):
    session = session_for(tmp_path, [('10001', '😀😀😁'), ('10002', '😁'), ('10003', '普通文字')])
    result = session.run('same-name', item_ids=ITEMS)
    assert all((row['status'] == 'ok' for row in result['results'].values())), session.engine.errors
    rows = result['measures']['emoji.count']['main']['rows']
    assert {pid: cell['v'] for pid, cell in rows.items()} == {'10001': 3, '10002': 1, '10003': 0}
    assert {pid: cell['v'] for pid, cell in result['measures']['emote.count']['main']['rows'].items()} == {'10001': 4, '10002': 2, '10003': 1}
    top = result['measures']['emoji.top']
    assert top['main']['subject'] == 'group'
    assert top['main']['rows']['😁']['x']['users'] == 2
    assert top['personal']['rows']['10001']['x']['glyph'] == '😀'
    assert top['personal']['rows']['10003']['v'] == 0
    assert all(('emoji' not in ITEMS_BY_ID[item_id].sources for item_id in ITEMS))
    assert 'emoji.top_n' not in result['params']['emoji.top']

def test_initial_person_only_snapshot_is_rejected_and_can_be_recomputed(tmp_path):
    session = session_for(tmp_path, [('10001', '😀😀'), ('10002', '😁')])
    current = session.run('current', item_ids=['emoji.top'])
    historical = deepcopy(current)
    historical['results']['emoji.top']['outputRevisions'] = {'main': 1}
    historical['measures']['emoji.top'] = {'main': deepcopy(current['measures']['emoji.top']['personal'])}
    with pytest.raises(ValueError):
        validate_analysis(historical)
    rerun = session.run('rerun', previous=historical, item_ids=['emoji.top'])
    assert rerun['measures']['emoji.top'] == current['measures']['emoji.top']
    with pytest.raises(ValueError, match='subject'):
        Emit(ITEMS_BY_ID['emoji.top'], ['10001']).person('main', '10001', v=2)
