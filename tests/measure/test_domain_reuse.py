"""Correction domains share baselines without sharing report-specific decisions."""
from collections import Counter
from copy import deepcopy
from dataclasses import replace

import pytest

from app.declare.sources import source_order
from app.ingest.identity import build_identity_index
from tests.fixture_messages import load_export
from app.measure.analysis import AnalysisSession
from tests._helpers import TS_2026_10_27_0600Z, msg, text_element, user, write_export


ITEMS = ['word.cloud', 'word.abbrev', 'meme.hot', 'meme.stats', 'meme.numeric', 'group.volume']
MEMES = ['meme.hot', 'meme.stats', 'meme.numeric']


@pytest.fixture
def export(tmp_path):
    rows = [msg(msg_id=str(index), seq=index, ts=TS_2026_10_27_0600Z + index * 60000,
                sender=user(str(10001 + index % 3), '成员' + str(index % 3)),
                elements=[text_element(('今天星际鲸落真好玩，大家一起开黑。',
                                        '星际鲸落又来了，114514', '这次一起测试消息。')[index % 3])])
            for index in range(36)]
    return load_export(str(write_export(tmp_path, rows)))


def session(export, settings=None, fingerprint='same-file'):
    return AnalysisSession(export, build_identity_index(export.messages), fingerprint, input_settings=settings)


def observe(session):
    calls = Counter()
    for name, build in list(session.preprocessing.graph.builders.items()):
        def counted(parents, values, name=name, build=build):
            calls[name] += 1
            return build(parents, values)
        session.preprocessing.graph.builders[name] = counted
    return calls


@pytest.mark.parametrize('settings', [
    {'excludedWords': ['星际']},
    {'joinedWords': ['星际鲸落']},
    {'splitWords': {'星际鲸落': ['星际', '鲸落']}},
    {'mergedWords': {'星际鲸落': '宇宙鲸落'}},
])
def test_word_changes_reuse_meme_results_without_building_meme_sources(export, settings):
    first = session(export).run('first', item_ids=ITEMS)
    before = deepcopy(first)
    changed_session = session(export, settings)
    calls = observe(changed_session)
    changed = changed_session.run('second', previous=first, item_ids=ITEMS)
    assert all(result['status'] == 'ok' for result in changed['results'].values()), changed_session.engine.errors
    for item in MEMES + ['group.volume']:
        assert changed['results'][item]['signature'] == first['results'][item]['signature']
        assert changed['measures'][item] == first['measures'][item]
    assert changed['results']['word.cloud']['signature'] != first['results']['word.cloud']['signature']
    assert not any(calls[name] for name in ('memes', 'short_memes', 'numerics', 'meme_facts', 'numeric_facts'))
    cold = session(export, settings).run('cold', item_ids=ITEMS)
    assert cold['measures'] == changed['measures']
    assert first == before


def test_meme_exclusions_reuse_word_results_without_running_word_mining(export):
    first = session(export).run('first', item_ids=ITEMS)
    changed_session = session(export, {'excludedMemes': ['星际鲸落']})
    calls = observe(changed_session)
    changed = changed_session.run('second', previous=first, item_ids=ITEMS)
    assert all(result['status'] == 'ok' for result in changed['results'].values()), changed_session.engine.errors
    for item in ('word.cloud', 'word.abbrev', 'group.volume'):
        assert changed['results'][item]['signature'] == first['results'][item]['signature']
    for item in MEMES:
        assert changed['results'][item]['signature'] != first['results'][item]['signature']
    assert calls['known_words'] == calls['word_freq'] == calls['word_pairs'] == 0
    assert 'word_freq' not in source_order(('short_memes',))
    assert changed['measures'] == session(export, {'excludedMemes': ['星际鲸落']}).run('cold', item_ids=ITEMS)['measures']


def test_baseline_is_shared_within_a_session_for_identical_parameters(export):
    current = session(export)
    calls = observe(current)
    result = current.run('shared', item_ids=ITEMS)
    assert all(row['status'] == 'ok' for row in result['results'].values()), current.engine.errors
    assert calls['clean_corpus'] == calls['baseline_segmenter'] == calls['baseline_tokens'] == 1


def test_word_segmentation_parameters_are_shared_and_keep_other_domain_signatures(export):
    first = session(export).run('first', item_ids=ITEMS)
    current = session(export)
    changed = current.run('second', previous=first, item_ids=ITEMS,
                          changes={'word.cloud': {'segment.max_token_length': 10}})
    assert all(row['status'] == 'ok' for row in changed['results'].values()), current.engine.errors
    for item in ('word.cloud', 'word.abbrev'):
        assert changed['params'][item]['segment.max_token_length'] == 10
        assert changed['results'][item]['signature'] != first['results'][item]['signature']
    for item in MEMES + ['group.volume']:
        assert changed['results'][item]['signature'] == first['results'][item]['signature']


def test_caches_are_session_local_and_do_not_skip_unrequested_previous_items(export):
    first_session = session(export)
    first = first_session.run('first', item_ids=['word.cloud'])
    second_session = session(export)
    calls = observe(second_session)
    second = second_session.run('second', previous=first, item_ids=['meme.stats'])
    assert second['results']['meme.stats']['status'] == 'ok', second_session.engine.errors
    assert second_session.preprocessing.graph.cache is not first_session.preprocessing.graph.cache
    assert calls['clean_corpus'] == calls['baseline_tokens'] == calls['memes'] == 1


@pytest.mark.parametrize('change', ['scope', 'export', 'group'])
def test_scope_export_and_group_changes_never_reuse_previous_results(export, change):
    first = session(export).run('first', item_ids=['word.cloud', 'meme.stats', 'group.volume'])
    settings, fingerprint = None, 'same-file'
    if change == 'scope':
        settings = {'endMs': TS_2026_10_27_0600Z + 10 * 60000}
    elif change == 'export':
        fingerprint = 'different-content'
    else:
        export = replace(export, chat_info=replace(export.chat_info, name='另一个群'))
    current = session(export, settings, fingerprint)
    changed = current.run('second', previous=first, item_ids=['word.cloud', 'meme.stats', 'group.volume'])
    assert all(row['status'] == 'ok' for row in changed['results'].values()), current.engine.errors
    assert all(changed['results'][key]['signature'] != first['results'][key]['signature'] for key in first['results'])


def test_unclassified_settings_fail_closed_into_common_scope(export):
    current = session(export)
    initial = current._calculation_input()
    current.preprocessing.input_settings['futureSelectionRule'] = 'changed'
    assert current._calculation_input() != initial


def test_original_quality_cache_survives_a_different_report_range(export, tmp_path):
    from app.api.analysis import _corpus_session
    from tests.fixture_messages import fixture_capture

    root = tmp_path / 'corpus'
    imported = fixture_capture(root, export.source_path, 'quality-scope-cache')
    reference = imported.meta.raw['dataset']
    items = ['group.volume', 'qa.missingField']
    initial = _corpus_session(root, reference, {})
    before = initial.run('whole', item_ids=items)
    narrowed = _corpus_session(root, reference, {'endMs': TS_2026_10_27_0600Z + 10 * 60000})
    calls = observe(narrowed)
    after = narrowed.run('narrow', item_ids=items)
    assert all(row['status'] == 'ok' for row in after['results'].values()), narrowed.engine.errors
    assert before['measures']['qa.missingField'] == after['measures']['qa.missingField']
    assert before['measures']['group.volume'] != after['measures']['group.volume']
    assert calls['report_quality'] == 0
    assert calls['report_facts'] == 1
