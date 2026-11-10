"""Exercise the standard theme through real browser clicks on synthetic facts."""
from pathlib import Path
import argparse
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.theme import browser_open, load_analysis, module_node
from app.compose.expand import expand
from app.deliver import html
from app.deliver.analysis import render_analysis


def main():
    from playwright.sync_api import sync_playwright
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser', default='')
    args = parser.parse_args()
    folder = ROOT / 'templates/standard'
    manifest = html.read_manifest(folder)
    snapshot = load_analysis()
    modules = ['time-hour', 'social-balance', 'social-reply', 'emote-mix',
               'word-cloud', 'cmp-halfYear', 'rel-closest', 'word-punctPersona',
               'meme-hot', 'emote-heat']
    plan = {'theme': 'standard', 'mode': 'custom',
            'items': [module_node(manifest, key, i) for i, key in enumerate(modules)]}
    target = ROOT / 'tools/out/standard-interactions.html'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_analysis(snapshot, expand(manifest, snapshot, plan)), encoding='utf8')
    with sync_playwright() as pw:
        browser = browser_open(pw, args.browser)
        page = browser.new_page(viewport={'width': 390, 'height': 844},
                                is_mobile=True, has_touch=True, reduced_motion='reduce')
        errors, requests = [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('request', lambda request: requests.append(request.url) if request.url.startswith(('http:', 'https:')) else None)
        page.goto(target.as_uri())

        def module(key):
            node = page.locator('[data-mod="' + key + '"]')
            node.scroll_into_view_if_needed()
            page.wait_for_timeout(80)
            return node

        def coordinate_click(node, index, *, scatter=False):
            chart = node.locator('.interactive-chart').first
            chart.scroll_into_view_if_needed()
            page.wait_for_timeout(80)
            point = chart.evaluate('''(el, arg) => {
                const c=QQ_CHARTS.getInstanceByDom(el), s=c.getOption().series[0];
                const val=arg.scatter?s.data[arg.index].value:[s.data[arg.index].value,arg.index];
                const p=c.convertToPixel({seriesIndex:0},val),r=el.getBoundingClientRect();
                return [r.left+p[0],r.top+p[1]];
            }''', {'index': index, 'scatter': scatter})
            page.touchscreen.tap(*point)

        hour = module('time-hour')
        hour.get_by_role('button', name='时间曲线').click()
        assert hour.locator('.chart-button[aria-pressed=true]').inner_text() == '时间曲线'
        assert hour.locator('.interactive-chart').evaluate('(el)=>QQ_CHARTS.getInstanceByDom(el).getOption().series[0].type') == 'line'
        hour.get_by_role('button', name='一天的节律').click()
        assert hour.locator('.interactive-chart').evaluate('(el)=>QQ_CHARTS.getInstanceByDom(el).getOption().series[0].coordinateSystem') == 'polar'

        pairs = module('social-balance')
        before = pairs.locator('.balance-people').inner_text()
        pairs.get_by_role('button', name='下一组').click()
        assert pairs.locator('.balance-people').inner_text() != before
        coordinate_click(pairs, 0, scatter=True)
        assert pairs.locator('.pair-pager span').inner_text().startswith('1 /')

        graph = module('social-reply')
        graph.get_by_role('button', name='矩阵', exact=True).click()
        assert graph.locator('.interactive-chart').evaluate('(el)=>QQ_CHARTS.getInstanceByDom(el).getOption().series[0].type') == 'heatmap'
        graph.get_by_role('button', name='环形', exact=True).click()
        assert graph.locator('.interactive-chart').evaluate('(el)=>QQ_CHARTS.getInstanceByDom(el).getOption().series[0].layout') == 'circular'

        pie = module('emote-mix')
        pie.locator('.chart-legend button').nth(1).click()
        assert pie.locator('.hero-kicker').inner_text() == '你选中的部分'

        cloud = module('word-cloud')
        svg_text = cloud.locator('.interactive-chart svg text').first
        svg_text.click()
        assert cloud.locator('.hero-kicker').inner_text() == '你点到的词'

        changes = module('cmp-halfYear')
        before = changes.locator('.hero-kicker').inner_text()
        changes.locator('select').select_option(index=1)
        assert changes.locator('.hero-kicker').inner_text() != before

        connection = module('rel-closest')
        before = connection.locator('.balance-people').inner_text()
        connection.locator('select').select_option(index=1)
        assert connection.locator('.balance-people').inner_text() != before

        vector = module('word-punctPersona')
        before = vector.locator('.hero-number').inner_text()
        vector.locator('select').select_option(index=1)
        assert vector.locator('.hero-number').inner_text() != before

        memes = module('meme-hot')
        before = memes.locator('.meme-quote').inner_text()
        memes.get_by_role('button', name='下一句').click()
        assert memes.locator('.meme-quote').inner_text() != before

        heat = module('emote-heat')
        hours = heat.locator('.interactive-chart').evaluate('(el)=>QQ_CHARTS.getInstanceByDom(el).getOption().yAxis[0].data')
        numbers = [int(value.split()[0]) for value in hours]
        assert numbers == list(range(24)), hours

        # Disposed offscreen charts must restore when returning to their page.
        pairs = module('social-balance')
        assert pairs.locator('.interactive-chart svg').count() == 1
        assert not errors, errors
        assert not requests, requests
        browser.close()
    print('Standard interactions: clock, pair paging/tap, network modes, pie, words, changes, profiles, restoration; no external requests')


if __name__ == '__main__':
    main()
