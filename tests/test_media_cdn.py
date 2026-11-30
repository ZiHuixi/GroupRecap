"""CDN recovery cannot substitute placeholders, static previews or wrong images."""
from hashlib import md5
from io import BytesIO
import threading
from types import SimpleNamespace

import httpx
from PIL import Image
import pytest

from app.media import cdn


def gif():
    stream = BytesIO()
    frames = [Image.new("RGB", (12, 12), color) for color in ("red", "blue")]
    frames[0].save(stream, format="GIF", save_all=True, append_images=frames[1:],
                   duration=[80, 120], loop=2)
    return stream.getvalue()


REF = dict(peerUid="1234567890", chatType=2)


def test_group_cdn_recovers_exact_animated_original_after_native_failure(tmp_path, monkeypatch):
    from app.media import store, qce
    from app.infra import asset_store
    from app.infra.paths import _build
    from app.infra.jobs import Job
    data = gif()
    key = md5(data).hexdigest()
    calls = []
    def handle(request):
        calls.append(str(request.url))
        assert request.url.host == "gchat.qpic.cn"
        assert key.upper() in request.url.path
        return httpx.Response(200, content=data)
    remote = cdn.Client(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(cdn, "Client", lambda: remote)
    monkeypatch.setattr(store, "connection", lambda paths: qce.settings(dict(autoLocate=False)))
    export = SimpleNamespace(meta=SimpleNamespace(raw={"importFormat": "qce"}),
                             messages=SimpleNamespace(media=lambda keys, *, kind: {key: [REF]}))
    class Offline:
        available = False
        def __init__(self, url):
            pass
        def health(self):
            raise ValueError("offline")
        def close(self):
            pass
    monkeypatch.setattr(qce, "Bridge", Offline)
    paths = _build(tmp_path, True).ensure()
    snapshot = dict(analysisId="cdn-test", provenance={})
    result = store.fetch(paths, snapshot, dict(options={}, selected=[key]), export, Job("cdn"))
    assert result == dict(ready=1, requested=1)
    asset = store.state(paths, "cdn-test")["assets"][key]
    assert asset["evidence"] == "qq-cdn-md5" and asset["animated"]
    saved = asset_store.read(paths.assets, "cdn-test", asset["resourceId"])
    with Image.open(BytesIO(saved)) as image:
        assert image.n_frames == 2 and image.info["loop"] == 2
    assert len(calls) == 1


def test_wrong_image_and_flattened_preview_are_rejected():
    data = gif()
    key = md5(data).hexdigest()
    stream = BytesIO()
    Image.new("RGB", (12, 12), "red").save(stream, format="PNG")
    with pytest.raises(ValueError, match="原图"):
        client = cdn.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=stream.getvalue())))
        try:
            client.acquire(key, [REF])
        finally:
            client.close()


def test_redirects_must_remain_on_explicit_qq_hosts():
    calls = []
    def handle(request):
        calls.append(request)
        return httpx.Response(302, headers={"location":"http://127.0.0.1/private"})
    client = cdn.Client(transport=httpx.MockTransport(handle))
    try:
        with pytest.raises(ValueError):
            client.acquire("a" * 32, [REF])
    finally:
        client.close()
    assert calls and all(r.url.host == "gchat.qpic.cn" for r in calls)
    for url in ["https://gchat.qpic.cn.evil.test/image", "http://gchat.qpic.cn/image",
                "https://gchat.qpic.cn:4000/image", "https://user:pass@gchat.qpic.cn/image"]:
        assert not cdn.allowed(url)


def test_partial_export_download_urls_are_normalized_and_deduplicated():
    refs = [dict(REF, url="/download?appid=1407&fileid=example&spec=0") for _ in range(30)]
    urls = cdn.urls("a" * 32, refs)
    assert len(urls) == 3
    assert urls[-1].startswith("https://multimedia.nt.qq.com.cn/download?")
    assert cdn.urls("url:unverifiable", refs) == []


def test_stream_size_limit_and_cancel(monkeypatch):
    data = gif()
    monkeypatch.setattr(cdn, "MAX_SOURCE_BYTES", 20)
    client = cdn.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=data)))
    try:
        with pytest.raises(ValueError):
            client.acquire(md5(data).hexdigest(), [REF])
        cancel = threading.Event()
        cancel.set()
        with pytest.raises(InterruptedError):
            client.acquire(md5(data).hexdigest(), [REF], cancel)
    finally:
        client.close()


def test_nonimage_with_matching_digest_cannot_be_accepted():
    data = b"QQ resource missing"
    client = cdn.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=data)))
    try:
        with pytest.raises(ValueError):
            client.acquire(md5(data).hexdigest(), [REF])
    finally:
        client.close()


def test_native_signed_url_is_preferred_to_reencoded_local_and_native_copy(tmp_path):
    import json
    import sqlite3
    from app.media import qce
    data = gif()
    key = md5(data).hexdigest()
    preview = tmp_path / "preview.jpg"
    Image.new("RGB", (12, 12), "red").save(preview, format="JPEG")
    raw = dict(msgId="1", peerUid="1234567890", elements=[dict(elementId="pic", picElement=dict(
        md5HexStr=key, sourcePath=str(preview)))])
    cache = tmp_path / "raw.sqlite3"
    with sqlite3.connect(cache) as db:
        db.execute("CREATE TABLE messages(id TEXT PRIMARY KEY,raw TEXT)")
        db.execute("INSERT INTO messages VALUES(?,?)", ("1", json.dumps(raw)))
    class Bridge:
        available = True
        def original_url(self, pic):
            assert pic["md5HexStr"] == key
            return "https://multimedia.nt.qq.com.cn/download?appid=1407&fileid=sample&rkey=private"
        def download(self, *args):
            raise AssertionError("Exact original is available")
    remote = cdn.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200,content=data)))
    try:
        result,evidence = qce.acquire(key, [dict(REF,messageId="1")], dict(rawCache=str(cache)),
                                      Bridge(), tmp_path / "unused", remote=remote)
    finally:
        remote.close()
    assert result == data and evidence == "qce-url-md5"
