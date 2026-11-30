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
from app.view.text_review_context import context, settings_json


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


def test_counted_word_evidence_distinguishes_nested_hit_in_the_same_message(tmp_path):
    lines = ['😀星环城新消息，星环再见', '星环城活动']
    raw = write_export(tmp_path, [msg(msg_id=str(i), seq=i, ts=1793080800000+i*1000,
        sender=user('10001', '测试成员'), elements=[text_element(line)]) for i, line in enumerate(lines)]).read_bytes()
    app = create_app(str(tmp_path / 'data'))
    with TestClient(app) as client:
        original = client.post('/api/analysis/sync', files={'file': ('chat.json', raw)}).json()
        base = '/api/analysis/' + original['analysisId']
        review = client.get(base + '/text-review').json()
        changed = client.post(base + '/text-review', json={'token': review['token'],
                              'joinedWords': ['星环城', '星环']})
        assert changed.status_code == 200, changed.text
        path = '/api/analysis/' + changed.json()['analysisId'] + '/text-review/context'
        assert client.get(path, params={'word': '星环'}).json()['totalMatches'] == 3
        cleanup = client.post('/api/settings/storage/cleanup', json={'keys': ['derived'], 'confirmed': True})
        assert cleanup.status_code == 200 and cleanup.json()['removedFiles'] > 0
        evidence = client.get(path, params={'word': '星环', 'counted': 'true'}).json()
        assert evidence['available'] and evidence['exampleScope'] == 'counted-word'
        assert evidence['totalMatches'] == evidence['matchedMessages'] == 1
        example, = evidence['examples']
        start = lines[0].rindex('星环')
        assert example['highlights'] == [{'start': start, 'end': start + 2}]
        assert client.get(path, params={'word': '星环', 'counted': 'true'}).json() == evidence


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
    app.state.db.save_analysis_config('hidden-review', {'dataset': snapshot['provenance']['dataset'], 'inputSettings': snapshot['provenance']['inputSettings']})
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
    assert replaced['available'] and replaced['examples']  # Immutable corpus no longer depends on the upload.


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
    return app.state.text_review_sources.get_corpus(app.state.paths.root / 'napcat',
        snapshot['provenance']['dataset'],
        settings_json(settings if settings is not None else snapshot['provenance']['inputSettings']))


def test_known_candidate_after_restart_reads_only_indexed_excerpt_pages(report,monkeypatch):
    from app.api import analysis as api
    from app.corpus.snapshot import MessageSequence,ScopedMessageSequence
    client,app,snapshot = report
    base = '/api/analysis/'+snapshot['analysisId']
    catalog = client.get(base+'/text-review',params={'domain':'word','limit':1}).json()
    assert catalog['candidates'] and catalog['total']>=1
    word = catalog['candidates'][0]['word']
    app.state.text_review_sources.sources.clear()
    def forbidden(*args,**kwargs):
        raise AssertionError('Known evidence must not iterate the corpus after restart')
    monkeypatch.setattr(MessageSequence,'__iter__',forbidden)
    monkeypatch.setattr(ScopedMessageSequence,'__iter__',forbidden)
    api._validated_snapshot.cache_clear()
    monkeypatch.setattr(api,'_validated_snapshot',forbidden)
    again = client.get(base+'/text-review',params={'domain':'word','limit':1})
    assert again.status_code==200 and again.json()==catalog
    response = client.get(base+'/text-review/context',params={'word':word,'limit':1})
    assert response.status_code==200,response.text
    result = response.json()
    assert result['available'] and result['examples']
    assert len(result['examples'])==1
    assert client.post(base+'/text-review/confirm',json={'token':catalog['token']}).status_code==200


def test_review_header_never_masks_a_changed_or_deleted_report(report):
    client,app,snapshot = report
    ident = snapshot['analysisId']
    path = analysis_store.analysis_path(app.state.paths.analyses,ident)
    assert app.state.db.get_review_header(ident,(path.stat().st_mtime_ns,path.stat().st_ctime_ns,path.stat().st_size))
    changed = deepcopy(snapshot)
    changed['privacy']['hide'] = ['excerpts']
    path.write_text(__import__('json').dumps(changed,ensure_ascii=False),encoding='utf-8')
    response = client.get('/api/analysis/'+ident+'/text-review/context',params={'word':'猫猫'})
    assert response.status_code==200 and not response.json()['available']
    path.unlink()
    assert client.get('/api/analysis/'+ident+'/text-review').status_code==404


