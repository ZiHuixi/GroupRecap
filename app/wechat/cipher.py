"""Read WeChat 4.x SQLCipher databases as standalone plaintext SQLite copies.

WeChat 4.x uses SQLCipher 4 parameters: 4096 byte pages, PBKDF2-HMAC-SHA512 with
256000 iterations, HMAC-SHA512 per page and an 80 byte reserve (16 byte IV plus
64 byte MAC). The first 16 bytes of the file are the per-database salt.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import hmac as hmac_module
import os
from pathlib import Path
import shutil
import sqlite3
import struct
import tempfile

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from ..infra.diagnostics import error_evidence

PAGE_SIZE = 4096
KEY_SIZE = 32
SALT_SIZE = 16
IV_SIZE = 16
HMAC_SIZE = 64
RESERVE_SIZE = IV_SIZE + HMAC_SIZE
KDF_ITERATIONS = 256000
SQLITE_HEADER = b'SQLite format 3\x00'
WAL_HEADER_SIZE = 32
WAL_FRAME_HEADER_SIZE = 24
WAL_MAGIC = {0x377F0682, 0x377F0683}
PAGE_BATCH = 512


class DecryptError(ValueError):
    """Messages are safe for logs and the workbench."""

    def __init__(self, message, *, evidence=None):
        super().__init__(message)
        self.evidence = dict(evidence) if evidence else {}


def is_encrypted(page):
    """True when a first page looks like an encrypted SQLCipher database."""
    return len(page) >= PAGE_SIZE and page[:16] != SQLITE_HEADER


def derive_key(passphrase, salt):
    return hashlib.pbkdf2_hmac('sha512', passphrase, salt, KDF_ITERATIONS, dklen=KEY_SIZE)


def verify_key(key, page):
    """Check a candidate key against the first page's per-page HMAC."""
    if len(key) != KEY_SIZE or len(page) < PAGE_SIZE:
        return False
    mac_salt = bytes(value ^ 0x3A for value in page[:SALT_SIZE])
    mac_key = hashlib.pbkdf2_hmac('sha512', key, mac_salt, 2, dklen=KEY_SIZE)
    mac = hmac_module.new(mac_key, page[SALT_SIZE:PAGE_SIZE - RESERVE_SIZE + IV_SIZE], hashlib.sha512)
    mac.update(struct.pack('<I', 1))
    return hmac_module.compare_digest(mac.digest(), page[PAGE_SIZE - HMAC_SIZE:PAGE_SIZE])


def _decrypt_page(key, page, number):
    if len(page) < PAGE_SIZE:
        page = page + b'\x00' * (PAGE_SIZE - len(page))
    iv = page[PAGE_SIZE - RESERVE_SIZE:PAGE_SIZE - RESERVE_SIZE + IV_SIZE]
    decryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    if number == 1:
        body = page[SALT_SIZE:PAGE_SIZE - RESERVE_SIZE]
        return SQLITE_HEADER + decryptor.update(body) + decryptor.finalize() + b'\x00' * RESERVE_SIZE
    body = page[:PAGE_SIZE - RESERVE_SIZE]
    return decryptor.update(body) + decryptor.finalize() + b'\x00' * RESERVE_SIZE


def _merge_wal(database, wal_path, key, *, stopped=lambda: False):
    """Apply committed WAL frames. SQLCipher encrypts only the page payload of a frame."""
    applied = 0
    with open(wal_path, 'rb') as wal:
        header = wal.read(WAL_HEADER_SIZE)
        if len(header) < WAL_HEADER_SIZE:
            return 0
        magic, _version, page_size = struct.unpack_from('>III', header, 0)
        if magic not in WAL_MAGIC or page_size not in (0, PAGE_SIZE):
            raise DecryptError('WAL 文件头无效，请稍后重试',
                               evidence={'subReason': 'wal_header_invalid', 'failureStage': 'decrypt'})
        salts = struct.unpack_from('>II', header, 16)
        size = os.fstat(wal.fileno()).st_size
        last_commit = committed_pages = 0
        while wal.tell() + WAL_FRAME_HEADER_SIZE + PAGE_SIZE <= size:
            frame = wal.read(WAL_FRAME_HEADER_SIZE)
            number, commit = struct.unpack_from('>II', frame, 0)
            wal.seek(PAGE_SIZE, os.SEEK_CUR)
            if not number:
                break
            # Frames from an older WAL generation must not overwrite newer pages.
            if struct.unpack_from('>II', frame, 8) == salts and commit:
                last_commit, committed_pages = wal.tell(), commit
        if not last_commit:
            return 0
        wal.seek(WAL_HEADER_SIZE)
        with open(database, 'r+b') as target:
            while wal.tell() < last_commit:
                if stopped():
                    raise InterruptedError
                frame = wal.read(WAL_FRAME_HEADER_SIZE)
                page = wal.read(PAGE_SIZE)
                if len(frame) != WAL_FRAME_HEADER_SIZE or len(page) != PAGE_SIZE:
                    raise DecryptError('WAL 快照不完整，请稍后重试',
                                       evidence={'subReason': 'wal_incomplete', 'failureStage': 'decrypt'})
                number = struct.unpack_from('>I', frame, 0)[0]
                if struct.unpack_from('>II', frame, 8) != salts or number > committed_pages:
                    continue
                target.seek((number - 1) * PAGE_SIZE)
                target.write(_decrypt_page(key, page, number))
                applied += 1
            target.truncate(committed_pages * PAGE_SIZE)
    return applied


