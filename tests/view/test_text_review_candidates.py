"""Review candidates represent vocabulary, not metadata and duplicate observations."""
from copy import deepcopy

from app.view.text_review import REVIEW_WORKFLOW, candidates, family_groups, review_token
from app.declare.analysis import fingerprint


def measure(rows=None, facts=None, subject='group'):
    return {'rows': rows or {}, 'facts': facts or {}, 'subject': subject}


def test_catalog_orders_all_sources_before_paging_and_keeps_distinct_counts(tmp_path):
    import sqlite3
    from types import SimpleNamespace
    from app.corpus.report_evidence import projection, publish_projection

    path = tmp_path / 'catalog.sqlite3'
    store = SimpleNamespace(connect=lambda: sqlite3.connect(path))
    # More than one frontend batch outranks the final tokens by pair counts alone.
    pairs = {f'组合{i}': {'v': 900+i, 'x': {'ab': f'组合{i}'}} for i in range(207)}
    words = {key: {'v': 1} for key in pairs}
    words.update({'周末': {'v': 83}, '羽毛球': {'v': 52}})
    snapshot = {'analysisId': 'full', 'provenance': {}, 'measures': {
        'word.pairs': {'main': measure(pairs)},
        'word.cloud': {'main': measure(words), 'dedup': measure({'周末': {'v': 20}, '羽毛球': {'v': 30}})},
        'word.abbrev': {'main': measure({'NBA': {'v': 400}})},
        'word.kaomoji': {'main': measure({'^_^': {'v': 2}})},
    }}
    publish_projection(store, snapshot, deepcopy(snapshot))

    def read(**params):
        return projection(path, 'full', domain='word', admitted=True, **params)

    assert read(limit=1)['candidates'][0]['word'] == '组合206'
    first = read(order='cloud')
    assert first['total'] == 211 and first['hasMore']
    assert 'word.kaomoji::main' in first['availableSources']
    assert [item['word'] for item in first['candidates'][:2]] == ['周末', '羽毛球']
    last = read(order='cloud', offset=200)
    assert not last['hasMore']
    assert len({item['word'] for item in first['candidates']+last['candidates']}) == 211
    assert read(order='count', limit=1)['candidates'][0]['word'] == 'NBA'
    selected = read(order='count', source='word.cloud::dedup', limit=1)
    assert selected['total'] == 2 and selected['candidates'][0]['word'] == '羽毛球'
    assert selected['candidates'][0]['wordFrequency'] == 52
    assert read(order='count', source='word.kaomoji::main', query='^')['total'] == 1
    assert read(order='count', source='word.cloud::%')['total'] == 0


def test_family_members_are_reviewable_without_counting_template_as_a_real_phrase():
    snapshot = {'measures': {'meme.stats': {'main': measure(facts={'families': [{
        'id': 'family-one', 'candidateText': '今天的快乐由狗狗提供', 'template': '今天的快乐由【槽位】提供', 'count': 7,
        'members': [{'text': '今天的快乐由猫猫提供', 'count': 3},
                    {'text': '今天的快乐由狗狗提供', 'count': 4}],
    }]})}}}
    before = deepcopy(snapshot)
    row, = candidates(snapshot)
    assert row['word'] == '今天的快乐由狗狗提供' and row['count'] == 7
    assert row['domain'] == 'meme' and not row['classifications']
    assert row['expressionFamilies'][0]['scope'] == 'group'
    assert sorted(member['count'] for member in row['variants']) == [3, 4]
    assert snapshot == before


def test_family_without_a_candidate_keeps_independent_member_sources():
    snapshot = {'measures': {'meme.stats': {'main': measure(facts={'families': [{
        'id': 'relation', 'template': '一起去【槽位】', 'count': 7,
        'members': [{'text': '一起去看海', 'count': 3}, {'text': '一起去看山', 'count': 4}],
    }]})}, 'meme.hot': {'main': measure({'一起去看海': {'v': 20}})}}}
    rows = {row['word']: row for row in candidates(snapshot)}
    assert set(rows) == {'一起去看海', '一起去看山'}
    assert rows['一起去看海']['counts']['meme.hot::main'] == 20
    assert rows['一起去看山']['count'] == 4
    assert all(row['expressionFamilies'][0]['count'] == 7 for row in rows.values())
    assert all('exclusionTargets' not in row for row in rows.values())