def test_new_numeric_query_uses_saved_report_ownership_without_full_snapshot(report,monkeypatch):
    from app.api import analysis as api
    client,_,snapshot = report
    def forbidden(*args,**kwargs):
        raise AssertionError('Review should use its versioned header and private numeric context')
    api._validated_snapshot.cache_clear()
    monkeypatch.setattr(api,'_validated_snapshot',forbidden)
    response = client.get('/api/analysis/'+snapshot['analysisId']+'/text-review/context',
        params={'word':'123456789','domain':'meme'})
    assert response.status_code==200,response.text
    result = response.json()
    assert result['available'] and result['totalMatches']==0 and result['independentMatches']==0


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


def test_rule_changes_use_separate_scopes_and_dataset_fingerprint_is_checked(report):
    client, app, snapshot = report
    first = evidence_source(app, snapshot)
    second = evidence_source(app, snapshot, dict(snapshot['provenance']['inputSettings'], mergedWords={'猫猫': '喵星人'}))
    assert first is not second
    assert first.messages.dataset == second.messages.dataset
    broken = deepcopy(snapshot)
    broken['analysisId'] = 'wrong-dataset-fingerprint'
    broken['provenance']['inputFingerprint'] = 'sha256:incorrect'
    analysis_store.publish(app.state.paths.analyses, broken)
    result = client.get('/api/analysis/wrong-dataset-fingerprint/text-review/context', params={'word':'猫猫'}).json()
    assert not result['available'] and '引用不匹配' in result['reason']


def test_stream_reports_real_scan_counts_and_reuses_match_index_for_pagination(report, monkeypatch):
    import json
    import app.view.text_review_context as module
    client, app, snapshot = report
    base = '/api/analysis/' + snapshot['analysisId'] + '/text-review/context'
    events = [json.loads(line) for line in client.get(base, params={'word': '猫猫', 'stream': True, 'limit': 1}).text.splitlines()]
    assert events[0] == {'type': 'progress', 'stage': 'source'}
    assert events[-1]['type'] == 'result'
    scan = [row for row in events if row.get('stage') == 'scan']
    assert scan[0]['cached']  # Known candidates were indexed before report publication.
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
    deep = client.get(base,params={'word':'猫猫','offset':10001,'stream':True})
    assert deep.status_code == 200
    assert json.loads(deep.text.splitlines()[-1])['result']['examples'] == []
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
        context(snapshot, evidence, '不存在的临时查询', progress=progress, should_stop=lambda: stop[0])
    assert not evidence._searches
    assert context(snapshot, evidence, '猫猫')['matchedMessages'] > 0
    for index in range(20):
        context(snapshot, evidence, '不存在' + str(index), domain='meme')
    assert len(evidence._searches) == 12


def test_app_source_caches_are_isolated_and_scope_settings_are_keyed(report, tmp_path):
    from app.view.text_review_context import ReviewSourceCache
    _, app, snapshot = report
    other = create_app(str(tmp_path / 'other-app'))
    assert app.state.text_review_sources is not other.state.text_review_sources
    assert not other.state.text_review_sources.sources
    cache = ReviewSourceCache()
    args = app.state.paths.root / 'napcat', snapshot['provenance']['dataset']
    settings = settings_json(snapshot['provenance']['inputSettings'])
    initial = cache.get_corpus(*args, settings)
    assert cache.get_corpus(*args, settings) is initial
    changed = cache.get_corpus(*args, settings_json(dict(snapshot['provenance']['inputSettings'], excludedWords=['猫猫'])))
    assert initial is not changed
    other.state.analysis_supervisor.close()


def test_hidden_original_stream_never_loads_source(report, monkeypatch):
    import json
    client, app, snapshot = report
    hidden = deepcopy(snapshot)
    hidden['analysisId'] = 'stream-hidden'
    hidden['privacy']['hide'] = ['excerpts']
    analysis_store.publish(app.state.paths.analyses, hidden)
    def forbidden(*args, **kwargs):
        raise AssertionError('Hidden excerpts must not load original messages')
    monkeypatch.setattr(app.state.text_review_sources, 'get_corpus', forbidden)
    events = [json.loads(line) for line in client.get('/api/analysis/stream-hidden/text-review/context',
        params={'word': '猫猫', 'stream': True}).text.splitlines()]
    assert events[-1]['type'] == 'result' and not events[-1]['result']['available']
    assert not events[-1]['result']['examples']


