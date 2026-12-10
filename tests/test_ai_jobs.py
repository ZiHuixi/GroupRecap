"""Content boundaries, genuine multi-owner requests and durable queue behavior."""
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.test_api import api as api
from tests.test_ai_batch import context as context
from app.deliver.ai import request_messages
from app.deliver.ai_content import cleaner, evidence
from app.deliver.ai_jobs import Jobs
from app.infra import asset_store
from app.media import store


def options(ctx, snapshot, count=6):
    return {**ctx, 'members': [r['pid'] for r in sorted(snapshot['roster'], key=lambda r: -r.get('messages', 0))[:count]],
            'include_group': False, 'only_missing': True, 'content_mode': True, 'analyze_images': False,
            'batch_members': 2, 'concurrency': 2, 'image_limit': 20, 'model': 'mock', 'base_url': ''}


def until(client, job_id, status='completed'):
    deadline = time.monotonic()+12
    while time.monotonic() < deadline:
        result = client.get('/api/ai/jobs/'+job_id).json()
        if result['status'] == status:
            return result
        time.sleep(.03)
    pytest.fail('Job did not reach '+status+': '+str(result))


def fake(tasks, **kwargs):
    return {t['id']: '这聊天阵仗，键盘先申请工伤。' for t in tasks}


def test_content_is_explicit_bounded_and_scrubbed():
    clean = cleaner([{'pid': '12345678', 'name': '小明同学'}])
    payload = {'wordDetails': [{'word': '小明同学', 'count': 5}, {'word': '开摆', 'count': 4}], 'password': 'DO_NOT_SEND'}
    result, images = evidence(payload, 'word.habit::main', clean)
    assert result['words'][1]['word'] == '开摆' and result['words'][0]['word'] == '[成员]'
    assert 'DO_NOT_SEND' not in json.dumps(result) and not images
    result, _ = evidence({'startedExamples': [{'text': '小明同学 @某人 https://example.com 12345678 '+('长'*150), 'count': 4}]}, 'meme.repeat::personal', clean)
    text = result['startedExamples'][0]['text']
    assert len(text) == 120 and all(v not in text for v in ('小明同学', '12345678', 'example.com', '@某人'))
    result, _ = evidence({'words': [{'word': '开摆', 'value': 5, 'sample': '今天开摆'}]*20}, 'word.cloud::main', clean)
    assert len(result['words']) == 8


def test_preview_and_estimate_use_same_multi_owner_packing_without_calling_model(api, context, monkeypatch):
    snapshot, ctx = context
    monkeypatch.setattr('app.deliver.ai.compose_module_copies', lambda *a, **k: pytest.fail('Preview is local'))
    body = options(ctx, snapshot)
    preview = api.client.post('/api/ai/batch-preview', json=body)
    assert preview.status_code == 200, preview.text
    result = preview.json()
    estimate = api.client.post('/api/ai/estimate', json=body).json()
    assert result['batchCount'] == estimate['requests'] == 3
    user = json.loads(result['messages'][1]['content'])
    assert len(user['subjects']) == 2 and len(user['slots']) > 8
    assert len({r['subject'] for r in user['slots']}) == 2
    sent = json.dumps(result['messages'], ensure_ascii=False)
    assert all(row['pid'] not in sent and row['name'] not in sent for row in snapshot['roster'])
    assert any('contentEvidence' in row for row in user['slots'])
    body['content_mode'] = False
    user = json.loads(api.client.post('/api/ai/batch-preview', json=body).json()['messages'][1]['content'])
    assert all('contentEvidence' not in row for row in user['slots'])
    assert api.client.get('/api/ai/usage').json()['totalRequests'] == 0


