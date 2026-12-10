"""Synthetic coverage for reading a live Windows WeChat client.

The key recovery step needs a running client, so it stays out of the test suite.
Everything around it is exercised here: SQLCipher page handling, WAL merging,
account discovery and the manifest the workbench consumes.
"""
from __future__ import annotations

from contextlib import closing
from collections import Counter
import hashlib
import hmac as hmac_module
from hashlib import md5
import sqlite3
import struct
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from app.wechat import cipher, discovery, keystore, native
from app.wechat.source import SnapshotError, load

KEY = bytes(range(32))
SALT = bytes(range(16))
GROUP_ID = 'room@chatroom'
TABLE = 'Msg_' + md5(GROUP_ID.encode(), usedforsecurity=False).hexdigest()
START = 1767225600


def _mac_key(key, salt):
    return hashlib.pbkdf2_hmac('sha512', key, bytes(b ^ 0x3A for b in salt), 2, dklen=32)


def _encrypt_page(key, salt, number, body):
    """Build one SQLCipher page: encrypted payload, then IV and per-page HMAC.

    The MAC covers the ciphertext plus the IV, and the reserve holds IV + MAC.
    Page 1 stores the salt ahead of the ciphertext; other pages start at offset 0.
    `body` is the plaintext that occupies the payload area of the page.
    """
    iv = bytes((value + number) % 256 for value in range(16))
    encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    payload = encryptor.update(body) + encryptor.finalize()
    prefix = salt if number == 1 else b''
    mac = hmac_module.new(_mac_key(key, salt), payload + iv, hashlib.sha512)
    mac.update(struct.pack('<I', number))
    return prefix + payload + iv + mac.digest()


def _plaintext_database(path, rows=3, table=TABLE):
    """A real SQLite database laid out with the 80 byte reserve WeChat uses.

    Patching the reserved-bytes header alone leaves the pages inconsistent, so the
    file is rewritten by VACUUM afterwards.
    """
    db = sqlite3.connect(path)
    try:
        with db:
            db.execute('PRAGMA page_size=4096')
            db.execute('PRAGMA journal_mode=OFF')
            db.execute('CREATE TABLE Name2Id(user_name TEXT PRIMARY KEY, is_session INTEGER)')
            db.execute("INSERT INTO Name2Id(user_name) VALUES('test_a')")
            db.execute(f'''CREATE TABLE "{table}"(local_id INTEGER PRIMARY KEY, server_id INTEGER,
                local_type INTEGER, sort_seq INTEGER, real_sender_id INTEGER, create_time INTEGER,
                message_content TEXT, compress_content TEXT, source TEXT, packed_info_data BLOB)''')
            db.executemany(f'''INSERT INTO "{table}"(server_id,local_type,sort_seq,real_sender_id,
                create_time,message_content,source) VALUES(?,?,?,?,?,?,?)''',
                ((index + 1, 1, index + 1, 1, START + index, f'合成消息 {index}', None)
                 for index in range(rows)))
    finally:
        db.close()
    data = bytearray(path.read_bytes())
    data[20] = cipher.RESERVE_SIZE
    path.write_bytes(bytes(data))
    db = sqlite3.connect(path)
    try:
        db.execute('VACUUM')
        db.commit()
    finally:
        db.close()
    return path.read_bytes()


def _encrypted_database(path, *, wal=False):
    plain_path = path.with_name(path.name + '.plain')
    plain = _plaintext_database(plain_path)
    plain_path.unlink()
    usable = cipher.PAGE_SIZE - cipher.RESERVE_SIZE
    total = len(plain) // cipher.PAGE_SIZE
    out = bytearray()
    for number in range(1, total + 1):
        page = plain[(number - 1) * cipher.PAGE_SIZE:number * cipher.PAGE_SIZE]
        # The decryptor re-adds the 16 byte SQLite header to page 1, so the payload
        # there starts after it; every other page encrypts its whole usable area.
        body = page[cipher.SALT_SIZE:usable] if number == 1 else page[:usable]
        out += _encrypt_page(KEY, SALT, number, body)
    path.write_bytes(bytes(out))
    if wal:
        _write_wal(path, plain)
    return path


