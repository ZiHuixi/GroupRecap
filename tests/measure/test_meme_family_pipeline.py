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
