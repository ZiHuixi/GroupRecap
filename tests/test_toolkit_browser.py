"""Opt-in browser regression, also run on the Chromium CI job."""
import os
import re
import shutil
from io import BytesIO
from urllib.parse import quote
from zipfile import ZipFile

import pytest

from tools import theme


BROWSER = os.environ.get('GROUPREPORT_TEST_BROWSER')
pytestmark = pytest.mark.skipif(not BROWSER, reason='set GROUPREPORT_TEST_BROWSER to 1 or a Chromium path')


@pytest.fixture
def draft(tmp_path, monkeypatch):
    templates = tmp_path / 'templates'
    shutil.copytree(theme.THEMES / '_shared', templates / '_shared')
    monkeypatch.setattr(theme, 'THEMES', templates)
    monkeypatch.setattr(theme, 'WORKSHOP', templates / '_workshop')
    assert theme.main(['new', 'example']) == 0
    return theme.folder_for('example', draft=True)


def test_publish_rechecks_exact_candidate_and_preserves_previous_version(draft, capsys):
    browser = ['--browser', BROWSER] if BROWSER != '1' else []
    assert theme.main(['publish', 'example', *browser]) == 0
    output = capsys.readouterr().out
    assert '发布验收 group' in output and '发布验收 person' in output
    installed = theme.folder_for('example')
    previous = (installed / 'renderers.js').read_bytes()

    (draft / 'renderers.js').write_text("throw new Error('renderer not ready');", encoding='utf-8')
    assert theme.main(['check', 'example', '--draft']) == 0
    with pytest.raises(ValueError, match='renderer not ready'):
        theme.main(['publish', 'example', '--force', *browser])
    assert (installed / 'renderers.js').read_bytes() == previous


def test_publish_rejects_png_that_differs_from_preview(draft):
    script = draft / 'reader-ui.js'
    contents = script.read_text(encoding='utf-8')
    script.write_text(contents.replace(
        'save.href = url;',
        "save.href = URL.createObjectURL(new Blob([blob, 'different'], {type: 'image/png'}));",
    ), encoding='utf-8')
    browser = ['--browser', BROWSER] if BROWSER != '1' else []
    with pytest.raises(ValueError, match='下载的 PNG 与可见预览不是同一份文件'):
        theme.main(['publish', 'example', *browser])
    assert not (theme.THEMES / 'example').exists()


def test_starter_reader_ui_works_from_unpacked_zip(draft, tmp_path):
    from playwright.sync_api import expect, sync_playwright
    from tools.theme_reader import check_poster, check_reader_layout, verify_reader

    archive = tmp_path / 'report.zip'
    assert theme.main(['export', 'example', '--draft', '--out', str(archive)]) == 0
    site = tmp_path / 'site'
    with ZipFile(archive) as package:
        package.extractall(site)
    with sync_playwright() as pw:
        browser = theme.browser_open(pw, '' if BROWSER == '1' else BROWSER)
        try:
            page = browser.new_page(viewport={'width': 390, 'height': 844}, reduced_motion='reduce')
            page.route(re.compile(r'^https?://'), lambda route: route.abort())
            page.goto((site / 'index.html').as_uri())
            checks, errors = verify_reader(page, theme.html.read_manifest(draft), theme.load_analysis(), 'group')
            assert not errors, errors
            assert checks == {'PNG 海报': [1080, 1620], '群员选择': '通过'}
            for width, height in ((360, 780), (667, 375), (768, 1024)):
                page.set_viewport_size({'width': width, 'height': height})
                assert check_reader_layout(page, width, height, check_credit=True) == []
            credit = page.locator('[data-report-credit-project]')
            expect(credit).to_have_text('由 GroupRecap 生成 ')
            expect(credit.locator('svg.report-icon')).to_have_count(1)
            page.locator('[data-member-picker="open"]').click()
            page.locator('[data-member-picker="option"]').first.click()
            assert check_poster(page, expect) == [1080, 1620]
        finally:
            browser.close()


@pytest.mark.parametrize(('css', 'expected'), [
    ('[data-mod] {display:none !important}', '不可见或未渲染'),
    ('[data-mod] h1 {opacity:0 !important}', '没有显示修改后的文案'),
])
def test_verify_rejects_invisible_modules_or_editor_text(draft, css, expected):
    with (draft / 'style.css').open('a', encoding='utf-8') as stylesheet:
        stylesheet.write('\n' + css + '\n')
    result = theme.verify_browser(draft, theme.load_analysis(), editor=True,
                                  executable='' if BROWSER == '1' else BROWSER)
    assert any(expected in error for error in result['errors']), result


