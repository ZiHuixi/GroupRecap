"""Exercise the desktop workspace against a running local development server.

Run after building web/dist. Creates and removes its own synthetic analyses.
Optional --real-id only reads the existing real report for visual checks.
"""
from pathlib import Path
import argparse
import json
import re
import time

from playwright.sync_api import sync_playwright, expect, Error

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://127.0.0.1:8765')
    parser.add_argument('--browser', default='C:/Program Files/Google/Chrome/Application/chrome.exe')
    parser.add_argument('--real-id', default='')
    args = parser.parse_args()
    output = ROOT / 'tools/out'
    output.mkdir(exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.browser, headless=True)
        context = browser.new_context(viewport={'width': 1440, 'height': 1000})
        api = context.request
        response = api.post(args.url + '/api/analysis/sync', multipart={
            'file': {'name': 'editor-check.json', 'mimeType': 'application/json',
                     'buffer': (ROOT / 'templates/_toolkit/dataset/corpus.json').read_bytes()}})
        assert response.ok, response.text()
        first = response.json()
        original_id = first['analysisId']
        created = [original_id]
        held_avatars = []
        page = context.new_page()
        errors = []
        html_requests=[]
        page.on('request',lambda request:html_requests.append(request.url) if request.url.endswith('/html') else None)
        page.on('pageerror', lambda error: errors.append(str(error)))
        try:
            page.goto(args.url + '/#/select/' + original_id)
            page.wait_for_selector('.outline-entry', timeout=60000)
            expect(page.locator('.outline-entry')).to_have_count(48)
            inspector = page.locator('.workspace-inspector')
            title = inspector.locator('input[type=text]').first
            baseline_title = title.input_value()
            title.fill('Editor smoke title')
            title.blur()
            expect(page.get_by_role('button', name='↶ 撤销')).to_be_enabled()
            page.get_by_role('button', name='↶ 撤销').click()
            expect(title).to_have_value(baseline_title)
            page.get_by_role('button', name='↷ 重做').click()
            expect(title).to_have_value('Editor smoke title')
            page.get_by_role('button', name='↶ 撤销').click()
            page.wait_for_timeout(600)
            expect(page.frame_locator('iframe.pe-frame.is-front').locator('[data-scene]:visible')).to_have_count(1, timeout=30000)
            # Editing reuses the ready document: typing must not re-fetch HTML.
            expect(page.locator('.workspace-header')).not_to_contain_text('报告总览')
            initial_requests=len(html_requests)
            title.fill('Runtime reuse check'); title.blur()
            expect(page.frame_locator('iframe.pe-frame.is-front').locator('[data-scene]:visible')).to_contain_text('Runtime reuse check')
            assert len(html_requests)==initial_requests
            title.fill(baseline_title);title.blur()
            rank_index=next(i for i,scene in enumerate(api.get(args.url+'/api/analysis/'+original_id+'/scene').json()['scenes']) if any(m.get('module')=='msg-count' for m in scene['modules']))
            page.locator('.outline-screen').nth(rank_index).click()
            initial=inspector.get_by_label('首屏显示条数',exact=True)
            expanded=inspector.get_by_label('展开后最多显示',exact=True)
            initial.fill('2');initial.blur();expanded.fill('8');expanded.blur()
            rank_frame=page.frame_locator('iframe.pe-frame.is-front')
            expect(rank_frame.locator('[data-scene]:visible .podium-person')).to_have_count(2)
            expect(rank_frame.locator('[data-scene]:visible .chart-data-details summary')).to_contain_text('8')
            initial.fill('4');initial.blur()
            expect(rank_frame.locator('[data-scene]:visible .podium-person, [data-scene]:visible .portrait-rank')).to_have_count(4)
            expect(rank_frame.locator('[data-scene]:visible .chart-data-details summary')).to_contain_text('8')
            expanded.fill('5');expanded.blur()
            expect(rank_frame.locator('[data-scene]:visible .chart-data-details summary')).to_contain_text('5')
            expect(rank_frame.locator('[data-scene]:visible .podium-person, [data-scene]:visible .portrait-rank')).to_have_count(4)
            initial.fill('6');initial.blur();expanded.fill('20');expanded.blur()
            page.get_by_role('button',name='放大预览',exact=True).click()
            large=page.get_by_role('dialog',name='放大预览',exact=True)
            large.get_by_role('button',name='宽屏阅读',exact=True).click()
            expect(large.locator('iframe')).to_have_css('width','720px')
            large.get_by_role('button',name='关闭',exact=True).click()
            page.locator('.outline-screen').first.click()
            page.get_by_role('button', name='交互试读', exact=True).click()
            # CSS zoom on the iframe confuses Playwright's viewport hit test
            # for fixed controls; exercise the theme's native action directly.
            page.frame_locator('iframe.pe-frame.is-front').locator('.personal-entry').evaluate('node=>node.click()')
            expect(page.frame_locator('iframe.pe-frame.is-front').locator('body')).to_have_class(re.compile('personal-route'))
            page.get_by_role('button', name='返回编辑', exact=True).click()
            expect(page.frame_locator('iframe.pe-frame.is-front').locator('body')).not_to_have_class(re.compile('personal-route'), timeout=30000)
            page.locator('.outline-screen').nth(3).click()
            page.get_by_label('移动当前屏到').select_option('0')
            expect(page.locator('.outline-screen').first).to_contain_text('24 小时')
            page.get_by_role('button', name='↶ 撤销').click()
            expect(page.locator('.outline-screen').first).to_contain_text('报告封面')
            page.locator('.outline-screen').first.click()
            page.get_by_role('button', name='删除屏', exact=True).click()
            expect(page.locator('.outline-entry')).to_have_count(47)
            page.get_by_role('button', name='↶ 撤销').click()
            expect(page.locator('.outline-entry')).to_have_count(48)

            page.locator('.outline-screen').nth(4).click()
            page.get_by_role('button', name='＋ 内容库', exact=True).click()
            page.locator('.lib-search-input').fill('深夜份额')
            page.locator('.lib-row').first.click()
            page.locator('.lib-row').filter(has_text='半屏').first.click()
            replacement = page.locator('.insert-dialog')
            expect(replacement.locator('select').first).to_have_value('replace')
            preview = page.frame_locator('.insert-dialog iframe')
            expect(preview.locator('[data-scene]:visible [data-slot]')).to_have_count(2, timeout=30000)
            replacement.get_by_role('button', name='取消', exact=True).click()

            page.locator('.lib-search-input').fill('群聊概览')
            page.locator('.lib-row').first.click()
            group_preview = page.locator('.insert-dialog')
            expect(group_preview.get_by_role('button', name='下一屏', exact=True)).to_be_visible(timeout=30000)
            group_preview.get_by_role('button', name='下一屏', exact=True).click()
            expect(page.frame_locator('.insert-dialog iframe').locator('[data-scene]:visible')).to_have_count(1)
            group_preview.get_by_role('button', name='取消', exact=True).click()
            page.get_by_role('button', name=re.compile('报告大纲')).click()

            def choose_cover():
                page.get_by_role('button', name='＋ 内容库', exact=True).click()
                page.locator('.lib-search-input').fill('报告封面')
                page.locator('.lib-row').first.click()
                page.wait_for_selector('.insert-dialog iframe', timeout=30000)
                expect(page.frame_locator('.insert-dialog iframe').locator('[data-scene]:visible')).to_have_count(1)

            choose_cover()
            expect(page.locator('.outline-entry')).to_have_count(0)  # Library tab, no document mutation.
            page.locator('.insert-dialog').get_by_role('button', name='取消', exact=True).click()
            choose_cover()
            page.locator('.insert-dialog').get_by_role('button', name='确认插入', exact=True).click()
            expect(page.locator('.outline-entry')).to_have_count(49)
            page.get_by_role('button', name='↶ 撤销').click()
            expect(page.locator('.outline-entry')).to_have_count(48)

            page.get_by_role('button', name='个人报告', exact=True).click()
            expect(page.locator('.outline-entry')).to_have_count(9)
            expect(page.frame_locator('iframe.pe-frame.is-front').locator('[data-scene]:visible h1')).to_contain_text(first['roster'][0]['name'])
            person_title = inspector.locator('input[type=text]').first
            person_title.fill('Personal layout survives')
            person_title.blur()
            page.get_by_role('button', name='群聊报告', exact=True).click()
            expect(page.locator('.outline-entry')).to_have_count(48)
            page.get_by_role('button', name='个人报告', exact=True).click()
            expect(person_title).to_have_value('Personal layout survives')
            page.get_by_role('button', name='群聊报告', exact=True).click()
            expect(page.locator('.outline-entry')).to_have_count(48)

            page.get_by_role('button', name='数据校对', exact=True).click()
            review = page.locator('.review-window')
            review.wait_for(timeout=30000)
            expect(review.locator('.review-sources button')).not_to_have_count(0)
            assert review.locator('.review-sources button').count() < 100
            review.get_by_label('查找校对分析项').fill('msg.count')
            review.locator('.review-sources button').first.click()
            review.locator('tbody tr').first.wait_for()
            review.get_by_role('button', name='标记已检查', exact=True).click()
            expect(review.get_by_role('button', name='撤销已检查')).to_be_visible()
            picked = review.locator('tbody tr').first.locator('input').first
            picked.check()
            review.get_by_role('button', name=re.compile('加入账号排除')).click()
            rejected_word = next(iter(first['measures']['word.cloud']['main']['rows']))
            review.locator('textarea').fill(rejected_word)
            review.get_by_role('button', name='加入待排除词', exact=True).click()
            review.get_by_role('button', name=re.compile('应用 2 项')).click()
            page.wait_for_url(re.compile('/select/(?!' + re.escape(original_id) + ')'), timeout=60000)
            child_id = page.url.split('/select/')[-1]
            created.append(child_id)
            page.wait_for_selector('.outline-entry', timeout=60000)
            child = api.get(args.url + '/api/analysis/' + child_id).json()
            assert child['group']['analyzedMessages'] < first['group']['analyzedMessages']
            assert rejected_word not in child['measures']['word.cloud']['main']['rows']
            saved = api.get(args.url + '/api/plans/' + child_id).json()['plan']
            assert saved['personal']['overrides'], 'Personal layout lost during correction'
            assert api.get(args.url + '/api/analysis/' + child_id + '/review').json()['checked'] == []
            assert api.get(args.url + '/api/analysis/' + original_id).json() == first
            exported = api.post(args.url + '/api/analysis/' + child_id + '/exports', data={})
            assert exported.ok, exported.text()
            assert exported.json()['site']['deployedBytes'] < 100000000

            if args.real_id:
                # Leave avatar requests unresolved: preview readiness must
                # follow content, rather than the iframe's image-load event.
                context.route(re.compile(r'https://q1\.qlogo\.cn/'), lambda route: held_avatars.append(route))
                page.goto(args.url + '/#/select/' + args.real_id)
                page.wait_for_selector('.outline-entry', timeout=60000)
                expect(page.frame_locator('iframe.pe-frame.is-front').locator('[data-scene]:visible')).to_have_count(1, timeout=30000)
                for width, height in [(1366, 768), (1440, 1000), (1920, 1080)]:
                    page.set_viewport_size({'width': width, 'height': height})
                    page.wait_for_timeout(500)
                    bounds = page.evaluate('({w:innerWidth,h:innerHeight,bw:document.body.scrollWidth,bh:document.body.scrollHeight})')
                    assert bounds['bw'] <= bounds['w'] + 2 and bounds['bh'] <= bounds['h'] + 2, bounds
                    page.screenshot(path=str(output / f'editor-workspace-{width}.png'))
                page.locator('.outline-screen').nth(3).click()
                expect(page.frame_locator('iframe.pe-frame.is-front').locator('[data-scene]:visible')).to_have_count(1, timeout=30000)
                page.get_by_role('button', name='数据校对', exact=True).click()
                review.get_by_label('查找校对分析项').fill('msg.count')
                review.locator('.review-sources button').first.click()
                expect(review.locator('tbody tr')).to_have_count(100)
                review.get_by_role('button', name='下一页', exact=True).click()
                expect(review.locator('tbody tr')).to_have_count(100)
                page.screenshot(path=str(output / 'editor-review-real.png'))
            assert not errors, errors
            print(json.dumps({'ok': True, 'checks': ['runtime reuse', 'independent initial/expanded counts', 'large preview', 'history', 'move', 'remove', 'insertion preview/cancel/confirm',
                'independent personal layout', 'review candidates and marks', 'member/word reanalysis',
                'layout preservation', 'Drop export', 'desktop geometry'], 'pageErrors': errors}))
        finally:
            for route in held_avatars:
                try:
                    route.abort()
                except Error as error:
                    if 'already handled' not in str(error):
                        raise
            page.wait_for_timeout(100)
            context.unroute(re.compile(r'https://q1\.qlogo\.cn/'))
            # Children first: the input lease remains live until the parent is removed.
            for analysis_id in reversed(created):
                api.delete(args.url + '/api/analysis/' + analysis_id)
            browser.close()


if __name__ == '__main__':
    main()
