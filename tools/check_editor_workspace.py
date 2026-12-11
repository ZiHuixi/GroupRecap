"""Exercise the desktop workspace against a running local development server.

Run after building web/dist with a completed NapCat capture of synthetic QA data.
The check creates a fresh analysis and removes it when finished.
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
    parser.add_argument('--task-id', required=True, help='已完成的 NapCat 测试获取任务 ID')
    args = parser.parse_args()
    output = ROOT / 'tools/out'
    output.mkdir(exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.browser, headless=True)
        context = browser.new_context(viewport={'width': 1440, 'height': 1000})
        api = context.request
        task_url = f'{args.url}/api/napcat/tasks/{args.task_id}'
        task = api.get(task_url)
        assert task.ok, task.text()
        assert task.json()['status'] in ('complete', 'complete_with_warnings'), task.text()
        assert all(row['done'] for row in task.json().get('analyses', [])), '本任务有分析正在运行'
        response = api.post(task_url + '/analyze', data={})
        assert response.ok, response.text()
        original_id = response.json()['analysisId']
        report_url = f'{args.url}/api/analysis/{original_id}'
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            status = api.get(report_url + '/status').json()
            if status['done']:
                break
            time.sleep(.2)
        response = api.get(report_url)
        assert response.ok, response.text()
        first = response.json()
        created = [original_id]
        held_avatars = []
        page = context.new_page()
        errors = []
        html_requests=[]
        page.on('request',lambda request:html_requests.append(request.url) if request.url.endswith('/html') else None)
        page.on('pageerror', lambda error: errors.append(str(error)))
        try:
            report_url = args.url + '/api/analysis/' + original_id
            candidate_review = api.get(report_url + '/text-review?limit=1').json()
            assert api.post(report_url + '/text-review/confirm', data={'token': candidate_review['token']}).ok
            slot_plan = {'theme': 'standard', 'mode': 'custom', 'items': [
                {'id': 'slot-check', 'background': 'rows-half', 'modules': [
                    {'module': ''}, {'module': 'group-volume-half', 'source': 'group.volume::main'}]}
            ]}
            assert api.put(args.url + '/api/plans/' + original_id, data={'plan': slot_plan}).ok
            page.goto(f'{args.url}/#/reports/{original_id}/template')
            cover = page.locator('.template-cover img[src$="/standard/preview"]')
            expect(cover).to_be_visible()
            assert cover.evaluate('image => image.decode().then(() => image.naturalWidth)') > 0
            expect(page.locator('iframe')).to_have_count(0)
            assert not html_requests, html_requests
            page.get_by_role('button', name='使用此模板，进入编辑').click()
            slot_frame = page.frame_locator('iframe.pe-frame.is-front')
            expect(slot_frame.locator('[data-slot="0"].pe-selected')).to_have_count(1)
            slot_frame.locator('[data-slot="1"] [data-mod]').evaluate('module => module.click()')
            expect(slot_frame.locator('[data-slot="1"] [data-mod].pe-selected')).to_have_count(1)
            expect(page.locator('.workspace-inspector')).to_contain_text('第 2 槽')
            expect(page.locator('.workspace-inspector .gp-name')).to_contain_text('体量')
            expect(page.get_by_role('button', name='这一处改回主题默认')).to_have_count(0)

            manifest = json.loads((ROOT / 'templates/standard/manifest.json').read_text(encoding='utf-8'))
            editor_plan = {'theme': 'standard', 'mode': 'custom', 'items': [*manifest['defaultPlan'], *slot_plan['items'],
                {'id': 'rank-check', 'module': 'msg-count', 'source': 'msg.count::main'}]}
            assert api.put(args.url + '/api/plans/' + original_id, data={'plan': editor_plan}).ok
            scenes = api.get(report_url + '/scene').json()['scenes']
            group_count = len(scenes)
            page.reload()
            page.wait_for_selector('.outline-entry', timeout=60000)
            expect(page.locator('.outline-entry')).to_have_count(group_count)
            inspector = page.locator('.workspace-inspector')
            frame = page.frame_locator('iframe.pe-frame.is-front')
            cover_title = inspector.get_by_label('封面标题', exact=True)
            expect(cover_title).to_have_value('Recap')
            cover_title.fill('Cover check'); cover_title.blur()
            expect(frame.locator('.rc-cover-recap:visible')).to_have_text('Cover check')
            inspector.get_by_role('button', name='这一处改回主题默认').click()
            expect(frame.locator('.rc-cover-recap:visible')).to_have_text('Recap')
            volume_index = next(i for i, scene in enumerate(scenes) if scene['modules'][0]['module'] == 'recap-volume')
            page.locator('.outline-screen').nth(volume_index).click()
            for hidden_label in ('单位', '小字注', '最多展示记录数', '不展示的记录'):
                expect(inspector.get_by_text(hidden_label, exact=True)).to_have_count(0)
            caption = inspector.get_by_label('默认页面说明', exact=True)
            baseline_caption = caption.input_value()
            expect(frame.locator('.rc-story-copy:visible')).to_have_text(baseline_caption)
            caption.fill(''); caption.blur()
            expect(frame.locator('.rc-story-copy:visible')).to_have_count(0)
            caption.fill('Body copy check'); caption.blur()
            expect(frame.locator('.rc-story-copy:visible')).to_have_text('Body copy check')
            page.get_by_role('button', name='撤销', exact=True).click()
            expect(caption).to_have_value(baseline_caption)
            title = inspector.get_by_label('标题', exact=True)
            baseline_title = title.input_value()
            title.fill('Editor smoke title')
            title.blur()
            expect(page.get_by_role('button', name='撤销', exact=True)).to_be_enabled()
            page.get_by_role('button', name='撤销', exact=True).click()
            expect(title).to_have_value(baseline_title)
            page.get_by_role('button', name='重做', exact=True).click()
            expect(title).to_have_value('Editor smoke title')
            page.get_by_role('button', name='撤销', exact=True).click()
            page.wait_for_timeout(600)
            expect(page.frame_locator('iframe.pe-frame.is-front').locator('[data-scene]:visible')).to_have_count(1, timeout=30000)
            # Editing reuses the ready document: typing must not re-fetch HTML.
            expect(page.get_by_role('navigation', name='工作台导航')).to_be_visible()
            initial_requests=len(html_requests)
            title.fill('Runtime reuse check'); title.blur()
            expect(page.frame_locator('iframe.pe-frame.is-front').locator('[data-scene]:visible')).to_contain_text('Runtime reuse check')
            assert len(html_requests)==initial_requests
            title.fill(baseline_title);title.blur()

            voices_index = next(i for i, scene in enumerate(scenes) if scene['modules'][0]['module'] == 'recap-voices')
            page.locator('.outline-screen').nth(voices_index).click()
            voices = frame.locator('[data-mod="recap-voices"]:visible')
            ranks = voices.locator('.rc-voice-lane, .rc-voice-runner')
            count = inspector.get_by_label('本屏展示人数', exact=True)
            expect(inspector.get_by_role('tablist')).to_have_count(0)
            expect(inspector.get_by_label('标题', exact=True)).to_be_visible()
            assert inspector.evaluate("""panel => {
                const x = selector => panel.querySelector(selector).getBoundingClientRect().left;
                return x('.inspector-title strong') === x('.gp-name');
            }""")
            expect(inspector.locator('.gp-source, .gp-review')).to_have_count(0)
            assert inspector.get_by_label('标题', exact=True).evaluate("""input => {
                const label = input.previousElementSibling.getBoundingClientRect();
                const box = input.getBoundingClientRect();
                return label.left === box.left && label.bottom <= box.top;
            }""")
            page.get_by_role('button', name='数据校对', exact=True).click()
            voice_review = page.get_by_role('dialog', name='数据校对')
            expect(voice_review.locator('.review-sources button.on')).to_be_visible()
            expect(voice_review.locator('.review-sources button.on')).to_have_text(re.compile('消息|发言|字数'))
            voice_review.get_by_role('button', name='关闭').click()
            selected = page.locator('.outline-entry.selected')
            expect(selected.locator('.outline-modules button')).to_have_count(0)
            controls = selected.get_by_role('group', name='屏幕操作')
            expect(controls.locator('button, select')).to_have_count(5)
            expect(controls.locator('button svg')).to_have_count(4)
            assert controls.locator('button, select').evaluate_all(
                'items => new Set(items.map(item => Math.round(item.getBoundingClientRect().top + item.offsetHeight / 2))).size'
            ) == 1
            expect(ranks).to_have_count(6)
            count.fill('3'); count.blur()
            expect(ranks).to_have_count(3)
            expect(voices.locator('.rc-voice-kicker')).to_have_text('TOP / 03')
            page.get_by_role('button', name='撤销', exact=True).click()
            expect(ranks).to_have_count(6)

            lengths_index = next(i for i, scene in enumerate(scenes) if scene['modules'][0]['module'] == 'recap-lengths')
            page.locator('.outline-screen').nth(lengths_index).click()
            lengths = frame.locator('[data-mod="recap-lengths"]:visible')
            average = inspector.get_by_role('checkbox', name='显示平均字数', exact=True)
            expect(average).to_be_checked()
            expect(lengths.get_by_role('button', name='平均字数', exact=True)).to_be_visible()
            average.uncheck()
            expect(lengths.get_by_role('button', name='平均字数', exact=True)).to_have_count(0)
            expect(lengths.get_by_role('button', name='极短消息', exact=True)).to_have_attribute('aria-pressed', 'true')
            page.get_by_role('button', name='撤销', exact=True).click()
            expect(average).to_be_checked()
            expect(lengths.get_by_role('button', name='平均字数', exact=True)).to_be_visible()

            page.get_by_role('button', name='个人报告', exact=True).click()
            page.locator('.outline-screen').first.click()
            identity = frame.locator('[data-mod="personal-recap.identity"]:visible')
            show_ranks = inspector.get_by_role('checkbox', name='显示全群名次')
            expect(show_ranks).to_be_checked()
            expect(identity.locator('.pr-rank').first).to_be_visible()
            show_ranks.uncheck()
            expect(identity.locator('.pr-rank')).to_have_count(0)
            show_ranks.check()
            expect(identity.locator('.pr-rank').first).to_be_visible()
            page.get_by_role('button', name='群聊报告', exact=True).click()

            rank_index=next(i for i,scene in enumerate(scenes) if scene['id'] == 'rank-check')
            page.locator('.outline-screen').nth(rank_index).click()
            initial=inspector.get_by_label('首屏显示条数',exact=True)
            expanded=inspector.get_by_label('最多展示记录数',exact=True)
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
            note = inspector.get_by_label('小字注', exact=True)
            note.fill('Ranking note check'); note.blur()
            expect(rank_frame.locator('[data-scene]:visible .module-note')).to_have_text('Ranking note check')
            expect(inspector.get_by_label('单位', exact=True)).to_have_count(0)
            if args.settings_only:
                assert not errors, errors
                print('Module settings browser checks passed')
                return
            initial.fill('6');initial.blur();expanded.fill('20');expanded.blur()
            page.locator('.outline-screen').first.click()
            page.get_by_role('button', name='试读报告', exact=True).click()
            expect(page.locator('.workspace-inspector')).to_be_hidden()
            expect(page.frame_locator('iframe.pe-frame.is-front').locator('[data-scene]:visible')).to_have_count(group_count)
            # CSS zoom on the iframe confuses Playwright's viewport hit test
            # for fixed controls; exercise the theme's native action directly.
            page.frame_locator('iframe.pe-frame.is-front').locator('.rc-self-open').first.evaluate('node=>node.click()')
            reading = page.frame_locator('iframe.pe-frame.is-front')
            expect(reading.locator('.personal-find-dialog[open], body.personal-route').first).to_be_visible()
            page.get_by_role('button', name='返回编辑', exact=True).click()
            expect(page.frame_locator('iframe.pe-frame.is-front').locator('body')).not_to_have_class(re.compile('personal-route'), timeout=30000)
            first_title = page.locator('.outline-screen strong').first.inner_text()
            moved_title = page.locator('.outline-screen strong').nth(3).inner_text()
            page.locator('.outline-screen').nth(3).click()
            page.get_by_label('移动当前屏到').select_option('0')
            expect(page.locator('.outline-screen').first).to_contain_text(moved_title)
            page.get_by_role('button', name='撤销', exact=True).click()
            expect(page.locator('.outline-screen').first).to_contain_text(first_title)
            page.locator('.outline-screen').first.click()
            page.locator('.outline-controls').get_by_role('button', name='删除', exact=True).click()
            expect(page.locator('.outline-entry')).to_have_count(group_count - 1)
            page.get_by_role('button', name='撤销', exact=True).click()
            expect(page.locator('.outline-entry')).to_have_count(group_count)

            half_index = next(index for index, scene in enumerate(scenes) if scene['tier'] == 'half')
            page.locator('.outline-screen').nth(half_index).click()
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
            expect(page.locator('.outline-entry')).to_have_count(group_count + 1)
            page.get_by_role('button', name='撤销', exact=True).click()
            expect(page.locator('.outline-entry')).to_have_count(group_count)

            page.get_by_role('button', name='个人报告', exact=True).click()
            member = page.get_by_label('预览成员', exact=True).input_value()
            personal_count = len(api.post(report_url + '/scene', data={'scope': 'person', 'member': member, 'plan': editor_plan}).json()['scenes'])
            expect(page.locator('.outline-entry')).to_have_count(personal_count)
            page.locator('.outline-screen').first.click()
            expect(page.frame_locator('iframe.pe-frame.is-front').locator(
                '[data-scene]:visible .pr-name-button, [data-scene]:visible .pr-name-static').filter(
                has_text=first['roster'][0]['name']).first).to_be_visible(timeout=15000)
            page.locator('.outline-screen').nth(1).click()
            person_title = inspector.get_by_label('标题', exact=True)
            person_title.fill('Personal layout survives')
            person_title.blur()
            page.get_by_role('button', name='群聊报告', exact=True).click()
            expect(page.locator('.outline-entry')).to_have_count(group_count)
            page.get_by_role('button', name='个人报告', exact=True).click()
            page.locator('.outline-screen').nth(1).click()
            expect(person_title).to_have_value('Personal layout survives')
            page.get_by_role('button', name='群聊报告', exact=True).click()
            expect(page.locator('.outline-entry')).to_have_count(group_count)

            page.get_by_role('button', name='数据校对', exact=True).click()
            review = page.locator('.review-window')
            review.wait_for(timeout=30000)
            expect(review.locator('.review-sources button')).not_to_have_count(0)
            assert review.locator('.review-sources button').count() < 100
            review.get_by_label('查找校对分析项').fill('rec.longest::main')
            review.locator('.review-sources button').first.click()
            result = review.locator('tbody tr').first
            longest_row = first['measures']['rec.longest']['main']['rows']['.']
            who = next(person['name'] for person in first['roster'] if person['pid'] == longest_row['x']['pid'])
            expect(result).to_contain_text(who)
            expect(review.get_by_role('columnheader', name='原名次')).to_have_count(0)
            result.locator('summary').click()
            expect(result.locator('blockquote')).to_be_visible()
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
            review.get_by_role('button', name='加入待排除词语', exact=True).click()
            review.get_by_role('button', name=re.compile('应用 2 项')).click()
            page.wait_for_url(re.compile(r'/reports/[^/]+/candidates$'), timeout=60000)
            child_id = page.url.rsplit('/', 2)[-2]
            assert child_id != original_id
            created.append(child_id)
            page.get_by_role('button', name='确认文字结果，继续', exact=True).click()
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
                page.goto(f'{args.url}/#/reports/{args.real_id}/edit')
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
            print(json.dumps({'ok': True, 'checks': ['static template card', 'selection after empty slot', 'runtime reuse', 'independent initial/expanded counts', 'continuous interactive preview', 'history', 'move', 'remove', 'insertion preview/cancel/confirm',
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