def test_standard_export_applies_module_data_settings(tmp_path):
    from playwright.sync_api import expect, sync_playwright
    from app.compose.expand import expand
    from app.deliver.analysis import render_analysis
    from app.deliver.site import site_archive
    from app.view.reader import reader

    snapshot = theme.load_analysis()
    manifest = theme.html.read_manifest(theme.THEMES / 'standard')
    # Supply the rows this control test needs regardless of the default fixture's mix.
    name_key = snapshot['roster'][0]['pid']
    members = [row['pid'] for row in snapshot['roster'][:3]]
    snapshot['measures']['person.rename']['main']['rows'] = {
        name_key: {'v': 2, 'x': {'names': ['试验昵称', '试验昵称二'], 'eligible': True}},
    }
    snapshot['measures']['meme.repeat']['main']['rows'] = {
        label: {'v': 3, 'x': {'label': label, 'senders': 3, 'members': members}}
        for label in ('先试一下', '我也来', '等我读图')
    }
    snapshot['measures']['emoji.top']['main']['rows'] = {
        emoji: {'v': 3, 'x': {'label': emoji, 'users': 3}} for emoji in ('😄', '🎮', '🐱')
    }
    contacts = reader(snapshot)['outputs']['rel.closest::personal']['rows']
    member = next(pid for pid, row in contacts.items() if len(row.get('partners', [])) > 1)
    plan = {'theme': 'standard', 'mode': 'custom', 'items': [
        {'id': 'voices', 'module': 'recap-voices', 'options': {'shownPeople': 3}},
        {'id': 'cloud', 'module': 'recap-cloud', 'options': {'wordCount': 8}},
        {'id': 'repeat', 'module': 'recap-repeat', 'options': {'exampleCount': 2}},
        {'id': 'faces', 'module': 'recap-faces', 'options': {'faceCount': 1, 'emojiCount': 2}},
        {'id': 'hidden-faces', 'module': 'recap-faces', 'options': {'showFaces': False, 'emojiCount': 2}},
        {'id': 'names', 'module': 'recap-names', 'data': {'drop': [name_key]}},
    ], 'personal': {'theme': 'standard', 'mode': 'custom', 'items': [
        {'id': 'connections', 'module': 'personal-recap.connections', 'options': {'contactsPerBatch': 1}},
    ]}}
    layout = expand(manifest, snapshot, plan)
    assert not layout['issues']
    archive, _ = site_archive(render_analysis(snapshot, layout))
    with ZipFile(BytesIO(archive)) as site:
        site.extractall(tmp_path)
    address = (tmp_path / 'index.html').as_uri()
    with sync_playwright() as pw:
        browser = theme.browser_open(pw, '' if BROWSER == '1' else BROWSER)
        try:
            page = browser.new_page(viewport={'width': 390, 'height': 844}, reduced_motion='reduce')
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(address)
            deck = page.locator('#deck')
            expect(deck.locator('.rc-voice-lane, .rc-voice-runner')).to_have_count(3)
            expect(deck.locator('.rc-word')).to_have_count(8)
            expect(deck.locator('.rc-repeat')).to_have_count(2)
            expect(deck.locator('[data-scene="faces"] .rc-face-item')).to_have_count(3)
            hidden_faces = deck.locator('[data-scene="hidden-faces"]')
            expect(hidden_faces.locator('.rc-face-item')).to_have_count(2)
            expect(hidden_faces.get_by_role('heading', name='QQ 表情')).to_have_count(0)
            expect(deck.locator('[data-mod="recap-names"]')).to_be_attached()
            expect(deck.locator('[data-mod="recap-names"] .rc-language-item')).to_have_count(0)
            page.goto(address + '#personal/' + quote(member))
            expect(page.get_by_role('main', name='个人群聊报告').locator('.pr-contact')).to_have_count(1)
            assert not errors, errors
        finally:
            browser.close()


