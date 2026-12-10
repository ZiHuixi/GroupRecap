from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import sqlite3

import pytest
import zstandard
from PIL import Image

from app.corpus.identity import identity_index
from app.corpus.snapshot import open_export
from app.corpus.store import Corpus, corpus_path
from app.wechat import archive
from app.wechat.source import FORMAT, Group, SnapshotError, load

GROUP = 'fixture@chatroom'
START = int(datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=8))).timestamp())
END = START + 86399
TABLE = Group(GROUP, '', ()).table
SECRET = 'fixture-private-contact-remark'
BIG_ID = 8184652743953758363


def message(ident, kind, sender, body, *, stamp=START + 60, seq=None, source=None):
    return ident, kind, ident if seq is None else seq, sender, stamp, body, source


def write_shard(path, rows, names=('test_a', 'test_b', 'test_c'), *, table=TABLE):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('CREATE TABLE Name2Id(user_name TEXT PRIMARY KEY, is_session INTEGER)')
        db.executemany('INSERT INTO Name2Id(user_name) VALUES(?)', ((name,) for name in names))
        db.execute(f'''CREATE TABLE "{table}"(local_id INTEGER PRIMARY KEY, server_id INTEGER,
            local_type INTEGER, sort_seq INTEGER, real_sender_id INTEGER, create_time INTEGER,
            message_content, source, packed_info_data BLOB)''')
        db.executemany(f'''INSERT INTO "{table}"(server_id,local_type,sort_seq,real_sender_id,create_time,
            message_content,source) VALUES(?,?,?,?,?,?,?)''', rows)


def observation(value, source):
    return {'value': value, 'source': source}


def make_input(folder):
    folder.mkdir(parents=True, exist_ok=True)
    quote = lambda target: f'<msg><appmsg><type>57</type><title>收到</title><refermsg><svrid>{target}</svrid></refermsg></appmsg></msg>'
    nested = ('<msg><appmsg><type>19</type><recorditem><![CDATA[<recordinfo><datalist>'
              '<dataitem datatype="1" dataid="one"><datadesc>合成子项</datadesc></dataitem>'
              '<dataitem datatype="17"><recordinfo><datalist><dataitem datatype="1"><datadesc>嵌套</datadesc>'
              '</dataitem></datalist></recordinfo></dataitem></datalist></recordinfo>]]></recorditem></appmsg></msg>')
    original = message(BIG_ID, 1, 1, 'test_a:\n合成样本第一句', seq=1)
    write_shard(folder / 'first.db', [
        original,
        message(2, 1, 2, zstandard.ZstdCompressor().compress('合成消息二'.encode()),
                source='<msgsource><atuserlist>test_a,notify@all</atuserlist></msgsource>'),
        message(3, 1, 3, '只有备注'),
        message(4, 10000, 0, '合成系统事件'),
        message(5, 700, 3, '未知内容'),
        message(6, 1, 99, '未知身份的正文'),
        message(7, 49, 2, quote(BIG_ID)),
        message(8, 49, 2, quote(9900)),
        message(9, 49, 2, nested),
        message(10, (19 << 32) | 49, 2, '<broken'),
        message(11, 3, 1, '<msg><img md5="' + 'a' * 32 + '"/></msg>'),
        message(12, 34, 1, '<msg><voicemsg voicelength="1200"/></msg>'),
        message(13, 43, 1, '<msg><videomsg/></msg>'),
        message(14, 47, 1, '<msg><emoji md5="' + 'b' * 32 + '"/></msg>'),
        message(15, 49, 1, '<msg><appmsg><type>6</type><title>fixture.txt</title><appattach><totallen>20</totallen></appattach></appmsg></msg>'),
        message(16, 1, 3, b'\xff\xfe'),
        message(17, 1, 2, '无时间', stamp=None),
        message(0, 1, 1, '仅分片 ID', seq=18),
    ])
    write_shard(folder / 'second.db', [
        message(BIG_ID, 1, 3, original[5], seq=1),
        message(3, 1, 1, '同 ID 冲突'),
        message(19, 1, 2, '次日补采', stamp=END + 1),
    ], names=('test_c', 'test_b', 'test_a'))
    write_shard(folder / 'empty.db', [], table='other_group')
    Image.new('RGB', (32, 32), 'blue').save(folder / 'avatar.png')
    Image.new('RGB', (16, 16), 'yellow').save(folder / 'thumb.png')
    (folder / 'broken.bin').write_bytes(b'broken source')
    (folder / 'fixture.txt').write_bytes(b'synthetic attachment')
    spec = dict(format=FORMAT, archiveKey='synthetic-alias', wechatVersion='4.2.0.53',
                observedAt='2026-01-05T12:00:00+08:00', groups=[
                    dict(id=GROUP, name='合成微信测试群', members={
                        'test_a': {'groupNickname': observation('同名', 'group-profile'),
                                   'wechatNickname': observation('另一个名字', 'contact-nickname')},
                        'test_b': {'wechatNickname': observation('同名', 'contact-nickname')},
                        'test_c': {'contactRemark': observation(SECRET, 'local-contact-remark')},
                    }, avatars={'test_a': {'source': 'fixture-avatar', 'path': 'avatar.png'}},
                    attachments=[
                        {'message': 's:11', 'role': 'original', 'path': 'broken.bin'},
                        {'message': 's:11', 'role': 'thumbnail', 'path': 'thumb.png'},
                        {'message': 's:13', 'role': 'original', 'path': 'missing.mp4'},
                        {'message': 's:15', 'role': 'original', 'path': 'fixture.txt'},
                    ]),
                    dict(id='other@chatroom', name='合成空群'),
                ], shards=[{'id': name, 'path': f'{name}.db'} for name in ('second', 'first', 'empty')])
    path = folder / 'snapshot.json'
    path.write_text(json.dumps(spec, ensure_ascii=False), encoding='utf-8')
    return path


