"""HTTP contracts preserve independently edited word and meme corrections."""
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from app.api import analysis as api
from app.declare.analysis import validate_analysis
from app.declare.input_settings import input_settings
from app.declare.registry import ITEMS_BY_ID
from tests._helpers import publish_review_fixture
from app.measure.emit import Emit
from app.server import create_app


@pytest.fixture
def report(tmp_path, monkeypatch):
    app = create_app(str(tmp_path))
    snapshot = {
        'analysisId': 'domain-review', 'addressing': 'uin', 'privacy': {'mode': 'private', 'hide': []},
        'group': {'id': 'group-1', 'name': '群'}, 'roster': [], 'params': {}, 'results': {}, 'measures': {},
        'provenance': {'inputFingerprint': 'synthetic-content', 'inputSettings': input_settings({
            'excludedWords': ['旧词'], 'excludedMemes': ['旧梗'], 'joinedWords': ['星际鲸落'],
            'mergedWords': {'旧写法': '统一写法'}, 'splitWords': {'摸鱼下班': ['摸鱼', '下班']}})},
    }
    for item_id in ('word.cloud', 'meme.hot'):
        item = ITEMS_BY_ID[item_id]
        out = Emit(item, [])
        out.group('main', '同名候选', v=7 if item_id == 'word.cloud' else 12,
                  **({'x': {'senders': 2, 'days': 1}} if item_id == 'meme.hot' else {}))
        snapshot['measures'][item_id] = out.commit()[0]
        snapshot['results'][item_id] = {'status': 'ok', 'computeRevision': item.computeRevision,
                                      'outputRevisions': {key: output.schemaRevision for key, output in item.outputs.items()}}
    validate_analysis(snapshot)
    publish_review_fixture(app.state.paths, snapshot)
    calls = []

    async def capture_reanalyze(request, analysis_id, body):
        calls.append(deepcopy(body))
        # Model the real reanalysis merge contract without parsing or mining a file.
        previous = api._load(request, analysis_id)
        child = deepcopy(previous)
        child['analysisId'] = 'domain-child-' + str(len(calls))
        child['provenance']['inputSettings'] = input_settings({
            **previous['provenance']['inputSettings'], **body['inputSettings']})
        publish_review_fixture(app.state.paths, child)
        return child

    monkeypatch.setattr(api, 'reanalyze', capture_reanalyze)
    with TestClient(app) as client:
        yield client, snapshot, calls


def test_word_changes_from_local_projection_only(report):
    client, snapshot, calls = report
    original = '/api/analysis/domain-review/text-review'
    assert client.get(original + '/word-changes').status_code == 404
    child = deepcopy(snapshot)
    child['analysisId'] = 'compare-child'
    child['provenance'].update(parentAnalysisId=snapshot['analysisId'], inputSettings=input_settings({
        'startMs': 1000, 'filters': {'exclude_uins': ['secret-member']}, 'excludedWords': ['同名候选']}))
    child['measures']['word.cloud']['main']['rows'].clear()
    publish_review_fixture(client.app.state.paths, child)
    url = '/api/analysis/compare-child/text-review'
    assert client.get(url).json()['hasParent']
    result = client.get(url + '/word-changes')
    assert result.status_code == 200 and 'secret-member' not in result.text
    data = result.json()
    assert {'成员屏蔽', '统计时间'} <= set(data['scope'])
    assert data['rows'] == [dict(word='同名候选', before=7, after=None, delta=None, rules=[0])]
    assert data['rules'][0] == '新增排除：同名候选'
    assert '撤销拆分：摸鱼下班 → 摸鱼 / 下班' in data['rules']
    assert '撤销合并：旧写法 → 统一写法' in data['rules']
    (client.app.state.paths.analyses / 'domain-review.json').unlink()
    assert client.get(url + '/word-changes').status_code == 409
    assert client.get(url).status_code == 200 and not calls


def test_word_changes_match_rule_targets_case_and_known_zero():
    from app.view.word_changes import word_changes

    before = dict(provenance=dict(inputSettings=input_settings()), params={})
    after = dict(provenance=dict(inputSettings=input_settings({
        'mergedWords': {'A站': '平台'}, 'splitWords': {'周末约球': ['周末', '约球']},
        'joinedWords': ['新词']})), params={})
    result = word_changes(before, after, {'a站': ('A站', 2), '平台': ('平台', 1), '约球': ('约球', 0)},
                          {'平台': ('平台', 3), '约球': ('约球', 8), '新词': ('新词', 4)})
    rows = {row['word']: row for row in result['rows']}
    assert rows['平台']['delta'] == 2 and rows['约球']['delta'] == 8
    assert rows['新词']['delta'] is None and rows['A站']['after'] is None
    assert rows['A站']['rules'] == rows['平台']['rules']
    assert all(row['rules'] for row in rows.values())
    assert word_changes(before, before, {'ai': ('AI', 2)}, {'ai': ('ai', 2)})['rows'] == []


def test_get_review_publishes_distinct_domains_and_independent_exclusions(report):
    client, snapshot, calls = report
    response = client.get('/api/analysis/domain-review/text-review')
    assert response.status_code == 200, response.text
    review = response.json()
    assert review['excludedWords'] == ['旧词'] and review['excludedMemes'] == ['旧梗']
    same = [row for row in review['candidates'] if row['word'] == '同名候选']
    assert {(row['domain'], row['count']) for row in same} == {('word', 7), ('meme', 12)}
    assert not calls


