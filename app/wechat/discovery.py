"""Locate the Windows WeChat 4.x data root and its account directories."""
from __future__ import annotations

import os
from pathlib import Path
import re
import string
try:
    import winreg
except ImportError:
    winreg = None

from ..infra.diagnostics import error_evidence, merge_evidence

XWECHAT_DIRNAME = 'xwechat_files'
DB_STORAGE = 'db_storage'
ACCOUNT_DIR = re.compile(r'^(?P<wxid>.+?)_(?P<suffix>[0-9a-fA-F]{4})\Z')
MESSAGE_SHARD = re.compile(r'message_\d+\.db\Z')
REQUIRED_DATABASES = ('session/session.db', 'contact/contact.db', 'message/message_0.db')


class DiscoveryError(ValueError):
    """Messages are safe for logs and the workbench."""

    def __init__(self, message, *, reason='unavailable', evidence=None):
        super().__init__(message)
        self.reason = reason
        self.evidence = dict(evidence) if evidence else {}


def _reg_value(path, name):
    if winreg is None:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def _documents_dir():
    for path in (r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders',
                 r'Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders'):
        value = _reg_value(path, 'Personal')
        if isinstance(value, str):
            expanded = os.path.expandvars(value)
            if os.path.isdir(expanded):
                return expanded
    return str(Path(os.environ.get('USERPROFILE') or Path.home()) / 'Documents')


def install_version():
    """Installed client version, read from the versioned folder under the install path.

    The registry `Version` value is a packed build number rather than the marketing
    version, so the directory name the vendor ships is the reliable source.
    """
    install = _reg_value(r'Software\Tencent\Weixin', 'InstallPath')
    if not isinstance(install, str) or not os.path.isdir(install):
        return ''
    try:
        names = os.listdir(install)
    except OSError:
        return ''
    versions = [name for name in names if re.fullmatch(r'4(?:\.\d+){1,3}', name)]
    if not versions:
        return ''
    versions.sort(key=lambda name: [int(part) for part in name.split('.')], reverse=True)
    return versions[0]


def _config_roots():
    roots = []
    folder = Path(os.environ.get('APPDATA', '')) / 'Tencent' / 'xwechat' / 'config'
    if not folder.is_dir():
        return roots
    for ini in sorted(folder.glob('*.ini')):
        try:
            raw = ini.read_bytes()[:1024]
        except OSError:
            continue
        for encoding in ('utf-8', 'gbk'):
            try:
                value = raw.decode(encoding).strip()
            except UnicodeDecodeError:
                continue
            if value.rstrip('\\/') == 'MyDocument:':
                roots.append(_documents_dir())
            elif value and os.path.isdir(value):
                roots.append(value)
            break
    return roots


def _registry_roots():
    roots = []
    for path in (r'Software\Tencent\Weixin', r'Software\Tencent\WeChat'):
        value = _reg_value(path, 'FileSavePath')
        if not isinstance(value, str) or not value:
            continue
        value = os.path.expandvars(value)
        roots.append(_documents_dir() if value.rstrip('\\/') == 'MyDocument:' else value)
    return roots


def _shallow_roots():
    """Fallback: look for xwechat_files one or two levels below common drive locations."""
    bases = []
    for drive in string.ascii_uppercase:
        root = f'{drive}:\\'
        if not os.path.isdir(root):
            continue
        bases.append(root)
        for name in ('Users', 'Documents', 'WeChat', 'Tencent', 'ProgramData'):
            candidate = os.path.join(root, name)
            if os.path.isdir(candidate):
                bases.append(candidate)
    found = []
    for base in bases:
        try:
            entries = os.listdir(base)
        except OSError:
            continue
        for entry in entries:
            for candidate in (os.path.join(base, entry, XWECHAT_DIRNAME), os.path.join(base, entry)):
                if os.path.basename(candidate) == XWECHAT_DIRNAME and os.path.isdir(candidate):
                    found.append(os.path.dirname(candidate))
    return found


