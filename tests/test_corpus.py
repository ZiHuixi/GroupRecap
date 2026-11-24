"""Storage semantics: public synthetic records only, no local QQ data."""
from dataclasses import asdict
import json
import sqlite3

import pytest

from app.corpus import Corpus
from app.corpus.store import corpus_id,corpus_path
from app.corpus.snapshot import MessageSequence,open_export
from app.ingest.napcat import NativeParser


def raw(n=1, text='原文测试😀', **changes):
    return dict(msgId=str(2**70+n),msgSeq=str(n),msgTime=str(1700000000+n),
        peerUid='456',chatType=2,senderUin='123',senderUid='u_123',sendNickName='昵称',
        clientSeq=str(n),elements=[dict(textElement=dict(content=text))],**changes)


@pytest.fixture
def store(tmp_path):
    with Corpus(corpus_path(tmp_path,corpus_id('123','456')),account='123',group='456') as corpus:
        yield corpus


def test_roundtrip_native_fields_and_huge_id(store):
    record = raw()
    record['elements'] += [dict(picElement=dict(md5HexStr='a'*32,picWidth=120,picHeight=60)),
        dict(faceElement=dict(faceIndex=14,faceType=1)),dict(textElement=dict(content='@某人',atType=2,atUid='u_456',atNtUin='456'))]
    store.ingest([record])
    store.project()
    dataset = store.freeze(0,2**53,'群')
    sequence = MessageSequence(store.path,dataset)
    expected = NativeParser([record]).normalize(record,0)
    assert asdict(sequence[0]) == asdict(expected)
    assert sequence[0].message_id == str(2**70+1)
    assert sequence.message(record['msgId']) == sequence[0]
    assert sequence.media(['a'*32])['a'*32][0][0] == record['msgId']
    assert not (store.path.parent / 'messages.json').exists()



def test_first_projection_reuses_pending_version_and_media_after_interruption(store):
    first, second = raw(1), raw(2)
    second['elements'].append(dict(picElement=dict(md5HexStr='b'*32,picWidth=40,picHeight=60)))
    store.ingest([first, second])
    versions = dict(store.db.execute('SELECT mid,current_mvid FROM messages'))
    cancelled = False

    def interrupt_after_batch(_):
        nonlocal cancelled
        cancelled = True

    with pytest.raises(InterruptedError):
        store.project(should_stop=lambda: cancelled, progress=interrupt_after_batch, batch_size=1)
    with pytest.raises(ValueError, match='归一化未完成'):
        store.freeze(0,2**53)
    assert store.project(batch_size=1)[0] == 1
    assert dict(store.db.execute('SELECT mid,current_mvid FROM messages')) == versions
    assert store.db.execute('SELECT mvid FROM media_occurrences').fetchone()[0] == versions[2]
    messages = MessageSequence(store.path,store.freeze(0,2**53))
    assert [message.message_id for message in messages] == [first['msgId'], second['msgId']]
    assert messages.media(['b'*32])['b'*32][0][0] == second['msgId']


def test_duplicate_page_body_dedup_and_fts_exact_counts(store):
    records = [raw(n, '重复正文😀') for n in range(1,5)] + [raw(5,'其他正文')]
    assert store.ingest(records) == 5
    revision = store.revision
    assert store.ingest(records) == 0
    assert store.revision == revision
    assert store.db.execute('SELECT COUNT(*) FROM raw_records').fetchone()[0] == 5
    store.project()
    dataset = store.freeze(0,2**53)
    assert store.db.execute('SELECT COUNT(*) FROM message_bodies').fetchone()[0] == 2
    messages = MessageSequence(store.path,dataset)
    assert len(messages.search('重复正文')) == 4
    assert len(messages.search('复')) == 4
    assert [m.index for m in messages.search('正文',after=1,limit=2)] == [2,3]
    assert store.freeze(0,2**53) == dataset


