"""Batch selection/cost/adoption share real Scene facts; generation stays explicit."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from app.compose.expand import expand
from app.deliver.ai import copy_tasks
from app.deliver.html import read_manifest
from app.infra import analysis_store
from tests.test_api import api as api


@pytest.fixture
def context(api):
    a = json.loads(Path('templates/_toolkit/dataset/analysis.json').read_text(encoding='utf8'))
    analysis_store.publish(api.client.app.state.paths.analyses, a)
    return a, {'report_id': a['analysisId'], 'template': 'standard', 'plan': {'theme': 'standard'}, 'scope': 'group'}


def slots(api, ctx, owner=''):
    r = api.client.post('/api/ai/slots', json={**ctx, 'scope': 'person' if owner else 'group', 'member': owner or None})
    assert r.status_code == 200, r.text
    return r.json()['tasks']


def draft(task, text='这几位，谁也没少说。'):
    return {k: task[k] for k in ('id', 'nodeId', 'slotId', 'member', 'fingerprint')} | {'text': text}


def test_members_are_published_roster_sorted_by_message_activity(api, context):
    a, ctx = context
    r = api.client.post('/api/ai/members', json=ctx)
    assert r.status_code == 200, r.text
    rows = r.json()['members']
    assert len(rows) == len(a['roster'])
    assert [r['messages'] for r in rows] == sorted([r['messages'] for r in a['roster']], reverse=True)
    assert {r['pid'] for r in rows} == {r['pid'] for r in a['roster']}
    assert rows[0]['activityRank'] == 1 and rows[-1]['activityRank'] == len(rows)
    assert all(set(r) == {'pid', 'name', 'messages', 'activityRank'} for r in rows)


def test_selected_members_and_group_cost_exactly_match_individual_tasks(api, context, monkeypatch):
    a, ctx = context
    monkeypatch.setattr('app.deliver.ai.compose_module_copies', lambda *a, **k: pytest.fail('Cost must never call a provider'))
    members = [r['pid'] for r in a['roster'][:3]]
    all_tasks = [slots(api, ctx)] + [slots(api, ctx, p) for p in members]
    complete = next(t for t in all_tasks[1] if t['eligible'])
    params = {**ctx, 'members': members, 'include_group': True, 'only_missing': True,
              'completed': {complete['id']: complete['fingerprint']}}
    r = api.client.post('/api/ai/estimate', json=params)
    assert r.status_code == 200, r.text
    result = r.json()
    expected = sum(t['eligible'] and not t['fresh'] for tasks in all_tasks for t in tasks)-1
    assert result['slots'] == expected
    assert result['members'] == 3 and len(result['owners']) == 4
    assert result['owners'][0]['member'] == ''
    assert result['requests'] == sum((sum(t['eligible'] and not t['fresh'] and t['id'] != complete['id'] for t in tasks)+7)//8 for tasks in all_tasks)
    assert api.client.get('/api/ai/usage').json()['totalRequests'] == 0
    params['completed'][complete['id']] = '0'*64
    assert api.client.post('/api/ai/estimate', json=params).json()['slots'] == expected+1
    empty = api.client.post('/api/ai/estimate', json={**ctx, 'members': [], 'include_group': False}).json()
    assert empty['slots'] == empty['members'] == empty['requests'] == 0


@pytest.mark.parametrize('members', [['not-published'], ['a', 'a'], [None], 'all'])
def test_invalid_batch_member_selection_is_rejected(api, context, members):
    _, ctx = context
    response = api.client.post('/api/ai/estimate', json={**ctx, 'members': members, 'include_group': True})
    assert response.status_code == 400


def test_mixed_adoption_merges_member_copies_preserves_plan_and_remains_undoable(api, context):
    a, ctx = context
    one, two = [r['pid'] for r in a['roster'][:2]]
    group, first, second = slots(api, ctx)[0], slots(api, ctx, one)[0], slots(api, ctx, two)[0]
    rows = [draft(group), draft(first, '这些是第一位成员采用的独立文案。'), draft(second, '这些是第二位成员采用的独立文案。')]
    before = deepcopy(ctx['plan'])
    r = api.client.post('/api/ai/apply-copies', json={**ctx, 'copies': rows})
    assert r.status_code == 200, r.text
    result = r.json()
    assert result['applied'] == 3 and result['skipped'] == 0 and ctx['plan'] == before
    plan = result['plan']
    assert plan['overrides'][group['nodeId']]['options']['_aiCopy'][''][group['slotId']]['text'] == rows[0]['text']
    storage = plan['personal']['overrides'][first['nodeId']]['options']['_aiCopy']
    assert storage[one][first['slotId']]['text'] == rows[1]['text']
    assert storage[two][second['slotId']]['text'] == rows[2]['text']
    # No write occurs until the editor uses its usual save path, preserving undo.
    assert api.client.get('/api/plans/'+a['analysisId']).json()['plan'] is None
    assert api.client.put('/api/plans/'+a['analysisId'], json={'plan': plan}).status_code == 200
    manifest = read_manifest(Path('templates/standard'))
    exported = expand(manifest, a, plan, scope='person')
    copy = exported['scenes'][0]['modules'][0]['copy']['texts']
    assert copy[one][first['slotId']] == rows[1]['text'] and copy[two][second['slotId']] == rows[2]['text']
    remaining = api.client.post('/api/ai/estimate', json={**ctx, 'plan': plan, 'members': [one, two], 'include_group': True, 'only_missing': True}).json()
    full = api.client.post('/api/ai/estimate', json={**ctx, 'members': [one, two], 'include_group': True, 'only_missing': True}).json()
    assert remaining['slots'] == full['slots']-3


def test_adoption_preserves_materialized_text_and_other_members(api, context):
    a, ctx = context
    owner = a['roster'][0]['pid']
    target = slots(api, ctx, owner)[0]
    manifest = read_manifest(Path('templates/standard'))
    layout = expand(manifest, a, scope='person', member=owner)
    scene = next(s for s in layout['scenes'] if s['id'] == target['nodeId'])
    module = scene['modules'][0]
    existing = {'another': {'commentary': {'text': '另一个成员草稿', 'fingerprint': 'a'*64}}}
    plan = {'theme': 'standard', 'personal': {'theme': 'standard', 'mode': 'custom', 'items': [
        {'id': target['nodeId'], 'module': module['module'], 'options': {**module['options'], '_aiCopy': existing}}]}}
    target = slots(api, {**ctx, 'plan': plan}, owner)[0]
    r = api.client.post('/api/ai/apply-copies', json={**ctx, 'plan': plan, 'copies': [draft(target)]})
    assert r.status_code == 200, r.text
    saved = r.json()['plan']['personal']['overrides'][target['nodeId']]['options']['_aiCopy']
    assert saved['another'] == existing['another'] and owner in saved


def test_adoption_rejects_unknown_members_duplicates_and_invalid_lengths(api, context):
    a, ctx = context
    row = draft(slots(api, ctx, a['roster'][0]['pid'])[0])
    for rows in [[{**row, 'member': 'not-published'}], [row, row], [{**row, 'text': '短'}], [{**row, 'text': '长'*601}]]:
        assert api.client.post('/api/ai/apply-copies', json={**ctx, 'copies': rows}).status_code == 400
    stale = api.client.post('/api/ai/apply-copies', json={**ctx, 'copies': [{**row, 'fingerprint': '0'*64}]}).json()
    assert stale['applied'] == 0 and stale['skipped'] == 1
    blank = api.client.post('/api/ai/apply-copies', json={**ctx, 'copies': [{**row, 'text': ''}]}).json()
    assert blank['applied'] == 1