def finalize(database):
    """Return a decrypted copy to rollback-journal mode.

    WeChat keeps its databases in WAL mode. The committed frames are already merged
    into the main file, so the sidecars carry nothing. Downstream reads require a
    standalone copy, and a WAL-mode header would make SQLite recreate sidecars.
    """
    with open(database, 'r+b') as handle:
        header = handle.read(20)
        if len(header) == 20 and header[:16] == SQLITE_HEADER:
            handle.seek(18)
            handle.write(b'\x01\x01')  # write version 1, read version 1: rollback journal
    for suffix in ('-wal', '-shm', '-journal'):
        Path(database).with_name(Path(database).name + suffix).unlink(missing_ok=True)


def decrypt_database(source, target, key, *, stopped=lambda: False):
    """Copy an encrypted database (and its committed WAL) to a plaintext SQLite file."""
    source = Path(source)
    target = Path(target)
    scratch = Path(tempfile.mkdtemp(prefix='grouprecap-wx-'))
    try:
        # The client holds the live files open. Work on a snapshot so a concurrent
        # write cannot produce a torn page mid-read.
        snapshot = scratch / source.name
        shutil.copy2(source, snapshot)
        for suffix in ('-wal', '-shm'):
            sidecar = source.with_name(source.name + suffix)
            if sidecar.is_file():
                shutil.copy2(sidecar, snapshot.with_name(snapshot.name + suffix))
        if stopped():
            raise InterruptedError
        with open(snapshot, 'rb') as handle:
            page = handle.read(PAGE_SIZE)
        if len(page) < PAGE_SIZE:
            raise DecryptError('数据库文件过小，无法解密',
                               evidence={'subReason': 'db_too_small', 'failureStage': 'decrypt'})
        if not verify_key(key, page):
            raise DecryptError('密钥与该数据库不匹配，请重新连接微信',
                               evidence={'subReason': 'key_mismatch', 'failureStage': 'decrypt'})
        target.parent.mkdir(parents=True, exist_ok=True)
        pages = 0
        with open(snapshot, 'rb') as reader, open(target, 'wb') as writer:
            number = 0
            while True:
                if stopped():
                    raise InterruptedError
                page = reader.read(PAGE_SIZE)
                if not page:
                    break
                number += 1
                writer.write(_decrypt_page(key, page, number))
                pages = number
        wal = snapshot.with_name(snapshot.name + '-wal')
        frames = _merge_wal(target, wal, key, stopped=stopped) if wal.is_file() else 0
        finalize(target)
        return pages, frames
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def check_readable(path):
    """Return (ok, error_evidence) when checking whether a decrypted file opens as SQLite."""
    path = Path(path)
    try:
        # sqlite3's context manager ends a transaction but leaves the connection
        # open, which keeps a file lock on Windows. Close it explicitly.
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            if path.name.lower().endswith('_fts.db'):
                db.execute('SELECT count(*) FROM sqlite_master').fetchone()
                return True, {}
            rows = db.execute('PRAGMA quick_check(1)').fetchall()
            ok = bool(rows) and rows[0][0] == 'ok'
            return ok, ({} if ok else {'subReason': 'integrity_check_failed', 'failureStage': 'integrity_check'})
    except (sqlite3.Error, OSError) as error:
        return False, error_evidence(error)
    finally:
        # A read-only open of a WAL-mode file can still create empty sidecars.
        for suffix in ('-wal', '-shm'):
            path.with_name(path.name + suffix).unlink(missing_ok=True)


def readable(path):
    """True when a decrypted file opens as a usable SQLite database.

    FTS databases carry virtual tables that need tokenizer modules, so those fall
    back to reading sqlite_master.
    """
    return check_readable(path)[0]
