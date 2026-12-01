"""ASCII case variants share frequency keys, never rewritten source tokens."""
from collections import Counter
from types import SimpleNamespace

from app.ingest.identity import build_identity_index
from tests.fixture_messages import load_export
from app.measure.analysis import AnalysisSession
from app.measure.datasets.language import LanguageDataset
from app.measure.metric_language import word_preferences, cooccurrence, topic_migration, cloud
from app.measure.toolkit.segment import Segmenter, SegmentOptions
from app.measure.toolkit.word_keys import word_key
from app.measure.toolkit.words import WordMiner, WordMiningOptions, finalize_word_frequency
from tests._helpers import msg, user, text_element, write_export


def test_ascii_key_preserves_other_scripts_and_mixed_token_characters():
    assert word_key('AI模型OpenAI2') == 'ai模型openai2'
    assert word_key('İßẞＡＩ模型') == 'İßẞＡＩ模型'


def test_word_miner_combines_counts_people_and_samples_then_chooses_observed_label():
    tokens = [('ai', 'OpenAI', 'AI模型'), ('AI', 'openai', 'ai模型'), ('ai', 'openai', 'Ai模型')]
    texts = [' '.join(row) for row in tokens]
    result = WordMiner(WordMiningOptions(enable_merge=False)).discover(texts, tokens, senders_per_text=['a', 'b', 'a'])
    assert result.word_freq == Counter(ai=3, openai=3, ai模型=3)
    assert result.word_contributors['ai'] == Counter(a=2, b=1)
    assert result.word_forms['ai'] == Counter(ai=2, AI=1)
    assert result.word_labels['ai'] == 'ai'
    assert result.word_labels['openai'] == 'openai'
    assert result.word_samples['ai'] == texts
    entries = {word_key(entry.word): entry for entry in finalize_word_frequency(result)}
    assert entries['ai'].word == 'ai' and entries['ai'].freq == 3
    assert entries['ai'].sample == texts[0]
    assert tokens[1][0] == 'AI' and texts[1].startswith('AI')


def test_equal_frequency_display_is_stable_under_input_order():
    options = WordMiningOptions(enable_merge=False)
    left = WordMiner(options).discover(['Ai', 'AI', 'ai'], [('Ai',), ('AI',), ('ai',)])
    right = WordMiner(options).discover(['ai', 'AI', 'Ai'], [('ai',), ('AI',), ('Ai',)])
    assert left.word_labels == right.word_labels == {'ai': 'AI'}


def test_discovery_diagnostics_count_original_forms_while_public_frequency_combines_cases(monkeypatch):
    def discover(miner, _texts, _known):
        miner._discovery_evidence = {word: {'freq': 3} for word in ('AI', 'ai', 'Ai')}
        return set(miner._discovery_evidence)

    monkeypatch.setattr(WordMiner, '_discover_new_words', discover)
    result = WordMiner(WordMiningOptions(enable_merge=False)).discover(
        ['ai', 'AI', 'ai'], [('ai',), ('AI',), ('ai',)])
    assert result.word_freq == Counter(ai=3)
    assert result.applied_terms == {'AI': 1, 'ai': 2}
    assert result.unapplied_discovered == {'Ai'}
    metric = cloud(SimpleNamespace(raw=result, dedup=None), settings=(), keep=10)['main']
    assert metric['entries'][0][:2] == ('ai', 3)
    assert {row['text']: row['appliedCount'] for row in metric['discoveryEvidence']} == {
        'AI': 1, 'ai': 2, 'Ai': 0}
    assert dict(metric['discoverySummary']) == {'discovered': 3, 'applied': 2, 'unapplied': 1}


def test_single_letter_gate_combines_case_counts_and_recalculates_independence_ratio():
    texts = ['A'] * 4 + ['aba', '喵']
    tokens = [('A',)] * 4 + [('a', 'b', 'a'), ('喵',)]
    result = WordMiner(WordMiningOptions(enable_merge=False)).discover(texts, tokens)
    assert result.single_char_stats['a'] == (6, 6.0, 1.0)
    assert result.single_char_stats['喵'] == (1, 1.5, 1.5)
    assert 'A' not in result.single_char_stats
    entries = finalize_word_frequency(result)
    assert [(entry.word, entry.freq) for entry in entries] == [('A', 6)]


def test_stop_and_excluded_membership_fold_ascii_without_lowercasing_cut_tokens():
    segmenter = Segmenter(SegmentOptions(use_stopwords=True), stopwords={'THE'}, excluded_words=['AI'])
    assert segmenter.excludes('ai') and segmenter.excludes('Ai')
    assert segmenter.cut('AI ai Ai OpenAI THE the') == ['OpenAI', 'THE', 'the']
    assert segmenter.cut_filtered('AI ai Ai OpenAI THE the') == ['OpenAI']
    assert segmenter.filter_stopwords(['The', 'THE', 'OpenAI']) == ['OpenAI']