@pytest.fixture
def prepared(tmp_path):
    path = make_input(tmp_path / 'source')
    snapshot = load(path)
    return snapshot, snapshot.group(GROUP), tmp_path / 'corpus'


def test_source_reconciliation_and_frozen_identity(prepared):
    snapshot, group, root = prepared
    before = {p: sha256(p.read_bytes()).digest() for p in snapshot.path.parent.iterdir()}
    coverage = archive.preview(snapshot, group, START, END)
    assert (coverage['read'], coverage['stableIds'], coverage['readableShards'], coverage['absentShards']) == (20, 19, 2, 1)
    assert coverage['diagnostics']['decodeFailures'] == 1
    assert coverage['diagnostics']['parseFailures'] == 1
    assert coverage['diagnostics']['unknownTypes'] == 1
    assert coverage['diagnostics']['mentions'] == 2
    assert coverage['diagnostics']['unexpandedForwards'] == 1
    assert coverage['diagnostics']['media.image.metadataOnly'] == 1
    assert coverage['diagnostics']['media.video.sourceMissing'] == 1
    assert coverage['attachments'] == {'original': 1, 'thumbnail': 1, 'sourceMissing': 1, 'decodeFailed': 1}
    assert coverage['avatars'] == {'original': 1}
    result = archive.acquire(root, snapshot, group, START, END, coverage)
    assert [result[k] for k in ('read', 'added', 'duplicates', 'conflicts', 'unplaced', 'archived',
           'archivedSystem', 'excludedUnknownSender', 'analyzed', 'excluded', 'stableIdReceipts',
           'quotesResolvedInRange', 'quotesOutsideOrMissing')] == [20, 17, 1, 1, 1, 17, 1, 1, 15, 2, 19, 1, 1]
    assert result['matchedInRange'] == 17 and result['priorOnly'] == 0
    assert result['exclusions']['system'] == result['exclusions']['unknownSender'] == 1
    assert result['attachments'] == coverage['attachments']
    reference = result['dataset']
    export = open_export(root, reference)
    messages = {m.message_id: m for m in export.messages}
    assert set(messages) == {f's:{i}' for i in [BIG_ID, *range(2, 17)]} | {'l:first/18'}
    assert messages[f's:{BIG_ID}'].text == '合成样本第一句'
    assert messages['s:2'].text == '合成消息二'
    assert messages['s:2'].mentions[0].uid == messages[f's:{BIG_ID}'].sender.uid
    assert messages['s:7'].reply_to.message_id == f's:{BIG_ID}'
    assert messages['s:8'].source_details['quote']['status'] == 'unresolved'
    assert messages['s:9'].source_details['forward'][1]['children'][0]['text'] == '嵌套'
    assert messages['s:10'].forward_unknown_count == 1
    assert messages['s:15'].resources[0].size == 20
    identity = identity_index(export)
    named = [sender for sender in identity.senders.values() if sender.display_name == '同名']
    assert len(named) == 2 and named[0].key != named[1].key
    assert not identity.has_name_history
    assert any('另一个名字' in sender.aliases for sender in named)
    assert identity.name_of(identity.key_of(messages['s:3'].sender)).startswith('群友 ')
    assert SECRET not in repr(identity) + repr(messages)
    avatars = dict(archive.report_avatars(export, identity.senders))
    assert avatars.keys() == {identity.key_of(messages[f's:{BIG_ID}'].sender)}
    assert next(iter(avatars.values()))[8:12] == b'WEBP'
    with Corpus(corpus_path(root, reference['corpusId']), readonly=True) as store:
        counts = Counter(dict(store.db.execute('SELECT disposition, count(*) FROM wechat_rows GROUP BY disposition')))
        assert counts == {'added': 17, 'duplicates': 1, 'conflicts': 1, 'unplaced': 1}
        physical = sorted((raw['shard'], raw['rowid'], raw['columns']['server_id'])
                          for raw in [archive.read_raw(store, key.hex()) for key, in
                                      store.db.execute('SELECT row_key FROM wechat_rows')])
        expected = [(shard.id, local, server) for shard in snapshot.shards if shard.id != 'empty'
                    for local, server in _selected_ids(shard.path)]
        assert physical == sorted(expected)
        assert store.db.execute('SELECT value FROM wechat_names WHERE field=?', ('contactRemark',)).fetchone()[0] == SECRET
        assets = store.path.parent / 'wechat-media'
        assert sorted(p.read_bytes() for p in assets.glob('*.bin')) == sorted(
            (snapshot.path.parent / name).read_bytes() for name in ('broken.bin', 'thumb.png', 'fixture.txt', 'avatar.png'))
    repeat = archive.acquire(root, snapshot, group, START, END, coverage)
    assert repeat['dataset'] == reference
    assert (repeat['added'], repeat['duplicates'], repeat['conflicts']) == (0, 18, 1)
    assert before == {p: sha256(p.read_bytes()).digest() for p in snapshot.path.parent.iterdir()}


