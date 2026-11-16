"""The local evaluation CLI must work for sparse data and report real reuse."""
import json

from tests._helpers import msg, text_element, user, write_export
from tools.evaluate_text_mining import compare_measures, evaluate, review_diagnostics, review_selection


def test_sparse_bundle_profile_observes_meme_only_reuse_without_word_mining(tmp_path):
    messages = [msg(msg_id=str(i), seq=i + 1, ts=1793080800000 + i * 3600000,
                    sender=user(str(10001 + i % 3), 'Synthetic member'),
                    elements=[text_element('synthetic topic')]) for i in range(6)]
    original = write_export(tmp_path, messages)
    header = json.loads(original.read_text(encoding='utf8'))
    bundle = tmp_path / 'bundle'
    bundle.mkdir()
    chunk = bundle / 'messages.jsonl'
    chunk.write_text('\n'.join(json.dumps(message) for message in header.pop('messages')), encoding='utf8')
    header['chunked'] = {'format': 'jsonl', 'chunks': [
        {'relativePath': chunk.name, 'count': len(messages), 'bytes': chunk.stat().st_size}]}
    (bundle / 'manifest.json').write_text(json.dumps(header), encoding='utf8')
    # Production imports must ignore unrelated files, even when not valid JSON.
    (bundle / 'log.json').write_text('not a conversation', encoding='utf8')
    result = evaluate(bundle, domain='meme')
    assert result['messages'] == 6
    assert result['duplicateMessageIds'] == 0
    assert result['domain'] == 'meme'
    assert all(item.startswith('meme.') for item in result['measures'])
    assert not {'known_words', 'tokens', 'word_freq', 'word_pairs'} & result['sourceCalls'].keys()
    assert result['sourceCalls']['baseline_tokens'] == 1
    assert result['sourceCacheHits'] > 0
    assert result['sourceCacheMisses'] == sum(result['sourceCalls'].values())
    assert result['analysisSeconds'] > 0
    assert result['peakRssBytes'] is None or result['peakRssBytes'] > 0
    assert result['environment']['appSourceFingerprint'].startswith('sha256:')
    json.dumps(result)


def test_comparison_handles_empty_added_and_removed_item_outputs():
    def snapshot(rows):
        return {'measures': {key: {'main': {'rows': {word: {'v': 1} for word in words}}}
                             for key, words in rows.items()}}
    result = compare_measures(snapshot({'empty': [], 'changed': ['a', 'b'], 'gone': ['z']}),
                              snapshot({'empty': [], 'changed': ['b', 'c'], 'new': ['x']}))
    assert result['empty']['unchanged']
    assert result['empty']['jaccard'] == 1
    assert result['changed']['jaccard'] == 1 / 3
    assert result['changed']['added'] == ['c']
    assert result['changed']['removed'] == ['a']
    assert result['gone']['afterRows'] == 0
    assert result['new']['beforeRows'] == 0


def test_review_diagnostics_distinguish_discovery_and_review_family_counts():
    result = review_diagnostics({
        'word.cloud': {'main': {'facts': {'discoverySummary': {'discovered': 3, 'applied': 2, 'unapplied': 1},
                                        'discoveryEvidence': [{}, {}, {}]}}},
        'meme.stats': {'main': {'facts': {'allCandidates': [{'verdict': '待审核'}, {'verdict': '待审核'}],
                                        'suppressedCandidates': [{}], 'families': [{}]}}}})
    assert result['discoverySummary']['unapplied'] == 1
    assert result['discoveryEvidenceRows'] == 3
    assert result['memeReviewCandidates'] == 2
    assert result['memeFamilies'] == 1
    assert result['memeSuppressedCandidates'] == 1
    assert result['memeVerdictCounts'] == {'待审核': 2}


def test_review_selection_separates_reuse_bursts_words_and_variant_families():
    measures = {
        'word.cloud': {'main': {'facts': {'discoveryEvidence': [
            {'text': '测试新词', 'freq': 12, 'documentFreq': 8, 'appliedCount': 0,
             'minPMI': 5.0, 'leftEntropy': 1.2, 'rightEntropy': 1.5}]}}},
        'meme.stats': {'main': {'facts': {
            'allCandidates': [
                {'text': '跨日复用表达', 'count': 14, 'senders': 7, 'days': 5,
                 'reuse_episodes': 4, 'burst_share': .25, 'verdict': '通用短语'},
                {'text': '突然刷屏表达', 'count': 10, 'senders': 5, 'days': 1,
                 'reuse_episodes': 1, 'burst_share': .8, 'verdict': '接龙'},
                {'text': '突然刷屏表情', 'count': 9, 'senders': 5, 'days': 1,
                 'reuse_episodes': 1, 'burst_share': .8, 'verdict': '接龙'},
                {'text': '跨日但单次爆发', 'count': 12, 'senders': 7, 'days': 5,
                 'reuse_episodes': 4, 'burst_share': .8, 'verdict': '通用短语'},
                {'text': '短', 'count': 99, 'senders': 20, 'days': 20,
                 'reuse_episodes': 20, 'burst_share': .1},
            ],
            'families': [{'template': '固定前缀【槽位】固定后缀', 'members': [
                {'text': '固定前缀甲固定后缀', 'count': 3},
                {'text': '固定前缀乙固定后缀', 'count': 4}], 'count': 7,
                'senders': 5, 'days': 3, 'bursts': 2,
                'evidence': {'variantCount': 2, 'judgment': 'reused'}},
                {'template': '固定前缀【槽位】后缀', 'members': [
                    {'text': '固定前缀甲固定后缀', 'count': 3}], 'count': 3,
                 'senders': 3, 'days': 2, 'bursts': 2,
                 'evidence': {'variantCount': 1, 'judgment': 'limited'}}],
        }}}}
    result = review_selection(measures, limit=8)
    assert [row['text'] for row in result['wordDiscoveries']] == ['测试新词']
    assert result['wordDiscoveries'][0]['messageSupport'] == 8
    assert [row['text'] for row in result['reusedExpressions']] == ['跨日复用表达']
    assert [row['text'] for row in result['burstMoments']] == ['跨日但单次爆发', '突然刷屏表达']
    assert '突然刷屏表情' not in [row['text'] for row in result['burstMoments']]
    assert '跨日但单次爆发' not in [row['text'] for row in result['reusedExpressions']]
    assert len(result['expressionFamilies']) == 1
    assert result['expressionFamilies'][0]['members'][1]['text'] == '固定前缀乙固定后缀'
    assert '待审核' in result['expressionFamilies'][0]['selectionReasons'][1]
    selected = [row['text'] for lane in ('reusedExpressions', 'burstMoments')
                for row in result[lane]]
    assert '短' not in selected
