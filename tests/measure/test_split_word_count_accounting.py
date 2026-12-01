"""A forced split allocates each occurrence to its component tokens once."""
from app.ingest.identity import build_identity_index
from tests.fixture_messages import load_export
from app.measure.analysis import AnalysisSession
from tests._helpers import msg, user, text_element, write_export


def make_session(tmp_path, joined_words=(), split_words=None):
    texts = ['笑死'] * 98 + ['笑'] * 18 + ['死'] * 54
    messages = [msg(msg_id=str(i), seq=i + 1, ts=1793080800000 + i * 1000,
                    sender=user(str(10001 + i % 3), '成员'), elements=[text_element(text)])
                for i, text in enumerate(texts)]
    export = load_export(str(write_export(tmp_path, messages)))
    settings = {'joinedWords': list(joined_words), 'splitWords': split_words or {}}
    analysis = AnalysisSession(export, build_identity_index(export.messages), 'split-count', input_settings=settings)
    result = analysis.run('split-count', item_ids=['word.cloud'])
    assert not analysis.engine.errors
    preprocessing = analysis.preprocessing
    message_bundle = preprocessing.messages({}, {})
    segmenter = preprocessing.segmenter({}, {})
    tokens = preprocessing.tokens({'messages': message_bundle, 'known_words': segmenter}, {})
    mining = preprocessing.words({'tokens': tokens}, result['params']['word.cloud']).raw
    cloud = result['measures']['word.cloud']['main']['rows']
    return tokens, mining.word_freq, cloud


def test_forced_split_allocates_compound_counts_to_both_parts(tmp_path):
    tokens, frequencies, cloud = make_session(tmp_path, split_words={'笑死': ['笑', '死']})
    compound_tokens = [token for text, row in zip(tokens.texts, tokens.tokens) if text == '笑死' for token in row]
    assert compound_tokens == ['笑', '死'] * 98
    assert frequencies['笑'] == 116
    assert frequencies['死'] == 152
    assert '笑死' not in frequencies
    assert cloud['笑']['v'] == 116
    assert cloud['死']['v'] == 152
    # Each of the 98 compound occurrences contributes one token to each part;
    # they must be removed from both sides to recover the 18/54 standalone counts.
    assert frequencies['笑'] - 98 == 18
    assert frequencies['死'] - 98 == 54


def test_forced_join_keeps_only_standalone_part_counts_and_compound(tmp_path):
    _tokens, frequencies, cloud = make_session(tmp_path, joined_words=['笑死'])
    assert frequencies['笑'] == 18
    assert frequencies['死'] == 54
    assert frequencies['笑死'] == 98
    assert cloud['笑']['v'] == 18
    assert cloud['死']['v'] == 54
    assert cloud['笑死']['v'] == 98
