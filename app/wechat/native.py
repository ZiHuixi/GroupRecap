"""Turn a running, logged-in Windows WeChat client into a GroupRecap snapshot.

The workbench already accepts a manifest of readable SQLite shards. This module
produces one directly from the client: locate the account, recover the database
keys from the running process, decrypt the session, contact and message databases
into standalone plaintext copies, then describe the groups found there.

The client keeps writing while we read, so every input is snapshotted first and the
output directory is rebuilt from scratch on each connection.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import md5, sha256
import json
from pathlib import Path
import re
import shutil
import sqlite3
from contextlib import closing
from urllib.parse import urlparse

import httpx

from . import cipher, discovery, keystore as keystore_module
from .cipher import DecryptError, check_readable, decrypt_database, is_encrypted
from .keys import KeyRecoverer, KeyRecoveryError
from .source import FORMAT, MAX_TIME, SnapshotError
from ..infra.diagnostics import error_evidence, merge_evidence
from ..infra.log import get as get_logger
from ..media.images import MAX_SOURCE_BYTES
from ..media.local import read_image

TZ = timezone.utc
SHARD_ID = re.compile(r'message_(\d+)\.db\Z')
MAX_GROUPS = 1000
NICKNAME_FIELDS = ('groupNickname', 'wechatNickname')
NAME_SOURCES = {'groupNickname': '群成员资料', 'wechatNickname': '联系人昵称字段'}
HEAD_IMAGE_DB = 'head_image/head_image.db'
AVATAR_SOURCE = '微信头像缓存'
AVATAR_CDN_SOURCE = '微信头像'
AVATAR_CDN_HOSTS = frozenset({'wx.qlogo.cn', 'thirdwx.qlogo.cn'})
AVATAR_DOWNLOAD_LIMIT = 256 * 1024
AVATAR_FETCH_MAX = 200
#: Avatars are only ever read for the people who actually spoke in the window, and
#: a room cannot hold more members than this.
MAX_AVATARS = 1000
#: SQLite refuses very long IN lists; keep each query well inside its variable limit.
AVATAR_BATCH = 400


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
    except OSError as error:
        raise ConnectError(
            '无法读取微信数据库文件，请确认微信仍在运行',
            evidence=merge_evidence({'subReason': 'db_read_failed', 'failureStage': 'decrypt'},
                                    error_evidence(error)),
        ) from None
    if not is_encrypted(page):
        return None  # Already a plaintext SQLite file.
    key = keys.get(page[:16].hex())
    if key is None:
        raise ConnectError(
            '缺少该数据库的密钥，请重新连接微信',
            evidence={'subReason': 'key_missing_for_db', 'failureStage': 'decrypt'},
        )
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
        raise ConnectError(
            str(error),
            evidence=merge_evidence(error_evidence(error), {'subReason': 'decrypt_failed', 'failureStage': 'decrypt'}),
        ) from None
    except OSError as error:
        raise ConnectError(
            '解密微信数据库失败，请确认磁盘空间充足后重试',
            evidence=merge_evidence({'subReason': 'decrypt_io_failed', 'failureStage': 'decrypt'},
                                    error_evidence(error)),
        ) from None
    ok, check_ev = check_readable(target)
    if not ok:
        raise ConnectError(
            '解密结果未通过完整性检查，请重新连接微信',
            evidence=merge_evidence(check_ev, {'subReason': 'integrity_check_failed', 'failureStage': 'integrity_check'}),
        )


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


def _skip_wire(data, offset, wire_type):
    if wire_type == 0:
        _, offset = _varint(data, offset)
        return offset
    if wire_type == 1:
        if offset + 8 > len(data):
            raise ValueError
        return offset + 8
    if wire_type == 2:
        size, offset = _varint(data, offset)
        if not 0 <= size <= len(data) - offset:
            raise ValueError
        return offset + size
    if wire_type == 5:
        if offset + 4 > len(data):
            raise ValueError
        return offset + 4
    raise ValueError


def _parse_member_entry(entry):
    username = nickname = ''
    inner = 0
    while inner < len(entry):
        field, inner = _varint(entry, inner)
        wire_type = field & 0x07
        field_no = field >> 3
        if wire_type == 2:
            length, inner = _varint(entry, inner)
            if not 0 <= length <= len(entry) - inner:
                raise ValueError
            value = entry[inner:inner + length]
            inner += length
            if field_no == 1:
                username = value.decode('utf-8', 'replace').strip()
            elif field_no == 2:
                nickname = value.decode('utf-8', 'replace')
        else:
            inner = _skip_wire(entry, inner, wire_type)
    return username, _text(nickname)


def _group_cards(contacts):
    """Group cards per room, parsed from the protobuf in `chat_room.ext_buffer`.

    Each member entry is a length-delimited record inside field 1 (or field 2 on
    some builds): field 1 is the member username and field 2 is the group-specific
    display name set inside that room. Unknown wire fields (e.g. varint state) are
    skipped rather than aborting the rest of the member list.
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
                wire_type = tag & 0x07
                field_no = tag >> 3
                if field_no in (1, 2) and wire_type == 2:
                    size, offset = _varint(blob, offset)
                    if not 0 < size <= len(blob) - offset:
                        break
                    entry = blob[offset:offset + size]
                    offset += size
                    try:
                        username, nickname = _parse_member_entry(entry)
                    except (ValueError, UnicodeDecodeError):
                        continue
                    if username and nickname and not username.endswith('@chatroom'):
                        members[username] = nickname
                else:
                    offset = _skip_wire(blob, offset, wire_type)
        except (ValueError, UnicodeDecodeError):
            pass
        if members:
            cards[room] = members
    return cards


