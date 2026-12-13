"""Social outputs preserve topology and references without presentation builders."""
from copy import deepcopy
from pathlib import Path
from app.declare.analysis import validate_analysis
from app.declare.registry import ITEMS_BY_ID
from app.ingest.identity import build_identity_index
from tests.fixture_messages import load_export
from app.measure.analysis import AnalysisSession
from app.measure.context import InsightContext
from app.measure import runtime
from app.view.blocks import blocks
from app.view.personal import personal
from app.view.reader import reader
from app.view.review import review_rows
from tests._helpers import at_element, reply_element, text_element
from tests.measure.test_member_scope import message, session_for


def test_combined_interactions_count_each_recipient_once_and_keep_directions(tmp_path):
    a, b, c = '10001', '10002', '10003'
    messages = []

    def send(pid, *elements):
        i = len(messages) + 1
        messages.append(message(i, pid, f'2026-01-01T12:00:{i:02d}', *elements, text_element(f'第{i}场')))

    for pid in (a, b, c):
        for _ in range(5):
            send(pid)
    send(a, reply_element('6', b, '成员乙'), at_element(b, '成员乙'),
         at_element(b, '成员乙'), at_element(c, '成员丙'))
    send(a, at_element(b, '成员乙'))
    send(b, at_element(a, '成员甲'))
    send(c, at_element(a, '成员甲'))
    items = ['rel.closest', 'social.focus', 'social.balance', 'social.at', 'social.reply']
    snapshot = session_for(tmp_path, messages, {}).run('contacts', item_ids=items)
    measures = snapshot['measures']
    assert sum(r['v'] for r in measures['social.at']['main']['edges']) == 6
    assert sum(r['v'] for r in measures['social.reply']['main']['edges']) == 1
    closest = measures['rel.closest']
    assert sum(r['v'] for r in closest['main']['rows'].values()) == 5
    assert closest['personal']['rows'][a]['x'] == {'partner': b, 'total': 3, 'sent': 2, 'received': 1}
    partners = reader(snapshot)['outputs']['rel.closest::personal']['rows']
    assert [(p['pid'], p['sent'], p['received']) for p in partners[a]['partners']] == [(b, 2, 1), (c, 1, 1)]
    assert partners[b]['partners'][0]['received'] == 2
    focus = measures['social.focus']['main']['rows']
    assert (focus[a]['v'], focus[a]['x']) == (0.667, {'target': b, 'contacts': 3})
    assert focus[b]['state'] == 'not_applicable'
    assert not measures['social.balance']['main']['rows']
    assert measures['social.balance']['personal']['rows'][c]['state'] == 'not_applicable'

    # Older reports contain totals only. Never infer a direction from their ranking.
    for item, output, fields in (('social.focus', 'main', ('contacts',)),
                                 ('rel.closest', 'main', ('forward', 'backward')),
                                 ('rel.closest', 'personal', ('sent', 'received'))):
        snapshot['results'][item]['outputRevisions'][output] = 2
        for row in measures[item][output]['rows'].values():
            for key in fields:
                row.get('x', {}).pop(key, None)
    validate_analysis(snapshot)
    old = reader(snapshot)['outputs']['rel.closest::personal']['rows'][a]['partners'][0]
    assert old['value'] == 3 and 'sent' not in old and 'received' not in old


def test_balance_personal_uses_the_same_qualified_pairs_as_the_group(tmp_path):
    a, b, c, d = '10001', '10002', '10003', '10004'
    messages = []
    for sender, target, count in ((a, b, 5), (b, a, 4), (a, c, 1), (c, a, 1), (b, d, 3), (d, b, 2)):
        for _ in range(count):
            i = len(messages) + 1
            messages.append(message(i, sender, f'2026-01-01T12:00:{i:02d}',
                                    at_element(target, '成员' + target), text_element(f'报名{i}')))
    snapshot = session_for(tmp_path, messages, {}).run('balanced', item_ids=['social.balance'])
    measures = snapshot['measures']['social.balance']
    pair, = measures['main']['rows'].values()
    assert (pair['v'], pair['x']['balance']) == (9, 0.8)
    people = measures['personal']['rows']
    assert (people[a]['v'], people[a]['x']['partner'], people[b]['x']['partner']) == (0.8, b, a)
    assert people[c]['state'] == people[d]['state'] == 'not_applicable'


