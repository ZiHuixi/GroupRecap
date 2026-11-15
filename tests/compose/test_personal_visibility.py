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