def test_profile_bound_resume_rejects_other_credentials_and_endpoints(api, context, monkeypatch):
    snapshot, ctx = context
    client = api.client
    headers = {'X-API-Key': 'MOCK'}
    connection = {'profile_id': 'primary', 'base_url': 'https://provider.example/v1', 'model': 'mock'}

    def fail(tasks, **kwargs):
        raise ValueError('模拟失败')

    monkeypatch.setattr('app.deliver.ai.compose_module_copies', fail)
    response = client.post('/api/ai/jobs', json={**options(ctx, snapshot, 1), **connection}, headers=headers)
    assert response.status_code == 200, response.text
    job_id = response.json()['id']
    paused = until(client, job_id, 'paused')
    assert paused['config']['profile_id'] == 'primary'
    assert 'MOCK' not in json.dumps(paused)

    resume_url = '/api/ai/jobs/' + job_id + '/resume'
    for wrong in ({}, {**connection, 'profile_id': 'secondary'},
                  {**connection, 'base_url': 'https://other.example/v1'}, {**connection, 'model': 'other'}):
        rejected = client.post(resume_url, json=wrong, headers=headers)
        assert rejected.status_code == 400
        assert '模型配置' in rejected.json()['detail']
    assert client.get('/api/ai/jobs/' + job_id).json()['status'] == 'paused'

    monkeypatch.setattr('app.deliver.ai.compose_module_copies', fake)
    assert client.post(resume_url, json={**connection, 'base_url': connection['base_url'] + '/'}, headers=headers).status_code == 200
    until(client, job_id)


def test_concurrent_whole_member_batches_pause_resume_and_checkpoint(api, context, monkeypatch):
    snapshot, ctx = context
    started, release = threading.Event(), threading.Event()
    lock = threading.Lock()
    calls, active = [], [0, 0]
    def blocked(tasks, **kwargs):
        with lock:
            calls.append([t['id'] for t in tasks]);active[0] += 1;active[1] = max(active)
            if active[0] == 2:
                started.set()
        assert release.wait(20)
        with lock:
            active[0] -= 1
        return fake(tasks)
    monkeypatch.setattr('app.deliver.ai.compose_module_copies', blocked)
    body = options(ctx, snapshot)
    result = api.client.post('/api/ai/jobs', json=body, headers={'X-API-Key': 'NEVER_STORE_THIS_KEY'})
    assert result.status_code == 200, result.text
    job_id = result.json()['id']
    try:
        assert started.wait(20), calls
        assert api.client.post('/api/ai/jobs/'+job_id+'/pause').status_code == 200
    finally:
        release.set()
    paused = until(api.client, job_id, 'paused')
    assert len(calls) == 2 and active[1] == 2
    assert paused['completedRequests'] == 2 and len(paused['copies']) > 16
    after = api.client.get('/api/ai/jobs/'+job_id, params={'after': paused['revision']}).json()
    assert after['copies'] == []
    persisted = json.dumps(api.client.app.state.db.get_ai_job(job_id)) + json.dumps(api.client.app.state.db.ai_units(job_id))
    assert 'NEVER_STORE_THIS_KEY' not in persisted
    assert api.client.post('/api/ai/jobs/'+job_id+'/resume', headers={'X-API-Key': 'MOCK'}).status_code == 200
    done = until(api.client, job_id)
    assert done['completedRequests'] == done['totalRequests'] == 3
    ids = [i for batch in calls for i in batch]
    assert len(ids) == len(set(ids)) == len(done['copies'])
    assert len({r['member'] for r in done['copies']}) == 6
    assert api.client.get('/api/ai/jobs/latest', params={'report_id': ctx['report_id'], 'template': ctx['template']}).json()['job']['id'] == job_id
    rows = [{k: r[k] for k in ('id', 'nodeId', 'slotId', 'member', 'fingerprint', 'text')} for r in done['copies']]
    adopted = api.client.post('/api/ai/apply-copies', json={**ctx, 'copies': rows})
    assert adopted.status_code == 200 and adopted.json()['applied'] == len(rows)


def test_failure_pauses_and_only_failed_units_are_retried(api, context, monkeypatch):
    snapshot, ctx = context
    calls = []
    def failure(tasks, **kwargs):
        calls.append([t['id'] for t in tasks])
        if len(calls) == 2:
            raise ValueError('模拟 HTTP 429：限流')
        return fake(tasks)
    monkeypatch.setattr('app.deliver.ai.compose_module_copies', failure)
    body = options(ctx, snapshot)
    body['concurrency'] = 1
    created = api.client.post('/api/ai/jobs', json=body, headers={'X-API-Key': 'MOCK'}).json()
    paused = until(api.client, created['id'], 'paused')
    assert paused['completedRequests'] == 1 and paused['failedRequests'] == 1 and '429' in paused['error']
    assert api.client.post('/api/ai/jobs/'+created['id']+'/resume', headers={'X-API-Key': 'MOCK'}).status_code == 200
    done = until(api.client, created['id'])
    assert len(calls) == 4 and calls[0] != calls[2] and calls[1] == calls[2]
    assert done['completedRequests'] == 3


