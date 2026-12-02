"""Media/record facts keep typed participants, calendar years and full details."""
from copy import deepcopy
from pathlib import Path
from app.declare.analysis import validate_analysis
from app.declare.privacy import schemas_for_analysis
from app.declare.registry import ITEMS_BY_ID
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.identity import build_identity_index
from app.ingest.models import UNKNOWN_FILE_SIZE
from app.ingest.privacy import PrivacyPolicy
from tests.fixture_messages import load_export
from app.measure import runtime
from app.measure.analysis import AnalysisSession
from app.measure.context import InsightContext
from app.view.blocks import blocks
from tests._helpers import msg, user, text_element, image_element, file_element, face_element, market_face_element, reply_element, write_export
from tests.measure.test_lifecycle_facts import stamp

def test_media_and_records_retain_observations_and_derive_private_labels(tmp_path):
    early, late = (stamp('2025-01-01T12:00:00'), stamp('2026-01-01T12:00:00'))
    messages = [msg(msg_id='old', seq=1, ts=early, sender=user('10001', '同名'), elements=[text_element('长消息内容' * 40), image_element(size=2 * 1024 * 1024), file_element('私密文件.pdf', 4 * 1024 * 1024), face_element('1', '/笑'), market_face_element()])]
    messages.extend((msg(msg_id=str(index), seq=index + 1, ts=late, sender=user(str(10000 + index), '同名'), elements=[text_element('重复文本 😀😀😀')]) for index in range(1, 9)))
    messages.append(msg(msg_id='reply', seq=10, ts=late + 60000, sender=user('10002', '同名'), elements=[reply_element('old', '10001', '同名'), image_element(size=512), face_element('1', '[笑]'), market_face_element()]))
    export = load_export(str(write_export(tmp_path, messages)))
    session = AnalysisSession(export, build_identity_index(export.messages), 'media-record-fixture')
    items = [item.id for item in ITEMS_BY_ID.values() if item.domain in ('media', 'rec', 'hist', 'face', 'market')]
    snapshot = session.run('records', item_ids=items)
    assert all((row['status'] == 'ok' for row in snapshot['results'].values())), session.engine.errors
    measures = snapshot['measures']
    assert set(measures['media.spaceTrend']['main']['rows']) == {'2025-01', '2026-01'}
    assert set(measures['hist.types']['main']['rows']) == {'2025-01', '2026-01'}
    assert sum((row['v'] for row in measures['hist.types']['main']['rows'].values())) == len(messages)
    assert len(measures['rec.sameSecond']['main']['rows']['.']['x']['members']) == 8
    assert measures['media.fileSize']['main']['rows']['10001']['x']['filename'] == '私密文件.pdf'
    assert measures['media.dedup']['main']['rows']['.']['x']['ratio'] == 0.5
    face = measures['face.top']['main']['rows']['笑']
    assert face['v'] == 2 and face['x']['users'] == 2
    view = blocks(snapshot, items=items)['blocks']
    assert '2 人用过' in view['face.top']['main']['rows'][0]['display']
    assert next((row for row in view['media.dedup']['main']['detail'] if row['key'] == 'ratio'))['display'] == '50.0%'
    before = deepcopy(snapshot)
    public = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode('public'), schemas_for_analysis(snapshot))
    validate_analysis(public)
    aliases = {raw['pid']: new['pid'] for raw, new in zip(snapshot['roster'], public['roster'])}
    public_view = blocks(public, items=items)['blocks']
    necro = public_view['hist.necro']['main']
    assert necro['who'] == aliases['10001']
    assert necro['text'].startswith(aliases['10002'] + ' 隔了')
    assert len(public_view['rec.sameSecond']['main']['members']) == 8
    assert '同名' not in public_view['rec.sameSecond']['main']['who']
    assert '私密文件.pdf' not in str(public['measures'])
    assert snapshot == before

