"""Bounded verification of optional attachments explicitly supplied in a snapshot."""
from __future__ import annotations

from contextlib import nullcontext
from hashlib import md5, sha256
from pathlib import Path
import shutil
from uuid import uuid4

from PIL import Image

from ..corpus.store import DISK_RESERVE_BYTES
from ..infra.diagnostics import error_evidence, merge_evidence
from ..media.local import read_image
from .source import SnapshotError, _local_path, _stamp

MAX_BYTES = 512 * 1024 * 1024
CHUNK = 1024 * 1024


def _image(path):
    try:
        read_image(path)
        return True
    except (OSError, ValueError, Image.DecompressionBombError):
        return False


def _valid(kind, path, header, role):
    if kind in ('image', 'sticker', 'avatar') or role == 'thumbnail':
        return _image(path)
    if kind == 'audio':
        return header.startswith(b'RIFF') and header[8:12] == b'WAVE'
    if kind == 'video':
        return len(header) >= 12 and header[4:8] == b'ftyp'
    return True


def verify(path, stamp, kind, role, expect_md5='', *, destination=None, stopped=lambda: False):
    """Return evidence and optionally archive the exact bytes under their digest."""
    if stamp is None:
        return 'sourceMissing', '', 0
    digest, original, size = sha256(), md5(usedforsecurity=False), 0
    target_dir = Path(destination) if destination is not None else None
    if target_dir:
        if shutil.disk_usage(target_dir.parent).free - stamp[1] < DISK_RESERVE_BYTES:
            raise SnapshotError('磁盘可用空间不足，无法归档附件',
                                evidence={'subReason': 'disk_space_low', 'failureStage': 'attachment_verify'})
        target_dir.mkdir(exist_ok=True)
    scratch = target_dir / ('pending-' + uuid4().hex + '.tmp') if target_dir else None
    try:
        path = _local_path(path)
        if _stamp(path) != stamp:
            raise SnapshotError('授权附件已变化，请重新读取并预览', reason='changed',
                                evidence={'subReason': 'snapshot_changed', 'failureStage': 'attachment_verify'})
        if not 0 < stamp[1] <= MAX_BYTES:
            return 'decodeFailed', '', 0
        with path.open('rb') as source, scratch.open('xb') if scratch else nullcontext() as output:
            header = source.read(16)
            source.seek(0)
            while chunk := source.read(CHUNK):
                if stopped():
                    raise InterruptedError
                size += len(chunk)
                if size > stamp[1]:
                    raise SnapshotError('授权附件已变化，请重新读取并预览', reason='changed',
                                        evidence={'subReason': 'snapshot_changed', 'failureStage': 'attachment_verify'})
                digest.update(chunk)
                if expect_md5 and role == 'original':
                    original.update(chunk)
                if output:
                    output.write(chunk)
        valid = _valid(kind, scratch or path, header, role)
        if _stamp(path) != stamp or size != stamp[1]:
            raise SnapshotError('授权附件已变化，请重新读取并预览', reason='changed',
                                evidence={'subReason': 'snapshot_changed', 'failureStage': 'attachment_verify'})
        if expect_md5 and role == 'original' and original.hexdigest() != expect_md5:
            valid = False
        key = digest.hexdigest()
        if scratch:
            target = target_dir / (key + '.bin')
            if not target.exists():
                scratch.replace(target)
        return (role if valid else 'decodeFailed'), key, size
    except FileNotFoundError:
        return 'sourceMissing', '', 0
    except OSError as error:
        if scratch:
            raise SnapshotError(
                '归档附件读写失败，请核对源文件和本地数据目录',
                evidence=merge_evidence({'subReason': 'attachment_io_failed', 'failureStage': 'attachment_verify'},
                                        error_evidence(error)),
            ) from None
        return 'decodeFailed', '', 0
    finally:
        if scratch:
            scratch.unlink(missing_ok=True)
