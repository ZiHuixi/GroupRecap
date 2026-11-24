from copy import deepcopy

import pytest

from app.compose.expand import expand
from app.compose.manifest import LayoutError, normalize_manifest
from app.compose.normalize import normalize_plan
from tests.compose.test_named_outputs import analysis, manifest


def personal_manifest():
    theme = manifest()
    theme['modules']['story'] = {'scope': 'person', 'tier': 'full', 'renderer': 'story',
        'inputs': {'count': 'msg.count::main'},
        'options': {'title': {'type': 'text', 'label': 'Title', 'default': 'Your story'}}}
    theme['modules']['card'] = {'scope': 'person', 'tier': 'half', 'renderer': 'card', 'accepts': ['msg.count::main']}
    theme['slotModules'] = {'pair': {'tier': 'half', 'slots': ['a', 'b']}}
    theme['personalPlan'] = [{'id': 'first', 'module': 'story'}, {'id': 'last', 'module': 'story'}]
    return theme


def test_personal_plan_is_independent_and_uses_the_same_scene_compiler():
    data, theme = analysis(), personal_manifest()
    original = deepcopy(data)
    plan = {'theme': 'test', 'overrides': {'first/volume': {'hidden': True}}, 'personal': {
        'theme': 'test', 'overrides': {'first': {'options': {'title': 'Edited'}}, 'last': {'hidden': True}}}}
    assert len(expand(theme, data, plan)['scenes']) == 3
    layout = expand(theme, data, plan, scope='person', member='b')
    assert len(layout['scenes']) == 1 and not layout['issues']
    instance = layout['scenes'][0]['modules'][0]
    assert instance['options']['title'] == 'Edited'
    assert instance['inputs']['count'] == {'personalSource': 'msg.count::main', 'prim': 'rank'}
    assert layout['member'] == 'b' and data == original
    assert normalize_plan(plan, 'test')['personal']['overrides'] == plan['personal']['overrides']


def test_personal_slots_states_and_empty_custom_layout_are_preserved():
    theme = personal_manifest()
    plan = {'theme': 'test', 'personal': {'theme': 'test', 'mode': 'custom', 'items': [
        {'id': 'two', 'background': 'pair', 'modules': [{'module': 'card', 'source': 'msg.count::main'}, {}]}]}}
    layout = expand(theme, {'roster': [], 'results': {}, 'measures': {}}, plan, scope='person')
    assert not layout['issues'] and len(layout['scenes'][0]['modules']) == 2
    assert layout['scenes'][0]['modules'][0]['payload']['personalSource'] == 'msg.count::main'
    plan['personal']['items'] = []
    assert expand(theme, analysis(), plan, scope='person')['scenes'] == []


def test_context_is_not_saved_and_cross_scope_modules_are_rejected():
    with pytest.raises(LayoutError):
        normalize_plan({'theme': 'test', 'member': 'a'}, 'test')
    with pytest.raises(LayoutError):
        expand(personal_manifest(), analysis(), scope='person', member='missing')
    with pytest.raises(LayoutError):
        normalize_plan({'theme': 'test', 'personal': {'theme': 'test', 'personal': {}}}, 'test')
    layout = expand(personal_manifest(), analysis(), {'theme': 'test', 'mode': 'custom', 'items': [{'module': 'story'}]})
    assert not layout['scenes'] and layout['issues']
    bad = personal_manifest()
    bad['modules']['story']['inputs'] = {'invalid': 'meme.hot::main'}
    with pytest.raises(LayoutError):
        normalize_manifest(bad)
