from pathlib import Path
import json
import pytest

from app.compose.expand import expand
from app.compose.manifest import LayoutError, normalize_manifest
from app.deliver.html import read_manifest, template_dir
from tools.theme import editor_probes


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('module_changes', [
    {'dataControls': ['caption']},
    {'dataControls': ['note', 'note']},
    {'dataControls': ['drop'], 'accepts': ['group.volume::main']},
    {'dataControls': ['note'], 'inputs': {'extra': 'group.volume::main'}},
    {'dataControls': ['note'], 'scope': 'person'},
    {'options': {'show': {'type': 'bool', 'label': '显示', 'default': 'true'}}},
])
def test_manifest_rejects_invalid_editor_settings(module_changes):
    module = {'renderer': 'board', 'tier': 'full', 'accepts': ['msg.count::main'], **module_changes}
    with pytest.raises(LayoutError, match='board'):
        normalize_manifest({'id': 'fixture', 'modules': {'board': module}})


def test_editor_baseline_and_probe_use_the_slot_address():
    snapshot = json.loads((ROOT / 'templates/_toolkit/dataset/analysis.json').read_text(encoding='utf-8'))
    manifest = read_manifest(template_dir('standard'))
    plan = {'theme': 'standard', 'mode': 'custom', 'items': [
        {'id': 'page', 'background': 'rows-half', 'modules': [
            {'module': 'msg-count-half', 'source': 'msg.count::main',
             'options': {'title': '版面标题'}, 'data': {'limit': 8}},
            {'module': 'group-volume-half', 'source': 'group.volume::main'}]},
    ], 'overrides': {'page.0': {'options': {'title': ''}, 'data': {'limit': 4}}}}
    layout = expand(manifest, snapshot, plan)
    instance = layout['scenes'][0]['modules'][0]
    assert instance['optionDefaults']['title'] == '版面标题'
    assert instance['options']['title'] == ''
    assert instance['dataDefaults']['limit'] == 8
    assert instance['ops']['limit'] == 4
    edited, probes = editor_probes(manifest, layout, plan, 'group')
    title = next(probe for probe in probes if probe['key'] == 'title' and probe['slot'] == 0)
    assert edited['overrides']['page.0']['options']['title'] == title['marker']
    assert plan['overrides']['page.0']['options']['title'] == ''
