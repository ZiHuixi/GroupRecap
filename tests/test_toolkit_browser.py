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


def test_paged_verify_checks_short_screens_and_blocks_publication(draft, tmp_path, monkeypatch):
    entry = draft / 'index.html'
    entry.write_text(entry.read_text(encoding='utf-8').replace(
        'data-report-reader', 'data-report-reader data-report-reading="paged" '
        'data-report-paged-viewports="390x844 390x658"', 1), encoding='utf-8')
    script = draft / 'renderers.js'
    script.write_text(script.read_text(encoding='utf-8').replace('var footer=E(', """
      if (index === 1) {
        page.dataset.verifyRequired = 'example-region';
        const region = E('div', 'verify-fixture', '同屏区域');
        region.dataset.verifyRegion = 'example-region';
        const column = E('div', 'verify-column');
        column.dataset.verifyWidth = 'body';
        const cropped = E('div', 'verify-cropped', '这行正文应完整显示');
        const nested = E('div', 'verify-nested');
        A(nested, E('div', 'verify-tall', '这块不能滚动'));
        const button = E('button', 'verify-button', '切换');
        button.dataset.verifyState = 'alternate';
        button.onclick = () => region.remove();
        A(page, region); A(page, column); A(page, cropped); A(page, nested); A(page, button);
      }
      var footer=E(""", 1), encoding='utf-8')
    with (draft / 'style.css').open('a', encoding='utf-8') as stylesheet:
        stylesheet.write('''
.verify-column { width: 90%; height: 1px; }
@media (max-height: 700px) {
  .verify-column { width: 60%; }
  .verify-cropped { height: 4px; flex: none; overflow: hidden; }
  .verify-nested { height: 26px; flex: none; overflow: auto; }
  .verify-tall { height: 100px; }
}
''')
    browser = '' if BROWSER == '1' else BROWSER
    report = theme.verify_browser(draft, theme.load_analysis(), executable=browser,
                                  failure_shots=tmp_path / 'screenshots')
    profiles = {check['height']: check['paging'] for check in report['checks'] if 'paging' in check}
    assert set(profiles) == {658, 844}
    assert profiles[658]['scenes'] >= 2
    issues = profiles[658]['issues']
    assert any(issue['code'] == 'text-clipped' and issue['element'] == 'div.verify-cropped' for issue in issues)
    assert any(issue['code'] == 'nested-scroll' and issue['element'] == 'div.verify-nested' for issue in issues)
    assert any(issue['code'] == 'width-changed' and issue['element'] == 'column:body' for issue in issues)
    assert any(issue['code'] == 'required-region' and issue['state'] == 'alternate' for issue in issues)
    assert all(issue['scene'] for issue in issues)
    assert not any(issue['code'] in {'wheel-paging', 'touch-paging'}
                   for profile in profiles.values() for issue in profile['issues'])
    assert list((tmp_path / 'screenshots' / 'batch-0').glob('390x658-*.png'))

    monkeypatch.setattr(theme, 'ROOT', tmp_path)
    with pytest.raises(ValueError, match='同屏必留区缺失'):
        theme.main(['publish', 'example', *(['--browser', browser] if browser else [])])
    assert not (theme.THEMES / 'example').exists()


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
        **{person['pid']: {'v': 3, 'x': {'names': ['甲名', '乙名', '丙名'], 'eligible': True}}
           for person in snapshot['roster'][1:9]},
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
        {'id': 'names', 'module': 'recap-names', 'options': {'displayLimit': 0}},
        {'id': 'names-one', 'module': 'recap-names', 'options': {'displayLimit': 1}},
        {'id': 'names-empty', 'module': 'recap-names', 'options': {'minimumNames': 4}},
        {'id': 'names-relaxed', 'module': 'recap-names', 'options': {'minimumNames': 2, 'displayLimit': 0}},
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
            voices = deck.locator('[data-scene="voices"]')
            expect(voices.get_by_role('button', name='换一批')).to_have_count(0)
            voices.get_by_role('button', name='查看发言榜').click()
            assert page.locator('dialog[open] .rc-rank-row').count() > 3
            page.locator('dialog[open]').get_by_role('button', name='关闭').click()
            expect(deck.locator('.rc-word')).to_have_count(8)
            expect(deck.locator('.rc-repeat')).to_have_count(2)
            expect(deck.locator('[data-scene="faces"] .rc-face-item')).to_have_count(3)
            hidden_faces = deck.locator('[data-scene="hidden-faces"]')
            expect(hidden_faces.locator('.rc-face-item')).to_have_count(2)
            expect(hidden_faces.get_by_role('heading', name='QQ 表情')).to_have_count(0)
            names = deck.locator('[data-scene="names"]')
            expect(names.locator('.rc-language-item')).to_have_count(6)
            page.evaluate('QQ_STAGE.goTo(5, {instant:true})')
            names.get_by_role('button', name='换一批').click()
            expect(names.locator('.rc-language-item')).to_have_count(2)
            single = deck.locator('[data-scene="names-one"]')
            expect(single.locator('.rc-language-item')).to_have_count(1)
            expect(single.get_by_role('button', name='换一批')).to_have_count(0)
            expect(deck.locator('[data-scene="names-empty"] .rc-language-item')).to_have_count(0)
            relaxed = deck.locator('[data-scene="names-relaxed"]')
            page.evaluate('QQ_STAGE.goTo(8, {instant:true})')
            relaxed.get_by_role('button', name='换一批').click()
            expect(relaxed.locator('.rc-language-item')).to_have_count(3)
            page.goto(address + '#personal/' + quote(member))
            contact = page.get_by_role('main', name='个人群聊报告').locator('.pr-contact')
            expect(contact).to_have_count(1)
            partner = contacts[member]['partners'][0]
            expect(contact.locator('.pr-contact-direction')).to_have_text(
                f"发 {partner['sent']} · 收 {partner['received']}")
            assert not errors, errors
        finally:
            browser.close()