def _contact_nicknames(contacts):
    """Map every contact username to its self-reported WeChat nickname (`nick_name`).

    `remark` (personal local note set by the account owner) is deliberately NEVER
    collected or used.
    """
    nicknames = {}
    try:
        with _open(contacts) as db:
            columns = {row['name'].lower() for row in db.execute('PRAGMA table_info("contact")')}
            if not {'username', 'nick_name'} <= columns:
                return nicknames
            for row in db.execute('SELECT username, nick_name FROM contact'):
                username, nickname = row[0], row[1]
                if isinstance(username, str) and username and (value := _text(nickname)):
                    nicknames[username] = value
    except sqlite3.Error:
        return nicknames
    return nicknames


def _groups(session, contacts):
    """Group chats present in the session list, with names and per-room member observations.

    Name priority is strictly per room:
    1. `groupNickname`: member's display name set in THIS specific chatroom (`ext_buffer`)
    2. `wechatNickname`: member's own WeChat `nick_name` from `contact`
    Private local remarks (`contact.remark`) are never read.
    """
    rooms = _room_members(contacts)
    cards = _group_cards(contacts)
    nicknames = _contact_nicknames(contacts)
    groups = []
    seen = set()
    try:
        with _open(session) as db:
            rows = db.execute('SELECT username, sort_timestamp FROM SessionTable').fetchall()
    except sqlite3.Error as error:
        raise ConnectError(
            '无法读取微信会话列表，请确认微信已登录',
            reason='not_ready',
            evidence=merge_evidence({'subReason': 'session_read_failed', 'failureStage': 'session_read'},
                                    error_evidence(error)),
        ) from None
    for row in sorted(rows, key=lambda item: (item[1] or 0), reverse=True):
        username = row[0]
        if not isinstance(username, str) or not username.endswith('@chatroom') or username in seen:
            continue
        seen.add(username)
        room_cards = cards.get(username, {})
        member_ids = list(dict.fromkeys((*rooms.get(username, ()), *room_cards.keys())))
        members = {}
        for member in member_ids:
            entries = {}
            if card := room_cards.get(member):
                entries['groupNickname'] = {'value': card, 'source': NAME_SOURCES['groupNickname']}
            if nick := nicknames.get(member):
                entries['wechatNickname'] = {'value': nick, 'source': NAME_SOURCES['wechatNickname']}
            if entries:
                members[member] = entries
        groups.append({'id': username, 'name': nicknames.get(username, '微信群聊'), 'members': members})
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


def _window(start, end):
    """The row filter `source.records` applies, so a scoped copy reads identically.

    Rows whose timestamp is missing or unusable are always kept: the archive calls
    them unplaced, and dropping them here would silently shrink the receipt.
    """
    if start is None or end is None:
        return '', []
    return (''' WHERE (typeof(create_time)='integer' AND create_time BETWEEN ? AND ?)
                OR typeof(create_time)<>'integer' OR create_time NOT BETWEEN 1 AND ?''',
            [start, end, MAX_TIME])


