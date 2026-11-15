"""No-key prompt export, portable images and externally generated draft import."""
import io
import json
import zipfile

import pytest

from tests.test_api import api as api
from tests.test_ai_batch import context as context
from tests.test_ai_jobs import options


def package(api, context, monkeypatch, count=3):
    snapshot, ctx = context
    monkeypatch.setattr('app.deliver.ai.compose_module_copies', lambda *a, **k: pytest.fail('Manual workflow must never call a model'))
    monkeypatch.setattr('app.deliver.ai_images.describe', lambda *a, **k: pytest.fail('Export must not request image recognition'))
    body = options(ctx, snapshot, count)
    body.update(include_group=True, batch_members=3)
    response = api.client.post('/api/ai/manual/packages', json=body)
    assert response.status_code == 200, response.text
    return response.json(), ctx


def exported_tasks(api, value):
    saved = api.client.app.state.db.get_ai_manual(value['id'])
    return [t for batch in saved['batches'] for t in batch]


def test_without_api_configuration_export_is_portable_and_restores(api, context, monkeypatch):
    value, ctx = package(api, context, monkeypatch)
    assert value['batchCount'] == 2 and value['slots'] > 30 and value['mode'] == 'batch'
    assert value['id'] in value['prompt'] and 'contentEvidence' in value['prompt']
    latest = api.client.get('/api/ai/manual/packages/latest', params={**{k: ctx[k] for k in ('report_id', 'template')}, 'mode': 'batch'}).json()['package']
    assert latest['id'] == value['id']
    second = api.client.get('/api/ai/manual/packages/'+value['id'], params={'batch': 1}).json()
    assert second['batchIndex'] == 1 and second['prompt'] != value['prompt']
    response = api.client.get('/api/ai/manual/packages/'+value['id']+'/download')
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        assert len(manifest['batches']) == 2 and 'prompts/0002.md' in archive.namelist()
        sent = ''.join(archive.read(name).decode('utf8') for name in archive.namelist())
        assert all(p['pid'] not in sent and p['name'] not in sent for p in context[0]['roster'])
        assert 'base_url' not in sent and 'api_key' not in sent
    assert api.client.get('/api/ai/usage').json()['totalRequests'] == 0


def test_import_web_fence_partial_invalid_and_unknown_without_overwriting(api, context, monkeypatch):
    value, ctx = package(api, context, monkeypatch)
    tasks = exported_tasks(api, value)
    rows = [{'id': tasks[0]['id'], 'text': '这聊天阵仗，键盘先申请工伤。'},
            {'id': tasks[1]['id'], 'text': '超'*100}, {'id': 'not-from-this-package', 'text': '不能按顺序猜'}]
    text = '生成结果如下：\n```json\n'+json.dumps({'packageId': value['id'], 'items': rows}, ensure_ascii=False)+'\n```\n请查收。'
    response = api.client.post('/api/ai/manual/import', json={**ctx, 'package_id': value['id'], 'content': text})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['imported'] == 1 and result['skipped'] == 2 and result['missing'] == len(tasks)-2
    assert result['copies'][0]['id'] == tasks[0]['id'] and result['copies'][0]['fingerprint'] == tasks[0]['fingerprint']
    assert all(r['id'] != tasks[1]['id'] for r in result['copies']) and result['notices']
    assert api.client.get('/api/plans/'+ctx['report_id']).json()['plan'] is None
    # Only normal adoption returns a plan; import itself never writes one.
    copies = [{k: r[k] for k in ('id', 'nodeId', 'slotId', 'member', 'fingerprint', 'text')} for r in result['copies']]
    adopted = api.client.post('/api/ai/apply-copies', json={**ctx, 'copies': copies})
    assert adopted.status_code == 200 and adopted.json()['applied'] == 1


def test_multiple_agent_result_files_keep_member_and_group_ownership(api, context, monkeypatch):
    value, ctx = package(api, context, monkeypatch)
    tasks = exported_tasks(api, value)
    contents = [json.dumps({'packageId': value['id'], 'items': [{'id': t['id'], 'text': '这聊天阵仗，键盘先申请工伤。'}]}) for t in tasks]
    response = api.client.post('/api/ai/manual/import', json={**ctx, 'package_id': value['id'], 'contents': contents})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['imported'] == len(tasks) and result['skipped'] == result['missing'] == 0
    by_id = {t['id']: t for t in tasks}
    assert len({r['member'] for r in result['copies']}) == 4
    assert all(r['member'] == by_id[r['id']]['member'] for r in result['copies'])