def test_restart_marks_inflight_uncertain_and_never_automatically_retries(api, context):
    _, ctx = context
    db, paths = api.client.app.state.db, api.client.app.state.paths
    db.save_ai_job({'id': 'interrupted', 'report_id': ctx['report_id'], 'template': 'standard', 'status': 'running'})
    db.save_ai_unit('interrupted', {'id': 0, 'kind': 'copy', 'status': 'running', 'tasks': []})
    restarted = Jobs(db, paths)
    assert db.get_ai_job('interrupted')['status'] == 'paused'
    assert db.ai_units('interrupted')[0]['status'] == 'uncertain'
    assert not restarted.active
    with pytest.raises(ValueError, match='API Key'):
        restarted.resume('interrupted', '')
    restarted.close()


def test_image_description_uses_thumbnail_caches_and_records_usage(api, context, monkeypatch):
    import base64
    from PIL import Image
    import io
    from app.deliver import ai_images
    snapshot, ctx = context
    paths, db = api.client.app.state.paths, api.client.app.state.db
    buf = io.BytesIO();Image.new('RGB', (640, 480), 'red').save(buf, 'WEBP')
    upload_id = snapshot['provenance'].get('uploadId', snapshot['analysisId'])
    resource_id = asset_store.publish(paths.assets, upload_id, buf.getvalue())
    key = 'a'*32
    store.save(paths, snapshot['analysisId'], {'options': None, 'assets': {key: {'status': 'ready', 'resourceId': resource_id}}})
    tasks = [[{'_imageKeys': [key], 'contentEvidence': []}]*3]
    config = {**ctx, 'model': 'vision-mock', 'image_limit': 20}
    with monkeypatch.context() as legacy:
        legacy.setattr(ai_images, 'VERSION', ai_images.LEGACY_VERSION)
        old_resources, _ = ai_images.plan(paths, snapshot, tasks, config, db)
    old_resource = old_resources[0]
    old_resource.pop('version')
    old_caption = {'description': '旧版的画面描述', 'version': ai_images.LEGACY_VERSION}
    db.save_ai_image(old_resource['cacheId'], old_caption)
    resources, summary = ai_images.plan(paths, snapshot, tasks, config, db)
    assert summary['new'] == 1 and len(resources) == 1
    calls = []
    def create(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"description":"加菲猫捂脸，配字累了，适合吐槽太累。"}'))], usage=SimpleNamespace(prompt_tokens=250, completion_tokens=30))
    monkeypatch.setattr('openai.OpenAI', lambda **kwargs: SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
    ai_images.describe(paths, db, resources[0], config, 'NOT_STORED', snapshot['roster'])
    ai_images.describe(paths, db, resources[0], config, 'NOT_STORED', snapshot['roster'])
    assert ai_images.describe(paths, db, old_resource, config, 'NOT_STORED', snapshot['roster']) == old_caption
    assert len(calls) == 1 and calls[0]['messages'][1]['content'][0]['image_url']['detail'] == 'low'
    uploaded = calls[0]['messages'][1]['content'][0]['image_url']['url'].split(',', 1)[1]
    assert base64.b64decode(uploaded) == ai_images.thumbnail(paths, resources[0])
    assert '虚构角色' in calls[0]['messages'][0]['content'] and '常见用法' in calls[0]['messages'][0]['content']
    _, summary = ai_images.plan(paths, snapshot, tasks, config, db)
    assert summary['cached'] == 1 and summary['new'] == 0
    ai_images.hydrate(tasks[0], resources, db)
    assert '加菲猫' in tasks[0][0]['contentEvidence'][0]['images'][0]['description']
    usage = api.client.get('/api/ai/usage').json()
    assert usage['totalRequests'] == 1 and usage['records'][0]['scope'] == 'image'


def test_job_image_results_read_saved_captions_and_serve_only_the_first_frame(api, monkeypatch):
    import io
    from PIL import Image

    client = api.client
    paths, db = client.app.state.paths, client.app.state.db
    animation = io.BytesIO()
    Image.new('RGB', (640, 480), 'red').save(animation, 'WEBP', save_all=True,
        append_images=[Image.new('RGB', (640, 480), 'blue')], duration=100)
    rid = asset_store.publish(paths.assets, 'images', animation.getvalue())
    cached, ready, failed, waiting = [
        {'cacheId': name, 'inputId': 'images', 'resourceId': rid}
        for name in ('cached', 'ready', 'failed', 'waiting')
    ]
    job = {'id': 'image-review', 'report_id': 'images', 'template': 'standard', 'status': 'paused',
           'resources': [cached, ready, failed, waiting, ready]}
    db.create_ai_job(job, [
        {'id': 0, 'kind': 'image', 'status': 'success', 'resource': ready},
        {'id': 1, 'kind': 'image', 'status': 'failed', 'resource': failed, 'error': '模拟识图失败\n详情'},
        {'id': 2, 'kind': 'image', 'status': 'queued', 'resource': waiting},
    ])
    db.save_ai_image('cached', {'description': '缓存里的识图结果'})
    db.save_ai_image('ready', {'description': '已生成的表情包描述'})
    monkeypatch.setattr('openai.OpenAI', lambda **kwargs: pytest.fail('Image review never calls a provider'))

    url = '/api/ai/jobs/image-review/images'
    response = client.get(url)
    assert response.status_code == 200 and response.headers['Cache-Control'] == 'no-store'
    assert response.json()['images'] == [
        {'index': 0, 'status': 'cached', 'description': '缓存里的识图结果'},
        {'index': 1, 'status': 'success', 'description': '已生成的表情包描述'},
        {'index': 2, 'status': 'failed', 'error': '模拟识图失败'},
        {'index': 3, 'status': 'queued'},
    ]
    thumb = client.get(url+'/0/thumbnail')
    assert thumb.status_code == 200 and thumb.headers['Content-Type'] == 'image/webp'
    with Image.open(io.BytesIO(thumb.content)) as image:
        assert image.size == (256, 192) and image.n_frames == 1
        red, green, blue = image.getpixel((20, 20))
        assert red > 240 and green < 20 and blue < 20
    assert client.get(url+'/-1/thumbnail').status_code == 404
    assert client.get(url+'/5/thumbnail').status_code == 404
    assert client.get('/api/ai/jobs/unknown/images').status_code == 404
    assert db.list_ai_job_requests(job['id']) == []


def test_optional_failed_images_can_be_skipped_without_inventing_captions(api, context, monkeypatch):
    snapshot, ctx = context
    monkeypatch.setattr('app.deliver.ai_images.plan', lambda *a: ([{'key': 'a'*32, 'cacheId': 'b'*64}, {'key': 'c'*32, 'cacheId': 'd'*64}],
                        {'referenced': 2, 'cached': 0, 'new': 2, 'missing': 0, 'omitted': 0, 'limit': 20}))
    def failed_vision(*args):
        raise ValueError('模拟接口不支持图片（HTTP 400）')
    monkeypatch.setattr('app.deliver.ai_images.describe', failed_vision)
    seen = []
    def copies(tasks, **kwargs):
        seen.extend(tasks)
        return fake(tasks)
    monkeypatch.setattr('app.deliver.ai.compose_module_copies', copies)
    body = options(ctx, snapshot, 2);body['analyze_images'] = True;body['concurrency'] = 1
    created = api.client.post('/api/ai/jobs', json=body, headers={'X-API-Key': 'MOCK'})
    assert created.status_code == 200, created.text
    job_id = created.json()['id']
    paused = until(api.client, job_id, 'paused')
    assert paused['failedImages'] == 1 and not seen
    assert api.client.post('/api/ai/jobs/'+job_id+'/resume', json={'skip_images': True}, headers={'X-API-Key': 'MOCK'}).status_code == 200
    done = until(api.client, job_id)
    assert done['warnings'] and done['failedImages'] == 0 and seen
    assert all(not any('images' in e for e in t.get('contentEvidence', [])) for t in seen)


@pytest.mark.parametrize('cached', [False, True])
def test_confirmed_image_redo_and_edits_feed_the_copy_request(api, context, monkeypatch, cached):
    import io
    from PIL import Image
    from app.deliver.ai_images import VERSION

    snapshot, ctx = context
    client = api.client
    state = client.app.state
    headers = {'X-API-Key': 'test-key'}
    task = client.post('/api/ai/slots', json={**ctx, 'content_mode': True}).json()['tasks'][0]
    task['_imageKeys'] = ['a'*32]
    task['_imageUsage'] = {'a'*32: {'position': 2, 'count': 17}}
    buf = io.BytesIO()
    Image.new('RGB', (32, 32), 'red').save(buf, 'WEBP')
    input_id = snapshot['provenance'].get('uploadId', snapshot['analysisId'])
    resource = {'key': 'a'*32, 'cacheId': 'b'*64, 'inputId': input_id, 'version': VERSION,
                'resourceId': asset_store.publish(state.paths.assets, input_id, buf.getvalue())}
    if cached:
        state.db.save_ai_image(resource['cacheId'], {'description': '首次描述'})
    requests, copies = [], []
    outcomes = iter(([] if cached else ['首次描述']) + ['无意见重做', '带意见重做', None])

    def vision(**kwargs):
        requests.append(kwargs['messages'][1]['content'])
        caption = next(outcomes)
        if caption is None:
            raise ValueError('模拟识图失败')
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({'description': caption})))],
                               usage={'prompt_tokens': 100, 'completion_tokens': 20})

    def copy(tasks, **kwargs):
        copies.extend(tasks)
        return fake(tasks)

    monkeypatch.setattr('openai.OpenAI', lambda **kwargs: SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=vision))))
    monkeypatch.setattr('app.deliver.ai.compose_module_copies', copy)
    body = {**options(ctx, snapshot, 0), 'include_group': True, 'review_images': True, 'concurrency': 1}
    images = {'referenced': 1, 'cached': int(cached), 'new': int(not cached), 'missing': 0, 'omitted': 0, 'limit': 20}
    job_id = state.ai_copy_jobs.create(body, [[task]], [''], [resource], images, snapshot['roster'], 'test-key')
    url = '/api/ai/jobs/'+job_id
    assert until(client, job_id, 'paused')['needsImageReview'] and not copies
    assert client.post(url+'/resume', json={}, headers=headers).status_code == 400
    assert client.post(url+'/resume', json={'redo_image': {'index': 0}}, headers=headers).status_code == 200
    assert until(client, job_id, 'paused')['needsImageReview']
    assert len(requests[-1]) == 1
    assert client.post(url+'/resume', json={'redo_image': {'index': 0, 'feedback': '看看手势'}}, headers=headers).status_code == 200
    assert until(client, job_id, 'paused')['needsImageReview']
    assert requests[-1][0] == requests[-2][0]
    assert json.loads(requests[-1][1]['text']) == {'首次识图结果': '首次描述', '修改意见': '看看手势'}
    assert client.get(url+'/images').json()['images'][0]['description'] == '带意见重做'

    assert client.post(url+'/resume', json={'redo_image': {'index': 0}}, headers=headers).status_code == 200
    assert until(client, job_id, 'paused')['needsImageReview']
    row = client.get(url+'/images').json()['images'][0]
    assert row['description'] == '带意见重做' and row['redoError'] == '模拟识图失败'
    assert client.patch(url+'/images/0', json={'action': 'edit', 'description': '人工核对的描述'}).status_code == 200
    assert client.get(url+'/images').json()['images'][0]['review'] == 'edited'
    assert not copies and len(requests) == (3 if cached else 4)
    assert client.post(url+'/resume', json={'approve_images': True}, headers=headers).status_code == 200
    until(client, job_id)
    assert copies[0]['contentEvidence'][-1]['images'] == [{'description': '人工核对的描述', 'position': 2, 'count': 17}]
    assert state.db.get_ai_image(resource['cacheId'])['description'] == '首次描述'
    assert client.patch(url+'/images/0', json={'action': 'edit', 'description': '迟到的修改'}).status_code == 400