def test_cancelled_corpus_scope_does_not_poison_next_request(report):
    from app.view.text_review_context import ReviewSourceCache, ContextCancelled
    _, app, snapshot = report
    cache = ReviewSourceCache()
    args = app.state.paths.root / 'napcat', snapshot['provenance']['dataset'], settings_json(snapshot['provenance']['inputSettings'])
    with pytest.raises(ContextCancelled):
        cache.get_corpus(*args, should_stop=lambda: True)
    assert not cache.sources
    next_source = cache.get_corpus(*args)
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


def numeric_context_fixture():
    from dataclasses import replace
    from types import SimpleNamespace
    from app.ingest.qce import ChatInfo, normalize_message
    from app.view.text_review_context import ReviewSource
    texts = ['456研讨会今天开始', '独立456然后456研讨会今天开始', '456', '1456', 'abc456',
             'https://example.com/456', '456研讨会今天开始', '456研讨会今天开始' + '文' * 301,
             '【456】研讨会，今天开始', '456读书会 456', '789研讨会今天开始',
             '456未接受表达', '456词语表达', '456研讨会今天开始', '456仅旧结果']
    messages = [normalize_message(msg(msg_id=str(i), seq=i, ts=1793080800000 + i * 1000,
        sender=user('10001', '成员'), elements=[text_element(text)]), i) for i, text in enumerate(texts)]
    messages[6] = replace(messages[6], image_count=1)
    evidence = ReviewSource(SimpleNamespace(messages=messages, chat_info=ChatInfo()), {})
    accepted = [{'text': '456研讨会今天开始', 'source': 'family', 'count': 4,
                 'variants': [{'text': '456研讨会今天开始'}, {'text': '789研讨会今天开始'}]},
                {'text': '456读书会', 'source': 'short', 'count': 1}]
    snapshot = {'analysisId': 'numeric-context', 'privacy': {'hide': []},
                'roster': [{'pid': '10001', 'name': '成员'}], 'params': {'meme.stats': {}},
                'measures': {'meme.stats': {'main': {'facts': {'allCandidates': accepted,
                    'suppressedCandidates': [{'text': '456未接受表达', 'source': 'A1', 'count': 1}]}}},
                    'word.cloud': {'main': {'rows': {'456词语表达': {'v': 1}}}}}}
    return snapshot, evidence


def test_numeric_context_preserves_complete_run_totals_but_samples_only_independent_positions():
    snapshot, evidence = numeric_context_fixture()
    found = context(snapshot, evidence, '456', domain='meme', limit=20)
    assert found['totalMatches'] == 14 and found['matchedMessages'] == 12
    assert found['embeddedMatches'] == found['embeddedMessages'] == 5
    assert found['independentMatches'] == found['independentMessages'] == 9
    assert found['exampleScope'] == 'independent-numeric'
    assert len(found['examples']) == 9 and not found['hasMore']
    assert {row['word']: (row['count'], row['embeddedMatches'], row['embeddedMessages'])
            for row in found['relatedExpressions']} == {
        '456研讨会今天开始': (4, 4, 4), '456读书会': (1, 1, 1)}
    examples = {row['id']: row for row in found['examples']}
    # The same message may have both kinds of occurrence; only the independent
    # original position is highlighted, never another number in that message.
    assert examples['message-1']['highlights'] == [{'start': 2, 'end': 5}]
    assert examples['message-9']['highlights'] == [{'start': 7, 'end': 10}]
    assert all(row['text'][span['start']:span['end']] == '456'
               for row in found['examples'] for span in row['highlights'])
    assert 'message-4' in examples  # NUMERIC_RE counts abc456 as numeric 456.
    assert 'message-3' not in examples  # Complete run 1456 never becomes 456.
    assert 'message-5' not in examples  # URL bodies are not lexical evidence.
    assert 'message-10' not in examples  # Family's 789 variant cannot expand numeric search.
    assert 'message-6' in examples and 'message-7' in examples  # Long eligibility stays exact.
    assert 'message-11' in examples and 'message-12' in examples  # Suppressed/word outputs cannot own it.
    # Word review remains the literal word-query route with no numeric owners.
    word = context(snapshot, evidence, '456', domain='word')
    assert 'embeddedMatches' not in word and word['examples']