def _write_wal(path, plain):
    """A one-frame committed WAL that rewrites page 2.

    A frame header is 24 bytes: page number, database size in pages at commit, the
    two salts and two checksums. The size must match the real page count or the
    merge would truncate the output.
    """
    usable = cipher.PAGE_SIZE - cipher.RESERVE_SIZE
    page = _encrypt_page(KEY, SALT, 2, plain[cipher.PAGE_SIZE:cipher.PAGE_SIZE + usable])
    salts = (0x11223344, 0x55667788)
    header = struct.pack('>IIIIIIII', 0x377F0682, 3007000, cipher.PAGE_SIZE, 0, salts[0], salts[1], 0, 0)
    commit = len(plain) // cipher.PAGE_SIZE
    frame = struct.pack('>IIIIII', 2, commit, salts[0], salts[1], 0, 0) + page
    Path(str(path) + '-wal').write_bytes(header + frame)


def test_key_verification_rejects_wrong_key(tmp_path):
    path = _encrypted_database(tmp_path / 'enc.db')
    page = path.read_bytes()[:cipher.PAGE_SIZE]
    assert cipher.is_encrypted(page)
    assert cipher.verify_key(KEY, page)
    assert not cipher.verify_key(bytes(32), page)
    assert not cipher.verify_key(KEY, page[:100])


def test_decrypt_produces_readable_standalone_copy(tmp_path):
    source = _encrypted_database(tmp_path / 'enc.db')
    target = tmp_path / 'out' / 'plain.db'
    pages, frames = cipher.decrypt_database(source, target, KEY)
    assert pages > 0 and frames == 0
    assert cipher.readable(target)
    # The workbench refuses shards that still carry SQLite sidecars.
    for suffix in ('-wal', '-shm', '-journal'):
        assert not Path(str(target) + suffix).exists()
    with closing(sqlite3.connect(target.as_uri() + '?mode=ro', uri=True)) as db:
        assert db.execute(f'SELECT count(*) FROM "{TABLE}"').fetchone()[0] == 3
        assert db.execute('SELECT user_name FROM Name2Id').fetchone()[0] == 'test_a'


def test_decrypt_rejects_mismatched_key(tmp_path):
    source = _encrypted_database(tmp_path / 'enc.db')
    with pytest.raises(cipher.DecryptError):
        cipher.decrypt_database(source, tmp_path / 'plain.db', bytes(32))


def test_decrypt_merges_committed_wal_frames(tmp_path):
    source = _encrypted_database(tmp_path / 'enc.db', wal=True)
    target = tmp_path / 'plain.db'
    _pages, frames = cipher.decrypt_database(source, target, KEY)
    assert frames == 1
    assert cipher.readable(target)


def test_readable_rejects_garbage(tmp_path):
    broken = tmp_path / 'broken.db'
    broken.write_bytes(b'not a database' * 512)
    assert not cipher.readable(broken)


def test_discovery_resolves_account_shapes(tmp_path):
    account = tmp_path / 'wxid_sample_ab12'
    storage = account / 'db_storage'
    for rel in discovery.REQUIRED_DATABASES:
        (storage / rel).parent.mkdir(parents=True, exist_ok=True)
        (storage / rel).write_bytes(b'')
    (storage / 'message' / 'message_1.db').write_bytes(b'')
    (storage / 'message' / 'biz_message_0.db').write_bytes(b'')
    (storage / 'message' / 'media_0.db').write_bytes(b'')
    for candidate in (tmp_path, account, storage, storage / 'message'):
        assert discovery.resolve(str(candidate)) == account
    assert discovery.account_wxid(account.name) == 'wxid_sample'
    # Only plain message shards are in scope.
    assert [path.name for path in discovery.message_shards(account)] == ['message_0.db', 'message_1.db']


def test_discovery_rejects_unusable_directories(tmp_path):
    install = tmp_path / 'install'
    install.mkdir()
    (install / 'Weixin.exe').write_bytes(b'')
    with pytest.raises(discovery.DiscoveryError, match='安装目录'):
        discovery.resolve(str(install))
    legacy = tmp_path / 'legacy'
    (legacy / 'Msg').mkdir(parents=True)
    with pytest.raises(discovery.DiscoveryError, match='3.x'):
        discovery.resolve(str(legacy))
    empty = tmp_path / 'empty'
    empty.mkdir()
    with pytest.raises(discovery.DiscoveryError, match='db_storage'):
        discovery.resolve(str(empty))


