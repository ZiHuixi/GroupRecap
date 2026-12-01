"""Meme facts and preprocessing retain qualified observations beyond old caps."""
from types import SimpleNamespace
from pathlib import Path
from dataclasses import replace
from app.declare.params import effective_values
from app.declare.privacy import schemas_for_analysis
from app.declare.registry import ITEMS_BY_ID
from app.declare.sources import effective_keys
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.identity import build_identity_index
from app.ingest.privacy import PrivacyPolicy
from tests.fixture_messages import load_export
from app.measure import runtime
from app.measure.analysis import AnalysisSession
from app.measure.emit import Emit
from app.measure.engine import Context
from app.measure.toolkit.repeat import detect_repeats
from app.measure.toolkit.memes import MemeOptions, build_stage1, mine_memes_cached
from app.measure.toolkit.segment import Segmenter
from app.measure.toolkit.wordpair import WordPairOptions, mine_word_pairs
from app.view.blocks import blocks
from tests._helpers import msg, user, text_element, write_export

def session_for(tmp_path, messages):
    export = load_export(str(write_export(tmp_path, messages)))
    return AnalysisSession(export, build_identity_index(export.messages), 'meme-facts-fixture')

def test_numeric_report_uses_complete_runs_for_counts_and_examples(tmp_path):
    late_match = '甲' * 450 + '20人'
    texts = [('10002', '25300'), ('10002', '2019'), ('10002', 'https://example.com/30/20'),
             ('10001', '30'), ('10001', '约30个，30元'), ('10001', '再过30秒'),
             ('10001', 'A30B'), ('10001', '20'), ('10001', '20点，20人'), ('10001', late_match)]
    messages = [msg(msg_id=str(index), seq=index + 1, ts=1793080800000 + index * 1000,
                    sender=user(pid, '成员'), elements=[text_element(text)])
                for index, (pid, text) in enumerate(texts)]
    snapshot = session_for(tmp_path, messages).run(
        'numeric-boundaries', item_ids=['meme.numeric'],
        changes={'meme.numeric': {'numeric.min_occ': 3}},
    )
    outputs = snapshot['measures']['meme.numeric']
    group = outputs['main']['rows']
    assert {number: row['v'] for number, row in group.items()} == {'30': 4, '20': 3}
    assert group['30']['x']['samples'] == ['30', '约30个，30元', '再过30秒']
    assert group['20']['x']['samples'] == ['20', '20点，20人', late_match[-401:-1]]
    people = outputs['personal']['rows']
    assert people['10001']['x']['text'] == '30'
    assert people['10001']['v'] == 4
    assert people['10002']['v'] == 0


def test_numeric_source_retains_more_than_two_hundred_candidates(tmp_path):
    messages = [msg(msg_id=str(index * 3 + copy), seq=index * 3 + copy + 1, ts=1793080800000 + (index * 3 + copy) * 1000, sender=user('10002' if index == 210 else '10001', '同名'), elements=[text_element(str(8000 + index))]) for index in range(211) for copy in range(3)]
    session = session_for(tmp_path, messages)
    snapshot = session.run('full-numerics', item_ids=['meme.numeric'], changes={'meme.numeric': {'numeric.min_occ': 3, 'analyze.numeric_min_bare_ratio': 0.0}})
    outputs = snapshot['measures']['meme.numeric']
    assert len(outputs['main']['rows']) == 211
    assert outputs['personal']['rows']['10002']['v'] == 3
    assert outputs['personal']['rows']['10002']['x']['text'] == '8210'
    assert len(blocks(snapshot, items=['meme.numeric'])['blocks']['meme.numeric']['main']['rows']) == 30
    assert len(blocks(snapshot, items=['meme.numeric'], rule={'top': 500})['blocks']['meme.numeric']['main']['rows']) == 211

def test_repeat_and_chain_sources_keep_all_events_and_stable_participants(tmp_path):
    messages = [msg(msg_id=str(event * 5 + member), seq=event * 5 + member + 1, ts=1793080800000 + event * 60000 + member * 1000, sender=user(str(10001 + member), '同名'), elements=[text_element('接龙第%02d段' % event)]) for event in range(12) for member in range(5)]
    session = session_for(tmp_path, messages)
    snapshot = session.run('all-events', item_ids=['meme.repeat'])
    for item_id in ('meme.repeat',):
        assert len(snapshot['measures'][item_id]['main']['rows']) == 12
        assert snapshot['measures'][item_id]['personal']['rows']['10001']['v'] == 12
    repeats = snapshot['measures']['meme.repeat']['main']['rows']
    assert all((len(row['x']['members']) == 5 for row in repeats.values()))
    public = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode('public'), schemas_for_analysis(snapshot))
    view = blocks(public, items=['meme.repeat'])['blocks']['meme.repeat']['main']
    assert all((row['initiatorName'].startswith('群友') and '同名' not in row['display'] for row in view['rows']))
    assert len(detect_repeats(session.export.messages, key_of=session.identity.key_of).events) == 10