def test_image_tier_covers_personal_firsts_before_filling_group_ranks(api, context):
    import io
    from PIL import Image
    from app.deliver import ai_images

    snapshot, config = context
    paths, db = api.client.app.state.paths, api.client.app.state.db
    input_id = snapshot['provenance'].get('uploadId', snapshot['analysisId'])
    keys = [str(index)*32 for index in range(1, 8)]
    assets = {}
    for index, key in enumerate(keys):
        buf = io.BytesIO()
        Image.new('RGB', (16, 16), (index*30, 0, 0)).save(buf, 'WEBP', lossless=True)
        assets[key] = {'status': 'ready', 'resourceId': asset_store.publish(paths.assets, input_id, buf.getvalue())}
    store.save(paths, snapshot['analysisId'], {'options': None, 'assets': assets})

    def task(owner, rankings):
        return {'member': owner, '_imageKeys': [keys[n-1] for n in rankings],
                '_imageUsage': {keys[n-1]: {'position': rank} for rank, n in enumerate(rankings, 1)}}

    def select(tier, limit):
        tasks = [task('', [1, 2, 3, 4, 7]), task('a', [5, 2, 3]), task('a', [5, 2, 3]),
                 task('b', [6, 2, 3]), task('c', [6, 2, 3])]
        selected, summary = ai_images.plan(paths, snapshot, [tasks], {**config, 'image_tier': tier, 'image_limit': limit}, db)
        return [row['key'] for row in selected], summary, tasks

    chosen, summary, tasks = select('balanced', 3)
    assert chosen == [keys[n-1] for n in (1, 6, 5)]
    assert summary['personalCovered'] == 3 and summary['omitted'] == 2
    assert tasks[0]['_imageKeys'] == keys[:3] and tasks[1]['_imageKeys'] == [keys[4]]
    assert select('compact', 100)[1]['new'] == 3
    assert select('extended', 100)[1]['new'] == 7


