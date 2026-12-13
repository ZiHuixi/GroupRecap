"""Verify the actual exported site over file:// and a static HTTP subdirectory."""
from __future__ import annotations

import argparse
from copy import deepcopy
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread
import time
from urllib.parse import quote
import zipfile
import io

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.theme import browser_open, load_analysis, preview_avatars
from app.compose.expand import expand
from app.declare.registry import ITEMS_BY_ID
from app.declare.privacy import schemas_for_analysis
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.privacy import PrivacyPolicy
from app.declare.avatars import REMOTE_AVATAR
from app.deliver.html import read_manifest
from app.deliver.analysis import render_analysis
from app.deliver.sample import render_sample
from app.deliver.site import site_archive


def scale_synthetic(snapshot, size):
    """Repeat valid synthetic rows to exercise reader/transport size, not algorithm quality."""
    snapshot = deepcopy(snapshot)
    original = snapshot['roster'][:]
    for index in range(len(original), size):
        row = deepcopy(original[index % len(original)])
        row.update(pid=f'scale{index}', address=f'scale{index}', name=f'规模测试成员{index}')
        snapshot['roster'].append(row)
    for item_id, outputs in snapshot['measures'].items():
        for output_id, measure in outputs.items():
            if ITEMS_BY_ID[item_id].outputs[output_id].subject != 'person':
                continue
            rows = measure.get('rows', {})
            for index in range(len(original), size):
                sample = rows.get(original[index % len(original)]['pid'])
                if sample is not None:
                    rows[f'scale{index}'] = deepcopy(sample)
    snapshot['group']['name'] = '合成数据规模测试'
    return snapshot


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def check_poster(page, trigger, address):
    trigger.evaluate('button => button.click()')
    dialog = page.locator('.rc-poster-dialog[open]')
    save = dialog.get_by_role('link', name='保存 PNG 海报')
    dialog.locator('.rc-poster-save[href^="blob:"]').wait_for()
    # Compare the PNG pixels with the expected QR matrix, or with a blank local corner.
    assert dialog.locator('img').evaluate('''async (image, url) => {
        await image.decode();
        const canvas = document.createElement('canvas');
        canvas.width = image.naturalWidth; canvas.height = image.naturalHeight;
        const ctx = canvas.getContext('2d'); ctx.drawImage(image, 0, 0);
        if (!url) {
            return ctx.getImageData(738, 1318, 270, 270).data.every(value => value === 255);
        }
        const code = qrcode(0, 'M');
        qrcode.stringToBytes = qrcode.stringToBytesFuncs['UTF-8'];
        code.addData(url, 'Byte'); code.make();
        const count = code.getModuleCount(), cell = Math.floor(270 / (count + 8));
        const offset = Math.round((270 - (count + 8) * cell) / 2) + 4 * cell;
        for (let y = 0; y < count; y++) for (let x = 0; x < count; x++) {
            const pixel = ctx.getImageData(738 + offset + x * cell, 1318 + offset + y * cell, 1, 1).data;
            if (code.isDark(y, x) !== (pixel[0] < 128)) return false;
        }
        return true;
    }''', address)
    with page.expect_download() as pending:
        save.click()
    assert pending.value.path().read_bytes().startswith(b'\x89PNG\r\n\x1a\n')
    dialog.get_by_role('button', name='关闭', exact=True).click()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--analysis', default='')
    parser.add_argument('--avatars', default='')
    parser.add_argument('--browser', default='')
    parser.add_argument('--stress-members', type=int, default=0)
    parser.add_argument('--out', default=str(ROOT / 'tools/out/site-check.json'))
    args = parser.parse_args()
    snapshot = load_analysis(args.analysis)
    if args.stress_members:
        if args.analysis or args.avatars:
            raise ValueError('规模扩展仅用于内置合成样例')
        snapshot = scale_synthetic(snapshot, args.stress_members)
    manifest = read_manifest(ROOT / 'templates/standard')
    layout = expand(manifest, snapshot)
    started = time.perf_counter()
    archive, info = site_archive(render_analysis(snapshot, layout, avatars=preview_avatars(snapshot, args.avatars)))
    result = dict(info, zipBytes=len(archive), members=len(snapshot['roster']),
                  buildSeconds=round(time.perf_counter() - started, 3), checks=[])
    from playwright.sync_api import sync_playwright
    with tempfile.TemporaryDirectory(prefix='group-report-site-') as tmp:
        root = Path(tmp)
        site = root / 'nested/report'
        site.mkdir(parents=True)
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            bundle.extractall(site)
        server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(root)))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = browser_open(pw, args.browser)
                try:
                    http_url = f'http://127.0.0.1:{server.server_port}/nested/report/index.html'
                    local_origin = f'http://127.0.0.1:{server.server_port}'
                    public_origin = 'https://recap.example.test'
                    hosted_url = http_url.replace(local_origin, public_origin) + '?ref=%E5%8F%91%E5%B8%83'
                    for transport, url in [('file', (site / 'index.html').as_uri()), ('http-subdirectory', http_url), ('hosted', hosted_url)]:
                        viewports = [(390, 844)] if transport == 'hosted' else [(390, 844), (1440, 1000)]
                        for width, height in viewports:
                            page = browser.new_page(viewport={'width': width, 'height': height}, reduced_motion='reduce')
                            page.route(public_origin + '/**', lambda route: route.fulfill(
                                response=route.fetch(url=route.request.url.replace(public_origin, local_origin))))
                            errors, external = [], []
                            page.on('pageerror', lambda error: errors.append(str(error)))
                            page.on('request', lambda request: external.append(request.url)
                                    if request.url.startswith(('http:', 'https:')) and not REMOTE_AVATAR.fullmatch(request.url) and not request.url.startswith((local_origin + '/', public_origin + '/')) else None)
                            opened = time.perf_counter()
                            page.goto(url)
                            page.wait_for_selector('#deck [data-scene]')
                            page.wait_for_function('document.getElementById("report-loading").hidden')
                            assert page.locator('#deck [data-scene]').count() == len(layout['scenes'])
                            first = page.locator('#deck [data-scene]').first
                            if transport == 'file' and width == 390 and not args.analysis:
                                check_poster(page, first.get_by_role('button', name='群聊海报'), '')
                                assert page.evaluate("""() => {
                                    const rows = [{text:'夜宵', value:3, senders:2},
                                      {text:'吃夜宵', value:3, senders:2}, {text:'夜宵', value:2, senders:2}];
                                    const {highlights, variants} = QQ_UTIL.phraseHighlights(rows);
                                    return highlights[0] === rows[1] && highlights[1] === rows[2] &&
                                      variants[0] === rows[0] && rows[0].value === 3;
                                }""")
                            first.get_by_role('button', name='下一页', exact=True).click()
                            page.wait_for_function('QQ_STAGE.current() === 1')
                            second = page.locator('#deck [data-scene]').nth(1)
                            second.get_by_role('button', name='上一页', exact=True).click()
                            page.wait_for_function('QQ_STAGE.current() === 0')
                            first.locator('.rc-index-open').click()
                            directory = page.get_by_role('dialog', name='回顾目录')
                            assert directory.locator('.rc-index-row').count() == len(layout['scenes'])
                            directory.locator('.rc-index-row').last.click()
                            page.wait_for_function('end => QQ_STAGE.current() === end', arg=len(layout['scenes']) - 1)
                            test_posters = width == 1440 or transport == 'hosted'
                            if test_posters:
                                check_poster(page, page.locator('.rc-share-poster'), url if transport == 'hosted' else '')
                            page.get_by_role('button', name='看看我的', exact=True).click()
                            who = snapshot['roster'][-1]
                            finder = page.get_by_role('dialog', name='找到自己')
                            finder.get_by_role('searchbox').fill(who['address'] if snapshot['addressing'] == 'uin' else who['name'])
                            finder.get_by_role('button', name='查找', exact=True).click()
                            page.wait_for_function('pid => STANDARD_PERSONAL.viewing() === pid', arg=who['pid'])
                            personal = page.get_by_role('main', name='个人群聊报告')
                            assert personal.locator('.pr-name-button, .pr-name-static').inner_text().strip() == who['name']
                            actual = personal.locator('[data-scene]').evaluate_all('nodes => nodes.map(node => node.dataset.scene)')
                            expected = page.evaluate('pid => QQ_STAGE.personalScenes(pid).map(scene => scene.id)', who['pid'])
                            assert actual == expected and actual
                            assert not personal.locator('dialog').count()
                            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
                            bad = personal.evaluate("el=>Array.from(el.querySelectorAll('[data-scene]')).filter(p=>p.scrollHeight>p.clientHeight+2||p.scrollWidth>p.clientWidth+2).map(p=>p.dataset.scene)")
                            assert not bad, bad
                            if test_posters:
                                check_poster(page, personal.locator('.pr-poster-open').first, url if transport == 'hosted' else '')
                                result.setdefault('posterChecks', []).append(transport)
                                if transport == 'hosted':
                                    page.goto(url + '#personal/' + quote(who['pid'], safe="!~*'()"))
                                    page.wait_for_function('pid => STANDARD_PERSONAL.viewing() === pid', arg=who['pid'])
                            if args.avatars:
                                if page.evaluate('Object.keys(__REPORT_DATA__.avatars).length'):
                                    personal.get_by_role('button', name='浏览成员', exact=True).click()
                                    switcher = page.get_by_role('dialog', name='换位群友')
                                    switcher.get_by_role('searchbox').fill(snapshot['roster'][0]['address'])
                                    switcher.get_by_role('button', name='查找', exact=True).click()
                                    page.wait_for_function('pid => STANDARD_PERSONAL.viewing() === pid', arg=snapshot['roster'][0]['pid'])
                                    img = personal.locator('.pr-ident img').first
                                    assert img.count(), 'Provided avatars must render an actual image'
                                    img.scroll_into_view_if_needed()
                                    page.wait_for_function('document.querySelector(".pr-ident img").naturalWidth>0')
                            personal.get_by_role('button', name='返回群聊 Recap').click()
                            page.wait_for_function('!document.body.classList.contains("personal-route")')
                            assert not external and not errors, (external, errors)
                            result['checks'].append({'transport': transport,
                                                     'width': width, 'readSeconds': round(time.perf_counter() - opened, 3)})
                            page.close()
                    private = apply_analysis_privacy(
                        snapshot, PrivacyPolicy.custom(['personal_entry', 'excerpts']), schemas_for_analysis(snapshot))
                    private_report = root / 'private.html'
                    renderer = render_analysis if args.analysis else render_sample
                    private_report.write_text(renderer(private, expand(manifest, private), root=None, avatars=None),
                                              encoding='utf-8')
                    page = browser.new_page(reduced_motion='reduce')
                    page.goto(private_report.as_uri() + '#personal/' + quote(snapshot['roster'][0]['pid']))
                    page.wait_for_selector('#deck [data-scene]')
                    if not args.analysis:
                        assert page.evaluate('!!__REPORT_DATA__.group.avatarUrl')
                        repeats = page.locator('.rc-repeat')
                        assert repeats.count() and not repeats.locator('blockquote[data-recap-key]').count()
                        assert not page.locator('.rc-repeat[role="button"]').count()
                        assert '人接力' in repeats.first.inner_text()
                        assert all('sha256:' not in text for text in repeats.all_inner_texts())
                        cover = page.locator('.rc-page-cover')
                        assert not cover.locator('.rc-group-avatar').count()
                        assert cover.locator('.rc-group-name + .rc-cover-recap').count() == 1
                    assert not page.locator('.rc-self-open,.personal-entry,.pr-poster-open,main.personal-page').count()
                    assert page.evaluate('!__REPORT_DATA__.reader && !__REPORT_DATA__.personalLayout')
                    page.close()
                    # A missing first chunk must be diagnosed even if later chunks loaded.
                    (site / 'report-001.js').unlink()
                    page = browser.new_page()
                    page.goto(http_url)
                    page.wait_for_function('document.getElementById("report-loading").textContent.includes("资源缺失")')
                    result['missingChunkDiagnosed'] = True
                    page.close()
                finally:
                    browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