def test_numeric_cache_includes_accepted_scope_and_does_not_rescan_on_pagination(monkeypatch):
    import app.view.text_review_context as module
    snapshot, evidence = numeric_context_fixture()
    first = context(snapshot, evidence, '456', domain='meme', limit=1)
    pattern = next(iter(evidence._numeric_patterns.values()))
    calls = []
    classify = pattern.classify
    def counted(message):
        calls.append(message)
        return classify(message)
    monkeypatch.setattr(pattern, 'classify', counted)
    second = context(snapshot, evidence, '456', domain='meme', limit=1, offset=1)
    assert len(evidence._numeric_patterns) == 1
    assert len(calls) == 1  # Selected example only; the corpus result is cached.
    assert first['examples'][0]['id'] != second['examples'][0]['id']
    assert first['embeddedMatches'] == second['embeddedMatches']
    context(snapshot, evidence, '789', domain='meme')
    assert all(item.coverage is pattern.coverage for item in evidence._numeric_patterns.values())
    changed = deepcopy(snapshot)
    changed['measures']['meme.stats']['main']['facts']['allCandidates'].append(
        {'text': '456仅旧结果', 'source': 'A1', 'count': 1})
    new = context(changed, evidence, '456', domain='meme', limit=20)
    assert new['totalMatches'] == first['totalMatches']
    assert new['embeddedMessages'] == first['embeddedMessages'] + 1
    assert new['independentMessages'] == first['independentMessages'] - 1
    assert len(evidence._numeric_patterns) == 3
    changed['params']['meme.stats']['memes.pure_text_only'] = False
    expanded = context(changed, evidence, '456', domain='meme')
    assert expanded['embeddedMessages'] == new['embeddedMessages'] + 1
    assert len(evidence._numeric_patterns) == 4


def test_all_embedded_numeric_query_keeps_totals_and_cancelled_scan_is_not_cached():
    from app.view.text_review_context import ContextCancelled
    snapshot, evidence = numeric_context_fixture()
    snapshot['measures']['meme.stats']['main']['facts']['allCandidates'] = [
        {'text': '789研讨会今天开始', 'source': 'A1', 'count': 1}]
    result = context(snapshot, evidence, '789', domain='meme')
    assert result['totalMatches'] == result['matchedMessages'] == result['embeddedMessages'] == 1
    assert result['independentMessages'] == 0 and not result['examples'] and not result['hasMore']
    assert result['relatedExpressions'][0]['word'] == '789研讨会今天开始'
    before = dict(evidence._searches)
    stopped = [False]
    def progress(event):
        if event['stage'] == 'scan':
            stopped[0] = True
    with pytest.raises(ContextCancelled):
        context(snapshot, evidence, '456', domain='meme', progress=progress, should_stop=lambda: stopped[0])
    assert dict(evidence._searches) == before


def test_numeric_privacy_redaction_never_creates_or_shifts_original_highlights():
    from dataclasses import replace
    snapshot, evidence = numeric_context_fixture()
    evidence.messages[-1] = replace(evidence.messages[-1], text='成员456仅旧结果')
    # A visible roster name can be longer than the identity being hidden.
    hidden = deepcopy(snapshot)
    hidden['privacy']['hide'] = ['nickname', 'uin', 'precise_time']
    result = context(hidden, evidence, '456', domain='meme', limit=20)
    assert result['matchedMessages'] == 12 and result['independentMessages'] == 9
    assert all('10001' not in row['text'] and len(row['time']) == 10 for row in result['examples'])
    assert all(row['text'][span['start']:span['end']] == '456'
               for row in result['examples'] for span in row['highlights'])
    replaced = next(row for row in result['examples'] if row['id'] == 'message-14')
    assert '成员' not in replaced['text']
    assert replaced['highlights'][0]['start'] == replaced['text'].index('456') > len('成员')