def test_streamed_copy_keeps_usage_and_emits_live_progress(api, context, monkeypatch):
    from app.deliver import ai

    _, ctx = context
    tasks = api.client.post('/api/ai/slots', json=ctx).json()['tasks'][:1]
    generated = json.dumps({'items': [{'id': tasks[0]['id'], 'text': '这聊天阵仗，键盘先申请工伤。'}]}, ensure_ascii=False)
    events = [SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(reasoning_content='x'))]),
              SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=generated[:15]))]),
              SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=generated[15:]), finish_reason='stop')]),
              SimpleNamespace(choices=[], usage={'prompt_tokens': 123, 'completion_tokens': 45})]
    calls, signals, usages = [], [], []

    class Stream:
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return None
        async def __aiter__(self):
            for event in events:
                yield event

    class Client:
        def __init__(self, **options):
            calls.append(options)
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return None
        async def create(self, **options):
            calls.append(options)
            return Stream()

    monkeypatch.setattr('openai.AsyncOpenAI', Client)
    result = ai.compose_module_copies(tasks, api_key='mock', timeout=220, stream=True,
        progress=lambda stage, text: signals.append((stage, text)), usage_callback=lambda value: usages.append(value.usage))
    assert result[tasks[0]['id']]
    assert calls[0]['timeout'] == 220 and calls[0]['max_retries'] == 0
    assert calls[1]['stream'] is True and calls[1]['stream_options']['include_usage'] is True
    assert [stage for stage, _ in signals] == ['connected', 'reasoning', 'output', 'output']
    assert usages == [{'prompt_tokens': 123, 'completion_tokens': 45}]


