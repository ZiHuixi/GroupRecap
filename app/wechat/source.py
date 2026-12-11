"""Read a declared set of standalone SQLite snapshots, without touching the client."""
from __future__ import annotations

import base64
import ctypes
from dataclasses import dataclass
from hashlib import md5, sha256
import json
import os
from pathlib import Path
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone

from ..infra.diagnostics import error_evidence, merge_evidence

FORMAT = 'grouprecap-wechat-sqlite-v1'
MAX_TIME = 253402271999  # Last timestamp supported by Python dates in UTC+8.
REQUIRED = {'local_id', 'server_id', 'local_type', 'sort_seq', 'real_sender_id',
            'create_time', 'message_content'}
PROFILE_FIELDS = ('groupNickname', 'wechatNickname', 'contactRemark')


class SnapshotError(ValueError):
    """Messages are safe for logs and the workbench."""

    def __init__(self, message, *, reason='unavailable', evidence=None):
        super().__init__(message)
        self.reason = reason
        self.evidence = dict(evidence) if evidence else {}


def _string(value, limit=256):
    return (isinstance(value, str) and 0 < len(value.strip()) <= limit and len(value) <= limit
            and not re.search(r'[\x00\ud800-\udfff]', value))


def _local_path(path):
    if not path.is_absolute() or (os.name == 'nt' and (
        not re.fullmatch(r'[a-zA-Z]:', path.drive) or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) != 3
    )):
        raise SnapshotError('请选择固定本地磁盘中的快照文件',
                            evidence={'subReason': 'snapshot_path_invalid', 'failureStage': 'manifest_load'})
    result = path.resolve(strict=True)
    if result.drive.casefold() != path.drive.casefold() or not result.is_file():
        raise SnapshotError('快照文件路径无效',
                            evidence={'subReason': 'snapshot_path_invalid', 'failureStage': 'manifest_load'})
    return result


def relative_file(folder, value):
    if not _string(value, 1024):
        raise SnapshotError('快照文件路径无效',
                            evidence={'subReason': 'snapshot_path_invalid', 'failureStage': 'manifest_load'})
    relative = Path(value)
    if relative.anchor or '..' in relative.parts or any(':' in part for part in relative.parts):
        raise SnapshotError('授权文件必须位于快照清单的目录内',
                            evidence={'subReason': 'snapshot_path_invalid', 'failureStage': 'manifest_load'})
    path = folder / relative
    if not path.resolve().is_relative_to(folder):
        raise SnapshotError('授权文件必须位于快照清单的目录内',
                            evidence={'subReason': 'snapshot_path_invalid', 'failureStage': 'manifest_load'})
    return path


def _stamp(path):
    stat = path.stat()
    return stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def _standalone(path):
    for suffix in ('-wal', '-journal', '-shm'):
        if path.with_name(path.name + suffix).exists():
            raise SnapshotError('消息分片带有 SQLite 日志，请提供已经完成检查点的独立只读副本',
                                evidence={'subReason': 'snapshot_wal_present', 'failureStage': 'shard_read'})


@contextmanager
def _open(path):
    _standalone(path)
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.text_factory = lambda value: value.decode('utf-8', errors='surrogateescape')
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA temp_store=FILE')
        db.execute('PRAGMA cache_size=-8192')
        yield db


def _lossless(value):
    if isinstance(value, bytes):
        return {'blob': base64.b64encode(value).decode('ascii')}
    if isinstance(value, str) and not value.isascii():
        try:
            value.encode('utf-8')
        except UnicodeError:
            return {'textBytes': base64.b64encode(value.encode('utf-8', 'surrogateescape')).decode('ascii')}
    if isinstance(value, float) and not float('-inf') < value < float('inf'):
        return {'real': str(value)}
    return value


@dataclass(frozen=True)
class Shard:
    id: str
    path: Path
    stamp: tuple


@dataclass(frozen=True)
class Group:
    id: str
    name: str
    profiles: tuple
    attachments: tuple = ()
    avatars: tuple = ()
    group_avatar: tuple | None = None

    @property
    def table(self):
        return 'Msg_' + md5(self.id.encode(), usedforsecurity=False).hexdigest()


@dataclass(frozen=True)
class Snapshot:
    path: Path
    stamp: tuple
    account: str
    version: str
    observed_at: int | None
    groups: tuple[Group, ...]
    shards: tuple[Shard, ...]
    #: The window the plaintext copies were narrowed to, when the producer states
    #: one. Reads outside it must be refused rather than silently returning less.
    scope: tuple[int, int] | None = None

    def group(self, group_id):
        for group in self.groups:
            if group.id == group_id:
                return group
        raise SnapshotError('所选群聊不在快照清单内',
                            evidence={'subReason': 'snapshot_group_missing', 'failureStage': 'preview'})

    def check(self):
        if _stamp(self.path) != self.stamp or any(_stamp(shard.path) != shard.stamp for shard in self.shards):
            raise SnapshotError('快照文件已变化，请重新读取并预览', reason='changed',
                                evidence={'subReason': 'snapshot_changed', 'failureStage': 'shard_read'})
        for shard in self.shards:
            _standalone(shard.path)