def data_root():
    """Return the xwechat_files directory, or None when it cannot be located."""
    seen = set()
    for base in _config_roots() + _registry_roots() + [_documents_dir()] + _shallow_roots():
        base = os.path.normpath(base)
        if base in seen:
            continue
        seen.add(base)
        if os.path.basename(base) == XWECHAT_DIRNAME and os.path.isdir(base):
            return Path(base)
        candidate = os.path.join(base, XWECHAT_DIRNAME)
        if os.path.isdir(candidate):
            return Path(candidate)
    return None


def account_wxid(folder):
    match = ACCOUNT_DIR.match(folder)
    return match.group('wxid') if match else folder


def _accounts_under(root):
    accounts = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return accounts
    for name in names:
        folder = root / name
        storage = folder / DB_STORAGE
        if name == 'all_users' or not storage.is_dir():
            continue
        try:
            if not all((storage / rel).is_file() for rel in REQUIRED_DATABASES):
                continue
        except OSError:
            continue
        accounts.append(folder)
    return accounts


def accounts():
    """Every account directory that holds the databases a group read needs."""
    root = data_root()
    if root is None:
        return []
    return _accounts_under(root)


def resolve(folder):
    """Accept a user-chosen directory and return its account directory.

    The workbench lets people paste what WeChat shows under settings, which may be
    xwechat_files, an account folder, db_storage or one of its database folders.
    """
    try:
        selected = Path(folder).expanduser()
        if not selected.is_absolute():
            raise DiscoveryError(
                '请选择本地磁盘中的微信数据目录',
                reason='unavailable',
                evidence={'subReason': 'path_not_absolute', 'failureStage': 'resolve'},
            )
        selected = selected.resolve(strict=True)
    except OSError as error:
        raise DiscoveryError(
            '所选目录不存在，请在微信「设置 → 文件管理」确认数据位置',
            reason='not_ready',
            evidence=merge_evidence({'subReason': 'path_not_found', 'failureStage': 'resolve'},
                                    error_evidence(error)),
        ) from None
    if not selected.is_dir():
        raise DiscoveryError(
            '请选择微信数据目录，而不是单个文件',
            reason='unavailable',
            evidence={'subReason': 'path_is_file', 'failureStage': 'resolve'},
        )
    candidates = [selected]
    if selected.name == DB_STORAGE:
        candidates.append(selected.parent)
    elif selected.parent.name == DB_STORAGE:
        # A database folder such as db_storage\message still identifies its account.
        candidates.append(selected.parent)
    if (selected / XWECHAT_DIRNAME).is_dir():
        candidates.append(selected / XWECHAT_DIRNAME)
    for candidate in list(candidates):
        if candidate.name != DB_STORAGE:
            candidates.extend(_accounts_under(candidate))
    for candidate in candidates:
        storage = candidate if candidate.name == DB_STORAGE else candidate / DB_STORAGE
        if all((storage / rel).is_file() for rel in REQUIRED_DATABASES):
            return storage.parent
        for account in _accounts_under(candidate):
            return account
    if any((selected / name).is_file() for name in ('Weixin.exe', 'WeChat.exe')):
        raise DiscoveryError(
            '这是微信程序安装目录，请选择 xwechat_files 或其中的账号文件夹',
            reason='unavailable',
            evidence={'subReason': 'install_dir_selected', 'failureStage': 'resolve'},
        )
    if (selected / 'Msg').is_dir() or (selected / 'MicroMsg.db').is_file():
        raise DiscoveryError(
            '检测到旧版微信 3.x 数据，当前只支持 Windows 微信 4.x',
            reason='unsupported',
            evidence={'subReason': 'legacy_wechat_v3', 'failureStage': 'resolve'},
        )
    raise DiscoveryError(
        '未找到 db_storage。请选择 xwechat_files、账号目录或 db_storage 本身',
        reason='unavailable',
        evidence={'subReason': 'db_storage_missing', 'failureStage': 'resolve'},
    )


def message_shards(account):
    """Message databases in stable order. Business and media shards are out of scope."""
    folder = Path(account) / DB_STORAGE / 'message'
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    return [folder / name for name in names if MESSAGE_SHARD.fullmatch(name)]