def test_group_content_slots_have_real_evidence_and_statistics_mode_stays_private(api, context):
    _, ctx = context
    content = api.client.post('/api/ai/slots', json={**ctx, 'content_mode': True}).json()['tasks']
    stats = api.client.post('/api/ai/slots', json={**ctx, 'content_mode': False}).json()['tasks']
    for ending in ('/cloud', '/repeat', '/memes'):
        task = next(t for t in content if t['nodeId'].endswith(ending))
        assert task['eligible'] and task['contentEvidence'], ending
    assert all(not t['contentEvidence'] for t in stats)


def test_packed_output_budget_splits_large_custom_templates():
    from app.deliver.ai_packing import prepare
    tasks = [{'id': str(i), 'member': 'private-owner', 'fingerprint': 'f'*64, 'fresh': False, 'eligible': True,
              'templateContext': {}, 'slot': {'purpose': '评论', 'position': 'footer', 'maxChars': 600},
              'facts': {'outputs': [], 'scope': 'person'}, 'recapOutline': []} for i in range(40)]
    batches, _ = prepare([('private-owner', tasks)], {})
    assert len(batches) == 4 and all(sum(t['slot']['maxChars'] for t in b) <= 6000 for b in batches)
    assert all('private-owner' not in json.dumps(request_messages(b)) for b in batches)


