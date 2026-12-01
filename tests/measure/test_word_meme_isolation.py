"""Word edits and meme curation operate on independent linguistic branches."""
import pytest

from app.declare.registry import ITEMS_BY_ID
from app.declare.params import effective_values
from app.declare.sources import effective_keys
from app.ingest.identity import build_identity_index
from tests.fixture_messages import load_export
from app.measure.analysis import AnalysisSession
from app.measure.toolkit.words import WordMiner
from app.measure.toolkit.shortmeme import ShortMemeOptions, mine_short_memes
from tests._helpers import msg, text_element, user, write_export


MEME_ITEMS = ('meme.hot', 'meme.stats', 'meme.numeric', 'meme.shortStats', 'meme.numericStats')
WORD_ITEMS = ('word.cloud', 'word.habit', 'word.abbrev', 'word.kaomoji', 'word.pairs')


@pytest.fixture
def corpus(tmp_path):
    texts = (['今天的快乐由猫猫提供'] * 36 + ['星际鲸落'] * 24
             + ['666'] * 18 + ['猫咪也来聊天'] * 12)
    messages = [msg(msg_id=str(i), seq=i + 1, ts=1793080800000 + i * 3600000,
                    sender=user(str(10001 + i % 3), '成员'), elements=[text_element(text)])
                for i, text in enumerate(texts)]
    export = load_export(str(write_export(tmp_path, messages)))
    return export, build_identity_index(export.messages)


def analyze(corpus, settings=None, items=(*MEME_ITEMS, *WORD_ITEMS)):
    export, identity = corpus
    session = AnalysisSession(export, identity, 'isolated-words-and-memes', input_settings=settings)
    result = session.run('isolation-report', item_ids=items)
    assert not session.engine.errors, session.engine.errors
    return session, result


@pytest.mark.parametrize('word_rule', [
    {'joinedWords': ['今天的快乐']},
    {'splitWords': {'星际鲸落': ['星际', '鲸落']}},
    {'mergedWords': {'猫猫': '喵星人'}},
    {'excludedWords': ['今天的快乐由猫猫提供', '星际鲸落', '666']},
])
def test_word_rules_leave_all_group_and_personal_meme_facts_unchanged(corpus, word_rule):
    export, _ = corpus
    source_texts = [message.text for message in export.messages]
    _, baseline = analyze(corpus)
    _, corrected = analyze(corpus, word_rule)
    # Compare every output, including personal attribution and suppressed/full
    # candidate pools, rather than merely the visible group shortlist.
    assert baseline['measures']['meme.stats']['main']['facts']['allCandidates']
    assert baseline['measures']['meme.numeric']['main']['rows']['666']['v'] == 18
    for item_id in MEME_ITEMS:
        assert corrected['measures'][item_id] == baseline['measures'][item_id], item_id
    assert [message.text for message in export.messages] == source_texts


def test_meme_exclusions_remove_meme_and_numeric_candidates_without_changing_words(corpus):
    _, baseline = analyze(corpus)
    pool = baseline['measures']['meme.stats']['main']['facts']['allCandidates']
    chosen = next(row['text'] for row in pool if row['text'] != '666')
    _, curated = analyze(corpus, {'excludedMemes': [chosen, '666']})
    assert '666' not in curated['measures']['meme.numeric']['main']['rows']
    stats = curated['measures']['meme.stats']['main']['facts']
    assert all(row['text'] != chosen for row in stats['allCandidates'])
    assert all(row['text'] != chosen for row in stats['suppressedCandidates'])
    assert chosen not in curated['measures']['meme.hot']['main']['rows']
    for item_id in WORD_ITEMS:
        assert curated['measures'][item_id] == baseline['measures'][item_id], item_id


def test_meme_only_analysis_never_invokes_word_mining(corpus, monkeypatch):
    def unexpected_word_mining(*args, **kwargs):
        pytest.fail('A meme-only run must not discover or merge word vocabulary')
    monkeypatch.setattr(WordMiner, 'discover', unexpected_word_mining)
    _, result = analyze(corpus, items=MEME_ITEMS)
    assert result['measures']['meme.hot']['main']['rows']
    assert result['measures']['meme.numeric']['main']['rows']['666']['v'] == 18


@pytest.mark.parametrize('item_id', MEME_ITEMS)
def test_meme_parameter_closure_excludes_word_mining_and_repeat_collapse(item_id):
    keys = effective_keys(ITEMS_BY_ID[item_id])
    assert not any(key.startswith(('words.', 'collapse.')) for key in keys)
    assert not {'analyze.top_words', 'analyze.collapse_repeats'}.intersection(keys)


