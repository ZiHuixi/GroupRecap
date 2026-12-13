"""Run against an isolated Vite dev server: python web/scripts/check-text-audit-browser.py."""
import json
import sys
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.theme import browser_open

BASE = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:5179/'
OUTPUT = ROOT / 'tools/out/text-audit'
OUTPUT.mkdir(parents=True, exist_ok=True)
def review(identity):
    return {'analysisId':identity,'token':'token-'+identity,'confirmed':False,'joinedWords':[],
        'splitWords':{},'excludedWords':[],'excludedMemes':[],'mergedWords':{},'mergedMemes':{},'splitMemes':{},
        'candidates':[
            {'domain':'word','word':'原神启动','count':24,'counts':{'word.cloud::main':24},'sources':['word.cloud::main']},
            {'domain':'word','word':'超级研究','count':18,'counts':{'word.cloud::main':18,'word.cloud::dedup':10},'sources':['word.cloud::main']},
            {'domain':'word','word':'b站','count':8,'counts':{'word.cloud::main':8},'sources':['word.cloud::main']},
            {'domain':'word','word':'哔哩哔哩','count':4,'counts':{'word.cloud::main':4},'sources':['word.cloud::main']},
            *[{'domain':'word','word':'示例词'+str(i),'count':i+1,'counts':{'word.cloud::main':i+1},
                'sources':['word.cloud::main']} for i in range(45)],
            {'domain':'meme','word':'大的要来了','count':889,'counts':{'meme.hot::main':889},
                'sources':['meme.hot::main']},
            {'domain':'meme','word':'大的来','count':782,'counts':{'meme.hot::main':782},
                'sources':['meme.hot::main'],'supportScope':'review_positions',
                'variants':[{'text':'大的来','count':782},{'text':'大的来了','count':740}]},
            {'domain':'meme','word':'这下懂了','count':98,'counts':{'meme.hot::main':98},'sources':['meme.hot::main']},
            {'domain':'meme','word':'666','count':24,'counts':{'meme.numeric::main':24},'sources':['meme.numeric::main']}
        ]}

