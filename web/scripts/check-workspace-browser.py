"""Exercise the desktop workflow against Vite with isolated API fixtures."""
import base64
import sys
import time
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

BASE = next((arg for arg in sys.argv[1:] if not arg.startswith('--')), 'http://127.0.0.1:5185/')
REPORT = '#/reports/demo/'
GROUP = {'name': '深夜电台', 'id': '100001', 'analyzedMessages': 24, 'totalMessages': 26}
MEMBER = {'pid': 'p1', 'name': '群友甲'}
MODULE = {'id': 'intro', 'label': '开场', 'tier': 'full', 'scope': 'group'}
TEMPLATES = [{'id': 'standard', 'name': '默认 Recap', 'version': '1.0.0', 'modules': 1, 'scenes': 1, 'accent': '#4255ed', 'hasPreview': True},
             {'id': 'other', 'name': '备用模板', 'version': '1.0.1', 'modules': 1, 'scenes': 1}]
PREVIEW = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAE0lEQVR4nGP8+vUrAwMDEwMYAAAingLjSdjiVQAAAABJRU5ErkJggg==')


def main():
    ai_workflow = '--ai-workflow' in sys.argv
    profiles_only = ai_workflow or '--ai-profiles' in sys.argv
    plan = None
    confirmed = False
    list_state = 'empty'
    job_state = 'running'
    job_source = None
    job_step = 'measure'
    napcat_ready = False
    capture_phase = None
    history_queries_fail = False
    fail_execution_save = False
    execution_settings = {'maxWorkers': 2, 'maxMemoryGiB': 3}
    export_jobs = []
    exports = []
    calls = []
    errors = []
    fail_save = False
    fail_export = False
    no_templates = False
    privacy = {'mode': 'share', 'hide': []}
    ai_job = None
    adopted = []
    drafts = [{'id': ident, 'nodeId': 'intro', 'slotId': ident, 'member': '', 'fingerprint': ident[0] * 64,
               'label': label, 'text': text, 'minChars': 3, 'maxChars': 24}
              for ident, label, text in [('a', '开场', '这份热闹从早到晚'), ('b', '收尾', '下一次相聚继续聊')]]

    def handler(route):
        nonlocal plan, confirmed, privacy, execution_settings, job_state, job_source
        nonlocal ai_job, adopted
        request = route.request
        path = urlsplit(request.url).path.removeprefix('/api')
        method = request.method
        calls.append((method, path))

        def reply(value, status=200):
            route.fulfill(json=value, status=status)

        def job():
            step = ({'message': '正在扫描原文以备审核', 'completedUnits': 1200, 'totalUnits': 1800,
                     'progress': .91, 'remainingSeconds': 45, 'estimateAt': time.time(),
                     'remainingRange': {'minSeconds': 30, 'maxSeconds': 75}} if job_step == 'publish'
                    else {'message': '正在并行统计', 'activeSteps': ['统计高频词', '消息量统计'],
                          'progress': .42, 'remainingSeconds': 135, 'estimateAt': time.time()})
            return {'analysisId': 'demo', 'stage': job_step if job_state == 'running' else job_state,
                    'elapsedSeconds': 25, **step,
                    'done': job_state != 'running', 'cancelled': job_state == 'cancelled',
                    **({'error': '数据读取失败'} if job_state == 'error' else {})}

        if path == '/analysis' and method == 'GET':
            if list_state == 'error':
                return reply({'detail': '列表读取失败'}, 503)
            if isinstance(list_state, int):
                params = parse_qs(urlsplit(request.url).query)
                offset, limit = (int(params[key][0]) for key in ('offset', 'limit'))
                assert 'includeMissing' not in params and 1 <= limit <= 500
                return reply({'analyses': [
                    {'analysisId': f'fixture-{i}', 'createdAt': '2026-11-18T12:30:00+08:00',
                     'group': {'id': 'old@chatroom' if i == 0 else '', 'name': '最早的群' if i == 0 else f'群聊 {i}'},
                     'exists': True, 'privacy': {'hide': ['avatar']}}
                    for i in range(list_state - 1, -1, -1)[offset:offset + limit]
                ]})
            rows = [] if list_state == 'empty' else [{'analysisId': 'demo', 'group': GROUP,
                                                       'createdAt': '2026-11-18T12:30:00+08:00', 'exists': True}]
            return reply({'analyses': rows})
        if path == '/analysis/jobs':
            return reply({'jobs': [dict(job(), source=job_source, task='job' if job_source == 'history' else None)]
                          if job_source and job_state == 'running' else []})
        if path == '/providers':
            return reply({'default': 'napcat', 'providers': []})
        if path == '/archives':
            return reply({'archives': []})
        if path == '/napcat/status':
            return reply({'prepared': True, 'connected': napcat_ready, 'running': napcat_ready,
                          'message': 'QQ 已连接' if napcat_ready else 'QQ 未连接'})
        if path == '/napcat/groups':
            return reply([dict(GROUP, members=8, avatar='')] if napcat_ready else [])
        if path == '/napcat/tasks':
            if history_queries_fail:
                return reply({'detail': '记录读取失败'}, 503)
            if method == 'POST':
                assert request.post_data_json['group'] == GROUP['id']
                return reply({'id': 'job'})
            if capture_phase:
                message, fraction, seconds = {
                    'startup': ('正在从 QQ 读取并保存聊天记录', 0, None),
                    'fetch': ('正在从 QQ 读取并保存聊天记录', .42, 90),
                    'forwards': ('正在补充合并转发 · 2 / 5', .946, 55),
                    'index': ('正在建立消息索引', .982, 20),
                }[capture_phase]
                return reply([{'id': 'job', 'status': 'running' if capture_phase in ('startup', 'fetch') else 'verifying',
                               'messages': 26, 'message': message,
                               'spec': {'group': GROUP['id'], 'name': GROUP['name'], 'start': 1700000000, 'end': 1700200000},
                               'captureProgress': {'startedAt': int(time.time()) - 10, 'overallFraction': fraction,
                                                   'activeRange': None, 'remainingSeconds': seconds,
                                                   'estimateAt': int(time.time())}}])
            return reply([{'id': 'job', 'status': 'complete', 'messages': 26, 'message': '获取完成',
                           'spec': {'group': GROUP['id'], 'name': GROUP['name'], 'start': 1700000000, 'end': 1700200000},
                           'analyses': [{'analysisId': 'earlier', 'stage': 'done', 'done': True, 'privacy': 'share'}]}]
                         if napcat_ready else [])
        if path == '/napcat/tasks/job/analyze':
            assert request.post_data_json == {'privacy': {'mode': 'share', 'hide': ['group_id']},
                                              'inputSettings': {'startMs': 0, 'endMs': 0}}
            job_state, job_source = 'running', 'history'
            return reply({'analysisId': 'demo', 'stage': 'queued'})
        if path == '/analysis/catalog':
            return reply({'items': [], 'params': {}, 'filters': [], 'inputSettings': {'filters': {}}})
        if path == '/analysis/demo/status':
            return reply(job())
        if path == '/analysis/demo/events':
            return route.fulfill(body=': ready\n\n', content_type='text/event-stream')
        if path == '/analysis/demo/cancel':
            job_state = 'cancelled'
            return reply(job())
        if path == '/analysis/demo/text-review/confirm':
            assert request.post_data_json == {'token': 'fixture'}
            confirmed = True
            return reply({'confirmed': True})
        if path == '/analysis/demo/text-review/status':
            return reply({'confirmed': confirmed})
        if path.endswith('/text-review'):
            return reply({'analysisId': 'demo', 'confirmed': confirmed, 'token': 'fixture', 'candidates': [],
                          'excludedWords': [], 'excludedMemes': [], 'mergedWords': {}, 'joinedWords': [], 'splitWords': {}})
        if path == '/templates':
            return reply({'default': 'standard', 'templates': [] if no_templates else TEMPLATES})
        if path == '/templates/standard/preview':
            return route.fulfill(body=PREVIEW, content_type='image/png')
        if path.startswith('/templates/'):
            return reply({**TEMPLATES[0], 'catalog': {'modules': [MODULE]}})
        if path == '/plans/demo':
            if method == 'PUT':
                if fail_save:
                    return reply({'detail': '磁盘暂不可写'}, 503)
                plan = request.post_data_json['plan']
            return reply({'analysisId': 'demo', 'plan': plan, 'templateAvailable': bool(plan)})
        if path == '/plans/demo/template':
            return reply({'analysisId': 'demo', 'theme': plan['theme'] if plan else None, 'templateAvailable': bool(plan)})
        if path == '/analysis/demo/editor':
            assert confirmed
            return reply({'group': GROUP, 'roster': [MEMBER], 'availableItems': [], 'privacy': {'mode': 'share', 'hide': []}})
        if path == '/analysis/demo/scene':
            body = request.post_data_json
            current = body.get('plan') or {}
            items = current.get('items') if current.get('mode') == 'custom' else [{'tier': 'full', 'modules': [{'module': 'intro'}]}]
            scenes = [dict(item, id=f'scene-{i}', no=str(i+1), index=i, groupBoundary='cut') for i, item in enumerate(items)]
            return reply({'scenes': scenes, 'plan': current, 'issues': [], 'capabilities': {},
                          'scope': body['scope'], 'member': body.get('member')})
        if path == '/analysis/demo/export-privacy':
            if method == 'PUT':
                privacy = request.post_data_json
            return reply(privacy)
        if path == '/analysis/demo/html':
            body = request.post_data_json
            heading = '本群' if 'group_name' in (body.get('privacy') or {}).get('hide', []) else GROUP['name']
            html = f'<!doctype html><head></head><body><h1>{heading}</h1><script>window.__REPORT_DATA__ = {{}};</script><script>window.__REPORT_LAYOUT__ = {{}};</script></body>'
            return route.fulfill(body=html, content_type='text/html; charset=utf-8')
        if path == '/analysis/demo/compatibility':
            return reply({'status': 'compatible'})
        if path == '/export/export-1/preview':
            assert method == 'POST'
            return route.fulfill(content_type='text/plain', body=(
                '<main id="deck"><section data-scene>导出时的内容</section>'
                '<button data-poster="open" onclick="this.textContent=\'已打开群聊海报\'">海报</button></main>'))
        if path == '/export/jobs':
            return reply({'jobs': export_jobs})
        if path == '/export/history':
            return reply({'exports': exports})
        if path == '/analysis/demo/exports/jobs':
            body = request.post_data_json
            assert body['privacy']['mode'] == 'public' and 'group_name' in body['privacy']['hide']
            assert body['plan'] == plan and body['compressImages'] is False
            if fail_export:
                return reply({'detail': '导出目录不可写'}, 503)
            row = {'exportId': 'export-1', 'privacy': body['privacy'], 'format': 'site', 'name': '报告.zip',
                   'bytes': 123, 'path': 'exports/报告.zip', 'createdAt': '2026-11-18T12:30:00+08:00'}
            exports.append(row)
            job = {'id': 'export-1', 'analysisId': 'demo', 'status': 'done', 'result': row}
            export_jobs.append(job)
            return reply(job)
        if path == '/export/reveal':
            assert request.post_data_json['path'] == exports[-1]['path']
        if path == '/settings/analysis-execution':
            if method == 'PUT':
                if fail_execution_save:
                    return reply({'detail': '设置写入失败'}, 503)
                execution_settings = request.post_data_json
            return reply(execution_settings)
        if path == '/settings/update-status':
            return reply({'available': False, 'latest': None, 'templates': {}, 'templateIndexAvailable': False,
                          'attemptedAt': None, 'checkedAt': None, 'error': '', 'checking': False})
        if path == '/settings/export-limits':
            limits = {'fileLimitMb': 20, 'totalLimitMb': 50, 'zipLimitMb': 50, 'fileCountLimit': 300}
            return reply({'limits': limits, 'defaults': limits})
        if path == '/ai/prices':
            return reply({'models': [], 'updatedAt': None, 'source': ''})
        if path == '/ai/usage':
            return reply({'records': [], 'totalRequests': 0, 'totals': {}})
        if path == '/ai/slots':
            if ai_workflow:
                return reply({'tasks': drafts, 'batchSize': 8})
            task = {'id': 'intro:main', 'nodeId': 'intro', 'slotId': 'main', 'member': '',
                    'fingerprint': 'a' * 64, 'existing': '', 'fresh': False, 'eligible': True,
                    'label': '开场', 'slot': {'label': '旁白', 'purpose': '概括群聊', 'maxChars': 30},
                    'facts': {}, 'templateContext': {}, 'writingStyle': {}, 'recapOutline': []}
            return reply({'tasks': [task] if profiles_only else [], 'batchSize': 8})
        if path == '/ai/members':
            return reply({'members': [dict(MEMBER, messages=24, activityRank=1)] if ai_workflow else []})
        if path == '/ai/jobs/latest':
            return reply({'job': ai_job})
        if path == '/ai/estimate':
            body = request.post_data_json
            assert not request.header_value('x-api-key')
            cost = body['cost_options']
            price = cost['rates']['input']
            return reply({'range': {'low': price, 'high': price}, 'currency': cost['currency'],
                          'cost': price, 'slots': 1, 'requests': 1, 'members': 0, 'skipped': 0,
                          'lowerTokens': {'input': 100, 'output': 20}, 'conservativeTokens': {'input': 200, 'output': 50},
                          'historySamples': 0, 'cacheCoverage': 0, 'batches': []})
        if ai_workflow and path == '/ai/batch-preview':
            index = request.post_data_json['batch_index']
            return reply({'batchCount': 2, 'batchIndex': index, 'messages': [], 'entries': [], 'thumbnails': [], 'note': '发送预览样例'})
        if ai_workflow and path == '/ai/jobs' and method == 'POST':
            body = request.post_data_json
            price_range = {'low': 1.2, 'high': 2.4}
            prediction = {'range': price_range, 'currency': 'CNY', 'historySamples': 1}
            budget = {'currency': 'CNY', 'remaining': prediction, 'projected': price_range, 'otherCurrencies': {},
                      'spent': {'reference': .5, 'unknownUsage': 0, 'pricedRequests': 1, 'copy': 0,
                                'image': .5, 'retry': 0, 'incompleteCache': 0}, 'retries': 0}
            ai_job = {'id': 'flow', 'status': 'running', 'revision': 1, 'members': body['members'],
                      'include_group': True, 'only_missing': True, 'error': '', 'images': {'new': 1},
                      'config': {key: body[key] for key in ('profile_id', 'base_url', 'model', 'content_mode', 'analyze_images',
                                                            'image_limit', 'batch_members', 'concurrency')},
                      'totalRequests': 2, 'completedRequests': 0, 'totalSlots': 2, 'completedSlots': 0,
                      'activeRequests': 1, 'failedRequests': 0, 'imageCompleted': 0, 'failedImages': 0,
                      'eta': {'phase': 'image', 'phaseRemainingSeconds': 12, 'remainingSeconds': None},
                      'budget': budget, 'initialBudget': prediction, 'copies': []}
            return reply(ai_job)
        if ai_workflow and path == '/ai/jobs/flow':
            return reply({**ai_job, 'copies': []})
        if ai_workflow and path == '/ai/jobs/flow/pause':
            ai_job = {**ai_job, 'status': 'paused', 'activeRequests': 0, 'failedImages': 1, 'eta': None,
                      'error': '模拟请求超时\n服务商详情'}
            return reply(ai_job)
        if ai_workflow and path == '/ai/jobs/flow/resume':
            assert request.post_data_json['skip_images'] is True
            ai_job = {**ai_job, 'status': 'completed', 'revision': 2, 'error': '', 'failedImages': 0,
                      'completedRequests': 2, 'completedSlots': 2, 'copies': drafts}
            return reply(ai_job)
        if ai_workflow and path == '/ai/apply-copies':
            adopted.extend(row['id'] for row in request.post_data_json['copies'])
            return reply({'plan': plan, 'applied': len(adopted), 'skipped': 0})
        if path in ('/ai/jobs', '/ai/modules'):
            return reply({'detail': 'fixture finished'}, 400)
        return reply({})

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={'width': 1366, 'height': 860})
        page.on('pageerror', lambda error: errors.append(error.stack or str(error)))
        page.route('https://p.qlogo.cn/**', lambda route: route.fulfill(body=PREVIEW, content_type='image/png'))
        page.route(BASE + 'api/**', handler)
        if profiles_only:
            confirmed = True
            plan = {'theme': 'standard', 'mode': 'default', 'items': []}
            page.goto(BASE + '#/settings?section=copy')
            page.evaluate("""localStorage.setItem('groupreport.settings', JSON.stringify({
              aiEnabled: true, apiKey: 'legacy-key', aiBaseUrl: '', aiModel: 'legacy-model',
              aiCostProfiles: { [JSON.stringify(['https://api.openai.com/v1', 'legacy-model'])]: {rates: {input: 3.5}},
                [JSON.stringify(['https://other.example/v1', 'other-model'])]: {rates: {input: 2}} }
            }))""")
            page.reload()
            expect(page.get_by_text('添加模型配置后，即可在报告中选择它来生成文案。')).to_be_visible()
            expect(page.get_by_role('checkbox', name='启用 AI 文案')).not_to_be_checked()
            expect(page.get_by_label('编辑配置')).to_have_count(0)
            save = page.get_by_role('button', name='保存更改', exact=True)
            page.get_by_text('启用 AI 文案', exact=True).click()
            page.get_by_role('button', name='新增配置').click()
            page.get_by_label('配置名称').fill('测试账号甲')
            page.get_by_label('模型名称').fill('fixture-model')
            page.get_by_label('API Key', exact=True).fill('test-key-a')
            page.get_by_label('普通输入 / 百万 tokens').fill('1.25')
            page.get_by_role('button', name='新增配置').click()
            page.get_by_label('配置名称').fill('测试账号乙')
            page.get_by_label('模型名称').fill('fixture-model')
            page.get_by_label('API Key', exact=True).fill('test-key-b')
            page.get_by_label('普通输入 / 百万 tokens').fill('9.5')
            page.get_by_label('计价币种').select_option('CNY')
            page.get_by_role('button', name='设为生成默认').click()
            assert not page.evaluate("localStorage.getItem('groupreport.settings')?.includes('fixture-model')")
            save.click()
            expect(save).to_be_disabled()
            profiles = page.evaluate("JSON.parse(localStorage.getItem('groupreport.settings'))")
            first, second = profiles['aiProfiles']
            assert profiles['defaultAiProfileId'] == second['id']
            assert first['costOptions']['rates']['input'] == 1.25
            assert second['costOptions']['rates']['input'] == 9.5
            expect(page.get_by_label('编辑配置')).to_have_value(second['id'])
            page.get_by_label('编辑配置').select_option(first['id'])
            expect(page.get_by_label('普通输入 / 百万 tokens')).to_have_value('1.25')
            page.goto(BASE + REPORT + 'edit')
            expect(page).to_have_url(BASE + REPORT + 'edit')
            expect(page.get_by_role('heading', name=GROUP['name'])).to_be_visible()
            page.get_by_role('button', name='AI 文案', exact=True).click()
            copy = page.get_by_role('region', name='AI 文案')
            profile = copy.get_by_label('生成配置')
            expect(profile).to_have_value(second['id'])
            profile.select_option(first['id'])
            expect(copy.get_by_text('预计费用 USD 1.25', exact=True)).to_be_visible()
            profile.select_option(second['id'])
            expect(copy.get_by_text('预计费用 CNY 9.50', exact=True)).to_be_visible()
            if ai_workflow:
                copy.get_by_role('button', name='提示词与结果').click()
                expect(copy.get_by_role('button', name='准备提示词')).to_be_visible()
                copy.get_by_role('button', name='收起', exact=True).click()
                copy.get_by_role('button', name='预览将发送的内容').click()
                expect(copy.get_by_role('heading', name='请求预览 · 第 1 / 2 批')).to_be_visible()
                copy.get_by_role('button', name='下一批', exact=True).click()
                expect(copy.get_by_role('heading', name='请求预览 · 第 2 / 2 批')).to_be_visible()
                copy.get_by_role('button', name='开始批量生成', exact=True).click()
                expect(copy.get_by_text('本阶段预计还需 12 秒')).to_be_visible()
                expect(copy.get_by_role('progressbar', name='识图进度')).to_be_visible()
                expect(copy.get_by_role('region', name='本次任务预算')).to_contain_text('已记录参考费用')
                copy.get_by_role('button', name='暂停后续生成').click()
                expect(copy.get_by_role('heading', name='任务已暂停')).to_be_visible()
                expect(copy.get_by_text('服务商详情')).to_be_hidden()
                copy.get_by_text('查看失败详情').click()
                expect(copy.get_by_text('服务商详情')).to_be_visible()
                profile.select_option(first['id'])
                copy.get_by_role('button', name='恢复原任务设置').click()
                expect(profile).to_have_value(second['id'])
                copy.get_by_role('button', name='跳过剩余识图，继续文案').click()
                expect(copy.get_by_role('button', name='检查并采用', exact=True)).to_have_attribute('aria-current', 'step')
                copy.get_by_role('checkbox', name='采用收尾').uncheck()
                copy.get_by_role('button', name='采用 1 处文案').click()
                expect(copy).to_have_count(0)
                assert adopted == ['a']
                page.get_by_role('button', name='AI 文案', exact=True).click()
                expect(copy.get_by_role('checkbox', name='采用开场')).to_have_count(0)
                expect(copy.get_by_role('checkbox', name='采用收尾')).not_to_be_checked()
                copy.get_by_role('button', name='全选可用文案').click()
                copy.get_by_role('button', name='采用 1 处文案').click()
                expect(copy).to_have_count(0)
                assert adopted == ['a', 'b']
                assert not errors, errors
                print('Batch AI workflow browser checks passed')
                return
            with page.expect_request(lambda request: request.url.endswith('/api/ai/jobs')) as generated:
                copy.get_by_role('button', name='开始批量生成', exact=True).click()
            assert generated.value.header_value('x-api-key') == 'test-key-b'
            assert generated.value.post_data_json['profile_id'] == second['id']
            assert generated.value.post_data_json['model'] == 'fixture-model'
            assert 'test-key-b' not in generated.value.post_data
            expect(copy.get_by_role('alert')).to_contain_text('fixture finished')
            copy.get_by_role('button', name='逐屏编辑', exact=True).click()
            profile.select_option(first['id'])
            expect(copy.get_by_text('费用预估 · USD 1.25', exact=True)).to_be_visible()
            with page.expect_request(lambda request: request.url.endswith('/api/ai/modules')) as generated:
                copy.get_by_role('button', name='一键生成所选 1 处', exact=True).click()
            assert generated.value.header_value('x-api-key') == 'test-key-a'
            assert generated.value.post_data_json['cost_options']['rates']['input'] == 1.25
            expect(copy.get_by_role('alert')).to_contain_text('fixture finished')
            assert not errors, errors
            browser.close()
            print('AI profile browser checks passed')
            return
        page.goto(BASE)
        expect(page.get_by_text('还没有自己的报告', exact=True)).to_be_visible()
        expect(page.get_by_role('searchbox', name='搜索报告')).to_have_count(0)
        page.locator('.sample-card').first.click()
        expect(page.locator('.sample-lightbox img')).to_be_visible()
        page.keyboard.press('Escape')
        search = page.get_by_role('searchbox', name='搜索报告')
        for list_state in (101, 501):
            page.get_by_role('button', name='刷新', exact=True).click()
            expect(page.locator('.report-count strong')).to_have_text(str(list_state))
            expect(page.locator('.report-table tbody tr')).to_have_count(50)
            page.get_by_role('button', name='下一页', exact=True).click()
            expect(page.locator('.report-table tbody tr').first).to_contain_text(f'群聊 {list_state - 51}')
            search.fill('最早的群')
            expect(page.locator('.report-table tbody tr')).to_have_count(1)
            search.clear()
            page.locator('.source-tab[data-provider="wechat"]').click()
            expect(page.locator('.report-table tbody tr')).to_contain_text(['最早的群'])
            page.get_by_role('button', name='更多操作 · 最早的群').click()
            page.locator('.delete-action:visible').click()
            page.get_by_role('dialog').get_by_role('button', name='删除分析').click()
            expect(page.locator('.report-count strong')).to_have_text(str(list_state - 1))
            expect(page.locator('.source-tabs')).to_have_count(0)
            assert ('DELETE', '/analysis/fixture-0') in calls
        list_state = 'error'
        page.get_by_role('button', name='刷新', exact=True).click()
        expect(page.get_by_role('alert')).to_contain_text('列表读取失败')
        list_state = 'full'
        page.get_by_role('button', name='刷新', exact=True).click()
        expect(page.get_by_role('row', name='深夜电台', exact=False)).to_contain_text('24')
        page.get_by_role('searchbox', name='搜索报告').fill('没有这个群')
        expect(page.get_by_text('没有匹配的报告')).to_be_visible()
        if '--reports-only' in sys.argv:
            assert not errors, errors
            browser.close()
            print('Report library checks passed')
            return
        page.get_by_role('link', name='从聊天记录中新建报告', exact=True).click()
        expect(page.get_by_text('选择上方的来源，获取一份群聊记录')).to_be_visible()
        page.get_by_role('link', name='从 QQ 获取', exact=True).first.click()
        expect(page.get_by_text('QQ 未连接')).to_be_visible()
        assert ('POST', '/napcat/start') not in calls
        page.get_by_role('link', name='查看已获取的记录').click()
        expect(page.get_by_text('选择上方的来源，获取一份群聊记录')).to_be_visible()
        history_queries_fail = True
        page.reload()
        expect(page.get_by_role('alert')).to_contain_text('记录读取失败')
        history_queries_fail = False
        napcat_ready = True
        page.get_by_role('link', name='从 QQ 获取', exact=True).first.click()
        expect(page.get_by_text('QQ 已连接')).to_be_visible()
        page.get_by_role('searchbox', name='搜索群名或群号').fill('不存在的群')
        expect(page.get_by_text('没有匹配的群聊')).to_be_visible()
        page.get_by_role('searchbox', name='搜索群名或群号').clear()
        page.get_by_role('button', name='深夜电台').click()
        capture_phase = 'startup'
        page.get_by_role('button', name='获取聊天记录').click()
        expect(page).to_have_url(BASE + '#/history?task=job')
        card = page.get_by_role('region', name='获取进度')
        bar = card.get_by_role('progressbar', name='获取任务总体进度')
        expect(card.get_by_text('正在测算', exact=True)).to_be_visible()
        expect(card.get_by_text('理论参考', exact=True)).to_have_count(0)
        for phase, fraction in (('fetch', '0.42'), ('forwards', '0.946'), ('index', '0.982')):
            capture_phase = phase
            expect(bar).to_have_attribute('value', fraction)
            expect(bar).to_have_attribute('max', '1')
            expect(card.get_by_role('progressbar')).to_have_count(1)
            expect(card.get_by_text('预计总剩余', exact=True)).to_be_visible()
            expect(card.get_by_text('正在测算', exact=True)).to_have_count(0)
        expect(page.locator('.history-identity img')).to_have_attribute('src', f"https://p.qlogo.cn/gh/{GROUP['id']}/{GROUP['id']}/100")
        capture_phase = None
        expect(page.get_by_text('获取完成')).to_be_visible()
        expect(page.get_by_role('link', name='打开报告')).to_have_attribute('href', '#/reports/earlier/edit')
        page.get_by_role('button', name='开始分析', exact=True).click()
        expect(page.get_by_role('group', name='分析快照隐私')).to_be_visible()
        expect(page.get_by_text('统计范围')).to_contain_text('2023-11-15')
        expect(page.get_by_label('统计起始日期')).to_be_hidden()
        page.get_by_label('隐藏群号').check()
        page.get_by_role('button', name='开始分析此记录', exact=True).click()
        expect(page).to_have_url(BASE + '#/?analysis=demo&source=history&task=job')
        expect(page.get_by_role('heading', name='报告列表')).to_be_visible()
        expect(page.get_by_text('统计高频词')).to_be_visible()
        expect(page.get_by_role('button', name='留在报告列表')).to_have_count(0)
        bar = page.get_by_role('progressbar', name='分析总体进度')
        expect(bar).to_have_attribute('value', '0.42')
        expect(page.get_by_text('约 2 分 30 秒')).to_be_visible()
        job_step = 'publish'
        expect(bar).to_have_attribute('value', '0.91')
        expect(bar).to_have_attribute('max', '1')
        expect(page.get_by_text('约 30 秒–1 分 30 秒')).to_be_visible()
        page.reload()
        expect(page.get_by_role('heading', name='分析任务')).to_be_visible()
        expect(bar).to_have_attribute('value', '0.91')
        page.get_by_role('button', name='取消分析').click()
        page.get_by_role('link', name='返回数据来源').click()
        expect(page).to_have_url(BASE + '#/history?task=job')
        expect(page.get_by_role('link', name='导入文件', exact=True)).to_have_count(0)
        job_step = 'measure'
        page.get_by_role('button', name='开始分析', exact=True).click()
        page.get_by_label('隐藏群号').check()
        page.get_by_role('button', name='开始分析此记录', exact=True).click()
        expect(page.get_by_role('heading', name='分析任务')).to_be_visible()
        expect(page.get_by_text('统计高频词')).to_be_visible()
        page.get_by_role('button', name='取消分析').click()
        expect(page.get_by_text('分析已取消')).to_be_visible()
        job_state = 'error'
        page.reload()
        expect(page.get_by_role('alert')).to_contain_text('数据读取失败')
        job_state = 'done'
        page.reload()
        expect(page).to_have_url(BASE + '#/?analysis=demo&source=history&task=job')
        page.get_by_role('link', name='开始文字审核', exact=True).click()
        expect(page).to_have_url(BASE + REPORT + 'candidates')
        no_templates = True
        page.get_by_role('button', name='确认文字结果，继续').click()
        expect(page.get_by_text('没有可用模板')).to_be_visible()
        no_templates = False
        page.get_by_role('button', name='重新读取').click()
        expect(page.get_by_role('radio', name='默认 Recap', exact=False)).to_be_checked()
        page.wait_for_function("Array.from(document.images).some(img => img.src.endsWith('/templates/standard/preview') && img.complete && img.naturalWidth > 0)")
        expect(page.locator('iframe')).to_have_count(0)
        assert ('POST', '/analysis/demo/html') not in calls
        page.get_by_role('button', name='使用此模板，进入编辑').click()
        expect(page).to_have_url(BASE + REPORT + 'edit')
        assert plan['theme'] == 'standard' and plan['mode'] == 'default'
        expect(page.get_by_role('heading', name=GROUP['name'])).to_be_visible()
        expect(page.get_by_role('button', name='内容库', exact=False).first).to_be_visible()
        editor_tip = page.get_by_role('complementary', name='报告编辑提示')
        expect(editor_tip).to_contain_text('AI 文案')
        expect(editor_tip).to_contain_text('报告素材')
        editor_tip.get_by_role('button', name='关闭编辑提示').click()
        expect(editor_tip).to_have_count(0)
        page.get_by_role('button', name='个人报告', exact=True).click()
        expect(page.get_by_label('预览成员', exact=True)).to_have_value('p1')
        page.get_by_role('button', name='群聊报告', exact=True).click()
        expect(page.get_by_role('button', name='报告素材')).to_be_visible()
        expect(page.get_by_role('button', name='统计规则')).to_be_visible()
        expect(page.get_by_role('button', name='数据校对')).to_be_visible()
        page.get_by_role('button', name='AI 文案', exact=True).click()
        copy = page.get_by_role('region', name='AI 文案')
        expect(copy.get_by_role('button', name='批量文案', exact=True)).to_be_visible()
        copy.get_by_role('button', name='逐屏编辑', exact=True).click()
        copy.get_by_role('button', name='返回版式编辑', exact=True).click()
        page.get_by_role('button', name='试读报告', exact=True).click()
        expect(page.get_by_role('button', name='返回编辑', exact=True)).to_be_visible()
        expect(page.get_by_role('button', name='连续总览', exact=True)).to_have_count(0)
        page.get_by_role('button', name='返回编辑', exact=True).click()
        fail_save = True
        page.locator('.outline-screen').first.click()
        page.get_by_role('group', name='屏幕操作').get_by_role('button', name='删除', exact=True).click()
        page.get_by_role('button', name='导出报告', exact=True).click()
        expect(page.get_by_role('alert')).to_contain_text('磁盘暂不可写')
        expect(page).to_have_url(BASE + REPORT + 'edit')
        fail_save = False
        page.get_by_role('button', name='重试保存').click()
        expect(page.get_by_text('已保存', exact=False).first).to_be_visible()
        assert plan['mode'] == 'custom' and plan['items'] == []
        page.get_by_role('button', name='撤销', exact=True).click()
        page.get_by_role('button', name='导出报告', exact=True).click()
        panel = page.get_by_role('dialog', name='导出报告')
        expect(panel.get_by_role('button', name='导出站点 ZIP')).to_be_enabled()
        assert plan['theme'] == 'standard' and plan['mode'] == 'default'
        expect(panel.locator('.scope-summary')).to_contain_text('群内分享')
        panel.get_by_text('导出资源预算与图片压缩').click()
        expect(panel.locator('.resource-controls')).to_contain_text('20 MiB')
        panel.get_by_role('checkbox', name='体积超限时允许压缩图片').uncheck()
        panel.get_by_text('导出时额外隐藏字段', exact=True).click()
        panel.get_by_role('button', name='公开传播：全部隐藏').click()
        expect(panel.locator('.scope-summary')).to_contain_text('公开传播')
        panel.get_by_role('checkbox', name='隐藏个人报告').uncheck()
        expect(panel.locator('.scope-summary')).to_contain_text('自定义范围 · 保留个人报告')
        panel.get_by_role('checkbox', name='隐藏个人报告').check()
        fail_export = True
        page.get_by_role('button', name='导出站点 ZIP').click()
        expect(page.get_by_role('alert')).to_contain_text('导出目录不可写')
        fail_export = False
        page.get_by_role('button', name='导出站点 ZIP').click()
        expect(panel.get_by_role('status')).to_contain_text('已导出')
        expect(panel.locator('.job-result')).to_contain_text('公开传播')
        for action, expected in [('打开成品', '导出时的内容'), ('保存群聊海报', '已打开群聊海报')]:
            panel.get_by_role('button', name=action).click()
            reader = page.get_by_role('dialog', name='已导出成品')
            expect(reader.frame_locator('iframe').locator('body')).to_contain_text(expected)
            reader.get_by_role('button', name='关闭成品').click()
            expect(reader.locator('iframe')).to_have_count(0)
        panel.get_by_role('button', name='在文件夹中显示 报告.zip').click()
        page.get_by_role('button', name='保存为下次发布的默认值').click()
        expect(page.get_by_text('已保存隐私设置')).to_be_visible()
        page.get_by_role('dialog', name='导出报告').get_by_role('button', name='关闭', exact=True).click()
        page.get_by_role('link', name='选模板', exact=True).click()
        page.get_by_role('radio', name='备用模板').check()
        page.once('dialog', lambda dialog: dialog.dismiss())
        page.get_by_role('button', name='使用此模板，进入编辑').click()
        expect(page).to_have_url(BASE + REPORT + 'template')
        assert plan['theme'] == 'standard'
        page.get_by_role('link', name='设置', exact=True).click()
        save = page.get_by_role('button', name='保存更改', exact=True)
        expect(save).to_be_disabled()
        page.get_by_role('button', name='分析性能', exact=True).click()
        expect(page.get_by_label('计算进程上限')).to_have_value('2')
        page.get_by_label('计算进程上限').select_option('4')
        fail_execution_save = True
        save.click()
        expect(page.get_by_role('alert')).to_contain_text('设置写入失败')
        fail_execution_save = False
        save.click()
        expect(page.get_by_text('已保存，下次分析时生效')).to_be_visible()
        assert execution_settings['maxWorkers'] == 4
        page.get_by_role('button', name='AI 文案', exact=True).click()
        if not profiles_only:
            page.get_by_role('button', name='新增配置').click()
            page.get_by_label('模型名称').fill('fixture-model')
            save.click()
            expect(save).to_be_disabled()
            assert page.evaluate("JSON.parse(localStorage.getItem('groupreport.settings')).aiProfiles[0].aiModel") == 'fixture-model'
            page.get_by_role('link', name='报告列表', exact=True).click()
            page.get_by_role('button', name='打开', exact=True).click()
            expect(page).to_have_url(BASE + REPORT + 'edit')
            expect(page.get_by_role('heading', name=GROUP['name'])).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert not errors, errors
        browser.close()
    print('Workspace browser checks passed: acquisition, history and new analyses, progress, review gate, templates, autosave/retry, privacy/export, settings, report resume')


if __name__ == '__main__':
    main()