def test_family_groups_are_bounded_and_strip_private_evidence():
    snapshot = {'measures': {'meme.stats': {'main': measure(facts={'families': [{
        'id': 'family-one', 'template': '今天的快乐由【槽位】提供', 'count': 7,
        'senders': 5, 'days': 3, 'bursts': 2, 'reviewStatus': 'needs_review',
        'evidence': {'judgment': 'reused'},
        '_memberEvidence': {'猫猫': [{'ts': 123456789, 'sender': 'private-id'}]},
        'members': [{'text': '今天的快乐由猫猫提供', 'count': 3},
                    {'text': '今天的快乐由狗狗提供', 'count': 4}],
    }]})}}}
    groups = family_groups(snapshot)
    assert len(groups) == 1
    assert groups[0]['members'][0] == {'text': '今天的快乐由猫猫提供', 'count': 3}
    assert '_memberEvidence' not in groups[0]
    assert 'private-id' not in repr(groups)


def test_word_discovery_evidence_does_not_replace_observed_word_frequency():
    snapshot = {'measures': {'word.cloud': {'main': measure({'星际鲸落': {'v': 12}}, {
        'discoveryEvidence': [{'text': '星际鲸落', 'freq': 40, 'documentFreq': 18,
                               'minPMI': 4.0, 'leftEntropy': 1.2, 'rightEntropy': 1.5,
                               'appliedCount': 12}],
    })}}}
    row = candidates(snapshot)[0]
    assert row['count'] == row['wordFrequency'] == 12
    assert any(entry['kind'] == 'documentFreq' and entry['value'] == 18 for entry in row['evidence'])


def test_review_lists_applied_words_below_the_cloud_cutoff():
    snapshot = {'measures': {'word.cloud': {'main': measure({}, {
        'discoveryEvidence': [
            {'text': '霜谷新城', 'displayText': '霜谷新城', 'appliedCount': 12, 'finalFrequency': 12},
            {'text': '霜谷新', 'appliedCount': 0, 'freq': 20},
        ],
    })}}}
    row, = candidates(snapshot)
    assert row['word'] == '霜谷新城'
    assert row['wordFrequency'] == 12


def test_reconciled_child_family_is_evidence_on_its_owner_not_a_second_review_card():
    family = {'id': 'child', 'groupId': 'expression:研习社', 'candidateText': '研习社',
              'template': '已完成【槽位】研习社', 'count': 3,
              'members': [{'text': '已完成742研习社', 'count': 2},
                          {'text': '已完成963研习社', 'count': 1}]}
    owner = {'text': '研习社', 'count': 8, 'source': 'group', 'supportScope': 'validated_bodies',
             'variants': family['members']}
    snapshot = {'measures': {'meme.stats': {'main': measure(
        facts={'allCandidates': [owner], 'families': [family]})}}}
    assert family_groups(snapshot) == []
    rows = candidates(snapshot)
    assert len(rows) == 1 and rows[0]['word'] == '研习社'
    assert rows[0]['counts']['meme.stats::main::allCandidates'] == 8
    assert rows[0]['expressionFamilies'][0]['scope'] == 'subset'
    assert rows[0]['expressionFamilies'][0]['count'] == 3
    assert any(item['kind'] == 'family_support' and item['value'] == 3
               and item['label'] == '组内子句式命中消息数' for item in rows[0]['evidence'])
    snapshot['measures']['meme.stats']['main']['facts']['allCandidates'] = []
    assert len(family_groups(snapshot)) == 1  # Broken links cannot hide evidence.