def test_emoji_pop_reading_controls_clear_mobile_browser_toolbar(tmp_path):
    from playwright.sync_api import expect, sync_playwright
    from app.compose.expand import expand
    from app.deliver.analysis import render_analysis
    from app.deliver.site import site_archive

    snapshot = theme.load_analysis()
    manifest = theme.html.read_manifest(theme.THEMES / 'emoji-pop')
    archive, _ = site_archive(render_analysis(snapshot, expand(manifest, snapshot)))
    with ZipFile(BytesIO(archive)) as site:
        site.extractall(tmp_path)

    with sync_playwright() as pw:
        browser = theme.browser_open(pw, '' if BROWSER == '1' else BROWSER)
        try:
            page = browser.new_page(viewport={'width': 390, 'height': 658}, is_mobile=True,
                                    has_touch=True, reduced_motion='reduce')
            page.goto((tmp_path / 'index.html').as_uri())
            cover = page.locator('#deck > .scene-cover')
            opener = cover.locator('[data-member-picker="open"]')
            next_page = cover.get_by_role('button', name='下一页')
            expect(opener).to_be_visible()
            page.evaluate('document.fonts.ready')

            def check_footers(clear_height):
                issues = page.evaluate("""(clearHeight) => {
                    const scenes = [...document.querySelectorAll('#deck > .sc')];
                    return scenes.flatMap(scene => {
                        const top = scene.getBoundingClientRect().top;
                        const controls = [...scene.querySelectorAll('.page-footer :is(button, a), .cover-personal-btn')];
                        return controls.filter(control => {
                            const rect = control.getBoundingClientRect();
                            return rect.height && (rect.bottom - top > clearHeight - 4 ||
                                rect.left < 0 || rect.right > document.documentElement.clientWidth + 1);
                        }).map(control => [scene.dataset.scene, control.textContent]);
                    });
                }""", clear_height)
                assert not issues, issues

            for width, height, clear_height in ((390, 658, 658), (390, 798, 718), (320, 510, 510)):
                page.set_viewport_size({'width': width, 'height': height})
                # Headless browsers have no floating toolbar. Simulate a dynamic
                # viewport that includes the toolbar area and a smaller safe height.
                page.evaluate("""([height, clearHeight]) => {
                    const style = document.documentElement.style;
                    if (height !== clearHeight) style.setProperty('--report-stable-height', clearHeight + 'px');
                    else style.removeProperty('--report-stable-height');
                }""", [height, clear_height])
                check_footers(clear_height)
            for control in (opener, next_page):
                rect = control.bounding_box()
                assert rect['width'] >= 44 and rect['height'] >= 44
            assert page.evaluate('scrollY') == 0

            page.set_viewport_size({'width': 390, 'height': 658})
            opener.tap()
            dialog = page.locator('dialog[data-member-picker="dialog"][open]')
            expect(dialog).to_be_visible()
            page.keyboard.press('Escape')

            # A viewport shorter than the content should scroll the whole cover.
            page.set_viewport_size({'width': 390, 'height': 460})
            assert cover.bounding_box()['height'] > 460
            next_page.scroll_into_view_if_needed()
            expect(next_page).to_be_in_viewport(ratio=1)
            assert page.evaluate('scrollY') > 0
            next_page.tap()
            page.wait_for_function('QQ_STAGE.current() === 1')

            page.set_viewport_size({'width': 390, 'height': 658})
            page.evaluate("""() => {
                const stickers = document.querySelector('.scene-stickers');
                QQ_STAGE.goTo([...stickers.parentElement.children].indexOf(stickers), {instant:true});
            }""")
            stickers = page.locator('.scene-stickers')
            batch = stickers.get_by_role('button', name='换一批')
            expect(batch).to_be_in_viewport(ratio=1)
            result = stickers.get_by_role('button', name='找到我')
            expect(result).to_be_in_viewport(ratio=1)

            gallery = stickers.locator('.sticker-wall > .story-wall')
            tiles = gallery.locator('.sticker-print')
            tiles.last.scroll_into_view_if_needed()
            assert gallery.evaluate('(wall) => wall.scrollTop') > 0
            tiles.last.tap()
            expect(page.get_by_role('dialog')).to_be_visible()
            page.keyboard.press('Escape')
            batch.tap()
            expect(stickers.locator('.story-batch-number')).to_have_text('2 / 2')
            assert gallery.evaluate('(wall) => wall.scrollTop') == 0
            tiles.first.tap()
            expect(page.get_by_role('dialog')).to_be_visible()
            page.keyboard.press('Escape')

            # Select a member through the same controls a phone reader uses.
            result.tap()
            dialog.locator('[data-member-picker="option"]').first.tap()
            expect(stickers.get_by_role('button', name='换个人')).to_be_in_viewport(ratio=1)
            page.evaluate('QQ_STAGE.goTo(0, {instant:true})')
            opener.tap()
            expect(page.locator('#deck[data-reader-member] > [data-scene]').first).to_be_visible()
            check_footers(658)
            page.set_viewport_size({'width': 320, 'height': 510})
            check_footers(510)
            page.locator('#deck > [data-scene]').first.get_by_role('button', name='下一页').tap()
            page.wait_for_function('QQ_STAGE.current() === 1')
        finally:
            browser.close()


