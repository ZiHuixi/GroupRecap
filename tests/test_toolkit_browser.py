"""Opt-in browser regression, also run on the Chromium CI job."""
import os
import shutil

import pytest

from tools import theme


BROWSER = os.environ.get('GROUPREPORT_TEST_BROWSER')
pytestmark = pytest.mark.skipif(not BROWSER, reason='set GROUPREPORT_TEST_BROWSER to 1 or a Chromium path')


@pytest.fixture
def draft(tmp_path, monkeypatch):
    templates = tmp_path / 'templates'
    shutil.copytree(theme.THEMES / '_shared', templates / '_shared')
    monkeypatch.setattr(theme, 'THEMES', templates)
    monkeypatch.setattr(theme, 'WORKSHOP', templates / '_workshop')
    assert theme.main(['new', 'example']) == 0
    return theme.folder_for('example', draft=True)


def test_publish_rechecks_exact_candidate_and_preserves_previous_version(draft, capsys):
    browser = ['--browser', BROWSER] if BROWSER != '1' else []
    assert theme.main(['publish', 'example', *browser]) == 0
    output = capsys.readouterr().out
    assert '发布验收 group' in output and '发布验收 person' in output
    installed = theme.folder_for('example')
    previous = (installed / 'renderers.js').read_bytes()

    (draft / 'renderers.js').write_text("throw new Error('renderer not ready');", encoding='utf-8')
    assert theme.main(['check', 'example', '--draft']) == 0
    with pytest.raises(ValueError, match='renderer not ready'):
        theme.main(['publish', 'example', '--force', *browser])
    assert (installed / 'renderers.js').read_bytes() == previous


@pytest.mark.parametrize(('css', 'expected'), [
    ('[data-mod] {display:none !important}', '不可见或未渲染'),
    ('[data-mod] h1 {opacity:0 !important}', '没有显示修改后的文案'),
])
def test_verify_rejects_invisible_modules_or_editor_text(draft, css, expected):
    with (draft / 'style.css').open('a', encoding='utf-8') as stylesheet:
        stylesheet.write('\n' + css + '\n')
    result = theme.verify_browser(draft, theme.load_analysis(), editor=True,
                                  executable='' if BROWSER == '1' else BROWSER)
    assert any(expected in error for error in result['errors']), result