def test_validated_whole_bodies_share_expression_and_numeric_scope_without_expanding_core():
    snapshot, evidence = numeric_context_fixture()
    snapshot['params']['meme.stats'] = {'memes.pure_text_only': True, 'memes.doc_cap': 5}
    candidate = {'text': '研讨会', 'source': 'group', 'supportScope': 'validated_bodies', 'count': 5,
                 'variants': [{'text': '456研讨会今天开始', 'count': 4}, {'text': '789研讨会今天开始', 'count': 1}]}
    snapshot['measures']['meme.stats']['main']['facts']['allCandidates'] = [candidate]
    grouped = context(snapshot, evidence, '研讨会', domain='meme', limit=20)
    assert grouped['matchedMessages'] == grouped['totalMatches'] == 5
    assert grouped['matchScope']['wholeBody'] is True
    assert grouped['matchScope']['supportScope'] == 'validated_bodies'
    assert all(row['id'] not in {'message-1', 'message-7'} for row in grouped['examples'])
    member = context(snapshot, evidence, '789研讨会今天开始', domain='meme')
    assert member['matchedMessages'] == 1  # A member never expands to the whole group.
    numeric = context(snapshot, evidence, '456', domain='meme', limit=20)
    assert numeric['totalMatches'] == 14 and numeric['matchedMessages'] == 12
    assert numeric['embeddedMatches'] == numeric['embeddedMessages'] == 4
    assert numeric['independentMatches'] == 10 and numeric['independentMessages'] == 8
    assert numeric['relatedExpressions'] == [dict(word='研讨会', count=5, embeddedMatches=4, embeddedMessages=4)]
    ids = {row['id'] for row in numeric['examples']}
    assert 'message-6' not in ids  # Source-qualified image body is covered.
    assert 'message-1' in ids and 'message-7' in ids  # Arbitrary containing bodies are not.
    changed = deepcopy(snapshot)
    del changed['measures']['meme.stats']['main']['facts']['allCandidates'][0]['supportScope']
    assert context(changed, evidence, '456', domain='meme')['embeddedMatches'] == 0
    assert len(evidence._numeric_patterns) == 2  # supportScope participates in its signature.


def test_digit_only_family_cannot_expand_numeric_query_to_a_different_digit_run():
    snapshot, evidence = numeric_context_fixture()
    snapshot['measures']['meme.stats']['main']['facts']['allCandidates'] = [{
        'text': '456', 'source': 'family', 'count': 13, 'variants': [{'text': '456'}, {'text': '789'}]}]
    found = context(snapshot, evidence, '456', domain='meme', limit=20)
    assert found['matchedMessages'] == 12 and found['totalMatches'] == 14
    assert found['embeddedMatches'] == 0 and not found['relatedExpressions']


def test_numeric_run_removed_by_expression_cleaning_is_not_owned_by_its_surrounding_span():
    from dataclasses import replace
    snapshot, evidence = numeric_context_fixture()
    evidence.messages = [replace(evidence.messages[0], text='星河abc456abcdefghijkl研究今天开始')]
    snapshot['measures']['meme.stats']['main']['facts']['allCandidates'] = [{
        'text': '星河研究今天开始', 'source': 'shared', 'count': 1}]
    result = context(snapshot, evidence, '456', domain='meme')
    assert result['matchedMessages'] == result['independentMessages'] == 1
    assert result['embeddedMatches'] == 0 and not result['relatedExpressions']


def test_explicit_validated_variant_disambiguates_representative_body_and_group_cache():
    snapshot, evidence = numeric_context_fixture()
    representative = '456研讨会今天开始'
    snapshot['measures']['meme.stats']['main']['facts']['allCandidates'] = [{
        'text': representative, 'source': 'group', 'supportScope': 'validated_bodies', 'count': 5,
        'variants': [{'text': representative, 'count': 4}, {'text': '789研讨会今天开始', 'count': 1}]}]
    grouped = context(snapshot, evidence, representative, domain='meme')
    assert grouped['matchedMessages'] == 5 and grouped['totalMatches'] == 5
    assert 'exampleScope' not in grouped
    variant = context(snapshot, evidence, representative, domain='meme', variant_only=True)
    assert variant['matchedMessages'] == variant['totalMatches'] == 4
    assert variant['exampleScope'] == 'variant'
    assert context(snapshot, evidence, representative, domain='meme')['matchedMessages'] == 5
    assert len(evidence._searches) == 2  # Full group and exact body never share a search key.
    # The explicit flag cannot claim exact-variant semantics for ordinary
    # normalized expressions or numeric queries without this saved contract.
    old = deepcopy(snapshot)
    candidate = old['measures']['meme.stats']['main']['facts']['allCandidates'][0]
    candidate['source'] = 'family'
    del candidate['supportScope']
    assert 'exampleScope' not in context(old, evidence, representative, domain='meme', variant_only=True)
    assert context(snapshot, evidence, '456', domain='meme', variant_only=True)['exampleScope'] == 'independent-numeric'


