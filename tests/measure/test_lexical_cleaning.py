"""Linguistic corrections never mutate source records or unrelated message facts."""
from app.ingest.identity import build_identity_index
from app.ingest.qce import load_export
from app.measure.analysis import AnalysisSession
from app.declare.input_settings import input_settings
from tests._helpers import msg, user, text_element, write_export


def session(tmp_path, texts, settings=None):
    messages = [msg(msg_id=str(i), seq=i+1, ts=1793080800000+i*3600000,
                    sender=user(str(10001+i%3), '成员'), elements=[text_element(text)])
                for i, text in enumerate(texts)]
    export = load_export(str(write_export(tmp_path, messages)))
    return AnalysisSession(export, build_identity_index(export.messages), 'lexical', input_settings=settings)


def test_url_cleaning_precedes_raw_word_discovery_and_abbreviations(tmp_path):
    texts = ['苹果 香蕉 https://bilibili.com/video/BV123?source=share AAA' for _ in range(12)]
    analysis = session(tmp_path, texts)
    before = [m.text for m in analysis.export.messages]
    result = analysis.run('clean', item_ids=['word.cloud', 'word.abbrev', 'word.habit'])
    assert not analysis.engine.errors
    serialized = str([list(output['rows']) for outputs in result['measures'].values() for output in outputs.values()]).lower()
    assert 'bilibili' not in serialized and 'source' not in serialized and 'bv123' not in serialized
    assert [m.text for m in analysis.export.messages] == before


def test_merges_keep_english_boundaries_and_private_dictionary(tmp_path):
    analysis = session(tmp_path, ['cat scatter cat2 猫猫 猫咪'], {'mergedWords': {'cat': '喵星人', '猫猫': '喵星人', '猫咪': '喵星人'}})
    prep = analysis.preprocessing
    assert prep.lexical_text('cat scatter cat2 猫猫 猫咪') == '喵星人 scatter cat2 喵星人 喵星人'
    original = prep.messages({}, {}).kept[0]
    clone = prep.lexical_messages([original])[0]
    assert clone is not original and original.text == 'cat scatter cat2 猫猫 猫咪'
    segmenter = prep.segmenter({}, {})
    assert segmenter.cut(prep.lexical_text(original.text)).count('喵星人') == 3


def test_merged_words_change_word_counts_without_changing_meme_inputs(tmp_path):
    texts = ['猫猫 猫咪 666' for _ in range(18)]
    analysis = session(tmp_path, texts, {'mergedWords': {'猫猫': '喵星人', '猫咪': '喵星人'}, 'excludedWords': ['666']})
    result = analysis.run('merged', item_ids=['word.cloud', 'word.habit', 'meme.numeric', 'meme.shortStats', 'meme.hot'])
    assert not analysis.engine.errors
    word_outputs = {key: value for key, value in result['measures'].items() if key.startswith('word.')}
    assert '猫猫' not in str(word_outputs) and '猫咪' not in str(word_outputs)
    numeric = result['measures']['meme.numeric']['main']['rows']['666']
    assert numeric['v'] == 18
    assert numeric['x']['samples'] == [texts[0]]
    assert '喵星人' not in str({key: value for key, value in result['measures'].items() if key.startswith('meme.')})
    words = result['measures']['word.cloud']['main']['rows']
    assert words['喵星人']['v'] == 36
    assert result['group']['totalMessages'] == 18
    assert analysis.export.messages[0].text == texts[0]



def test_abbreviations_and_kaomoji_obey_review_exclusions(tmp_path):
    analysis = session(tmp_path, ['ABC (☆)' for _ in range(4)], {'excludedWords': ['ABC', '(☆)']})
    result = analysis.run('excluded-symbols', item_ids=['word.abbrev', 'word.kaomoji'])
    assert not analysis.engine.errors
    assert not result['measures']['word.abbrev']['main']['rows']
    assert not result['measures']['word.kaomoji']['main']['rows']


