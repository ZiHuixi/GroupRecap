"""Overlapping token windows must prove the same occurrence in every message."""
from types import SimpleNamespace

import pytest

from app.measure.datasets.culture_review import apply_expression_rules, join_literal_windows
from app.measure.metric_culture import candidate_use


PHRASE = '今晚月亮负责照亮整座小镇'
WINDOWS = [(0, 5), (3, 9), (7, len(PHRASE))]


def fixture():
    rows = [('a', 0, 0, '今晚月亮，负责照亮整座小镇！', 0),
            ('b', 86400000, 0, '好呀' + PHRASE, 0)]
    positions = {}
    for left, right in WINDOWS:
        positions[PHRASE[left:right]] = {0: [(left, right)], 1: [(left + 2, right + 2)]}
    candidates = [dict(text=name, source='A2', count=2, occurrences=2) for name in positions]
    usage = {name: {'a': 1, 'b': 1} for name in positions}
    return candidates, usage, rows, SimpleNamespace(_candidate_evidence=positions)


def test_stitched_windows_share_counts_original_spans_and_edits():
    args = fixture()
    evidence = {}
    result, usage = join_literal_windows(*args, {}, evidence)
    only, = result
    assert (only['text'], only['count'], only['days'], only['senders']) == (PHRASE, 2, 2, 2)
    assert usage == {PHRASE: {'a': 1, 'b': 1}}
    assert evidence[PHRASE][0] == ((0, len(PHRASE) + 1, args[2][0][3][:-1]),)
    assert evidence[PHRASE][1] == ((2, len(PHRASE) + 2, PHRASE),)
    dataset = SimpleNamespace(mode='meme', candidates=result, rows=(), usage=usage,
                              suppressed=(), stats={})
    assert candidate_use(dataset)['best']['b'] == (PHRASE, 1)
    updated, counts, _, hits = apply_expression_rules(
        result, usage, [], args[2], args[3], None, {'mergedMemes': {PHRASE: '月光'}},
        admitted_evidence=evidence)
    assert updated[0]['count'] == 2 and counts['月光'] == usage[PHRASE]
    assert hits['月光'] == evidence[PHRASE]
    assert join_literal_windows(*args, {'excludedMemes': [PHRASE]}, {}) == ([], {})
    assert len(args[0]) == len(args[1]) == 3


@pytest.mark.parametrize('case', ['shift', 'extra', 'stale', 'sender', 'manual', 'limit', 'missing'])
def test_decline_unproven_or_protected_joins(case):
    candidates, usage, rows, mining = fixture()
    middle = candidates[1]['text']
    hits = mining._candidate_evidence[middle]
    settings = {}
    if case == 'shift':
        hits[1] = [(6, 12)]
    elif case == 'extra':
        hits[1].append((30, 36))
    elif case == 'stale':
        rows[1] = ('b', 0, 0, '别的消息', 0)
    elif case == 'sender':
        usage[middle] = {'a': 2}
    elif case == 'manual':
        settings = {'mergedMemes': {middle: '月光'}}
    elif case == 'limit':
        mining.family_options = SimpleNamespace(max_len=10)
    else:
        hits.pop(0)
    evidence = {}
    assert join_literal_windows(candidates, usage, rows, mining, settings, evidence) == (candidates, usage)
    assert not evidence
