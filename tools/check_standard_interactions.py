"""Exercise the standard theme through real browser clicks on synthetic facts."""
from pathlib import Path
import argparse
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.theme import browser_open, load_analysis, module_node, preview_avatars
from app.declare.avatars import REMOTE_AVATAR
from app.compose.expand import expand
from app.deliver import html
from app.deliver.analysis import render_analysis


def main():
    from playwright.sync_api import sync_playwright
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser', default='')
    parser.add_argument('--analysis', default='')
    parser.add_argument('--avatars', default='')
    args = parser.parse_args()
    folder = ROOT / 'templates/standard'
    manifest = html.read_manifest(folder)
    snapshot = load_analysis(args.analysis)
    test_sticker_url = 'https://theme-test.invalid/sticker.svg'
    for row in snapshot['measures'].get('pack.top', {}).get('main', {}).get('rows', {}).values():
        row.setdefault('x', {})['imageUrl'] = test_sticker_url
    modules = ['time-hour', 'social-balance', 'social-reply', 'emote-mix',
               'word-cloud', 'cmp-halfYear', 'rel-closest', 'word-punctPersona',
               'meme-hot', 'emote-heat', 'msg-count', 'cmp-monthOverMonth', 'emoji-top', 'word-habit', 'person-rename',
               'cmp-monthlyChampion', 'play-mbti', 'msg-flood', 'time-golden', 'pack-top']
    plan = {'theme': 'standard', 'mode': 'custom',
            'items': [module_node(manifest, key, i) for i, key in enumerate(modules)]}
    target = ROOT / 'tools/out/standard-interactions.html'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_analysis(snapshot, expand(manifest, snapshot, plan), avatars=preview_avatars(snapshot, args.avatars)), encoding='utf8')
    with sync_playwright() as pw:
        browser = browser_open(pw, args.browser)
        page = browser.new_page(viewport={'width': 390, 'height': 844},
                                is_mobile=True, has_touch=True, reduced_motion='reduce')
        errors, requests = [], []
        page.route(test_sticker_url, lambda route: route.fulfill(content_type='image/svg+xml', body='<svg xmlns="http://www.w3.org/2000/svg" width="120" height="120"><rect width="120" height="120" fill="#dbeafe"/><text x="60" y="70" text-anchor="middle" font-size="48">:)</text></svg>'))
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('request', lambda request: requests.append(request.url) if request.url.startswith(('http:', 'https:')) and not REMOTE_AVATAR.fullmatch(request.url) and request.url != test_sticker_url else None)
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
        graph.get_by_role('button', name='局部矩阵', exact=True).click()
        assert graph.locator('.interactive-chart').evaluate('(el)=>QQ_CHARTS.getInstanceByDom(el).getOption().series[0].type') == 'heatmap'
        graph.get_by_role('button', name='关系概览', exact=True).click()
        assert graph.locator('.interactive-chart').evaluate('(el)=>QQ_CHARTS.getInstanceByDom(el).getOption().series[0].layout') == 'none'

        pie = module('emote-mix')
        pie.locator('.chart-legend button').nth(1).click()
        assert pie.locator('.hero-kicker').inner_text() == '你选中的部分'

        cloud = module('word-cloud')
        svg_text = cloud.locator('.expressive-cloud text').first
        svg_text.click()
        assert cloud.locator('.hero-kicker').inner_text() == '我们常说的这一个词'

        changes = module('cmp-halfYear')
        before = changes.locator('.hero-kicker').inner_text()
        changes.locator('.month-timeline button').nth(1).click()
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
        assert memes.locator('.quote-tile').count() == 6
        assert memes.get_by_role('button', name='下一句').count() == 0

        heat = module('emote-heat')
        hours = heat.locator('.interactive-chart').evaluate('(el)=>QQ_CHARTS.getInstanceByDom(el).getOption().yAxis[0].data')
        numbers = [int(value.split()[0]) for value in hours]
        assert numbers == list(range(24)), hours

        monthly = module('cmp-monthOverMonth')
        assert monthly.locator('select').count() == 0
        monthly.locator('.month-timeline button').nth(1).click()
        assert monthly.locator('.month-timeline button[aria-pressed=true]').count() == 1

        glyphs = module('emoji-top')
        glyphs.locator('.glyph-gallery button').nth(1).click()
        assert glyphs.locator('.hero-number').inner_text() == glyphs.locator('.glyph-symbol').nth(1).inner_text()
        assert module('word-habit').locator('.habit-portrait').count() > 0
        assert module('person-rename').locator('.name-passport .name-tags').count() > 0
        assert module('cmp-monthlyChampion').locator('.month-champion .member-avatar').count() > 0
        types = module('play-mbti')
        types.locator('.type-card-grid button').nth(1).click()
        assert types.locator('.type-card-grid button[aria-pressed=true]').count() == 1
        assert module('msg-flood').locator('.streak-ticket').count() > 0
        assert module('time-golden').locator('.moment-value').count() == 1
        stickers = module('pack-top')
        assert stickers.locator('.sticker-card').count() <= 6
        stickers.locator('.sticker-card').first.click()
        assert stickers.locator('dialog[open] img').count() == 1
        stickers.get_by_role('button', name='关闭', exact=True).click()
        assert stickers.locator('dialog').count() == 0

        ranks = module('msg-count')
        assert ranks.locator('.podium-person').count() == 3
        details = ranks.locator('.chart-data-details')
        assert details.locator('.rank-row').count() == 0  # Lazy, additional ranks.
        details.locator(':scope > summary').click()
        page.wait_for_function('(el)=>el.querySelectorAll(".rank-row").length>6', arg=details.element_handle())
        assert details.locator('.rank-row').count() > 6
        pid = snapshot['roster'][-1]['pid']
        expected = page.evaluate('(pid)=>__REPORT_DATA__.reader.outputs["msg.count::main"].rows[pid]', pid)
        group_y = page.evaluate('window.scrollY')
        group_title = page.title()
        page.locator('.personal-entry').click()
        personal = page.get_by_role('main', name='个人群聊报告')
        assert page.locator('dialog').count() == 0
        assert page.url.endswith('#personal')
        personal.locator('input').fill(pid)
        personal.get_by_role('button', name='找找我', exact=True).click()
        assert personal.locator('.personal-hero h1').inner_text() == snapshot['roster'][-1]['name']
        assert str(expected['rank']) in personal.locator('.personal-opening .personal-rank').first.inner_text()
        assert personal.locator('.personal-chapter').count() == 9
        assert personal.locator('.interactive-chart').count() >= 1
        page.screenshot(path=str(ROOT / 'tools/out/standard-personal-mobile.png'))
        personal.locator('.personal-domain > summary').first.click()
        personal.locator('.personal-domain .personal-stat').first.wait_for(state='attached')
        assert personal.locator('.personal-domain .personal-stat').count() > 0
        personal.get_by_role('button', name='返回群聊报告').click()
        page.wait_for_function('!document.body.classList.contains("personal-route")')
        assert expected['display'] in ranks.locator('.your-result').inner_text()
        assert '全群第 ' + str(expected['rank']) + ' 名' in ranks.locator('.your-result').inner_text()
        assert abs(page.evaluate('window.scrollY') - group_y) < 3, (page.evaluate('window.scrollY'), group_y)
        assert page.title() == group_title
        # Browser forward/back recognizes the independent reading route too.
        page.go_forward()
        page.wait_for_function('document.body.classList.contains("personal-route")')
        assert snapshot['roster'][-1]['name'] in page.title()
        personal.get_by_role('button', name='返回群聊报告').click()
        page.wait_for_function('!document.body.classList.contains("personal-route")')
        ranks.locator('.podium-person .member-avatar').first.click()
        assert personal.is_visible()
        assert personal.locator('.personal-partner').count() == 3
        record_count = page.evaluate('STANDARD_CHARTS.charts().length')
        personal.locator('.personal-hero .member-avatar').click()
        assert page.evaluate('STANDARD_CHARTS.charts().length') == record_count
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
        personal.get_by_role('button', name='返回群聊报告').click()
        page.wait_for_function('!document.body.classList.contains("personal-route")')
        assert expected['display'] in ranks.locator('.your-result').inner_text()

        # A large graph draws a bounded subset and can still find peripheral members.
        stress = page.evaluate('''() => {
            const el=document.createElement('section');document.body.appendChild(el);el.style.width='350px';
            const nodes=Array.from({length:2000},(_,i)=>({key:String(i),name:'成员'+String(i).padStart(4,'0')}));
            const edges=[];for(let i=0;i<2000;i++)for(let j=1;j<=20;j++)edges.push({source:String(i),target:String((i+j)%2000),value:j});
            const start=performance.now();STANDARD_CHARTS.render({prim:'graph',nodes,edges},el,{title:'大群测试',itemId:'social.reply'},{layout:'ego'},{avatarUrl:()=>'',name:k=>k});
            el.id='network-stress';return {ms:performance.now()-start};
        }''')
        large = page.locator('#network-stress')
        large.scroll_into_view_if_needed()
        page.wait_for_timeout(120)
        def graph_option():
            return large.locator('.interactive-chart').evaluate('(el)=>QQ_CHARTS.getInstanceByDom(el).getOption().series[0]')
        assert len(graph_option()['data']) <= 13 and len(graph_option()['links']) <= 60
        large.locator('input').fill('成员1999')
        large.get_by_role('button', name='成员1999', exact=True).click()
        assert any(n['id'] == '1999' for n in graph_option()['data'])
        large.get_by_role('button', name='关系概览', exact=True).click()
        assert len(graph_option()['data']) <= 20 and len(graph_option()['links']) <= 60
        large.get_by_role('button', name='局部矩阵', exact=True).click()
        assert graph_option()['type'] == 'heatmap' and len(graph_option()['data']) <= 60
        print('2,000 members / 40,000 edges: bounded graph preparation %.1f ms' % stress['ms'])
        large.evaluate('(el)=>el.remove()')

        # Disposed offscreen charts must restore when returning to their page.
        pairs = module('social-balance')
        assert pairs.locator('.interactive-chart svg').count() == 1
        assert not errors, errors
        assert not requests, requests
        # Transitions run for ordinary motion preferences and stop for reduced motion.
        page.emulate_media(reduced_motion='no-preference')
        page.evaluate('QQ_STAGE.goTo(0)')
        page.wait_for_timeout(600)
        page.evaluate('QQ_STAGE.goTo(1)')
        page.wait_for_function('document.querySelectorAll(".sc.is-active .scene-body").length && document.querySelector(".sc.is-active .scene-body").getAnimations().length > 0')
        page.emulate_media(reduced_motion='reduce')
        page.wait_for_timeout(500)
        page.evaluate('QQ_STAGE.goTo(2)')
        page.wait_for_timeout(150)
        assert page.evaluate('document.querySelector(".sc.is-active .scene-body").getAnimations().length') == 0
        browser.close()
    print('Standard interactions: clock, pairs, bounded 2,000-member network, cloud, month tabs, quote wall, glyphs, name/word cards, month champions, personal stories/history/ranks, chart cleanup, motion; no unapproved external requests')


if __name__ == '__main__':
    main()