def test_unknown_file_size_does_not_mask_the_real_maximum(tmp_path):
    now = stamp('2026-01-01T12:00:00')
    sender = user('10001', '甲')
    messages = [msg(msg_id='unknown', seq=1, ts=now, sender=sender,
                    elements=[file_element('unknown', UNKNOWN_FILE_SIZE)]),
                msg(msg_id='known', seq=2, ts=now + 1000, sender=sender,
                    elements=[file_element('known.zip', 3 * 1024**3)])]
    export = load_export(str(write_export(tmp_path, messages)))
    session = AnalysisSession(export, build_identity_index(export.messages), 'unknown-file-size')
    items = ('media.fileSize', 'media.space', 'media.spaceTrend', 'media.fileTypes')
    snapshot = session.run('unknown-file-size', item_ids=items)
    view = blocks(snapshot, items=items)['blocks']
    assert view['media.fileSize']['main']['rows'][0]['display'] == '3.0 GB'
    assert view['media.space']['main']['rows'][0]['display'] == '3.0 GB'
    assert view['media.spaceTrend']['main']['points'][0]['bytes'] == 3 * 1024**3
    assert sum(row['value'] for row in view['media.fileTypes']['main']['bins']) == 2

    legacy = snapshot['measures']['media.fileSize']['main']
    legacy['rows']['10001'].update(v=UNKNOWN_FILE_SIZE, d='8796093022208.0 MB')
    ranked = blocks(snapshot, items=['media.fileSize'])['blocks']['media.fileSize']['main']
    assert not ranked['rows']
    assert '重新分析' in ranked['note']


def test_resource_space_reformats_saved_totals_and_excludes_unknown_sizes():
    from app.view.present.rank import present

    output = ITEMS_BY_ID['media.space'].outputs['main']
    measure = {'rows': {
        '1': {'v': 3 * UNKNOWN_FILE_SIZE + 512, 'd': '26388279281759.9 MB'},
        '2': {'v': 2 * 1024**4, 'd': '2097152.0 MB'},
        '3': {'v': 3 * 1024**3, 'd': '3072.0 MB'},
        '4': {'v': 512, 'd': '0.0 MB'},
    }, 'facts': {'total': 4, 'note': '旧分析的受影响合计'}}
    ranked = present(measure, output)
    assert ranked['unit'] == 'B'
    assert [row['display'] for row in ranked['rows']] == ['2.0 TB', '3.0 GB', '512 B']
    assert ranked['rows'][0]['value'] == 2 * 1024**4
    assert ranked['total'] == 3
    assert '重新分析' in ranked['note']
    assert measure['facts']['total'] == 4


def test_migrated_media_record_and_face_domains_do_not_construct_payloads(monkeypatch):
    import importlib

    def forbidden(*args, **kwargs):
        raise AssertionError('Facts must not construct a presentation or ledger')
    monkeypatch.setattr(runtime, 'emit_calculator_result', forbidden, raising=False)
    monkeypatch.setattr(InsightContext, 'offer', forbidden, raising=False)
    domains = ('media', 'rec', 'hist', 'face', 'market', 'life')
    for domain in (value for value in domains if value != 'media'):
        module = importlib.import_module('app.measure.recipe_history' if domain == 'hist' else 'app.measure.recipe_records' if domain == 'rec' else 'app.measure.recipe_calendar' if domain == 'life' else 'app.measure.recipe_' + domain if domain in ('face', 'market') else 'app.measure.domains.' + domain)
        for name in ('hand', 'rank_payload', 'rank_rows', 'keyed_rows', 'record_payload', 'dist_payload', 'series_payload', 'stat_payload', 'cloud_payload'):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, forbidden)
    path = Path(__file__).resolve().parents[2] / 'templates/_toolkit/dataset/corpus.json'
    export = load_export(str(path))
    session = AnalysisSession(export, build_identity_index(export.messages), 'independent-domains')
    items = [item.id for item in ITEMS_BY_ID.values() if item.domain in domains]
    snapshot = session.run('independent', item_ids=items)
    assert all((row['status'] == 'ok' for row in snapshot['results'].values())), session.engine.errors
