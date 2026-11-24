"""Exercise folder selection through the browser, with isolated local storage."""
import argparse
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright
import uvicorn
from app.server import create_app
from tests.test_bundle_import import make_parts
from tools.theme import browser_open


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, help='Optional real split-export directory (stays local)')
    args = parser.parse_args()
    out = ROOT / 'tools/out/bundle-import'
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='groupreport-folder-check-') as directory:
        root = Path(directory)
        source = args.source
        if source is None:
            source = root / 'source'
            source.mkdir()
            make_parts(source)
            # These must not get uploaded by the directory picker.
            (source / 'download-cache.sqlite3').write_bytes(b'not messages')
            scratch = source / '.conversion-work'
            scratch.mkdir()
            (scratch / 'scratch.jsonl').write_text('not messages')
        app = create_app(str(root / 'data'))
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level='error'))
        worker = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
        worker.start()
        for _ in range(100):
            if server.started:
                break
            time.sleep(.05)
        try:
            with sync_playwright() as pw:
                browser = browser_open(pw)
                page = browser.new_page(viewport={'width':1440, 'height':1000})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.add_init_script("localStorage.setItem('groupreport.settings',JSON.stringify({avatarSource:'none'}))")
                page.goto(f'http://127.0.0.1:{port}/#/new/import')
                with page.expect_file_chooser() as chooser:
                    page.get_by_role('button', name='选择导出目录', exact=True).click()
                chooser.value.set_files(str(source))
                page.get_by_role('button', name='开始分析', exact=True).wait_for()
                page.screenshot(path=str(out / 'folder-selected.png'))
                page.get_by_role('button', name='开始分析', exact=True).click()
                page.wait_for_url('**/#/reports/*/candidates', timeout=240000)
                page.get_by_role('button', name='确认候选，去选模板', exact=True).wait_for(timeout=60000)
                page.screenshot(path=str(out / 'import-complete.png'))
                assert not errors, errors
                snapshots = list(app.state.paths.analyses.glob('*.json'))
                assert len(snapshots) == 1
                print('Folder selection, merged analysis and candidate navigation passed', flush=True)
                browser.close()
        finally:
            server.should_exit = True
            worker.join(timeout=10)


if __name__ == '__main__':
    main()
