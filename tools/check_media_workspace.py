"""Check live editor media updates, local settings and animated offline gallery."""
import json
from hashlib import md5
from io import BytesIO
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image
from playwright.sync_api import expect, sync_playwright
import uvicorn

from app.compose.expand import expand
from app.deliver.analysis import render_analysis
from app.deliver.html import read_manifest
from app.infra import asset_store, log, plan_store
from app.media import store
from app.media.images import prepare
from app.server import create_app
from tools.theme import browser_open
from tests._helpers import publish_review_fixture


def main():
    snapshot = json.loads((ROOT / 'templates/_toolkit/dataset/analysis.json').read_text(encoding='utf8'))
    personal_images = [dict(md5=md5(f'scheme-{i}'.encode()).hexdigest(), count=10-i) for i in range(10)]
    for cell in snapshot['measures']['pack.top']['personal']['rows'].values():
        if cell.get('x', {}).get('top'):
            cell['x'].update(md5=personal_images[0]['md5'], top=personal_images, distinct=10, total=55)
    manifest = read_manifest(ROOT / 'templates/standard')
    plan = dict(theme='standard', mode='custom', items=[
        dict(id='pictures', module='pack-top', source='pack.top::main', options=dict(visibleCount=10))])
    group = expand(manifest, snapshot, plan)
    personal = expand(manifest, snapshot, plan, scope='person')
    out = ROOT / 'tools/out/media-workspace'
    out.mkdir(parents=True, exist_ok=True)
    log.setup()  # Keep the temporary workspace free of open log files on Windows.
    with tempfile.TemporaryDirectory(prefix='groupreport-media-') as directory:
        app = create_app(directory)
        snapshot = publish_review_fixture(app.state.paths, snapshot)
        plan_store.write(app.state.paths.plans, snapshot['analysisId'], plan)
        raw = BytesIO()
        frames = [Image.new('RGB', (64, 64), color) for color in ('#4567dd', '#eb8759', '#7abb9c')]
        frames[0].save(raw, format='GIF', save_all=True, append_images=frames[1:], duration=[120, 160, 120], loop=0)
        data, info = prepare(raw.getvalue())
        asset = asset_store.publish(app.state.paths.assets, snapshot['provenance'].get('uploadId', snapshot['analysisId']), data)

        def fetch_fixture(paths, snapshot, group, personal, options, export, job, *, budget=None):
            keys = store.selection(paths, snapshot, group, personal, budget=budget)['selected']
            store.save(paths, snapshot['analysisId'], dict(options=options, assets={
                key: dict(status='ready', resourceId=asset, edge=options['edge'], bytes=len(data),
                          evidence='synthetic-test', **info)
                for key in keys}))
            return dict(ready=len(keys), requested=len(keys))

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
            with patch.object(store, 'fetch_to_target', fetch_fixture), sync_playwright() as pw:
                browser = browser_open(pw)
                page = browser.new_page(viewport=dict(width=1520, height=1020), reduced_motion='reduce')
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.route('**/*qlogo.cn/**', lambda route: route.abort())
                report_url = f'http://127.0.0.1:{port}/api/analysis/{snapshot["analysisId"]}'
                review = page.request.get(report_url + '/text-review?limit=1').json()
                assert page.request.post(report_url + '/text-review/confirm', data={'token': review['token']}).ok
                page.goto(f'http://127.0.0.1:{port}/#/reports/{snapshot["analysisId"]}/edit')
                preview = page.frame_locator('iframe.pe-frame.is-front')
                expect(preview.locator('.sticker-card').first).to_be_visible(timeout=30_000)
                expect(preview.locator('.sticker-card img')).to_have_count(0)
                with page.expect_response('**/media/manifest', timeout=30_000) as media_response:
                    page.get_by_role('button', name='报告素材', exact=True).click()
                assert media_response.value.ok, media_response.value.text()
                expect(page.get_by_role('radio', name='均衡', exact=True)).to_be_checked()
                expect(page.get_by_role('radio', name='仅群聊', exact=True)).to_be_visible()
                expect(page.get_by_role('radio', name='基础', exact=True)).to_be_visible()
                expect(page.get_by_role('radio', name='丰富', exact=True)).to_be_visible()
                expect(page.get_by_text('素材容量上限', exact=False)).to_be_visible()
                page.screenshot(path=str(out / 'desktop-schemes.png'))
                page.set_viewport_size(dict(width=390, height=844))
                expect(page.get_by_role('radio', name='丰富', exact=True)).to_be_visible()
                assert page.locator('.media-body').evaluate('(el) => el.scrollWidth <= el.clientWidth')
                assert page.locator('.scheme-card').evaluate_all(
                    '(cards) => cards.every(card => card.getBoundingClientRect().right <= innerWidth)')
                page.screenshot(path=str(out / 'mobile-schemes.png'))
                page.set_viewport_size(dict(width=1520, height=1020))

                page.get_by_role('radio', name='丰富', exact=True).check()
                expect(page.get_by_role('button', name='获取素材', exact=True)).to_be_disabled()
                with page.expect_response('**/media/manifest', timeout=30_000) as applied:
                    page.get_by_role('button', name='应用方案', exact=True).click()
                assert applied.value.json()['options']['personalTop'] == 4
                page.get_by_role('radio', name='自定义', exact=True).check()
                expect(page.get_by_role('spinbutton', name='每人最多几张')).to_have_attribute('max', '4')
                page.get_by_label('个人页配图范围').select_option('top')
                page.get_by_role('spinbutton', name='前几名').fill('10')
                with page.expect_response('**/media/manifest', timeout=30_000) as scoped:
                    page.get_by_role('button', name='应用方案', exact=True).click()
                assert scoped.value.json()['options']['memberValue'] == 10
                page.get_by_role('spinbutton', name='每人最多几张').fill('0')
                page.get_by_label('图片最长边').select_option('192')
                expect(page.get_by_text('应用后计算张数和体积', exact=True)).to_be_visible()
                with page.expect_response('**/media/manifest', timeout=30_000) as custom:
                    page.get_by_role('button', name='应用方案', exact=True).click()
                custom_manifest = custom.value.json()
                assert custom_manifest['options'] == {'personalTop':0, 'edge':192, 'memberScope':'all', 'memberValue':1}
                expect(page.get_by_role('radio', name='自定义', exact=True)).to_be_checked()
                page.get_by_role('button', name='获取素材', exact=True).click()
                page.locator('.media-grid img').first.wait_for()
                expect(page.locator('#media-scheme-1')).not_to_contain_text('约')
                page.screenshot(path=str(out / 'desktop-media.png'))
                assert page.locator('.media-grid img').count() == len(custom_manifest['selected'])
                page.get_by_role('button', name='返回版式编辑', exact=True).click()
                expect(preview.locator('.sticker-card img').first).to_be_visible()
                page.wait_for_function(
                    """() => document.querySelector('iframe.pe-frame.is-front')?.contentDocument
                        .querySelector('.sticker-card img')?.naturalWidth > 0""")
                document = render_analysis(snapshot, group, media=store.bundle(app.state.paths, snapshot, group, personal))
                (out / 'synthetic-gallery.html').write_text(document, encoding='utf8')
                offline = browser.new_page(viewport=dict(width=390, height=844), reduced_motion='reduce')
                offline.on('pageerror', lambda error: errors.append(str(error)))
                offline.route('**/*qlogo.cn/**', lambda route: route.abort())
                offline.goto((out / 'synthetic-gallery.html').as_uri())
                offline.locator('.sticker-card img').first.wait_for()
                offline.screenshot(path=str(out / 'mobile-gallery.png'))
                offline.locator('.sticker-card').first.click()
                offline.locator('.sticker-dialog[open]').wait_for()
                offline.screenshot(path=str(out / 'mobile-detail.png'))
                assert not errors, errors
                browser.close()
                print(json.dumps(dict(selected=len(custom_manifest['selected']), errors=errors, screenshots=str(out)), ensure_ascii=False))
        finally:
            server.should_exit = True
            worker.join(timeout=10)


if __name__ == '__main__':
    main()