def _selected_ids(path):
    with closing(sqlite3.connect(path)) as db:
        return db.execute(f'SELECT local_id,server_id FROM "{TABLE}" WHERE create_time<=? OR create_time IS NULL',
                          (END,)).fetchall()


def test_cancel_resume_and_incremental_name_observation(prepared, monkeypatch):
    snapshot, group, root = prepared
    monkeypatch.setattr(archive, 'BATCH_ROWS', 2)
    coverage = archive.preview(snapshot, group, START, END)
    cancelled = False

    def progress(phase, count):
        nonlocal cancelled
        if phase == 'archive' and count > 3:
            cancelled = True

    with pytest.raises(InterruptedError):
        archive.acquire(root, snapshot, group, START, END, coverage, progress=progress, stopped=lambda: cancelled)
    result = archive.acquire(root, snapshot, group, START, END, coverage)
    assert result['added'] == 13 and result['duplicates'] == 5
    day_one = result['dataset']
    spec = json.loads(snapshot.path.read_text(encoding='utf-8'))
    spec['observedAt'] = '2026-01-06T12:00:00+08:00'
    spec['groups'][0]['members']['test_a']['groupNickname']['value'] = '更新时观测到的群昵称'
    snapshot.path.write_text(json.dumps(spec), encoding='utf-8')
    new_snapshot = load(snapshot.path)
    new_group = new_snapshot.group(GROUP)
    second = archive.preview(new_snapshot, new_group, END + 1, END + 86400)
    increment = archive.acquire(root, new_snapshot, new_group, END + 1, END + 86400, second)
    assert increment['added'] == 1 and increment['archived'] == 1
    complete = archive.preview(new_snapshot, new_group, START, END + 86400)
    new_archive = archive.acquire(root, new_snapshot, new_group, START, END + 86400, complete)
    original = open_export(root, day_one)
    current = open_export(root, new_archive['dataset'])
    assert len(original.messages) == 17 and len(current.messages) == 18
    assert original.messages[0].sender.group_card == '同名'
    assert current.messages[0].sender.group_card == '更新时观测到的群昵称'


def test_source_rejects_changes_and_live_sidecars(prepared):
    snapshot, group, root = prepared
    coverage = archive.preview(snapshot, group, START, END)
    snapshot.path.write_bytes(snapshot.path.read_bytes() + b'\n')
    with pytest.raises(SnapshotError, match='变化'):
        archive.acquire(root, snapshot, group, START, END, coverage)
    snapshot.path.with_name('first.db-wal').touch()
    with pytest.raises(SnapshotError, match='SQLite 日志'):
        load(snapshot.path)
