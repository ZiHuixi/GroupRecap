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
evidence = [{'source':'word.pairs::main','kind':'right_given_left','label':'相邻出现占比（有后继的位置）','value':90,'unit':'%','numerator':18,'denominator':20}]
suggestion = {'action':'join','word':'原神启动','parts':['原神','启动'],'support':'heuristic','priority':'high','reasons':['相邻出现 24 次，请对照原文判断。'],'evidence':evidence}

def review(identity):
    return {'analysisId':identity,'token':'token-'+identity,'confirmed':False,'joinedWords':[],'splitWords':{},'excludedWords':[],'excludedMemes':[],'mergedWords':{},'candidates':[
        {'domain':'word','word':'原神启动','count':999,'counts':{'word.pairs::main':24},'sources':['word.pairs::main'],'suggestions':[suggestion],'reasons':['由相邻词组生成。'],'evidence':evidence},
        {'domain':'word','word':'超级研究','count':999,'counts':{'word.cloud::main':18,'word.cloud::dedup':10},'sources':['word.cloud::main'],'suggestions':[]},
        {'domain':'word','word':'b站','count':999,'counts':{'word.cloud::main':8},'sources':['word.cloud::main'],'classifications':['通用短语'],'suggestions':[]},
        *[{'domain':'word','word':'示例词'+str(i),'count':999,'counts':{'word.cloud::main':i+1},'sources':['word.cloud::main'],'suggestions':[]} for i in range(45)],{'domain':'meme','word':'超级研究','count':999,'counts':{'meme.hot::main':116},'sources':['meme.hot::main'],'classifications':['通用短语'],'suggestions':[]},{'domain':'meme','word':'原神启动','count':999,'counts':{'meme.hot::main':98},'sources':['meme.hot::main'],'suggestions':[]}]}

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
            if path.endswith('/context'):
                params=parse_qs(parsed.query)
                word=params['word'][0];requested_domain=params['domain'][0];pending['last-domain']=requested_domain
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
                assert body['joinedWords']==['原神启动']
                assert body['splitWords']=={'超级研究':['超级','研究']}
                assert body['mergedWords']=={'b站':'哔哩哔哩'};assert body['excludedMemes']==['原神启动']
                pending['apply']=route
            elif path.endswith('/text-review'):
                identity=path.split('/')[-2]
                if identity=='old':pending['old']=route;return
                data=review(identity)
                if identity=='next':data.update(joinedWords=['原神启动'],splitWords={'超级研究':['超级','研究']},mergedWords={'b站':'哔哩哔哩'},excludedMemes=['原神启动'])
                route.fulfill(json=data)
            else:route.fulfill(json={})
        page.route('**/api/**',handler)
        page.goto(BASE+'#/reports/demo/candidates');expect(page.get_by_role('heading',name='文字审核')).to_be_visible()
        expect(page.locator('.candidate-row')).to_have_count(40)
        expect(page.locator('.candidate-index').first).to_have_text('1')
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
        def choose(label):
            page.locator('#audit-rule-editor').get_by_role('button',name=label,exact=True).click()
        def open_rules():
            open_details('.audit-drawer')
        expect(page.locator('.audit-drawer')).not_to_have_attribute('open','')
        assert not any(path.endswith('/context') for _,path in calls), 'Contexts must load only on demand'
        row=page.locator('.candidate-row').filter(has=page.get_by_role('button',name='超级研究',exact=True))
        expect(row.locator('.candidate-count')).to_have_text('18')
        assert page.get_by_label('筛选来源',exact=True).locator('option[value="meme.hot::main"]').count()==0
        page.get_by_placeholder('搜索词语、表达或数字').fill('原神启动')
        expect(page.locator('.candidate-count')).to_have_text('—')
        page.get_by_role('button',name='原神启动',exact=True).click()
        expect(page.locator('mark')).to_have_text('原神启动')
        page.get_by_role('button',name='加载更多例句').click()
        expect(page.locator('.new-examples-start')).to_have_text('新增 1 条例句')
        expect(page.locator('.example-card')).to_have_count(2)
        expect(page.locator('.example-card.is-new')).to_contain_text('追加原文')
        open_details('.audit-disclosure:has(summary:text-is("统计依据与写法"))')
        expect(page.locator('[data-source="word.cloud::main"]')).to_contain_text('未列出')
        expect(page.locator('[data-source="word.pairs::main"]')).to_contain_text('24')
        open_details('.audit-disclosure:has(summary:text-matches("审核建议"))')
        expect(page.locator('.suggestion-box')).to_contain_text('90%（18 / 20）')
        page.screenshot(path=str(OUTPUT/'desktop-evidence.png'))
        page.get_by_role('button',name='采用建议',exact=True).click()
        expect(page.locator('.saved-rule')).to_contain_text('原神启动')
        expect(page.locator('.audit-confirm input')).to_be_disabled()
        page.get_by_role('checkbox',name='显示基础分词').check()
        page.get_by_role('button',name='用这句试分词').first.click()
        page.get_by_role('button',name='预览草稿分词').click()
        expect(page.locator('.preview-result')).to_contain_text('原神启动')
        # Same-word changes replace mutually exclusive rules in place.
        choose('拆为多个词')
        fields=page.locator('#audit-rule-editor .rule-fields input')
        expect(fields).to_have_count(1)
        fields.fill('原神 / 启动');page.get_by_role('button',name='保存规则',exact=True).click()
        expect(page.locator('.saved-rule')).to_have_count(1)
        expect(page.locator('.saved-rule .rule-type')).to_contain_text('拆为多个词')
        choose('整段算一个词')
        page.get_by_role('button',name='保存规则',exact=True).click()
        expect(page.locator('.saved-rule .rule-type')).to_contain_text('合为一个词')
        # A malformed split stays outside the draft; other words use the search above.
        def inspect_word(word):
            page.get_by_label('搜索词语、表达或数字',exact=True).fill(word)
            page.get_by_role('button',name='查原文',exact=True).click()
            expect(page.locator('.audit-detail h2')).to_have_text(word)
        inspect_word('超级研究')
        expect(page.locator('[data-source="word.cloud::main"]')).to_contain_text('18')
        expect(page.locator('[data-source="word.cloud::dedup"]')).to_contain_text('10')
        choose('拆为多个词')
        fields.fill('超级 / 学习');page.get_by_role('button',name='保存规则',exact=True).click()
        expect(page.locator('#audit-rule-editor [role=alert]')).to_contain_text('拼接')
        fields.fill('超级 / 研究');page.get_by_role('button',name='保存规则',exact=True).click()
        inspect_word('b站');choose('和另一个词合计');fields.fill('哔哩哔哩');page.get_by_role('button',name='保存规则',exact=True).click()
        expect(page.locator('.saved-rule')).to_have_count(3)
        # Editing changes the target only; the source cannot silently become a new word.
        rule=page.locator('.saved-rule').filter(has_text='b站')
        open_rules()
        rule.get_by_role('button',name='编辑',exact=True).click();expect(fields).to_have_count(1);fields.fill('哔哩哔哩视频')
        page.get_by_role('button',name='保存规则',exact=True).click()
        expect(rule).to_contain_text('哔哩哔哩视频');expect(page.locator('.saved-rule')).to_have_count(3)
        open_rules()
        rule.get_by_role('button',name='编辑',exact=True).click();fields.fill('哔哩哔哩')
        page.get_by_role('button',name='保存规则',exact=True).click()
        # A temporary exclusion can be revoked without touching other words.
        inspect_word('无效词');choose('排除词语')
        open_rules()
        page.locator('.saved-rule').filter(has_text='无效词').get_by_role('button',name='撤销',exact=True).click()
        expect(page.locator('.saved-rule')).to_have_count(3)
        page.get_by_placeholder('搜索词语、表达或数字').fill('b站');expect(page.locator('.candidate-row')).to_have_count(1)
        open_details('.audit-filters')
        page.get_by_placeholder('搜索词语、表达或数字').fill('');page.get_by_label('仅列出有待看建议的词',exact=True).check();expect(page.locator('.candidate-row')).to_have_count(0)
        page.get_by_label('仅列出有待看建议的词',exact=True).uncheck()
        inspect_word('原神启动')
        page.get_by_role('button',name='表达',exact=True).click()
        expect(page.locator('.candidate-row')).to_have_count(2)
        expect(page.locator('#audit-rule-editor .rule-actions button')).to_have_text('排除表达')
        assert pending['last-domain']=='meme'
        assert page.locator('.draft-preview,.suggestion-details,.token-line').count()==0
        open_details('.audit-disclosure:has(summary:text-is("统计依据与写法"))')
        expect(page.locator('.word-counts')).not_to_contain_text('最终词频')
        meme_row=page.locator('.candidate-row').filter(has=page.get_by_role('button',name='超级研究',exact=True))
        expect(meme_row.locator('.candidate-count')).to_contain_text('116')
        choose('排除表达')
        expect(page.locator('.saved-rule')).to_have_count(4)
        page.get_by_role('button',name='词语',exact=True).click()
        expect(page.locator('.current-word-rules')).to_contain_text('合为一个词')
        assert pending['last-domain']=='word'
        # Resetting word-side treatment cannot revoke the same spelling's meme rule.
        choose('恢复自动')
        expect(page.locator('.saved-rule')).to_have_count(3)
        expect(page.locator('.saved-rule').filter(has_text='表达候选规则')).to_contain_text('原神启动')
        choose('整段算一个词')
        page.get_by_role('button',name='保存规则',exact=True).click()
        expect(page.locator('.saved-rule')).to_have_count(4)
        page.set_viewport_size({'width':1280,'height':800});page.screenshot(path=str(OUTPUT/'desktop-rules.png'),full_page=True)
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), 'Desktop workspace must not scroll horizontally'
        page.get_by_role('button',name='应用规则并重新分析',exact=True).click()
        expect(page.locator('fieldset')).to_have_attribute('disabled','')
        assert page.locator('fieldset input:enabled,fieldset button:enabled,fieldset textarea:enabled').count()==0, 'Every editing control must lock during apply'
        pending['apply'].fulfill(json={'analysisId':'next'})
        expect(page).to_have_url(BASE+'#/reports/next/candidates')
        expect(page.locator('.saved-rule')).to_have_count(4)
        expect(page.locator('.audit-confirm input')).not_to_be_checked()
        inspect_word('原神启动')
        choose('拆为多个词')
        page.get_by_label('拆分结果',exact=True).fill('原神 / 启动')
        page.get_by_role('button',name='保存规则',exact=True).click()
        open_rules()
        page.get_by_role('button',name='撤销全部未应用修改',exact=True).click()
        expect(page.locator('.current-word-rules')).to_contain_text('合为一个词')
        choose('拆为多个词')
        page.get_by_role('button',name='取消',exact=True).click()
        expect(page.locator('.current-word-rules')).to_contain_text('合为一个词')
        # Late previous-report responses must not replace a newly selected report.
        page.evaluate("location.hash='#/reports/old/candidates'")
        page.wait_for_timeout(100)
        page.evaluate("location.hash='#/reports/new/candidates'")
        expect(page.locator('.saved-rule')).to_have_count(0)
        if 'old' in pending:pending['old'].fulfill(json=review('old'))
        page.wait_for_timeout(100)
        expect(page).to_have_url(BASE+'#/reports/new/candidates')
        expect(page.locator('.saved-rule')).to_have_count(0)
        # Different word requests may finish out of order within the same report.
        search=page.get_by_label('搜索词语、表达或数字',exact=True)
        search.fill('延迟词');page.get_by_role('button',name='查原文',exact=True).click()
        page.wait_for_timeout(100)
        search.fill('最新词');page.get_by_role('button',name='查原文',exact=True).click()
        expect(page.locator('.audit-detail h2')).to_have_text('最新词')
        context_result(pending['context'], **{'analysisId':'new','word':'延迟词','available':True,'reason':None,'totalMatches':1,'matchedMessages':1,'hasMore':False,'examples':[{'id':'old','name':'旧请求','time':'','text':'不应回写的旧上下文','highlights':[],'tokens':[],'analysisText':'','truncated':False}]})
        page.wait_for_timeout(100)
        expect(page.locator('.audit-detail')).not_to_contain_text('不应回写的旧上下文')
        expect(page.locator('.audit-detail h2')).to_have_text('最新词')
        search.fill('延迟词');page.get_by_role('button',name='查原文',exact=True).click()
        page.wait_for_timeout(100)
        page.get_by_role('button',name='表达',exact=True).click()
        expect(page.locator('#audit-rule-editor .rule-actions button')).to_have_text('排除表达')
        assert pending['last-domain']=='meme'
        context_result(pending['context'], **{'analysisId':'new','word':'延迟词','available':True,'reason':None,'totalMatches':1,'matchedMessages':1,'hasMore':False,'examples':[{'id':'stale-domain','name':'旧词域','time':'','text':'旧词语域的上下文不得覆盖梗域','highlights':[],'tokens':['词域'],'analysisText':'','truncated':False}]})
        page.wait_for_timeout(100)
        expect(page.locator('.audit-detail')).not_to_contain_text('旧词语域的上下文不得覆盖梗域')
        assert page.locator('.draft-preview,.token-line').count()==0
        assert not errors,errors
        # Mount the production DataReview component against a controlled API.
        correction_requests=[]
        def correction_handler(route):
            path=urlparse(route.request.url).path
            if not path.startswith('/api/'):
                route.continue_();return
            if path.endswith('/corrections'):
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
        isolated.evaluate("""async()=>{const vue=await import('/node_modules/.vite/deps/vue.js');const component=(await import('/src/components/edit/DataReview.vue')).default;const mount=document.createElement('div');document.body.append(mount);vue.createApp(component,{reportId:'demo',used:['meme.hot::main'],source:'meme.hot::main'}).mount(mount)}""")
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
