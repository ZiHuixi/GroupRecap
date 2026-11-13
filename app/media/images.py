"""Compress pictures by their bytes, retaining all animation frames and timing."""

from io import BytesIO
from PIL import Image, ImageSequence

MAX_SOURCE_BYTES = 25_000_000
MAX_PIXELS = 32_000_000


def prepare(data, edge=256):
    if not data or len(data) > MAX_SOURCE_BYTES:
        raise ValueError("原图为空或超过单文件 25 MB 上限")
    with Image.open(BytesIO(data)) as image:
        if image.width * image.height > MAX_PIXELS:
            raise ValueError("图片尺寸过大")
        frames = getattr(image, "n_frames", 1)
        animated = frames > 1
        original_mime = Image.MIME.get(image.format)
        if original_mime not in {"image/png", "image/jpeg", "image/gif", "image/webp"}:
            raise ValueError("不支持的图片格式")
        # A GIF without a loop extension plays once; retain it rather than
        # introducing WebP infinite-loop semantics.
        if animated and image.format == "GIF" and "loop" not in image.info:
            return data, dict(mime=original_mime, animated=True, frames=frames, compressed=False)
        # Avoid decoding an unbounded animation into memory. Preserve the source
        # instead of flattening it; the report budget still applies afterwards.
        if animated and (frames > 600 or frames * image.width * image.height > 80_000_000):
            return data, dict(mime=original_mime, animated=True, frames=frames, compressed=False)
        rendered, durations = [], []
        for frame in ImageSequence.Iterator(image):
            durations.append(int(frame.info.get("duration", 100)))
            copy = frame.convert("RGBA")
            copy.thumbnail((edge, edge), Image.Resampling.LANCZOS)
            rendered.append(copy)
        target = BytesIO()
        rendered[0].save(
            target,
            format="WEBP",
            quality=76,
            method=4,
            save_all=animated,
            append_images=rendered[1:],
            duration=durations if animated else 0,
            loop=int(image.info.get("loop", 0)),
        )
        output = target.getvalue()
        with Image.open(BytesIO(output)) as check:
            # WebP may combine identical consecutive frames. Retain an animation
            # only when total duration and loop metadata survive encoding.
            retained = getattr(check, "n_frames", 1)
            timing = []
            for i in range(retained):
                check.seek(i)
                check.load()
                timing.append(int(check.info.get("duration", 0)))
            if animated and (
                retained < 2
                or sum(timing) != sum(durations)
                or check.info.get("loop", 0) != image.info.get("loop", 0)
            ):
                return data, dict(
                    mime=original_mime, animated=True, frames=frames, compressed=False
                )
        if len(output) >= len(data):
            return data, dict(
                mime=original_mime, animated=animated, frames=frames, compressed=False
            )
        return output, dict(mime="image/webp", animated=animated, frames=retained, compressed=True)