def english_context_fixture(lines, settings=None):
    from types import SimpleNamespace
    from app.ingest.qce import ChatInfo, normalize_message
    from app.view.text_review_context import ReviewSource
    messages = [normalize_message(msg(msg_id=str(i), seq=i, ts=1793080800000 + i * 1000,
        sender=user('10001', '成员'), elements=[text_element(text)]), i) for i, text in enumerate(lines)]
    evidence = ReviewSource(SimpleNamespace(messages=messages, chat_info=ChatInfo()), settings or {})
    snapshot = {'analysisId': 'english-case-context', 'privacy': {'hide': []},
                'roster': [{'pid': '10001', 'name': '成员'}], 'params': {}, 'measures': {}}
    return snapshot, evidence


def test_word_context_matches_all_ascii_case_spellings_with_original_offsets_and_boundaries():
    lines = ['😀AI ai Ai aI，AI助手 ai助手', 'said AI2 _AI AI_ xAI AIx ai',
             'https://example.com/AI?ai=AI', 'ＡＩ ıi İi ai']
    snapshot, evidence = english_context_fixture(lines)
    found = context(snapshot, evidence, 'AI')
    assert found['matchedMessages'] == 3 and found['totalMatches'] == 8
    assert found['examples'][0]['text'] == lines[0]
    assert found['examples'][0]['highlights'][0] == {'start': 1, 'end': 3}
    assert [row['text'][hit['start']:hit['end']] for row in found['examples'] for hit in row['highlights']] == [
        'AI', 'ai', 'Ai', 'aI', 'AI', 'ai', 'ai', 'ai']
    assert all(row['analysisText'] == row['text'] for row in found['examples'])
    # Query casing shares the same canonical search key, but each response
    # retains its own requested spelling and immutable original quotations.
    again = context(snapshot, evidence, 'aI')
    assert again['word'] == 'aI' and again['examples'] == found['examples']
    assert len(evidence._searches) == 1
    meme = context(snapshot, evidence, 'ai', domain='meme')
    assert meme['totalMatches'] == 4 and len(evidence._searches) == 2
    mixed = context(snapshot, evidence, 'aI助手')
    assert mixed['totalMatches'] == 2


def test_word_context_merged_aliases_compare_canonical_targets_and_find_original_cases():
    snapshot, evidence = english_context_fixture(['ML ml Ml，AI ai', 'HTML UML ML2'],
                                                 {'mergedWords': {'ML': 'aI'}})
    found = context(snapshot, evidence, 'AI')
    assert found['matchedMessages'] == 1 and found['totalMatches'] == 5
    example = found['examples'][0]
    assert example['text'] == 'ML ml Ml，AI ai'
    assert [example['text'][hit['start']:hit['end']] for hit in example['highlights']] == ['ML', 'ml', 'Ml', 'AI', 'ai']
    assert context(snapshot, evidence, 'ai')['totalMatches'] == 5
    assert context(snapshot, evidence, 'AI', domain='meme')['totalMatches'] == 1


def test_ascii_casefold_does_not_add_unicode_case_or_compatibility_equivalences():
    from app.view.text_review_context import _terms_pattern, _hits
    text = 'I i ı İ K k K S s ſ Ｉ Ｋ Ｓ'
    for word, spellings in [('I', ['I', 'i']), ('K', ['K', 'k']), ('S', ['S', 's'])]:
        pattern = _terms_pattern(word, {}, ascii_casefold=True)
        assert [text[hit.start():hit.end()] for hit in _hits(text, pattern)] == spellings
