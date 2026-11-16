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
from app.infra import analysis_store
from app.ingest.qce import load_export
from app.ingest.identity import build_identity_index
from app.measure.analysis import AnalysisSession
from app.view.text_review import candidates
from tools.theme import browser_open


def main():
    source=ROOT/'templates/_toolkit/dataset/corpus.json'
    export=load_export(str(source))
    snapshot=AnalysisSession(export,build_identity_index(export.messages),'placeholder').run('audit-browser')
    import hashlib
    snapshot['provenance']['inputFingerprint']='sha256:'+hashlib.sha256(source.read_bytes()).hexdigest()
    joined = next(row['word'] for row in candidates(snapshot)
                  if row['domain']=='word' and any(suggestion['action']=='join' for suggestion in row['suggestions']))
    with tempfile.TemporaryDirectory(prefix='review-browser-',dir=ROOT/'tools/out') as directory:
        app=create_app(directory)
        analysis_store.publish(app.state.paths.analyses,snapshot)
        (app.state.paths.uploads/'audit-browser.json').write_bytes(source.read_bytes())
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
                page.goto(f'http://127.0.0.1:{port}/#/select/audit-browser')
                expect(page.get_by_role('heading',name='让这些词，读起来更准确。')).to_be_visible(timeout=30000)
                assert '#/audit/' in page.url
                page.get_by_placeholder('搜索词语、梗或数字…').fill(joined)
                page.get_by_role('button',name=joined,exact=True).click()
                expect(page.locator('.example-card').first).to_be_visible(timeout=30000)
                expect(page.locator('.example-card mark').first).to_contain_text(joined)
                expect(page.locator('.example-card .token-label').first).to_have_text('基础分词')
                page.locator('.suggestion-details').first.locator('summary').click()
                expect(page.locator('.suggestion-box').first).to_contain_text('观察比例')
                page.screenshot(path=str(ROOT/'tools/out/text-review-evidence.png'))
                page.get_by_role('button',name='采用这条建议',exact=True).first.click()
                editor=page.locator('#audit-rule-editor')
                def add_rule(kind, word, value=''):
                    page.get_by_label('要查看原文的词语',exact=True).fill(word)
                    page.get_by_role('button',name='查原文',exact=True).click()
                    expect(page.locator('.audit-detail h2')).to_have_text(word)
                    editor.get_by_label('本词处理',exact=True).select_option({'拆为多个词':'split','不同写法归一':'merge','剔除':'exclude'}[kind])
                    expect(editor.get_by_label('处理原词',exact=True)).to_have_value(word)
                    if value:editor.get_by_label('拆分结果' if kind=='拆为多个词' else '统一写法',exact=True).fill(value)
                    editor.get_by_role('button',name='加入待应用规则',exact=True).click()
                    assert not editor.locator('[role=alert]').count()
                add_rule('拆为多个词','南京市','南京 / 市')
                add_rule('不同写法归一','b站','哔哩哔哩')
                add_rule('剔除','debugsource')
                page.get_by_placeholder('输入原文，或从上方例句选择一句').fill(joined+' 南京市 b站')
                page.get_by_role('button',name='预览草稿分词',exact=True).click()
                expect(page.locator('.preview-result')).to_contain_text(joined,timeout=30000)
                expect(page.locator('.preview-result')).to_contain_text('哔哩哔哩')
                assert page.locator('.preview-result .token').all_text_contents()[-2:] != ['南京市','b站']
                assert '南京市' not in page.locator('.preview-result .token').all_text_contents()
                page.screenshot(path=str(ROOT/'tools/out/text-review-rules.png'),full_page=True)
                page.get_by_role('tab',name='梗候选审核',exact=False).click()
                page.get_by_label('要查看原文的词语',exact=True).fill(joined)
                page.get_by_role('button',name='查原文',exact=True).click()
                expect(page.locator('.audit-detail h2')).to_have_text(joined)
                expect(editor.get_by_label('本候选处理',exact=True)).to_have_value('keep')
                assert page.locator('.draft-preview,.suggestion-details,.example-card .token-line').count()==0
                editor.get_by_label('本候选处理',exact=True).select_option('excludeMeme')
                editor.get_by_role('button',name='加入待应用规则',exact=True).click()
                expect(page.locator('.saved-rule')).to_have_count(5)
                page.get_by_role('tab',name='词语审核',exact=False).click()
                expect(editor.get_by_label('本词处理',exact=True)).to_have_value('join')
                expect(page.get_by_role('button',name='确认审计，继续 →')).to_be_disabled()
                page.get_by_role('button',name='应用规则并重新分析',exact=True).click()
                page.wait_for_url('**/#/audit/20*',timeout=120000)
                expect(page.locator('.saved-rule')).to_have_count(5,timeout=30000)
                next_id=page.url.split('/audit/')[-1]
                saved=page.request.get(f'http://127.0.0.1:{port}/api/analysis/{next_id}/text-review').json()
                assert saved['joinedWords']==[joined] and saved['splitWords']=={'南京市':['南京','市']}
                assert saved['mergedWords']=={'b站':'哔哩哔哩'} and saved['excludedWords']==['debugsource']
                assert saved['excludedMemes']==[joined]
                assert all(row['domain'] in ('word','meme') for row in saved['candidates'])
                assert all(not row['suggestions'] for row in saved['candidates'] if row['domain']=='meme')
                assert not saved['confirmed']
                page.get_by_role('checkbox',name='我已分别检查词语与梗候选两套结果，确认可以继续').check()
                page.get_by_role('button',name='确认审计，继续 →',exact=True).click()
                expect(page.locator('iframe.pe-frame.is-front')).to_be_visible(timeout=30000)
                page.get_by_role('button',name='分享隐私',exact=True).click()
                dialog=page.get_by_role('dialog',name='分享隐私')
                expect(dialog.get_by_role('checkbox')).to_have_count(9)
                assert not dialog.get_by_role('checkbox').evaluate_all('(nodes)=>nodes.some(n=>n.checked)')
                dialog.get_by_role('checkbox',name='隐藏成员 QQ 号',exact=False).check()
                dialog.get_by_role('checkbox',name='隐藏聊天原文与例句',exact=False).check()
                dialog.get_by_role('button',name='保存设置',exact=True).click()
                page.get_by_role('button',name='分享隐私',exact=True).click()
                expect(dialog.get_by_role('checkbox',name='隐藏成员 QQ 号',exact=False)).to_be_checked()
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