def test_personal_best_uses_every_qualified_meme_candidate(tmp_path, monkeypatch):
    import app.measure.recipe_culture as domain
    from app.measure.context import InsightContext

    def forbidden(*args, **kwargs):
        raise AssertionError('Meme facts must not construct a ledger or payload')
    monkeypatch.setattr(InsightContext, 'offer', forbidden, raising=False)
    monkeypatch.setattr(runtime, 'emit_calculator_result', forbidden, raising=False)
    for helper in ('hand', 'rank_payload', 'dist_payload', 'meta_payload', '_text_rows'):
        assert not hasattr(domain, helper)
    session = session_for(tmp_path, [msg(msg_id='one', seq=1, ts=1793080800000, sender=user('10001', '甲'), elements=[text_element('候选编号32')])])
    for item_id in ('meme.hot',):
        item = ITEMS_BY_ID[item_id]
        params = effective_values(effective_keys(item))
        sources, _ = session.preprocessing.graph.resolve(item.sources, params, 'full-candidates')
        ctx = session.preprocessing.context(Context(item_id, params, sources))
        ctx.current_item = item_id
        ctx.memes = SimpleNamespace(candidates=[SimpleNamespace(text='候选编号%02d' % index, count=100 - index, senders=3, verdict='梗') for index in range(33)], verdict_counts={'梗': 33}, suppressed=[], stats={})
        writer = Emit(item, session.roster())
        from app.measure.datasets.culture import CultureDataset
        from app.measure.recipes import execute
        from app.declare.recipes import RECIPES
        ctx.meme_facts = CultureDataset.build(ctx.memes, sources['culture_messages'], 'meme')
        execute(RECIPES[item_id], ctx, writer)
        outputs, _ = writer.commit()
        assert len(outputs['main']['rows']) == 33
        assert outputs['personal']['rows']['10001']['v'] == 1
        assert outputs['personal']['rows']['10001']['x']['candidates'] == 33

def test_full_meme_and_wordpair_sources_keep_every_qualified_candidate():
    from tests.test_wordpair import _corpus, _cut2
    corpus = _corpus([('星河', '远航'), ('雾山', '微雨')])
    options = WordPairOptions(top_n=1, min_pmi=0, min_entropy=0.1, score_cutoff=0)
    limited = mine_word_pairs(corpus, _cut2, options=options)
    complete = mine_word_pairs(corpus, _cut2, options=options, retain_all=True)
    assert len(limited.candidates) == 1
    assert len(complete.candidates) == complete.stats['clean'] > 1
    path = Path(__file__).resolve().parents[2] / 'templates/_toolkit/dataset/corpus.json'
    export = load_export(str(path))
    identity, segmenter = (build_identity_index(export.messages), Segmenter())
    stage = build_stage1(export.messages, key_of=identity.key_of, cut=segmenter.cut)
    options = replace(MemeOptions(), top_n=1)
    limited = mine_memes_cached(stage, cut=segmenter.cut, options=options)
    complete = mine_memes_cached(stage, cut=segmenter.cut, options=options, retain_all=True)
    assert len(limited.candidates) <= 5
    assert len(complete.candidates) == complete.stats['kept'] > 5
    assert len(complete.suppressed) == complete.stats['suppressed']

def test_meme_statistics_keep_full_candidate_evidence_but_views_omit_it(tmp_path):
    session = session_for(tmp_path, [msg(msg_id=str(index), seq=index + 1, ts=1793080800000 + index * 86400000, sender=user('10001', '甲'), elements=[text_element('这是一句固定的候选长正文，用来保留完整证据。')]) for index in range(20)])
    snapshot = session.run('evidence', item_ids=['meme.stats'])
    measure = snapshot['measures']['meme.stats']['main']
    assert measure['facts']['allCandidates']
    assert 'cohesion' in measure['facts']['allCandidates'][0]
    assert 'first_ts' in measure['facts']['allCandidates'][0]
    view = blocks(snapshot, items=['meme.stats'])['blocks']['meme.stats']['main']
    assert 'allCandidates' not in view and 'suppressedCandidates' not in view
    public = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode('public'), schemas_for_analysis(snapshot))
    raw = public['measures']['meme.stats']['main']['facts']['allCandidates'][0]
    assert (raw['first_ts'] + 28800000) % 86400000 == 0
