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
from tools.theme import browser_open


def main():
    source=ROOT/'templates/_toolkit/dataset/corpus.json'
    export=load_export(str(source))
    snapshot=AnalysisSession(export,build_identity_index(export.messages),'placeholder').run('audit-browser')
    import hashlib
    snapshot['provenance']['inputFingerprint']='sha256:'+hashlib.sha256(source.read_bytes()).hexdigest()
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
                expect(page.get_by_role('heading',name='先检查词语和梗')).to_be_visible(timeout=30000)
                assert '#/audit/' in page.url
                page.get_by_placeholder('手动添加无效词').fill('debugsource')
                page.get_by_role('button',name='添加剔除词',exact=True).click()
                expect(page.get_by_role('button',name='确认审计，进入报告编辑器')).to_be_disabled()
                page.get_by_role('button',name='应用规则并重新分析',exact=True).click()
                expect(page.get_by_role('button',name='确认审计，进入报告编辑器')).to_be_disabled()
                page.wait_for_function("!document.querySelector('button.btn-primary')?.textContent.includes('正在重新')",timeout=120000)
                page.wait_for_url('**/#/audit/20*',timeout=120000)
                page.get_by_role('checkbox',name='我已检查本报告的词语与梗结果').check()
                page.get_by_role('button',name='确认审计，进入报告编辑器',exact=True).click()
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
