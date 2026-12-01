"""Geometry and input checks for themes using the shared paged reader."""
import json
import re
from pathlib import Path


DEFAULT_PAGED_VIEWPORTS = ((390, 844), (390, 744), (390, 700), (390, 658))
PROBE = Path(__file__).with_name('theme_paged_probe.js').read_text(encoding='utf-8')


def paged_viewports(entry):
    root = re.search(r'<html\b[^>]*>', entry, re.IGNORECASE)
    if not root or not re.search(r'''\sdata-report-reading\s*=\s*(?:"paged"|'paged'|paged(?=\s|>))''', root[0]):
        return ()
    declared = re.search(r'''\sdata-report-paged-viewports\s*=\s*(["'])(.*?)\1''', root[0], re.DOTALL)
    if not declared:
        return DEFAULT_PAGED_VIEWPORTS
    tokens = declared[2].split()
    if not tokens or any(not re.fullmatch(r'[1-9]\d{2,3}x[1-9]\d{2,3}', token) for token in tokens):
        raise ValueError('data-report-paged-viewports 需要空格分隔的宽x高，例如 390x844 390x658')
    sizes = {tuple(map(int, token.split('x'))) for token in tokens}
    if len({width for width, _ in sizes}) == len(sizes):
        raise ValueError('data-report-paged-viewports 至少需要一组同宽长短屏尺寸')
    return tuple(sorted(sizes, key=lambda size: (size[0], -size[1])))


def check_paged_layout(page, width, height, instances, width_reference, *, screenshots=None, taller=None):
    from playwright.sync_api import Error

    result = {'scenes': 0, 'states': 0, 'issues': []}
    if page.evaluate('window.QQ_STAGE?.driver') != 'paged':
        result['issues'].append({'code': 'paged-driver', 'scene': None, 'state': 'initial',
                                 'element': 'html', 'message': '共享分页驱动未启动'})
        return result
    scenes = page.locator('#deck > [data-scene]').evaluate_all('scenes => scenes.map(scene => scene.dataset.scene)')
    result['scenes'] = len(scenes)
    by_scene = {}
    for instance in instances:
        by_scene.setdefault(instance['scene'], []).append(instance)

    def record(issues, index, state, visible_height=height):
        if not issues:
            return
        result['issues'].extend({**issue, 'scene': scenes[index], 'state': state, 'height': visible_height}
                                for issue in issues)
        if screenshots is not None and 'screenshot' not in result:
            screenshots.mkdir(parents=True, exist_ok=True)
            state_name = re.sub(r'[^a-zA-Z0-9_-]', '_', state)[:40]
            target = screenshots / f'{width}x{height}-scene-{index + 1:03d}-{state_name}.png'
            try:
                page.screenshot(path=str(target), timeout=4000)
                result['screenshot'] = str(target)
            except Error:
                result['screenshot'] = None

    def measure(index, state, *, visible_height=height, reference_state=None):
        result['states'] += 1
        probe = page.evaluate(PROBE, {'index': index, 'height': visible_height,
                                     'instances': by_scene.get(scenes[index], [])})
        widths = probe['widths']
        key = (width, scenes[index], reference_state or state)
        baseline = width_reference.setdefault(key, widths)
        for region, expected in baseline.items():
            actual = widths.get(region)
            if actual is None or abs(actual - expected) > 3:
                probe['issues'].append({'code': 'width-changed', 'element': region,
                                        'message': '同宽视口改变高度后，阅读区域变宽、变窄或消失'})
        record(probe['issues'], index, state, visible_height)

    def settle():
        page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')

    page.evaluate('() => document.fonts.ready.then(() => true)')
    for index in range(len(scenes)):
        page.evaluate('index => QQ_STAGE.goTo(index, {instant: true})', index)
        settle()
        measure(index, 'initial')
        scene = page.locator('#deck > [data-scene]').nth(index)
        controls = scene.locator('[data-verify-state]:visible').evaluate_all(
            'nodes => nodes.map(node => node.dataset.verifyState)')
        for state in dict.fromkeys(controls):
            control = scene.locator(f'[data-verify-state={json.dumps(state, ensure_ascii=False)}]:visible')
            try:
                control.click(timeout=1500)
                settle()
                if page.evaluate('QQ_STAGE.current()') != index:
                    raise ValueError('状态控件离开了当前场景')
                measure(index, state)
            except (Error, ValueError):
                record([{'code': 'state-unreachable', 'element': state,
                         'message': '无法进入声明的屏内交互状态'}], index, state)

    if scenes and taller is not None:
        index = len(scenes) - 1
        page.reload()
        page.wait_for_function('window.QQ_STAGE?.driver === "paged" && QQ_STAGE.deck?.querySelector("[data-scene]")')
        page.evaluate('index => QQ_STAGE.goTo(index, {instant: true})', index)
        for target_height in (taller, height):
            page.set_viewport_size({'width': width, 'height': target_height})
            settle()
            measure(index, f'resize-{target_height}', visible_height=target_height, reference_state='initial')
    if len(scenes) > 1:
        page.evaluate('() => QQ_STAGE.goTo(0, {instant: true})')
        page.evaluate("""() => {
            // Mobile WebKit only supports synthetic wheel input via Playwright.
            for (let event = 0; event < 3; event++) {
                QQ_STAGE.deck.querySelector('.is-active').dispatchEvent(
                    new WheelEvent('wheel', {deltaY: 160, bubbles: true, cancelable: true}));
            }
        }""")
        page.wait_for_timeout(260)
        def on_page(index):
            return page.evaluate("""index => QQ_STAGE.current() === index && Math.abs(
                QQ_STAGE.deck.querySelectorAll(':scope > [data-scene]')[index].getBoundingClientRect().top) <= 3""", index)

        if not on_page(1):
            record([{'code': 'wheel-paging', 'element': 'deck',
                     'message': '一次滚轮输入及惯性未准确落到下一屏'}], 1, 'wheel')
        page.evaluate("""() => {
            QQ_STAGE.goTo(1, {instant: true});
            const scene = QQ_STAGE.deck.querySelector('.is-active');
            const send = (type, y) => {
                const event = new Event(type, {bubbles: true, cancelable: true});
                const touch = {clientX: 40, clientY: y};
                Object.defineProperties(event, {
                    touches: {value: type === 'touchend' ? [] : [touch]},
                    changedTouches: {value: [touch]},
                });
                scene.dispatchEvent(event);
            };
            send('touchstart', 100);
            send('touchmove', 170);
            send('touchmove', 240);
            send('touchend', 280);
        }""")
        settle()
        if not on_page(0):
            record([{'code': 'touch-paging', 'element': 'deck',
                     'message': '一次反向触摸滑动未准确返回上一屏'}], 0, 'touch')
        page.evaluate('() => QQ_STAGE.goTo(0, {instant: true})')
    return result
