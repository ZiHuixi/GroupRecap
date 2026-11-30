from collections.abc import Mapping,Sequence
from dataclasses import fields, is_dataclass
from types import SimpleNamespace

from app.measure.artifacts import ArtifactStore,CURRENT_BUILD,close_readers
from app.measure.datasets.messages import MessageDataset


def plain(value):
    if is_dataclass(value): return {field.name: plain(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value,Mapping): return {key:plain(item) for key,item in value.items()}
    if isinstance(value,Sequence) and not isinstance(value,(str,bytes)):
        return tuple(plain(item) for item in value)
    return value


def test_external_message_statistics_preserve_all_fields_and_observation_orders(tmp_path):
    class Messages(list):
        def id_positions(self):
            class Positions(dict):
                def close(self): pass
            return Positions({message.message_id:index for index,message in enumerate(self)})
    messages = Messages()
    for index,pid in enumerate(['z','z',None,'a','a','z',None,'b','b','b']*3):
        messages.append(SimpleNamespace(sender=pid,timestamp_ms=1700000000000+index*33000,
            hour=index%24,char_count=index%7,text=[' 啊！\x00测试 ','','测试？','好耶'][index%4],image_count=index%2,
            sticker_count=0,face_count=1,market_face_count=0,forward_count=index%3,
            forward_message_count=index%4,forward_unknown_count=index%5,has_link=index%2,
            message_id=str(index),reply_to=SimpleNamespace(message_id=str(index-3)) if index>2 else None))
    expected = MessageDataset.build(messages,lambda sender:sender)
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store,'message-statistics-parity'))
    try:
        actual = MessageDataset.build(messages,lambda sender:sender)
        for field in fields(expected):
            assert plain(getattr(actual,field.name))==plain(getattr(expected,field.name)),field.name
        from app.measure.metric_messages import length_by_hour

        def reference(selected):
            buckets = [[m.char_count for m in selected if m.hour == hour] for hour in range(24)]
            return tuple((round(sum(rows) / len(rows), 1), len(rows)) if rows else None for rows in buckets)

        group, personal = length_by_hour(actual)
        assert group == reference(messages)
        assert dict(personal) == {pid: reference([m for m in messages if m.sender == pid]) for pid in ('a', 'b', 'z')}
        store.save('message-statistics-parity', actual)
        close_readers()
        restored, _ = ArtifactStore(tmp_path).load('message-statistics-parity')
        for field in ('second_people', 'minute_people'):
            buckets, reference = getattr(restored, field), getattr(expected, field)
            assert list(buckets) == list(reference)
            assert list(buckets.items()) == list(reference.items())
            assert buckets[next(iter(reference))] == next(iter(reference.values()))
            assert buckets.get(-1) is None
        assert not list(tmp_path.glob('*.tmp'))
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()


