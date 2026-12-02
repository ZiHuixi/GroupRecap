"""Regression checks for large animations and existing reports."""

from base64 import b64decode
from io import BytesIO

from PIL import Image, ImageSequence

from app.infra import asset_store
from app.infra.paths import _build
from app.media import images, store


def gif_frames(size, count, *, loop=None):
    frames = [Image.new("RGB", size, (i * 37 % 256, i * 57 % 256, i * 91 % 256)) for i in range(count)]
    stream = BytesIO()
    options = {} if loop is None else {"loop": loop}
    frames[0].save(stream, format="GIF", save_all=True, append_images=frames[1:], duration=40, **options)
    return stream.getvalue()


def animation_properties(payload):
    with Image.open(BytesIO(payload)) as animation:
        duration = 0
        for frame in ImageSequence.Iterator(animation):
            frame.load()
            duration += frame.info["duration"]
        return animation.format, animation.size, animation.n_frames, animation.info.get("loop"), duration


def test_long_gif_is_resized_and_sampled_with_duration_and_loop(monkeypatch):
    monkeypatch.setattr(images, "MAX_ANIMATION_FRAMES", 8)
    data = gif_frames((640, 360), 24, loop=0)
    compressed, meta = images.prepare(data, 256)
    assert len(compressed) <= min(images.MAX_ANIMATION_BYTES, len(data))
    assert meta["animated"] and meta["compressed"]
    assert animation_properties(compressed) == ("WEBP", (256, 144), 8, 0, 960)


def test_export_recompresses_a_legacy_single_play_gif(tmp_path):
    paths = _build(tmp_path, True).ensure()
    snapshot = {"analysisId": "legacy", "provenance": {"uploadId": "legacy"}}
    source = gif_frames((640, 360), 5)
    original = asset_store.publish(paths.assets, "legacy", source)
    asset = dict(status="ready", animated=True, mime="image/gif", edge=256, bytes=len(source), resourceId=original)
    store.save(paths, "legacy", {"options": None, "assets": {"gif": asset}})
    layout = {"scenes": [{"modules": [{"source": "pack.top::main", "payload": {"rows": [{"key": "gif"}]}}]}]}

    bundled = store.bundle(paths, snapshot, layout, {})
    uri = bundled["images"]["gif"]
    assert uri.startswith("data:image/webp;base64,")
    payload = b64decode(uri.split(",", 1)[1])
    assert animation_properties(payload) == ("WEBP", (256, 144), 5, 1, 200)
    updated = store.state(paths, "legacy")["assets"]["gif"]
    assert not images.needs_animation_refresh(updated)
    assert asset_store.read(paths.assets, "legacy", updated["resourceId"]) == payload
    assert store.bundle(paths, snapshot, layout, {}) == bundled