def main():
    calls, pending, errors = [], {}, []
    def context_result(route, **result):
        route.fulfill(status=200, content_type='application/x-ndjson', body=json.dumps({'type': 'result', 'result': result}) + '\n')
    with sync_playwright() as pw:
        browser = browser_open(pw, '')
        page = browser.new_page(viewport={'width':1440,'height':1000})
        page.on('pageerror', lambda e: errors.append(str(e)))
        def handler(route):
            req=route.request; parsed=urlparse(req.url);path=parsed.path
            if not path.startswith('/api/'):
                route.continue_();return
            calls.append((req.method,path))
            if path.endswith('/settings/update-status'):
                route.fulfill(json={'available':False,'templates':{}})
            elif path.endswith('/word-changes'):
                route.fulfill(json={'scope':['成员屏蔽'],'rules':['新增合并：b站 → 哔哩哔哩'],'rows':[
                    {'word':'b站','before':8,'after':None,'delta':None,'rules':[0]},
                    {'word':'哔哩哔哩','before':4,'after':12,'delta':8,'rules':[0]}]})
            elif path.endswith('/context'):
                params=parse_qs(parsed.query)
                word=params['word'][0];requested_domain=params['domain'][0];pending['last-domain']=requested_domain;pending['last-context']=params
                if word=='延迟词' and requested_domain=='word': pending['context']=route;return
                offset=bool(params.get('offset'))
                if offset:
                    assert params['offset']==['1'],params
                fixture_example={'id':'m2' if offset else 'm1','name':'群友甲','time':'2026-11-15','text':'追加原文' if offset else '😀原神启动，今晚一起玩','highlights':[] if offset else [{'start':1,'end':5}],'tokens':['原神','启动','今晚','一起','玩'],'analysisText':'原神启动，今晚一起玩','truncated':False}
                context_result(route, **{'analysisId':'demo','word':word,'available':True,'reason':None,'totalMatches':24,'matchedMessages':20,'hasMore':word=='原神启动' and not offset,'examples':[fixture_example]})
            elif path.endswith('/preview'):
                body=req.post_data_json
                assert body['text'].startswith('😀');assert 'excludedMemes' not in body
                route.fulfill(json={'original':body['text'],'before':{'text':body['text'],'tokens':['原神','启动']},'after':{'text':body['text'],'tokens':['原神启动']},'changed':True})
            elif path.endswith('/text-review') and req.method=='POST':
                body=req.post_data_json
                assert body['joinedWords']==['群友接龙']
                assert body['splitWords']=={'超级研究':['超级','研究']}
                assert body['mergedWords']=={'b站':'哔哩哔哩'}
                assert body['mergedMemes']=={'大的来':'大的要来了','这下懂了':'大的要来了'}
                assert body['splitMemes']=={'大的来':['大的来了']}
                assert body['excludedMemes']==['666']
                assert body['addedMemes']==['今天也要准点下线']
                pending['apply']=route
            elif path.endswith('/text-review'):
                identity=path.split('/')[-2]
                if identity=='old':pending['old']=route;return
                data=review(identity)
                if identity=='next':
                    data.update(hasParent=True,joinedWords=['群友接龙'],splitWords={'超级研究':['超级','研究']},
                        mergedWords={'b站':'哔哩哔哩'},excludedMemes=['666'],
                        mergedMemes={'大的来':'大的要来了','这下懂了':'大的要来了'},
                        splitMemes={'大的来':['大的来了']},addedMemes=['今天也要准点下线'])
                params=parse_qs(parsed.query)
                scope=params.get('domain',[''])[0]
                kind=params.get('kind',[''])[0]
                q=params.get('q',[''])[0].casefold()
                data['candidates']=[row for row in data['candidates']
                    if (not scope or row['domain']==scope) and
                    (not kind or row['word'].isdecimal()==(kind=='numeric')) and
                    any(q in term.casefold() for term in [row['word'],*(v['text'] for v in row.get('variants',[]))])]
                if scope=='word' and 'order' in params:
                    rows=data['candidates']
                    if not q:
                        rows.extend(dict(domain='word',word='缩写'+str(i),count=300-i,
                                         counts={'word.abbrev::main':300-i},sources=['word.abbrev::main'])
                                    for i in range(160))
                    source=params.get('source',[''])[0]
                    data['availableSources']=sorted({key for row in rows for key in row['counts']})
                    rows=[row for row in rows if not source or source in row['counts']]
                    rows.sort(key=lambda row: (params['order']==['cloud'] and 'word.cloud::main' not in row['counts'],
                                               -row['counts'].get(source,row['count'])))
                    offset,limit=int(params['offset'][0]),int(params['limit'][0])
                    data.update(total=len(rows),hasMore=offset+limit<len(rows),candidates=rows[offset:offset+limit])
                route.fulfill(json=data)
            else:route.fulfill(json={})
        page.route('**/api/**',handler)
        page.goto(BASE+'#/reports/demo/candidates');expect(page.get_by_role('heading',name='文字审核')).to_be_visible()
        expect(page.locator('.candidate-row')).to_have_count(40)
        expect(page.locator('.app-diagnostic')).to_have_count(0)
        expect(page.locator('.candidate-index').first).to_have_text('1')
        expect(page.locator('.audit-pagination')).to_contain_text('209 项 · 1 / 6 页')
        expect(page.locator('.word-button').first).to_have_text('示例词44')
        order=page.get_by_label('词语排序')
        order.select_option('count')
        expect(page.locator('.word-button').first).to_have_text('缩写0')
        source=page.get_by_label('筛选来源')
        source.select_option('word.cloud::dedup')
        expect(page.locator('.audit-pagination')).to_contain_text('1 项 · 1 / 1 页')
        expect(page.locator('.candidate-count')).to_have_text('10')
        source.select_option('all')
        expect(page.locator('.audit-pagination')).to_contain_text('209 项')
        order.select_option('cloud')
        expect(page.locator('.word-button').first).to_have_text('示例词44')
        for _ in range(5):
            page.get_by_role('button',name='下一页',exact=True).click()
        expect(page.locator('.candidate-index').first).to_have_text('201')
        expect(page.locator('.candidate-row')).to_have_count(9)
        expect(page.get_by_role('button',name='下一页',exact=True)).to_be_disabled()
        for _ in range(5):
            page.get_by_role('button',name='上一页',exact=True).click()
        candidate_list=page.locator('.candidate-list')
        candidate_list.evaluate('(element) => element.scrollTop = 250')
        assert candidate_list.evaluate('(element) => element.scrollTop')>0
        page.get_by_role('button',name='下一页',exact=True).click()
        expect(page.locator('.candidate-index').first).to_have_text('41')
        assert candidate_list.evaluate('(element) => element.scrollTop')==0
        page.get_by_role('button',name='上一页',exact=True).click()
        expect(page.locator('.candidate-index').first).to_have_text('1')
        def open_details(selector):
            details=page.locator(selector)
            if details.get_attribute('open') is None:
                details.locator(':scope > summary').click()

        def button(label):
            return page.get_by_role('button',name=label,exact=True)

        detail=page.locator('.audit-detail')
        rule_editor=page.locator('#audit-rule-editor')
        expect(page.locator('.audit-drawer')).not_to_have_attribute('open','')
        assert not any(path.endswith('/context') for _,path in calls), 'Contexts must load only on demand'
        expect(button('确认文字结果，继续')).to_be_enabled()
        search=page.get_by_role('searchbox',name='搜索词语结果',exact=True)
        search.fill('原神启动')
        expect(page.locator('.candidate-count')).to_have_text('24')
        button('原神启动').click()
        expect(page.locator('mark')).to_have_text('原神启动')
        button('加载更多例句').click()
        expect(page.locator('.new-examples-start')).to_have_text('新增 1 条例句')
        expect(page.locator('.example-card')).to_have_count(2)
        page.get_by_role('checkbox',name='显示基础分词').check()
        page.get_by_role('button',name='用这句试分词').first.click()
        button('预览草稿分词').click()
        expect(page.locator('.preview-result')).to_contain_text('原神启动')
        assert rule_editor.get_by_role('button',name='整段算一个词').count()==0
        assert page.get_by_text('审核建议',exact=True).count()==0
        button('添加自定义词').click()
        detail.get_by_role('textbox',name='按一个词统计的文字').fill('群友接龙')
        button('加入待应用修改').click()
        expect(detail.get_by_role('heading',name='群友接龙')).to_be_visible()
        expect(button('应用 1 项修改并重新统计')).to_be_enabled()

        def inspect_word(word):
            search.fill(word)
            button('查原文').click()
            expect(detail.get_by_role('heading',name=word,exact=True)).to_be_visible()

        inspect_word('超级研究')
        expect(detail.locator('.audit-observations')).to_contain_text('去复读词频 10')
        button('拆分').click()
        detail.get_by_role('textbox',name='拆分「超级研究」').fill('超级 / 学习')
        button('加入待应用修改').click()
        expect(rule_editor.get_by_role('alert')).to_contain_text('拼接')
        detail.get_by_role('textbox',name='拆分「超级研究」').fill('超级 / 研究')
        button('加入待应用修改').click()
        search.fill('b站')
        page.locator('.candidate-row').get_by_role('button',name='b站',exact=True).click()
        button('合并到其他项').click()
        detail.get_by_role('searchbox',name='搜索合并目标').fill('哔哩哔哩')
        detail.get_by_role('button',name='哔哩哔哩',exact=True).click()
        expect(detail.locator('.rule-effect')).to_contain_text('将「b站」合并到')
        button('加入待应用修改').click()

        prior_contexts=sum(path.endswith('/context') for _,path in calls)
        button('表达').click()
        expect(page.get_by_role('searchbox',name='搜索表达结果',exact=True)).to_have_value('')
        expect(detail.get_by_text('选择一项查看原文')).to_be_visible()
        expect(page.locator('.candidate-row').get_by_role('button',name='大的来',exact=True)).to_be_visible()
        assert sum(path.endswith('/context') for _,path in calls)==prior_contexts
        button('添加自定义表达').click()
        detail.get_by_role('textbox',name='要统计的表达原文').fill('今天也要准点下线')
        button('加入待应用修改').click()
        expect(detail.get_by_role('heading',name='今天也要准点下线')).to_be_visible()
        page.locator('.candidate-row').get_by_role('button',name='大的来',exact=True).click()
        open_details('.audit-disclosure:has(summary:text-is("统计依据与写法"))')
        detail.get_by_role('button',name='大的来了 740 条消息',exact=True).click()
        expect(detail.get_by_role('heading',name='大的来了')).to_be_visible()
        page.wait_for_function("document.querySelector('.context-count-note button') !== null")
        button('移出统计').click()
        expect(rule_editor).to_contain_text('移出统计')
        button('撤销移出').click()
        button('查看整项').click()
        button('拆分').click()
        detail.get_by_role('checkbox',name='大的来了').check()
        button('加入待应用修改').click()
        page.locator('.candidate-row').get_by_role('button',name='大的要来了',exact=True).click()
        button('将其他项合并到这里').click()
        detail.get_by_role('searchbox',name='搜索要并入的表达').fill('大的来')
        detail.get_by_role('button',name='大的来',exact=True).click()
        detail.get_by_role('searchbox',name='搜索要并入的表达').fill('这下懂了')
        detail.get_by_role('button',name='这下懂了',exact=True).click()
        expect(detail.locator('.rule-effect')).to_contain_text('大的来」、「这下懂了')
        button('加入待应用修改').click()

        button('数字').click()
        page.locator('.candidate-row').get_by_role('button',name='666',exact=True).click()
        expect(rule_editor.get_by_role('button',name='拆分')).to_have_count(0)
        button('移出统计').click()
        open_details('.audit-drawer')
        expect(page.locator('.saved-rule')).to_have_count(8)
        expect(button('对照上次词频')).to_have_count(0)
        page.set_viewport_size({'width':1280,'height':800})
        page.screenshot(path=str(OUTPUT/'desktop-rules.png'),full_page=True)
        for width in (1280, 1024):
            page.set_viewport_size({'width':width,'height':800})
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), page.evaluate(
                "() => [...document.querySelectorAll('body *')].filter(el => el.getBoundingClientRect().right > innerWidth + 1).slice(0,12).map(el => [String(el.className),el.getBoundingClientRect().right,innerWidth])")
        page.set_viewport_size({'width':1280,'height':800})
        button('应用 8 项修改并重新统计').click()
        expect(page.locator('fieldset')).to_have_attribute('disabled','')
        pending['apply'].fulfill(json={'analysisId':'next'})
        expect(page).to_have_url(BASE+'#/reports/next/candidates')
        expect(page.locator('.saved-rule')).to_have_count(8)
        button('对照上次词频').click()
        comparison = page.get_by_role('dialog', name='最终词频对照')
        expect(comparison.locator('tbody tr')).to_have_count(2)
        expect(comparison.locator('tbody')).to_contain_text('未收录')
        expect(comparison.locator('tbody')).to_contain_text('+8')
        comparison.get_by_label('变化类型').select_option('次数变化')
        expect(comparison.locator('tbody tr')).to_have_count(1)
        comparison.get_by_role('button', name='关闭').click()
        expect(button('确认文字结果，继续')).to_be_enabled()
        # Late previous-report responses must not replace the current report.
        page.evaluate("location.hash='#/reports/old/candidates'")
        page.wait_for_timeout(100)
        page.evaluate("location.hash='#/reports/new/candidates'")
        expect(page).to_have_url(BASE+'#/reports/new/candidates')
        expect(page.locator('.saved-rule')).to_have_count(0)
        if 'old' in pending:
            pending['old'].fulfill(json=review('old'))
        search.fill('延迟词')
        button('查原文').click()
        page.wait_for_timeout(100)
        inspect_word('最新词')
        context_result(pending['context'], **{'analysisId':'new','word':'延迟词','available':True,
            'reason':None,'totalMatches':0,'matchedMessages':0,'examples':[],'hasMore':False})
        expect(detail.get_by_role('heading',name='最新词')).to_be_visible()
        assert not errors,errors
        # Mount the production DataReview component against a controlled API.
        correction_requests=[]
        def correction_handler(route):
            path=urlparse(route.request.url).path
            if not path.startswith('/api/'):
                route.continue_();return
            if path.endswith('/settings/update-status'):
                route.fulfill(json={'available':False,'templates':{}})
            elif path.endswith('/corrections'):
                correction_requests.append(route.request.post_data_json)
                route.fulfill(json={'analysisId':'corrected'})
            elif path.endswith('/rows'):
                route.fulfill(json={'rows':[{'key':'笑死','label':'笑死','display':'98 次','state':'ok'}],'total':1,'payload':{},'diagnostics':[]})
            elif path.endswith('/review'):
                route.fulfill(json={'outputs':[{'source':'meme.hot::main','itemId':'meme.hot','name':'热门短语','outputId':'main','domain':'meme','subject':'group','prim':'rank','status':'ok','count':1}],'checked':[],'inputSettings':{'excludedWords':['词语规则保留'],'excludedMemes':['旧梗排除']}})
            else:route.fulfill(json={})
        isolated=browser.new_page(viewport={'width':1440,'height':1000})
        isolated.route('**/api/**',correction_handler)
        isolated.goto(BASE)
        isolated.evaluate("""async()=>{const vue=await import('/node_modules/.vite/deps/vue.js');const component=(await import('/src/components/edit/DataReview.vue')).default;const mount=document.createElement('div');document.body.append(mount);vue.createApp(component,{reportId:'demo',used:['meme.hot::main'],pageSources:['meme.hot::main']}).mount(mount)}""")
        dialog=isolated.get_by_role('dialog',name='数据校对')
        dialog.get_by_label('选择 笑死',exact=True).check()
        dialog.get_by_role('button',name='加入梗候选排除（1）',exact=True).click()
        expect(dialog.locator('.review-chip')).to_contain_text('排除梗候选 笑死')
        dialog.get_by_role('button',name='应用 1 项修正并重新计算',exact=True).click()
        isolated.wait_for_timeout(100)
        assert correction_requests==[{'excludeMembers':[],'excludeWords':[],'excludeMemes':['笑死']}],correction_requests
        isolated.close()
        browser.close()
    print('Text audit browser checks passed: lazy contexts, Unicode highlight, evidence, rule editing, preview, desktop bounds, busy lock, report race')

if __name__=='__main__':main()