def test_repeat_citations_and_reply_only_focus_keep_their_denominators(tmp_path):
    messages = [message(i, '10001', f'2026-01-01T12:00:{i:02d}', text_element(f'第{i}场'))
                for i in range(1, 11)]
    messages += [message(i, '10002', f'2026-01-01T12:00:{i:02d}',
                         reply_element('1', '10001', '成员10001'), text_element(f'报名{i}'))
                 for i in range(11, 26)]
    snapshot = session_for(tmp_path, messages, {}).run('citations', item_ids=['social.cited', 'social.focus'])
    views = blocks(snapshot)['blocks']
    focus = views['social.focus']['main']['rows'][0]
    assert (focus['key'], focus['target'], focus['display']) == ('10002', '10001', '100.0%')
    assert '引用回复' in views['social.focus']['main']['note']
    cited = views['social.cited']['main']
    assert cited['rows'][0]['value'] == 1.5
    assert cited['rows'][0]['display'] == '150次/百条'
    assert '60.0 次' in cited['note']

    # 旧报告保存的百分号和旧说明在展示时纠正，不改写快照。
    measure = snapshot['measures']['social.cited']['main']
    measure['rows']['10001']['d'] = '150.0%'
    measure['facts']['note'] = '被回复次数 ÷ 发言条数；全群平均 60.0%（每条消息有这么大比例被人回复）'
    before = deepcopy(snapshot)
    assert blocks(snapshot)['blocks']['social.cited']['main'] == cited
    source = 'social.cited::main'
    assert reader(snapshot)['outputs'][source]['rows']['10001']['display'] == '150次/百条'
    assert personal(snapshot, '10001')['cells']['social.cited']['main']['d'] == '150次/百条'
    assert review_rows(snapshot, source)['rows'][0]['display'] == '150次/百条'
    assert snapshot == before


def test_social_network_facts_match_original_topology_and_keep_all_community_members(monkeypatch):
    path = Path(__file__).resolve().parents[2] / 'templates/_toolkit/dataset/corpus.json'
    export = load_export(str(path))
    session = AnalysisSession(export, build_identity_index(export.messages), 'social-corpus')
    items = [key for key in ITEMS_BY_ID if key.startswith('social.')]
    from app.declare.recipes import RECIPES
    assert all((key in RECIPES for key in items))

    def forbidden(*args, **kwargs):
        raise AssertionError('Social calculation called a presentation or ledger builder')
    monkeypatch.setattr(InsightContext, 'offer', forbidden, raising=False)
    monkeypatch.setattr(InsightContext, 'pair_rows', forbidden, raising=False)
    monkeypatch.setattr(runtime, 'emit_calculator_result', forbidden, raising=False)
    snapshot = session.run('social-facts', item_ids=items)
    assert all((row['status'] == 'ok' for row in snapshot['results'].values())), session.engine.errors
    before = deepcopy(snapshot)
    views = blocks(snapshot)
    for item_id in ('social.at', 'social.reply'):
        from collections import Counter
        edges = Counter()
        messages = session.preprocessing.messages({}, {}).kept
        for message in messages:
            targets = [m.uin for m in message.mentions if m.at_type != 1] if item_id == 'social.at' else [message.reply_to.sender_uin] if message.reply_to else []
            for target in targets:
                if target in {row['pid'] for row in snapshot['roster']} and target != message.sender.uin:
                    edges[message.sender.uin, target] += 1
        expected_edges = dict(edges)
        actual = snapshot['measures'][item_id]['main']
        assert {(row['source'], row['target']): row['v'] for row in actual['edges']} == expected_edges
        assert all((not row.get('x') for row in actual['rows'].values()))
        names = {row['pid']: row['name'] for row in snapshot['roster']}
        assert all((row['name'] == names[row['key']] for row in views['blocks'][item_id]['main']['nodes']))
    for item_id in ('social.balance',):
        for cell in snapshot['measures'][item_id]['main']['rows'].values():
            assert cell['x']['a'] in {row['pid'] for row in snapshot['roster']}
            assert cell['x']['b'] in {row['pid'] for row in snapshot['roster']}
    assert snapshot == before
