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