@pytest.mark.parametrize('engine', ['chromium', pytest.param('webkit', marks=pytest.mark.skipif(
    not os.environ.get('GROUPREPORT_TEST_WEBKIT'), reason='set GROUPREPORT_TEST_WEBKIT=1 to also test WebKit',
))])
def test_emoji_pop_reading_paginates_by_input_and_fits_visual_viewport(tmp_path, engine):
    from base64 import b64encode

    from playwright.sync_api import expect, sync_playwright
    from app.compose.expand import expand
    from app.deliver.analysis import render_analysis
    from app.deliver.site import site_archive

    snapshot = theme.load_analysis()
    manifest = theme.html.read_manifest(theme.THEMES / 'emoji-pop')
    # Exercise pagination with all fixture rows, independent of the source's default display cap.
    plan = {'theme': manifest['id'], 'overrides': {'stickers': {'options': {'visibleCount': 0}}}}
    layout = expand(manifest, snapshot, plan)
    sticker_scene = next(scene for scene in layout['scenes'] if scene['id'] == 'stickers')
    sticker_rows = sticker_scene['modules'][0]['payload']['rows']
    assert len(sticker_rows) == len(snapshot['measures']['pack.top']['main']['rows'])
    expected_ranks = [f"{row['rank']:02d}" for row in sticker_rows]
    assert len(set(expected_ranks)) < len(expected_ranks)  # This fixture includes ties.
    # Pick a fixture member with all three expression types and supply offline artwork.
    member = snapshot['roster'][1]['pid']
    picture = snapshot['measures']['pack.top']['personal']['rows'][member]['x']['top'][0]
    art = theme.THEMES / 'emoji-pop/assets/emoji/popcorn.png'
    image = 'data:image/png;base64,' + b64encode(art.read_bytes()).decode('ascii')
    media = {'images': {picture['md5']: image}, 'personal': {member: [picture]}, 'summary': {}}
    archive, _ = site_archive(render_analysis(snapshot, layout, media=media))
    with ZipFile(BytesIO(archive)) as site:
        site.extractall(tmp_path)

    with sync_playwright() as pw:
        browser = theme.browser_open(pw, BROWSER if engine == 'chromium' and BROWSER != '1' else '', engine=engine)
        try:
            page = browser.new_page(viewport={'width': 390, 'height': 800}, is_mobile=True,
                                    has_touch=True, reduced_motion='reduce')
            # Browser chrome isn't present in Playwright. Vary the reported visual
            # height independently of the layout viewport to simulate its resize events.
            page.add_init_script("""(() => {
                window.testVisualHeight = 658;
                Object.defineProperty(visualViewport, 'height', {get: () => window.testVisualHeight});
                document.addEventListener('DOMContentLoaded', () => {
                    document.documentElement.style.setProperty('--report-stable-height', '422px');
                }, {once: true});
            })();""")
            page.goto((tmp_path / 'index.html').as_uri())
            cover = page.locator('#deck > .scene-cover')
            opener = cover.locator('[data-member-picker="open"]')
            expect(opener).to_be_visible()
            page.evaluate('document.fonts.ready')

            def set_visual_height(height):
                page.evaluate("""height => {
                    window.testVisualHeight = height;
                    visualViewport.dispatchEvent(new Event('resize'));
                }""", height)
                page.wait_for_function("""height => document.documentElement.style
                    .getPropertyValue('--report-reading-height') === `${height}px`""", arg=height)

            def check_scenes(height, count=31):
                expect(page.locator('#deck > [data-scene]')).to_have_count(count)
                issues = page.evaluate("""height => {
                    return [...document.querySelectorAll('#deck > .sc')].flatMap(scene => {
                        const story = scene.querySelector('.story');
                        const footer = scene.querySelector('.page-footer');
                        const bounds = scene.getBoundingClientRect();
                        const footerBounds = footer.getBoundingClientRect();
                        const mode = getComputedStyle(story).overflowY;
                        const storyBounds = story.getBoundingClientRect();
                        return Math.abs(bounds.height - height) > 1 || ['auto', 'scroll', 'hidden'].includes(mode) ||
                            Math.abs(storyBounds.width - story.offsetWidth) > 1 ||
                            footerBounds.top < storyBounds.bottom - 2 ||
                            footerBounds.bottom > bounds.bottom + 1 ? [scene.dataset.scene] : [];
                    });
                }""", height)
                assert not issues, issues
                assert page.evaluate('document.documentElement.scrollWidth === document.documentElement.clientWidth')

            set_visual_height(658)
            check_scenes(658)
            assert page.evaluate('QQ_STAGE.driver') == 'paged'
            assert page.evaluate('getComputedStyle(document.documentElement).scrollSnapType') == 'none'
            page.evaluate("""() => {
                window.testTouch = (type, y) => {
                    const event = new Event(type, {bubbles: true, cancelable: true});
                    const fingers = y === undefined ? [] : [{clientX: 170, clientY: y}];
                    Object.defineProperties(event, {
                        touches: {value: ['touchstart', 'touchmove'].includes(type) ? fingers : []},
                        changedTouches: {value: fingers},
                    });
                    document.querySelector('#deck .is-active').dispatchEvent(event);
                    return event.defaultPrevented;
                };
                testTouch('touchstart', 450);
            }""")
            assert page.evaluate("testTouch('touchmove', 360)")
            assert page.evaluate('QQ_STAGE.current()') == 1  # Dispatch does not wait for touchend.
            page.evaluate("""() => {
                testTouch('touchmove', 215);
                testTouch('touchcancel');
                window.scrollBy(0, 90);  // Native or layout scrolling is never a page command.
            }""")
            page.wait_for_function("Math.abs(document.querySelector('.scene-volume').getBoundingClientRect().top) < 2")
            assert page.evaluate('QQ_STAGE.current()') == 1
            reading_widths = page.locator('.story-slot > .story').evaluate_all(
                '(stories) => stories.map(story => story.offsetWidth)')
            for height in (710, 744, 760, 800, 658):
                set_visual_height(height)
                check_scenes(height)
                assert page.evaluate('QQ_STAGE.current()') == 1
                assert page.locator('.story-slot > .story').evaluate_all(
                    '(stories) => stories.map(story => story.offsetWidth)') == reading_widths
                assert abs(page.locator('.scene-volume').bounding_box()['y']) < 2

            page.evaluate("""async () => {
                const pulse = dy => document.querySelector('#deck .is-active').dispatchEvent(
                    new WheelEvent('wheel', {deltaY: dy, bubbles: true, cancelable: true}));
                const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
                for (let i = 0; i < 8; i++) {
                    pulse(80);
                    await delay(42);
                }
                await delay(200);
                if (QQ_STAGE.current() !== 2) throw Error('Wheel inertia advanced the page');
                pulse(-80);
            }""")
            assert page.evaluate('QQ_STAGE.current()') == 1
            page.evaluate("""() => {
                testTouch('touchstart', 240);
                testTouch('touchend', 420);
            }""")
            assert page.evaluate('QQ_STAGE.current()') == 0
            assert opener.bounding_box()['y'] + opener.bounding_box()['height'] < 658

            phrases = page.locator('.scene-long-memes')
            cards = phrases.locator('.long-meme-card')
            set_visual_height(930)
            expect(cards).to_have_count(9)
            set_visual_height(658)
            assert cards.count() < 9
            assert abs(phrases.bounding_box()['height'] - 658) < 2

            def go_to(selector):
                page.evaluate("""selector => {
                    const scenes = [...document.querySelectorAll('#deck > .sc')];
                    QQ_STAGE.goTo(scenes.findIndex(scene => scene.matches(selector)), {instant:true});
                }""", selector)

            for selector, areas in {
                '.scene-faces': ('.face-keys',),
                '.scene-cloud': ('.word-blackboard', '.word-evidence'),
                '.scene-habits': ('.habit-board', '.punctuation-roster'),
                '.scene-pairs': ('.pair-headline', '.pair-candidates'),
                '.scene-map': ('.story-tabs', '.map-readout'),
                '.scene-ending': ('.ending-dates', '.ending-totals', '.ending-actions'),
            }.items():
                go_to(selector)
                for area in areas:
                    for block in page.locator(f'{selector} {area}').all():
                        expect(block).to_be_in_viewport(ratio=.98)
                    assert page.locator(f'{selector} {area}').count(), (selector, area)
            expect(page.locator('.scene-faces .face-key:visible')).to_have_count(10)
            assert not page.locator('.inline-story-tabs').count()
            assert not page.get_by_role('button', name='查看本屏完整内容').count()
            assert page.locator('.scene-map .story-tab').evaluate_all(
                'tabs => new Set(tabs.map(tab => tab.offsetTop)).size') == 1
            assert page.locator('.scene-ending .ending-actions > button').evaluate_all(
                'buttons => new Set(buttons.map(button => button.offsetTop)).size') == 2

            ending = page.locator('.scene-ending')
            for height in (658, 700):
                set_visual_height(height)
                assert ending.evaluate("""scene => {
                    const footer = scene.querySelector('.page-footer').getBoundingClientRect();
                    const buttons = scene.querySelector('.ending-actions').getBoundingClientRect();
                    const gap = footer.top - buttons.bottom;
                    return gap >= -1 && gap < 30;
                }""")
            set_visual_height(658)
            go_to('.scene-map')
            map_tabs = page.locator('.scene-map .story-tab')
            for tab in map_tabs.all():
                tab.tap()
                assert page.locator('.scene-map .map-readout').evaluate("""readout => {
                    const art = readout.querySelector('.map-mark');
                    const labels = [...readout.querySelectorAll('strong')];
                    return art.offsetHeight > readout.offsetHeight && labels.every(label =>
                        label.scrollWidth <= label.clientWidth + 1 && getComputedStyle(label).whiteSpace === 'nowrap');
                }""")

            go_to('.scene-stickers')
            stickers = page.locator('.scene-stickers')
            tiles = stickers.locator('.sticker-print')
            batch = stickers.get_by_role('button', name='换一批')
            result = stickers.get_by_role('button', name='找到我')
            expect(batch).to_be_in_viewport(ratio=1)
            expect(result).to_be_in_viewport(ratio=1)
            ranks = []
            pages = int(stickers.locator('.story-batch-number').inner_text().split('/')[-1])
            assert pages > 1
            for _ in range(pages):
                ranks.extend(tiles.locator('.sticker-print-stats span').all_text_contents())
                batch.tap()
            assert ranks == expected_ranks
            tiles.last.tap()
            expect(page.get_by_role('dialog')).to_be_visible()
            page.keyboard.press('Escape')
            result.tap()
            dialog = page.locator('dialog[data-member-picker="dialog"][open]')
            dialog.locator(f'[data-member-picker="option"][data-pid="{member}"]').tap()
            page.evaluate('QQ_STAGE.goTo(0, {instant:true})')
            opener.tap()
            expect(page.locator('#deck')).to_have_attribute('data-reader-member', member)
            expect(page.locator('#deck > [data-scene]').first).to_be_visible()
            check_scenes(658, count=10)
            page.evaluate("QQ_STAGE.goTo(9, {instant:true})")
            assert abs(page.locator('#deck > [data-scene]').last.bounding_box()['y']) < 2
            for height in (744, 658):
                set_visual_height(height)
                check_scenes(height, count=10)
            for selector, areas in {
                '.scene-my-gallery': ('.personal-gallery-hero', '.personal-expression-counts', '.personal-gallery-usage'),
                '.scene-my-lengths': ('.personal-length-head', '.personal-length-ruler'),
            }.items():
                go_to(selector)
                for area in areas:
                    expect(page.locator(f'{selector} {area}')).to_be_in_viewport(ratio=.98)
            go_to('.scene-my-gallery')
            tabs = page.locator('.scene-my-gallery .story-tab')
            expect(tabs).to_have_count(3)
            for tab in tabs.all():
                tab.tap()
                assert page.locator('.scene-my-gallery .personal-gallery-caption').evaluate("""caption => {
                    const copy = caption.querySelector('.personal-gallery-caption-copy').getBoundingClientRect();
                    const art = caption.querySelector('.gallery-edge-reaction').getBoundingClientRect();
                    return art.left >= copy.right - 1 || art.top >= copy.bottom - 1;
                }""")
            page.evaluate("QQ_STAGE.goTo(9, {instant:true})")
            assert page.evaluate('QQ_STAGE.current()') == 9
            page.evaluate("QQ_STAGE.goTo(0, {instant:true})")
            page.locator('#deck > [data-scene]').first.get_by_role('button', name='下一页').tap()
            page.wait_for_function('QQ_STAGE.current() === 1')

            page.emulate_media(reduced_motion='no-preference')
            page.wait_for_function('!QQ_STAGE.reducedMotion')
            page.evaluate("""() => {
                // Observe actual authored keyframes. Animation IDs alone would also pass with the old shared fade.
                const animate = Element.prototype.animate;
                window.testAnimations = [];
                Element.prototype.animate = function(frames, timing) {
                    const scene = this.closest('#deck .sc');
                    if (scene && scene !== this) testAnimations.push({renderer: scene.dataset.renderer, frames, timing});
                    return animate.call(this, frames, timing);
                };
            }""")
            assert page.evaluate("""() => {
                QQ_STAGE.goTo(0, {instant:true});
                window.testArrival = [];
                testAnimations.length = 0;
                QQ_STAGE.onSceneEnter((scene, index) => testArrival.push({
                    index, top: scene.getBoundingClientRect().top
                }));
                testTouch('touchstart', 450);
                testTouch('touchmove', 360);
                testTouch('touchend', 360);
                const incoming = QQ_STAGE.deck.children[1];
                window.preparedCues = incoming.getAnimations({subtree: true})
                    .filter(animation => animation.id.startsWith('emoji-pop-'));
                return testArrival.length === 0 && preparedCues.length > 0 &&
                    preparedCues.every(animation => animation.playState === 'running');
            }""")
            assert page.evaluate("""() => new Promise(resolve => {
                const incoming = QQ_STAGE.deck.children[1];
                function frame() {
                    if (testArrival.length) return resolve(false);
                    if (preparedCues.some(animation => animation.effect.getComputedTiming().progress > 0)) {
                        const remaining = incoming.getBoundingClientRect().top / incoming.clientHeight;
                        return resolve(remaining > 0 && remaining <= .25);
                    }
                    requestAnimationFrame(frame);
                }
                requestAnimationFrame(frame);
            })""")
            page.wait_for_function('testArrival.length === 1')
            assert page.evaluate("testAnimations.length === preparedCues.length")
            assert page.evaluate('testArrival[0].index === 1 && Math.abs(testArrival[0].top) <= 1')
            assert page.evaluate("testAnimations.some(a => a.renderer === 'my-gallery' && a.frames[0].rotate)")
            assert page.evaluate("""() => {
                QQ_STAGE.goTo(0, {instant: true});
                testAnimations.length = 0;
                QQ_STAGE.goTo(1, {instant: true});
                return testAnimations.length === 0;
            }""")
            assert page.evaluate("""() => {
                QQ_STAGE.goTo(0, {instant: true});
                testAnimations.length = 0;
                QQ_STAGE.goTo(3, {instant: true});
                return testAnimations.some(a => a.renderer === 'my-rhythm' && a.frames[0].scale === '.96 1');
            }""")

        finally:
            browser.close()