def _contact_database(path, *, cards=b''):
    with sqlite3.connect(path) as db, db:
        db.execute('CREATE TABLE chat_room(id INTEGER PRIMARY KEY, username TEXT, owner TEXT, ext_buffer BLOB)')
        db.execute('CREATE TABLE chatroom_member(room_id INTEGER, member_id INTEGER)')
        db.execute('CREATE TABLE contact(id INTEGER PRIMARY KEY, username TEXT, nick_name TEXT, remark TEXT)')
        db.execute("INSERT INTO chat_room VALUES(7, 'room@chatroom', 'test_a', ?)", (cards,))
        db.executemany('INSERT INTO chatroom_member VALUES(7, ?)', ((1,), (2,)))
        db.executemany('INSERT INTO contact VALUES(?,?,?,?)',
                       ((1, 'test_a', '甲', '私密备注'), (2, 'test_b', '乙', ''),
                        (3, 'room@chatroom', '测试群', '')))


def _session_database(path):
    with sqlite3.connect(path) as db, db:
        db.execute('CREATE TABLE SessionTable(username TEXT, sort_timestamp INTEGER)')
        db.executemany('INSERT INTO SessionTable VALUES(?,?)',
                       (('room@chatroom', 200), ('friend', 300)))


def test_groups_resolve_members_and_observed_names(tmp_path):
    session, contacts = tmp_path / 'session.db', tmp_path / 'contact.db'
    _session_database(session)
    _contact_database(contacts)
    groups = native._groups(session, contacts)
    assert [group['id'] for group in groups] == ['room@chatroom']
    assert groups[0]['name'] == '测试群'
    # Both nickname fields are observed, and the private remark never is.
    assert groups[0]['members']['test_a'] == {
        'wechatNickname': {'value': '甲', 'source': '联系人昵称字段'}}
    assert 'contactRemark' not in groups[0]['members']['test_a']


def test_group_cards_parse_from_room_buffer(tmp_path):
    contacts = tmp_path / 'contact.db'
    # Protobuf lengths are byte counts, not character counts.
    name, card = b'test_a', '群内名片'.encode()
    entry = b'\x0a' + bytes([len(name)]) + name + b'\x12' + bytes([len(card)]) + card
    _contact_database(contacts, cards=b'\x0a' + bytes([len(entry)]) + entry)
    assert native._group_cards(contacts) == {'room@chatroom': {'test_a': '群内名片'}}
    session = tmp_path / 'session.db'
    _session_database(session)
    groups = native._groups(session, contacts)
    assert groups[0]['members']['test_a']['groupNickname'] == {'value': '群内名片', 'source': '群成员资料'}


def test_group_cards_tolerate_damaged_buffer(tmp_path):
    contacts = tmp_path / 'contact.db'
    _contact_database(contacts, cards=b'\x0a\xff\xff\xff\xff')
    assert native._group_cards(contacts) == {}


def test_connect_reports_missing_client(tmp_path, monkeypatch):
    monkeypatch.setattr(discovery, 'resolve', lambda folder: tmp_path)
    monkeypatch.setattr(discovery, 'install_version', lambda: '4.2.0.53')
    monkeypatch.setattr(native, '_salts', lambda account: {'00' * 16: b'x' * 4096})

    class Failing:
        def __init__(self, salts, *, stopped=lambda: False):
            pass

        def recover(self):
            raise native.KeyRecoveryError('未检测到正在运行的微信，请先启动并登录微信')

    monkeypatch.setattr(native, 'KeyRecoverer', Failing)
    with pytest.raises(SnapshotError, match='微信'):
        native.connect(str(tmp_path), tmp_path / 'live')


def test_connect_rejects_unsupported_version(tmp_path, monkeypatch):
    monkeypatch.setattr(discovery, 'resolve', lambda folder: tmp_path)
    monkeypatch.setattr(discovery, 'install_version', lambda: '3.9.10.19')
    with pytest.raises(SnapshotError, match='4.x'):
        native.connect(str(tmp_path), tmp_path / 'live')


