"""Turn a running, logged-in Windows WeChat client into a GroupRecap snapshot.

The workbench already accepts a manifest of readable SQLite shards. This module
produces one directly from the client: locate the account, recover the database
keys from the running process, decrypt the session, contact and message databases
into standalone plaintext copies, then describe the groups found there.

The client keeps writing while we read, so every input is snapshotted first and the
output directory is rebuilt from scratch on each connection.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import md5
import json
from pathlib import Path
import re
import shutil
import sqlite3
from contextlib import closing

from . import cipher, discovery, keystore as keystore_module
from .cipher import DecryptError, decrypt_database, is_encrypted, readable
from .keys import KeyRecoverer, KeyRecoveryError
from .source import FORMAT, SnapshotError

TZ = timezone.utc
SHARD_ID = re.compile(r'message_(\d+)\.db\Z')
MAX_GROUPS = 1000
NICKNAME_FIELDS = ('groupNickname', 'wechatNickname')
NAME_SOURCES = {'groupNickname': '群成员资料', 'wechatNickname': '联系人昵称字段'}


class ConnectError(SnapshotError):
    """Raised when the live client cannot be turned into a readable snapshot."""


def _salts(account):
    """First page of every encrypted database under an account, keyed by salt."""
    storage = Path(account) / discovery.DB_STORAGE
    found = {}
    for path in sorted(storage.rglob('*.db')):
        try:
            if path.stat().st_size < 4096:
                continue
            with path.open('rb') as handle:
                page = handle.read(4096)
        except OSError:
            continue
        if is_encrypted(page):
            found.setdefault(page[:16].hex(), page)
    return found


def _key_for(path, keys):
    try:
        with path.open('rb') as handle:
            page = handle.read(4096)
    except OSError:
        raise ConnectError('无法读取微信数据库文件，请确认微信仍在运行') from None
    if not is_encrypted(page):
        return None  # Already a plaintext SQLite file.
    key = keys.get(page[:16].hex())
    if key is None:
        raise ConnectError('缺少该数据库的密钥，请重新连接微信')
    return key


def _decrypt(path, target, keys, *, stopped):
    key = _key_for(path, keys)
    target.parent.mkdir(parents=True, exist_ok=True)
    if key is None:
        shutil.copy2(path, target)
        return
    try:
        decrypt_database(path, target, key, stopped=stopped)
    except DecryptError as error:
        raise ConnectError(str(error)) from None
    except OSError:
        raise ConnectError('解密微信数据库失败，请确认磁盘空间充足后重试') from None
    if not readable(target):
        raise ConnectError('解密结果未通过完整性检查，请重新连接微信')


def _open(path):
    db = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro&immutable=1', uri=True)
    db.row_factory = sqlite3.Row
    db.text_factory = lambda value: value.decode('utf-8', errors='surrogateescape')
    return closing(db)


def _text(value, limit=512):
    return value.strip() if isinstance(value, str) and 0 < len(value.strip()) <= limit else ''


def _room_members(contacts):
    """Map a chat room username to its member usernames.

    `chatroom_member.room_id` is the numeric `chat_room.id`, and `member_id` is the
    numeric `contact.id`, so both sides need resolving to stable usernames.
    """
    rooms = {}
    try:
        with _open(contacts) as db:
            room_ids = {row[0]: row[1] for row in db.execute('SELECT id, username FROM chat_room')
                        if isinstance(row[1], str) and row[1]}
            member_ids = {row[0]: row[1] for row in db.execute('SELECT id, username FROM contact')
                          if isinstance(row[1], str) and row[1]}
            for room, member in db.execute('SELECT room_id, member_id FROM chatroom_member'):
                username = room_ids.get(room)
                if username and (member := member_ids.get(member)):
                    rooms.setdefault(username, []).append(member)
    except sqlite3.Error:
        return rooms
    return rooms


def _varint(data, offset):
    value = shift = 0
    while offset < len(data):
        byte = data[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, offset
        shift += 7
        if shift > 63:
            raise ValueError
    raise ValueError


def _group_cards(contacts):
    """Group cards per room, parsed from the protobuf in `chat_room.ext_buffer`.

    Each member entry is a length-delimited record: field 1 is the member username
    and field 2 is the display name shown inside that room.
    """
    cards = {}
    try:
        with _open(contacts) as db:
            rows = db.execute('SELECT username, ext_buffer FROM chat_room').fetchall()
    except sqlite3.Error:
        return cards
    for row in rows:
        room, blob = row[0], row[1]
        if not isinstance(room, str) or not isinstance(blob, bytes) or len(blob) > 4 * 1024 * 1024:
            continue
        members = {}
        offset = 0
        try:
            while offset < len(blob):
                tag, offset = _varint(blob, offset)
                if tag >> 3 != 1 or tag & 0x07 != 2:
                    break
                size, offset = _varint(blob, offset)
                if not 0 < size <= len(blob) - offset:
                    break
                entry, offset = blob[offset:offset + size], offset + size
                username = nickname = ''
                inner = 0
                while inner < len(entry):
                    field, inner = _varint(entry, inner)
                    if field & 0x07 != 2:
                        break
                    length, inner = _varint(entry, inner)
                    if not 0 <= length <= len(entry) - inner:
                        break
                    value = entry[inner:inner + length]
                    inner += length
                    if field >> 3 == 1:
                        username = value.decode('utf-8', 'replace')
                    elif field >> 3 == 2:
                        nickname = value.decode('utf-8', 'replace')
                if username and (value := _text(nickname)):
                    members[username] = value
        except (ValueError, UnicodeDecodeError):
            continue
        if members:
            cards[room] = members
    return cards


def _profiles(contacts, rooms, cards):
    """Observed display names per member, each tagged with the field it came from.

    `contactRemark` is deliberately not collected: it is a private local note and
    the existing projection keeps it out of the normalized member fields.
    """
    wanted = {member for members in rooms.values() for member in members}
    names = {}
    if not wanted:
        return names
    try:
        with _open(contacts) as db:
            columns = {row['name'].lower() for row in db.execute('PRAGMA table_info("contact")')}
            if not {'username', 'nick_name'} <= columns:
                return names
            for row in db.execute('SELECT username, nick_name FROM contact'):
                username, nickname = row[0], row[1]
                if username in wanted and (value := _text(nickname)):
                    names.setdefault(username, {})['wechatNickname'] = value
    except sqlite3.Error:
        return names
    for room, members in cards.items():
        for username, nickname in members.items():
            if username in wanted:
                names.setdefault(username, {})['groupNickname'] = nickname
    return names


def _groups(session, contacts):
    """Group chats present in the session list, with names and member observations."""
    rooms = _room_members(contacts)
    profiles = _profiles(contacts, rooms, _group_cards(contacts))
    groups = []
    seen = set()
    try:
        with _open(session) as db:
            rows = db.execute('SELECT username, sort_timestamp FROM SessionTable').fetchall()
    except sqlite3.Error:
        raise ConnectError('无法读取微信会话列表，请确认微信已登录') from None
    names = {}
    try:
        with _open(contacts) as db:
            columns = {row['name'].lower() for row in db.execute('PRAGMA table_info("contact")')}
            if {'username', 'nick_name'} <= columns:
                for row in db.execute('SELECT username, nick_name FROM contact'):
                    if isinstance(row[0], str) and row[0].endswith('@chatroom') and (value := _text(row[1])):
                        names[row[0]] = value
    except sqlite3.Error:
        names = {}
    for row in sorted(rows, key=lambda item: (item[1] or 0), reverse=True):
        username = row[0]
        if not isinstance(username, str) or not username.endswith('@chatroom') or username in seen:
            continue
        seen.add(username)
        members = {}
        for member in rooms.get(username, []):
            observed = profiles.get(member, {})
            entries = {}
            for field, value in observed.items():
                if field in NICKNAME_FIELDS:
                    entries[field] = {'value': value, 'source': NAME_SOURCES[field]}
            if entries:
                members[member] = entries
        groups.append({'id': username, 'name': names.get(username, '微信群聊'), 'members': members})
        if len(groups) >= MAX_GROUPS:
            break
    return groups


def _placeholder(target):
    """A shard that holds no table for the selected group.

    The archive counts shards without the group's table, so the manifest must still
    list them. An empty database keeps that count honest without putting anyone's
    messages on disk.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(target)
    try:
        db.execute('PRAGMA page_size=4096')
        db.execute('PRAGMA journal_mode=OFF')
        db.execute('CREATE TABLE Name2Id(user_name TEXT PRIMARY KEY, is_session INTEGER)')
        db.commit()
    finally:
        db.close()
    cipher.finalize(target)