def test_message_record_and_cold_metrics_stream_adjacent_rows():
    from app.measure.metric_messages import cold_share, message_records

    messages = [SimpleNamespace(sender=str(index % 3), timestamp_ms=(index // 2) * 33000,
        hour=index % 24, char_count=index % 7, text='测试' * (index % 4), image_count=0,
        sticker_count=0, face_count=0, market_face_count=0, forward_count=0,
        forward_message_count=0, forward_unknown_count=0, has_link=False,
        message_id=str(index), reply_to=None) for index in range(240)]
    dataset = MessageDataset.build(messages, lambda sender: sender)
    expected = (plain(cold_share(dataset, seconds=10)), plain(message_records(dataset)))

    class StreamingRows(Sequence):
        def __len__(self): return len(dataset.rows)
        def __iter__(self): return iter(dataset.rows)
        def __getitem__(self, key):
            raise AssertionError('Sequential metrics must not materialize a row slice')

    guarded = SimpleNamespace(**{field.name: getattr(dataset, field.name) for field in fields(dataset)})
    guarded.rows = StreamingRows()
    assert (plain(cold_share(guarded, seconds=10)), plain(message_records(guarded))) == expected
    records = expected[1]
    assert tuple(row['ts'] for row in records['second_records']) == tuple(
        second * 1000 for second, people in sorted(dataset.second_people.items(),
            key=lambda row: (-len(row[1]), row[0]))[:20] if len(people) > 1)


def test_native_records_and_late_windows_read_only_required_body_text(tmp_path, monkeypatch):
    from copy import deepcopy
    from dataclasses import replace
    from app.measure.datasets.message_rows import seal_rows, MessageFactRows
    from app.measure.evidence import window_samples
    from app.measure.metric_messages import cold_share, image_bursts, message_records, message_summary
    from app.measure.toolkit.meme_storage import working_database

    texts = ('', '好啊', '真有意思！哈', '123\x00👨‍👩‍👦')
    messages = []
    for index in range(3000):
        text = texts[index % len(texts)]
        messages.append(SimpleNamespace(sender=(str(index % 5) if index % 7 else ''),
            timestamp_ms=(index // 3 - 100) * 33000, hour=index % 24,
            char_count=len(text), text=text, image_count=int(index % 3 == 0),
            sticker_count=0, face_count=0, market_face_count=0, forward_count=0,
            forward_message_count=0, forward_unknown_count=0, has_link=False,
            message_id=str(index), reply_to=None))
    reference = MessageDataset.build(messages, str)
    windows = [
        dict(ts=messages[-21].timestamp_ms, end_ts=messages[-3].timestamp_ms),
        dict(ts=-3300000, end_ts=-3267000),
        dict(ts=messages[-12].timestamp_ms, end_ts=messages[-3].timestamp_ms),
        dict(ts=messages[-21].timestamp_ms, end_ts=messages[-21].timestamp_ms),
    ]
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'window-parity'))
    try:
        with working_database() as db:
            db.execute('CREATE TABLE facts(ordinal,ord_person,ts,body_id,images)')
            db.executemany('INSERT INTO facts VALUES(?,?,?,?,?)',
                ((index, pid, ts, index % len(texts), images)
                 for index, (pid, ts, _, _, images) in enumerate(reference.rows)))
            db.execute('CREATE TABLE observed_bodies(id,original,n)')
            db.executemany('INSERT INTO observed_bodies VALUES(?,?,?)',
                ((index, text, len(text)) for index, text in enumerate(texts)))
            rows = seal_rows(db, store, 'window-parity', len(messages), True)

        reads = []
        get_row = MessageFactRows.__getitem__

        def read(rows, index):
            reads.append(index)
            return get_row(rows, index)

        monkeypatch.setattr(MessageFactRows, '__getitem__', read)

        def no_full_scan(rows):
            raise AssertionError('Must read only needed native columns or time ranges')

        monkeypatch.setattr(MessageFactRows, '__iter__', no_full_scan)
        actual = replace(reference, rows=rows)
        assert window_samples(rows, deepcopy(windows)) == window_samples(reference.rows, deepcopy(windows))
        assert plain(message_summary(actual)) == plain(message_summary(reference))
        assert plain(cold_share(actual, seconds=10)) == plain(cold_share(reference, seconds=10))
        assert plain(image_bursts(actual, seconds=67, minimum=2)) == plain(
            image_bursts(reference, seconds=67, minimum=2))
        assert not reads
        assert plain(message_records(actual)) == plain(message_records(reference))
        assert 0 < len(reads) <= 21
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()


def test_member_adjacency_streams_to_paged_artifact_without_message_random_access(tmp_path):
    from app.measure.datasets.members import MemberDataset
    from app.measure.artifacts import PagedSequence

    sender = SimpleNamespace(aliases=(), title='', uin='1')
    identity = SimpleNamespace(senders={'p': sender}, key_of=lambda sender: sender,
        sort_key=lambda pid: pid)
    relations = SimpleNamespace(received={}, mentioned={})
    messages = [SimpleNamespace(sender='p' if index % 3 else None,
        timestamp_ms=1700000000000 + index * 1300, hour=index % 24,
        text="abc", char_count=3, image_count=0, sticker_count=0, face_count=0,
        market_face_count=0, reply_to=None, mentions=(), has_link=False,
        kind='text') for index in range(8000)]
    expected = MemberDataset.build(messages, identity, relations)

    class StreamingMessages:
        def __iter__(self): return iter(messages)
        def __getitem__(self, key):
            raise AssertionError('Member facts must use sequential messages')

    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'member-adjacency'))
    try:
        actual = MemberDataset.build(StreamingMessages(), identity, relations)
        assert isinstance(actual.adjacent, PagedSequence)
        for field in fields(expected):
            assert plain(getattr(actual, field.name)) == plain(getattr(expected, field.name)), field.name
        store.save('members', actual)
        loaded, _ = ArtifactStore(tmp_path).load('members')
        assert plain(loaded.adjacent) == plain(expected.adjacent)
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()


