"""Statistical copy has complete axes, bounded identities, and no semantic leakage."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from app.compose.expand import expand
from app.deliver.ai import copy_tasks, generation_tasks, request_messages
from app.deliver.ai_facts import facts
from app.deliver.html import read_manifest


@pytest.fixture
def context():
    a = json.loads(Path('templates/_toolkit/dataset/analysis.json').read_text(encoding='utf8'))
    m = read_manifest(Path('templates/standard'))
    return a, m


def test_whole_day_and_week_are_aligned_even_with_small_rank_limits():
    bins = [0]*23+[81]
    r = facts({'bins': bins, 'hour': 23, 'value': 81, 'total': 81}, 'time.hour::personal', 3)
    assert r['statistics']['bins'] == bins
    assert r['statistics']['labels'][-1] == '23 点'
    assert not r['truncatedLists']
    assert r['observations'][0]['peaks'] == [{'index': 23, 'axis': '23 点', 'value': 81}]
    week = facts({'bins': [0]*6+[5], 'value': 5}, 'time.weekday::personal', 3)
    assert len(week['statistics']['bins']) == 7
    assert week['observations'][0]['peaks'][0]['axis'] == '星期日'


def test_long_series_sends_bounded_rows_but_keeps_later_peak():
    rows = [{'x': f'2026-01-{i+1:02d}', 'value': i} for i in range(31)]
    r = facts({'prim': 'series', 'points': rows}, 'life.curve::main', 12)
    assert len(r['statistics']['points']) == 12
    assert r['truncatedLists']['points'] == 31
    peak = next(o for o in r['observations'] if o['kind'] == 'series_peaks')
    assert peak['scope'] == '完整已发布序列'
    assert peak['peaks'][0]['axis'] == '2026-01-31'
    assert peak['peaks'][0]['value'] == 30
    bounds = next(o for o in r['observations'] if o['kind'] == 'series_bounds')
    assert bounds['count'] == 31 and bounds['firstAxis'] == '2026-01-01'
    assert bounds['lastAxis'] == '2026-01-31' and bounds['peakAtLastPosition']


def test_truncated_sample_end_and_peak_are_not_complete_series_end():
    rows = [{'x': f'2026-01-{i+1:02d}', 'value': 100 if i == 12 else 1} for i in range(31)]
    r = facts({'prim': 'series', 'points': rows}, 'life.curve::main', 12)
    bounds = [o for o in r['observations'] if o['kind'] == 'series_bounds']
    assert len(bounds) == 1 and bounds[0]['count'] == 31
    assert bounds[0]['lastAxis'] == '2026-01-31' and not bounds[0]['peakAtLastPosition']
    peak = next(o for o in r['observations'] if o['kind'] == 'series_peaks')
    assert peak['peaks'][0]['axis'] == '2026-01-13'


def test_relationships_keep_anonymous_correspondence_not_published_names():
    p = {'prim': 'pairs', 'pairs': [{'a': 'secret-id-a', 'b': 'secret-id-b', 'a_name': 'secret-name', 'value': 24},
                                  {'a': 'secret-id-a', 'b': 'secret-id-c', 'value': 10}]}
    r = facts(p, 'rel.closest::main', 12, {'secret-id-a': '成员01', 'secret-id-b': '成员02', 'secret-id-c': '成员03'})
    assert r['statistics']['pairs'][0] == {'a': '成员01', 'b': '成员02', 'value': 24, 'formattedValue': '24次'}
    assert r['statistics']['pairs'][1]['a'] == '成员01'
    assert r['observations'][0]['spread'] == 14
    assert 'secret' not in json.dumps(r)


def test_categorical_behavior_and_repeat_units_survive_without_quotes():
    r = facts({'type': 'ENTJ', 'edge': True, 'axes': {'EI': .4}, 'name': 'SECRET', 'n': 50}, 'play.mbti::main', 12)
    assert r['statistics']['type'] == 'ENTJ' and r['statistics']['axes']['EI'] == .4
    assert r['hasEvidence']
    repeat = facts({'segments': 3, 'followed': 17, 'examples': [{'text': 'SECRET', 'count': 100}]}, 'meme.repeat::personal', 12)
    assert repeat['statistics'] == {'segments': 3, 'followed': 17}
    assert '两种单位' in repeat['description']
    assert 'SECRET' not in json.dumps([r, repeat])


def test_word_counts_are_kept_but_words_and_selection_scores_are_not():
    r = facts({'value': 7.123, 'wordDetails': [{'word': 'SECRET_WORD', 'count': 9}]}, 'word.habit::main', 12)
    assert r['statistics'] == {'wordDetails': [{'count': 9}]}
    assert r['hasEvidence'] and 'SECRET' not in json.dumps(r)


@pytest.mark.parametrize('state', ['insufficient', 'not_applicable', 'no_result', 'not_computed'])
def test_invalid_state_never_becomes_evidence_or_a_comparison(state):
    r = facts({'state': state, 'value': 99, 'n': 5, 'minN': 20}, 'msg.count::main', 12)
    assert not r['hasEvidence'] and not r['observations']
    assert r['statistics']['state'] == state
    valid_zero = facts({'value': 0}, 'msg.count::main', 12)
    assert valid_zero['hasEvidence']


def test_group_volume_uses_published_labels_and_matching_units():
    r = facts({'prim': 'meta', 'checks': [{'label': '消息条数', 'value': 20}, {'label': '参与人数', 'value': 3},
                                       {'label': 'PRIVATE_DIAGNOSTIC', 'value': 100}]}, 'group.volume::main', 12)
    assert [x['formattedValue'] for x in r['statistics']['checks'] if x] == ['20条', '3人']
    assert 'PRIVATE' not in json.dumps(r)


def test_outline_and_cross_batch_context_only_use_server_owned_data(context):
    a, m = context
    tasks = copy_tasks(a, m, expand(m, a))
    first, second = tasks[:2]
    picked = generation_tasks(tasks, [second['id']], [first['id']])
    sent = json.loads(request_messages(picked)[1]['content'])
    assert sent['coveredTasks'] == [first['id']]
    assert len(sent['recapOutline']) == len(tasks)
    assert sent['writingStyle']['examples'] and sent['writingStyle']['avoid']
    assert all(p['name'] not in json.dumps(sent, ensure_ascii=False) and p['pid'] not in json.dumps(sent) for p in a['roster'])
    with pytest.raises(ValueError, match='已完成'):
        generation_tasks(tasks, [second['id']], ['arbitrary-client-text'])
    unavailable = deepcopy(first); unavailable['eligible'] = False
    with pytest.raises(ValueError, match='缺少'):
        generation_tasks([unavailable], [first['id']])


def test_voice_changes_invalidate_adopted_copy(context):
    from app.compose.copy import fingerprint
    a, m = context
    inst = expand(m, a)['scenes'][1]['modules'][0]
    slot = next(iter(inst['copy']['slots'].values()))
    before = fingerprint(a, inst, slot, style=m['aiStyle'])
    m['aiStyle']['tone'] = '换一种语气'
    assert fingerprint(a, inst, slot, style=m['aiStyle']) != before


def test_batch_personal_estimate_uses_same_visible_scenes_as_member_layout(context):
    a, m = context
    pid = a['roster'][0]['pid']
    # Keep a valid zero image count: it is factual, but its positive-only page is hidden.
    a = deepcopy(a)
    for ref in m['modules']['personal-recap.gallery']['inputs'].values():
        item, output = ref.split('::')
        cell = a.get('measures', {}).get(item, {}).get(output, {}).get('rows', {}).get(pid)
        if cell:
            cell['v'] = 0
            cell['x'] = {}
    shared = copy_tasks(a, m, expand(m, a, scope='person'), member=pid)
    direct = copy_tasks(a, m, expand(m, a, scope='person', member=pid), member=pid)
    assert [t['id'] for t in shared] == [t['id'] for t in direct]