def _profiles(group):
    members = group.get('members', {})
    if not isinstance(members, dict):
        raise SnapshotError('成员观测必须按稳定成员 ID 提供')
    result = []
    for member, profile in members.items():
        if not _string(member) or not isinstance(profile, dict) or set(profile) - set(PROFILE_FIELDS):
            raise SnapshotError('成员观测格式无效')
        for field, item in profile.items():
            if not isinstance(item, dict) or not _string(item.get('value'), 512) or not _string(item.get('source')):
                raise SnapshotError('每个名称观测须提供值和来源')
            result.append((member, field, item['value'].strip(), item['source']))
    return tuple(result)


def _attachments(group, folder):
    items = group.get('attachments', [])
    if not isinstance(items, list):
        raise SnapshotError('附件须声明消息关联、角色和相对路径')
    result = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            raise SnapshotError('附件说明格式无效')
        message, role = item.get('message'), item.get('role')
        if not isinstance(message, str) or not re.fullmatch(r'(?:s:[1-9][0-9]{0,19}|l:[\w-]{1,64}/-?[0-9]{1,19})', message):
            raise SnapshotError('附件须用归档消息 ID 关联')
        if role not in ('original', 'thumbnail') or (message, role) in seen:
            raise SnapshotError('每条消息可分别声明一个原件和缩略图')
        path = relative_file(folder, item.get('path'))
        try:
            stamp = _stamp(_local_path(path))
        except FileNotFoundError:
            stamp = None
        seen.add((message, role))
        result.append((message, role, path, stamp))
    return tuple(result)


def _group_avatar(group, folder):
    item = group.get('groupAvatar')
    if item is None:
        return None
    if not isinstance(item, dict) or not _string(item.get('source')):
        raise SnapshotError('群头像须声明来源和相对路径')
    path = relative_file(folder, item.get('path'))
    try:
        stamp = _stamp(_local_path(path))
    except FileNotFoundError:
        stamp = None
    return (item['source'], path, stamp)


def _avatars(group, folder):
    spec = group.get('avatars', {})
    if not isinstance(spec, dict):
        raise SnapshotError('头像须按稳定成员 ID 提供')
    result = []
    for member, item in spec.items():
        if not _string(member) or not isinstance(item, dict) or not _string(item.get('source')):
            raise SnapshotError('头像须声明成员、来源和相对路径')
        path = relative_file(folder, item.get('path'))
        try:
            stamp = _stamp(_local_path(path))
        except FileNotFoundError:
            stamp = None
        result.append((member, item['source'], path, stamp))
    return tuple(result)