def branch_sources(corpus, settings=None):
    export, identity = corpus
    session = AnalysisSession(export, identity, 'shared-clean-corpus', input_settings=settings)
    values = effective_values(effective_keys(ITEMS_BY_ID['word.cloud']))
    sources, _ = session.preprocessing.graph.resolve(
        ('baseline_tokens', 'tokens'), values, 'shared-clean-corpus')
    return sources


def test_default_word_and_meme_branches_reuse_the_same_baseline_tokens(corpus):
    sources = branch_sources(corpus)
    assert sources['known_words'] is sources['baseline_segmenter']
    assert sources['tokens'] is sources['baseline_tokens']
    assert sources['tokens'].texts is sources['baseline_tokens'].texts


@pytest.mark.parametrize('word_rule', [
    {'joinedWords': ['星际鲸落']},
    {'splitWords': {'星际鲸落': ['星际', '鲸落']}},
    {'mergedWords': {'猫猫': '喵星人'}},
    {'excludedWords': ['星际鲸落']},
])
def test_manual_word_rules_create_an_independent_branch(corpus, word_rule):
    original = branch_sources(corpus)
    corrected = branch_sources(corpus, word_rule)
    assert corrected['tokens'] is not corrected['baseline_tokens']
    assert corrected['known_words'] is not corrected['baseline_segmenter']
    assert corrected['baseline_tokens'].texts == original['baseline_tokens'].texts
    assert corrected['baseline_tokens'].tokens == original['baseline_tokens'].tokens
    assert all('喵星人' not in text for text in corrected['baseline_tokens'].texts)


def test_meme_exclusions_still_allow_shared_default_word_tokenization(corpus):
    sources = branch_sources(corpus, {'excludedMemes': ['星际鲸落', '666']})
    assert sources['tokens'] is sources['baseline_tokens']
    assert sources['known_words'] is sources['baseline_segmenter']


def boundary_corpus(tmp_path, texts):
    messages = [msg(msg_id=str(i), seq=i + 1, ts=1793080800000 + i * 1000,
                    sender=user(str(10001 + i % 3), '成员'), elements=[text_element(text)])
                for i, text in enumerate(texts)]
    export = load_export(str(write_export(tmp_path, messages)))
    return export, build_identity_index(export.messages)


def test_baseline_raw_tokens_keep_function_words_punctuation_and_whitespace_barriers(tmp_path):
    sources = branch_sources(boundary_corpus(tmp_path, ['苹果和香蕉，苹果 香蕉']))
    baseline = sources['baseline_tokens']
    assert baseline.raw_tokens[0] == ('苹果', '和', '香蕉', '，', '苹果', '', '香蕉')
    assert '和' not in baseline.tokens[0]  # word tokenization still removes stopwords
    assert sources['tokens'] is baseline


@pytest.mark.parametrize('text,forbidden', [
    ('苹果，香蕉', '苹果香蕉'),
    ('苹果 香蕉', '苹果香蕉'),
    ('苹果和香蕉', '苹果香蕉'),
])
def test_short_memes_do_not_invent_spans_across_removed_content(tmp_path, text, forbidden):
    baseline = branch_sources(boundary_corpus(tmp_path, [text] * 3))['baseline_tokens']
    result = mine_short_memes(baseline.texts, baseline.raw_tokens, baseline.keys, baseline.links,
                             options=ShortMemeOptions(min_freq=1, min_occ=1, min_senders=1,
                                                      min_frame_share=0, max_span_tokens=3, top_n=0))
    words = {item.text for item in result.items}
    assert forbidden not in words
    if text == '苹果和香蕉':
        assert '苹果和香蕉' in words
    else:
        assert '苹果' in words and '香蕉' in words


def test_short_memes_keep_real_contiguous_multi_token_phrases(tmp_path):
    baseline = branch_sources(boundary_corpus(tmp_path, ['苹果香蕉'] * 3))['baseline_tokens']
    result = mine_short_memes(baseline.texts, baseline.raw_tokens, baseline.keys, baseline.links,
                             options=ShortMemeOptions(min_freq=1, min_occ=1, min_senders=1,
                                                      min_frame_share=0, max_span_tokens=3, top_n=0))
    counts = {item.text: item.occ for item in result.items}
    assert counts['苹果香蕉'] == 3