@pytest.mark.parametrize('engine', ['chromium', pytest.param('webkit', marks=pytest.mark.skipif(
    not os.environ.get('GROUPREPORT_TEST_WEBKIT'), reason='set GROUPREPORT_TEST_WEBKIT=1 to also test WebKit',
))])
def test_emoji_pop_large_report_readings_and_letter_batches(tmp_path, engine):
    from playwright.sync_api import expect, sync_playwright
    from app.compose.expand import expand
    from app.deliver.analysis import render_analysis
    from app.deliver.site import site_archive

    snapshot = theme.load_analysis()
    roster = snapshot['roster']
    roster.extend({'pid': str(1800000000 + i), 'address': str(1800000000 + i),
                   'name': f'测试群友{i}', 'aliases': [], 'messages': 1}
                  for i in range(1780 - len(roster)))
    measures = snapshot['measures']
    for check in measures['group.volume']['main']['detail']:
        cell = check['cell']
        reading = {'消息条数': (518027, '条'), '文本字数': (14476118924, '字'),
                   '参与人数': (1473, '人')}.get(cell['x']['label'])
        if reading:
            value, unit = reading
            cell.update(v=value, d=f'{value:,} {unit}')
    hours = measures['time.hour']['main']['rows']
    for hour, row in hours.items():
        row['v'] = 100000 * (int(hour) + 1)
    measures['life.curve']['main']['rows']['2026-08-24']['v'] = 123456789
    measures['life.activePeople']['main']['rows']['2026-08-24']['v'] = 1473
    podium = next(row for row in measures['cmp.monthlyChampion']['main']['facts']['podium']
                  if row['month'] == '2026-08')
    podium['members'][0]['count'] = 123456789
    space = measures['media.space']['main']['rows']
    space[roster[0]['pid']].update(v=2 * 1024**4, d='2097152.0 MB')
    space[roster[1]['pid']].update(v=3 * (2**63 - 1), d='26388279281759.9 MB')
    manifest = theme.html.read_manifest(theme.THEMES / 'emoji-pop')
    archive, _ = site_archive(render_analysis(snapshot, expand(manifest, snapshot)))
    with ZipFile(BytesIO(archive)) as site:
        site.extractall(tmp_path)

    with sync_playwright() as pw:
        browser = theme.browser_open(pw, BROWSER if engine == 'chromium' and BROWSER != '1' else '', engine=engine)
        try:
            page = browser.new_page(viewport={'width': 390, 'height': 844}, is_mobile=True,
                                    has_touch=True, reduced_motion='reduce')
            page.goto((tmp_path / 'index.html').as_uri())
            page.evaluate('document.fonts.ready')

            def go_to(name):
                scene = page.locator('#deck > .scene-' + name)
                page.evaluate("""name => {
                    const scenes = [...QQ_STAGE.deck.children];
                    QQ_STAGE.goTo(scenes.findIndex(scene => scene.dataset.scene === name), {instant: true});
                }""", name)
                expect(scene).to_have_class(re.compile(r'\bis-active\b'))
                return scene

            def single_line(scene, selector, parent):
                readings = scene.locator(selector)
                assert readings.count(), selector
                for node in readings.all():
                    expect(node).to_be_in_viewport()
                    metrics = node.evaluate("""(node, parent) => {
                        const range = document.createRange();
                        range.selectNodeContents(node);
                        const text = range.getBoundingClientRect();
                        const box = node.closest(parent).getBoundingClientRect();
                        const style = getComputedStyle(node.closest(parent));
                        return {text: node.textContent, wraps: range.getClientRects().length !== 1,
                            overflows: text.left < box.left + parseFloat(style.paddingLeft) - 2 ||
                                text.right > box.right - parseFloat(style.paddingRight) + 2};
                    }""", parent)
                    assert not metrics['wraps'] and not metrics['overflows'], (selector, metrics, page.viewport_size)

            for width, height in [(390, 844), (390, 620), (360, 640), (430, 932)]:
                page.set_viewport_size({'width': width, 'height': height})
                page.wait_for_function("""height => Number.parseFloat(document.documentElement.style
                    .getPropertyValue('--report-reading-height')) === height""", arg=height)
                cover = go_to('cover')
                expect(cover.locator('.cover-stage-copy strong')).to_have_text('1,780')
                single_line(cover, '.cover-stage-copy strong', '.cover-stage-copy')
                volume = go_to('volume')
                expect(volume.locator('.pop-main-count strong')).to_have_text('518,027')
                expect(volume.locator('.pop-bubble-green .pop-stat-value')).to_have_text('14,476,118,924 字')
                single_line(volume, '.pop-main-count strong', '.pop-bubble-main')
                single_line(volume, '.pop-stat-value', '.pop-bubble-stat')
                assert volume.locator('.pop-main-count').evaluate("""row => {
                    const start = row.getBoundingClientRect().left;
                    return [...row.children].every(child => Math.abs(child.getBoundingClientRect().left - start) < 1);
                }""")
                hours_scene = go_to('hours')
                expect(hours_scene.locator('.period-evening .period-val')).to_have_text('12,900,000')
                single_line(hours_scene, '.period-val', '.hours-period-cell')
                single_line(hours_scene, '.clock-count', '.clock-readout-line')
                single_line(hours_scene, '.mountain-tag', '.mountain-stage')
                calendar = go_to('calendar')
                expect(calendar.locator('.calendar-reading strong')).to_have_text('123,456,789条')
                expect(calendar.locator('.calendar-reading time')).to_have_text('2026-08-24')
                for selector, parent in [('.calendar-reading strong', '.calendar-reading'),
                                         ('.calendar-reading-date time', '.calendar-reading-date'),
                                         ('.calendar-reading-people', '.calendar-reading-date'),
                                         ('.calendar-month', '.calendar-bar'),
                                         ('.calendar-leader strong', '.calendar-leader')]:
                    single_line(calendar, selector, parent)
                expect(calendar.locator('.calendar-grid > .calendar-cell')).to_have_count(42)
                assert calendar.locator('.calendar-grid').evaluate("""grid => {
                    const bottom = grid.getBoundingClientRect().bottom - parseFloat(getComputedStyle(grid).paddingBottom);
                    return Math.abs(bottom - grid.lastElementChild.getBoundingClientRect().bottom) < 2;
                }""")
                previous = calendar.get_by_role('button', name='上一月')
                previous.click()
                expect(calendar.locator('.calendar-month')).to_have_text('2026-07')
                calendar.get_by_role('button', name='下一月').click()
                expect(calendar.locator('.calendar-month')).to_have_text('2026-08')
                calendar.locator('[data-date="2026-08-24"]').click()

            letters = go_to('longreads')
            first_batch = letters.locator('.letter-cutout').all_text_contents()
            letters.get_by_role('button', name='换一批').click()
            assert letters.locator('.letter-cutout').all_text_contents() != first_batch
            images = letters.locator('.letter-cutout-head > img.emoji')
            assert images.count()
            for image in images.all():
                expect(image).not_to_have_attribute('src', re.compile(r'undefined'))
                assert image.evaluate('image => image.decode().then(() => image.naturalWidth > 0)')
            media = go_to('details-media')
            resource = media.locator('.summary-card').filter(has_text='资源大小')
            expect(resource.locator('strong')).to_have_text('2.0 TB')
            resource.click()
            expect(page.get_by_text('旧分析中部分资源体积未知', exact=False)).to_be_visible()
        finally:
            browser.close()


