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
    assert original['examples'][0]['tokens'] == []  # Meme review never displays tokenization.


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


def test_stream_reports_real_scan_counts_and_reuses_match_index_for_pagination(report, monkeypatch):
    import json
    import app.view.text_review_context as module
    client, app, snapshot = report
    base = '/api/analysis/' + snapshot['analysisId'] + '/text-review/context'
    events = [json.loads(line) for line in client.get(base, params={'word': '猫猫', 'stream': True, 'limit': 1}).text.splitlines()]
    assert events[0] == {'type': 'progress', 'stage': 'source'}
    assert events[-1]['type'] == 'result'
    scan = [row for row in events if row.get('stage') == 'scan']
    assert scan[0]['scanned'] == 0
    assert scan[-1]['scanned'] == scan[-1]['total'] == 7
    first = events[-1]['result']
    original_hits = module._hits
    calls = []
    def counted_hits(text, pattern):
        calls.append(text)
        return original_hits(text, pattern)
    monkeypatch.setattr(module, '_hits', counted_hits)
    cached = [json.loads(line) for line in client.get(base, params={'word': '猫猫', 'stream': True, 'limit': 1, 'offset': 1}).text.splitlines()]
    assert any(row.get('cached') for row in cached)
    second = cached[-1]['result']
    assert second['totalMatches'] == first['totalMatches']
    assert second['examples'][0]['text'] != first['examples'][0]['text']
    assert len(calls) == 2  # Only the selected excerpt and its highlights, never the corpus.
    assert client.get(base, params={'word': '猫猫', 'offset': 10001, 'stream': True}).status_code == 422
    assert client.get(base, params={'word': '猫猫', 'domain': 'unknown', 'stream': True}).status_code == 422
    assert client.get(base, params={'word': ' ', 'stream': True}).status_code == 400


def test_meme_context_unions_saved_variants_without_tokenizer_or_word_aliases(report, monkeypatch):
    _, app, snapshot = report
    evidence = evidence_source(app, snapshot, dict(snapshot['provenance']['inputSettings'], mergedWords={'猫猫': '喵星人'}))
    modified = deepcopy(snapshot)
    modified['measures']['meme.stats'] = {'main': {'facts': {'allCandidates': [{
        'text': '猫猫', 'count': 5, 'variants': [{'text': 'cat'}, {'text': 'bilibili'}]}]}}}
    def forbidden(*args, **kwargs):
        raise AssertionError('Meme context must not construct a tokenizer')
    monkeypatch.setattr(evidence, 'segmenter', forbidden)
    found = context(modified, evidence, '猫猫', domain='meme')
    assert found['matchedMessages'] == 6  # URL-only line does not count.
    assert all(row['tokens'] == [] for row in found['examples'])
    assert any('cat scatter' in row['text'] for row in found['examples'])
    assert not context(modified, evidence, '喵星人', domain='meme')['matchedMessages']


def test_cancelled_search_is_not_cached_and_search_cache_is_bounded(report):
    from app.view.text_review_context import ContextCancelled
    _, app, snapshot = report
    evidence = evidence_source(app, snapshot)
    evidence._searches.clear()
    stop = [False]
    def progress(event):
        if event['stage'] == 'scan':
            stop[0] = True
    with pytest.raises(ContextCancelled):
        context(snapshot, evidence, '猫猫', progress=progress, should_stop=lambda: stop[0])
    assert not evidence._searches
    assert context(snapshot, evidence, '猫猫')['matchedMessages'] > 0
    for index in range(20):
        context(snapshot, evidence, '不存在' + str(index), domain='meme')
    assert len(evidence._searches) == 12


