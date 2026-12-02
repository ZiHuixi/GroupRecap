# -*- coding: utf-8 -*-
"""User-provided ZIP avatars: match accounts and encode local 96x96 WebP assets.

API avatars remain remote image URLs declared in app/declare/avatars.py.
This module never fetches them; explicit canvas export requests are handled
separately by raster_avatars.py.
"""

from __future__ import annotations

import base64
import io
import os
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

#: 输出尺寸（正方形，中心裁切）
AVATAR_SIZE = 96
#: webp 质量
AVATAR_QUALITY = 82
#: 单张体积上限，超过的直接跳过（防止极端原图压完仍偏大）
AVATAR_MAX_BYTES = 16 * 1024
#: 编码线程数。Pillow 的 resize/encode 会释放 GIL，实测 212 张 1.23s -> 0.35s(4) / 0.22s(8)。
AVATAR_THREADS = min(8, os.cpu_count() or 4)

@dataclass(frozen=True, slots=True)
class AvatarAsset:
    """一张处理好的头像。"""

    uin: str
    source_name: str
    width: int
    height: int
    bytes: int
    #: data URI，直接可塞进 img src
    data_uri: str
    #: 压好的 webp 原始字节。候选包要把头像落成独立文件（avatars/<key>.webp），
    #: 有了它就免去从 data_uri 反解 base64 —— 那份解码纯属浪费。
    payload: bytes = b""


@dataclass(slots=True)
class AvatarBundle:
    """一次头像打包的结果。"""

    assets: Dict[str, AvatarAsset] = field(default_factory=dict)
    total_bytes: int = 0
    source_bytes: int = 0
    matched_uins: int = 0
    unmatched_uins: int = 0
    failed: int = 0

    @property
    def total_base64_bytes(self) -> int:
        """JSON 里的实际体积（base64 比原始字节大 4/3）。"""

        return sum(len(asset.data_uri) for asset in self.assets.values())

    def as_data_uris(self) -> Dict[str, str]:
        return {uin: asset.data_uri for uin, asset in self.assets.items()}


def uin_from_filename(filename: str) -> Optional[str]:
    """{昵称}_{uin}.jpg -> uin。"""

    base = os.path.basename(filename)
    stem, _ext = os.path.splitext(base)
    if "_" not in stem:
        return None
    candidate = stem.rsplit("_", 1)[-1].strip()
    return candidate if candidate.isdigit() else None


def image_color_mode(image):
    """Convert palette transparency to an alpha channel before resizing."""
    if "A" in image.mode or "transparency" in image.info:
        return image.convert("RGBA")
    return image if image.mode == "RGB" else image.convert("RGB")


def _encode_image(data: bytes, *, size: int = AVATAR_SIZE) -> Optional[Tuple[bytes, int, int]]:
    """把头像裁成指定尺寸的正方形 WebP。"""

    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(data)) as image:
            # 解码期就降到目标尺寸附近：408 张原图可能有 1000x1000，
            # 全尺寸解码再缩放是纯浪费（实测 2.36s -> 1.23s）。
            image.draft("RGB", (size * 2, size * 2))
            image = image_color_mode(ImageOps.exif_transpose(image))
            square = ImageOps.fit(image, (size, size), method=Image.LANCZOS)
            if square.mode == "RGBA":
                # 透明底在深浅主题下都不好看，统一铺白
                canvas = Image.new("RGB", square.size, (255, 255, 255))
                canvas.paste(square, mask=square.split()[-1])
                square = canvas
            buffer = io.BytesIO()
            square.save(buffer, format="WEBP", quality=AVATAR_QUALITY, method=4)
            return buffer.getvalue(), square.width, square.height
    except Exception:  # noqa: BLE001 - 单张坏图不能中断整份报告
        return None


def load_avatars(
    zip_path: str,
    wanted_uins: Iterable[str],
    *,
    max_bytes: int = AVATAR_MAX_BYTES,
) -> AvatarBundle:
    """从 zip 里按 uin 取头像并压缩。"""

    wanted = {str(u) for u in wanted_uins if u}
    bundle = AvatarBundle()
    if not zip_path or not os.path.exists(zip_path):
        bundle.unmatched_uins = len(wanted)
        return bundle

    bundle.source_bytes = os.path.getsize(zip_path)
    found: Dict[str, Tuple[str, bytes]] = {}

    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            uin = uin_from_filename(info.filename)
            if not uin or uin not in wanted or uin in found:
                continue
            try:
                found[uin] = (info.filename, archive.read(info))
            except Exception:  # noqa: BLE001
                bundle.failed += 1

    items: List[Tuple[str, str, bytes]] = [
        (uin, name, raw) for uin, (name, raw) in found.items()
    ]
    if len(items) > 8:
        with ThreadPoolExecutor(max_workers=AVATAR_THREADS) as pool:
            encoded_all: Sequence[Optional[Tuple[bytes, int, int]]] = list(
                pool.map(lambda item: _encode_image(item[2]), items)
            )
    else:
        encoded_all = [_encode_image(item[2]) for item in items]

    for (uin, name, _raw), encoded in zip(items, encoded_all):
        if encoded is None:
            bundle.failed += 1
            continue
        payload, width, height = encoded
        if len(payload) > max_bytes:
            bundle.failed += 1
            continue
        bundle.assets[uin] = AvatarAsset(
            uin=uin,
            source_name=os.path.basename(name),
            width=width,
            height=height,
            bytes=len(payload),
            data_uri="data:image/webp;base64," + base64.b64encode(payload).decode("ascii"),
            payload=payload,
        )

    bundle.matched_uins = len(bundle.assets)
    bundle.unmatched_uins = max(0, len(wanted) - bundle.matched_uins)
    bundle.total_bytes = sum(asset.bytes for asset in bundle.assets.values())
    return bundle