def test_checkpoint_blocks_and_messages_rollback_together(store):
    with store.db:
        store.db.execute('INSERT INTO capture_tasks VALUES(?,?)', ('task','{}'))
        store.db.execute('INSERT INTO segments(task_id,start,end) VALUES(?,?,?)', ('task',0,2000000000))
    with pytest.raises(ValueError,match='断点'):
        store.ingest([raw()],checkpoint=('wrong',1,1))
    for table in ('raw_records','raw_blocks','messages','message_versions','projection_pending'):
        assert store.db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] == 0
    assert store.revision == 0
    store.ingest([raw()],checkpoint=('task',1,1))
    assert store.db.execute('SELECT cursor,pages FROM segments').fetchone()[:] == (1,1)
    conflicting = raw()
    conflicting['msgSeq'] = '99'
    with pytest.raises(ValueError,match='冲突'):
        store.ingest([raw(2),conflicting],checkpoint=('task',1,2))
    assert store.db.execute('SELECT COUNT(*) FROM messages').fetchone()[0] == 1
    assert store.db.execute('SELECT cursor FROM segments').fetchone()[0] == 1


def test_old_dataset_retains_text_recall_reply_and_sender_after_backfill(store):
    record = raw(2,'旧正文')
    record['elements'].append(dict(replyElement=dict(replayMsgSeq='1')))
    store.ingest([record])
    store.project()
    frozen = store.freeze(0,2**53)
    old = MessageSequence(store.path,frozen)
    initial = asdict(old[0])
    changed = raw(2,'新正文',recallTime='1700000010')
    changed['sendNickName'] = '新昵称'
    store.ingest([raw(1),changed])
    store.project()
    new = MessageSequence(store.path,store.freeze(0,2**53))
    assert asdict(old[0]) == initial
    assert len(old) == 1 and len(new) == 2
    assert new[1].text == '新正文' and new[1].is_recalled
    assert old[0].sender.nickname == '昵称'


def test_ties_numeric_order_and_ambiguous_reply(store):
    records = [raw(n) for n in (3,2,1)]
    for record,ident in zip(records,('100','11','9')):
        record.update(msgId=ident,msgSeq='5',msgTime='1700000000')
    store.ingest(records)
    store.project()
    messages = MessageSequence(store.path,store.freeze(0,2**53))
    assert [m.message_id for m in messages] == ['9','11','100']
    from app.corpus.resolver import parser_for
    assert parser_for(store).seqs.get('5') is None


def test_incremental_projection_tracks_reply_fallbacks_and_latest_names(store, monkeypatch):
    parent = raw(1, '父消息')
    parent.update(senderUid='u_parent', senderUin='808', sendNickName='旧名', clientSeq='old')
    fallback = raw(2, '第二个父消息')
    fallback.update(clientSeq='fallback')
    child = raw(3, '回复')
    child['elements'].append({'replyElement': {'sourceMsgIdInRecords': raw(6)['msgId'],
                                               'sourceMsgSeq': '1', 'sourceMsgClientSeq': 'fallback'}})
    unresolved = raw(4, '未解析')
    unresolved['elements'].append({'replyElement': {'sourceMsgClientSeq': 'old'}})
    system = raw(5)
    system['elements'] = [{'grayTipElement': {'jsonGrayTipElement': {'jsonStr':
        json.dumps({'items': [{'type': 'qq', 'uid': 'u_parent'}]})}}}]
    unrelated = raw(20, '无需重算')
    records = [fallback, child, unresolved, system, unrelated]
    visited = []
    read_raw = store.raw

    def tracked(raw_id):
        record = read_raw(raw_id)
        visited.append(record['msgId'])
        return record

    monkeypatch.setattr(store, 'raw', tracked)

    def check(expected_reads):
        visited.clear()
        _, diagnostics = store.project()
        assert set(visited) == {record['msgId'] for record in expected_reads}
        frozen = store.freeze(0, 2**53, diagnostics=diagnostics)
        messages = MessageSequence(store.path, frozen)
        ordered = sorted(records, key=lambda row: (int(row['msgTime']), int(row['msgSeq']),
                                                    len(row['msgId']), row['msgId']))
        parser = NativeParser(ordered)
        assert [asdict(message) for message in messages] == [
            asdict(parser.normalize(record, index)) for index, record in enumerate(ordered)]
        assert diagnostics == parser.warnings
        visited.clear()
        assert store.project() == (0, diagnostics)
        assert visited == []
        return messages

    store.ingest(records)
    old = check(records)
    initial = [asdict(message) for message in old]
    records.append(parent)
    store.ingest([parent])
    with pytest.raises(ValueError, match='归一化未完成'):
        store.freeze(int(child['msgTime']) * 1000, int(child['msgTime']) * 1000)
    check([parent, child, unresolved, system])

    same_name = raw(21, '同一个昵称')
    same_name.update(senderUid=parent['senderUid'], senderUin=parent['senderUin'], sendNickName=parent['sendNickName'])
    records.append(same_name)
    store.ingest([same_name])
    check([same_name])

    duplicate = raw(7, '重号')
    duplicate.update(msgSeq='1')
    records.append(duplicate)
    store.ingest([duplicate])
    check([duplicate, child])

    latest = raw(6, '优先匹配')
    latest.update(senderUid='u_parent', senderUin='808', sendNickName='新名', msgTime=str(1700000030))
    updated_parent = dict(parent, clientSeq='new')
    records[records.index(parent)] = updated_parent
    records.append(latest)
    store.ingest([updated_parent, latest])
    check([updated_parent, latest, child, unresolved, system])
    assert [asdict(message) for message in old] == initial


