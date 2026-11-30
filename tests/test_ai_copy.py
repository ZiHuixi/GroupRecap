"""AI slots use the real composer and fake providers; no network or real chat data."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

from app.compose.expand import expand
from app.compose.manifest import LayoutError, normalize_manifest
from app.compose.normalize import normalize_plan
from app.deliver.ai import copy_tasks, compose_module_copies
from app.deliver.html import read_manifest
from app.deliver.analysis import render_analysis
from app.infra import analysis_store
from tests.test_api import api as api

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def data():
    return json.loads((ROOT / 'templates/_toolkit/dataset/analysis.json').read_text(encoding='utf-8'))


@pytest.fixture
def theme():
    return read_manifest(ROOT / 'templates/standard')


def tasks(data, theme, plan=None, scope='group', member=None):
    return copy_tasks(data, theme, expand(theme, data, plan, scope=scope, member=member), member=member)


def saved_plan(task, text='这里留下一段轻松的群聊旁白。', *, personal=False):
    branch = {'theme': 'standard', 'overrides': {task['nodeId']: {'options': {'_aiCopy': {
        task['member']: {task['slotId']: {'text': text, 'fingerprint': task['fingerprint']}}}}}}}
    return {'theme': 'standard', 'personal': branch} if personal else branch


def test_only_placed_slots_are_collected_and_facts_keep_meaning(data, theme):
    plan = {'theme': 'standard', 'mode': 'custom', 'items': [
        {'id': 'a', 'module': 'msg-count', 'source': 'msg.count::main'},
        {'id': 'b', 'module': 'time-hour', 'source': 'time.hour::main', 'hidden': True}]}
    found = tasks(data, theme, plan)
    assert len(found) == 1 and found[0]['nodeId'] == 'a'
    facts = found[0]['facts']['outputs'][0]
    assert facts['metric'] and facts['source'] == 'msg.count::main'
    assert facts['statistics']['rows'][0]['value'] > 0
    assert 'average' not in facts['statistics']


def test_context_excludes_identities_quotes_and_untrusted_display(data, theme):
    member = data['roster'][0]
    member['name'] = 'SECRET_NICKNAME'
    data['group']['name'] = 'SECRET_GROUP'
    cloud = data['measures']['word.cloud']['main']['rows']
    word = 'SECRET_CLOUD_WORD'
    cloud[word] = {**cloud.pop(next(iter(cloud))), 'd': 'SECRET_QUOTE'}
    plan = {'theme': 'standard', 'mode': 'custom', 'items': [
        {'id': 'cloud', 'module': 'word-cloud', 'source': 'word.cloud::main'},
        {'id': 'rank', 'module': 'msg-count', 'source': 'msg.count::main'}]}
    context = json.dumps([t['facts'] for t in tasks(data, theme, plan)], ensure_ascii=False)
    assert all(secret not in context for secret in ('SECRET_NICKNAME', 'SECRET_GROUP', 'SECRET_QUOTE', member['pid'], word))
    assert 'rank' in context and 'value' in context


def test_multiple_slots_survive_save_and_invalidate_on_data_or_requirements(data, theme):
    # Exercise an explicit cover, independently of the theme's editorial default.
    theme['defaultPlan'] = [{'id': 'cover', 'module': 'cover'}]
    theme['modules']['cover']['aiSlots'] = {
        'intro': {'label': '引言', 'purpose': '轻松开场', 'position': 'after-heading', 'maxChars': 30},
        'footer': {'label': '收尾', 'purpose': '邀请阅读', 'position': 'footer', 'maxChars': 20}}
    found = [t for t in tasks(data, theme) if t['nodeId'].endswith('cover')]
    assert len(found) == 2 and len({t['id'] for t in found}) == 2
    target = found[0]
    plan = normalize_plan(saved_plan(target), 'standard')
    assert next(t for t in tasks(data, theme, plan) if t['id'] == target['id'])['fresh']
    changed = deepcopy(data)
    changed['group']['analyzedMessages'] += 1
    assert not next(t for t in tasks(changed, theme, plan) if t['id'] == target['id'])['fresh']
    theme['modules']['cover']['aiSlots']['intro']['purpose'] = '新的要求'
    assert not next(t for t in tasks(data, theme, plan) if t['id'] == target['id'])['fresh']


def test_personal_text_is_member_specific_and_exports_all_saved_members(data, theme):
    a, b = [m['pid'] for m in data['roster'][:2]]
    task = tasks(data, theme, scope='person', member=a)[0]
    plan = saved_plan(task, personal=True)
    first = tasks(data, theme, plan, scope='person', member=a)[0]
    second = tasks(data, theme, plan, scope='person', member=b)[0]
    assert first['fresh'] and not second['fresh']
    assert first['id'] != second['id']
    exported = expand(theme, data, plan, scope='person')
    instance = exported['scenes'][0]['modules'][0]
    assert a in instance['copy']['texts'] and b not in instance['copy']['texts']
    plan['personal']['overrides'][task['nodeId']]['options']['_aiCopy'][a][task['slotId']]['text'] = ''
    assert not tasks(data, theme, plan, scope='person', member=a)[0]['fresh']


@pytest.mark.parametrize('slot', [
    {'label': 'x', 'position': 'x', 'purpose': 'x', 'maxChars': 0},
    {'label': 'x', 'position': 'x', 'purpose': 'x', 'maxChars': 30, 'inputs': ['missing']},
    {'label': 'x', 'position': 'x', 'purpose': 'x', 'maxChars': 30, 'reportFields': ['name']},
])
def test_invalid_theme_slots_are_rejected(theme, slot):
    theme['modules']['cover']['aiSlots'] = {'intro': slot}
    with pytest.raises(LayoutError):
        normalize_manifest(theme)


def test_provider_receives_only_slot_requirements_and_facts(monkeypatch, data, theme):
    picked = tasks(data, theme)[:2]
    calls = []
    def complete(**kwargs):
        calls.append(kwargs)
        rows = json.loads(kwargs['messages'][1]['content'])['slots']
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({
            'items': [{'id': row['id'], 'text': '留在这里的每一句话，都让这段群聊有了声音。'} for row in rows]})))])
    def client(**kwargs):
        assert kwargs['max_retries'] == 0
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=complete)))
    monkeypatch.setitem(sys.modules, 'openai', SimpleNamespace(OpenAI=client))
    result = compose_module_copies(picked, api_key='TEST_SECRET', model='chosen-model')
    assert len(result) == 2 and calls[0]['model'] == 'chosen-model'
    sent = calls[0]['messages'][1]['content']
    assert picked[0]['nodeId'] not in sent and 'TEST_SECRET' not in sent
    assert picked[0]['member'] == ''


@pytest.mark.parametrize('reply', ['{}', '{"items":[]}', '{"items":[{"id":[],"text":"oops"}]}'])
def test_bad_provider_output_is_rejected_not_silently_truncated(monkeypatch, data, theme, reply):
    monkeypatch.setitem(sys.modules, 'openai', SimpleNamespace(OpenAI=lambda **kw: SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kw: SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=reply))]))))))
    with pytest.raises(ValueError, match='格式或字数'):
        compose_module_copies(tasks(data, theme)[:1], api_key='TEST_SECRET')


def test_api_generates_only_requested_slots_and_saved_export_is_static(api, data, monkeypatch):
    analysis_store.publish(api.client.app.state.paths.analyses, data)
    body = {'report_id': data['analysisId'], 'template': 'standard', 'plan': {'theme': 'standard'}, 'scope': 'group'}
    response = api.client.post('/api/ai/slots', json=body)
    assert response.status_code == 200, response.text
    picked = response.json()['tasks'][0]
    captured = []
    def provider(rows, **kwargs):
        captured.extend(rows)
        return {row['id']: '这段群聊里的日常，值得再看一眼。' for row in rows}
    monkeypatch.setattr('app.deliver.ai.compose_module_copies', provider)
    assert api.client.post('/api/ai/modules', json={**body, 'tasks': [picked['id']]}).status_code == 400
    response = api.client.post('/api/ai/modules', json={**body, 'tasks': [picked['id']], 'model': 'my-model'}, headers={'X-API-Key': 'secret'})
    assert response.status_code == 200, response.text
    assert len(captured) == 1
    result = response.json()['copies'][0]
    plan = saved_plan(picked, result['text'])
    assert api.client.put('/api/plans/' + data['analysisId'], json={'plan': plan}).status_code == 200
    page = api.client.post('/api/analysis/' + data['analysisId'] + '/html', json={})
    assert page.status_code == 200 and result['text'] in page.text
    assert page.headers['X-Report-Copy'] == '1'
    empty = api.client.post('/api/analysis/' + data['analysisId'] + '/html', json={'plan': None})
    assert empty.status_code == 200
    assert empty.headers['X-Report-Copy'] == '0'
    assert 'secret' not in page.text and '/ai/modules' not in page.text
    bad = api.client.post('/api/ai/modules', json={**body, 'tasks': ['missing']}, headers={'X-API-Key': 'secret'})
    assert bad.status_code == 400


def test_provider_error_does_not_echo_key_or_request_url(monkeypatch, data, theme):
    def fail(**kwargs):
        raise RuntimeError('https://example.test/?key=TEST_SECRET')
    monkeypatch.setitem(sys.modules, 'openai', SimpleNamespace(OpenAI=fail))
    with pytest.raises(ValueError) as error:
        compose_module_copies(tasks(data, theme)[:1], api_key='TEST_SECRET')
    assert 'TEST_SECRET' not in str(error.value) and 'example.test' not in str(error.value)


def test_overlong_output_and_duplicate_ids_preserve_existing_copy(monkeypatch, data, theme):
    picked = tasks(data, theme)[:1]
    text = '长' * (picked[0]['slot']['maxChars'] + 1)
    for rows in ([{'id': picked[0]['id'], 'text': text}],
                 [{'id': picked[0]['id'], 'text': '文字'}] * 2):
        reply = json.dumps({'items': rows})
        monkeypatch.setitem(sys.modules, 'openai', SimpleNamespace(OpenAI=lambda **kw: SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kw: SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=reply))]))))))
        if len(rows) == 1:
            result = compose_module_copies(picked, api_key='TEST_SECRET')
            assert result == {picked[0]['id']: ''} and result.notices[0]['kind'] == 'fallback'
        else:
            with pytest.raises(ValueError, match='格式或字数'):
                compose_module_copies(picked, api_key='TEST_SECRET')


def test_personal_requires_member_and_api_rejects_invalid_config(api, data):
    analysis_store.publish(api.client.app.state.paths.analyses, data)
    body = {'report_id': data['analysisId'], 'template': 'standard', 'plan': {'theme': 'standard'}, 'scope': 'person'}
    assert api.client.post('/api/ai/slots', json=body).status_code == 400
    body['scope'] = 'group'
    slot = api.client.post('/api/ai/slots', json=body).json()['tasks'][0]
    response = api.client.post('/api/ai/modules', json={**body, 'tasks': [slot['id']], 'base_url': 'https://user:secret@example.test'}, headers={'X-API-Key': 'secret'})
    assert response.status_code == 400


def test_same_slot_module_instances_have_unique_ids_and_distinct_targets(data, theme):
    background = next(k for k, v in theme['slotModules'].items() if v['tier'] == 'half')
    plan = {'theme': 'standard', 'mode': 'custom', 'items': [{'id': 'pair', 'background': background,
        'modules': [{'module': 'msg-count-half', 'source': 'msg.count::main'}] * 2}]}
    found = tasks(data, theme, plan)
    assert {t['nodeId'] for t in found} == {'pair.0', 'pair.1'} and len({t['id'] for t in found}) == 2


def test_export_publishes_valid_copy_without_stale_or_hidden_drafts(data, theme):
    task = tasks(data, theme)[0]
    plan = saved_plan(task, '这段有效旁白会随报告一起保留。')
    storage = plan['overrides'][task['nodeId']]['options']['_aiCopy']
    storage['unmatched-account'] = {'commentary': {'text': 'SECRET_DRAFT', 'fingerprint': '0' * 64}}
    page = render_analysis(data, expand(theme, data, plan))
    assert '这段有效旁白会随报告一起保留。' in page
    assert '_aiCopy' not in page and 'SECRET_DRAFT' not in page and 'unmatched-account' not in page
    changed = deepcopy(data)
    changed['group']['analyzedMessages'] += 1
    page = render_analysis(changed, expand(theme, changed, plan))
    assert '这段有效旁白会随报告一起保留。' not in page


def test_fact_projection_drops_identity_dictionary_keys_and_display_strings():
    from app.deliver.ai import _facts
    payload = {'prim': 'rank', 'rows': [{'value': 12, 'display': 'SECRET_DISPLAY',
        'SECRET_ACCOUNT': {'value': 99}, 'counts': {'SECRET_NICKNAME': {'count': 3}}}],
        'SECRET_LIST': [{'value': 1}] * 30}
    result = _facts(payload, 'msg.count::main', 12)
    encoded = json.dumps(result)
    assert 'SECRET' not in encoded
    assert result['statistics']['rows'][0]['value'] == 12


def test_allow_empty_retains_default_without_relaxing_nonempty_length(monkeypatch, data, theme):
    picked = tasks(data, theme)[:1]
    assert picked[0]['slot']['allowEmpty']
    def provider(text):
        return SimpleNamespace(OpenAI=lambda **kw: SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
            create=lambda **kw: SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({
                'items': [{'id': picked[0]['id'], 'text': text}]})))])))))
    monkeypatch.setitem(sys.modules, 'openai', provider(''))
    assert compose_module_copies(picked, api_key='test') == {picked[0]['id']: ''}
    monkeypatch.setitem(sys.modules, 'openai', provider('短'))
    result = compose_module_copies(picked, api_key='test')
    assert result == {picked[0]['id']: ''} and result.notices[0]['kind'] == 'fallback'


@pytest.mark.parametrize('style', [{'tone': []}, {'examples': ['a']*9}, {'avoid': 'bad'}, {'unknown': True}])
def test_invalid_theme_voice_is_rejected(theme, style):
    theme['aiStyle'] = style
    with pytest.raises(LayoutError):
        normalize_manifest(theme)


def test_api_cross_batch_context_is_validated_and_preserves_usage(api, data, monkeypatch):
    analysis_store.publish(api.client.app.state.paths.analyses, data)
    body = {'report_id': data['analysisId'], 'template': 'standard', 'plan': {'theme': 'standard'}, 'scope': 'group'}
    found = api.client.post('/api/ai/slots', json=body).json()['tasks']
    captured = []
    def provider(rows, **kwargs):
        captured.extend(rows)
        return {row['id']: '这几位，谁也没少说。' for row in rows}
    monkeypatch.setattr('app.deliver.ai.compose_module_copies', provider)
    response = api.client.post('/api/ai/modules', json={**body, 'tasks': [found[1]['id']], 'covered_tasks': [found[0]['id']]}, headers={'X-API-Key': 'test'})
    assert response.status_code == 200, response.text
    assert captured[0]['coveredTasks'] == [found[0]['id']]
    assert api.client.post('/api/ai/modules', json={**body, 'tasks': [found[1]['id']], 'covered_tasks': ['secret-draft']}, headers={'X-API-Key': 'test'}).status_code == 400
    assert len(captured) == 1


@pytest.mark.parametrize(('content', 'finish_reason', 'refusal', 'reason'), [
    ('', 'stop', None, '正文为空'),
    ('not json', 'stop', None, '不是有效 JSON'),
    ('{"items": []}', 'stop', None, '非空数组'),
    ('{"items":', 'length', None, '输出被截断'),
    ('', 'content_filter', None, '内容过滤'),
    ('', 'stop', 'refusal text must not be echoed', '拒绝生成'),
])
def test_invalid_response_reports_specific_reason_without_echoing_content(monkeypatch, data, theme, content, finish_reason, refusal, reason):
    response = SimpleNamespace(choices=[SimpleNamespace(finish_reason=finish_reason,
        message=SimpleNamespace(content=content, refusal=refusal))])
    monkeypatch.setitem(sys.modules, 'openai', SimpleNamespace(OpenAI=lambda **kw: SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kw: response)))))
    with pytest.raises(ValueError) as error:
        compose_module_copies(tasks(data, theme)[:1], api_key='TEST_SECRET')
    assert reason in str(error.value) and '校验模型返回内容' in str(error.value)
    assert 'not json' not in str(error.value) and 'refusal text' not in str(error.value)