def test_standard_mobile_paging_tracks_viewport_and_personal_route(tmp_path):
    from playwright.sync_api import expect, sync_playwright

    preview = tmp_path / 'standard.html'
    assert theme.main(['render', 'standard', '--out', str(preview)]) == 0
    with sync_playwright() as pw:
        browser = theme.browser_open(pw, '' if BROWSER == '1' else BROWSER)
        try:
            page = browser.new_page(viewport={'width': 360, 'height': 960},
                                    is_mobile=True, has_touch=True)
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(preview.as_uri())
            scenes = page.locator('#deck > .sc')
            expect(scenes.first).to_have_attribute('data-entrance', 'ready')

            touch = page.context.new_cdp_session(page)
            touch.send('Input.dispatchTouchEvent', {
                'type': 'touchStart', 'touchPoints': [{'x': 180, 'y': 650}],
            })
            for y in (643, 625, 600, 540):
                touch.send('Input.dispatchTouchEvent', {
                    'type': 'touchMove', 'touchPoints': [{'x': 180, 'y': y}],
                })
            touch.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
            page.wait_for_function("""() => QQ_STAGE.current() === 1 &&
                Math.abs(document.querySelectorAll('#deck > .sc')[1].getBoundingClientRect().top) < 2 &&
                !document.querySelector('.rc-flight-layer')""")
            assert page.evaluate('QQ_RECAP_MOTION.sharedKeys().length') > 0
            expect(page.locator('[data-recap-flight]')).to_have_count(0)

            # The final scene needs its own viewport height to reach the same anchor.
            scenes.nth(1).locator('.rc-index-open').click()
            page.locator('.rc-index-row').last.click()
            expect(scenes.last).to_have_attribute('data-entrance', 'ready')
            assert abs(scenes.last.bounding_box()['y']) < 2

            page.evaluate('STANDARD_PERSONAL.open(QQ_STAGE.data.roster[0].pid)')
            personal = page.locator('.personal-reading > .pr-sc')
            expect(personal.first).to_be_visible()
            toolbar = page.locator('.personal-toolbar')
            personal.nth(1).evaluate("(scene) => scene.scrollIntoView({block:'start'})")
            expect(personal.nth(1)).to_have_attribute('data-entrance', 'ready')
            page.set_viewport_size({'width': 667, 'height': 375})
            page.wait_for_function("""() => {
                const scene = document.querySelectorAll('.personal-reading > .pr-sc')[1];
                const toolbar = document.querySelector('.personal-toolbar');
                return Math.abs(scene.getBoundingClientRect().top - toolbar.getBoundingClientRect().bottom) < 2;
            }""")
            assert personal.nth(1).bounding_box()['width'] >= 319
            toolbar.get_by_role('button', name='返回群聊 Recap').click()
            page.wait_for_function("""() => {
                const scene = document.querySelector('#deck > .sc:last-child');
                return scene.getClientRects().length && Math.abs(scene.getBoundingClientRect().top) < 2;
            }""")

            page.set_viewport_size({'width': 320, 'height': 568})
            page.emulate_media(reduced_motion='reduce')
            page.evaluate('QQ_STAGE.goTo(0, {instant:true})')
            first = scenes.first.bounding_box()
            assert first['width'] >= 319 and first['height'] > 568
            page.mouse.move(160, 300)
            page.mouse.wheel(0, 70)
            page.wait_for_function('scrollY >= 60')
            assert page.evaluate('QQ_STAGE.current()') == 0
            assert not errors, errors
        finally:
            browser.close()