def test_projection_retry_keeps_committed_batches_and_diagnostics(store):
    records = [raw(index) for index in range(1, 258)]
    for record in records:
        record['elements'].append({'replyElement': {'sourceMsgSeq': '999'}})
    store.ingest(records)
    batches = []
    with pytest.raises(InterruptedError):
        store.project(progress=batches.append, should_stop=lambda: bool(batches))
    assert batches == [256]
    with pytest.raises(ValueError, match='归一化未完成'):
        store.freeze(0, 2**53)
    with Corpus(store.path) as resumed:
        assert resumed.project() == (1, {'unresolvedReplies': 257})
        dataset = resumed.freeze(0, 2**53)
        assert len(MessageSequence(resumed.path, dataset)) == 257


def test_backup_includes_uncheckpointed_wal_and_pins(store,tmp_path):
    store.ingest([raw()])
    store.project()
    dataset = store.freeze(0,2**53,'冻结群名')
    store.pin('report',dataset)
    backup = tmp_path / 'backup.sqlite3'
    store.backup(backup)
    with Corpus(backup,readonly=True) as copied:
        assert copied.db.execute('SELECT COUNT(*) FROM dataset_pins').fetchone()[0] == 1
        assert copied.dataset(dataset.dataset_id).revision == dataset.revision
    export = open_export(tmp_path,dataset.as_dict())
    assert export.chat_info.name == '冻结群名' and len(export.messages) == 1


def test_gc_retains_shared_frozen_versions_until_the_last_pin_is_released(store):
    store.ingest([raw(1,'旧正文')])
    store.project()
    old = store.freeze(0,2**53)
    store.pin('first',old)
    store.pin('second',old)
    store.ingest([raw(1,'新正文')])
    store.project()
    new = store.freeze(0,2**53)
    store.pin('new',new)
    store.unpin('first')
    store.prune()
    assert MessageSequence(store.path,old)[0].text == '旧正文'
    store.unpin('second')
    result = store.prune()
    assert result['datasets']==1 and result['versions']>=1 and result['bodies']==1
    assert MessageSequence(store.path,new)[0].text == '新正文'
    with pytest.raises(ValueError,match='不存在'):
        store.dataset(old.dataset_id)
    assert store.db.execute('SELECT count(*) FROM body_fts WHERE body_fts MATCH ?',('旧正文',)).fetchone()[0] == 0