def test_catalog_source_filter_keeps_review_identity_and_validates_order(report):
    client, _, calls = report
    url = '/api/analysis/domain-review/text-review'
    initial = client.get(url).json()
    for domain, kind, source, order in [('word', '', 'word.cloud::main', 'cloud'),
                                        ('meme', 'expression', 'meme.hot::main', 'count')]:
        params = dict(domain=domain, kind=kind, admitted=True, source=source, order=order)
        page = client.get(url, params=params).json()
        assert page['token'] == initial['token']
        assert page['total'] == 1 and page['availableSources'] == [source]
        assert page['candidates'][0]['domain'] == domain
        assert client.get(url, params={**params, 'q': '不存在'}).json()['total'] == 0
    for params in [dict(domain='meme', order='cloud'), dict(domain='word', order='other')]:
        assert client.get(url, params=params).status_code == 400
    assert not calls


@pytest.mark.parametrize('payload,expected', [
    ({'excludeWords': ['新词', '旧词']}, {'excludedWords': ['旧词', '新词']}),
    ({'excludeMemes': ['新梗', '旧梗']}, {'excludedMemes': ['旧梗', '新梗']}),
    ({'excludeWords': ['新词'], 'excludeMemes': ['新梗']},
     {'excludedWords': ['旧词', '新词'], 'excludedMemes': ['旧梗', '新梗']}),
    ({'excludeMemes': ['完整复读正文' * 30]},
     {'excludedMemes': ['旧梗', '完整复读正文' * 30]}),
])
def test_additive_review_corrections_append_only_the_requested_domain(report, payload, expected):
    client, snapshot, calls = report
    response = client.post('/api/analysis/domain-review/review/corrections', json=payload)
    assert response.status_code == 200, response.text
    assert calls == [{'changes': {}, 'inputSettings': expected}]
    settings = response.json()['provenance']['inputSettings']
    for key in ('excludedWords', 'excludedMemes', 'joinedWords', 'mergedWords', 'splitWords'):
        assert settings[key] == expected.get(key, snapshot['provenance']['inputSettings'][key])


@pytest.mark.parametrize('payload', [
    {'excludedWords': []}, {'excludedWords': ['新词'], 'joinedWords': ['新合词']},
    {'excludedMemes': []}, {'excludedMemes': ['新梗']},
    {'excludedMemes': ['完整复读正文' * 30]},
])
def test_text_review_submission_preserves_absent_fields_in_both_domains(report, payload):
    client, snapshot, calls = report
    token = client.get('/api/analysis/domain-review/text-review').json()['token']
    response = client.post('/api/analysis/domain-review/text-review', json={'token': token, **payload})
    assert response.status_code == 200, response.text
    assert calls == [{'changes': {}, 'inputSettings': payload}]
    child = client.get('/api/analysis/' + response.json()['analysisId'] + '/text-review').json()
    for key in ('excludedWords', 'excludedMemes', 'joinedWords', 'mergedWords', 'splitWords'):
        assert child[key] == payload.get(key, snapshot['provenance']['inputSettings'][key])


@pytest.mark.parametrize('domain', ['both', 'WORD', '', 'word|meme'])
def test_context_rejects_invalid_domain_before_reading_source(report, domain):
    client, snapshot, calls = report
    response = client.get('/api/analysis/domain-review/text-review/context',
                          params={'word': '同名候选', 'domain': domain})
    assert response.status_code == 422, response.text
    assert any(error['loc'] == ['query', 'domain'] for error in response.json()['detail'])
    assert not calls


def test_context_accepts_complete_long_expressions_without_expanding_word_queries(report, monkeypatch):
    client, _snapshot, _calls = report
    captured = []

    def capture(_request, _snapshot, word, **options):
        captured.append((word, options['domain']))
        return {'word': word, 'domain': options['domain'], 'examples': []}

    monkeypatch.setattr(api, '_text_review_context', capture)
    long_body = '完整的复读正文' * 24
    response = client.get('/api/analysis/domain-review/text-review/context',
                          params={'word': long_body, 'domain': 'meme'})
    assert response.status_code == 200
    assert captured == [(long_body, 'meme')]
    for domain, word in (('word', long_body), ('meme', '长' * 1001)):
        assert client.get('/api/analysis/domain-review/text-review/context',
                          params={'word': word, 'domain': domain}).status_code == 422
    assert len(captured) == 1


@pytest.mark.parametrize('stream', [False, True])
def test_context_forwards_explicit_single_variant_scope_for_sync_and_stream(report, monkeypatch, stream):
    import json
    client, _snapshot, _calls = report
    captured = []

    def capture(_request, _snapshot, word, **options):
        captured.append((word, options['variant_only']))
        return {'word': word, 'examples': [], 'exampleScope': 'variant', 'matchedMessages': 4}

    monkeypatch.setattr(api, '_text_review_context', capture)
    response = client.get('/api/analysis/domain-review/text-review/context', params={
        'word': '742研习社', 'domain': 'meme', 'variantOnly': True, 'stream': stream})
    assert response.status_code == 200
    result = next(json.loads(line)['result'] for line in response.text.splitlines()
                  if json.loads(line)['type'] == 'result') if stream else response.json()
    assert captured == [('742研习社', True)]
    assert result['exampleScope'] == 'variant' and result['matchedMessages'] == 4
