"""Review evidence comes from the selected original messages; draft rules really cut text."""
import pytest
import hashlib
from copy import deepcopy
from fastapi.testclient import TestClient

from app.server import create_app
from app.infra import analysis_store
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.privacy import PrivacyPolicy
from app.declare.privacy import schemas_for_analysis
from tests._helpers import msg, user, text_element, write_export
from app.view.text_review_context import context, source, settings_json, _parsed_source


@pytest.fixture
def report(tmp_path):
    lines = ['😀猫猫今天修赛博功德，南京市天气很好', '猫猫是昵称，赛博功德还有很多',
             '😀猫猫今天修赛博功德，南京市天气很好',
             'https://bilibili.com/?source=cat', 'bilibili正文与猫咪',
             'cat scatter cat2', '原句 <script>alert(1)</script> 猫猫']
    raw = write_export(tmp_path, [msg(msg_id=str(i), seq=i, ts=1793080800000+i*1000, sender=user('10001', '猫猫'),
        elements=[text_element(line)]) for i, line in enumerate(lines)]).read_bytes()
    app = create_app(str(tmp_path / 'data'))
    with TestClient(app) as client:
        response = client.post('/api/analysis/sync', files={'file': ('chat.json', raw)})
        assert response.status_code == 200, response.text
        snapshot = response.json()
        yield client, app, snapshot


def test_original_evidence_highlights_unicode_and_distinct_lines(report):
    client, app, snapshot = report
    base = '/api/analysis/' + snapshot['analysisId']
    response = client.get(base + '/text-review/context', params={'word': '猫猫', 'limit': 1})
    assert response.status_code == 200, response.text
    evidence = response.json()
    assert evidence['available'] and evidence['hasMore']
    first = evidence['examples'][0]
    assert first['name'] == '猫猫' and first['tokens']
    assert all(first['text'][r['start']:r['end']] == '猫猫' for r in first['highlights'])
    assert first['highlights'][0]['start'] == 1  # codepoints, not UTF-16 units
    next_page = client.get(base + '/text-review/context', params={'word': '猫猫', 'limit': 1, 'offset': 1}).json()
    assert next_page['examples'][0]['text'] != first['text']
    assert next_page['matchedMessages'] == evidence['matchedMessages']
    assert client.get(base + '/text-review/context', params={'word': 'cat'}).json()['totalMatches'] == 1
    bilibili = client.get(base + '/text-review/context', params={'word': 'bilibili'}).json()
    assert bilibili['totalMatches'] == 1 and bilibili['examples'][0]['text'] == 'bilibili正文与猫咪'


def test_preview_rules_are_real_and_do_not_save_or_confirm(report):
    client, app, snapshot = report
    base = '/api/analysis/' + snapshot['analysisId']
    review = client.get(base + '/text-review').json()
    draft = {'token': review['token'], 'text': '猫猫修赛博功德，南京市',
             'joinedWords': ['赛博功德'], 'splitWords': {'南京市': ['南京', '市']},
             'mergedWords': {'猫猫': '喵星人'}, 'excludedWords': []}
    response = client.post(base + '/text-review/preview', json=draft)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['original'] == draft['text'] and result['changed']
    assert '赛博功德' in result['after']['tokens'] and '喵星人' in result['after']['tokens']
    assert '南京市' not in result['after']['tokens'] and '南京' in result['after']['tokens']
    assert client.get(base + '/text-review').json() == review
    assert client.post(base + '/text-review/preview', json=dict(draft, token='stale')).status_code == 409
    assert client.post(base + '/text-review/preview', json=dict(draft, text='x'*2001)).status_code == 400
    assert client.post(base + '/text-review/preview', json=dict(draft, joinedWords=['南京市'])).status_code == 400


def test_apply_roundtrips_split_join_and_alias_evidence_without_changing_parent(report):
    client, app, snapshot = report
    base = '/api/analysis/' + snapshot['analysisId']
    review = client.get(base + '/text-review').json()
    response = client.post(base + '/text-review', json={'token': review['token'], 'joinedWords': ['赛博功德'],
        'splitWords': {'南京市': ['南京', '市']}, 'mergedWords': {'猫猫': '喵星人'}, 'excludedWords': []})
    assert response.status_code == 200, response.text
    child = '/api/analysis/' + response.json()['analysisId']
    child_review = client.get(child + '/text-review').json()
    assert child_review['joinedWords'] == ['赛博功德']
    assert child_review['splitWords'] == {'南京市': ['南京', '市']} and not child_review['confirmed']
    example = client.get(child + '/text-review/context', params={'word': '喵星人'}).json()['examples'][0]
    assert '猫猫' in example['text'] and '喵星人' in example['analysisText']
    assert '赛博功德' in example['tokens']
    assert client.get(base + '/text-review').json()['joinedWords'] == []


def test_evidence_respects_analysis_privacy_and_source_integrity(report):
    client, app, snapshot = report
    hidden = apply_analysis_privacy(snapshot, PrivacyPolicy.custom(['uin', 'nickname', 'precise_time']), schemas_for_analysis(snapshot))
    hidden['analysisId'] = 'hidden-review'
    analysis_store.publish(app.state.paths.analyses, hidden)
    evidence = client.get('/api/analysis/hidden-review/text-review/context', params={'word': '赛博功德'}).json()
    assert evidence['available'] and evidence['examples']
    assert all(row['name'].startswith('群友') and '10001' not in row['text'] and '猫猫' not in row['text']
               and len(row['time']) == 10 for row in evidence['examples'])
    hidden['analysisId'] = 'no-excerpts'
    hidden['privacy']['hide'].append('excerpts')
    analysis_store.publish(app.state.paths.analyses, hidden)
    unavailable = client.get('/api/analysis/no-excerpts/text-review/context', params={'word': '赛博功德'}).json()
    assert not unavailable['available'] and not unavailable['examples']
    source = app.state.paths.uploads / (snapshot['analysisId'] + '.json')
    source.write_text('{}', encoding='utf8')
    replaced = client.get('/api/analysis/' + snapshot['analysisId'] + '/text-review/context', params={'word': '赛博功德'}).json()
    assert not replaced['available'] and not replaced['examples'] and '变化' in replaced['reason']


