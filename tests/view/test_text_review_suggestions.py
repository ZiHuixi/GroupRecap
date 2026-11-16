"""Review suggestions expose measured support without claiming calibrated accuracy."""
from copy import deepcopy
import math

from app.view.text_review import candidates
from app.measure.toolkit.wordpair import WordPairOptions, mine_word_pairs


def snapshot(words=None, pairs=None, settings=None):
    return {'measures': {
        'word.cloud': {'main': {'subject': 'group', 'rows': {
            word: {'v': count} for word, count in (words or {}).items()}}},
        'word.pairs': {'main': {'subject': 'group', 'rows': {
            str(index): {'v': count, 'x': extra} for index, (count, extra) in enumerate(pairs or [])}}},
    }, 'provenance': {'inputSettings': settings or {}}}


def test_pair_suggestion_preserves_real_denominators_and_heuristic_scores():
    data = snapshot(pairs=[(24, dict(a='终末', b='地上', ab='终末地上', pmi=6, score=5,
        h_left=1.2, h_right=1.8, left_positions=30, right_positions=48, func_risk=False))])
    before = deepcopy(data)
    row = candidates(data)[0]
    suggestion, = row['suggestions']
    assert (suggestion['action'], suggestion['parts'], suggestion['support'], suggestion['priority']) == (
        'join', ['终末', '地上'], 'heuristic', 'high')
    evidence = {entry['kind']: entry for entry in suggestion['evidence']}
    assert evidence['right_given_left']['value'] == 80
    assert evidence['left_given_right']['value'] == 50
    assert evidence['right_given_left']['numerator'] == 24
    assert evidence['right_given_left']['denominator'] == 30
    assert evidence['heuristic_score']['value'] == 5
    assert evidence['heuristic_score'].get('unit') != '%'
    assert any('不是成词准确率' in reason for reason in suggestion['reasons'])
    assert data == before


def test_pair_suggestion_does_not_invent_ratios_or_entropy_and_flags_small_samples():
    row = candidates(snapshot(pairs=[(2, dict(a='开', b='黑', ab='开黑', pmi=4, score=9))]))[0]
    suggestion, = row['suggestions']
    assert suggestion['priority'] == 'low' and row['warnings']
    assert {e['kind'] for e in suggestion['evidence']} == {'adjacent_count', 'pmi', 'heuristic_score'}
    assert any('未保存完整左右邻接熵' in reason for reason in suggestion['reasons'])
    malformed = candidates(snapshot(pairs=[(5, dict(a='不符', b='边界', ab='其他', left_positions=2))]))[0]
    assert not malformed['suggestions']


def test_function_word_risk_reduces_priority_even_with_strong_association():
    row = candidates(snapshot(pairs=[(100, dict(a='因为', b='所以', ab='因为所以', pmi=9, score=9,
        h_left=2, h_right=2, left_positions=100, right_positions=100, func_risk=True))]))[0]
    assert row['suggestions'][0]['priority'] == 'low'
    assert any('功能词' in reason for reason in row['suggestions'][0]['reasons'])


def test_split_uses_observed_parts_and_never_turns_cross_source_counts_into_a_ratio():
    data = snapshot(words={'住了摸鱼中': 6, '住了': 20, '摸鱼中': 10, '无边界证据': 7})
    rows = {row['word']: row for row in candidates(data)}
    suggestion, = rows['住了摸鱼中']['suggestions']
    assert suggestion['action'] == 'split' and suggestion['parts'] == ['住了', '摸鱼中']
    assert suggestion['priority'] == 'low'
    assert [entry['value'] for entry in suggestion['evidence']] == [20, 10]
    assert all(entry.get('unit') != '%' for entry in suggestion['evidence'])
    assert rows['无边界证据']['suggestions'] == []
    assert all(row['reasons'] and row['evidence'] for row in rows.values())
    data['provenance']['inputSettings'] = {'mergedWords': {'某写法': '住了摸鱼中'}}
    assert not next(row for row in candidates(data) if row['word'] == '住了摸鱼中')['suggestions']


def test_human_boundary_choices_are_not_suggested_again_or_reversed():
    data = snapshot(words={'住了摸鱼中': 6, '住了': 20, '摸鱼中': 10}, pairs=[
        (6, dict(a='住了', b='摸鱼中', ab='住了摸鱼中', pmi=4, score=5))])
    for settings in ({'joinedWords': ['住了摸鱼中']},
                     {'splitWords': {'住了摸鱼中': ['住了', '摸鱼中']}},
                     {'mergedWords': {'其他写法': '住了摸鱼中'}}):
        data['provenance']['inputSettings'] = settings
        row = next(row for row in candidates(data) if row['word'] == '住了摸鱼中')
        assert not row['suggestions']


def test_same_spelling_meme_never_inherits_word_boundary_suggestions():
    data = snapshot(words={'住了摸鱼中': 6, '住了': 20, '摸鱼中': 10}, pairs=[
        (24, dict(a='终末', b='地上', ab='终末地上', pmi=6, score=5))])
    data['measures']['meme.hot'] = {'main': {'subject': 'group', 'rows': {
        '住了摸鱼中': {'v': 60, 'x': {'verdict': '模板'}},
        '终末地上': {'v': 80, 'x': {'verdict': '梗'}},
    }}}
    rows = {(row['domain'], row['word']): row for row in candidates(data)}
    assert rows['word', '住了摸鱼中']['suggestions'][0]['action'] == 'split'
    assert rows['word', '终末地上']['suggestions'][0]['action'] == 'join'
    for word in ('住了摸鱼中', '终末地上'):
        assert rows['meme', word]['suggestions'] == []
        assert rows['meme', word]['classifications'] == []
        assert rows['meme', word]['evidence']
        assert all(entry['source'].startswith('meme.') for entry in rows['meme', word]['evidence'])


def test_meme_components_cannot_manufacture_split_evidence_for_a_word():
    data = snapshot(words={'住了摸鱼中': 6})
    data['measures']['meme.hot'] = {'main': {'subject': 'group', 'rows': {
        '住了': {'v': 20}, '摸鱼中': {'v': 10},
    }}}
    rows = candidates(data)
    assert not any(row['suggestions'] for row in rows)


def test_nonfinite_observations_do_not_reach_json_output():
    rows = candidates(snapshot(words={'有效': 2, '无穷': math.inf, '非法': math.nan, '布尔': True}))
    assert [row['word'] for row in rows] == ['有效']


def test_miner_retains_position_denominators_at_sentence_edges():
    # A at sentence end and B at sentence start do not have adjacent slots.
    texts = ['前景终末地上后景'] * 4 + ['终末其他'] * 2 + ['别的地上'] * 4 + ['终末', '地上']
    result = mine_word_pairs(texts, lambda text: [text[i:i+2] for i in range(0, len(text), 2)],
                            options=WordPairOptions(min_freq=1, min_pmi=-100, min_entropy=0))
    row = next(row for row in result.candidates + result.near_miss + result.grammar
               if row.a == '终末' and row.b == '地上')
    assert row.freq == 4 and row.left_positions == 6 and row.right_positions == 8
    assert row.as_dict()['left_positions'] == 6