def test_streaming_qce_adapter_keeps_fields_millisecond_order_and_group_metadata(tmp_path):
    from dataclasses import replace
    from app.corpus.import_qce import import_qce
    from app.ingest.qce import load_export
    from tests._helpers import msg,user,text_element,image_element,reply_element,write_export
    records = [msg(msg_id='second',seq=9,ts=1793080800900,sender=user('123','昵称'),
        elements=[text_element('文字😀'),image_element(),reply_element('first','123','昵称')]),
        msg(msg_id='first',seq=8,ts=1793080800123,sender=user('123','昵称'),elements=[text_element('更早')])]
    path = write_export(tmp_path,records)
    expected = load_export(str(path))
    actual = import_qce(tmp_path/'napcat',path,'sha256:synthetic-qce')
    assert [asdict(row) for row in actual.messages] == [asdict(replace(row,index=n)) for n,row in enumerate(expected.messages)]
    assert actual.chat_info == expected.chat_info
    assert actual.meta.exported_at == expected.meta.exported_at
    with Corpus(actual.messages.path) as corpus:
        point = corpus.freeze(1793080800123,1793080800123)
        assert len(MessageSequence(corpus.path,point))==1
def test_frozen_diagnostics_are_part_of_dataset_identity(tmp_path):
    from app.corpus.snapshot import open_export
    root = tmp_path/'napcat'
    ident = corpus_id('123','456')
    with Corpus(corpus_path(root,ident),account='123',group='456') as corpus:
        corpus.ingest([raw()])
        corpus.project()
        first = corpus.freeze(0,2**53,diagnostics={'unresolved':1})
        second = corpus.freeze(0,2**53,diagnostics={'unresolved':2})
        assert first.dataset_id!=second.dataset_id
        assert corpus.freeze(0,2**53,diagnostics={'unresolved':1})==first
    assert open_export(root,first.as_dict()).meta.raw['diagnostics']=={'unresolved':1}
    assert open_export(root,second.as_dict()).meta.raw['diagnostics']=={'unresolved':2}


def test_qce_duplicate_original_ids_preserve_messages_and_reply_lookup(tmp_path):
    from app.corpus.import_qce import import_qce
    from tests._helpers import msg,user,text_element,reply_element,write_export
    records = [msg(msg_id='same',seq=n,ts=1793080800000+n*1000,sender=user('123','成员'),
        elements=[text_element('第'+str(n)+'条')]) for n in range(2)]
    records.append(msg(msg_id='reply',seq=2,ts=1793080802000,sender=user('456','另一位'),
        elements=[reply_element('same','123','成员'),text_element('回复')]))
    actual = import_qce(tmp_path/'napcat',write_export(tmp_path,records),'synthetic-duplicate-ids')
    assert len(actual.messages)==3
    assert [row.message_id for row in actual.messages]==['same','same','reply']
    positions = actual.messages.id_positions()
    try:
        assert positions.get('same')==1
        assert positions.get('reply')==2
    finally:
        positions.close()

    first = actual.messages.id_positions(first=True)
    try:
        assert first.get('same') == 0
        assert first.get('reply') == 2
    finally:
        first.close()


def test_media_location_refresh_preserves_dataset_and_analysis_signatures(store):
    from copy import deepcopy
    record = raw()
    record['elements'] = [dict(picElement=dict(md5HexStr='b'*32,picWidth=120,picHeight=60,
        originImageUrl='https://example.invalid/original?token=old',sourcePath='old-path',thumbPath={'0':'old-thumb'}))]
    store.ingest([record]);store.project()
    dataset = store.freeze(0,2**53)
    store.pin('published',dataset)
    revision = store.revision
    refreshed = deepcopy(record)
    refreshed['elements'][0]['picElement'].update(originImageUrl='https://example.invalid/original?token=new',
        sourcePath='new-path',thumbPath={'0':'new-thumb'})
    assert store.ingest([refreshed])==0
    assert store.revision==revision and store.project()[0]==0
    assert store.freeze(0,2**53)==dataset
    observed = store.db.execute('SELECT raw_id FROM raw_observations').fetchone()[0]
    assert store.raw(observed)==refreshed
    sequence = MessageSequence(store.path,dataset)
    assert sequence.media(['b'*32])['b'*32][0][1]['sourcePath']=='new-path'
    store.prune()
    assert store.raw(observed)==refreshed
    changed = deepcopy(refreshed)
    changed['elements'][0]['picElement']['picWidth']=121
    assert store.ingest([changed])==1
    assert store.revision>revision
    assert store.db.execute('SELECT count(*) FROM raw_observations').fetchone()[0]==0


