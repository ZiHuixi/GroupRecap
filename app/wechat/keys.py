"""Recover the database keys from a running, logged-in Windows WeChat client.

WeChat 4.1+ keeps a `com.Tencent.WCDB.Config.Cipher` configuration object in the
process. Its blob holds an XOR-masked `x'<key><salt>'` literal. The mask and the
object layout are specific to the client build, so every candidate is validated
against the first page HMAC of the database it claims to open before it is used.
"""
from __future__ import annotations

import ctypes
import re
import struct
import sys

if sys.platform == 'win32':
    import ctypes.wintypes as wt
else:
    wt = None

from .cipher import KEY_SIZE, PAGE_SIZE, SALT_SIZE, verify_key

CONFIG_NAME = b'com.Tencent.WCDB.Config.Cipher'
CONFIG_MASK = bytes.fromhex(
    'd2c7442458020000004889442450488b'
    '450048844c2448488944254048584c24'
)
LITERAL = re.compile(rb"[xX]'([0-9a-fA-F]{64,192})'")
MAX_USER_ADDRESS = 0x0000_8000_0000_0000
MAX_BLOB = 1024
CHUNK_SIZE = 2 * 1024 * 1024
MAX_REGION = 500 * 1024 * 1024

PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_VM_READ = 0x0010
MEM_COMMIT = 0x1000
READABLE_PROTECT = {0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80}
TH32CS_SNAPPROCESS = 0x00000002

if sys.platform == 'win32':
    _kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    _advapi32 = ctypes.WinDLL('advapi32', use_last_error=True)

    class _Luid(ctypes.Structure):
        _fields_ = [('LowPart', wt.DWORD), ('HighPart', wt.LONG)]

    class _LuidAndAttributes(ctypes.Structure):
        _fields_ = [('Luid', _Luid), ('Attributes', wt.DWORD)]

    class _TokenPrivileges(ctypes.Structure):
        _fields_ = [('PrivilegeCount', wt.DWORD), ('Privileges', _LuidAndAttributes * 1)]

    class _MemoryBasicInformation(ctypes.Structure):
        _fields_ = [('BaseAddress', ctypes.c_uint64), ('AllocationBase', ctypes.c_uint64),
                    ('AllocationProtect', wt.DWORD), ('_pad1', wt.DWORD),
                    ('RegionSize', ctypes.c_uint64), ('State', wt.DWORD),
                    ('Protect', wt.DWORD), ('Type', wt.DWORD), ('_pad2', wt.DWORD)]

    class _ProcessEntry32(ctypes.Structure):
        _fields_ = [('dwSize', wt.DWORD), ('cntUsage', wt.DWORD), ('th32ProcessID', wt.DWORD),
                    ('th32DefaultHeapID', ctypes.c_size_t), ('th32ModuleID', wt.DWORD),
                    ('cntThreads', wt.DWORD), ('th32ParentProcessID', wt.DWORD),
                    ('pcPriClassBase', ctypes.c_long), ('dwFlags', wt.DWORD),
                    ('szExeFile', ctypes.c_char * 260)]

    _kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    _kernel32.OpenProcess.restype = wt.HANDLE
    _kernel32.GetCurrentProcess.argtypes = []
    _kernel32.GetCurrentProcess.restype = wt.HANDLE
    _kernel32.CloseHandle.argtypes = [wt.HANDLE]
    _kernel32.CloseHandle.restype = wt.BOOL
    _kernel32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                            ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    _kernel32.ReadProcessMemory.restype = wt.BOOL
    _kernel32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p,
                                         ctypes.POINTER(_MemoryBasicInformation), ctypes.c_size_t]
    _kernel32.VirtualQueryEx.restype = ctypes.c_size_t
    _kernel32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
    _kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
    _kernel32.Process32First.argtypes = [wt.HANDLE, ctypes.POINTER(_ProcessEntry32)]
    _kernel32.Process32First.restype = wt.BOOL
    _kernel32.Process32Next.argtypes = [wt.HANDLE, ctypes.POINTER(_ProcessEntry32)]
    _kernel32.Process32Next.restype = wt.BOOL
    _kernel32.K32GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD]
    _kernel32.K32GetProcessMemoryInfo.restype = wt.BOOL
    _advapi32.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE)]
    _advapi32.OpenProcessToken.restype = wt.BOOL
    _advapi32.LookupPrivilegeValueW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, ctypes.POINTER(_Luid)]
    _advapi32.LookupPrivilegeValueW.restype = wt.BOOL
    _advapi32.AdjustTokenPrivileges.argtypes = [wt.HANDLE, wt.BOOL, ctypes.POINTER(_TokenPrivileges),
                                                wt.DWORD, ctypes.POINTER(_TokenPrivileges),
                                                ctypes.POINTER(wt.DWORD)]
    _advapi32.AdjustTokenPrivileges.restype = wt.BOOL
