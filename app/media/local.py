"""Bounded local picture reads shared by acquisition adapters."""
from io import BytesIO
from pathlib import Path
import re

from PIL import Image

from .images import MAX_PIXELS, MAX_SOURCE_BYTES


def read_image(path):
    path = Path(path)
    if not path.is_file() or path.stat().st_size > MAX_SOURCE_BYTES:
        raise ValueError('图片文件缺失或过大')
    # Bound the read even if QQ replaces the file between stat and open.
    with path.open('rb') as stream:
        data = stream.read(MAX_SOURCE_BYTES + 1)
    if not data or len(data) > MAX_SOURCE_BYTES:
        raise ValueError('图片文件为空或过大')
    try:
        with Image.open(BytesIO(data)) as image:
            if (image.format not in {'PNG', 'JPEG', 'GIF', 'WEBP'}
                    or image.width * image.height > MAX_PIXELS):
                raise ValueError('缓存文件不是支持的图片或尺寸过大')
            image.verify()
    except Image.DecompressionBombError:
        raise ValueError('图片尺寸过大') from None
    return data


def prune_cache(folder, max_bytes=512_000_000, max_files=1000):
    """Best-effort eviction of an adapter's disposable flat source cache.

    Only files named after a content digest are considered, and only inside the
    folder given. Saved report assets, messages and the vendor's own cache are
    never touched.
    """
    entries = []
    try:
        for path in Path(folder).glob('*.bin'):
            if path.is_symlink() or not re.fullmatch('[0-9a-f]{32}', path.stem):
                continue
            try:
                stat = path.stat()
                entries.append((stat.st_mtime_ns, stat.st_size, path))
            except OSError:
                pass
        total, count = sum(x[1] for x in entries), len(entries)
        for _, size, path in sorted(entries):
            if total <= max_bytes and count <= max_files:
                break
            try:
                path.unlink()
                total -= size
                count -= 1
                path.with_suffix('.json').unlink(missing_ok=True)
            except OSError:
                pass
    except OSError:
        pass


def occurrence_indices(count, limit):
    """Recent, oldest and spread-out occurrences, without duplicates."""
    if not count:
        return []
    positions = [count - 1, 0, count - 2, 1]
    positions += [round(i * (count - 1) / max(1, limit - 1)) for i in range(limit)]
    positions += list(range(count - 1, -1, -1))
    return list(dict.fromkeys(i for i in positions if 0 <= i < count))[:limit]