def test_emoji_pop_personal_gallery_handles_missing_art_and_rankings(tmp_path):
    from base64 import b64encode

    from playwright.sync_api import expect, sync_playwright

    from app.compose.expand import expand
    from app.deliver.analysis import render_analysis
    from app.deliver.site import site_archive

    snapshot = theme.load_analysis()
    mixed, partial, broken, insufficient, zero, unknown = [m['pid'] for m in snapshot['roster'][:6]]
    outputs = snapshot['measures']
    pictures = outputs['pack.top']['personal']['rows']
    emoji = outputs['emoji.top']['personal']['rows']
    faces = outputs['face.top']['personal']['rows']
    pack_count, emoji_count, face_count = (outputs[key]['main']['rows'] for key in
                                         ('pack.count', 'emoji.count', 'face.count'))
    for rows in (pictures, emoji, faces, pack_count, emoji_count, face_count):
        for pid in (mixed, partial, broken, insufficient, zero, unknown):
            rows.pop(pid, None)

    absent, supplied, second = ('a' * 32, 'c' * 32, 'd' * 32)
    pictures[mixed] = {'v': 8, 'x': {'top': [{'md5': absent, 'count': 8}]}}
    pictures[partial] = {'v': 7, 'x': {'top': [
        {'md5': absent, 'count': 7}, {'md5': supplied, 'count': 3}, {'md5': second, 'count': 2},
    ]}}
    pictures[broken] = {'v': 5, 'x': {'imageUrl': './missing-sticker.png'}}
    emoji[mixed] = {'v': 1, 'x': {'label': '😄'}}
    pictures[insufficient] = {'state': 'insufficient', 'n': 1, 'minN': 3}
    pack_count[insufficient] = {'v': 1}
    for rows in (pack_count, emoji_count, face_count):
        rows[zero] = {'v': 0}

    folder = theme.THEMES / 'emoji-pop'
    manifest = theme.html.read_manifest(folder)
    images = {}
    for md5, file in ((supplied, 'party.png'), (second, 'popcorn.png')):
        png = b64encode((folder / 'assets' / 'emoji' / file).read_bytes()).decode('ascii')
        images[md5] = 'data:image/png;base64,' + png
    pictures[mixed]['x']['top'].append({'md5': supplied, 'count': 2})
    media = {'images': images, 'personal': {partial: pictures[partial]['x']['top'][1:]}, 'summary': {}}
    # Explicitly keep the empty gallery to exercise zero and unavailable states.
    plan = {'theme': 'emoji-pop', 'personal': {'theme': 'emoji-pop', 'overrides': {
        'my-gallery': {'options': {'showEmpty': True}}}}}
    archive, _ = site_archive(render_analysis(snapshot, expand(manifest, snapshot, plan), media=media))
    with ZipFile(BytesIO(archive)) as site:
        site.extractall(tmp_path)

    with sync_playwright() as pw:
        browser = theme.browser_open(pw, '' if BROWSER == '1' else BROWSER)
        try:
            page = browser.new_page(viewport={'width': 390, 'height': 620}, is_mobile=True,
                                    has_touch=True, reduced_motion='reduce')
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            gallery = page.locator('#deck > .scene-my-gallery')
            index = (tmp_path / 'index.html').as_uri()

            def enter(pid):
                page.goto(index + '#personal/' + pid)
                expect(page.locator('#deck')).to_have_attribute('data-reader-member', pid)
                page.evaluate('QQ_STAGE.goTo(1, {instant: true})')
                expect(gallery).to_have_class(re.compile(r'\bis-active\b'))

            enter(mixed)
            expect(gallery.locator('.story-tab, .gallery-chip, .photo-placeholder')).to_have_count(0)
            expect(gallery.locator('.personal-expression-symbol')).to_have_text('😄')
            expect(gallery.locator('[data-family="pictures"] dd')).to_have_text('8 次')

            enter(partial)
            expect(gallery.locator('.story-tab, .photo-placeholder')).to_have_count(0)
            expect(gallery.locator('.gallery-chip')).to_have_count(2)
            shown = gallery.get_by_role('img', name='常用表情包 2', exact=True)
            expect(shown).to_be_visible()
            assert shown.evaluate('image => image.decode().then(() => image.naturalWidth > 0)')
            expect(gallery.locator('.personal-photo-readout')).to_have_text('3 次')
            gallery.get_by_role('button', name='查看第 3 款表情包，2 次').click()
            expect(gallery.locator('.personal-photo-readout')).to_have_text('2 次')
            expect(gallery.locator('[data-family="pictures"] dd')).to_have_text('7 次')

            enter(broken)
            expect(gallery.locator('.personal-gallery-summary')).to_be_visible()
            expect(gallery.locator('.personal-gallery-hero, .gallery-chip, .photo-placeholder')).to_have_count(0)
            expect(gallery.locator('[data-family="pictures"] dd')).to_have_text('5 次')

            for pid, message in ((insufficient, '样本不足，暂时无法展示常用表情。'),
                                 (zero, '这段时间没有使用表情包、Emoji 或QQ 表情。'),
                                 (unknown, '这段时间暂无可展示的表情使用数据。')):
                enter(pid)
                expect(gallery.locator('.story-tab')).to_have_count(0)
                expect(gallery.get_by_text(message)).to_be_in_viewport()
                expect(gallery.locator('.personal-gallery-usage')).to_have_count(0)
            expect(gallery.locator('.personal-expression-counts')).to_have_count(0)
            enter(insufficient)
            expect(gallery.locator('.personal-expression-counts dd')).to_have_text('1 次')
            expect(gallery.locator('.personal-expression-counts')).to_be_in_viewport(ratio=.98)
            enter(zero)
            expect(gallery.locator('.personal-expression-counts dd')).to_have_text(['0 次'] * 3)
            expect(gallery.locator('.personal-expression-counts')).to_be_in_viewport(ratio=.98)
            assert not errors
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
            page.evaluate("""() => {
                Object.defineProperty(visualViewport, 'height', {configurable: true, get: () => 658});
                visualViewport.dispatchEvent(new Event('resize'));
            }""")
            page.wait_for_function("""() => Math.abs(
                document.querySelector('#deck > .recap-sc').getBoundingClientRect().height - 658
            ) < 2""")
            page.evaluate("""() => {
                delete visualViewport.height;
                visualViewport.dispatchEvent(new Event('resize'));
            }""")
            page.wait_for_function("""() => Math.abs(
                document.querySelector('#deck > .recap-sc').getBoundingClientRect().height - 960
            ) < 2""")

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

            page.set_viewport_size({'width': 390, 'height': 658})
            page.evaluate('QQ_STAGE.goTo(0, {instant:true})')
            page.wait_for_function("""() => Math.abs(
                document.querySelector('#deck > .recap-sc').getBoundingClientRect().height - 658
            ) < 2""")
            assert scenes.first.bounding_box()['width'] >= 389

            page.evaluate('''() => {
                const data = QQ_STAGE.data, member = data.roster[0], rows = data.reader.outputs;
                member.name = '纸飞机穿过天台的风'.repeat(6);
                rows['msg.count::main'].rows[member.pid].value = 12345678;
                rows['msg.chars::main'].rows[member.pid].value = 987654321;
                STANDARD_PERSONAL.open(member.pid);
            }''')
            personal = page.locator('.personal-reading > .pr-sc')
            numbers = page.locator('.pr-closing-stats strong')
            expect(numbers.nth(1)).to_have_text('987,654,321')
            assert numbers.evaluate_all('nodes => nodes.every(n => n.scrollWidth <= n.clientWidth + 1)')
            page.wait_for_function("""() => Math.abs(
                document.querySelector('.personal-reading > .pr-sc').getBoundingClientRect().height - 622
            ) < 2""")
            personal.first.locator('.pr-type').click()
            expect(personal.first.locator('.pr-identity-back')).to_be_visible()
            assert personal.first.locator('.pr-identity-back').bounding_box()['height'] > 300
            personal.first.get_by_role('button', name='回到名片').click()

            page.set_viewport_size({'width': 390, 'height': 844})
            page.wait_for_function("""() => Math.abs(
                document.querySelector('.personal-reading > .pr-sc').getBoundingClientRect().height - 844
            ) < 2""")
            assert abs(personal.first.bounding_box()['width'] - 390) < 2
            toolbar.get_by_role('button', name='返回群聊 Recap').click()

            page.set_viewport_size({'width': 320, 'height': 567})
            page.emulate_media(reduced_motion='reduce')
            page.evaluate('QQ_STAGE.goTo(0, {instant:true})')
            first = scenes.first.bounding_box()
            assert first['width'] >= 319 and first['height'] > 567
            page.mouse.move(160, 300)
            page.mouse.wheel(0, 70)
            page.wait_for_function('scrollY >= 60')
            assert page.evaluate('QQ_STAGE.current()') == 0
            assert not errors, errors
        finally:
            browser.close()


