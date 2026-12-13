"""Families are review evidence with exact scoped counts and private internals."""
import json

from app.declare.privacy import schemas_for_analysis
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.identity import build_identity_index
from app.ingest.privacy import PrivacyPolicy
from tests.fixture_messages import load_export
from app.measure.analysis import AnalysisSession
from app.view.text_review import candidates
from tests._helpers import msg, user, text_element, write_export


def test_rare_variants_reach_report_and_review_as_an_observed_whole_family(tmp_path):
    texts = ['今天我们一起去看天上的星星', '今天我们马上去看天上的星星',
             '今天我们都要去看天上的星星']
    messages = [msg(msg_id=str(i), seq=i + 1, ts=1793080800000 + i * 86400000,
                    sender=user(str(10001 + i % 4), '成员'), elements=[text_element(texts[i % 3])])
                for i in range(9)]
    export = load_export(str(write_export(tmp_path, messages)))
    identity = build_identity_index(export.messages)

    def analyze(settings=None):
        session = AnalysisSession(export, identity, 'family-pipeline', input_settings=settings)
        result = session.run('family-pipeline', item_ids=['meme.stats', 'meme.hot'])
        assert not session.engine.errors
        return result

    result = analyze()
    families = result['measures']['meme.stats']['main']['facts']['families']
    family = next(row for row in families if len(row['members']) == 3)
    assert family['count'] == 9
    assert {row['count'] for row in family['members']} == {3}
    assert family['reviewStatus'] == 'needs_review'
    assert family['template'] not in result['measures']['meme.hot']['main']['rows']
    review = candidates(result)
    family_rows = [row for row in review if row['domain'] == 'meme']
    assert len(family_rows) == 1
    assert family_rows[0]['word'] == family['candidateText']
    assert family_rows[0]['count'] == 9
    assert {row['text'] for row in family_rows[0]['variants']} == set(texts)
    pool = result['measures']['meme.stats']['main']['facts']['allCandidates']
    assert next(row for row in pool if row['text'] == family['candidateText'])['count'] == 9
    assert '_memberEvidence' not in json.dumps(result)
    public = apply_analysis_privacy(result, PrivacyPolicy.from_mode('public'), schemas_for_analysis(result))
    public_family = next(row for row in public['measures']['meme.stats']['main']['facts']['families']
                         if row['id'] == family['id'])
    assert (public_family['first_ts'] + 28800000) % 86400000 == 0
    assert public_family['count'] == 9

    curated = analyze({'excludedMemes': [texts[0]]})
    remaining = curated['measures']['meme.stats']['main']['facts']['families']
    assert remaining
    assert all(row['count'] == 6 for row in remaining)
    assert all(texts[0] not in {member['text'] for member in row['members']} for row in remaining)


def test_toolkit_slogan_has_one_admitted_expression_across_miners():
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / 'templates/_toolkit/dataset/corpus.json'
    export = load_export(str(path))
    session = AnalysisSession(export, build_identity_index(export.messages), 'toolkit-corpus')
    result = session.run('toolkit', item_ids=['meme.hot', 'meme.stats', 'meme.verdicts'])
    assert not session.engine.errors
    whole, parts = '球可以输夜宵不能少', {'球可以输', '夜宵不能少'}
    hot = result['measures']['meme.hot']
    group = hot['main']['rows']
    assert group[whole]['v'] == 37 and group[whole]['x']['senders'] == 17
    assert not parts.intersection(group)
    fragments = [row['text'] for row in group[whole]['x']['contains']]
    assert all(fragments.count(term) == 1 for term in parts)
    # Core and particle-suffixed variants cover the same position in each message.
    assert '落我这儿' not in group
    lost = next(entry for entry in group['落我这儿了']['x']['contains'] if entry['text'] == '落我这儿')
    assert lost['n'] == lost['occurrences'] == group['落我这儿了']['v'] == 21
    assert not parts.intersection(entry['text'] for row in hot['personal']['rows'].values()
                                  for entry in row.get('x', {}).get('top', []))
    audit = {row['word'] for row in candidates(result) if row['domain'] == 'meme'}
    assert whole in audit and not parts.intersection(audit)
    assert result['measures']['meme.verdicts']['main']['facts']['total'] == len(group)


