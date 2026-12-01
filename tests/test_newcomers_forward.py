"""Evidence-based newcomer and forward-message reports."""
from app.ingest.identity import build_identity_index
from tests.fixture_messages import load_export
from app.measure.analysis import AnalysisSession
from tests._helpers import TS_2026_10_27_0600Z, msg, text_element, user, write_export


def test_newcomer_requires_structured_target_identity_and_forward_has_personal_and_group_totals(tmp_path):
    joined = msg(msg_id='join', seq=1, ts=TS_2026_10_27_0600Z - 1000,
        sender=user('0', '系统', uid=''), elements=[{
            'type': 'system', 'data': {'subType': 4, 'text': '有人加入群聊', 'items': [
                {'type': 'qq', 'uid': 'new-user', 'uin': '10002', 'text': '新成员'},
                {'type': 'nor', 'text': '加入了群聊'},
            ]}}], declared_type='system', system=True)
    first_speech = msg(msg_id='speech-1', seq=2, ts=TS_2026_10_27_0600Z,
        sender=user('10002', '新成员', uid='new-user'), elements=[text_element('hello')])
    forward = msg(msg_id='forward-1', seq=3, ts=TS_2026_10_27_0600Z + 1000,
        sender=user('10002', '新成员', uid='new-user'), elements=[{
            'type': 'forward', 'data': {'title': '记录', 'messageCount': 5}}])
    unresolved = msg(msg_id='join-unknown', seq=4, ts=TS_2026_10_27_0600Z + 2000,
        sender=user('0', '系统', uid=''), elements=[{
            'type': 'system', 'data': {'subType': 4, 'text': '有人加入群聊'}}],
        declared_type='system', system=True)
    path = write_export(tmp_path, [joined, first_speech, forward, unresolved])
    export = load_export(str(path))
    session = AnalysisSession(export, build_identity_index(export.messages), 'newcomers-forward')
    snapshot = session.run('newcomers-forward', item_ids=['life.newcomers', 'social.forward'])

    assert all(result['status'] == 'ok' for result in snapshot['results'].values()), session.engine.errors
    newcomers = snapshot['measures']['life.newcomers']
    assert newcomers['main']['rows']['.']['v'] == 1
    assert newcomers['main']['rows']['.']['x'] == {
        'events': 1, 'activePeople': 1, 'silentPeople': 0, 'messages': 2,
        'activeShare': 1.0, 'knownPeople': 1, 'unresolvedPeople': 1}
    assert newcomers['people']['rows']['10002']['x'] == {
        'joined': True, 'joinTs': TS_2026_10_27_0600Z - 1000, 'days': 1, 'events': 1}
    forward = snapshot['measures']['social.forward']
    assert forward['main']['rows']['10002']['v'] == 1
    assert forward['main']['rows']['10002']['x'] == {
        'messages': 1, 'share': 0.5, 'containedMessages': 5, 'unexpanded': 0}
    assert forward['summary']['rows']['.']['v'] == 1
    assert forward['summary']['rows']['.']['x'] == {
        'people': 1, 'messages': 1, 'containedMessages': 5, 'unexpanded': 0}
    assert all(result['status'] == 'ok' for result in snapshot['results'].values())
