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
    return {'analysisId':identity,'token':'token-'+identity,'confirmed':False,'joinedWords':[],'splitWords':{},'excludedWords':[],'mergedWords':{},'candidates':[
        {'word':'原神启动','count':24,'sources':['word.pairs::main'],'suggestions':[suggestion],'reasons':['由相邻词组生成。'],'evidence':evidence},
        {'word':'超级研究','count':10,'sources':['word.cloud::main'],'suggestions':[]},
        {'word':'b站','count':8,'sources':['meme.hot::main'],'suggestions':[]},
        *[{'word':'示例词'+str(i),'count':i+1,'sources':['word.cloud::main'],'suggestions':[]} for i in range(45)]]}

def main():
    calls, pending, errors = [], {}, []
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
                word=parse_qs(parsed.query)['word'][0]
                if word=='延迟词': pending['context']=route;return
                route.fulfill(json={'analysisId':'demo','word':word,'available':True,'reason':None,'totalMatches':24,'matchedMessages':20,'hasMore':False,'examples':[{'id':'m1','name':'群友甲','time':'2026-11-15','text':'😀原神启动，今晚一起玩','highlights':[{'start':1,'end':5}],'tokens':['原神','启动','今晚','一起','玩'],'analysisText':'原神启动，今晚一起玩','truncated':False}]})
            elif path.endswith('/preview'):
                body=req.post_data_json
                assert body['text'].startswith('😀')
                route.fulfill(json={'original':body['text'],'before':{'text':body['text'],'tokens':['原神','启动']},'after':{'text':body['text'],'tokens':['原神启动']},'changed':True})
            elif path.endswith('/text-review') and req.method=='POST':
                body=req.post_data_json
                assert body['joinedWords']==['原神启动']
                assert body['splitWords']=={'超级研究':['超级','研究']}
                assert body['mergedWords']=={'b站':'哔哩哔哩'}
                pending['apply']=route
            elif path.endswith('/text-review'):
                identity=path.split('/')[-2]
                if identity=='old':pending['old']=route;return
                data=review(identity)
                if identity=='next':data.update(joinedWords=['原神启动'],splitWords={'超级研究':['超级','研究']},mergedWords={'b站':'哔哩哔哩'})
                route.fulfill(json=data)
            else:route.fulfill(json={})
        page.route('**/api/**',handler)
        page.goto(BASE+'#/audit/demo');expect(page.get_by_role('heading',name='让这些词，读起来更准确。')).to_be_visible()
        expect(page.locator('.candidate-row')).to_have_count(40)
        assert not any(path.endswith('/context') for _,path in calls), 'Contexts must load only on demand'
        page.get_by_role('button',name='原神启动',exact=True).click()
        expect(page.locator('mark')).to_have_text('原神启动')
        expect(page.locator('.suggestion-box')).to_contain_text('90%（18 / 20）')
        page.screenshot(path=str(OUTPUT/'desktop-evidence.png'))
        page.get_by_role('button',name='加入规则草稿',exact=True).first.click()
        expect(page.locator('.saved-rule')).to_contain_text('原神启动')
        expect(page.locator('.audit-confirm input')).to_be_disabled()
        page.get_by_role('button',name='用这句试分词').click()
        page.get_by_role('button',name='预览草稿分词').click()
        expect(page.locator('.preview-result')).to_contain_text('原神启动')
        # A malformed split stays outside the draft.
        page.locator('.rule-tab').filter(has_text='拆为多个词').click()
        fields=page.locator('.rule-fields input');fields.nth(0).fill('超级研究');fields.nth(1).fill('超级 / 学习')
        page.locator('.rule-fields').get_by_role('button',name='加入规则草稿').click()
        expect(page.locator('.rule-editor [role=alert]')).to_contain_text('拼接')
        fields.nth(1).fill('超级 / 研究');page.locator('.rule-fields').get_by_role('button',name='加入规则草稿').click()
        page.locator('.rule-tab').filter(has_text='不同写法归一').click();fields.nth(0).fill('b站');fields.nth(1).fill('哔哩哔哩');page.locator('.rule-fields').get_by_role('button',name='加入规则草稿').click()
        expect(page.locator('.saved-rule')).to_have_count(3)
        # Editing must replace a rule instead of leaving duplicate aliases behind.
        rule=page.locator('.saved-rule').filter(has_text='b站')
        rule.get_by_role('button',name='编辑',exact=True).click();fields.nth(1).fill('哔哩哔哩视频')
        page.get_by_role('button',name='保存规则修改',exact=True).click()
        expect(rule).to_contain_text('哔哩哔哩视频');expect(page.locator('.saved-rule')).to_have_count(3)
        rule.get_by_role('button',name='编辑',exact=True).click();fields.nth(1).fill('哔哩哔哩')
        page.get_by_role('button',name='保存规则修改',exact=True).click()
        # A temporary exclusion can be revoked without touching other rule types.
        page.locator('.rule-tab').filter(has_text='剔除').click();fields.nth(0).fill('无效词')
        page.locator('.rule-fields').get_by_role('button',name='加入规则草稿').click()
        page.locator('.saved-rule').filter(has_text='无效词').get_by_role('button',name='撤销',exact=True).click()
        expect(page.locator('.saved-rule')).to_have_count(3)
        page.get_by_placeholder('搜索词语、梗或数字…').fill('b站');expect(page.locator('.candidate-row')).to_have_count(1)
        page.get_by_placeholder('搜索词语、梗或数字…').fill('');page.get_by_label('仅待看建议',exact=True).check();expect(page.locator('.candidate-row')).to_have_count(0)
        page.get_by_label('仅待看建议',exact=True).uncheck()
        page.set_viewport_size({'width':390,'height':844});page.screenshot(path=str(OUTPUT/'mobile-rules.png'),full_page=True)
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), 'Mobile page must not scroll horizontally'
        page.get_by_role('button',name='应用规则并重新分析',exact=True).click()
        expect(page.locator('fieldset')).to_have_attribute('disabled','')
        assert page.locator('fieldset input:enabled,fieldset button:enabled,fieldset textarea:enabled').count()==0, 'Every editing control must lock during apply'
        pending['apply'].fulfill(json={'analysisId':'next'})
        expect(page).to_have_url(BASE+'#/audit/next')
        expect(page.locator('.saved-rule')).to_have_count(3)
        expect(page.locator('.audit-confirm input')).not_to_be_checked()
        # Late previous-report responses must not replace a newly selected report.
        page.evaluate("location.hash='#/audit/old'")
        page.wait_for_timeout(100)
        page.evaluate("location.hash='#/audit/new'")
        expect(page.locator('.saved-rule')).to_have_count(0)
        if 'old' in pending:pending['old'].fulfill(json=review('old'))
        page.wait_for_timeout(100)
        expect(page).to_have_url(BASE+'#/audit/new')
        expect(page.locator('.saved-rule')).to_have_count(0)
        # Different word requests may finish out of order within the same report.
        search=page.get_by_label('要查看原文的词语',exact=True)
        search.fill('延迟词');page.get_by_role('button',name='查原文',exact=True).click()
        page.wait_for_timeout(100)
        search.fill('最新词');page.get_by_role('button',name='查原文',exact=True).click()
        expect(page.locator('.audit-detail h2')).to_have_text('最新词')
        pending['context'].fulfill(json={'analysisId':'new','word':'延迟词','available':True,'reason':None,'totalMatches':1,'matchedMessages':1,'hasMore':False,'examples':[{'id':'old','name':'旧请求','time':'','text':'不应回写的旧上下文','highlights':[],'tokens':[],'analysisText':'','truncated':False}]})
        page.wait_for_timeout(100)
        expect(page.locator('.audit-detail')).not_to_contain_text('不应回写的旧上下文')
        expect(page.locator('.audit-detail h2')).to_have_text('最新词')
        assert not errors,errors
        browser.close()
    print('Text audit browser checks passed: lazy contexts, Unicode highlight, evidence, rule editing, preview, mobile bounds, busy lock, report race')

if __name__=='__main__':main()