def _scope(source, target, table, start=None, end=None):
    """Copy only one group's rows out of a decrypted shard.

    The whitelist is deliberate: the group's own message table plus the sender rows
    it references. Every other table and every other group's messages are dropped,
    so analysing one group never leaves the rest of the account on disk. When a
    window is given, rows outside it are dropped as well, so the plaintext copy
    never exceeds what the report asked for.

    Returns the number of rows written and the usernames that sent them.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    where, params = _window(start, end)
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
            rows = src.execute(f'SELECT rowid, {quoted} FROM "{table}"{where}', params).fetchall()
            # Keep the source rowid: it backs the fallback message id, so changing it
            # would break deduplication across runs.
            db.executemany(f'INSERT INTO "{table}"(rowid,{quoted}) VALUES({marks})',
                           [tuple(row) for row in rows])
            senders = {row[0] for row in src.execute(
                f'SELECT DISTINCT real_sender_id FROM "{table}"{where}', params)}
            names = set()
            for rowid, username, session in src.execute('SELECT rowid, user_name, is_session FROM Name2Id'):
                if rowid in senders:
                    db.execute('INSERT INTO Name2Id(rowid,user_name,is_session) VALUES(?,?,?)',
                               (rowid, username, session))
                    if isinstance(username, str) and username and not username.endswith('@chatroom'):
                        names.add(username)
            db.commit()
            written = len(rows)
    finally:
        db.close()
    cipher.finalize(target)
    return written, names


def _safe_avatar_url(value):
    if not isinstance(value, str):
        return ''
    url = value.strip()
    if not url or len(url) > 1024:
        return ''
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https'):
        return ''
    if (parsed.hostname or '').lower() not in AVATAR_CDN_HOSTS:
        return ''
    if parsed.scheme == 'http':
        return 'https://' + url[len('http://'):]
    return url


def _avatar_urls(contacts, wanted=None):
    """Collect public avatar CDN URLs from contact.db as fallback when local cache lacks a face."""
    urls = {}
    try:
        with _open(contacts) as db:
            columns = {row['name'].lower(): row['name'] for row in db.execute('PRAGMA table_info("contact")')}
            user_col = columns.get('username')
            small_col = columns.get('small_head_url') or columns.get('smallheadimgurl')
            big_col = columns.get('big_head_url') or columns.get('bigheadimgurl')
            if not user_col or not (small_col or big_col):
                return urls
            select_cols = [f'"{user_col}"']
            if small_col:
                select_cols.append(f'"{small_col}"')
            if big_col:
                select_cols.append(f'"{big_col}"')
            for row in db.execute(f'SELECT {",".join(select_cols)} FROM contact'):
                username = row[0]
                if not isinstance(username, str) or not username:
                    continue
                if wanted is not None and username not in wanted:
                    continue
                for candidate in row[1:]:
                    if url := _safe_avatar_url(candidate):
                        urls[username] = url
                        break
    except sqlite3.Error:
        return urls
    return urls


def _head_image_table(db):
    """Locate the table and column names storing cached avatar blobs in head_image.db."""
    try:
        tables = [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    except sqlite3.Error:
        return None
    ordered = sorted(tables, key=lambda name: (0 if name.lower() == 'head_image' else 1, name.lower()))
    for table in ordered:
        try:
            cols = {row['name'].lower(): row['name'] for row in db.execute(f'PRAGMA table_info("{table}")')}
        except sqlite3.Error:
            continue
        user_col = cols.get('username') or cols.get('usr_name') or cols.get('usrname')
        blob_col = cols.get('image_buffer') or cols.get('image_buf') or cols.get('small_head_buf') or cols.get('data')
        if user_col and blob_col:
            return table, user_col, blob_col
    return None


def _store_avatar_blob(folder, blob):
    if not isinstance(blob, bytes) or not 0 < len(blob) <= MAX_SOURCE_BYTES:
        return ''
    digest = sha256(blob).hexdigest()
    path = folder / (digest + '.img')
    try:
        if not path.exists():
            folder.mkdir(parents=True, exist_ok=True)
            path.write_bytes(blob)
        read_image(path)
    except (OSError, ValueError):
        path.unlink(missing_ok=True)
        return ''
    return digest


def _head_images(account, target, keys, members, *, stopped, progress):
    """Write the cached head image of each wanted member (and group) next to the manifest.

    WeChat keeps avatars in their own encrypted database. A missing database, a
    missing key or an unexpected schema only costs the report its local avatars, so
    every failure except cancellation degrades cleanly.
    """
    source = Path(account) / discovery.DB_STORAGE / HEAD_IMAGE_DB
    wanted = sorted(members)[:MAX_AVATARS]
    if not wanted or not source.is_file():
        return {}
    folder = target / 'avatars'
    whole = target / 'scratch' / 'head.db'
    whole.parent.mkdir(parents=True, exist_ok=True)
    try:
        progress('正在读取群与成员头像')
        try:
            _decrypt(source, whole, keys, stopped=stopped)
            with _open(whole) as db:
                schema = _head_image_table(db)
                if not schema:
                    get_logger('wechat').warning('head_image.db 缺少可识别的头像表结构，已跳过本地头像缓存')
                    return {}
                table, user_col, blob_col = schema
                found = {}
                for offset in range(0, len(wanted), AVATAR_BATCH):
                    if stopped():
                        raise InterruptedError
                    batch = wanted[offset:offset + AVATAR_BATCH]
                    marks = ','.join('?' * len(batch))
                    for username, blob in db.execute(
                            f'SELECT "{user_col}", "{blob_col}" FROM "{table}" WHERE "{user_col}" IN ({marks})', batch):
                        if digest := _store_avatar_blob(folder, blob):
                            found[username] = digest
                return found
        except (ConnectError, sqlite3.Error, OSError) as error:
            get_logger('wechat').warning('读取本地微信头像缓存失败，将尝试回退：%s', error)
            return {}
    finally:
        whole.unlink(missing_ok=True)


def _fetch_missing_avatars(target, missing_urls, *, stopped, progress):
    """Best-effort public avatar CDN fallback for group/members absent from head_image.db."""
    items = list(missing_urls.items())[:AVATAR_FETCH_MAX]
    if not items:
        return {}
    folder = target / 'avatars'
    progress(f'正在补全 {len(items)} 个头像')
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
        'Accept': 'image/webp,image/jpeg,image/png,*/*;q=0.8',
    }
    found = {}

    def download(item, client):
        username, url = item
        if stopped():
            return username, ''
        safe_url = _safe_avatar_url(url)
        if not safe_url:
            return username, ''
        try:
            with client.stream('GET', safe_url, timeout=4.0, follow_redirects=False) as response:
                if response.status_code != 200:
                    return username, ''
                raw = bytearray()
                for chunk in response.iter_bytes():
                    if stopped():
                        return username, ''
                    raw.extend(chunk)
                    if len(raw) > AVATAR_DOWNLOAD_LIMIT:
                        return username, ''
                return username, _store_avatar_blob(folder, bytes(raw))
        except (httpx.HTTPError, OSError):
            return username, ''

    try:
        with httpx.Client(headers=headers) as client, ThreadPoolExecutor(max_workers=4) as pool:
            for username, digest in pool.map(lambda entry: download(entry, client), items):
                if stopped():
                    raise InterruptedError
                if digest:
                    found[username] = digest
    except httpx.HTTPError:
        pass
    return found



def _has_table(path, table):
    try:
        with _open(path) as db:
            names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return table in names
    except (sqlite3.Error, OSError):
        return False


def prepare(selection, group_id, workspace, *, start=None, end=None,
            stopped=lambda: False, progress=lambda _message: None):
    """Decrypt and narrow the shards down to one group, then return a manifest path.

    `selection` is the state `connect` returned. Only shards that actually hold the
    group's table are decrypted; the rest become empty placeholders so the archive
    can still report how many shards lack the group.

    `start` and `end` bound the copy to the range the report will analyse. The
    manifest records that window, so a later read outside it is refused instead of
    quietly returning a partial range.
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
        speakers = set()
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
                _, names = _scope(whole, output, table, start, end)
                speakers.update(names)
                decrypted += 1
            else:
                _placeholder(output)
            whole.unlink(missing_ok=True)
            shards.append({'id': shard_id, 'path': output.name})
        if not shards:
            raise ConnectError(
                '该账号下没有找到消息数据库',
                evidence={'subReason': 'no_message_shards', 'failureStage': 'scope', 'shardCount': 0},
            )
        wanted_avatars = speakers | {group_id}
        local_avatars = _head_images(account, target, keys, wanted_avatars, stopped=stopped, progress=progress)
        avatar_urls = selection.get('avatarUrls') or {}
        missing_urls = {user: avatar_urls[user] for user in (group_id, *sorted(speakers))
                        if user not in local_avatars and user in avatar_urls}
        fetched_avatars = _fetch_missing_avatars(target, missing_urls, stopped=stopped, progress=progress)
        avatars = {**fetched_avatars, **local_avatars}
        shutil.rmtree(scratch, ignore_errors=True)
        group = next((item for item in selection['groups'] if item['id'] == group_id), None)
        if group is None:
            raise ConnectError(
                '所选群聊不在当前微信会话中',
                evidence={'subReason': 'group_not_in_session', 'failureStage': 'scope'},
            )
        group = dict(group)
        members_map = {member: dict(profile) for member, profile in group.get('members', {}).items()}
        contact_nicks = selection.get('contactNicknames') or {}
        for speaker in speakers:
            if speaker not in members_map and (nick := contact_nicks.get(speaker)):
                members_map[speaker] = {'wechatNickname': {'value': nick, 'source': NAME_SOURCES['wechatNickname']}}
        group['members'] = members_map
        group_digest = avatars.pop(group_id, '')
        if group_digest:
            group['groupAvatar'] = {
                'source': AVATAR_SOURCE if group_id in local_avatars else AVATAR_CDN_SOURCE,
                'path': f'avatars/{group_digest}.img',
            }
        if avatars:
            group['avatars'] = {
                member: {
                    'source': AVATAR_SOURCE if member in local_avatars else AVATAR_CDN_SOURCE,
                    'path': f'avatars/{digest}.img',
                }
                for member, digest in avatars.items()
            }
        manifest = {
            'format': FORMAT,
            'archiveKey': selection['archiveKey'],
            'wechatVersion': selection['wechatVersion'],
            'observedAt': selection['observedAt'],
            'groups': [group],
            'shards': shards,
        }
        if start is not None and end is not None:
            manifest['scope'] = {'start': start, 'end': end}

        path = target / 'manifest.json'
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        return dict(manifest=str(path), decryptedShards=decrypted,
                    avatars=len(avatars) + (1 if group_digest else 0),
                    groupAvatar=bool(group_digest),
                    plaintextBytes=sum(item.stat().st_size for item in target.rglob('*') if item.is_file()))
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
        raise ConnectError(
            '当前只支持 Windows 微信 4.x，请确认安装版本',
            reason='unsupported',
            evidence={'subReason': 'unsupported_version', 'failureStage': 'version_check'},
        )
    salts = _salts(account)
    if not salts:
        raise ConnectError(
            '未在该账号下找到加密的微信数据库',
            evidence={'subReason': 'no_encrypted_databases', 'failureStage': 'salt_scan', 'saltCount': 0},
        )
    store = keystore if keystore is not None else None
    keys = store.load(salts) if store else {}
    if keys:
        progress('已使用本机保存的数据库密钥')
    else:
        progress('正在读取微信数据库密钥')
        try:
            keys = KeyRecoverer(salts, stopped=stopped).recover()
        except KeyRecoveryError as error:
            raise ConnectError(
                str(error),
                reason=getattr(error, 'reason', 'unavailable'),
                evidence=merge_evidence(error_evidence(error), {'failureStage': 'key_recovery'}),
            ) from None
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
            raise ConnectError(
                '没有在微信会话中找到群聊',
                evidence={'subReason': 'no_groups_found', 'failureStage': 'session_read', 'groupCount': 0},
            )
        contact_nicks = _contact_nicknames(contacts)
        avatar_urls = _avatar_urls(contacts)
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
            contactNicknames=contact_nicks,
            avatarUrls=avatar_urls,
            keys={salt: key.hex() for salt, key in keys.items()},
        )
        return selection
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise


__all__ = ['ConnectError', 'connect', 'prepare']
