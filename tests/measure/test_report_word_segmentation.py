import pytest

from app.api.analysis import _corpus_session
from tests.fixture_messages import fixture_capture
from app.ingest.identity import build_identity_index
from tests.fixture_messages import load_export
from app.measure.analysis import AnalysisSession
from app.view.text_review import candidates
from tests._helpers import TS_2026_10_27_0600Z, msg, text_element, user, write_export


@pytest.mark.parametrize('storage', ['memory', 'corpus'])
def test_report_word_counts_follow_audited_segmentation(tmp_path, storage):
    term = '终末地'
    rows = []
    contexts = [('预约', '吧'), ('喜欢', '的人'), ('下载', '了'), ('今天', '开了')]
    for i in range(16):
        left, right = contexts[i % len(contexts)]
        rows.append(msg(msg_id=str(i + 1), seq=i + 1,
                        ts=TS_2026_10_27_0600Z + (0 if i < 12 else 3 * 86400000) + i * 1000,
                        sender=user('10001', '测试成员'), elements=[text_element(left + term + right)]))
    path = write_export(tmp_path, rows)
    if storage == 'corpus':
        export = fixture_capture(tmp_path / 'napcat', path, 'final-report-words')
        open_session = lambda settings: _corpus_session(tmp_path / 'napcat', export.meta.raw['dataset'], settings)
    else:
        export = load_export(str(path))
        identity = build_identity_index(export.messages)
        open_session = lambda settings: AnalysisSession(export, identity, 'final-report-words', input_settings=settings)

    items = ('word.cloud', 'word.habit', 'topic.surge')
    frequent = {'words.new_word_min_freq': 3, 'words.pmi_threshold': 0, 'words.entropy_threshold': .1}

    def run(session, name, **kwargs):
        snapshot = session.run(name, item_ids=items, **kwargs)
        assert not session.engine.errors, session.engine.errors
        person = snapshot['measures']['word.habit']['main']['rows']['10001']['x']['preferences']
        return snapshot, {row['word']: row['count'] for row in person}

    session = open_session({})
    original, words = run(session, 'shared', changes={'word.cloud': frequent})
    assert all(original['params'][item]['words.new_word_min_freq'] == 3 for item in items)
    assert words[term] == 16
    assert '终末' not in words
    assert original['measures']['word.cloud']['main']['rows'][term]['v'] == 16
    audited = next(row for row in candidates(original) if row['word'] == term and row['domain'] == 'word')
    assert audited['wordFrequency'] == words[term]
    surge = original['measures']['topic.surge']['personal']['rows']['10001']['x']
    assert surge['word'] == term

    split, words = run(open_session({'splitWords': {term: ['终末', '地']}}), 'split', previous=original)
    assert words['终末'] == 16
    assert term not in words
    assert split['measures']['word.cloud']['main']['rows']['终末']['v'] == 16
    assert term not in split['measures']['word.cloud']['main']['rows']

    restored, words = run(open_session({'joinedWords': [term]}), 'joined', previous=split,
                          changes={'word.habit': {'words.new_word_min_freq': 200}})
    assert all(restored['params'][item]['words.new_word_min_freq'] == 200 for item in items)
    assert words[term] == 16
    assert restored['measures']['word.cloud']['main']['rows'][term]['v'] == 16

    ignored = open_session({'excludedWords': [term], 'joinedWords': [term]}).run(
        'excluded', item_ids=items, previous=restored)
    assert all(row['status'] == 'ok' for row in ignored['results'].values())
    assert term not in ignored['measures']['word.cloud']['main']['rows']
    preferences = ignored['measures']['word.habit']['main']['rows']['10001'].get('x', {}).get('preferences', ())
    assert all(row['word'] != term for row in preferences)