else:  # pragma: no cover - Windows WeChat key recovery requires the Windows API.
    _kernel32 = None
    _advapi32 = None


class KeyRecoveryError(RuntimeError):
    """Raised when no usable key can be recovered. Messages stay user-facing."""

    def __init__(self, message, *, reason='unavailable', evidence=None):
        super().__init__(message)
        self.reason = reason
        self.evidence = dict(evidence) if evidence else {}


def enable_debug_privilege_status():
    """Best effort. Returns (granted, winerror_or_none)."""
    if _kernel32 is None or _advapi32 is None:
        return False, None
    token = wt.HANDLE()
    ctypes.set_last_error(0)
    if not _advapi32.OpenProcessToken(_kernel32.GetCurrentProcess(), 0x0020 | 0x0008, ctypes.byref(token)):
        return False, ctypes.get_last_error() or None
    try:
        luid = _Luid()
        ctypes.set_last_error(0)
        if not _advapi32.LookupPrivilegeValueW(None, 'SeDebugPrivilege', ctypes.byref(luid)):
            return False, ctypes.get_last_error() or None
        privileges = _TokenPrivileges()
        privileges.PrivilegeCount = 1
        privileges.Privileges[0].Luid = luid
        privileges.Privileges[0].Attributes = 0x00000002
        ctypes.set_last_error(0)
        adjusted = _advapi32.AdjustTokenPrivileges(token, False, ctypes.byref(privileges), 0, None, None)
        err = ctypes.get_last_error()
        # A non-admin token reports ERROR_NOT_ALL_ASSIGNED here; that is a plain
        # lack of privilege rather than an interop failure.
        return (bool(adjusted) and err == 0), (err or None)
    finally:
        _kernel32.CloseHandle(token)


def enable_debug_privilege():
    """Best effort. Reading another process's memory usually needs an elevated token."""
    return enable_debug_privilege_status()[0]


def client_processes():
    """PIDs of the running WeChat client, largest working set first.

    The client starts helper processes; the main one holds the configuration object
    and is the largest by a wide margin.
    """
    if _kernel32 is None:
        return []
    snapshot = _kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snapshot:
        return []
    found = []
    try:
        entry = _ProcessEntry32()
        entry.dwSize = ctypes.sizeof(_ProcessEntry32)
        if not _kernel32.Process32First(snapshot, ctypes.byref(entry)):
            return []
        while True:
            if entry.szExeFile.decode('utf-8', 'ignore').lower() == 'weixin.exe':
                found.append(entry.th32ProcessID)
            if not _kernel32.Process32Next(snapshot, ctypes.byref(entry)):
                break
    finally:
        _kernel32.CloseHandle(snapshot)
    return sorted(found, key=_working_set, reverse=True)


def _working_set(pid):
    handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return 0
    try:
        counters = ctypes.create_string_buffer(72)
        if _kernel32.K32GetProcessMemoryInfo(handle, counters, ctypes.sizeof(counters)):
            return struct.unpack_from('<Q', counters.raw, 16)[0]
        return 0
    finally:
        _kernel32.CloseHandle(handle)


def _read(handle, address, size):
    buffer = ctypes.create_string_buffer(size)
    read = ctypes.c_size_t(0)
    if _kernel32.ReadProcessMemory(handle, ctypes.c_void_p(address), buffer, size, ctypes.byref(read)):
        return buffer.raw[:read.value]
    return None