def test_all_remaining_observation_sources_match_memory_and_restart(tmp_path):
    from dataclasses import replace
    from app.ingest.qce import load_export
    from app.ingest.identity import build_identity_index
    from app.measure.datasets.gaps import GapDataset
    from app.measure.datasets.events import EventDataset
    from app.measure.datasets.language import LanguageDataset
    from app.measure.datasets.resources import ResourceDataset
    from app.measure.datasets.relations import RelationDataset
    from app.measure.datasets.report import ReportDataset, quality_observations
    from tests._helpers import write_export, leaderboard_fixture

    original = load_export(str(write_export(tmp_path, leaderboard_fixture()))).messages
    messages = [replace(original[index % len(original)], index=index,
        timestamp_ms=1700000000000 + index * 700000,
        message_id=str(index // 2)) for index in range(5200)]
    identity = build_identity_index(messages)

    class IndexedMessages(list):
        first_requested = False
        def id_positions(self, *, first=False):
            self.first_requested |= first
            class Positions(dict):
                closed = False
                def close(self): self.closed = True
            positions = Positions()
            for index, message in enumerate(self):
                if message.message_id:
                    if first:
                        positions.setdefault(message.message_id, index)
                    else:
                        positions[message.message_id] = index
            self.positions = positions
            return positions

    indexed = IndexedMessages(messages)
    builders = (
        lambda rows: GapDataset.build(rows, identity.key_of),
        lambda rows: EventDataset.build(rows, rows, identity),
        lambda rows: LanguageDataset.build(rows, identity),
        lambda rows: ResourceDataset.build(rows, identity.key_of),
        lambda rows: RelationDataset.build(rows, identity, rows),
        lambda rows: ReportDataset.build(SimpleNamespace(messages=rows), identity, rows,
            SimpleNamespace(as_dict=lambda: {})),
        quality_observations,
    )
    store = ArtifactStore(tmp_path / 'derived')
    for index, build in enumerate(builders):
        expected = build(messages)
        token = CURRENT_BUILD.set((store, 'observations-'+str(index)))
        try:
            actual = build(indexed)
            assert plain(actual) == plain(expected), index
            store.save('observations-'+str(index), actual)
        finally:
            CURRENT_BUILD.reset(token)
        restored, _ = ArtifactStore(store.root).load('observations-'+str(index))
        assert plain(restored) == plain(expected), index
    assert indexed.first_requested and indexed.positions.closed


def test_repeat_spooling_preserves_event_order_and_collapsed_scope(tmp_path):
    from app.measure.toolkit.repeat import detect_repeats, RepeatOptions
    from app.measure.toolkit.chains import collapse_repeats, CollapseOptions

    texts = ['重复内容甲', '重复内容乙', '重复内容甲', '重复内容甲',
             '重复内容乙', '重复内容乙', 'x', '结束文本', '重复内容甲', '重复内容甲']
    messages = [SimpleNamespace(text=text, timestamp_ms=index*1000,
        sender=SimpleNamespace(uin=str(index%3), name='成员'+str(index%3)))
        for index, text in enumerate(texts)]
    options = RepeatOptions(max_skipped=2, min_event_count=2)
    expected = detect_repeats(messages, options=options, retain_all=True)
    expected_kept, expected_dropped, expected_chains = collapse_repeats(messages,
        options=CollapseOptions(max_skipped=2, min_count=3))
    token = CURRENT_BUILD.set((ArtifactStore(tmp_path), 'repeat-scope'))
    try:
        actual = detect_repeats(messages, options=options, retain_all=True)
        assert list(actual.events) == expected.events
        assert actual.stats == expected.stats
        assert actual.followers == expected.followers and actual.initiators == expected.initiators
        captured = []
        def collect(retained):
            captured.extend(retained)
            return 'frozen-scope'
        result, dropped, chains = collapse_repeats(messages,
            options=CollapseOptions(max_skipped=2, min_count=3), collector=collect)
        assert result == 'frozen-scope'
        assert (captured, dropped, chains) == (expected_kept, expected_dropped, expected_chains)
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()


def test_row_spools_close_after_failure_and_observe_cancellation(tmp_path):
    import pytest
    from app.measure.artifacts import spooled, row_buffer

    store = ArtifactStore(tmp_path)
    captured = []
    @spooled
    def failed():
        rows = row_buffer('failure')
        captured.append(rows)
        rows.append('x' * 600000)
        raise ValueError('intentional interruption')
    token = CURRENT_BUILD.set((store, 'failure'))
    try:
        with pytest.raises(ValueError): failed()
        assert captured[0].file.closed
        store.should_stop = lambda: True
        with pytest.raises(InterruptedError): failed()
        assert captured[1].file.closed
        assert not list(tmp_path.iterdir())
    finally:
        CURRENT_BUILD.reset(token)


def test_complete_corpus_outputs_match_memory_with_repeat_collapse_enabled(tmp_path):
    from dataclasses import replace
    from app.ingest.qce import load_export
    from app.ingest.identity import build_identity_index
    from app.corpus.import_qce import import_qce
    from app.measure.analysis import AnalysisSession
    from app.api.analysis import _corpus_session
    from tests._helpers import write_export, leaderboard_fixture

    path = write_export(tmp_path, leaderboard_fixture())
    export = load_export(str(path))
    changes = {'word.cloud': {'analyze.collapse_repeats': True}}
    native = import_qce(tmp_path/'napcat', path, 'spool-parity')
    corpus = _corpus_session(tmp_path/'napcat', native.meta.raw['dataset'], {})
    # Physical storage size intentionally changes from JSON bytes to corpus bytes.
    export = replace(export, source_bytes=corpus.export.source_bytes)
    memory = AnalysisSession(export, build_identity_index(export.messages), 'memory-parity')
    expected = memory.run('memory', changes=changes)
    assert all(row['status'] == 'ok' for row in expected['results'].values()), memory.engine.errors
    actual = corpus.run('corpus', changes=changes)
    assert all(row['status'] == 'ok' for row in actual['results'].values()), corpus.engine.errors
    assert actual['params'] == expected['params']
    assert actual['measures'] == expected['measures']
