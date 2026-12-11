"""Keep recovered database keys between runs, protected by Windows DPAPI.

Scanning the client's memory takes about five seconds and looks like credential
theft to endpoint security tools, so repeating it on every connection is both slow
and noisy. DPAPI binds the stored keys to the current Windows login: the file is
useless on another machine, to another user, or to another program. Nothing is ever
written in the clear, and no password has to be remembered.

WeChat rotates its keys, so a stored key is only ever trusted after it verifies
against the current first page of the database it claims to open.
"""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import sys

if sys.platform == 'win32':
    import ctypes.wintypes as wt
else:
    wt = None

from .cipher import KEY_SIZE, verify_key
from ..infra.diagnostics import error_evidence, merge_evidence

FORMAT = 1
DESCRIPTION = 'GroupRecap WeChat database keys'
# Additional entropy so another program cannot decrypt this file even when it runs
# as the same user. It is not a secret; it only scopes the blob to this application.
ENTROPY = b'grouprecap-wechat-keystore-v1'
UI_FORBIDDEN = 0x1

if sys.platform == 'win32':
    _crypt32 = ctypes.WinDLL('crypt32', use_last_error=True)
    _kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

    class _Blob(ctypes.Structure):
        _fields_ = [('cbData', wt.DWORD), ('pbData', ctypes.POINTER(ctypes.c_char))]

    _crypt32.CryptProtectData.argtypes = [ctypes.POINTER(_Blob), wt.LPCWSTR, ctypes.POINTER(_Blob),
                                          ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(_Blob)]
    _crypt32.CryptProtectData.restype = wt.BOOL
    _crypt32.CryptUnprotectData.argtypes = [ctypes.POINTER(_Blob), ctypes.POINTER(wt.LPWSTR),
                                            ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p,
                                            wt.DWORD, ctypes.POINTER(_Blob)]
    _crypt32.CryptUnprotectData.restype = wt.BOOL
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p
else:  # pragma: no cover - Windows DPAPI requires the Windows API.
    _crypt32 = None
    _kernel32 = None
    _Blob = None


class KeystoreError(RuntimeError):
    """Raised when keys cannot be protected. Never carries key material."""

    def __init__(self, message, *, evidence=None):
        super().__init__(message)
        self.evidence = dict(evidence) if evidence else {}


def _blob(data):
    buffer = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), buffer


def _free(blob):
    if blob.pbData:
        _kernel32.LocalFree(blob.pbData)
        blob.pbData = None


def protect(data):
    """Encrypt bytes for the current user. The result is unreadable elsewhere."""
    if _crypt32 is None:
        raise KeystoreError('Windows 凭据密钥保护仅支持 Windows')
    source, keep = _blob(data)
    extra, keep_extra = _blob(ENTROPY)
    output = _Blob()
    try:
        ctypes.set_last_error(0)
        if not _crypt32.CryptProtectData(ctypes.byref(source), DESCRIPTION, ctypes.byref(extra),
                                         None, None, UI_FORBIDDEN, ctypes.byref(output)):
            err = ctypes.get_last_error() or None
            raise KeystoreError('无法用 Windows 凭据保护密钥',
                                evidence={'subReason': 'keystore_protect_failed',
                                          'failureStage': 'keystore_load', 'osError': err})
        return ctypes.string_at(output.pbData, output.cbData)
    finally:
        _free(output)
        del keep, keep_extra


def unprotect(data):
    """Decrypt bytes protected by `protect`. Raises when they are not ours to read."""
    if _crypt32 is None:
        raise KeystoreError('Windows 凭据密钥保护仅支持 Windows')
    source, keep = _blob(data)
    extra, keep_extra = _blob(ENTROPY)
    output = _Blob()
    try:
        ctypes.set_last_error(0)
        if not _crypt32.CryptUnprotectData(ctypes.byref(source), None, ctypes.byref(extra),
                                           None, None, UI_FORBIDDEN, ctypes.byref(output)):
            err = ctypes.get_last_error() or None
            raise KeystoreError('已保存的密钥无法读取',
                                evidence={'subReason': 'keystore_unprotect_failed',
                                          'failureStage': 'keystore_load', 'osError': err})
        return ctypes.string_at(output.pbData, output.cbData)
    finally:
        _free(output)
        del keep, keep_extra


def _tighten(path):
    """Restrict a freshly written file to the current user where the platform allows."""
    if os.name != 'nt':
        os.chmod(path, 0o600)
        return
    # Windows inherits the parent folder's ACL, and the data directory already lives
    # under the user's own profile. Clear the inherited read-only bit so a later
    # save can replace the file, and leave the ACL to the folder.


class Keystore:
    """Database keys indexed by the salt of the database they open."""

    def __init__(self, path):
        self.path = Path(path)

    def load(self, salts):
        """Return the subset of stored keys that still verify against `salts`.

        `salts` maps a salt hex string to the current first page of that database.
        A stored key that no longer verifies is dropped, so key rotation falls back
        to a memory scan without the caller having to notice.
        """
        try:
            raw = self.path.read_bytes()
        except OSError:
            return {}
        try:
            payload = json.loads(unprotect(raw).decode('utf-8'))
        except (KeystoreError, ValueError, UnicodeDecodeError):
            # A different machine, a different user, or a damaged file. The caller
            # simply scans memory again, so this is not worth reporting.
            return {}
        if not isinstance(payload, dict) or payload.get('format') != FORMAT:
            return {}
        stored = payload.get('keys')
        if not isinstance(stored, dict):
            return {}
        usable = {}
        for salt, page in salts.items():
            value = stored.get(salt)
            if not isinstance(value, str) or len(value) != KEY_SIZE * 2:
                continue
            try:
                key = bytes.fromhex(value)
            except ValueError:
                continue
            if verify_key(key, page):
                usable[salt] = key
        return usable

    def save(self, keys):
        """Store keys, keeping any previously saved entry that is still present."""
        existing = {}
        try:
            payload = json.loads(unprotect(self.path.read_bytes()).decode('utf-8'))
            if isinstance(payload, dict) and isinstance(payload.get('keys'), dict):
                existing = {salt: value for salt, value in payload['keys'].items()
                            if isinstance(salt, str) and isinstance(value, str)}
        except (OSError, KeystoreError, ValueError, UnicodeDecodeError):
            existing = {}
        existing.update({salt: key.hex() for salt, key in keys.items()})
        body = json.dumps({'format': FORMAT, 'keys': existing}, sort_keys=True).encode('utf-8')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        scratch = self.path.with_name(self.path.name + '.tmp')
        try:
            scratch.write_bytes(protect(body))
            _tighten(scratch)
            scratch.replace(self.path)
        except OSError as error:
            scratch.unlink(missing_ok=True)
            raise KeystoreError(
                '无法保存密钥到本地数据目录',
                evidence=merge_evidence({'subReason': 'keystore_io_failed', 'failureStage': 'keystore_load'},
                                        error_evidence(error)),
            ) from None
        return len(existing)

    def clear(self):
        """Forget every stored key. Missing files are not an error."""
        try:
            self.path.unlink(missing_ok=True)
            return True
        except OSError:
            return False

    def exists(self):
        return self.path.is_file()
