"""Review candidates represent vocabulary, not metadata and duplicate observations."""
from app.view.text_review import candidates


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
    rows = {row['word']: row for row in candidates(snapshot)}
    assert set(rows) == {'热词', '短梗', '子串候选', '猫咪', 'ABC', '(☆)'}
    assert rows['热词']['count'] == 12
    assert rows['热词']['wordFrequency'] == 12
    assert rows['热词']['deduplicatedWordFrequency'] == 7
    assert rows['热词']['classifications'] == ['通用短语']
    assert rows['热词']['counts']['word.cloud::dedup'] == 7
    assert rows['猫咪']['count'] == 6
    assert rows['猫咪']['wordFrequency'] is None
    assert len(rows['热词']['sources']) == len(set(rows['热词']['sources']))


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
    rows = {row['word']: row for row in candidates(snapshot)}
    assert [rows[word]['wordFrequency'] for word in ('笑', '死', '笑死')] == [18, 54, 98]
    assert rows['笑']['counts']['meme.hot::main'] == 116
    assert rows['死']['counts']['meme.hot::main'] == 152
    assert rows['笑']['count'] == 116  # discovery ordering only, never the final frequency
