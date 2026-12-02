import json
import os
import re
from io import BytesIO
from zipfile import ZipFile

import pytest

from app.compose.expand import expand
from app.deliver.analysis import render_analysis
from app.deliver.html import read_manifest
from app.deliver.shared_assets import catalog
from app.deliver.site import site_archive
from tools.theme import THEMES, load_analysis


@pytest.fixture
def face_report():
    snapshot = load_analysis()
    faces = snapshot['measures']['face.top']
    entries = catalog(THEMES, 'qq-faces')
    faces['main']['rows'] = {
        entries[str(i)]['label']: {'v': 25 - i, 'x': {'label': '/' + entries[str(i)]['label'], 'faceId': str(i)}}
        for i in range(6)
    }
    people = [person['pid'] for person in snapshot['roster'][:2]]
    faces['personal']['rows'] = {
        pid: {'v': 10, 'x': {'label': entries[ids[0]]['label'], 'faceId': ids[0], 'distinct': len(ids),
                            'top': [{'label': entries[key]['label'], 'faceId': key, 'count': 10-i}
                                    for i, key in enumerate(ids)]}}
        for pid, ids in zip(people, [('0', '7', '8', '9', '10'), ('11',)])
    }
    return snapshot, people


def render_report(snapshot, theme, items, *, personal=None, member=None):
    plan = {'theme': theme, 'mode': 'custom', 'items': items}
    if personal is not None:
        plan['personal'] = {'theme': theme, 'mode': 'custom', 'items': personal}
    layout = expand(read_manifest(THEMES / theme), snapshot, plan,
                    scope='person' if member else 'group', member=member)
    return render_analysis(snapshot, layout, root=THEMES)


def embedded(document):
    data = json.loads(re.search(r'window\.__REPORT_DATA__ = (.+);', document)[1])
    return data.get('sharedAssets', {})


def filenames(ids):
    entries = catalog(THEMES, 'qq-faces')
    return {f'qq-faces/{file}' for key in ids for kind, file in entries[key].items() if kind != 'label'}


def test_standard_packages_only_visible_face_artwork(face_report):
    snapshot, _ = face_report
    items = [
        {'id': 'recap', 'module': 'recap-faces', 'source': 'face.top::main',
         'options': {'faceCount': 1, 'displayLimit': 4, 'minimumValue': 23}},
        {'id': 'ranking', 'module': 'face-top', 'source': 'face.top::main', 'options': {'visibleCount': 2}},
        {'id': 'hidden', 'module': 'face-top', 'source': 'face.top::main', 'hidden': True},
        {'id': 'disabled', 'module': 'recap-faces', 'source': 'face.top::main', 'options': {'showFaces': False}},
    ]
    document = render_report(snapshot, 'standard', items)
    # Include faces reachable on later batches, with both the pool cap and threshold applied.
    assert set(embedded(document)['files']) == filenames(['0', '1', '2'])
    limits = items[0]['options']
    limits.update(displayLimit=2)
    assert set(embedded(render_report(snapshot, 'standard', items[:1]))['files']) == filenames(['0', '1'])
    limits.update(displayLimit=0, minimumValue=0)
    assert set(embedded(render_report(snapshot, 'standard', items[:1]))['files']) == filenames([str(i) for i in range(6)])
    archive, _ = site_archive(document)
    with ZipFile(BytesIO(archive)) as bundle:
        actual = [bundle.read(name) for name in bundle.namelist() if name.endswith('.webp')]
    for name in filenames(['0', '1', '2']):
        assert actual.count((THEMES / '_shared/assets' / name).read_bytes()) == 1
    assert (THEMES / '_shared/assets/qq-faces/3.webp').read_bytes() not in actual
    assert not embedded(render_report(snapshot, 'standard', items[2:]))


def test_editor_boot_serves_face_artwork_for_deferred_scenes(face_report):
    snapshot, _ = face_report
    manifest = read_manifest(THEMES / 'standard')
    plan = {'theme': 'standard', 'mode': 'custom', 'items': []}
    layout = expand(manifest, snapshot, plan)
    boot = render_analysis(snapshot, {**layout, 'scenes': []}, root=THEMES, preview=True, deferred_scenes=True)
    shared = embedded(boot)
    for face_id in ('0', '5', '277'):
        still = shared['art']['qq-faces'][face_id]['still']
        assert shared['files'][still] == '/api/templates/shared-assets/' + still


def test_emoji_pop_includes_reachable_personal_faces(face_report):
    from copy import deepcopy

    snapshot, people = face_report
    group = [{'id': 'group-faces', 'module': 'faces', 'source': 'face.top::main'}]
    personal = [{'id': 'my-faces', 'module': 'my-gallery'}]
    render = embedded(render_report(snapshot, 'emoji-pop', group, personal=personal))
    assert set(render['files']) == filenames(['0', '1', '2', '3', '4', '5', '7', '8', '9', '11'])
    own = embedded(render_report(snapshot, 'emoji-pop', group, personal=personal, member=people[0]))
    assert set(own['files']) == filenames(['0', '7', '8', '9'])
    hidden = deepcopy(snapshot)
    hidden['privacy']['hide'].append('personal_entry')
    assert set(embedded(render_report(hidden, 'emoji-pop', group, personal=personal))['files']) == filenames(['0', '1', '2', '3', '4', '5'])
    group[0]['options'] = {'displayLimit': 2, 'minimumValue': 24}
    assert set(embedded(render_report(hidden, 'emoji-pop', group, personal=personal))['files']) == filenames(['0', '1'])

@pytest.mark.parametrize('theme,module,options,selector,count', [
    ('standard', 'recap-faces', {'faceCount': 2}, '.rc-qq-face', 2),
    ('emoji-pop', 'faces', {}, '.face-keys .face-key img[alt^="/"]', 5),
])
def test_face_artwork_from_unpacked_site_and_single_html(face_report, tmp_path, theme, module, options, selector, count):
    executable = os.environ.get('GROUPREPORT_TEST_BROWSER')
    if not executable:
        pytest.skip('set GROUPREPORT_TEST_BROWSER to 1 or a Chromium path')
    from playwright.sync_api import sync_playwright
    from tools.theme import browser_open

    snapshot, _ = face_report
    document = render_report(snapshot, theme, [
        {'id': 'faces', 'module': module, 'source': 'face.top::main', 'options': options},
    ])
    with ZipFile(BytesIO(site_archive(document)[0])) as bundle:
        bundle.extractall(tmp_path)
    standalone = tmp_path / 'standalone.html'
    standalone.write_text(document, encoding='utf8')
    with sync_playwright() as playwright:
        browser = browser_open(playwright, '' if executable == '1' else executable)
        page = browser.new_page(viewport={'width': 390, 'height': 844})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.route('http*://**', lambda route: route.abort())
        for target in (tmp_path / 'index.html', standalone):
            for preference, variant in [('no-preference', 'motion'), ('reduce', 'still')]:
                page.emulate_media(reduced_motion=preference)
                page.goto(target.as_uri())
                page.wait_for_function("""([selector, count]) => {
                    const images = [...document.querySelectorAll(selector)];
                    return images.length === count && images.every(image => image.naturalWidth > 0);
                }""", arg=[selector, count], timeout=15000)
                expected = page.evaluate("""kind => {
                    const assets = window.__REPORT_DATA__.sharedAssets;
                    return assets.files[assets.art['qq-faces']['0'][kind]];
                }""", variant)
                assert page.locator(selector).first.get_attribute('src') == expected
        assert not errors, errors
        browser.close()
