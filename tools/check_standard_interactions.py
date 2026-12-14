"""Exercise the standard theme through real browser clicks on synthetic facts."""
from pathlib import Path
import argparse
from base64 import b64encode
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.theme import browser_open, load_analysis, module_node, preview_avatars
from app.declare.avatars import REMOTE_AVATAR
from app.compose.expand import expand
from app.deliver import html
from app.deliver.analysis import render_analysis
from app.deliver.shared_assets import shared_asset_path


def main():
    from playwright.sync_api import expect, sync_playwright
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser', default='')
    parser.add_argument('--analysis', default='')
    parser.add_argument('--avatars', default='')
    args = parser.parse_args()
    folder = ROOT / 'templates/standard'
    manifest = html.read_manifest(folder)
    snapshot = load_analysis(args.analysis)
    # The sample's qualifying pairs can all tie at 2 ↔ 2. Keep those overlapping
    # points for the pager and add a distinct tap target only in this test.
    if not args.analysis:
        rows = snapshot['measures']['social.balance']['main']['rows']
        positions = {(r['x']['balance'], r['v']) for r in rows.values()}
        if len(positions) == 1:
            people = [person['pid'] for person in snapshot['roster']]
            used = {frozenset((r['x']['a'], r['x']['b'])) for r in rows.values()}
            a, b = next((a, b) for a in people for b in people if a != b and frozenset((a, b)) not in used)
            rows['tap-target'] = dict(v=11, x=dict(a=a, b=b, forward=6, backward=5, balance=5 / 6))
    face = shared_asset_path(folder.parent, 'qq-faces/0.webp')
    sticker_url = 'data:image/webp;base64,' + b64encode(face.read_bytes()).decode('ascii')
    sticker_keys = snapshot['measures'].get('pack.top', {}).get('main', {}).get('rows', {})
    media = {'images': dict.fromkeys(sticker_keys, sticker_url), 'personal': {}, 'summary': {}}
    modules = ['time-hour', 'social-balance', 'social-reply',
               'word-cloud', 'cmp-halfYear', 'rel-closest', 'word-punctPersona',
               'meme-hot', 'emote-heat', 'msg-count', 'emoji-top', 'word-habit', 'person-rename',
               'cmp-monthlyChampion', 'play-mbti', 'msg-flood', 'time-golden', 'pack-top']
    plan = {'theme': 'standard', 'mode': 'custom',
            'items': [module_node(manifest, key, i) for i, key in enumerate(modules)]}
    layout = expand(manifest, snapshot, plan)
    available = {instance['module'] for scene in layout['scenes'] for instance in scene['modules']}
    target = ROOT / 'tools/out/standard-interactions.html'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_analysis(snapshot, layout,
                                      avatars=preview_avatars(snapshot, args.avatars), media=media), encoding='utf8')
    with sync_playwright() as pw:
        browser = browser_open(pw, args.browser)
        page = browser.new_page(viewport={'width': 390, 'height': 844},
                                is_mobile=True, has_touch=True, reduced_motion='reduce')
        page.set_default_timeout(10000)
        errors, requests = [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('request', lambda request: requests.append(request.url) if request.url.startswith(('http:', 'https:')) and not REMOTE_AVATAR.fullmatch(request.url) else None)
        page.goto(target.as_uri())

        def module(key):
            node = page.locator('[data-mod="' + key + '"]')
            node.scroll_into_view_if_needed()
            page.wait_for_timeout(80)
            return node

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
        pager = pairs.locator('.pair-pager span')
        selected = int(pager.inner_text().split('/')[0]) - 1
        chart = pairs.locator('.balance-scatter')
        chart.scroll_into_view_if_needed()
        point, overlapping = chart.evaluate('''(el, selected) => {
            const plot = QQ_CHARTS.getInstanceByDom(el);
            const points = plot.getOption().series[0].data;
            const samePosition = (a, b) => a.value.every((value, i) => value === b.value[i]);
            const current = points.find(row => row.pairIndex === selected);
            const target = points.find(row => !samePosition(row, current));
            if (!target) throw new Error('散点点击检查需要至少两个不同的坐标');
            const [x, y] = plot.convertToPixel({seriesIndex: 0}, target.value);
            const rect = el.getBoundingClientRect();
            return [[rect.left + x, rect.top + y],
                    points.filter(row => samePosition(row, target)).map(row => row.pairIndex + 1)];
        }''', selected)
        page.touchscreen.tap(*point)
        expect(pager).to_have_text(re.compile(r'^(?:' + '|'.join(map(str, overlapping)) + r') / '))

        graph = module('social-reply')
        graph.get_by_role('button', name='局部矩阵', exact=True).click()
        assert graph.locator('.interactive-chart').evaluate('(el)=>QQ_CHARTS.getInstanceByDom(el).getOption().series[0].type') == 'heatmap'
        graph.get_by_role('button', name='关系概览', exact=True).click()
        expect(graph.get_by_role('button', name='关系概览', exact=True)).to_have_attribute('aria-pressed', 'true')
        assert graph.locator('.interactive-chart').evaluate('(el)=>QQ_CHARTS.getInstanceByDom(el).getOption().series[0].type') == 'graph'

        cloud = module('word-cloud')
        svg_text = cloud.locator('.expressive-cloud text').first
        svg_text.click()
        assert cloud.locator('.hero-kicker').inner_text() == '我们常说的这一个词'

        changes = module('cmp-halfYear')
        before = changes.locator('.hero-kicker').inner_text()
        changes.locator('.month-timeline button').nth(1).click()
        assert changes.locator('.hero-kicker').inner_text() != before

        connection = module('rel-closest')
        assert connection.locator('select').count() == 0
        assert connection.locator('.pair-rank-story').count() > 1
        assert connection.locator('.pair-rank-story .story-person').count() >= 4

        vector = module('word-punctPersona')
        assert vector.locator('select').count() == 0
        assert vector.locator('.category-story').count() > 0
        assert '有效样本' in vector.inner_text()

        memes = module('meme-hot')
        assert memes.locator('.quote-tile').count() == 6
        assert memes.get_by_role('button', name='下一句').count() == 0

        heat = module('emote-heat')
        hours = heat.locator('.interactive-chart').evaluate('(el)=>QQ_CHARTS.getInstanceByDom(el).getOption().yAxis[0].data')
        numbers = [int(value.split()[0]) for value in hours]
        assert numbers == list(range(24)), hours

        if 'emoji-top' in available:
            glyphs = module('emoji-top')
            glyphs.locator('.glyph-gallery button').nth(1).click()
            assert glyphs.locator('.hero-number').inner_text() == glyphs.locator('.glyph-symbol').nth(1).inner_text()
        else:
            print('跳过 emoji-top：当前样例没有符合展示条件的数据')
        assert module('word-habit').locator('.habit-portrait, .rank-row').count() > 0
        if 'person-rename' in available:
            assert module('person-rename').locator('.name-passport .name-tags').count() > 0
        else:
            print('跳过 person-rename：当前样例没有符合展示条件的数据')
        assert module('cmp-monthlyChampion').locator('.podium-month .story-person').count() > 0
        types = module('play-mbti')
        types.locator('.type-card-grid button').nth(1).click()
        assert types.locator('.type-card-grid button[aria-pressed=true]').count() == 1
        assert module('msg-flood').locator('.streak-ticket').count() > 0
        assert module('time-golden').locator('.record-story').count() > 1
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
        who = snapshot['roster'][-1]
        expected = page.evaluate('(pid)=>__REPORT_DATA__.reader.outputs["msg.count::main"].rows[pid]', who['pid'])
        group_y = page.evaluate('window.scrollY')
        group_title = page.title()
        page.locator('.personal-entry').click()
        finder = page.get_by_role('dialog', name='找到自己')
        finder.get_by_role('searchbox').fill(who['address'] if snapshot['addressing'] == 'uin' else who['name'])
        finder.get_by_role('button', name='查找', exact=True).click()
        personal = page.get_by_role('main', name='个人群聊报告')
        expect(personal.locator('.pr-name-button, .pr-name-static')).to_contain_text(who['name'])
        assert page.url.endswith('#personal/' + who['pid'])
        story_ids = personal.locator('[data-scene]').evaluate_all('nodes => nodes.map(n => n.dataset.scene)')
        assert story_ids == page.evaluate('pid => QQ_STAGE.personalScenes(pid).map(scene => scene.id)', who['pid'])
        assert str(expected['rank']) in personal.locator('.pr-message-count .pr-rank').first.inner_text()
        personal.get_by_role('button', name='浏览成员', exact=True).click()
        other = snapshot['roster'][0]
        switcher = page.get_by_role('dialog', name='换位群友')
        switcher.get_by_role('searchbox').fill(other['address'] if snapshot['addressing'] == 'uin' else other['name'])
        switcher.get_by_role('button', name='查找', exact=True).click()
        expect(personal.locator('.pr-name-button, .pr-name-static')).to_contain_text(other['name'])
        assert page.evaluate('STANDARD_PERSONAL.selected()') == who['pid']
        personal.get_by_role('button', name='返回群聊 Recap').click()
        expect(personal).to_be_hidden()
        assert expected['display'] in ranks.locator('.your-result').inner_text()
        assert '全群第 ' + str(expected['rank']) + ' 名' in ranks.locator('.your-result').inner_text()
        assert abs(page.evaluate('window.scrollY') - group_y) < 3, (page.evaluate('window.scrollY'), group_y)
        assert page.title() == group_title
        page.go_forward()
        expect(personal.locator('.pr-name-button, .pr-name-static')).to_contain_text(other['name'])
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
        personal.get_by_role('button', name='返回群聊 Recap').click()
        expect(personal).to_be_hidden()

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
