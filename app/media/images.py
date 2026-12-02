"""Bound the size and decoding cost of report pictures and animations."""

from io import BytesIO
from PIL import Image, ImageOps, ImageSequence

MAX_SOURCE_BYTES = 25_000_000
MAX_PIXELS = 32_000_000
MAX_ANIMATION_BYTES = 1_000_000
MAX_ANIMATION_PIXELS = 300_000_000
MAX_ANIMATION_FRAMES = 180
ANIMATION_REVISION = 1


def needs_animation_refresh(asset):
    return asset.get("animated") and (
        asset.get("bytes", 0) > MAX_ANIMATION_BYTES
        or asset.get("mime") == "image/gif" and asset.get("animationRevision") != ANIMATION_REVISION
    )


def _webp(frames, quality, durations=(), loop=0, **options):
    target = BytesIO()
    frames[0].save(target, format="WEBP", quality=quality, method=4, save_all=bool(durations),
                   append_images=frames[1:], duration=list(durations) if durations else 0, loop=loop, **options)
    return target.getvalue()


def _animation(image, data, mime, edge, count):
    if count * image.width * image.height > MAX_ANIMATION_PIXELS or count > 3_600:
        raise ValueError("动图解码开销超出报告限制")
    # WebP uses one play when no GIF loop extension was present.
    loop = int(image.info.get("loop", 1 if image.format == "GIF" else 0))
    if image.format == "GIF" and "loop" not in image.info and max(image.size) <= edge and len(data) <= MAX_ANIMATION_BYTES:
        # Keep a small single-play GIF and its exact timing when it needs no resizing.
        for frame in ImageSequence.Iterator(image):
            frame.load()
        return data, dict(mime=mime, animated=True, frames=count, compressed=False,
                          animationRevision=ANIMATION_REVISION)

    interval = (count + MAX_ANIMATION_FRAMES - 1) // MAX_ANIMATION_FRAMES
    frames, durations = [], []
    for index, frame in enumerate(ImageSequence.Iterator(image)):
        frame.load()
        duration = max(1, int(frame.info.get("duration", 100)))
        if index % interval == 0:
            resized = frame.convert("RGBA")
            resized.thumbnail((edge, edge), Image.Resampling.LANCZOS)
            frames.append(resized)
            durations.append(duration)
        else:
            durations[-1] += duration
    total_duration = sum(durations)
    original_fits = max(image.size) <= edge and len(data) <= MAX_ANIMATION_BYTES
    for quality, stride, max_edge in ((72, 1, edge), (57, 1, edge), (53, 2, min(edge, 192)),
                                      (44, 3, min(edge, 128)), (40, 4, min(edge, 96)),
                                      (32, 6, min(edge, 64))):
        stride = min(stride, len(frames) - 1)
        batch = frames[::stride]
        timing = [sum(durations[i:i + stride]) for i in range(0, len(frames), stride)]
        if max_edge < edge:
            batch = [frame.copy() for frame in batch]
            for frame in batch:
                frame.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
        if max(timing) >= 1 << 24:
            continue  # A WebP frame stores its duration in 24 bits.
        output = _webp(batch, quality, timing, loop)
        if original_fits and len(data) <= len(output):
            break
        if len(output) > MAX_ANIMATION_BYTES:
            continue
        with Image.open(BytesIO(output)) as check:
            retained = getattr(check, "n_frames", 1)
            if retained < 2 or check.info.get("loop") != loop:
                continue
            actual_duration = 0
            for frame in ImageSequence.Iterator(check):
                frame.load()
                actual_duration += int(frame.info.get("duration", 0))
            if actual_duration == total_duration:
                return output, dict(mime="image/webp", animated=True, frames=retained, compressed=True,
                                    animationRevision=ANIMATION_REVISION)
    if original_fits:
        return data, dict(mime=mime, animated=True, frames=count, compressed=False,
                          animationRevision=ANIMATION_REVISION)
    raise ValueError("动图无法压缩至单张报告素材上限（1 MB）")


def prepare(data, edge=256):
    if not data or len(data) > MAX_SOURCE_BYTES:
        raise ValueError("原图为空或超过单文件 25 MB 上限")
    with Image.open(BytesIO(data)) as image:
        if image.width * image.height > MAX_PIXELS:
            raise ValueError("图片尺寸过大")
        mime = Image.MIME.get(image.format)
        if mime not in {"image/png", "image/jpeg", "image/gif", "image/webp"}:
            raise ValueError("不支持的图片格式")
        count = getattr(image, "n_frames", 1)
        if count > 1:
            return _animation(image, data, mime, edge, count)
        resized = image.convert("RGBA")
        resized.thumbnail((edge, edge), Image.Resampling.LANCZOS)
        output = _webp([resized], 76)
        if len(output) >= len(data):
            return data, dict(mime=mime, animated=False, frames=1, compressed=False)
        return output, dict(mime="image/webp", animated=False, frames=1, compressed=True)


def compact_for_export(data, edge, quality, check):
    """Re-encode a deployed image when it saves bytes, retaining every animation frame."""
    if len(data) > MAX_SOURCE_BYTES:
        return None
    try:
        with Image.open(BytesIO(data)) as image:
            width, height = image.size
            count = getattr(image, "n_frames", 1)
            if (width * height > MAX_PIXELS or count > MAX_ANIMATION_FRAMES
                    or width * height * count > MAX_ANIMATION_PIXELS):
                return None
            if count > 1 and not (image.format == "WEBP" or image.format == "GIF" and image.info.get("loop") == 0):
                return None
            loop = image.info.get("loop", 0)
            durations = []
            frames = []
            for frame in ImageSequence.Iterator(image):
                check()
                frame.load()
                if count > 1:
                    durations.append(frame.info.get("duration", 0))
                resized = ImageOps.exif_transpose(frame).convert("RGBA")
                resized.thumbnail((edge, edge), Image.Resampling.LANCZOS)
                frames.append(resized)
            check()
            output = _webp(frames, quality, durations, loop, icc_profile=image.info.get("icc_profile"))
        if len(output) >= len(data):
            return None
        if durations:
            with Image.open(BytesIO(output)) as image:
                if image.n_frames != count or image.info.get("loop") != loop:
                    return None
                for frame, duration in zip(ImageSequence.Iterator(image), durations):
                    check()
                    frame.load()
                    if frame.info.get("duration") != duration:
                        return None
        return "image/webp", output
    except (OSError, ValueError, OverflowError, Image.DecompressionBombError):
        return None