def test_joined_and_split_rules_control_tokens_and_mining_without_mutating_messages(tmp_path):
    phrase = '星际鲸落'
    texts = [f'蓝色{phrase}很有趣，星际鲸落值得记录' for _ in range(36)]
    analysis = session(tmp_path, texts, {
        'joinedWords': ['蓝色星际鲸落'],
        'splitWords': {'星际鲸落': ['星际', '鲸落']},
    })
    prep = analysis.preprocessing
    segmenter = prep.segmenter({}, {})
    assert segmenter.cut('星际鲸落') == ['星际', '鲸落']
    assert segmenter.cut('蓝色星际鲸落') == ['蓝色星际鲸落']
    assert segmenter.cut('星际鲸落之后，蓝色星际鲸落') == ['星际', '鲸落', '之后', '，', '蓝色星际鲸落']

    result = analysis.run('forced-words', item_ids=['word.cloud', 'word.pairs', 'meme.hot', 'meme.shortStats'])
    assert not analysis.engine.errors
    cloud = result['measures']['word.cloud']['main']['rows']
    assert '蓝色星际鲸落' in cloud
    assert '星际鲸落' not in cloud
    pairs = result['measures']['word.pairs']['main']['rows']
    assert all(row['x']['ab'] != '星际鲸落' for row in pairs.values())
    assert all(message.text == text for message, text in zip(analysis.export.messages, texts))


def test_force_rules_use_longest_match_ascii_boundaries_and_are_report_local(tmp_path):
    left = session(tmp_path, ['cat catfish cat2 cat'] * 6, {
        'joinedWords': ['cat', 'catfish'],
    }).preprocessing.segmenter({}, {})
    assert [match.group() for match in left._force_pattern.finditer('cat catfish cat2 scatter')] == ['cat', 'catfish']
    assert left.cut('cat catfish') == ['cat', 'catfish']
    fresh = session(tmp_path, ['cat catfish'] * 2).preprocessing.segmenter({}, {})
    assert fresh._force_pattern is None


def test_force_split_preserves_part_counts_against_other_auto_merges(tmp_path, monkeypatch):
    source = '星际鲸落'
    texts = [source + '很漂亮' for _ in range(40)] + ['鲸落很漂亮' for _ in range(20)]
    analysis = session(tmp_path, texts, {
        'splitWords': {source: ['星际', '鲸落']},
    })
    from app.measure.toolkit.words import WordMiner
    monkeypatch.setattr(WordMiner, '_discover_new_words', lambda self, texts, freq_dict: {'鲸落很漂亮'})
    monkeypatch.setattr(WordMiner, '_merge_word_pairs', lambda self, tokens: {})
    result = analysis.run('split-no-remerge', item_ids=['word.cloud', 'word.pairs'])
    assert not analysis.engine.errors
    words = result['measures']['word.cloud']['main']['rows']
    assert source not in words
    assert words['星际']['v'] == 40
    assert words['鲸落']['v'] == 40
    assert words['鲸落很漂亮']['v'] == 20
    assert all(row['x']['ab'] != source for row in result['measures']['word.pairs']['main']['rows'].values())


def test_force_join_token_cannot_be_swallowed_by_a_longer_auto_merge(tmp_path):
    joined = '蓝色鲸落'
    texts = [f'今天{joined}值得纪念' for _ in range(40)]
    analysis = session(tmp_path, texts, {'joinedWords': [joined]})
    result = analysis.run('joined-word-boundary', item_ids=['word.cloud'])
    assert not analysis.engine.errors
    words = result['measures']['word.cloud']['main']['rows']
    assert words[joined]['v'] == 40
    assert not any(word != joined and joined in word for word in words)


def test_reanalysis_input_signature_changes_when_force_word_rules_change(tmp_path):
    analysis = session(tmp_path, ['这是星际鲸落'] * 12)
    first = analysis.run('force-before', item_ids=['word.cloud'])
    second = analysis.run('force-after', previous=first, item_ids=['word.cloud'])
    # Empty rules normalize away, so changing from none to a force-join is a
    # meaningful input change and must never reuse the previous result.
    joined = session(tmp_path, ['这是星际鲸落'] * 12, {'joinedWords': ['星际鲸落']})
    updated = joined.run('force-after', previous=first, item_ids=['word.cloud'])
    assert second['results']['word.cloud']['signature'] != updated['results']['word.cloud']['signature']


def test_force_word_settings_reject_invalid_splits_and_conflicts():
    import pytest
    invalid = [
        {'joinedWords': ['星际鲸落'], 'splitWords': {'星际鲸落': ['星际', '鲸落']}},
        {'splitWords': {'星际鲸落': ['星际鲸']}},
        {'splitWords': {'星际鲸落': ['星际', ''] }},
        {'joinedWords': ['词'], 'mergedWords': {'词': '新词'}},
    ]
    for settings in invalid:
        with pytest.raises(ValueError):
            input_settings(settings)
    normalized = input_settings({'joinedWords': [' 星河鲸落 ', '星河鲸落'],
                                 'splitWords': {'海底鲸歌': ['海底', '鲸歌']}})
    assert normalized['joinedWords'] == ['星河鲸落']
    assert normalized['splitWords'] == {'海底鲸歌': ['海底', '鲸歌']}
