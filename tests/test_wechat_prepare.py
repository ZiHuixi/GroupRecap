"""Narrowing a live account down to one group, one window and its speakers' avatars."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import md5
from io import BytesIO
import json
from pathlib import Path
import sqlite3

import pytest
from PIL import Image

from app.wechat import native
from app.wechat.source import FORMAT, Group, SnapshotError, load

GROUP = 'fixture@chatroom'
OTHER = 'other@chatroom'
TABLE = Group(GROUP, '', ()).table
OTHER_TABLE = Group(OTHER, '', ()).table
TZ = timezone(timedelta(hours=8))
START = int(datetime(2026, 1, 1, tzinfo=TZ).timestamp())
END = START + 86399


def _shard(path, table, rows, names):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('CREATE TABLE Name2Id(user_name TEXT PRIMARY KEY, is_session INTEGER)')
        db.executemany('INSERT INTO Name2Id(rowid, user_name) VALUES(?,?)',
                       ((index + 1, name) for index, name in enumerate(names)))
        db.execute(f'''CREATE TABLE "{table}"(local_id INTEGER PRIMARY KEY, server_id INTEGER,
            local_type INTEGER, sort_seq INTEGER, real_sender_id INTEGER, create_time INTEGER,
            message_content, source, packed_info_data BLOB)''')
        db.executemany(f'''INSERT INTO "{table}"(server_id,local_type,sort_seq,real_sender_id,create_time,
            message_content) VALUES(?,?,?,?,?,?)''', rows)


def _png(color):
    buffer = BytesIO()
    Image.new('RGB', (48, 48), color).save(buffer, format='PNG')
    return buffer.getvalue()


def _account(folder, *, head_image=True, head_columns=('username', 'image_buffer')):
    storage = folder / 'db_storage'
    _shard(storage / 'message' / 'message_0.db', TABLE, [
        (1, 1, 1, 1, START + 60, '范围内'),
        (2, 1, 2, 2, START + 120, '范围内第二条'),
        (3, 1, 3, 1, END + 86400, '范围外'),
        (4, 1, 4, 2, None, '没有时间'),
    ], ['test_a', 'test_b'])
    # A shard without this group's table must still be listed, as an empty placeholder.
    _shard(storage / 'message' / 'message_1.db', OTHER_TABLE, [
        (9, 1, 9, 1, START + 60, '别的群'),
    ], ['test_a'])
    if head_image:
        path = storage / 'head_image' / 'head_image.db'
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(f'CREATE TABLE head_image({",".join(head_columns)})')
            if 'image_buffer' in head_columns:
                db.executemany('INSERT INTO head_image(username, image_buffer) VALUES(?,?)',
                               [('test_a', _png('blue')), ('test_b', _png('red')),
                                ('test_c', _png('green')), ('test_d', b'not an image')])
    return folder


def _selection(account):
    return dict(account=str(account), keys={}, archiveKey='synthetic-alias',
                wechatVersion='4.2.0.53', observedAt='2026-01-05T12:00:00+08:00',
                groups=[dict(id=GROUP, name='合成微信测试群', members={'test_a': {}}),
                        dict(id=OTHER, name='别的群', members={})])


@pytest.fixture
def scoped(tmp_path):
    account = _account(tmp_path / 'account')
    info = native.prepare(_selection(account), GROUP, tmp_path / 'scoped', start=START, end=END)
    return account, info


def test_prepare_keeps_only_the_group_and_the_window(scoped):
    _, info = scoped
    spec = json.loads((Path(info['manifest'])).read_text(encoding='utf-8'))
    assert spec['format'] == FORMAT
    assert spec['scope'] == {'start': START, 'end': END}
    assert [group['id'] for group in spec['groups']] == [GROUP]
    assert [shard['id'] for shard in spec['shards']] == ['message-0', 'message-1']
    with closing(sqlite3.connect(Path(info['manifest']).parent / 'message-0.db')) as db:
        rows = db.execute(f'SELECT server_id, create_time, message_content FROM "{TABLE}" ORDER BY rowid').fetchall()
    # The out-of-window row is gone; the row without a usable time is kept.
    assert [row[0] for row in rows] == [1, 2, 4]
    with closing(sqlite3.connect(Path(info['manifest']).parent / 'message-1.db')) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert tables == {'Name2Id'}


def test_prepare_declares_avatars_for_the_speakers_only(scoped):
    _, info = scoped
    snapshot = load(info['manifest'])
    group = snapshot.group(GROUP)
    assert info['avatars'] == 2
    assert sorted(member for member, *_ in group.avatars) == ['test_a', 'test_b']
    assert {source for _, source, _, _ in group.avatars} == {native.AVATAR_SOURCE}
    for _, _, path, stamp in group.avatars:
        assert path.is_file() and stamp is not None


def test_scoped_snapshot_refuses_a_wider_range(scoped):
    _, info = scoped
    snapshot = load(info['manifest'])
    group = snapshot.group(GROUP)
    from app.wechat.archive import preview

    coverage = preview(snapshot, group, START, END)
    assert coverage['read'] == 3 and coverage['absentShards'] == 1
    with pytest.raises(SnapshotError, match='重新提取'):
        preview(snapshot, group, START, END + 86400 * 30)


def test_avatars_degrade_without_changing_the_read(tmp_path):
    account = _account(tmp_path / 'account', head_image=False)
    info = native.prepare(_selection(account), GROUP, tmp_path / 'scoped', start=START, end=END)
    assert info['avatars'] == 0
    assert 'avatars' not in json.loads(Path(info['manifest']).read_text(encoding='utf-8'))['groups'][0]

    account = _account(tmp_path / 'account2', head_columns=('username', 'something_else'))
    info = native.prepare(_selection(account), GROUP, tmp_path / 'scoped2', start=START, end=END)
    assert info['avatars'] == 0
    assert load(info['manifest']).group(GROUP).avatars == ()


def test_prepare_without_a_window_keeps_the_whole_group(tmp_path):
    account = _account(tmp_path / 'account')
    info = native.prepare(_selection(account), GROUP, tmp_path / 'scoped')
    spec = json.loads(Path(info['manifest']).read_text(encoding='utf-8'))
    assert 'scope' not in spec
    snapshot = load(info['manifest'])
    from app.wechat.archive import preview

    assert preview(snapshot, snapshot.group(GROUP), START, END + 86400 * 30)['read'] == 4


def test_prepare_rejects_a_group_outside_the_session(tmp_path):
    account = _account(tmp_path / 'account')
    with pytest.raises(native.ConnectError, match='不在当前微信会话'):
        native.prepare(_selection(account), 'missing@chatroom', tmp_path / 'scoped', start=START, end=END)
    assert not (tmp_path / 'scoped').exists()


def test_table_name_matches_the_source_contract():
    assert TABLE == 'Msg_' + md5(GROUP.encode(), usedforsecurity=False).hexdigest()
