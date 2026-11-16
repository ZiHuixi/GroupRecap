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
    for table in ('raw_records','raw_blocks','messages','message_versions'):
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
