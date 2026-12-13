"""Profile facts retain aliases and numeric evidence with owner-aware privacy."""
from copy import deepcopy
from app.declare.analysis import validate_analysis
from app.declare.privacy import schemas_for_analysis
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.identity import build_identity_index
from app.ingest.privacy import PrivacyPolicy
from tests.fixture_messages import load_export
from app.measure import runtime
from app.measure.analysis import AnalysisSession
from app.measure.context import InsightContext
from app.view.blocks import blocks
from app.view.personal import personal
from tests._helpers import msg, user, text_element, write_export

def session_for(tmp_path, messages):
    export = load_export(str(write_export(tmp_path, messages)))
    return AnalysisSession(export, build_identity_index(export.messages), 'profiles-fixture')

def test_alias_lists_are_complete_and_duplicate_names_anonymize_to_their_owner(tmp_path):
    messages = [msg(msg_id=str(index), seq=index + 1, ts=1793080800000 + index * 60000, sender=user('10001', '甲%d' % index, nickname='共同名'), elements=[text_element('正常聊天内容')]) for index in range(10)]
    messages.extend((msg(msg_id='second%d' % index, seq=11 + index, ts=1793081400000 + index * 60000, sender=user('10002', '乙%d' % index, nickname='共同名'), elements=[text_element('正常聊天内容')]) for index in range(3)))
    snapshot = session_for(tmp_path, messages).run('aliases', item_ids=['person.rename', 'person.roster', 'person.avatar'])
    before = deepcopy(snapshot)
    raw_aliases = snapshot['measures']['person.roster']['main']['rows']['10001']['x']['aliases']
    assert len(raw_aliases) > 8
    assert snapshot['measures']['person.rename']['main']['rows']['10001']['x']['names'] == raw_aliases
    assert personal(snapshot, '10001')['cells']['person.avatar']['main']['d'] == '号 10001'
    public = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode('public'), schemas_for_analysis(snapshot))
    validate_analysis(public)
    for member in public['roster']:
        pid = member['pid']
        assert set(public['measures']['person.roster']['main']['rows'][pid]['x']['aliases']) == {pid}
        assert set(public['measures']['person.rename']['main']['rows'][pid]['x']['names']) == {pid}
        assert personal(public, pid)['cells']['person.avatar']['main']['d'] == '号码已隐藏'
    assert '共同名' not in str(public['measures'])
    assert '10001' not in str(public['measures'])
    assert snapshot == before
    assert apply_analysis_privacy(public, PrivacyPolicy.from_mode('public'), schemas_for_analysis(public)) == public

def test_avatar_output_accepts_members_without_a_qq_account_id(tmp_path):
    messages = [msg(msg_id='anonymous', seq=1, ts=1793080800000, sender=user('', '无账号成员', uid='u_no_qq_account'), elements=[text_element('这条消息仍然属于一个成员')])]
    snapshot = session_for(tmp_path, messages).run('missing-uin', item_ids=['person.avatar'])
    assert snapshot['results']['person.avatar']['status'] == 'ok'
    assert snapshot['measures']['person.avatar']['main']['rows']

def test_twin_reference_population_and_wider_personal_neighbors_remain_distinct(tmp_path, monkeypatch):

    def forbidden(*args, **kwargs):
        raise AssertionError('Profile facts must not construct a ledger or payload')
    monkeypatch.setattr(InsightContext, 'offer', forbidden, raising=False)
    monkeypatch.setattr(runtime, 'emit_calculator_result', forbidden, raising=False)
    messages = []
    for member, count in enumerate((5, 4, 3, 2)):
        for _ in range(count):
            index = len(messages)
            messages.append(msg(msg_id=str(index), seq=index + 1, ts=1793080800000 + index * 60000, sender=user(str(10001 + member), '同名'), elements=[text_element('正常消息内容')]))
    session = session_for(tmp_path, messages)
    snapshot = session.run('neighbors', item_ids=['person.twin'], changes={'person.twin': {'threshold.person.twin_min_messages': 1, 'threshold.person.twin_top': 2}})
    assert snapshot['results']['person.twin']['status'] == 'ok', session.engine.errors
    output = snapshot['measures']['person.twin']
    assert len(output['main']['rows']) == 1
    assert output['main']['facts']['referencePeople'] == ['10001', '10002']
    assert len(output['main']['facts']['means']) == len(output['main']['facts']['deviations']) == 9
    assert len(output['personal']['rows']) == 4
    assert all((len(row['x']['vector']) == 9 for row in output['personal']['rows'].values()))
    public = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode('public'), schemas_for_analysis(snapshot))
    validate_analysis(public)
    from app.view.reader import reader
    neighbors = reader(public)['outputs']['person.twin::personal']['rows']
    for pid, row in neighbors.items():
        assert row['likeName'].startswith('群友') and row['likeName'] in row['display']
        assert '对方的结果可能不同' in row['display'] and '同名' not in row['display']
        assert reader(public, member=pid)['outputs']['person.twin::personal']['rows'][pid] == row
    view = blocks(public, items=['person.twin'])['blocks']['person.twin']['main']
    assert all((row['fromName'].startswith('群友') and row['toName'].startswith('群友') for row in view['pairs']))


def test_shared_message_is_not_always_a_personal_repeat(tmp_path):
    from app.view.reader import reader

    prefix = '月光洒在纸飞机上' * 6
    texts = [('10001', prefix + '甲'), ('10002', prefix + '甲'), ('10002', prefix + '甲'),
             ('10003', prefix + '乙'), ('10004', prefix + '乙')]
    messages = [msg(msg_id=str(i), seq=i + 1, ts=1793080800000 + i * 60000,
                    sender=user(pid, '群友'), elements=[text_element(text)])
                for i, (pid, text) in enumerate(texts)]
    snapshot = session_for(tmp_path, messages).run('repeat-counts', item_ids=['rec.topText'])
    validate_analysis(snapshot)
    rows = reader(snapshot)['outputs']['rec.topText::personal']['rows']
    assert [rows[pid]['value'] for pid in ('10001', '10002')] == [1, 2]
    assert rows['10001']['text'] == rows['10003']['text'] == prefix[:40]
    assert rows['10001']['groupCount'] == 3 and rows['10003']['groupCount'] == 2
    assert rows['10001']['truncated']
    snapshot['results']['rec.topText']['outputRevisions']['personal'] = 2
    for row in snapshot['measures']['rec.topText']['personal']['rows'].values():
        row['x'].pop('truncated')
        row['x'].pop('groupCount')
    validate_analysis(snapshot)
    old = reader(snapshot)['outputs']['rec.topText::personal']['rows']['10001']
    assert old['value'] == 1 and 'groupCount' not in old
