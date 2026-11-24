"""Browser workflow for mandatory lexical review and granular sharing settings."""
from pathlib import Path
import json
import socket
import sys
import tempfile
import threading
import time
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import uvicorn
from playwright.sync_api import sync_playwright,expect
from app.server import create_app
from tools.theme import browser_open


def main():
    source=ROOT/'templates/_toolkit/dataset/corpus.json'
    with tempfile.TemporaryDirectory(prefix='review-browser-',dir=ROOT/'tools/out') as directory:
        app=create_app(directory)
        listener=socket.socket();listener.bind(('127.0.0.1',0));port=listener.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(app,log_level='error'))
        worker=threading.Thread(target=lambda:server.run(sockets=[listener]),daemon=True);worker.start()
        for _ in range(100):
            if server.started:break
            time.sleep(.05)
        try:
            with sync_playwright() as pw:
                browser=browser_open(pw,'');page=browser.new_page(viewport={'width':1440,'height':1000})
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.route('**/*qlogo.cn/**',lambda route:route.abort())
                base = f'http://127.0.0.1:{port}'
                uploaded = page.request.post(base + '/api/analysis/sync', multipart={
                    'file': {'name': source.name, 'mimeType': 'application/json', 'buffer': source.read_bytes()},
                }, timeout=120_000)
                assert uploaded.ok, uploaded.text()
                ident = uploaded.json()['analysisId']
                audit = page.request.get(f'{base}/api/analysis/{ident}/text-review?domain=word&limit=1000')
                assert audit.ok, audit.text()
                joined = next(row['word'] for row in audit.json()['candidates']
                              if any(suggestion['action'] == 'join' for suggestion in row['suggestions']))
                page.goto(f'{base}/#/reports/{ident}/edit')
                expect(page.get_by_role('heading',name='文字审核')).to_be_visible(timeout=30000)
                assert page.url.endswith(f'/reports/{ident}/candidates')
                page.get_by_placeholder('搜索词语、表达或数字').fill(joined)
                page.get_by_role('button',name=joined,exact=True).click()
                expect(page.locator('.example-card').first).to_be_visible(timeout=30000)
                expect(page.locator('.example-card mark').first).to_contain_text(joined)
                page.get_by_role('checkbox',name='显示基础分词',exact=True).check()
                expect(page.locator('.example-card .token-label').first).to_have_text('基础分词')
                page.locator('.audit-disclosure > summary').filter(has_text='审核建议').click()
                expect(page.locator('.suggestion-box').first).to_contain_text('观察比例')
                page.screenshot(path=str(ROOT/'tools/out/text-review-evidence.png'))
                page.get_by_role('button',name='采用建议',exact=True).first.click()
                editor=page.locator('#audit-rule-editor')
                editor.get_by_role('button', name='加入本群词库').click()
                expect(editor.get_by_role('status')).to_contain_text('已加入本群词库')
                assert joined in app.state.db.words_of(uploaded.json()['group']['id'])
                def add_rule(kind, word, value=''):
                    page.get_by_label('搜索词语、表达或数字',exact=True).fill(word)
                    page.get_by_role('button',name='查原文',exact=True).click()
                    expect(page.locator('.audit-detail h2')).to_have_text(word)
                    editor.get_by_role('button',name=kind,exact=True).click()
                    if value:
                        editor.get_by_label('拆分结果' if kind=='拆为多个词' else '统一为',exact=True).fill(value)
                        editor.get_by_role('button',name='保存规则',exact=True).click()
                    assert not editor.locator('[role=alert]').count()
                add_rule('拆为多个词','南京市','南京 / 市')
                add_rule('统一写法','b站','哔哩哔哩')
                add_rule('排除词语','debugsource')
                page.locator('.audit-drawer > summary').click()
                page.locator('.draft-preview > summary').click()
                page.get_by_label('要预览的原文',exact=True).fill(joined+' 南京市 b站')
                page.get_by_role('button',name='预览草稿分词',exact=True).click()
                expect(page.locator('.preview-result')).to_contain_text(joined,timeout=30000)
                expect(page.locator('.preview-result')).to_contain_text('哔哩哔哩')
                assert page.locator('.preview-result .token').all_text_contents()[-2:] != ['南京市','b站']
                assert '南京市' not in page.locator('.preview-result .token').all_text_contents()
                page.screenshot(path=str(ROOT/'tools/out/text-review-rules.png'),full_page=True)
                page.get_by_role('button',name='表达',exact=True).click()
                page.get_by_label('搜索词语、表达或数字',exact=True).fill(joined)
                page.get_by_role('button',name='查原文',exact=True).click()
                expect(page.locator('.audit-detail h2')).to_have_text(joined)
                expect(editor.locator('.rule-actions button')).to_have_text('排除表达')
                assert page.locator('.draft-preview,.example-card .token-line').count()==0
                editor.get_by_role('button',name='排除表达',exact=True).click()
                expect(page.locator('.saved-rule')).to_have_count(5)
                page.get_by_role('button',name='词语',exact=True).click()
                expect(editor.locator('.current-word-rules')).to_contain_text('合为一个词')
                expect(page.get_by_role('button',name='确认审核，去选模板')).to_be_disabled()
                with page.expect_response(lambda response: response.url.endswith('/text-review')
                                          and response.request.method == 'POST', timeout=120_000) as pending:
                    page.get_by_role('button',name='应用规则并重新分析',exact=True).click()
                response = pending.value
                assert response.ok, response.text()
                next_id = response.json()['analysisId']
                assert next_id != ident
                page.wait_for_url(f'**/#/reports/{next_id}/candidates',timeout=30000)
                expect(page.locator('.saved-rule')).to_have_count(5,timeout=30000)
                saved=page.request.get(f'http://127.0.0.1:{port}/api/analysis/{next_id}/text-review').json()
                assert saved['joinedWords']==[joined] and saved['splitWords']=={'南京市':['南京','市']}
                assert saved['mergedWords']=={'b站':'哔哩哔哩'} and saved['excludedWords']==['debugsource']
                assert saved['excludedMemes']==[joined]
                assert all(row['domain'] in ('word','meme') for row in saved['candidates'])
                assert all(not row['suggestions'] for row in saved['candidates'] if row['domain']=='meme')
                assert not saved['confirmed']
                page.get_by_role('checkbox',name='已检查词语、表达和数字').check()
                page.get_by_role('button',name='确认审核，去选模板',exact=True).click()
                page.get_by_role('button', name='使用此模板，进入编辑', exact=True).click()
                expect(page.locator('iframe.pe-frame.is-front')).to_be_visible(timeout=30000)
                page.get_by_role('link', name='去发布', exact=True).click()
                page.get_by_text('导出时额外隐藏字段', exact=True).click()
                privacy = page.locator('.privacy-settings')
                expect(privacy.get_by_role('checkbox')).to_have_count(9)
                assert not privacy.get_by_role('checkbox').evaluate_all('(nodes)=>nodes.some(n=>n.checked)')
                privacy.get_by_role('checkbox',name='隐藏成员 QQ 号',exact=False).check()
                privacy.get_by_role('checkbox',name='隐藏聊天原文与例句',exact=False).check()
                page.get_by_role('button',name='保存为下次发布的默认值',exact=True).click()
                expect(page.get_by_text('已保存隐私设置')).to_be_visible()
                page.reload()
                page.get_by_text('导出时额外隐藏字段', exact=True).click()
                expect(privacy.get_by_role('checkbox',name='隐藏成员 QQ 号',exact=False)).to_be_checked()
                page.get_by_role('button', name='导出站点 ZIP', exact=True).click(timeout=30000)
                expect(page.get_by_role('table', name='导出记录')).to_contain_text('.zip', timeout=30000)
                page.screenshot(path=str(ROOT/'tools/out/audit-sharing.png'))
                assert not errors,errors
                browser.close()
                print('Text review and granular privacy browser workflow passed')
        finally:
            server.should_exit=True;worker.join(10)
            # Windows cannot remove the temporary data directory while the
            # rotating application log still holds its file handle.
            import logging
            for name in ('app','groupreport'):
                logger=logging.getLogger(name)
                for handler in logger.handlers[:]:
                    logger.removeHandler(handler)
                    handler.close()
            logging.shutdown()

if __name__=='__main__':main()
