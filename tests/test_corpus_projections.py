"""Projected reads equal complete frozen messages without full decoding."""
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, fields, is_dataclass
from types import SimpleNamespace

import pytest

from app.corpus import Corpus
from app.corpus.snapshot import MessageSequence
from app.corpus.store import corpus_id, corpus_path
from app.measure.artifacts import CURRENT_BUILD, ArtifactStore, close_readers
from app.measure.context import InsightContext
from app.measure.datasets.temporal import TemporalDataset
from app.ingest.filters import apply_filters
from app.ingest.identity import build_identity_index
from tests.test_corpus import raw


def plain(value):
    if is_dataclass(value):
        return {field.name: plain(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, Mapping):
        return {key: plain(row) for key, row in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return tuple(map(plain, value))
    return value


@pytest.mark.parametrize('scoped', (False, True))
def test_default_filter_matches_order_and_reason_precedence(tmp_path, scoped):
    with Corpus(corpus_path(tmp_path, corpus_id('123','456')), account='123', group='456') as corpus:
        records = [raw(n, 'BiliBili \u8fd4\u56de\u9519\u8bef\u4ee3\u7801') for n in range(1, 9)]
        records += [dict(raw(n, '' if n % 2 else 'text'), senderUid='u_124', senderUin='124') for n in range(9, 14)]
        corpus.ingest(records)
        corpus.project()
        sequence = MessageSequence(corpus.path, corpus.freeze(0,2**53,'filter parity'))
        with corpus.db:
            corpus.db.execute('''UPDATE message_versions SET is_system=1,is_recalled=1
                WHERE mvid=(SELECT mvid FROM dataset_messages WHERE snapshot_id=? AND ordinal=0)''',
                (sequence.snapshot_id,))
            corpus.db.execute('''UPDATE message_versions SET is_recalled=1
                WHERE mvid=(SELECT mvid FROM dataset_messages WHERE snapshot_id=? AND ordinal=1)''',
                (sequence.snapshot_id,))
        if scoped:
            sequence = sequence.select('subset', lambda: (m for m in sequence if m.index != 8))
        identity = build_identity_index(sequence)
        expected, stats = apply_filters(tuple(sequence), identity)
        actual, actual_stats = sequence.select_default_filter('default-filter', identity)
        assert stats.dropped_system == stats.dropped_recalled == 1
        assert stats.dropped_bot == 6
        assert actual_stats == stats
        assert list(actual) == expected
        stored = corpus.db.execute("SELECT metadata FROM message_scopes WHERE signature='default-filter'").fetchone()[0]
        assert 'dropped_unknown_sender' not in stored


@pytest.mark.parametrize('scoped', (False, True))
def test_projections_match_all_fields_and_calendar_aggregates(tmp_path, monkeypatch, scoped):
    with Corpus(corpus_path(tmp_path, corpus_id('123','456')), account='123', group='456') as corpus:
        records = [dict(raw(n+1, ('正文😀','', '含\x00零字节', 'https://example.test')[n%4]),
                       senderUin=str(123+n%3), senderUid='u_'+str(n%3), sendNickName=str(n%7))
                   for n in range(620)]
        corpus.ingest(records)
        corpus.project()
        sequence = MessageSequence(corpus.path, corpus.freeze(0,2**53,'合成群'))
        if scoped:
            sequence = sequence.select('alternating', lambda: (m for m in sequence if m.index%3))
        expected = list(sequence)
        expected_text = [(m.text,m.sender,bool(m.has_link)) for m in expected if m.text]
        counts = Counter(tuple(asdict(m.sender).items()) for m in expected)
        calendar = [(m.sender,m.timestamp_ms,m.hour,m.char_count,m.image_count,m.kind.value) for m in expected]
        reference = TemporalDataset.build(expected, lambda sender: sender.uin)
        def forbidden(*args, **kwargs):
            pytest.fail('Projection decoded a complete message')
        monkeypatch.setattr('app.corpus.snapshot.decode_message', forbidden)
        assert list(sequence.text_rows()) == expected_text
        assert {tuple(asdict(sender).items()): n for sender,n in sequence.sender_counts()} == counts
        assert list(sequence.calendar_rows()) == calendar
        assert list(sequence.activity_rows()) == [(m.sender,m.timestamp_ms) for m in expected]
        identity = SimpleNamespace(key_of=lambda sender: sender.uin)
        baseline, projected = InsightContext(expected, identity), InsightContext(sequence, identity)
        assert projected.keys_of() == baseline.keys_of()
        for attr in ('per', 'active_day_counts', 'total', 'start_day', 'end_day', 'day_count'):
            assert getattr(projected, attr) == getattr(baseline, attr)
        store = ArtifactStore(tmp_path/'derived')
        token = CURRENT_BUILD.set((store,'projected-calendar'))
        try:
            actual = TemporalDataset.build(sequence, lambda sender: sender.uin)
            assert plain(actual) == plain(reference)
            store.save('calendar',actual)
            close_readers()
            restored,_ = store.load('calendar')
            assert plain(restored) == plain(reference)
            store.should_stop = lambda: True
            for method in (sequence.text_rows, sequence.sender_counts, sequence.calendar_rows,
                               sequence.activity_rows, lambda: sequence.activity_summary(identity.key_of)):
                with pytest.raises(InterruptedError):
                    next(method())
        finally:
            CURRENT_BUILD.reset(token)
            close_readers()


@pytest.mark.parametrize('empty', (False, True))
def test_reloaded_lexical_columns_share_rows_and_match_language_oracle(tmp_path, empty):
    from app.measure.artifacts import ColumnSequence
    from app.measure.datasets.language import LanguageDataset, LanguageRows
    from app.measure.datasets.lexical_rows import project_text, project_tokens
    from tests.measure._language_oracle import OracleLanguageDataset
    from tests.measure.test_language_feature_cache import ordered

    with Corpus(corpus_path(tmp_path, corpus_id('123', '456')), account='123', group='456') as corpus:
        corpus.ingest([dict(raw(n, '' if empty and n % 3 == 0 else 'AI 你好😀！'),
                            senderUin=str(123 + n % 4), senderUid='u_' + str(n % 4))
                       for n in range(1, 35)])
        corpus.project()
        messages = MessageSequence(corpus.path, corpus.freeze(0, 2**53, 'lexical parity'))
        store = ArtifactStore(corpus.path.parent / 'derived')
        identity = SimpleNamespace(key_of=lambda sender: sender.uin)
        segmenter = SimpleNamespace(excludes=None, excluded_words=(), preferred_words=())
        # The segmenter is only needed during calculation. Persist the aligned
        # columns alone to exercise the worker's artifact reloading boundary.
        segmenter.excludes = segmenter.excluded_words.__contains__
        build = CURRENT_BUILD.set((store, 'lexical-parity'))
        try:
            rows = project_text(messages, identity.key_of)
            rows = project_tokens(rows, lambda text: (tuple(text.split()), tuple(text.split())))
            store.save('lexical-columns', [ColumnSequence(rows, n) for n in (0, 5)])
            close_readers()
            (texts, tokens), _ = store.load('lexical-columns')
            assert texts.rows is tokens.rows
            aligned = SimpleNamespace(texts=texts, tokens=tokens, segmenter=segmenter)
            actual = LanguageDataset.build(messages, identity, aligned)
            expected = OracleLanguageDataset.build(list(messages), identity, aligned)
            assert isinstance(actual.rows, LanguageRows)
            store.save('language', actual)
            close_readers()
            restored, _ = store.load('language')
            for field in fields(expected):
                assert ordered(getattr(restored, field.name)) == ordered(getattr(expected, field.name)), field.name
        finally:
            CURRENT_BUILD.reset(build)
            close_readers()


@pytest.mark.parametrize('pure', (False, True))
def test_native_long_stage_preserves_eligibility_weights_and_positions(tmp_path, pure):
    from app.measure.toolkit.long_stage import stage_frozen_messages
    from app.measure.toolkit.meme_storage import PHRASE_WORKSPACE, working_database
    from app.measure.toolkit.memes import MemeOptions, build_stage1

    with Corpus(corpus_path(tmp_path, corpus_id('123', '456')), account='123', group='456') as corpus:
        records = [raw(n, ('', '原文消息一二三', '原文消息一二三 https://a.test', '短')[n % 4])
                   for n in range(1, 30)]
        records[0]['elements'].append(dict(picElement=dict(md5HexStr='a' * 32, picWidth=120, picHeight=60)))
        records[1]['elements'].append(dict(faceElement=dict(faceIndex=14, faceType=1)))
        corpus.ingest(records)
        corpus.project()
        messages = MessageSequence(corpus.path, corpus.freeze(0, 2**53, 'long parity'))
        messages = messages.select('subset', lambda: (m for m in messages if m.index % 3 != 2))
        options = MemeOptions(pure_text_only=pure)
        def key_of(sender):
            return sender.uin
        expected = build_stage1(list(messages), key_of=key_of, cut=list,
                                options=options, strip_input_urls=True, narrow=True)
        store = ArtifactStore(corpus.path.parent / 'derived')
        build = CURRENT_BUILD.set((store, 'native-long-parity'))
        try:
            with working_database() as db:
                workspace = PHRASE_WORKSPACE.set(db)
                try:
                    actual = stage_frozen_messages(messages, key_of=key_of, cut=list, options=options)
                    assert actual.messages == expected.messages
                    assert list(actual.docs) == expected.docs
                    assert list(actual.tokens) == expected.tokens
                    assert list(actual.docs.frequencies()) == list(Counter(doc.norm for doc in expected.docs).items())
                finally:
                    PHRASE_WORKSPACE.reset(workspace)
        finally:
            CURRENT_BUILD.reset(build)
            close_readers()


def test_native_message_aggregates_keep_original_rows_and_timestamps(tmp_path):
    from app.measure.datasets.messages import MessageDataset
    from app.measure.metric_messages import message_records

    with Corpus(corpus_path(tmp_path, corpus_id('123', '456')), account='123', group='456') as corpus:
        records = [dict(raw(n, ('', '原文\x00长一点？', ' 你好呢  ', '原文😀')[n % 4]),
                        senderUin=str(123 + n % 3), senderUid='u_' + str(n % 3),
                        msgTime=str(1700000000 + n * 1850)) for n in range(1, 60)]
        corpus.ingest(records)
        corpus.project()
        messages = MessageSequence(corpus.path, corpus.freeze(0, 2**53, 'message parity'))
        messages = messages.select('subset', lambda: (m for m in messages if m.index % 3 != 2))
        def key_of(sender):
            return sender.uin if sender.uin != '124' else ''
        expected = MessageDataset.build(list(messages), key_of)
        store = ArtifactStore(corpus.path.parent / 'derived')
        build = CURRENT_BUILD.set((store, 'native-message-parity'))
        try:
            actual = MessageDataset.build(messages, key_of)
            assert plain(actual) == plain(expected)
            store.save('message-parity', actual)
            close_readers()
            restored, _ = store.load('message-parity')
            assert plain(message_records(restored)) == plain(message_records(expected))
        finally:
            CURRENT_BUILD.reset(build)
            close_readers()


@pytest.mark.parametrize('empty', (False, True))
def test_native_report_quality_matches_normalized_messages(tmp_path, empty):
    from app.measure.datasets.report import ReportDataset, quality_observations

    with Corpus(corpus_path(tmp_path, corpus_id('123', '456')), account='123', group='456') as corpus:
        if not empty:
            records = [dict(raw(n, ('', '原文\x00😀', '　 ', '正文')[n % 4]),
                            msgSeq=str(n % 3 if n < 12 else -1),
                            senderUin=str(123 + n % 4), senderUid='u_' + str(n % 4),
                            sendNickName='' if n % 2 else '昵称') for n in range(1, 16)]
            records[1]['elements'].append({'replyElement': {'replayMsgSeq': '1'}})
            records[2]['elements'].append({'replyElement': {'replayMsgSeq': '223344'}})
            records[3]['elements'].append({'videoElement': {'videoDuration': 42}})
            records[4]['elements'].append({'pttElement': {'duration': 0}})
            corpus.ingest(records)
            corpus.project()
        sequence = MessageSequence(corpus.path, corpus.freeze(0, 2**53, 'report quality parity'))
        selected = sequence.select('quality-subset', lambda: (m for m in sequence if m.index % 3))
        export = SimpleNamespace(messages=list(sequence))
        identity = build_identity_index(export.messages)
        stats = SimpleNamespace(as_dict=lambda: {})
        baseline = ReportDataset.build(export, identity, list(selected), stats)
        raw_baseline = quality_observations(export.messages)
        export.messages = sequence
        store = ArtifactStore(tmp_path/'derived')
        token = CURRENT_BUILD.set((store, 'report-parity'))
        try:
            actual = ReportDataset.build(export, identity, selected, stats)
            assert plain(actual) == plain(baseline)
            assert plain(quality_observations(sequence)) == plain(raw_baseline)
        finally:
            CURRENT_BUILD.reset(token)
            close_readers()


def test_native_member_rows_keep_exact_counts_and_adjacency(tmp_path):
    from app.measure.datasets.members import MemberDataset

    with Corpus(corpus_path(tmp_path, corpus_id('123', '456')), account='123', group='456') as corpus:
        records = [dict(raw(n, '原文\x00😀'), senderUin=str(123 + n % 3), senderUid='u_' + str(n % 3),
                        msgTime=str(1700000000 + n * 3700)) for n in range(1, 16)]
        records[0]['elements'].extend(({'textElement': {'content': '@群员', 'atType': 2, 'atNtUin': '124'}},
                                      {'textElement': {'content': '@全体', 'atType': 1}}))
        corpus.ingest(records)
        corpus.project()
        sequence = MessageSequence(corpus.path, corpus.freeze(0, 2**53, 'member parity'))
        sequence = sequence.select('member-subset', lambda: (m for m in sequence if m.index % 5))
        baseline = list(sequence)
        identity = build_identity_index(baseline)
        relation = SimpleNamespace(received={}, mentioned={})
        assert plain(MemberDataset.build(sequence, identity, relation)) == plain(
            MemberDataset.build(baseline, identity, relation))


def test_native_gap_summary_restores_original_evidence(tmp_path):
    from app.measure.datasets.gaps import GapDataset
    from app.measure.metric_activity import silence

    with Corpus(corpus_path(tmp_path, corpus_id('123', '456')), account='123', group='456') as corpus:
        corpus.ingest([dict(raw(n, f'消息{n}'), senderUin=str(123 + n % 3), senderUid='u_' + str(n % 3),
                            msgTime=str(1700000000 + n * 3700)) for n in range(1, 30)])
        corpus.project()
        sequence = MessageSequence(corpus.path, corpus.freeze(0, 2**53, 'gap parity'))
        select = sequence.select('gap-subset', lambda: (m for m in sequence if m.index % 3))
        def key_of(sender):
            return '' if sender.uin == '124' else sender.uin
        expected = GapDataset.build(list(select), key_of)
        store = ArtifactStore(tmp_path/'derived')
        token = CURRENT_BUILD.set((store, 'gap-parity'))
        try:
            store.save('gaps', GapDataset.build(select, key_of))
            restored, _ = store.load('gaps')
            for seconds in (0, 3600, 7200, 12000):
                assert plain(silence(restored, seconds=seconds)) == plain(silence(expected, seconds=seconds))
        finally:
            CURRENT_BUILD.reset(token)
            close_readers()


def test_report_quality_observations_exclude_zero_seq_from_seq_low(tmp_path):
    from app.measure.datasets.report import ReportDataset, quality_observations

    with Corpus(corpus_path(tmp_path, corpus_id('123', '456')), account='123', group='456') as corpus:
        records = [
            dict(raw(1, '迁移1'), msgSeq='0'),
            dict(raw(2, '迁移2'), msgSeq='0'),
            *(dict(raw(n, f'消息{n}'), msgSeq=str(97 + n)) for n in range(3, 9)),
        ]
        corpus.ingest(records)
        corpus.project()
        sequence = MessageSequence(corpus.path, corpus.freeze(0, 2**53, 'zero seq qa'))
        export = SimpleNamespace(messages=list(sequence))
        identity = build_identity_index(export.messages)
        stats = SimpleNamespace(as_dict=lambda: {})
        baseline = ReportDataset.build(export, identity, list(sequence), stats)
        raw_baseline = quality_observations(export.messages)
        assert raw_baseline['no_seq'] == 2
        assert raw_baseline['valid_seqs'] == 6
        assert raw_baseline['seq_low'] == 100
        assert raw_baseline['seq_high'] == 105
        export.messages = sequence
        store = ArtifactStore(tmp_path / 'derived')
        token = CURRENT_BUILD.set((store, 'zero-seq-qa'))
        try:
            actual = ReportDataset.build(export, identity, sequence, stats)
            assert plain(actual) == plain(baseline)
            assert plain(quality_observations(sequence)) == plain(raw_baseline)
        finally:
            CURRENT_BUILD.reset(token)
            close_readers()
