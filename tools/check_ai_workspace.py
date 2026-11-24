"""Exercise AI copy through the desktop editor and offline export with a local fake model."""
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import uvicorn
from playwright.sync_api import sync_playwright
from app.compose.expand import expand
from app.deliver import ai
from app.deliver.html import read_manifest
from app.infra import plan_store
from app.server import create_app
from tools.theme import browser_open
from tests._helpers import publish_review_fixture


def main():
    snapshot = json.loads((ROOT / 'templates/_toolkit/dataset/analysis.json').read_text(encoding='utf-8'))
    manifest = read_manifest(ROOT / 'templates/standard')
    background = next(k for k, v in manifest['slotModules'].items() if v['tier'] == 'half')
    plan = {'theme': 'standard', 'mode': 'custom', 'items': [
        {'id': 'cover', 'module': 'cover'},
        {'id': 'rank', 'module': 'msg-count', 'source': 'msg.count::main'},
        {'id': 'pair', 'background': background, 'modules': [
            {'module': 'msg-count-half', 'source': 'msg.count::main'},
            {'module': 'time-hour-half', 'source': 'time.hour::main'}]}]}
    calls = []
    original = ai.compose_module_copies

    def provider(tasks, **config):
        calls.append([task['id'] for task in tasks])
        return {task['id']: ('这是只属于你的聊天片段，每一句话都有自己的节奏。' if task['member'] else
                            '热闹的群聊里，总有熟悉的声音在这一刻出现。') for task in tasks}

    out = ROOT / 'tools/out/ai-workspace'
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='groupreport-ai-') as directory:
        app = create_app(directory)
        snapshot = publish_review_fixture(app.state.paths, snapshot)
        plan_store.write(app.state.paths.plans, snapshot['analysisId'], plan)
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level='error'))
        ai.compose_module_copies = provider
        worker = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
        worker.start()
        for _ in range(100):
            if server.started:
                break
            time.sleep(.05)
        try:
            with sync_playwright() as pw:
                browser = browser_open(pw, '')
                page = browser.new_page(viewport={'width': 1520, 'height': 1020}, reduced_motion='reduce')
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.route('**/*qlogo.cn/**', lambda route: route.abort())
                page.add_init_script("localStorage.setItem('groupreport.settings',JSON.stringify({aiEnabled:true,apiKey:'test-only-key',aiModel:'fake-model',aiBaseUrl:'',avatarSource:'none'}))")
                report_url = f'http://127.0.0.1:{port}/api/analysis/{snapshot["analysisId"]}'
                review = page.request.get(report_url + '/text-review?limit=1').json()
                assert page.request.post(report_url + '/text-review/confirm', data={'token': review['token']}).ok
                page.goto(f'http://127.0.0.1:{port}/#/reports/{snapshot["analysisId"]}/edit')
                page.get_by_role('button', name='AI 文案', exact=True).click()
                page.get_by_role('button', name='群聊 · 逐屏编辑', exact=True).click()
                page.locator('.copy-card').nth(3).wait_for()
                page.get_by_role('button', name='一键生成所选 4 处', exact=True).click()
                page.get_by_role('button', name='采用 4 处修改', exact=True).wait_for(state='visible')
                page.screenshot(path=str(out / 'desktop-copy-panel.png'))
                page.get_by_role('button', name='采用 4 处修改', exact=True).click()
                page.get_by_text('已采用 4 处文案', exact=False).wait_for()
                page.get_by_role('button', name='关闭', exact=True).click()
                page.wait_for_function("Array.from(document.querySelectorAll('iframe')).some(f=>f.contentDocument?.querySelector('.ai-copy'))")
                page.get_by_role('button', name='撤销', exact=True).click()
                page.wait_for_function("Array.from(document.querySelectorAll('iframe.is-front')).some(f=>f.contentDocument?.querySelector('.module')) && !Array.from(document.querySelectorAll('iframe.is-front')).some(f=>f.contentDocument?.querySelector('.ai-copy'))")
                page.get_by_role('button', name='重做', exact=True).click()
                page.wait_for_function("Array.from(document.querySelectorAll('iframe.is-front')).some(f=>f.contentDocument?.querySelector('.ai-copy'))")
                page.screenshot(path=str(out / 'desktop-editor.png'))
                assert len(calls) == 1
                page.wait_for_timeout(800)
                assert len(calls) == 1, 'Preview must never trigger model calls'
                page.reload()
                page.get_by_role('button', name='AI 文案', exact=True).click()
                page.get_by_role('button', name='群聊 · 逐屏编辑', exact=True).click()
                page.get_by_role('button', name='只选缺失或已过期', exact=True).wait_for()
                assert page.locator('.copy-card input:checked').count() == 0
                page.get_by_role('button', name='关闭', exact=True).click()
                page.get_by_role('button', name='个人报告', exact=True).click()
                page.wait_for_timeout(500)
                page.get_by_role('button', name='AI 文案', exact=True).click()
                page.locator('.copy-card').nth(7).wait_for()
                page.get_by_role('button', name='一键生成所选 8 处', exact=True).click()
                page.get_by_role('button', name='采用 8 处修改', exact=True).click()
                page.get_by_text('已采用 8 处文案', exact=False).wait_for()
                page.wait_for_timeout(900)
                saved = plan_store.read(app.state.paths.plans, snapshot['analysisId'])
                member = page.get_by_role('combobox', name='预览成员', exact=True).input_value()
                layout = expand(manifest, snapshot, saved, scope='person')
                assert layout['scenes'][0]['modules'][0]['copy']['texts'][member]
                other = next(m['pid'] for m in snapshot['roster'] if m['pid'] != member)
                page.get_by_role('combobox', name='预览成员', exact=True).select_option(other)
                page.wait_for_timeout(500)
                page.get_by_role('button', name='AI 文案', exact=True).click()
                page.locator('.copy-card').nth(7).wait_for()
                assert page.locator('.copy-card textarea').first.input_value() == ''
                page.get_by_role('button', name='关闭', exact=True).click()
                response = page.request.post(f'http://127.0.0.1:{port}/api/analysis/{snapshot["analysisId"]}/exports',
                    data={'plan': saved, 'template': 'standard', 'name': 'AI copy check'})
                assert response.ok, response.text()
                result = response.json()
                archive = Path(result['path'])
                with zipfile.ZipFile(archive) as bundle:
                    bundle.extractall(out / 'site')
                offline = browser.new_page(viewport={'width': 390, 'height': 844})
                offline_errors = []
                offline.on('pageerror', lambda error: offline_errors.append(str(error)))
                offline.goto((out / 'site/index.html').as_uri())
                offline.locator('.ai-copy').first.wait_for()
                assert 'test-only-key' not in offline.content()
                offline.locator('[data-scene]').first.screenshot(path=str(out / 'mobile-offline.png'))
                offline.locator('.personal-entry').click()
                person = next(m for m in snapshot['roster'] if m['pid'] == member)
                other_person = next(m for m in snapshot['roster'] if m['pid'] == other)
                offline.locator('.personal-search input').fill(person['name'])
                offline.get_by_role('button', name='找找我', exact=True).click()
                offline.locator('.personal-reading .ai-copy').first.wait_for()
                assert '只属于你' in offline.locator('.personal-reading .ai-copy').first.inner_text()
                offline.screenshot(path=str(out / 'mobile-personal-offline.png'))
                offline.locator('.personal-search input').fill(other_person['name'])
                offline.get_by_role('button', name='找找我', exact=True).click()
                assert offline.locator('.personal-reading .ai-copy').count() == 0
                # The default report exceeds one provider batch: exercise the whole queue.
                plan_store.write(app.state.paths.plans, snapshot['analysisId'], {'theme': 'standard'})
                page.reload()
                page.get_by_role('button', name='群聊报告', exact=True).click()
                page.get_by_role('button', name='AI 文案', exact=True).click()
                page.get_by_role('button', name='只选缺失或已过期', exact=True).wait_for()
                page.locator('.copy-card').first.wait_for()
                all_slots = page.locator('.copy-card').count()
                assert all_slots > ai.BATCH_SIZE
                page.get_by_role('button', name=f'一键生成所选 {all_slots} 处', exact=True).click()
                page.get_by_role('button', name=f'采用 {all_slots} 处修改', exact=True).wait_for()
                assert sum(len(batch) for batch in calls[2:]) == all_slots
                assert all(len(batch) <= ai.BATCH_SIZE for batch in calls)
                assert not errors and not offline_errors, [errors, offline_errors]
                browser.close()
                print(json.dumps({'providerBatches': len(calls), 'groupSlots': 4, 'personalSlots': 8,
                                  'savedReload': True, 'undoRedo': True, 'memberIsolation': True, 'offlineExport': True,
                                  'defaultReportBatchSlots': all_slots,
                                  'screenshots': str(out)}, ensure_ascii=True))
        finally:
            ai.compose_module_copies = original
            server.should_exit = True
            worker.join(timeout=5)
            listener.close()


if __name__ == '__main__':
    main()
