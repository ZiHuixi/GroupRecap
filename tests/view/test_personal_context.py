"""Personal stories use the same published relationship and cohort facts."""
from copy import deepcopy

from app.view.reader import reader
from tests.view.test_reader import sample


def test_neighbors_preserve_direction_and_filter_unpublished_self_and_empty_edges():
    analysis = {'roster': [{'pid': k, 'name': k.upper()} for k in ('a', 'b', 'c')],
                'results': {k: {'status': 'ok'} for k in ('rel.closest', 'social.reply', 'social.replySent', 'social.replyRecv')},
                'measures': {
                    'rel.closest': {'main': {'rows': {'ab': {'v': 9, 'x': {'a': 'a', 'b': 'b'}},
                                                      'ac': {'v': 4, 'x': {'a': 'a', 'b': 'c'}}}},
                                    'personal': {'rows': {'a': {'v': 9}, 'b': {'v': 9}, 'c': {'v': 4}}}},
                    'social.reply': {'main': {'edges': [
                        {'source': 'a', 'target': 'b', 'v': 7}, {'source': 'c', 'target': 'a', 'v': 3},
                        {'source': 'a', 'target': 'a', 'v': 5}, {'source': 'a', 'target': 'private', 'v': 20},
                        {'source': 'a', 'target': 'c', 'v': 0},
                        {'source': 'b', 'target': 'a', 'v': 5, 'state': 'insufficient'}]}},
                    'social.replySent': {'main': {'rows': {'a': {'v': 7}}}},
                    'social.replyRecv': {'main': {'rows': {'a': {'v': 3}}}}}}
    before = deepcopy(analysis)
    outputs = reader(analysis)['outputs']
    assert [r['pid'] for r in outputs['rel.closest::personal']['rows']['a']['partners']] == ['b', 'c']
    assert outputs['social.replySent::main']['rows']['a']['partners'] == [
        {'pid': 'b', 'name': 'B', 'value': 7, 'display': '7 次'}]
    assert outputs['social.replyRecv::main']['rows']['a']['partners'][0]['pid'] == 'c'
    assert analysis == before


def test_repeat_role_lists_are_bounded_independently_before_selecting_examples():
    events = {str(i): {'v': 30-i, 'x': {'label': 'follow-'+str(i), 'members': ['a', 'b'], 'initiator': 'b'}}
              for i in range(10)}
    events.update({
        'started': {'v': 4, 'x': {'label': 'started', 'members': ['a', 'b'], 'initiator': 'a'}},
        'same-text-other-role': {'v': 3, 'x': {'label': 'follow-0', 'members': ['a', 'b'], 'initiator': 'a'}},
        'unknown': {'v': 8, 'x': {'label': 'unknown', 'members': ['a', 'private'], 'initiator': 'private'}}})
    snapshot = {'roster': [{'pid': p, 'name': p} for p in ('a', 'b')],
                'results': {'meme.repeat': {'status': 'ok'}},
                'measures': {'meme.repeat': {'main': {'rows': events},
                             'personal': {'rows': {'a': {'v': 2, 'x': {'segments': 2, 'followed': 10}}}}}}}
    before = deepcopy(snapshot)
    row = reader(snapshot)['outputs']['meme.repeat::personal']['rows']['a']
    assert len(row['examples']) == len(row['followedExamples']) == 8
    assert [r['text'] for r in row['startedExamples']] == ['started', 'follow-0']
    assert all(r['initiator'] == 'a' for r in row['startedExamples'])
    assert all(r['initiator'] == 'b' and 'a' in r['members'] for r in row['followedExamples'])
    assert row == reader(snapshot, member='a')['outputs']['meme.repeat::personal']['rows']['a']
    assert (row['segments'], row['followed']) == (2, 10)
    assert snapshot == before


def test_lazy_reader_keeps_full_cohort_coordinates_and_bounded_identical_neighbors():
    analysis = sample()
    complete = reader(analysis)['outputs']
    context = complete['play.mbti::main']['context']
    assert len(context['behaviorMaps']) == 2
    published = {r['pid'] for r in analysis['roster']}
    assert all(p['key'] in published for p in context['people'])
    for member in analysis['roster'][:3]:
        partial = reader(analysis, member=member['pid'])['outputs']
        assert partial['play.mbti::main']['context'] == context
        for source, spec in partial.items():
            for pid, row in spec['rows'].items():
                assert row == complete[source]['rows'][pid]
                assert len(row.get('partners', [])) <= 12
                assert all(p['pid'] in published and p['pid'] != pid for p in row.get('partners', []))


def test_repeat_quotes_use_actual_membership_deduplicate_text_and_keep_whole_segment_count():
    analysis = {'roster': [{'pid': k, 'name': k} for k in ('a', 'b', 'c')],
                'results': {'meme.repeat': {'status': 'ok'}},
                'measures': {'meme.repeat': {
                    'personal': {'rows': {'a': {'v': 1}, 'b': {'v': 0}, 'c': {'v': 0}}},
                    'main': {'rows': {
                        'one': {'v': 7, 'x': {'label': '原文', 'members': ['a', 'b', 'private'], 'initiator': 'a'}},
                        'two': {'v': 4, 'x': {'label': '原文', 'members': ['a'], 'initiator': 'a'}},
                        'three': {'v': 9, 'x': {'label': '别人的', 'members': ['c'], 'initiator': 'c'}}}}}}}
    before = deepcopy(analysis)
    rows = reader(analysis)['outputs']['meme.repeat::personal']['rows']
    assert rows['a']['examples'] == [{'text': '原文', 'count': 7, 'members': ['a', 'b'], 'initiator': 'a'}]
    assert rows['b']['examples'] == rows['a']['examples']
    assert rows['c']['examples'][0]['text'] == '别人的'
    assert analysis == before