def test_native_reply_lookup_uses_message_version_and_scope_indexes(store):
    records = [raw(n) for n in range(1,101)]
    store.ingest(records)
    store.project()
    sequence = MessageSequence(store.path,store.freeze(0,2**53))
    selected = sequence.select('reply-index',lambda:iter(sequence))
    for messages in (sequence,selected):
        positions = messages.id_positions()
        try:
            assert positions.get(records[73]['msgId']) == 73
            assert positions.get('missing') is None
            source = 'scoped_messages' if messages.scope_column=='scope_id' else 'dataset_messages'
            plan = positions.db.execute(f'''EXPLAIN QUERY PLAN SELECT d.ordinal FROM messages m
                CROSS JOIN message_versions v INDEXED BY message_version_ids ON v.mid=m.mid
                CROSS JOIN {source} d ON d.mvid=v.mvid
                WHERE m.id=? AND d.{messages.scope_column}=?''',(records[73]['msgId'],messages.scope_id)).fetchall()
            details = ' '.join(row[3] for row in plan)
            assert 'SCAN' not in details,details
            assert 'message_version_ids' in details
        finally:
            positions.close()


def test_identity_projection_preserves_every_reference_and_three_pass_order(tmp_path, monkeypatch):
    from app.corpus.import_qce import import_qce
    from app.ingest.identity import build_identity_index
    from tests._helpers import msg, user, text_element, image_element, write_export
    rows = []
    for i in range(620):
        # UID majorities, first-seen ties, ambiguous names, private remarks and
        # equally frequent titles must all resolve exactly as the full decoder.
        sender = user(str(10000+i%4), '私有备注' if i%5 else '同名', uid='u_'+str(i%3),
            group_card='群名片'+str(i%6), nickname='昵称'+str(i%2), remark='私有备注',
            title='头衔'+str(i%2))
        if i%7 == 0:
            sender['uin'] = '0'
        if i%11 == 0:
            sender = {'name': '同名'}
        elements = [text_element('合成正文'+str(i)), image_element()]
        if i%19 == 0:
            elements.append({'type': 'system', 'data': {'items': [
                {'type': 'qq', 'uin': '20000', 'uid': 'u_event', 'text': '仅事件成员'},
                {'type': 'nor', 'text': '加入了本群'}]}})
        rows.append(msg(msg_id=str(i), seq=i, ts=1793080800000+i,
            sender=sender, elements=elements))
    export = import_qce(tmp_path/'napcat', write_export(tmp_path, rows), 'identity-projection')
    sequence = export.messages
    selected = sequence.select('identity-subset', lambda: (m for m in sequence if m.index%3))
    cases = []
    for messages in (sequence, selected):
        full = list(messages)
        refs = [(m.sender, True) for m in full]+[(ref, False) for m in full for ref in m.joined_members]
        assert any(not count for _, count in refs)
        cases.append((messages, refs, build_identity_index(full)))

    def forbidden(*args):
        raise AssertionError('Identity must not decode full messages')
    monkeypatch.setattr('app.corpus.snapshot.decode_message', forbidden)
    for messages, refs, expected in cases:
        assert list(messages.identity_references()) == refs
        assert build_identity_index(messages, references=messages.identity_references) == expected
        assert expected.senders['20000'].message_count == 0
    sequence.should_stop = lambda: True
    with pytest.raises(InterruptedError):
        next(sequence.identity_references())


def test_identity_projection_reads_the_frozen_sender_version(store):
    from app.ingest.identity import build_identity_index
    record = raw(1)
    record['sendNickName'] = '旧昵称'
    store.ingest([record]); store.project()
    old = MessageSequence(store.path, store.freeze(0, 2**53))
    expected = build_identity_index(list(old))
    record = dict(record, sendNickName='新昵称')
    store.ingest([record]); store.project()
    assert build_identity_index(old, references=old.identity_references) == expected
    new = MessageSequence(store.path, store.freeze(0, 2**53))
    assert build_identity_index(new, references=new.identity_references) == build_identity_index(list(new))
