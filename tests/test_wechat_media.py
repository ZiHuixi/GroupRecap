"""WeChat sticker downloads stay narrow, verified and serial."""
from hashlib import md5
from io import BytesIO
import json

import httpx
import pytest
from PIL import Image

from app.corpus.snapshot import open_export
from app.measure.datasets.resources import is_sticker, sticker_key
from app.wechat import archive, media
from app.wechat.projection import describe
from app.wechat.source import FORMAT, load
from tests.test_wechat_native import END, GROUP, START, message, write_shard

HOST = "vweixinf.tc.qq.com"
URL = f"http://{HOST}/110/20401/stodownload?m=abc&filekey=3044&bizid=1022"


def gif():
    stream = BytesIO()
    frames = [Image.new("RGB", (12, 12), color) for color in ("red", "blue")]
    frames[0].save(stream, format="GIF", save_all=True, append_images=frames[1:],
                   duration=[80, 120], loop=0)
    return stream.getvalue()


def sticker_xml(digest, url, size=1234):
    # WeChat writes the locator with escaped entities; the parser unescapes it.
    return f'<msg><emoji md5="{digest}" len="{size}" cdnurl="{url.replace("&", "&amp;")}"/></msg>'


def make_input(folder, digest, url):
    folder.mkdir(parents=True, exist_ok=True)
    write_shard(folder / "first.db", [
        message(1, 1, 1, "合成文本", seq=1),
        message(2, 47, 1, sticker_xml(digest, url), seq=2),
    ])
    spec = dict(format=FORMAT, archiveKey="synthetic-alias", wechatVersion="4.2.0.53",
                groups=[dict(id=GROUP, name="合成微信测试群")],
                shards=[{"id": "first", "path": "first.db"}])
    path = folder / "snapshot.json"
    path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    return path


def test_wechat_sticker_is_recognised_and_keeps_its_size():
    record = {"sender": "wxid_synthetic", "columns": {
        "local_type": 47, "message_content": sticker_xml("b" * 32, URL),
        "server_id": 2, "create_time": START + 60, "sort_seq": 2, "real_sender_id": 1}}
    _, _, detail, values, _ = describe(record, GROUP)
    resource = values["resources"][0]
    assert resource.kind == "sticker" and is_sticker(resource)
    assert sticker_key(resource) == "b" * 32
    # `len` is the only size a sticker states; without it every estimate is zero.
    assert resource.size == 1234
    assert (values["sticker_count"], values["image_count"]) == (1, 0)
    # The locator proves metadata only and must not reach the analysis model.
    assert "cdnurl" not in detail["media"]["metadata"]
    assert not any("stodownload" in str(value) for value in detail["media"]["metadata"].values())


def test_locator_scan_reads_only_sticker_rows_and_stops_early(tmp_path):
    digest = md5(gif()).hexdigest()
    snapshot = load(make_input(tmp_path / "source", digest, URL))
    group = snapshot.group(GROUP)
    coverage = archive.preview(snapshot, group, START, END)
    result = archive.acquire(tmp_path / "corpus", snapshot, group, START, END, coverage)
    export = open_export(tmp_path / "corpus", result["dataset"])

    found = media.locators(export.messages.path, result["dataset"]["datasetId"], [digest])
    assert found == {digest: URL}
    # An unknown digest and a malformed key both yield nothing rather than an error.
    assert media.locators(export.messages.path, result["dataset"]["datasetId"], ["c" * 32, "not-a-digest"]) == {}


def test_only_the_vendor_download_endpoint_is_allowed():
    assert media.allowed(URL)
    assert media.allowed(URL.replace("http://", "https://"))
    for url in (
        URL.replace(HOST, "evil.test"),
        URL.replace(HOST, f"{HOST}.evil.test"),
        URL.replace("/stodownload", "/anything"),
        URL.replace("http://", "ftp://"),
        URL.replace("http://", "http://user:pass@").replace(HOST, HOST),
        URL + "#fragment",
        URL.replace("http://", "http://").replace(HOST, f"{HOST}:8080"),
    ):
        assert not media.allowed(url), url
    assert not media.allowed(None) and not media.allowed("")


def test_download_requires_the_exact_digest():
    data = gif()
    key = md5(data).hexdigest()
    other = gif() + b"x"

    def handle(request):
        return httpx.Response(200, content=other)

    client = media.Client(transport=httpx.MockTransport(handle))
    try:
        with pytest.raises(ValueError, match="校验"):
            client.acquire(key, URL)
    finally:
        client.close()

    client = media.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=data)))
    try:
        assert client.acquire(key, URL) == data
        with pytest.raises(ValueError, match="下载地址"):
            client.acquire(key, "http://127.0.0.1/private")
    finally:
        client.close()


def test_download_refuses_to_follow_a_redirect_off_the_allowlist():
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(302, headers={"location": "http://127.0.0.1/private"})

    client = media.Client(transport=httpx.MockTransport(handle))
    try:
        with pytest.raises(ValueError):
            client.acquire("a" * 32, URL)
    finally:
        client.close()
    assert calls and all(request.url.host == HOST for request in calls)
