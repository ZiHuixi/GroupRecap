from copy import deepcopy
import pytest

from app.compose.expand import expand
from app.compose.manifest import LayoutError, normalize_manifest
from app.compose.visibility import scene_ids
from tests.compose.test_personal_scenes import personal_manifest
from tests.compose.test_named_outputs import analysis


def test_personal_visibility_is_shared_and_does_not_drop_valid_zero_by_default():
    theme, snapshot = personal_manifest(), analysis()
    theme['modules']['story']['personalWhen'] = [{'input': 'count', 'field': 'value', 'test': 'positive'}]
    snapshot['measures']['msg.count']['main']['rows']['b'] = {'v': 0}
    before = deepcopy(snapshot)
    base = expand(theme, snapshot, scope='person')
    assert len(base['scenes']) == 2
    assert expand(theme, snapshot, scope='person', member='b')['scenes'] == []
    theme['modules']['story']['personalWhen'][0]['test'] = 'valid'
    assert len(expand(theme, snapshot, scope='person', member='b')['scenes']) == 2
    snapshot['measures']['msg.count']['main']['rows']['b'] = {'state': 'insufficient', 'n': 1, 'minN': 2}
    assert not expand(theme, snapshot, scope='person', member='b')['scenes']
    snapshot['measures']['msg.count']['main']['rows']['b'] = {'v': 0}
    assert snapshot == before


def test_invalid_visibility_is_rejected_before_template_runs():
    theme = personal_manifest()
    for check in [{'input': 'unknown', 'field': 'value', 'test': 'positive'},
                  {'input': 'count', 'field': '__invalid.path', 'test': 'positive'},
                  {'input': 'count', 'field': 'typo', 'test': 'positive'},
                  {'input': 'count', 'field': 'value', 'test': 'execute'}]:
        theme['modules']['story']['personalWhen'] = [check]
        with pytest.raises(LayoutError, match='personalWhen'):
            normalize_manifest(theme)


def test_rich_and_empty_readers_share_scene_identity_and_order():
    layout = {'scenes': [{'id': 'first', 'modules': [{'module': 'x', 'inputs': {'n': {'personalSource': 'msg.count::main'}}, 'personalWhen': [{'input': 'n', 'field': 'value', 'test': 'positive'}]}]}, {'id': 'last', 'modules': [{'module': 'y'}]}]}
    reading = {'outputs': {'msg.count::main': {'rows': {'a': {'value': 5}, 'b': {'value': 0}}}}}
    assert scene_ids(layout, reading, 'a') == ['first', 'last']
    assert scene_ids(layout, reading, 'b') == ['last']


def test_emoji_personal_pages_require_the_members_own_evidence_and_allow_manual_empty():
    from app.deliver.html import read_manifest, template_dir

    theme = read_manifest(template_dir('emoji-pop'))
    snapshot = analysis()
    base = expand(theme, snapshot, scope='person')
    empty = ['my-identity', 'my-extras', 'my-closing']
    assert scene_ids(base, {}, 'a') == empty
    reading = {'outputs': {
        'rec.topText::personal': {'rows': {'a': {'value': 1, 'text': '一起去踏青'}}},
        'meme.repeat::personal': {'rows': {'a': {'followed': 1, 'examples': []}}},
        'rel.closest::personal': {'rows': {'b': {'partners': [{'pid': 'a', 'value': 1}]}}},
        'pack.count::main': {'rows': {'a': {'state': 'insufficient', 'value': 1}, 'b': {'value': 0}}},
    }}
    assert scene_ids(base, reading, 'a') == ['my-identity', 'my-expressions', 'my-repetition', *empty[1:]]
    assert scene_ids(base, reading, 'b') == ['my-identity', 'my-connections', *empty[1:]]
    plan = {'theme': 'emoji-pop', 'personal': {'theme': 'emoji-pop', 'mode': 'custom', 'items': [
        {'id': 'keep', 'module': 'my-gallery', 'options': {'showEmpty': True}},
        {'id': 'auto', 'module': 'my-gallery'}]}}
    assert scene_ids(expand(theme, snapshot, plan, scope='person'), reading, 'b') == ['keep']
    assert [s['id'] for s in expand(theme, snapshot, plan, scope='person', member='b')['scenes']] == ['keep']


def test_standard_expression_move_keeps_saved_override_and_custom_order():
    from app.compose.expand import plan_entries
    from app.deliver.html import read_manifest, template_dir
    from app.compose.normalize import normalize_plan

    theme = read_manifest(template_dir('standard'))
    plan = normalize_plan(None, 'standard')
    entries, _ = plan_entries(theme, plan, 'group')
    people = [e['id'] for e in entries if e['id'].startswith('recap-people/')]
    assert people[0] == 'recap-people/memes'
    from tools.theme import load_analysis
    plan['overrides'] = {'recap-people/memes': {'options': {'title': '本群暗号'}}}
    layout = expand(theme, load_analysis(), plan)
    scene = next(scene for scene in layout['scenes'] if scene['id'] == people[0])
    assert scene['modules'][0]['options']['title'] == '本群暗号'
    plan.update(mode='custom', items=[{'module': 'recap-habits', 'id': 'habits'},
                                      {'module': 'recap-memes', 'id': 'memes'}])
    entries, _ = plan_entries(theme, plan, 'group')
    assert [entry['id'] for entry in entries] == ['habits', 'memes']