def _live_account(tmp_path, *, shards=('message_0.db',)):
    """An account directory whose message shards are real encrypted databases."""
    account = tmp_path / 'wxid_live_c056'
    storage = account / 'db_storage'
    (storage / 'message').mkdir(parents=True)
    for rel in discovery.REQUIRED_DATABASES:
        (storage / rel).parent.mkdir(parents=True, exist_ok=True)
        (storage / rel).write_bytes(b'')
    _session_database(storage / 'session' / 'session.db')
    _contact_database(storage / 'contact' / 'contact.db')
    for name in shards:
        _encrypted_database(storage / 'message' / name)
    return account


def _patch_client(monkeypatch, account):
    monkeypatch.setattr(discovery, 'resolve', lambda folder: account)
    monkeypatch.setattr(discovery, 'install_version', lambda: '4.2.0.53')
    monkeypatch.setattr(native, '_salts', lambda folder: {SALT.hex(): (account / 'db_storage' / 'message'
                                                                     / 'message_0.db').read_bytes()[:4096]})

    class Recovered:
        def __init__(self, salts, *, stopped=lambda: False):
            pass

        def recover(self):
            return {SALT.hex(): KEY}

    monkeypatch.setattr(native, 'KeyRecoverer', Recovered)


def test_connect_lists_groups_without_touching_message_shards(tmp_path, monkeypatch):
    """Listing groups must not put any message plaintext on disk."""
    account = _live_account(tmp_path, shards=('message_0.db', 'message_1.db'))
    _patch_client(monkeypatch, account)
    selection = native.connect(str(tmp_path), tmp_path / 'live')
    assert selection['wechatVersion'] == '4.2.0.53'
    assert selection['archiveKey'] == 'wxid_live'
    assert [group['id'] for group in selection['groups']] == ['room@chatroom']
    # Session and contact copies served discovery only and must not linger.
    assert not (tmp_path / 'live' / 'session.db').exists()
    assert not (tmp_path / 'live' / 'contact.db').exists()
    # No message shard was decrypted at all.
    assert list((tmp_path / 'live').glob('*.db')) == []


