"""Verify animated recap content stays visible in editing, thumbnails and trial reading."""
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import uvicorn
from playwright.sync_api import sync_playwright, expect
from app.server import create_app
from tools.theme import browser_open
from tests._helpers import publish_review_fixture


def main():
    snapshot = json.loads((ROOT / 'templates/_toolkit/dataset/analysis.json').read_text(encoding='utf8'))
    with tempfile.TemporaryDirectory(prefix='groupreport-preview-') as directory:
        app = create_app(directory)
        snapshot = publish_review_fixture(app.state.paths, snapshot)
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level='error'))
        worker = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
        worker.start()
        for _ in range(100):
            if server.started:
                break
            time.sleep(.05)
        try:
            with sync_playwright() as pw:
                browser = browser_open(pw, '')
                page = browser.new_page(viewport={'width': 1520, 'height': 1020}, reduced_motion='no-preference')
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.route('**/*qlogo.cn/**', lambda route: route.abort())
                review=page.request.get(f'http://127.0.0.1:{port}/api/analysis/'+snapshot['analysisId']+'/text-review').json()
                page.request.post(f'http://127.0.0.1:{port}/api/analysis/'+snapshot['analysisId']+'/text-review/confirm',data={'token':review['token']})
                plan = {'theme': 'standard', 'mode': 'default', 'overrides': {}}
                assert page.request.put(f'http://127.0.0.1:{port}/api/plans/{snapshot["analysisId"]}', data={'plan': plan}).ok
                page.goto(f'http://127.0.0.1:{port}/#/reports/{snapshot["analysisId"]}/edit')
                frame = page.frame_locator('iframe.pe-frame.is-front')

                def check_scenes(label):
                    expect(frame.locator('html')).to_have_attribute('data-editor-motion', 'static', timeout=30000)
                    buttons = page.locator('.outline-screen')
                    count = buttons.count()
                    assert count > 0
                    for i in range(count):
                        buttons.nth(i).click()
                        stories = frame.locator('[data-scene]:visible > .rc-story, [data-scene]:visible .pr-story')
                        expect(stories).to_have_count(1)
                        expect(stories).to_have_css('opacity', '1')
                    print(f'{label}: {count} scenes visible')

                check_scenes('group editing')
                page.get_by_role('button', name='连续总览', exact=True).click()
                for story in frame.locator('.rc-story').all():
                    expect(story).to_have_css('opacity', '1')
                page.get_by_role('button', name='返回当前屏', exact=True).click()
                page.get_by_role('button', name='放大预览', exact=True).click()
                large = page.get_by_role('dialog', name='放大预览', exact=True)
                thumbnail = large.frame_locator('iframe')
                expect(thumbnail.locator('html')).to_have_attribute('data-editor-motion', 'static')
                expect(thumbnail.locator('[data-scene]:visible > .rc-story')).to_have_css('opacity', '1')
                large.get_by_role('button', name='关闭', exact=True).click()
                page.get_by_role('button', name='交互试读', exact=True).click()
                expect(frame.locator('html')).to_have_attribute('data-editor-motion', 'interactive', timeout=30000)
                assert frame.locator('body').evaluate('''() => {
                    const scene=document.querySelector('.recap-sc');
                    QQ_RECAP.enter(scene);
                    return scene.getAnimations({subtree:true}).length > 0;
                }'''), 'Trial reading must retain entrance animations'
                page.get_by_role('button', name='返回编辑', exact=True).click()
                check_scenes('group after trial reading')
                page.get_by_role('button', name='个人报告', exact=True).click()
                expect(frame.locator('.pr-story').first).to_be_attached(timeout=30000)
                check_scenes('personal editing')
                assert not errors, errors
                output = ROOT / 'tools/out/preview-motion.png'
                output.parent.mkdir(exist_ok=True)
                page.screenshot(path=str(output))
                browser.close()
                print('Preview motion browser checks passed')
        finally:
            server.should_exit = True
            worker.join(10)


if __name__ == '__main__':
    main()