def test_duplicate_ids_and_stale_slots_are_not_imported(api, context, monkeypatch):
    value, ctx = package(api, context, monkeypatch)
    tasks = exported_tasks(api, value)
    rows = [{'id': tasks[0]['id'], 'text': '这聊天阵仗，键盘先申请工伤。'}]*2
    response = api.client.post('/api/ai/manual/import', json={**ctx, 'package_id': value['id'], 'content': json.dumps({'items': rows})})
    assert response.status_code == 200 and response.json()['imported'] == 0 and response.json()['skipped'] == 2
    changed = {**ctx, 'plan': {'theme': 'standard', 'overrides': {tasks[0]['nodeId']: {'options': {'title': '新的标题'}}}}}
    response = api.client.post('/api/ai/manual/import', json={**changed, 'package_id': value['id'], 'content': json.dumps({'items': rows[:1]})})
    assert response.status_code == 200 and response.json()['imported'] == 0 and response.json()['skipped'] == 1
    assert '变化' in response.json()['notices'][0]['message']


def test_package_mismatch_and_unstructured_text_give_readable_errors(api, context, monkeypatch):
    value, ctx = package(api, context, monkeypatch)
    for content in ('随便写了几句', json.dumps({'packageId': 'different-package', 'items': []}), json.dumps({'items': [{'id': 'wrong', 'text': '无法归属'}]})):
        response = api.client.post('/api/ai/manual/import', json={**ctx, 'package_id': value['id'], 'content': content})
        assert response.status_code == 400 and response.json()['message']


def test_single_screen_export_and_latest_do_not_mix_with_bulk(api, context, monkeypatch):
    bulk, ctx = package(api, context, monkeypatch)
    owner = context[0]['roster'][0]['pid']
    single_ctx = {**ctx, 'scope': 'person', 'member': owner, 'content_mode': True}
    task = api.client.post('/api/ai/slots', json=single_ctx).json()['tasks'][0]
    response = api.client.post('/api/ai/manual/packages', json={**single_ctx, 'tasks': [task['id']], 'base_url': 'invalid obsolete setting'})
    assert response.status_code == 200, response.text
    single = response.json()
    assert single['slots'] == 1 and single['member'] == owner and single['mode'] == 'single'
    latest = api.client.get('/api/ai/manual/packages/latest', params={**{k: single_ctx[k] for k in ('report_id', 'template', 'scope', 'member')}, 'mode': 'single'}).json()['package']
    assert latest['id'] == single['id'] and latest['id'] != bulk['id']


def test_zip_contains_only_local_referenced_thumbnails_and_maps_them_to_slots(api, context, monkeypatch):
    from PIL import Image
    from app.infra import asset_store
    from app.media import store
    from app.deliver.ai_manual import prompt
    value, ctx = package(api, context, monkeypatch)
    snapshot = context[0];paths = api.client.app.state.paths
    data = io.BytesIO();Image.new('RGB', (700, 400), 'blue').save(data, 'WEBP')
    upload_id = snapshot['provenance'].get('uploadId', snapshot['analysisId'])
    rid = asset_store.publish(paths.assets, upload_id, data.getvalue())
    stored = api.client.app.state.db.get_ai_manual(value['id'])
    stored['resources'] = [{'key': 'a'*32, 'resourceId': rid, 'inputId': upload_id, 'attachment': 'images/001.webp'}]
    stored['batches'][0][0]['_imageKeys'] = ['a'*32]
    from app.deliver.ai_manual import archive
    assert 'images/001.webp' in prompt(stored, 0)
    with zipfile.ZipFile(io.BytesIO(archive(stored, paths))) as exported:
        assert 'images/001.webp' in exported.namelist()
        with Image.open(io.BytesIO(exported.read('images/001.webp'))) as picture:
            assert max(picture.size) == 256
        assert rid not in exported.read('prompts/0001.md').decode('utf8')
