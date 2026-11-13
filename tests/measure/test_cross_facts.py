"""Cross-dimension facts use complete populations and explicit denominators."""
from copy import deepcopy
from app.declare.registry import ITEMS_BY_ID
from app.declare.privacy import schemas_for_analysis
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.privacy import PrivacyPolicy
from app.measure import runtime
from app.measure.context import InsightContext
from app.view.blocks import blocks
from tests._helpers import msg, user, text_element, reply_element, image_element
from tests.measure.test_member_scope import message, session_for

def test_bot_human_counts_do_not_overlap_and_respect_explicit_member_filters(tmp_path):
    messages = [message(index + 1, '10001', '2026-01-01T12:00:00') for index in range(8)]
    messages += [msg(msg_id=str(100 + index), seq=100 + index, ts=1793080800000 + index * 60000, sender=user('90001', '群管家'), elements=[text_element('欢迎加入本群')]) for index in range(6)]
    for drop in (True, False):
        session = session_for(tmp_path, messages, {'filters': {'drop_bots': drop}})
        snapshot = session.run('bot-scope', item_ids=['cross.botHuman'])
        assert snapshot['results']['cross.botHuman']['status'] == 'ok', session.engine.errors
        output = snapshot['measures']['cross.botHuman']
        assert output['main']['rows']['left']['v'] == 6
        assert output['main']['rows']['right']['v'] == 8
        assert output['main']['facts']['totalMessages'] == 14
        assert output['personal']['rows']['10001']['v'] == 100
        if not drop:
            assert output['personal']['rows']['90001']['state'] == 'not_applicable'
    selected = session_for(tmp_path, messages, {'filters': {'exclude_uins': ['90001']}}).run('exclude-bot', item_ids=['cross.botHuman'])
    assert selected['measures']['cross.botHuman']['main']['rows']['left']['v'] == 0
    assert selected['measures']['cross.botHuman']['main']['facts']['totalMessages'] == 8

def test_all_cross_items_emit_directly_with_typed_references_and_real_bucket_counts(tmp_path, monkeypatch):
    messages = []
    for member, count in enumerate((12, 10, 8, 6)):
        messages += [message(len(messages) + index + 1, str(10001 + member), '2026-01-01T12:00:00', text_element('正常聊天内容' * (member + 1))) for index in range(count)]
    messages.append(message(100, '10001', '2026-01-01T12:00:00', image_element()))

    def forbidden(*args, **kwargs):
        raise AssertionError('Cross-domain facts must not use payloads or ledger')
    monkeypatch.setattr(InsightContext, 'offer', forbidden, raising=False)
    monkeypatch.setattr(runtime, 'emit_calculator_result', forbidden, raising=False)
    session = session_for(tmp_path, messages, {})
    snapshot = session.run('direct-cross', item_ids=[item.id for item in ITEMS_BY_ID.values() if item.domain == 'cross'])
    assert all((row['status'] == 'ok' for row in snapshot['results'].values())), session.engine.errors
    length = snapshot['measures']['cross.lengthCrowd']
    assert length['personal']['rows']['10001']['n'] == 13
    assert 'v' in length['personal']['rows']['10001']
    for row in length['main']['rows'].values():
        assert row['v'] == row['x']['charsPerMessage']
    shared = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode('public'), schemas_for_analysis(snapshot))
    assert '10001' not in str(shared['measures'])