def test_review_uses_actual_pools_and_pair_text_with_independent_counts():
    snapshot = {'measures': {
        'word.cloud': {'main': measure({'热词': {'v': 12}}), 'dedup': measure({'热词': {'v': 7}})},
        'meme.hot': {'main': measure({'热词': {'v': 8, 'x': {'text': '热词', 'verdict': '通用短语'}}}),
                     'personal': measure({'10001': {'v': 5}}, subject='person')},
        'meme.stats': {'main': measure({'documents': {'v': 500}}, {
            'allCandidates': [{'text': '热词', 'count': 8}, {'text': '短梗', 'count': 9}],
            'suppressedCandidates': [{'text': '子串候选', 'count': 3}]})},
        'word.pairs': {'main': measure({'opaque-sha256-id': {'v': 6, 'x': {'a': '猫', 'b': '咪', 'ab': '猫咪'}}})},
        'word.abbrev': {'main': measure({'ABC': {'v': 4}})},
        'word.kaomoji': {'main': measure({'(☆)': {'v': 2}})},
        'meme.shortStats': {'main': measure({'vocabulary': {'v': 1000}})},
    }}
    rows = {(row['domain'], row['word']): row for row in candidates(snapshot)}
    assert set(rows) == {('word', '热词'), ('meme', '热词'), ('meme', '短梗'), ('meme', '子串候选'),
                         ('word', '猫咪'), ('word', 'ABC'), ('word', '(☆)')}
    word, meme = rows['word', '热词'], rows['meme', '热词']
    assert word['count'] == 12 and meme['count'] == 8
    assert word['wordFrequency'] == 12
    assert word['deduplicatedWordFrequency'] == 7
    assert word['classifications'] == [] and meme['classifications'] == []
    assert word['counts']['word.cloud::dedup'] == 7
    assert set(word['counts']) == {'word.cloud::main', 'word.cloud::dedup'}
    assert all(source.startswith('meme.') for source in meme['counts'])
    assert rows['word', '猫咪']['count'] == 6
    assert rows['word', '猫咪']['wordFrequency'] is None
    assert len(word['sources']) == len(set(word['sources']))


def test_review_ignores_invalid_or_empty_words_and_non_counts():
    snapshot = {'measures': {'word.cloud': {'main': measure({
        '.': {'v': 1}, '': {'v': 1}, 'x': {'v': 'invalid'}, 'zero': {'v': 0},
        'ok': {'v': 2}, 'a'*121: {'v': 1}, 'negative': {'v': -1},
    })}}}
    assert [row['word'] for row in candidates(snapshot)] == ['ok']


def test_final_word_frequency_does_not_take_maximum_or_subtract_meme_hits():
    snapshot = {'measures': {
        'word.cloud': {'main': measure({'笑': {'v': 18}, '死': {'v': 54}, '笑死': {'v': 98}})},
        'meme.hot': {'main': measure({'笑': {'v': 116}, '死': {'v': 152}, '笑死': {'v': 98}})},
    }}
    rows = {(row['domain'], row['word']): row for row in candidates(snapshot)}
    assert [rows['word', word]['wordFrequency'] for word in ('笑', '死', '笑死')] == [18, 54, 98]
    assert rows['meme', '笑']['counts']['meme.hot::main'] == 116
    assert rows['meme', '死']['counts']['meme.hot::main'] == 152
    assert rows['word', '笑']['count'] == 18
    assert rows['meme', '笑']['wordFrequency'] is None


def test_legacy_classification_is_not_presented_as_a_content_type():
    snapshot = {'measures': {
        'word.cloud': {'main': measure({'同名': {'v': 2}})},
        'meme.stats': {'main': measure(facts={'allCandidates': [
            {'text': '同名', 'count': 8, 'verdict': '模板', 'senders': 3,
             'days': 4, 'reuse_episodes': 5, 'top_share': .5}]})},
    }}
    rows = {(row['domain'], row['word']): row for row in candidates(snapshot)}
    assert rows['meme', '同名']['classifications'] == []
    evidence = {entry['kind']: entry['value'] for entry in rows['meme', '同名']['evidence']}
    assert (evidence['senders'], evidence['days'], evidence['reuse_episodes'], evidence['top_share']) == (3, 4, 5, 50)
    assert rows['word', '同名']['classifications'] == []
    assert all(entry['source'].startswith('meme.') for entry in rows['meme', '同名']['evidence'])


def test_review_candidate_keeps_mining_aggregated_variant_evidence():
    snapshot = {'measures': {'meme.hot': {'main': measure({
        '笑死': {'v': 12, 'x': {'text': '笑死', 'count': 12, 'source': 'short',
                               'variants': [{'text': '笑死', 'count': 7},
                                            {'text': '笑死了', 'count': 6}]}}})}}}
    row = candidates(snapshot)[0]
    assert row['word'] == '笑死'
    assert row['count'] == 12
    assert row['variants'] == [{'text': '笑死', 'count': 7}, {'text': '笑死了', 'count': 6}]


def test_review_token_invalidates_confirmation_from_combined_workflow():
    snapshot = dict(analysisId='report', results={}, measures={}, group={}, provenance={'inputSettings': {}})
    old = fingerprint({'workflow': 'context-and-segmentation-review', 'analysis': 'report',
                       'results': {}, 'measures': {}, 'group': {}, 'settings': {}})
    assert review_token(snapshot) != old
    assert REVIEW_WORKFLOW == 'separate-word-and-meme-review-v2'


