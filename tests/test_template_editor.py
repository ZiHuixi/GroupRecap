from pathlib import Path
import json
import shutil
import pytest
from fastapi.testclient import TestClient

from app.compose.expand import expand
from app.compose.manifest import LayoutError, normalize_manifest
from app.deliver.html import read_manifest, template_dir
from app.server import create_app
from tests._helpers import confirm_text_review, publish_review_fixture, site_scripts
from tools import theme
from tools.theme import editor_probes


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('module_changes', [
    {'dataControls': ['caption']},
    {'dataControls': ['note', 'note']},
    {'dataControls': ['drop'], 'accepts': ['time.lunch::main']},
    {'dataControls': ['note'], 'inputs': {'extra': 'group.volume::main'}},
    {'dataControls': ['note'], 'scope': 'person'},
    {'options': {'show': {'type': 'bool', 'label': '显示', 'default': 'true'}}},
])
def test_manifest_rejects_invalid_editor_settings(module_changes):
    module = {'renderer': 'board', 'tier': 'full', 'accepts': ['msg.count::main'], **module_changes}
    with pytest.raises(LayoutError, match='board'):
        normalize_manifest({'id': 'fixture', 'version': '1.0.0', 'modules': {'board': module}})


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


@pytest.mark.parametrize('items,address', [
    ([{'id': 'same', 'module': 'recap-cover'}, {'id': 'same', 'module': 'recap-cover'}], 'same'),
    ([{'id': 'page', 'background': 'rows-half'}, {'id': 'page.0', 'module': 'recap-cover'}], 'page.0'),
    ([{'id': 'book', 'items': [{'id': 'leaf', 'module': 'recap-cover'}]},
      {'id': 'book/leaf', 'module': 'recap-cover'}], 'book/leaf'),
])
def test_expanded_plan_rejects_conflicting_addresses(items, address):
    manifest = read_manifest(template_dir('standard'))
    plan = {'theme': 'standard', 'mode': 'custom', 'items': items}
    with pytest.raises(LayoutError, match='标识重复') as error:
        expand(manifest, {}, plan)
    assert str(error.value).endswith(address)


def test_theme_cli_checks_the_draft_and_replaces_the_published_theme(tmp_path, monkeypatch):
    themes = tmp_path / 'templates'
    shutil.copytree(theme.THEMES / '_shared', themes / '_shared')
    monkeypatch.setattr(theme, 'THEMES', themes)
    monkeypatch.setattr(theme, 'WORKSHOP', themes / '_workshop')
    monkeypatch.setattr(theme, 'verify_for_publish', lambda *_: None)
    assert theme.main(['new', 'example', '--name', 'First']) == 0
    assert theme.main(['check', 'example', '--draft']) == 0
    assert theme.main(['publish', 'example']) == 0

    published = theme.folder_for('example')
    draft = theme.folder_for('example', draft=True)
    manifest = json.loads((draft / 'manifest.json').read_text(encoding='utf-8'))
    manifest['name'] = 'Second'
    (published / 'retired.txt').write_text('Retired', encoding='utf-8')
    theme.write_json(draft / 'manifest.json', manifest)
    assert theme.main(['check', 'example', '--draft']) == 0
    assert read_manifest(published)['name'] == 'First'
    with pytest.raises(ValueError, match='--force'):
        theme.main(['publish', 'example'])

    rename = Path.rename

    def fail_install(source, target):
        if target == published and source.name == published.name:
            raise OSError('test install failure')
        return rename(source, target)

    with monkeypatch.context() as failure:
        failure.setattr(Path, 'rename', fail_install)
        with pytest.raises(OSError, match='test install failure'):
            theme.main(['publish', 'example', '--force'])
        assert read_manifest(published)['name'] == 'First'
        assert (published / 'retired.txt').is_file()

    assert theme.main(['publish', 'example', '--force']) == 0
    assert read_manifest(published)['name'] == 'Second'
    assert not (published / 'retired.txt').exists()


def test_installed_second_theme_can_export_and_a_removed_theme_can_be_reselected(tmp_path, monkeypatch):
    themes = tmp_path / 'templates'
    shutil.copytree(theme.THEMES / '_shared', themes / '_shared')
    shutil.copytree(theme.THEMES / 'standard', themes / 'standard')
    monkeypatch.setattr(theme, 'THEMES', themes)
    monkeypatch.setattr(theme, 'WORKSHOP', themes / '_workshop')
    monkeypatch.setattr(theme, 'verify_for_publish', lambda *_: None)
    monkeypatch.setattr(theme.html, 'template_root', lambda: themes)
    assert theme.main(['new', 'second', '--name', 'Second theme']) == 0
    draft = theme.folder_for('second', draft=True)
    manifest = read_manifest(draft)
    manifest['assets'] = [{'path': 'sample.txt'}]
    (draft / 'sample.txt').write_text('first', encoding='utf-8')
    theme.write_json(draft / 'manifest.json', manifest)
    assert theme.main(['publish', 'second']) == 0
    app = create_app(str(tmp_path / 'data'))
    report = publish_review_fixture(app.state.paths, theme.load_analysis())
    analysis_id = report['analysisId']
    plan_url = f'/api/plans/{analysis_id}'
    template_url = f'{plan_url}/template'
    analysis_url = f'/api/analysis/{analysis_id}'
    with TestClient(app) as client:
        assert [row['id'] for row in client.get('/api/templates').json()['templates']] == ['standard', 'second']
        assert client.get(template_url).json() == {'analysisId': analysis_id, 'theme': None, 'templateAvailable': False}
        response = client.put(plan_url, json={'plan': {'theme': 'second'}})
        assert response.is_success, response.text
        saved = response.json()['plan']
        assert client.get(plan_url).json() == {'analysisId': analysis_id, 'plan': saved, 'templateAvailable': True}
        assert client.get(template_url).json() == {'analysisId': analysis_id, 'theme': 'second', 'templateAvailable': True}
        assert client.get(analysis_url + '/scene').json()['theme'] == 'second'
        assert client.post(analysis_url + '/scene', json={'scope': 'person'}).json()['scenes'][0]['id'] == 'my-story'
        assert client.post(analysis_url + '/html', json={'editor': True}).is_success
        confirm_text_review(client, analysis_id)
        exported = client.post(analysis_url + '/exports', json={})
        assert exported.is_success, exported.text
        assert exported.json()['template'] == 'second'
        assert 'Second theme' in site_scripts(exported.json()['path'])

        asset = '/api/templates/second/assets/sample.txt'
        first = client.get(asset)
        assert first.text == 'first' and first.headers['Cache-Control'] == 'no-cache'
        validator = {'If-None-Match': first.headers['ETag']}
        assert client.get(asset, headers=validator).status_code == 304
        (draft / 'sample.txt').write_text('second version', encoding='utf-8')
        assert theme.main(['publish', 'second', '--force']) == 0
        updated = client.get(asset, headers=validator)
        assert updated.text == 'second version' and updated.headers['ETag'] != validator['If-None-Match']

        unavailable = tmp_path / 'second-uninstalled'
        (themes / 'second').rename(unavailable)
        assert client.get(plan_url).json() == {'analysisId': analysis_id, 'plan': saved, 'templateAvailable': False}
        assert client.get(template_url).json() == {'analysisId': analysis_id, 'theme': 'second', 'templateAvailable': False}
        assert client.put(plan_url, json={'plan': saved}).status_code == 400
        assert client.get(plan_url).json()['plan'] == saved
        assert client.put(plan_url, json={'plan': {'theme': 'standard'}}).is_success
        assert client.get(plan_url).json()['templateAvailable'] is True
