"""Linguistic corrections never mutate source records or unrelated message facts."""
from app.ingest.identity import build_identity_index
from app.ingest.qce import load_export
from app.measure.analysis import AnalysisSession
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


def test_merged_word_and_culture_use_counts_stay_aligned(tmp_path):
    texts = ['猫猫 猫咪 666' for _ in range(18)]
    analysis = session(tmp_path, texts, {'mergedWords': {'猫猫': '喵星人', '猫咪': '喵星人'}, 'excludedWords': ['666']})
    result = analysis.run('merged', item_ids=['word.cloud', 'word.habit', 'meme.numeric', 'meme.shortStats', 'meme.hot'])
    assert not analysis.engine.errors
    assert '猫猫' not in str(result['measures']) and '猫咪' not in str(result['measures'])
    assert '666' not in result['measures']['meme.numeric']['main']['rows']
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