def load(manifest):
    try:
        path = _local_path(Path(manifest))
        stamp = _stamp(path)
        with path.open('rb') as handle:
            data = handle.read(4 * 1024 * 1024 + 1)
        if len(data) > 4 * 1024 * 1024:
            raise SnapshotError('快照清单超过 4 MiB',
                                evidence={'subReason': 'snapshot_manifest_too_large', 'failureStage': 'manifest_load'})
        spec = json.loads(data.decode('utf-8-sig'))
        if not isinstance(spec, dict) or spec.get('format') != FORMAT:
            raise SnapshotError('请选择 GroupRecap Windows 微信 SQLite 快照清单',
                                evidence={'subReason': 'snapshot_manifest_invalid', 'failureStage': 'manifest_load'})
        account, version = spec.get('archiveKey'), spec.get('wechatVersion')
        if not _string(account) or not isinstance(version, str) or not re.fullmatch(r'4(?:\.\d+){1,3}', version):
            raise SnapshotError('快照须声明归档键和微信 4.x 版本')
        observed_at = None
        if spec.get('observedAt'):
            observed = datetime.fromisoformat(spec['observedAt'].replace('Z', '+00:00'))
            if observed.tzinfo is None:
                raise SnapshotError('名称观测时间须包含时区')
            observed_at = int(observed.timestamp() * 1000)
        if not isinstance(spec.get('groups'), list) or not isinstance(spec.get('shards'), list):
            raise SnapshotError('快照须声明群聊和分片')
        scope = spec.get('scope')
        if scope is not None:
            if (not isinstance(scope, dict) or type(scope.get('start')) is not int
                    or type(scope.get('end')) is not int
                    or not 0 <= scope['start'] <= scope['end'] <= MAX_TIME):
                raise SnapshotError('快照范围声明无效')
            scope = (scope['start'], scope['end'])
        groups = []
        for group in spec['groups']:
            if not isinstance(group, dict) or not _string(group.get('id')) or not group['id'].endswith('@chatroom'):
                raise SnapshotError('快照仅接受包含稳定群 ID 的群聊')
            name = group.get('name', '')
            if name and not _string(name, 512):
                raise SnapshotError('群名格式无效')
            profiles = _profiles(group)
            avatars = _avatars(group, path.parent)
            group_avatar = _group_avatar(group, path.parent)
            if (profiles or avatars or group_avatar) and observed_at is None:
                raise SnapshotError('提供名称观测时须声明观测时间')
            groups.append(Group(group['id'], name or '微信群聊', profiles, _attachments(group, path.parent), avatars, group_avatar))
        shards = []
        for shard in spec['shards']:
            if (not isinstance(shard, dict) or not _string(shard.get('path'), 1024)
                    or not isinstance(shard.get('id'), str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', shard['id'])):
                raise SnapshotError('每个分片须声明稳定 ID 和相对路径')
            db_path = _local_path(relative_file(path.parent, shard['path']))
            _standalone(db_path)
            shards.append(Shard(shard['id'], db_path, _stamp(db_path)))
        if not groups or not shards or len(shards) > 128 or len(groups) > 1000:
            raise SnapshotError('快照须包含 1 至 1,000 个群和 1 至 128 个分片')
        if (len({group.id for group in groups}) != len(groups)
                or len({shard.id for shard in shards}) != len(shards)
                or len({shard.path for shard in shards}) != len(shards)):
            raise SnapshotError('快照清单有重复的群聊或分片')
        return Snapshot(path, stamp, account, version, observed_at, tuple(groups),
                        tuple(sorted(shards, key=lambda shard: shard.id)), scope)
    except SnapshotError:
        raise
    except OSError as error:
        raise SnapshotError(
            '无法读取快照清单，请核对本地路径、格式和观测时间',
            evidence=merge_evidence({'subReason': 'snapshot_manifest_io_failed', 'failureStage': 'manifest_load'},
                                    error_evidence(error)),
        ) from None
    except (ValueError, TypeError, AttributeError, OverflowError) as error:
        raise SnapshotError(
            '无法读取快照清单，请核对本地路径、格式和观测时间',
            evidence=merge_evidence({'subReason': 'snapshot_manifest_invalid', 'failureStage': 'manifest_load'},
                                    error_evidence(error)),
        ) from None


def stable_member(group_id, member):
    token = sha256((group_id + '\0' + member).encode()).hexdigest()[:24]
    return 'wx-' + token


def _day(stamp):
    return datetime.fromtimestamp(stamp, timezone(timedelta(hours=8))).date().isoformat()


def records(snapshot, group, start, end, coverage):
    """Yield selected rows in deterministic shard order. Unplaced rows are always retained."""
    if snapshot.scope and (start < snapshot.scope[0] or end > snapshot.scope[1]):
        raise SnapshotError(f'当前明文副本只覆盖 {_day(snapshot.scope[0])} 至 {_day(snapshot.scope[1])}，'
                            '请重新提取该范围后再预览',
                            evidence={'subReason': 'snapshot_scope_exceeded', 'failureStage': 'shard_read'})
    snapshot.check()
    for shard in snapshot.shards:
        try:
            with _open(shard.path) as db:
                tables = {row[0].lower(): row[1] == 'table' and not
                          (row[2] or '').upper().startswith('CREATE VIRTUAL TABLE')
                          for row in db.execute("SELECT name,type,sql FROM main.sqlite_master")}
                if group.table.lower() not in tables:
                    coverage['absentShards'] += 1
                    continue
                if not tables[group.table.lower()]:
                    raise SnapshotError('群消息对象须为 SQLite 普通表',
                                        evidence={'subReason': 'snapshot_table_invalid', 'failureStage': 'shard_read'})
                columns = {row['name'].lower() for row in db.execute(f'PRAGMA table_info("{group.table}")')}
                if not REQUIRED <= columns:
                    raise SnapshotError('群消息表字段不匹配，请核对明文分片结构',
                                        evidence={'subReason': 'snapshot_table_invalid', 'failureStage': 'shard_read'})
                coverage['readableShards'] += 1
                sender = 'NULL'
                join = ''
                if tables.get('name2id') and any(
                    row['name'].lower() == 'user_name' for row in db.execute('PRAGMA table_info(Name2Id)')
                ):
                    sender = 'n.user_name'
                    join = 'LEFT JOIN Name2Id n ON m.real_sender_id=n.rowid'
                for row in db.execute(f'''SELECT {sender} AS _wx_sender, m.rowid AS _wx_rowid, m.*
                    FROM "{group.table}" m {join}
                    WHERE (typeof(m.create_time)='integer' AND m.create_time BETWEEN ? AND ?)
                    OR typeof(m.create_time)<>'integer' OR m.create_time NOT BETWEEN 1 AND ?
                    ORDER BY m.rowid''', (start, end, MAX_TIME)):
                    fields = {key.lower(): _lossless(row[key]) for key in list(row.keys())[2:]}
                    username = row[0] if _string(row[0]) and not row[0].endswith('@chatroom') else ''
                    if username and isinstance(_lossless(username), dict):
                        username = ''
                    yield {'shard': shard.id, 'table': group.table, 'rowid': row[1],
                           'sender': username, 'columns': fields}
        except SnapshotError:
            raise
        except (sqlite3.Error, OSError) as error:
            raise SnapshotError(
                '有分片无法只读打开或读取，请核对明文 SQLite 文件',
                evidence=merge_evidence({'subReason': 'snapshot_shard_read_failed', 'failureStage': 'shard_read'},
                                        error_evidence(error)),
            ) from None
    snapshot.check()