def test_standard_qq_swipe_commits_one_page_on_release(tmp_path):
    from playwright.sync_api import expect, sync_playwright

    preview = tmp_path / 'standard-qq.html'
    assert theme.main(['render', 'standard', '--out', str(preview)]) == 0
    with sync_playwright() as pw:
        browser = theme.browser_open(pw, '' if BROWSER == '1' else BROWSER)
        try:
            page = browser.new_page(
                viewport={'width': 390, 'height': 658}, is_mobile=True, has_touch=True,
                user_agent='Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 Chrome/126.0 '
                           'Mobile Safari/537.36 MQQBrowser/6.2 TBS/046454 QQ/9.1.0',
            )
            page.goto(preview.as_uri())
            page.wait_for_function('window.QQ_STAGE?.layout?.scenes?.length > 1')
            cdp = page.context.new_cdp_session(page)

            def swipe(start, finish, cancel=False):
                initial = page.evaluate('scrollY')
                cdp.send('Input.dispatchTouchEvent', {
                    'type': 'touchStart', 'touchPoints': [{'x': 190, 'y': start}],
                })
                for fraction in (0.04, 0.13, 0.3, 0.62, 1):
                    cdp.send('Input.dispatchTouchEvent', {
                        'type': 'touchMove',
                        'touchPoints': [{'x': 190, 'y': start + (finish - start) * fraction}],
                    })
                assert abs(page.evaluate('scrollY') - initial) < 2
                cdp.send('Input.dispatchTouchEvent', {
                    'type': 'touchCancel' if cancel else 'touchEnd', 'touchPoints': [],
                })

            swipe(430, 330)
            page.wait_for_function('''() => QQ_STAGE.current() === 1 &&
                Math.abs(document.querySelectorAll('#deck > .sc')[1].getBoundingClientRect().top) < 2''')
            page.wait_for_timeout(350)
            swipe(220, 320, cancel=True)
            page.wait_for_timeout(450)
            assert page.evaluate('QQ_STAGE.current()') == 1
            swipe(220, 320)
            page.wait_for_function('() => QQ_STAGE.current() === 0 && scrollY < 2')
            expect(page.locator('.rc-flight-layer')).to_have_count(0)
        finally:
            browser.close()