def _regions(handle):
    found, address = [], 0
    info = _MemoryBasicInformation()
    while address < 0x7FFF_FFFF_FFFF:
        if _kernel32.VirtualQueryEx(handle, ctypes.c_void_p(address), ctypes.byref(info),
                                    ctypes.sizeof(info)) == 0:
            break
        if (info.State == MEM_COMMIT and info.Protect in READABLE_PROTECT
                and 0 < info.RegionSize < MAX_REGION):
            found.append((info.BaseAddress, info.RegionSize))
        following = info.BaseAddress + info.RegionSize
        if following <= address:
            break
        address = following
    return found


def _chunks(regions, read, overlap):
    """Read each region in chunks, keeping an overlap so a pattern cannot straddle a boundary."""
    for base, size in regions:
        offset, tail, tail_base = 0, b'', base
        while offset < size:
            current = min(CHUNK_SIZE, size - offset)
            data = tail + (read(base + offset, current) or b'')
            data_base = tail_base if tail else base + offset
            if data:
                yield data_base, data
                tail = data[-overlap:] if overlap else b''
                tail_base = data_base + max(0, len(data) - len(tail)) if overlap else base + offset + current
            else:
                tail, tail_base = b'', base + offset + current
            offset += current


def _unmask(blob):
    return bytes(value ^ CONFIG_MASK[index % len(CONFIG_MASK)] for index, value in enumerate(blob))


def _candidates(blob):
    """Slide a 32-byte window over each hex literal, yielding (key, salt hint) pairs."""
    if not blob or len(blob) > MAX_BLOB:
        return
    for match in LITERAL.finditer(_unmask(blob)):
        run = match.group(1).decode('ascii').lower()
        starts = [0]
        if len(run) > 96:
            starts.extend(range(0, len(run) - 63, 32))
            starts.append(len(run) - 64)
        for start in dict.fromkeys(starts):
            if start < 0 or start + 64 > len(run):
                continue
            try:
                key = bytes.fromhex(run[start:start + 64])
            except ValueError:
                continue
            # Reject low-entropy runs early; every candidate costs an HMAC check.
            if len(set(key)) < 15:
                continue
            yield key, run[start + 64:start + 96] if start + 96 <= len(run) else None


def _uint64(data, offset):
    return struct.unpack_from('<Q', data, offset)[0] if 0 <= offset and offset + 8 <= len(data) else 0