def test_recap_stopword_evidence_uses_existing_resources_without_filtering_candidates():
    snapshot = {'measures': {'meme.hot': {'main': measure({
        '主要': {'v': 20}, '事情': {'v': 15}, '事情研究所': {'v': 5},
    })}, 'word.cloud': {'main': measure({'主要': {'v': 30}})}}}
    rows = {(row['domain'], row['word']): row for row in candidates(snapshot)}
    assert len(rows) == 4
    assert all(any(item['kind'] == 'review_stopword' for item in rows['meme', word]['evidence'])
               for word in ('主要', '事情'))
    assert not any(item['kind'] == 'review_stopword' for item in rows['meme', '事情研究所']['evidence'])
    assert not any(item['kind'] == 'review_stopword' for item in rows['word', '主要']['evidence'])
    assert rows['meme', '主要']['counts'] == {'meme.hot::main': 20}


def test_long_expression_is_reviewable_without_relaxing_word_length_limit():
    long_text = '长' * 152
    snapshot = {'measures': {'meme.hot': {'main': measure({long_text: {'v': 7}})},
                            'word.cloud': {'main': measure({long_text: {'v': 20}})}}}
    rows = candidates(snapshot)
    assert len(rows) == 1
    assert rows[0]['domain'] == 'meme' and rows[0]['word'] == long_text


def test_casefolded_cloud_owns_word_display_without_adding_other_source_counts():
    # Source order must not let the abbreviation's spelling create a second row.
    snapshot = {'measures': {
        'word.abbrev': {'main': measure({'AI': {'v': 60}})},
        'word.cloud': {'main': measure({'ai': {'v': 129}})},
        'meme.hot': {'main': measure({'AI': {'v': 8}, 'ai': {'v': 9}})},
    }}
    before = deepcopy(snapshot)
    rows = candidates(snapshot)
    word, = [row for row in rows if row['domain'] == 'word']
    assert word['word'] == 'ai'
    assert word['wordFrequency'] == word['count'] == 129
    assert word['counts'] == {'word.abbrev::main': 60, 'word.cloud::main': 129}
    assert {entry['source']: entry['value'] for entry in word['evidence']
            if entry['kind'] == 'frequency'} == word['counts']
    assert {(row['word'], row['count']) for row in rows if row['domain'] == 'meme'} == {('AI', 8), ('ai', 9)}
    assert snapshot == before


def test_legacy_case_variants_sum_within_source_but_same_spelling_observations_are_max():
    snapshot = {'measures': {'word.cloud': {
        'main': measure({'ai': {'v': 69}, 'AI': {'v': 60},
                         'duplicate-observation': {'v': 50, 'x': {'word': 'ai'}}}),
        'dedup': measure({'AI': {'v': 30}, 'ai': {'v': 40}}),
    }, 'word.abbrev': {'main': measure({'AI': {'v': 60}})}}}
    row, = candidates(snapshot)
    assert row['word'] == 'ai'
    assert row['wordFrequency'] == row['count'] == 129
    assert row['deduplicatedWordFrequency'] == 70
    assert row['counts'] == {'word.cloud::main': 129, 'word.cloud::dedup': 70, 'word.abbrev::main': 60}
    assert len([entry for entry in row['evidence'] if entry['kind'] == 'frequency']) == 3


def test_cloud_common_spelling_and_explicit_merge_target_determine_case_display():
    snapshot = {'measures': {'word.cloud': {'main': measure({'AI': {'v': 70}, 'ai': {'v': 60}})},
                            'word.abbrev': {'main': measure({'Ai': {'v': 200}})}}}
    row, = candidates(snapshot)
    assert row['word'] == 'AI' and row['wordFrequency'] == 130 and row['count'] == 200
    snapshot['provenance'] = {'inputSettings': {'mergedWords': {'别名': 'aI'}}}
    row, = candidates(snapshot)
    assert row['word'] == 'aI' and row['wordFrequency'] == 130