def test_app_source_caches_are_isolated_and_revision_keys_include_creation_stamp(report, tmp_path, monkeypatch):
    from app.view.text_review_context import ReviewSourceCache
    import app.view.text_review_context as module
    client, app, snapshot = report
    other = create_app(str(tmp_path / 'other-app'))
    assert app.state.text_review_sources is not other.state.text_review_sources
    assert not other.state.text_review_sources.parsed
    settings = settings_json(snapshot['provenance']['inputSettings'])
    path = app.state.paths.uploads / (snapshot['analysisId'] + '.json')
    stat = path.stat()
    cache = ReviewSourceCache()
    initial = cache.get(str(path), (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size), snapshot['provenance']['inputFingerprint'], settings)
    calls = []
    load = module._load_parsed_source
    def counted(*args, **kwargs):
        calls.append(args)
        return load(*args, **kwargs)
    monkeypatch.setattr(module, '_load_parsed_source', counted)
    next_revision = cache.get(str(path), (stat.st_mtime_ns, stat.st_ctime_ns + 1, stat.st_size), snapshot['provenance']['inputFingerprint'], settings)
    assert initial is not next_revision and len(calls) == 1


def test_hidden_original_stream_never_loads_source(report, monkeypatch):
    import json
    client, app, snapshot = report
    hidden = deepcopy(snapshot)
    hidden['analysisId'] = 'stream-hidden'
    hidden['privacy']['hide'] = ['excerpts']
    analysis_store.publish(app.state.paths.analyses, hidden)
    def forbidden(*args, **kwargs):
        raise AssertionError('Hidden excerpts must not load original messages')
    monkeypatch.setattr(app.state.text_review_sources, 'get', forbidden)
    events = [json.loads(line) for line in client.get('/api/analysis/stream-hidden/text-review/context',
        params={'word': '猫猫', 'stream': True}).text.splitlines()]
    assert events[-1]['type'] == 'result' and not events[-1]['result']['available']
    assert not events[-1]['result']['examples']


def test_switching_words_during_cold_parse_keeps_verified_input_for_next_request(report, monkeypatch):
    from app.view.text_review_context import ReviewSourceCache, ContextCancelled
    import app.view.text_review_context as module
    _, app, snapshot = report
    path = app.state.paths.uploads / (snapshot['analysisId'] + '.json')
    stat = path.stat()
    cache, stop, calls = ReviewSourceCache(), [False], []
    load = module.load_export
    def switched_during_parse(path):
        calls.append(path)
        result = load(path)
        stop[0] = True
        return result
    monkeypatch.setattr(module, 'load_export', switched_during_parse)
    args = str(path), (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size), snapshot['provenance']['inputFingerprint'], settings_json(snapshot['provenance']['inputSettings'])
    with pytest.raises(ContextCancelled):
        cache.get(*args, should_stop=lambda: stop[0])
    assert len(cache.parsed) == 1 and not cache.sources
    next_source = cache.get(*args)
    assert len(calls) == 1
    assert context(snapshot, next_source, '猫猫', domain='meme')['matchedMessages'] > 0


