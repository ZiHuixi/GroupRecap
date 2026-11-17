from collections.abc import Mapping,Sequence
from dataclasses import fields
from types import SimpleNamespace

from app.measure.artifacts import ArtifactStore,CURRENT_BUILD,close_readers
from app.measure.datasets.messages import MessageDataset


def plain(value):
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
    token = CURRENT_BUILD.set((ArtifactStore(tmp_path),'message-statistics-parity'))
    try:
        actual = MessageDataset.build(messages,lambda sender:sender)
        for field in fields(expected):
            assert plain(getattr(actual,field.name))==plain(getattr(expected,field.name)),field.name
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


def test_member_adjacency_streams_to_paged_artifact_without_message_random_access(tmp_path):
    from app.measure.datasets.members import MemberDataset
    from app.measure.artifacts import PagedSequence

    sender = SimpleNamespace(aliases=(), title='', uin='1')
    identity = SimpleNamespace(senders={'p': sender}, key_of=lambda sender: sender,
        sort_key=lambda pid: pid)
    relations = SimpleNamespace(received={}, mentioned={})
    messages = [SimpleNamespace(sender='p' if index % 3 else None,
        timestamp_ms=1700000000000 + index * 1300, hour=index % 24,
        char_count=3, image_count=0, sticker_count=0, face_count=0,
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