def test_budgeted_media_packs_open_offline_and_under_http_subdirectory(tmp_path):
    from base64 import b64encode
    from functools import partial
    from http.server import ThreadingHTTPServer
    import json
    from threading import Thread

    from playwright.sync_api import sync_playwright

    from app.deliver.site import site_archive
    from tools.check_site import QuietHandler

    def icon(width):
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="8">'
               f'<rect width="{width}" height="8" fill="red"/></svg>')
        return 'data:image/svg+xml;base64,' + b64encode(svg.encode()).decode()

    document = '<html><head></head><body><img id="direct" src="' + icon(1) + '">'
    document += '<script>window.icons=' + json.dumps([icon(width) for width in range(2, 18)]) + ';'
    document += '''icons.forEach(src => {const img = new Image(); img.src = src; document.body.append(img);});
                  </script></body></html>'''
    data, info = site_archive(document, file_count_limit=8)
    assert info['optimization']['mergedAssets'] == 15
    site = tmp_path / 'nested' / 'report'
    site.mkdir(parents=True)
    with ZipFile(BytesIO(data)) as archive:
        archive.extractall(site)
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(tmp_path))) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = theme.browser_open(pw, '' if BROWSER == '1' else BROWSER)
                page = browser.new_page()
                file_url = (site / 'index.html').as_uri()
                for url in (file_url, f'http://127.0.0.1:{server.server_port}/nested/report/index.html'):
                    page.goto(url)
                    page.wait_for_function('document.querySelectorAll("img").length === 17 && [...document.images].every(i => i.naturalWidth)')
                    assert page.evaluate('[...document.images].map(i => i.naturalWidth)') == list(range(1, 18))
                    assert page.locator('#direct').get_attribute('src').startswith('./assets/')
                    assert page.evaluate('''() => {
                      const image = [...document.images].find(i => i.src.startsWith('blob:'));
                      const canvas = document.createElement('canvas');
                      const context = canvas.getContext('2d');
                      context.drawImage(image, 0, 0);
                      return context.getImageData(0, 0, 1, 1).data[0];
                    }''') == 255
                (site / 'media-001.js').unlink()
                page.goto(file_url)
                page.wait_for_function('document.getElementById("report-loading").textContent.includes("报告资源缺失")')
                assert not page.locator('#report-loading').is_hidden()
        finally:
            server.shutdown()
            thread.join()
