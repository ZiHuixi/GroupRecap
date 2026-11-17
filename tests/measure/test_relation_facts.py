"""Relations retain every qualifying pair and correctly scoped sample evidence."""
from app.declare.analysis import validate_analysis
from app.declare.privacy import schemas_for_analysis
from app.declare.registry import ITEMS_BY_ID
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.identity import build_identity_index
from app.ingest.privacy import PrivacyPolicy
from app.ingest.qce import load_export
from app.measure import runtime
from app.measure.analysis import AnalysisSession
from app.measure.context import InsightContext
from app.measure.datasets.relations import RelationDataset
from app.view.blocks import blocks
from tests._helpers import msg, user, text_element, at_element, write_export


def test_neighbours_questions_and_mentions_need_no_random_message_pages(tmp_path):
    rows = [
        msg(msg_id='a', seq=1, ts=1793080800000, sender=user('10001', '甲'),
            elements=[text_element('有人吗？'), at_element('10002', '乙')]),
        msg(msg_id='b', seq=2, ts=1793080830000, sender=user('10002', '乙'),
            elements=[text_element('在'), at_element('10001', '甲')]),
        msg(msg_id='c', seq=3, ts=1793080920000, sender=user('10001', '甲'),
            elements=[text_element('谢谢'), at_element('10002', '乙')]),
    ]
    messages = load_export(str(write_export(tmp_path, rows))).messages

    class SequentialOnly:
        def __len__(self):
            return len(messages)

        def __iter__(self):
            return iter(messages)

        def __getitem__(self, index):
            raise AssertionError('A neighbour lookup must not decode a corpus page')

    actual = RelationDataset.build(SequentialOnly(), build_identity_index(messages), ())
    assert tuple(actual.answer_delays) == (30.0,)
    assert tuple(actual.adjacent) == (('10001', '10002', 30000), ('10002', '10001', 90000))
    assert tuple(actual.ignored_gaps['10002']) == (30.0, -1.0)
    assert tuple(actual.ignored_gaps['10001']) == (90.0,)

def test_relation_pairs_and_shared_targets_are_complete_before_view_selection(tmp_path, monkeypatch):

    def forbidden(*args, **kwargs):
        raise AssertionError('Relation facts must not construct a ledger or pair presentation')
    monkeypatch.setattr(InsightContext, 'offer', forbidden, raising=False)
    monkeypatch.setattr(InsightContext, 'pair_rows', forbidden, raising=False)
    monkeypatch.setattr(runtime, 'emit_calculator_result', forbidden, raising=False)
    messages = []
    for target in range(12):
        index = len(messages)
        messages.append(msg(msg_id=str(index), seq=index + 1, ts=1793080800000 + index * 60000, sender=user(str(30001 + target), '同名'), elements=[text_element('目标成员发言')]))
    for source in ('10001', '10002'):
        for target in range(12):
            for _ in range(2):
                index = len(messages)
                messages.append(msg(msg_id=str(index), seq=index + 1, ts=1793080800000 + index * 60000, sender=user(source, '同名'), elements=[text_element('联系一下'), at_element(str(30001 + target), '同名')]))
    export = load_export(str(write_export(tmp_path, messages)))
    session = AnalysisSession(export, build_identity_index(export.messages), 'relation-facts')
    items = [item_id for item_id in ITEMS_BY_ID if item_id.startswith('rel.')]
    snapshot = session.run('relations', item_ids=items)
    assert all((row['status'] == 'ok' for row in snapshot['results'].values())), session.engine.errors
    measures = snapshot['measures']
    assert len(measures['rel.closest']['main']['rows']) == 24
    assert len(blocks(snapshot, items=['rel.closest'])['blocks']['rel.closest']['main']['pairs']) == 20
    assert len(blocks(snapshot, items=['rel.closest'], rule={'top': 100})['blocks']['rel.closest']['main']['pairs']) == 24
    ignored = measures['rel.ignored']['main']['rows']['30001']
    assert ignored['state'] == 'insufficient' and ignored['n'] == 2 and (ignored['minN'] >= 5)
    assert 'partnerName' not in measures['rel.closest']['personal']['rows']['10001']['x']
    public = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode('public'), schemas_for_analysis(snapshot))
    validate_analysis(public)