@pytest.mark.parametrize('candidate_source', ['family', 'shared', 'A1', 'A2'])
def test_long_expression_context_uses_normalized_variants_and_original_highlight_spans(candidate_source):
    from dataclasses import replace
    from types import SimpleNamespace
    from app.ingest.qce import ChatInfo, normalize_message
    from app.view.text_review_context import ReviewSource
    from app.measure.toolkit.memes import normalize_text, clean_text
    first = '😀小甲发布《星河》\n第１期 ＡＢＣ！'
    second = '小乙发布《星河》 第２期 abc！'
    texts = [first, first, second, first, first + '背景' * 160,
             'https://example.com/long-download-token ' + first]
    messages = [normalize_message(msg(msg_id=str(i), seq=i, ts=1793080800000 + i * 1000,
        sender=user('10001', '成员'), elements=[text_element(text)]), i) for i, text in enumerate(texts)]
    messages[3] = replace(messages[3], image_count=1)
    export = SimpleNamespace(messages=messages, chat_info=ChatInfo())
    evidence = ReviewSource(export, {})
    representative, variant = normalize_text(clean_text(first)), normalize_text(clean_text(second))
    snapshot = {'analysisId': 'normalized-evidence', 'privacy': {'hide': []},
                'roster': [{'pid': '10001', 'name': '成员'}], 'params': {'meme.stats': {}},
                'measures': {'meme.stats': {'main': {'facts': {'allCandidates': [{
                    'text': representative, 'source': candidate_source,
                    'variants': [{'text': representative}, {'text': variant}]}]}}}}}
    found = context(snapshot, evidence, representative, domain='meme', limit=1)
    assert found['matchedMessages'] == found['totalMatches'] == 4
    assert found['hasMore'] and len(found['examples']) == 1
    example = found['examples'][0]
    assert example['text'] == first
    highlight = example['highlights'][0]
    assert first[highlight['start']:highlight['end']] == '小甲发布《星河》\n第１期 ＡＢＣ'
    assert highlight['start'] == 1  # Python codepoints after an astral emoji.
    assert found['matchScope'] == {'normalization': 'long-expression', 'pureTextOnly': True,
                                   'minLength': 5, 'maxLength': 300}
    more = context(snapshot, evidence, representative, domain='meme', limit=10)
    assert len(more['examples']) == 3 and all(row['highlights'] for row in more['examples'])
    assert not context(snapshot, evidence, representative, domain='word')['matchedMessages']
    member_only = context(snapshot, evidence, variant, domain='meme')
    assert member_only['matchedMessages'] == 1
    assert member_only['examples'][0]['text'] == second
    raw = deepcopy(snapshot)
    raw['measures']['meme.stats']['main']['facts']['allCandidates'][0]['source'] = 'short'
    assert not context(raw, evidence, representative, domain='meme')['matchedMessages']
    changed = deepcopy(snapshot)
    changed['params']['meme.stats'] = {'memes.pure_text_only': False, 'memes.doc_cap': 1000}
    assert context(changed, evidence, representative, domain='meme')['matchedMessages'] == 6
    # An unrelated hot item/config must not override a stats-only candidate.
    changed['params']['meme.hot'] = {'memes.pure_text_only': True, 'memes.doc_cap': 30}
    changed['measures']['meme.hot'] = {'main': {'rows': {}}}
    assert context(changed, evidence, representative, domain='meme')['matchedMessages'] == 6
    # When the same trusted variant is published in hot, its scope wins even
    # though stats was inserted first in the snapshot's measures dictionary.
    changed['measures']['meme.hot']['main']['rows'][representative] = {'x': {
        'text': representative, 'source': candidate_source,
        'variants': [{'text': representative}, {'text': variant}]}}
    assert context(changed, evidence, representative, domain='meme')['matchedMessages'] == 4
    assert context(changed, evidence, variant, domain='meme')['matchedMessages'] == 1
    if candidate_source == 'family':
        family_only = deepcopy(snapshot)
        family_only['measures']['meme.stats']['main']['facts'] = {'families': [{
            'candidateText': representative, 'members': [{'text': representative}, {'text': variant}]}]}
        assert context(family_only, evidence, representative, domain='meme')['matchedMessages'] == 4
        assert context(family_only, evidence, variant, domain='meme')['matchedMessages'] == 1


@pytest.mark.parametrize('text', [
    '😀星河《研究》 第１期 ＡＢＣ呀！',
    '第一期 https://example.com/a-long-link 第二期',
    '第一期 abcdefghijklmnopqrst 第二期',
    '星河e\u0301研究ﬃ测试',
    '星河㍿研究①测试',
])
def test_long_normalization_projection_matches_mining_and_maps_only_original_spans(text):
    from app.view.text_review_context import _normalization_map
    from app.measure.toolkit.memes import normalize_text, clean_text
    normalized, spans = _normalization_map(text)
    assert normalized == normalize_text(clean_text(text))
    assert len(normalized) == len(spans)
    assert all(0 <= start < end <= len(text) for start, end in spans)
    assert spans == sorted(spans)
