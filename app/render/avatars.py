# -*- coding: utf-8 -*-
"""头像：从 QCE 导出的 avatars zip 里按 uin 匹配，压成 96x96 webp 内嵌。

QCE 的 zip 是**平铺**的，没有目录，文件名格式是 {昵称}_{uin}.jpg。
昵称里可能带下划线（实测有），所以只能从右边切一次。

为什么不直接引用原图：原 zip 19.28 MiB / 408 张，内嵌进 report.json 会让
单文件报告变成 20MB+；压到 96x96 webp q82 后约 1MB，是浏览器能一次性
渲染、也能直接塞进 localStorage 的量级。
"""

from __future__ import annotations

import base64
import hashlib
import io
import os
import urllib.request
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

#: 头像接口。无鉴权、免费、覆盖实测 234/234。
#: 等价域名：q.qlogo.cn/headimg_dl?dst_uin=&spec=、thirdqq.qlogo.cn/g?b=qq&nk=&s=
#: 四个域名都没有 CORS 头，所以只能由后端同源代理，不能让浏览器直连。
AVATAR_API_URL = "https://q1.qlogo.cn/g?b=qq&nk=%s&s=%d"
#: 接口支持的档位。140 是"看起来清楚、又不至于拖慢"的折中（实测均 6,780 B）。
AVATAR_API_SIZES = (100, 140, 640)
AVATAR_API_DEFAULT_SIZE = 140
#: 单次请求超时（秒）。实测平均 8.4ms，8 秒足够宽松。
AVATAR_API_TIMEOUT = 8.0
#: 并发数。实测 234 人 8 并发墙钟 1.97s。
AVATAR_API_WORKERS = 8
#: 一次最多取多少人。超过这个量级说明调用方把所有人都塞进来了，应当分页。
AVATAR_API_LIMIT = 300
#: 没设头像的 uin 会返回同一张 5,894 B 的默认图，md5 固定 —— 命中就当"没有头像"。
DEFAULT_AVATAR_MD5 = "4700116072a9eba9330a81fbbe49b7d5"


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


def _encode_image(data: bytes) -> Optional[Tuple[bytes, int, int]]:
    """把任意图片字节压成 96x96 webp。"""

    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(data)) as image:
            # 解码期就降到目标尺寸附近：408 张原图可能有 1000x1000，
            # 全尺寸解码再缩放是纯浪费（实测 2.36s -> 1.23s）。
            image.draft("RGB", (AVATAR_SIZE * 2, AVATAR_SIZE * 2))
            image = ImageOps.exif_transpose(image)
            if image.mode not in ("RGB", "RGBA"):
                image = image.convert("RGBA" if "A" in image.mode else "RGB")
            square = ImageOps.fit(image, (AVATAR_SIZE, AVATAR_SIZE), method=Image.LANCZOS)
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

def _fetch_one(uin: str, size: int, timeout: float) -> Optional[bytes]:
    """取一个人的头像原图字节。失败一律返回 None（单张失败不能中断整份报告）。"""

    url = AVATAR_API_URL % (uin, size)
    request = urllib.request.Request(url, headers={"User-Agent": "qqreport/2"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if getattr(response, "status", 200) != 200:
                return None
            return response.read()
    except Exception:  # noqa: BLE001 - 网络抖动 / 404 / 超时都算失败
        return None


def _is_default_avatar(data: bytes) -> bool:
    """判断是不是腾讯那张「没设头像」的默认图。"""

    if not data:
        return True
    return hashlib.md5(data).hexdigest() == DEFAULT_AVATAR_MD5


def fetch_avatars(
    wanted_uins: Iterable[str],
    *,
    size: int = AVATAR_API_DEFAULT_SIZE,
    timeout: float = AVATAR_API_TIMEOUT,
    workers: int = AVATAR_API_WORKERS,
    limit: int = AVATAR_API_LIMIT,
    max_bytes: int = AVATAR_MAX_BYTES,
) -> AvatarBundle:
    """从腾讯头像接口按 uin 现取，压成 96x96 webp。

    和 load_avatars 的差别只有一个数据来源：那边读 zip，这边读网络。
    产出同样是 AvatarBundle，下游不用分叉。

    limit 是安全阀：一次请求太多人既慢又容易被上游限速，超过就只取前 limit 个
    （排序保持传入顺序，调用方自己决定谁优先）。
    """

    wanted = [str(u) for u in wanted_uins if u]
    if len(wanted) > limit:
        wanted = wanted[:limit]
    wanted = list(dict.fromkeys(wanted))  # 去重且保持顺序
    bundle = AvatarBundle()
    if not wanted:
        return bundle
    size = int(size)
    if size not in AVATAR_API_SIZES:
        size = AVATAR_API_DEFAULT_SIZE
    workers = max(1, min(int(workers), AVATAR_API_WORKERS))

    def job(uin: str) -> Tuple[str, Optional[bytes]]:
        return uin, _fetch_one(uin, size, timeout)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        fetched: List[Tuple[str, Optional[bytes]]] = list(pool.map(job, wanted))

    # 网络那一段并行做完了，编码这一段复用同一套逻辑（也是并行的）
    raw_items = [(uin, raw) for uin, raw in fetched if raw]
    bundle.unmatched_uins = len(wanted) - len(raw_items)
    encoded_all: Sequence[Optional[Tuple[bytes, int, int]]] = []
    if len(raw_items) > 8:
        with ThreadPoolExecutor(max_workers=AVATAR_THREADS) as pool:
            encoded_all = list(pool.map(lambda item: _encode_image(item[1]), raw_items))
    else:
        encoded_all = [_encode_image(item[1]) for item in raw_items]

    for (uin, raw), encoded in zip(raw_items, encoded_all):
        if _is_default_avatar(raw):
            bundle.unmatched_uins += 1
            continue
        if encoded is None:
            bundle.failed += 1
            continue
        payload, width, height = encoded
        if len(payload) > max_bytes:
            bundle.failed += 1
            continue
        bundle.assets[uin] = AvatarAsset(
            uin=uin,
            source_name="qlogo-%s-%d" % (uin, size),
            width=width,
            height=height,
            bytes=len(payload),
            data_uri="data:image/webp;base64," + base64.b64encode(payload).decode("ascii"),
            payload=payload,
        )

    bundle.source_bytes = sum(len(raw) for _uin, raw in raw_items)
    bundle.matched_uins = len(bundle.assets)
    bundle.total_bytes = sum(asset.bytes for asset in bundle.assets.values())
    return bundle