def test_job_creation_is_atomic_and_progress_matches_stored_units(api):
    db = api.client.app.state.db
    job = {'id': 'atomic', 'report_id': 'report', 'template': 'standard', 'status': 'paused'}
    unit = {'id': 0, 'kind': 'copy', 'status': 'queued', 'tasks': []}
    with pytest.raises(Exception):
        db.create_ai_job(job, [unit, unit])
    assert db.get_ai_job('atomic') is None and not db.ai_units('atomic')
    db.create_ai_job(job, [unit])
    assert db.ai_unit_summaries('atomic') == [{'id': 0, 'kind': 'copy', 'status': 'queued', 'revision': 0, 'slots': 0}]


def test_job_eta_uses_successful_timings_for_the_current_phase(api):
    db = api.client.app.state.db
    job = {'id': 'timed', 'report_id': 'report', 'template': 'standard', 'status': 'running',
           'createdAt': '', 'revision': 0, 'members': [], 'include_group': True, 'only_missing': True,
           'error': '', 'images': {'new': 3}, 'config': {'concurrency': 2}}
    units = [{'id': i, 'kind': 'image' if i < 3 else 'copy', 'status': 'queued'} for i in range(8)]
    db.create_ai_job(job, units)
    endpoint = '/api/ai/jobs/timed'

    def success(unit, seconds):
        if seconds is not None:
            db.save_ai_request({'id': 'request-' + str(unit['id']), 'analysisId': 'report', 'jobId': 'timed',
                                'unitId': unit['id'], 'status': 'success', 'durationSeconds': seconds})
        unit['status'] = 'success'
        db.save_ai_unit('timed', unit)

    assert api.client.get(endpoint).json()['eta'] == {'phase': 'image', 'phaseRemainingSeconds': None, 'remainingSeconds': None}
    success(units[0], 6)
    db.save_ai_request({'id': 'timeout', 'analysisId': 'report', 'jobId': 'timed',
                        'unitId': 0, 'status': 'failed', 'durationSeconds': 90})
    assert api.client.get(endpoint).json()['eta'] == {'phase': 'image', 'phaseRemainingSeconds': 6, 'remainingSeconds': None}

    success(units[1], 8)
    success(units[2], None)  # Captions served from cache have no provider timing.
    success(units[3], 10)
    success(units[4], 14)
    units[5]['status'] = 'running'
    db.save_ai_unit('timed', units[5])
    assert api.client.get(endpoint).json()['eta'] == {'phase': 'copy', 'phaseRemainingSeconds': 24, 'remainingSeconds': 24}

    for state in ('pausing', 'paused', 'completed'):
        job['status'] = state
        db.save_ai_job(job)
        assert api.client.get(endpoint).json()['eta'] is None


def test_cached_image_requests_do_not_distort_text_cost_calibration(api):
    from app.deliver.ai_cost import matching_history, service_id
    db = api.client.app.state.db
    for scope in ('image', 'batch'):
        db.save_ai_request({'id': scope, 'analysisId': 'report', 'scope': scope, 'model': 'mock',
                            'serviceId': service_id(''), 'usage': {'reported': True, 'input': 100, 'output': 20}})
    assert [r['scope'] for r in matching_history(db, 'mock', '')] == ['batch']


def test_picture_descriptions_preserve_missing_positions_and_counts():
    from app.deliver.ai_content import image_usage
    from app.deliver.ai_images import hydrate
    first, third = 'a'*32, 'c'*32
    usage = image_usage({'top': [{'md5': first, 'count': 30}, {'md5': 'b'*32, 'count': 20},
                                  {'md5': third, 'count': 7}]}, 'pack.top::personal')
    task = {'_imageKeys': [first, 'b'*32, third], '_imageUsage': usage, 'contentEvidence': []}
    db = SimpleNamespace(get_ai_image=lambda key: {'description': '一只捂脸的小猫'})
    hydrate([task], [{'key': third, 'cacheId': 'cached-third'}], db)
    image = task['contentEvidence'][0]['images'][0]
    assert image == {'description': '一只捂脸的小猫', 'position': 3, 'count': 7}


@pytest.mark.parametrize('field,value', [('concurrency', 0), ('batch_members', 5), ('content_mode', 'yes'), ('analyze_images', 'yes')])
def test_invalid_queue_options_are_rejected(api, context, field, value):
    snapshot, ctx = context
    body = options(ctx, snapshot);body[field] = value
    assert api.client.post('/api/ai/jobs', json=body, headers={'X-API-Key': 'MOCK'}).status_code == 400