def test_prepare_scopes_shards_to_one_group(tmp_path, monkeypatch):
    """The prepared manifest must satisfy the unchanged snapshot loader."""
    account = _live_account(tmp_path, shards=('message_0.db', 'message_1.db'))
    _patch_client(monkeypatch, account)
    selection = native.connect(str(tmp_path), tmp_path / 'live')
    info = native.prepare(selection, 'room@chatroom', tmp_path / 'scoped')
    snapshot = load(info['manifest'])
    assert snapshot.version == '4.2.0.53'
    assert [group.id for group in snapshot.groups] == ['room@chatroom']
    # Every shard stays listed so the archive can count the ones without the group.
    assert [shard.id for shard in snapshot.shards] == ['message-0', 'message-1']
    for shard in snapshot.shards:
        with closing(sqlite3.connect(shard.path.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
            names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        # Only the group's own table and its sender map survive.
        assert names <= {snapshot.groups[0].table, 'Name2Id', 'sqlite_sequence'}
    # Scratch copies of whole shards must not remain.
    assert not (tmp_path / 'scoped' / 'scratch').exists()


def test_prepare_keeps_every_row_and_type(tmp_path, monkeypatch):
    """Scoping must not drop rows, change column types, or lose sender mappings."""
    account = _live_account(tmp_path)
    _patch_client(monkeypatch, account)
    selection = native.connect(str(tmp_path), tmp_path / 'live')
    table = TABLE
    source = account / 'db_storage' / 'message' / 'message_0.db'
    whole = tmp_path / 'whole.db'
    cipher.decrypt_database(source, whole, KEY)
    info = native.prepare(selection, 'room@chatroom', tmp_path / 'scoped')
    scoped = Path(info['manifest']).parent / 'message-0.db'

    def digest(path):
        with closing(sqlite3.connect(Path(path).as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
            db.row_factory = sqlite3.Row
            columns = [row['name'] for row in db.execute(f'PRAGMA table_xinfo("{table}")')
                       if row['hidden'] in (0, 1)]
            select = ','.join(f'typeof("{name}") || ":" || quote("{name}")' for name in columns)
            rows = db.execute(f'SELECT rowid, {select} FROM "{table}" ORDER BY rowid').fetchall()
            senders = {row[0] for row in db.execute(f'SELECT DISTINCT real_sender_id FROM "{table}"')}
            mapped = {row[0] for row in db.execute('SELECT rowid FROM Name2Id')}
            return hashlib.sha256(repr([tuple(row) for row in rows]).encode()).hexdigest(), senders <= mapped

    expected, _ = digest(whole)
    actual, covered = digest(scoped)
    assert actual == expected
    assert covered


def test_prepare_rejects_group_outside_session(tmp_path, monkeypatch):
    account = _live_account(tmp_path)
    _patch_client(monkeypatch, account)
    selection = native.connect(str(tmp_path), tmp_path / 'live')
    with pytest.raises(SnapshotError, match='不在'):
        native.prepare(selection, 'other@chatroom', tmp_path / 'scoped')
    assert not (tmp_path / 'scoped').exists()


def test_connect_cleans_up_after_failure(tmp_path, monkeypatch):
    account = _live_account(tmp_path)
    monkeypatch.setattr(discovery, 'resolve', lambda folder: account)
    monkeypatch.setattr(discovery, 'install_version', lambda: '4.2.0.53')
    monkeypatch.setattr(native, '_salts', lambda folder: {SALT.hex(): b'x' * 4096})

    class WrongKey:
        def __init__(self, salts, *, stopped=lambda: False):
            pass

        def recover(self):
            return {SALT.hex(): bytes(32)}

    monkeypatch.setattr(native, 'KeyRecoverer', WrongKey)
    # The session copy is plaintext, so the wrong key only surfaces when the group
    # listing runs. Whatever fails, no partial output may survive.
    monkeypatch.setattr(native, '_groups', lambda session, contacts: (_ for _ in ()).throw(
        native.ConnectError('无法读取微信会话列表')))
    with pytest.raises(SnapshotError):
        native.connect(str(tmp_path), tmp_path / 'live')
    assert not (tmp_path / 'live').exists()


def test_keystore_round_trips_only_verified_keys(tmp_path):
    store = keystore.Keystore(tmp_path / 'keys.bin')
    page = _encrypted_database(tmp_path / 'enc.db').read_bytes()[:cipher.PAGE_SIZE]
    salts = {SALT.hex(): page}
    assert store.load(salts) == {}
    assert store.save({SALT.hex(): KEY}) == 1
    assert store.exists()
    assert store.load(salts) == {SALT.hex(): KEY}
    # Nothing readable on disk.
    assert KEY.hex().encode() not in (tmp_path / 'keys.bin').read_bytes()


def test_keystore_drops_rotated_keys(tmp_path):
    """WeChat rotates keys, so a stored key that no longer verifies must be ignored."""
    store = keystore.Keystore(tmp_path / 'keys.bin')
    page = _encrypted_database(tmp_path / 'enc.db').read_bytes()[:cipher.PAGE_SIZE]
    store.save({SALT.hex(): KEY})
    rotated = bytearray(page)
    rotated[200] ^= 0xFF
    assert store.load({SALT.hex(): bytes(rotated)}) == {}


def test_keystore_survives_unreadable_file(tmp_path):
    """A file from another machine or user must fall back silently, never raise."""
    store = keystore.Keystore(tmp_path / 'keys.bin')
    store.path.write_bytes(b'not our blob')
    assert store.load({SALT.hex(): b'x' * cipher.PAGE_SIZE}) == {}
    store.path.write_bytes(keystore.protect(b'{"format": 99}'))
    assert store.load({SALT.hex(): b'x' * cipher.PAGE_SIZE}) == {}


def test_keystore_clear_and_missing_file(tmp_path):
    store = keystore.Keystore(tmp_path / 'keys.bin')
    assert store.load({}) == {}
    assert store.clear() is True
    store.save({SALT.hex(): KEY})
    assert store.clear() is True
    assert not store.exists()


def test_keystore_round_trips_only_verified_keys(tmp_path):
    store = keystore.Keystore(tmp_path / 'keys.bin')
    page = _encrypted_database(tmp_path / 'enc.db').read_bytes()[:cipher.PAGE_SIZE]
    salts = {SALT.hex(): page}
    assert store.load(salts) == {}
    assert store.save({SALT.hex(): KEY}) == 1
    assert store.exists()
    assert store.load(salts) == {SALT.hex(): KEY}
    # Nothing readable on disk.
    assert KEY.hex().encode() not in (tmp_path / 'keys.bin').read_bytes()


def test_keystore_drops_rotated_keys(tmp_path):
    """WeChat rotates keys, so a stored key that no longer verifies must be ignored."""
    store = keystore.Keystore(tmp_path / 'keys.bin')
    page = _encrypted_database(tmp_path / 'enc.db').read_bytes()[:cipher.PAGE_SIZE]
    store.save({SALT.hex(): KEY})
    rotated = bytearray(page)
    rotated[200] ^= 0xFF
    assert store.load({SALT.hex(): bytes(rotated)}) == {}


def test_keystore_survives_unreadable_file(tmp_path):
    """A file from another machine or user must fall back silently, never raise."""
    store = keystore.Keystore(tmp_path / 'keys.bin')
    store.path.write_bytes(b'not our blob')
    assert store.load({SALT.hex(): b'x' * cipher.PAGE_SIZE}) == {}
    store.path.write_bytes(keystore.protect(b'{"format": 99}'))
    assert store.load({SALT.hex(): b'x' * cipher.PAGE_SIZE}) == {}


def test_keystore_clear_and_missing_file(tmp_path):
    store = keystore.Keystore(tmp_path / 'keys.bin')
    assert store.load({}) == {}
    assert store.clear() is True
    store.save({SALT.hex(): KEY})
    assert store.clear() is True
    assert not store.exists()


def test_media_duration_converts_wechat_units():
    """WeChat states voice length in milliseconds and video length in seconds."""
    from app.wechat.projection import _duration

    assert _duration({'voicelength': '7889'}) == 8
    assert _duration({'voicelength': '1000'}) == 1
    # Anything under a second still counts, so a short clip is not dropped.
    assert _duration({'voicelength': '500'}) == 1
    assert _duration({'voicelength': '1'}) == 1
    assert _duration({'voicelength': '0'}) == 0
    assert _duration({'playlength': '16'}) == 16
    # Voice length wins when a message carries both.
    assert _duration({'voicelength': '2000', 'playlength': '99'}) == 2
    assert _duration({}) == 0


def test_voice_resource_carries_duration():
    from xml.etree import ElementTree

    from app.wechat.projection import _media

    node = ElementTree.fromstring('<voicemsg voicelength="7889" length="13823" />')
    detail, resource = _media('audio', node, Counter())
    assert resource.kind == 'audio'
    assert resource.duration == 8
    assert resource.size == 13823
    assert detail['status'] == 'metadataOnly'


def test_media_duration_converts_wechat_units():
    """WeChat states voice length in milliseconds and video length in seconds."""
    from app.wechat.projection import _duration

    assert _duration({'voicelength': '7889'}) == 8
    assert _duration({'voicelength': '1000'}) == 1
    # Anything under a second still counts, so a short clip is not dropped.
    assert _duration({'voicelength': '500'}) == 1
    assert _duration({'voicelength': '1'}) == 1
    assert _duration({'voicelength': '0'}) == 0
    assert _duration({'playlength': '16'}) == 16
    # Voice length wins when a message carries both.
    assert _duration({'voicelength': '2000', 'playlength': '99'}) == 2
    assert _duration({}) == 0


def test_voice_resource_carries_duration():
    from xml.etree import ElementTree

    from app.wechat.projection import _media

    node = ElementTree.fromstring('<voicemsg voicelength="7889" length="13823" />')
    detail, resource = _media('audio', node, Counter())
    assert resource.kind == 'audio'
    assert resource.duration == 8
    assert resource.size == 13823
    assert detail['status'] == 'metadataOnly'