def test_mixed_literal_uses_independent_messages_for_rank_people_and_review(tmp_path):
    texts = ['球可以输，夜宵不能少'] * 37 + ['夜宵不能少'] * 8
    messages = [msg(msg_id=str(i), seq=i+1, ts=1793080800000 + i * 3600000,
                    sender=user(str(10001+i % 4), '成员'), elements=[text_element(body)])
                for i, body in enumerate(texts)]
    export = load_export(str(write_export(tmp_path, messages)))
    session = AnalysisSession(export, build_identity_index(export.messages), 'mixed')
    result = session.run('mixed', item_ids=['meme.hot', 'meme.stats'])
    assert not session.engine.errors
    term = '夜宵不能少'
    hot = result['measures']['meme.hot']
    group = hot['main']['rows']
    assert group['球可以输夜宵不能少']['v'] == 37
    assert group[term]['v'] == 8
    assert group[term]['x']['totalMessages'] == 45
    assert group[term]['x']['embeddedMessages'] == 37
    assert set(session.expression_review_evidence(result)[term]) == set(range(37, 45))
    assert [entry['count'] for person in hot['personal']['rows'].values()
            for entry in person['x']['top'] if entry['text'] == term] == [2]*4
    row = next(row for row in candidates(result) if row['word'] == term)
    assert any('独立使用的 8 条' in reason for reason in row['reasons'])


def test_observed_short_spellings_absorb_exact_variants_but_preserve_negation(tmp_path):
    forms = ['明天一定', '明天一定！', '明天一定啊', '明天一定哈哈哈', '明天一定去', '明天一定不去']
    messages = [msg(msg_id=str(i), seq=i+1, ts=1793080800000 + i * 3600000,
                    sender=user(str(10001+i % 4), '成员'), elements=[text_element(body)])
                for i, body in enumerate(forms * 17)]
    export = load_export(str(write_export(tmp_path, messages)))
    session = AnalysisSession(export, build_identity_index(export.messages), 'variants')
    result = session.run('variants', item_ids=['meme.hot', 'meme.stats'])
    assert not session.engine.errors
    group = result['measures']['meme.hot']['main']['rows']
    assert {name: cell['v'] for name, cell in group.items()} == {
        '明天一定': 68, '明天一定去': 17, '明天一定不去': 17}
    assert {row['word'] for row in candidates(result) if row['domain'] == 'meme'} == set(group)
    assert group['明天一定']['x']['embeddedMessages'] == 34
    assert sum(row['count'] for row in group['明天一定']['x']['senderSamples']) == 68
    assert set(session.expression_review_evidence(result)['明天一定']) == {
        i for i in range(len(messages)) if i % 6 < 4}


def test_completion_uses_whole_attested_spelling_in_group_personal_and_evidence(tmp_path):
    whole = '作业写了吗'
    texts = [whole]*24 + ['热水来啦']*24
    messages = [msg(msg_id=str(i), seq=i+1, ts=1793080800000 + i * 3600000,
                    sender=user(str(10001+i % 4), '成员'), elements=[text_element(body)])
                for i, body in enumerate(texts)]
    export = load_export(str(write_export(tmp_path, messages)))
    session = AnalysisSession(export, build_identity_index(export.messages), 'whole')
    result = session.run('whole', item_ids=['meme.hot', 'meme.stats'])
    assert not session.engine.errors
    hot = result['measures']['meme.hot']
    assert set(hot['main']['rows']) == set(texts)
    assert {row['word'] for row in candidates(result) if row['domain'] == 'meme'} == set(texts)
    assert all({entry['text'] for entry in row['x']['top']} == set(texts)
               for row in hot['personal']['rows'].values())
    assert session.expression_review_evidence(result)['热水来啦'][24] == ((0, 4, '热水来啦'),)


def test_short_expression_reaches_report_and_audit_as_one_item(tmp_path):
    texts = ['笑死了'] * 24 + ['笑死我了'] * 16
    messages = [msg(msg_id=str(i), seq=i + 1, ts=1793080800000 + i * 86400000,
                    sender=user(str(10001 + i % 4), '成员'), elements=[text_element(text)])
                for i, text in enumerate(texts)]
    export = load_export(str(write_export(tmp_path, messages)))
    identity = build_identity_index(export.messages)
    session = AnalysisSession(export, identity, 'short-expression-pipeline')
    result = session.run('short-expression-pipeline', item_ids=['meme.hot', 'meme.stats'])
    assert not session.engine.errors
    rows = [row for row in candidates(result) if row['domain'] == 'meme']
    assert [row['word'] for row in rows] == ['笑死']
    assert rows[0]['count'] == 40
    assert {row['text'] for row in rows[0]['variants']} == {'笑死', '笑死了', '笑死我', '笑死我了'}
    personal = result['measures']['meme.hot']['personal']['rows']
    assert sum(row['v'] for row in personal.values()) == 40