class KeyRecoverer:
    """Recover one key per distinct database salt under an account's db_storage."""

    def __init__(self, salts, *, stopped=lambda: False):
        """`salts` maps a salt hex string to a first page used to validate candidates."""
        self.salts = dict(salts)
        self.keys = {}
        self.stopped = stopped
        self.stats = dict(
            processes=0, opened=0, needles=0, blobs=0, candidates=0,
            openError=None, debugPrivilegeError=None, elevationState='none', elevated=False,
        )

    def _accept(self, key, hint):
        targets = [hint] if hint in self.salts else list(self.salts)
        found = 0
        for salt in targets:
            if salt not in self.keys and verify_key(key, self.salts[salt]):
                self.keys[salt] = key
                found += 1
        return found

    def _scan(self, handle):
        read = lambda address, size: _read(handle, address, size)
        regions = _regions(handle)
        needles = set()
        for base, data in _chunks(regions, read, len(CONFIG_NAME) - 1):
            if self.stopped():
                raise InterruptedError
            position = data.find(CONFIG_NAME)
            while position >= 0:
                needles.add(base + position)
                position = data.find(CONFIG_NAME, position + 1)
        self.stats['needles'] += len(needles)
        if not needles:
            return
        # A reference to the name is a {pointer, length} pair inside a string node.
        patterns = [struct.pack('<Q', address) + struct.pack('<Q', len(CONFIG_NAME)) for address in needles]
        for base, data in _chunks(regions, read, 0x80):
            if len(self.keys) == len(self.salts):
                return
            if self.stopped():
                raise InterruptedError
            for pattern in patterns:
                position = data.find(pattern)
                while position >= 0:
                    node = read(base + position - 0x10, 0x50)
                    if node and len(node) >= 0x40 and _uint64(node, 0x10) in needles \
                            and _uint64(node, 0x18) == len(CONFIG_NAME):
                        config = _uint64(node, 0x28)
                        if 0x10000 <= config < MAX_USER_ADDRESS:
                            holder = read(config + 0x88, 0x28)
                            if holder and len(holder) >= 0x18:
                                pointer, length = _uint64(holder, 0x8), _uint64(holder, 0x10)
                                if 0 < length <= MAX_BLOB and 0x10000 <= pointer < MAX_USER_ADDRESS:
                                    blob = read(pointer, int(length))
                                    if blob and len(blob) == length:
                                        self.stats['blobs'] += 1
                                        for key, hint in _candidates(blob):
                                            self.stats['candidates'] += 1
                                            self._accept(key, hint)
                    position = data.find(pattern, position + 1)

    def _evidence(self, sub_reason, failure_stage):
        evidence = {
            'subReason': sub_reason,
            'failureStage': failure_stage,
            'processCount': self.stats.get('processes', 0),
            'openedCount': self.stats.get('opened', 0),
            'needleCount': self.stats.get('needles', 0),
            'blobCount': self.stats.get('blobs', 0),
            'candidateCount': self.stats.get('candidates', 0),
            'saltCount': len(self.salts),
            'elevationState': self.stats.get('elevationState', 'none'),
        }
        if self.stats.get('openError'):
            evidence['osError'] = self.stats['openError']
        if self.stats.get('debugPrivilegeError'):
            evidence['debugPrivilegeError'] = self.stats['debugPrivilegeError']
        return evidence

    def recover(self):
        if sys.platform != 'win32' or _kernel32 is None:
            raise KeyRecoveryError(
                '微信数据库自动读取仅支持 Windows 客户端',
                reason='unsupported',
                evidence=self._evidence('unsupported_platform', 'key_recovery'),
            )
        if not self.salts:
            raise KeyRecoveryError(
                '没有找到需要解密的微信数据库',
                reason='unavailable',
                evidence=self._evidence('no_salts', 'key_recovery'),
            )
        # Reading another process's memory usually works without elevation when the
        # client runs as the same user, so try that first and only ask for more
        # privileges once a plain attempt has actually failed.
        processes = client_processes()
        self.stats['processes'] = len(processes)
        if not processes:
            raise KeyRecoveryError(
                '未检测到正在运行的微信，请先启动并登录微信',
                reason='not_ready',
                evidence=self._evidence('client_not_running', 'process_scan'),
            )
        self.stats['elevated'] = False
        self.stats['elevationState'] = 'none'
        opened = self._scan_all(processes)
        if not self.keys and not opened:
            granted, priv_err = enable_debug_privilege_status()
            self.stats['elevated'] = True
            self.stats['elevationState'] = 'granted' if granted else 'denied'
            self.stats['debugPrivilegeError'] = priv_err
            self.stats['openError'] = None
            opened = self._scan_all(processes)
        if not self.keys:
            if not opened:
                reason, sub_reason, stage = 'unavailable', 'process_open_failed', 'process_open'
            elif not self.stats.get('needles'):
                reason, sub_reason, stage = 'not_ready', 'config_not_found', 'memory_scan'
            else:
                reason, sub_reason, stage = 'unavailable', 'key_not_verified', 'key_verify'
            raise KeyRecoveryError(
                self._diagnose(opened),
                reason=reason,
                evidence=self._evidence(sub_reason, stage),
            )
        return self.keys

    def _scan_all(self, processes):
        """Scan every client process. Returns how many could be opened at all."""
        opened = 0
        for pid in processes:
            if len(self.keys) == len(self.salts) or self.stopped():
                break
            ctypes.set_last_error(0)
            handle = _kernel32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
            if not handle:
                err = ctypes.get_last_error()
                if err and not self.stats.get('openError'):
                    self.stats['openError'] = err
                continue
            opened += 1
            try:
                self._scan(handle)
            finally:
                _kernel32.CloseHandle(handle)
        self.stats['opened'] = opened
        return opened

    def _diagnose(self, opened):
        """Explain a failed scan without leaking paths or key material."""
        if not opened:
            return ('无法打开微信进程。请确认微信不是以管理员身份运行，'
                    '并暂时关闭拦截内存读取的安全软件后重试')
        if not self.stats.get('needles'):
            return ('未能在微信进程内找到数据库配置。请确认微信已登录并打开过聊天，'
                    '然后重试')
        return '找到数据库配置但未取得可用密钥，请重新登录微信后重试'