def test_forced_case_insensitive_word_rules_preserve_actual_spelling_and_split_offsets():
    joined = Segmenter(SegmentOptions(use_stopwords=False), joined_words=['AI模型'])
    assert joined.cut('ai模型 AI模型 Ai模型') == ['ai模型', 'AI模型', 'Ai模型']
    split = Segmenter(SegmentOptions(use_stopwords=False), split_words={'AI模型': ['AI', '模型']})
    assert split.cut('ai模型 AI模型 Ai模型') == ['ai', '模型', 'AI', '模型', 'Ai', '模型']


def _language(tokens):
    messages = [SimpleNamespace(text=' '.join(words), sender='p', timestamp_ms=1_800_000_000_000 + index * 86_400_000)
                for index, words in enumerate(tokens)]
    segmenter = SimpleNamespace(excludes=lambda _word: False, excluded_words=(), preferred_words=())
    data = SimpleNamespace(tokens=tokens, texts=[message.text for message in messages], segmenter=segmenter)
    return LanguageDataset.build(messages, SimpleNamespace(key_of=lambda sender: sender), data)


def test_personal_daily_monthly_preferences_and_pair_rankings_use_same_key_and_label():
    data = _language([('AI', 'ai模型', '工具'), ('ai', 'AI模型', '工具'), ('AI', 'ai模型', '工具')])
    assert data.profiles['p']['ai'] == data.content_profiles['p']['ai'] == 3
    assert sum(data.daily['ai'].values()) == 3
    assert sum(data.personal_daily['p']['ai'].values()) == 3
    assert sum(month.get('ai', 0) for month in data.monthly.values()) == 3
    assert data.word_labels['ai'] == 'AI'
    assert data.word_labels['ai模型'] == 'ai模型'
    assert data.rows[0][3][0] == 'AI'
    preferences = word_preferences(data, frequencies=(('ai', 3), ('ai模型', 3), ('工具', 3)))
    assert next(row for row in preferences['p'] if row['word'] == 'AI')['count'] == 3
    pairs = cooccurrence(data, frequencies=(('AI', 2), ('ai', 1), ('AI模型', 1), ('ai模型', 2), ('工具', 3)), top=3)
    assert pairs[2]['AI'] == 3 and ('AI', 'ai模型') in pairs[1]
    assert 'ai' not in pairs[0]


def _session(tmp_path, settings=None):
    texts = ['ai 工具', 'AI 工具', 'ai 工具', 'ai 工具', 'AI模型 ai模型 Ai模型']
    messages = [msg(msg_id=str(index), seq=index + 1, ts=1_793_080_800_000 + index * 86_400_000,
                    sender=user(str(10001 + index % 2), '成员'), elements=[text_element(text)])
                for index, text in enumerate(texts)]
    export = load_export(str(write_export(tmp_path, messages)))
    return AnalysisSession(export, build_identity_index(export.messages), 'case-key-fixture', input_settings=settings)


def test_explicit_merge_target_names_the_shared_key_and_does_not_rewrite_original_export(tmp_path):
    session = _session(tmp_path, {'mergedWords': {'ai': 'AI'}})
    snapshot = session.run('case-key', item_ids=['word.cloud', 'word.abbrev'],
                           changes={'word.cloud': {'analyze.use_stopwords': False, 'words.enable_merge': False}})
    assert not session.engine.errors
    cloud = snapshot['measures']['word.cloud']['main']['rows']
    # The three mixed-script words use default segmentation: AI + 模型.
    assert cloud['AI']['v'] == 7
    assert 'ai' not in cloud
    assert session.export.messages[0].text == 'ai 工具'
    assert session.preprocessing.lexical_text('Ai ai AI') == 'AI AI AI'


def test_excluding_one_case_removes_all_case_variants_after_recount(tmp_path):
    session = _session(tmp_path, {'excludedWords': ['Ai'], 'joinedWords': ['AI模型']})
    snapshot = session.run('case-key', item_ids=['word.cloud'],
                           changes={'word.cloud': {'analyze.use_stopwords': False, 'words.enable_merge': False}})
    assert not session.engine.errors
    cloud = snapshot['measures']['word.cloud']['main']['rows']
    assert all(word_key(word) != 'ai' for word in cloud)
    assert sum(row['v'] for word, row in cloud.items() if word_key(word) == 'ai模型') == 3


def test_monthly_display_spelling_does_not_change_when_case_usage_switches():
    data = SimpleNamespace(monthly={'2026-01': {'ai': 2}, '2026-02': {'ai': 3}},
                           personal_monthly={'p': {'2026-01': {'ai': 2}, '2026-02': {'ai': 3}}},
                           word_labels={'ai': 'AI'})
    migration = topic_migration(data, top=5, personal_top=5)
    assert migration[0][1][0]['beforeWords'] == migration[0][1][0]['afterWords'] == ('AI',)
    assert migration[0][1][0]['jaccard'] == 1