def _scope(source, target, table):
    """Copy only one group's rows out of a decrypted shard.

    The whitelist is deliberate: the group's own message table plus the sender rows
    it references. Every other table and every other group's messages are dropped,
    so analysing one group never leaves the rest of the account on disk.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(target)
    try:
        db.execute('PRAGMA page_size=4096')
        db.execute('PRAGMA journal_mode=OFF')
        with _open(source) as src:
            ddl = src.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
                              (table,)).fetchone()[0]
            db.execute(ddl)
            db.execute('CREATE TABLE Name2Id(user_name TEXT PRIMARY KEY, is_session INTEGER)')
            # Generated columns cannot be written; SQLite recomputes them.
            columns = [row['name'] for row in src.execute(f'PRAGMA table_xinfo("{table}")')
                       if row['hidden'] in (0, 1)]
            quoted = ','.join(f'"{name}"' for name in columns)
            marks = ','.join('?' * (len(columns) + 1))
            rows = src.execute(f'SELECT rowid, {quoted} FROM "{table}"').fetchall()
            # Keep the source rowid: it backs the fallback message id, so changing it
            # would break deduplication across runs.
            db.executemany(f'INSERT INTO "{table}"(rowid,{quoted}) VALUES({marks})',
                           [tuple(row) for row in rows])
            senders = {row[0] for row in src.execute(f'SELECT DISTINCT real_sender_id FROM "{table}"')}
            for rowid, username, session in src.execute('SELECT rowid, user_name, is_session FROM Name2Id'):
                if rowid in senders:
                    db.execute('INSERT INTO Name2Id(rowid,user_name,is_session) VALUES(?,?,?)',
                               (rowid, username, session))
            db.commit()
            written = len(rows)
    finally:
        db.close()
    cipher.finalize(target)
    return written


def _has_table(path, table):
    try:
        with _open(path) as db:
            names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return table in names
    except (sqlite3.Error, OSError):
        return False


def prepare(selection, group_id, workspace, *, stopped=lambda: False, progress=lambda _message: None):
    """Decrypt and narrow the shards down to one group, then return a manifest path.

    `selection` is the state `connect` returned. Only shards that actually hold the
    group's table are decrypted; the rest become empty placeholders so the archive
    can still report how many shards lack the group.
    """
    account = Path(selection['account'])
    keys = {salt: bytes.fromhex(value) for salt, value in selection['keys'].items()}
    table = 'Msg_' + md5(group_id.encode(), usedforsecurity=False).hexdigest()
    target = Path(workspace)
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True, exist_ok=True)
    scratch = target / 'scratch'
    try:
        shards = []
        decrypted = 0
        for path in discovery.message_shards(account):
            if stopped():
                raise InterruptedError
            match = SHARD_ID.search(path.name)
            if not match:
                continue
            shard_id = 'message-' + match.group(1)
            output = target / (shard_id + '.db')
            progress(f'正在检查 {path.name}')
            # A shard has to be decrypted before its schema can be read, so decrypt
            # into scratch and keep only what the group needs.
            scratch.mkdir(parents=True, exist_ok=True)
            whole = scratch / 'whole.db'
            _decrypt(path, whole, keys, stopped=stopped)
            if _has_table(whole, table):
                progress(f'正在提取 {path.name} 中本群的消息')
                _scope(whole, output, table)
                decrypted += 1
            else:
                _placeholder(output)
            whole.unlink(missing_ok=True)
            shards.append({'id': shard_id, 'path': output.name})
        if not shards:
            raise ConnectError('该账号下没有找到消息数据库')
        shutil.rmtree(scratch, ignore_errors=True)
        manifest = {
            'format': FORMAT,
            'archiveKey': selection['archiveKey'],
            'wechatVersion': selection['wechatVersion'],
            'observedAt': selection['observedAt'],
            'groups': [group for group in selection['groups'] if group['id'] == group_id],
            'shards': shards,
        }
        if not manifest['groups']:
            raise ConnectError('所选群聊不在当前微信会话中')
        path = target / 'manifest.json'
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        return dict(manifest=str(path), decryptedShards=decrypted,
                    plaintextBytes=sum(item.stat().st_size for item in target.glob('*.db')))
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise


def connect(folder, workspace, *, keystore=None, stopped=lambda: False, progress=lambda _message: None):
    """List the groups in the running client without decrypting any message shard.

    `workspace` is a directory owned by the app; it is replaced on each connection
    so a stale decryption can never be archived. The returned state is passed to
    `prepare`, which decrypts only the shards the chosen group needs.
    """
    account = discovery.resolve(folder)
    version = discovery.install_version()
    if not version.startswith('4.'):
        raise ConnectError('当前只支持 Windows 微信 4.x，请确认安装版本')
    salts = _salts(account)
    if not salts:
        raise ConnectError('未在该账号下找到加密的微信数据库')
    store = keystore if keystore is not None else None
    keys = store.load(salts) if store else {}
    if keys:
        progress('已使用本机保存的数据库密钥')
    else:
        progress('正在读取微信数据库密钥')
        try:
            keys = KeyRecoverer(salts, stopped=stopped).recover()
        except KeyRecoveryError as error:
            raise ConnectError(str(error)) from None
        if store:
            try:
                store.save(keys)
            except keystore_module.KeystoreError:
                # Losing the cache only costs a memory scan next time.
                pass
    if stopped():
        raise InterruptedError
    target = Path(workspace)
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True, exist_ok=True)
    try:
        storage = account / discovery.DB_STORAGE
        session = target / 'session.db'
        contacts = target / 'contact.db'
        progress('正在解密会话与联系人')
        _decrypt(storage / 'session' / 'session.db', session, keys, stopped=stopped)
        _decrypt(storage / 'contact' / 'contact.db', contacts, keys, stopped=stopped)
        groups = _groups(session, contacts)
        if not groups:
            raise ConnectError('没有在微信会话中找到群聊')
        # Session and contact copies only served discovery; the manifest must not
        # reference them, and the archive never reads them.
        session.unlink(missing_ok=True)
        contacts.unlink(missing_ok=True)
        selection = dict(
            account=str(account),
            archiveKey=discovery.account_wxid(account.name),
            wechatVersion=version,
            observedAt=datetime.now(TZ).isoformat(timespec='seconds'),
            groups=groups,
            keys={salt: key.hex() for salt, key in keys.items()},
        )
        return selection
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise


__all__ = ['ConnectError', 'connect', 'prepare']
