"""Social outputs preserve topology and references without presentation builders."""
from copy import deepcopy
from pathlib import Path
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
from tests._helpers import reply_element, text_element
from tests.measure.test_member_scope import message, session_for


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
