from types import SimpleNamespace

from app.measure.metric_culture import candidate_use
from app.measure.analysis import AnalysisSession
from tests.fixture_messages import load_export
from app.ingest.identity import build_identity_index
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.privacy import PrivacyPolicy
from app.declare.privacy import schemas_for_analysis
from app.view.reader import reader
from tools.theme_catalog import catalog
from tests._helpers import msg, user, text_element, write_export


def test_personal_meme_candidates_keep_multiple_counts_and_same_winner():
    candidates = [{'text': text, 'verdict': '梗'} for text in ['哈哈', '好耶', '收到']]
    dataset = SimpleNamespace(candidates=candidates, mode='meme', suppressed=[], stats={}, verdicts={},
        rows=[('a', 1, 1, '哈哈哈哈 好耶', 0), ('a', 2, 1, '哈哈 收到', 0), ('a', 3, 1, '好耶', 0)])
    result = candidate_use(dataset)
    top = result['personal_top']['a']
    assert len(top) == 3
    assert [(r['text'], r['count']) for r in top] == [('哈哈', 2), ('好耶', 2), ('收到', 1)]
    assert result['best']['a'] == (top[0]['text'], top[0]['count'])


def test_longest_body_is_bounded_with_explicit_truncation_and_precise_time_privacy(tmp_path):
    body = '<script>literal</script>\n' + '内容' * 7000
    export = load_export(str(write_export(tmp_path, [msg(msg_id='x', seq=1, ts=1767225600000,
        sender=user('10001', '甲'), elements=[text_element(body)])])))
    snapshot = AnalysisSession(export, build_identity_index(export.messages), 'personal-evidence').run('evidence', item_ids=['rec.longest'])
    assert snapshot['results']['rec.longest']['status'] == 'ok'
    cell = snapshot['measures']['rec.longest']['personal']['rows']['10001']
    assert cell['x']['text'] == body[:12000] and cell['x']['truncated']
    assert cell['x']['chars'] == cell['v']
    public = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode('public'), schemas_for_analysis(snapshot))
    row = next(iter(reader(public)['outputs']['rec.longest::personal']['rows'].values()))
    assert 'text' not in row
    assert 'literal' not in str(row)
    assert '10001' not in public['measures']['rec.longest']['personal']['rows']


def test_catalog_exposes_reading_extensions_without_private_code_knowledge():
    items = {row['id']: row for row in catalog()['items']}
    assert 'partners' in items['rel.closest']['outputs']['personal']['reader']['rowExtensions']
    assert items['meme.repeat']['outputs']['personal']['reader']['rowExtensions']['examples']['maxItems'] == 8
    assert 'context' in items['play.mbti']['outputs']['main']['reader']
    assert 'top' in dict(items['meme.hot']['outputs']['personal']['fields']['extra']['fields'])