def test_evidence_uses_the_reports_selected_date_and_member_scope(report):
    client, app, snapshot = report
    base = '/api/analysis/' + snapshot['analysisId']
    child = client.post(base + '/reanalyze', json={'changes': {}, 'inputSettings': {
        'startMs': 1793080801000, 'endMs': 1793080801000}})
    assert child.status_code == 200, child.text
    evidence = client.get('/api/analysis/' + child.json()['analysisId'] + '/text-review/context',
                          params={'word': '赛博功德'}).json()
    assert evidence['matchedMessages'] == 1 and evidence['totalMatches'] == 1
    assert evidence['examples'][0]['text'] == '猫猫是昵称，赛博功德还有很多'
    empty = client.post(base + '/reanalyze', json={'changes': {}, 'inputSettings': {
        'filters': {'exclude_uins': ['10001']}}})
    assert empty.status_code == 200, empty.text
    evidence = client.get('/api/analysis/' + empty.json()['analysisId'] + '/text-review/context',
                          params={'word': '赛博功德'}).json()
    assert evidence['available'] and not evidence['examples'] and evidence['matchedMessages'] == 0


def evidence_source(app, snapshot, settings=None):
    path = app.state.paths.uploads / (snapshot['analysisId'] + '.json')
    stat = path.stat()
    return source(str(path), (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size),
                  snapshot['provenance']['inputFingerprint'],
                  settings_json(settings if settings is not None else snapshot['provenance']['inputSettings']))


def test_word_and_meme_contexts_apply_separate_aliases_and_token_rules(report):
    _, app, snapshot = report
    settings = dict(snapshot['provenance']['inputSettings'], mergedWords={'猫猫': '喵星人'},
                    joinedWords=['赛博功德'], excludedWords=['南京市'])
    evidence = evidence_source(app, snapshot, settings)
    word = context(snapshot, evidence, '喵星人')
    meme = context(snapshot, evidence, '喵星人', domain='meme')
    assert word['matchedMessages'] > 0 and not meme['matchedMessages']
    assert all('喵星人' in row['analysisText'] for row in word['examples'])
    original = context(snapshot, evidence, '猫猫', domain='meme')
    assert original['matchedMessages'] == word['matchedMessages']
    assert '猫猫' in original['examples'][0]['analysisText']
    assert '喵星人' not in original['examples'][0]['tokens']
    assert '南京市' in original['examples'][0]['tokens']


def test_context_segmenter_cache_isolated_by_domain_and_effective_parameters(report):
    _, app, snapshot = report
    evidence = evidence_source(app, snapshot)
    params = settings_json({'segment.max_token_length': 20})
    word = evidence.segmenter(params)
    meme = evidence.segmenter(params, domain='meme')
    assert word is not meme
    assert evidence.segmenter(params) is word
    assert evidence.segmenter(params, domain='meme') is meme
    short = evidence.segmenter(settings_json({'segment.max_token_length': 1}), domain='meme')
    assert short is not meme
    assert short.cut('南京市') == []
    modified = deepcopy(snapshot)
    modified['params']['word.cloud']['segment.max_token_length'] = 1
    modified['params']['meme.hot']['segment.max_token_length'] = 20
    assert context(modified, evidence, '南京市')['examples'][0]['tokens'] != context(
        modified, evidence, '南京市', domain='meme')['examples'][0]['tokens']


def test_rule_changes_reuse_parsed_input_but_file_revision_and_fingerprint_are_checked(tmp_path, monkeypatch):
    import app.view.text_review_context as module
    path = write_export(tmp_path, [msg(msg_id='1', seq=1, ts=1793080800000,
        sender=user('10001', '成员'), elements=[text_element('猫猫')])])
    expected = 'sha256:' + hashlib.sha256(path.read_bytes()).hexdigest()
    stat = path.stat()
    stamp = stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size
    source.cache_clear()
    _parsed_source.cache_clear()
    load = module.load_export
    calls = []
    def counted_load(path):
        calls.append(path)
        return load(path)
    monkeypatch.setattr(module, 'load_export', counted_load)
    first = source(str(path), stamp, expected, settings_json({}))
    second = source(str(path), stamp, expected, settings_json({'mergedWords': {'猫猫': '喵星人'}}))
    assert first is not second
    assert first.preprocessing.export is second.preprocessing.export
    assert first.identity is second.identity
    assert len(calls) == 1
    with pytest.raises(ValueError, match='变化'):
        source(str(path), stamp, 'sha256:incorrect', settings_json({}))
    path.write_text('{}', encoding='utf8')
    replaced_stat = path.stat()
    replaced_stamp = replaced_stat.st_mtime_ns, replaced_stat.st_ctime_ns, replaced_stat.st_size
    with pytest.raises(ValueError, match='变化'):
        source(str(path), replaced_stamp, expected, settings_json({}))
    assert len(calls) == 1  # Reject before parsing unrelated input.
