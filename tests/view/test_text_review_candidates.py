"""Review candidates represent vocabulary, not metadata and duplicate observations."""
from app.view.text_review import REVIEW_WORKFLOW, candidates, review_token
from app.declare.analysis import fingerprint


def measure(rows=None, facts=None, subject='group'):
    return {'rows': rows or {}, 'facts': facts or {}, 'subject': subject}


def test_review_uses_actual_pools_and_pair_text_with_independent_counts():
    snapshot = {'measures': {
        'word.cloud': {'main': measure({'热词': {'v': 12}}), 'dedup': measure({'热词': {'v': 7}})},
        'meme.hot': {'main': measure({'热词': {'v': 8, 'x': {'text': '热词', 'verdict': '通用短语'}}}),
                     'personal': measure({'10001': {'v': 5}}, subject='person')},
        'meme.stats': {'main': measure({'documents': {'v': 500}}, {
            'allCandidates': [{'text': '热词', 'count': 8}, {'text': '短梗', 'count': 9}],
            'suppressedCandidates': [{'text': '子串候选', 'count': 3}]})},
        'word.pairs': {'main': measure({'opaque-sha256-id': {'v': 6, 'x': {'a': '猫', 'b': '咪', 'ab': '猫咪'}}})},
        'word.abbrev': {'main': measure({'ABC': {'v': 4}})},
        'word.kaomoji': {'main': measure({'(☆)': {'v': 2}})},
        'meme.shortStats': {'main': measure({'vocabulary': {'v': 1000}})},
    }}
    rows = {(row['domain'], row['word']): row for row in candidates(snapshot)}
    assert set(rows) == {('word', '热词'), ('meme', '热词'), ('meme', '短梗'), ('meme', '子串候选'),
                         ('word', '猫咪'), ('word', 'ABC'), ('word', '(☆)')}
    word, meme = rows['word', '热词'], rows['meme', '热词']
    assert word['count'] == 12 and meme['count'] == 8
    assert word['wordFrequency'] == 12
    assert word['deduplicatedWordFrequency'] == 7
    assert word['classifications'] == [] and meme['classifications'] == ['通用短语']
    assert word['counts']['word.cloud::dedup'] == 7
    assert set(word['counts']) == {'word.cloud::main', 'word.cloud::dedup'}
    assert all(source.startswith('meme.') for source in meme['counts'])
    assert rows['word', '猫咪']['count'] == 6
    assert rows['word', '猫咪']['wordFrequency'] is None
    assert len(word['sources']) == len(set(word['sources']))


def test_review_ignores_invalid_or_empty_words_and_non_counts():
    snapshot = {'measures': {'word.cloud': {'main': measure({
        '.': {'v': 1}, '': {'v': 1}, 'x': {'v': 'invalid'}, 'zero': {'v': 0},
        'ok': {'v': 2}, 'a'*121: {'v': 1}, 'negative': {'v': -1},
    })}}}
    assert [row['word'] for row in candidates(snapshot)] == ['ok']


def test_final_word_frequency_does_not_take_maximum_or_subtract_meme_hits():
    snapshot = {'measures': {
        'word.cloud': {'main': measure({'笑': {'v': 18}, '死': {'v': 54}, '笑死': {'v': 98}})},
        'meme.hot': {'main': measure({'笑': {'v': 116}, '死': {'v': 152}, '笑死': {'v': 98}})},
    }}
    rows = {(row['domain'], row['word']): row for row in candidates(snapshot)}
    assert [rows['word', word]['wordFrequency'] for word in ('笑', '死', '笑死')] == [18, 54, 98]
    assert rows['meme', '笑']['counts']['meme.hot::main'] == 116
    assert rows['meme', '死']['counts']['meme.hot::main'] == 152
    assert rows['word', '笑']['count'] == 18
    assert rows['meme', '笑']['wordFrequency'] is None


def test_meme_pool_classification_stays_in_meme_domain():
    snapshot = {'measures': {
        'word.cloud': {'main': measure({'同名': {'v': 2}})},
        'meme.stats': {'main': measure(facts={'allCandidates': [
            {'text': '同名', 'count': 8, 'verdict': '模板'}]})},
    }}
    rows = {(row['domain'], row['word']): row for row in candidates(snapshot)}
    assert rows['meme', '同名']['classifications'] == ['模板']
    assert rows['word', '同名']['classifications'] == []
    assert all(entry['source'].startswith('meme.') for entry in rows['meme', '同名']['evidence'])


def test_review_token_invalidates_confirmation_from_combined_workflow():
    snapshot = dict(analysisId='report', results={}, measures={}, group={}, provenance={'inputSettings': {}})
    old = fingerprint({'workflow': 'context-and-segmentation-review', 'analysis': 'report',
                       'results': {}, 'measures': {}, 'group': {}, 'settings': {}})
    assert review_token(snapshot) != old
    assert REVIEW_WORKFLOW == 'separate-word-and-meme-review-v2'