def test_only_ascii_case_is_folded_and_discovery_keeps_its_observed_text():
    snapshot = {'measures': {'word.cloud': {'main': measure(
        {'ai游戏': {'v': 10}, 'Ä': {'v': 4}, 'ä': {'v': 5}},
        {'discoveryEvidence': [{'text': 'AI游戏', 'documentFreq': 8, 'appliedCount': 6}]})}}}
    rows = {row['word']: row for row in candidates(snapshot)}
    assert set(rows) == {'ai游戏', 'Ä', 'ä'}
    evidence, = [entry for entry in rows['ai游戏']['evidence'] if entry['kind'] == 'documentFreq']
    assert evidence['value'] == 8 and evidence['observedText'] == 'AI游戏'
    assert rows['ai游戏']['wordFrequency'] == 10


def test_pair_suggestion_retains_actual_parts_when_cloud_uses_another_case():
    snapshot = {'measures': {
        'word.cloud': {'main': measure({'steam游戏': {'v': 30}})},
        'word.pairs': {'main': measure({'pair': {'v': 12,
            'x': {'a': 'STEAM', 'b': '游戏', 'ab': 'STEAM游戏', 'left_positions': 15}}})},
    }}
    row, = candidates(snapshot)
    suggestion, = row['suggestions']
    assert row['word'] == 'steam游戏'
    assert suggestion['word'] == 'STEAM游戏'
    assert suggestion['parts'] == ['STEAM', '游戏']
    assert ''.join(suggestion['parts']) == suggestion['word']
    ratio, = [entry for entry in suggestion['evidence'] if entry['kind'] == 'right_given_left']
    assert (ratio['numerator'], ratio['denominator']) == (12, 15)
    for settings in ({'joinedWords': ['Steam游戏']},
                     {'splitWords': {'Steam游戏': ['Steam', '游戏']}},
                     {'mergedWords': {'另一个词': 'Steam游戏'}}):
        snapshot['provenance'] = {'inputSettings': settings}
        assert not candidates(snapshot)[0]['suggestions']


def test_casefolded_split_matches_observed_components_and_preserves_exact_rule_spelling():
    snapshot = {'measures': {'word.cloud': {'main': measure(
        {'ai游戏': {'v': 6}, 'AI': {'v': 20}, '游戏': {'v': 10}})}}}
    row = next(row for row in candidates(snapshot) if row['word'] == 'ai游戏')
    suggestion, = row['suggestions']
    assert suggestion['word'] == 'ai游戏' and suggestion['parts'] == ['ai', '游戏']
    assert ''.join(suggestion['parts']) == suggestion['word']
    assert [entry['value'] for entry in suggestion['evidence']] == [20, 10]
    assert suggestion['evidence'][0]['observedText'] == 'AI'
    for settings in ({'joinedWords': ['AI游戏']},
                     {'splitWords': {'AI游戏': ['AI', '游戏']}}):
        snapshot['provenance'] = {'inputSettings': settings}
        assert not next(row for row in candidates(snapshot) if row['word'] == 'ai游戏')['suggestions']


def test_obsolete_review_projection_requires_reanalysis(tmp_path):
    import json
    import sqlite3
    from types import SimpleNamespace

    from app.corpus.report_evidence import projection, publish_projection

    word = '荒野大镖客'
    sentence = '朋友说荒野大镖客玩了几十个小时才发现一个之前没见过的支线任务'
    samples = [{'text': word, 'count': 2}, {'text': sentence, 'count': 1}]
    group = {'text': word, 'source': 'shared', 'count': 3, 'variants': samples}
    short = {'text': '大的要来了', 'source': 'short', 'count': 5,
             'variants': [{'text': '大的要来了', 'count': 3}, {'text': '大的要来了啊', 'count': 2}]}
    original = {'analysisId': 'old-report', 'provenance': {}, 'measures': {'meme.stats': {
        'main': measure(facts={'allCandidates': [group, short]})}}}
    rows = {row['word']: row for row in candidates(original)}
    assert rows[word]['variants'] == []
    assert rows[short['text']]['variants'] == short['variants']

    path = tmp_path / 'evidence.sqlite3'
    store = SimpleNamespace(connect=lambda: sqlite3.connect(path))
    published = deepcopy(original)
    publish_projection(store, original, published)
    # Simulate an existing installation's catalog, which had no source metadata.
    with store.connect() as db:
        db.execute("UPDATE review_meta SET families='[]'")
        db.execute('UPDATE review_catalog SET summary=? WHERE word=?', (json.dumps(
            dict(rows[word], variants=samples)), word))
    import pytest
    with pytest.raises(ValueError, match='请重新分析'):
        projection(path, 'old-report', query=word)
