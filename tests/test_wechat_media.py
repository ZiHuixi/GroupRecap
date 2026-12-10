"""WeChat sticker downloads stay narrow, verified and serial."""
from hashlib import md5
from io import BytesIO
import json
from pathlib import Path
import threading
from types import SimpleNamespace

import httpx
import pytest
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from PIL import Image

from app.corpus.snapshot import open_export
from app.measure.datasets.resources import is_sticker, sticker_key
from app.media import store
from app.wechat import archive, media
from app.wechat.projection import describe
from app.wechat.source import FORMAT, load
from tests.test_wechat_native import END, GROUP, START, message, write_shard

HOST = "vweixinf.tc.qq.com"
URL = f"http://{HOST}/110/20401/stodownload?m=abc&filekey=3044&bizid=1022"
OPTIONS = {"personalTop": 0, "edge": 256, "memberScope": "all", "memberValue": 1}
AESKEY = "686bcbe5f2dc8344a77e117a5218c3ac"
AESKEY = "686bcbe5f2dc8344a77e117a5218c3ac"


def gif(color="red"):
    stream = BytesIO()
    frames = [Image.new("RGB", (12, 12), color), Image.new("RGB", (12, 12), "blue")]
    frames[0].save(stream, format="GIF", save_all=True, append_images=frames[1:],
                   duration=[80, 120], loop=0)
    return stream.getvalue()


def sticker_xml(digest, url, size=1234):
    # WeChat writes the locator with escaped entities; the parser unescapes it.
    return f'<msg><emoji md5="{digest}" len="{size}" cdnurl="{url.replace("&", "&amp;")}"/></msg>'


def sealed_xml(digest, url, aeskey=AESKEY):
    return (f'<msg><emoji md5="{digest}" len="99" encrypturl="{url.replace("&", "&amp;")}" '
            f'aeskey="{aeskey}"/></msg>')


def encrypt(data, aeskey=AESKEY):
    """The vendor's scheme, used here to build a fixture the reader must undo."""
    key = bytes.fromhex(aeskey)
    pad = 16 - len(data) % 16
    body = data + bytes([pad]) * pad
    encryptor = Cipher(algorithms.AES(key), modes.CBC(key)).encryptor()
    return encryptor.update(body) + encryptor.finalize()


def make_input(folder, digest, url):
    return make_input_rows(folder, [sticker_xml(digest, url)])


def make_input_rows(folder, bodies):
    folder.mkdir(parents=True, exist_ok=True)
    write_shard(folder / "first.db", [
        message(1, 1, 1, "合成文本", seq=1),
        *[message(index + 2, 47, 1, body, seq=index + 2) for index, body in enumerate(bodies)],
    ])
    spec = dict(format=FORMAT, archiveKey="synthetic-alias", wechatVersion="4.2.0.53",
                groups=[dict(id=GROUP, name="合成微信测试群")],
                shards=[{"id": "first", "path": "first.db"}])
    path = folder / "snapshot.json"
    path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    return path


class Job:
    analysis_id = "a" * 32

    def __init__(self):
        self.stage = self.message = ""
        self.progress = 0.0
        self.progress_detail = None
        self.cancel_flag = threading.Event()


def prepare_export(tmp_path, bodies):
    snapshot = load(make_input_rows(tmp_path / "source", bodies))
    group = snapshot.group(GROUP)
    coverage = archive.preview(snapshot, group, START, END)
    result = archive.acquire(tmp_path / "corpus", snapshot, group, START, END, coverage)
    return open_export(tmp_path / "corpus", result["dataset"]), result["dataset"]


def run_fetch(tmp_path, export, keys, handler, monkeypatch):
    paths = SimpleNamespace(root=tmp_path / "app", cache=tmp_path / "app" / "cache",
                            assets=tmp_path / "app" / "assets")
    paths.root.mkdir(parents=True, exist_ok=True)
    real = media.Client
    monkeypatch.setattr(media, "Client", lambda: real(transport=httpx.MockTransport(handler)))
    pruned = []
    monkeypatch.setattr(media, "prune_cache", lambda folder: pruned.append(folder))
    snapshot = {"analysisId": Job.analysis_id, "provenance": {}}
    result = media.fetch(paths, snapshot, {"selected": keys, "options": OPTIONS}, export, Job())
    return result, store.state(paths, Job.analysis_id)["assets"], pruned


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

    assert media.locators(export.messages.path, result["dataset"]["datasetId"], [digest]) == {digest: (URL, "")}
    # An unknown digest and a malformed key both yield nothing rather than an error.
    assert media.locators(export.messages.path, result["dataset"]["datasetId"],
                          ["c" * 32, "not-a-digest"]) == {}


def test_locator_scan_strips_the_sender_prefix(tmp_path):
    """A group message puts the sender in front of its payload; the parser cannot skip it."""
    digest = md5(gif("green")).hexdigest()
    export, dataset = prepare_export(tmp_path, ["test_a:\n" + sticker_xml(digest, URL)])
    assert media.locators(export.messages.path, dataset["datasetId"], [digest]) == {digest: (URL, "")}


def test_an_encrypted_address_is_decrypted_and_still_verified(tmp_path, monkeypatch):
    data = gif("green")
    digest = md5(data).hexdigest()
    export, dataset = prepare_export(tmp_path, [sealed_xml(digest, URL)])
    assert media.locators(export.messages.path, dataset["datasetId"], [digest]) == {digest: (URL, AESKEY)}

    calls = []
    result, assets, _ = run_fetch(tmp_path, export, [digest],
                                  lambda request: calls.append(request) or httpx.Response(200, content=encrypt(data)),
                                  monkeypatch)
    assert len(calls) == 1
    assert result["ready"] == 1 and assets[digest]["status"] == "ready"


def test_a_wrong_key_is_rejected_by_the_padding(tmp_path, monkeypatch):
    data = gif("green")
    digest = md5(data).hexdigest()
    export, _ = prepare_export(tmp_path, [sealed_xml(digest, URL, "0" * 32)])
    result, assets, _ = run_fetch(tmp_path, export, [digest],
                                  lambda request: httpx.Response(200, content=encrypt(data)), monkeypatch)
    assert result["ready"] == 0
    assert assets[digest]["reason"] in ("加密表情包填充无效", "表情包内容校验未通过")


def test_the_plain_address_wins_over_the_encrypted_one(tmp_path):
    data = gif("green")
    digest = md5(data).hexdigest()
    both = (f'<msg><emoji md5="{digest}" len="99" cdnurl="{URL.replace("&", "&amp;")}" '
            f'encrypturl="{URL.replace("&", "&amp;")}&amp;x=1" aeskey="{AESKEY}"/></msg>')
    export, dataset = prepare_export(tmp_path, [both])
    assert media.locators(export.messages.path, dataset["datasetId"], [digest]) == {digest: (URL, "")}


def test_decrypt_refuses_a_malformed_key_or_body():
    with pytest.raises(ValueError, match="密钥"):
        media.decrypt(b"\x00" * 16, "not-hex")
    with pytest.raises(ValueError, match="长度"):
        media.decrypt(b"\x00" * 17, AESKEY)
    with pytest.raises(ValueError, match="填充"):
        media.decrypt(b"\x00" * 32, AESKEY)


def test_a_refusal_stops_the_run_without_asking_again(tmp_path, monkeypatch):
    first, second = md5(gif("red")).hexdigest(), md5(gif("green")).hexdigest()
    export, _ = prepare_export(tmp_path, [sticker_xml(first, URL), sticker_xml(second, URL)])
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(403)

    result, assets, pruned = run_fetch(tmp_path, export, [first, second], handler, monkeypatch)
    assert len(calls) == 1
    assert result["ready"] == 0
    assert assets[first]["status"] == assets[second]["status"] == "missing"
    assert "停止" in assets[first]["reason"]
    assert "未再请求" in assets[second]["reason"]
    assert pruned  # the disposable cache is bounded after every run


def test_a_transient_failure_is_retried_once(tmp_path, monkeypatch):
    data = gif("red")
    digest = md5(data).hexdigest()
    export, _ = prepare_export(tmp_path, [sticker_xml(digest, URL)])
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(503) if len(calls) == 1 else httpx.Response(200, content=data)

    result, assets, _ = run_fetch(tmp_path, export, [digest], handler, monkeypatch)
    assert len(calls) == 2
    assert result["ready"] == 1 and assets[digest]["status"] == "ready"


def test_a_second_transient_failure_gives_up_on_that_picture(tmp_path, monkeypatch):
    digest = md5(gif("red")).hexdigest()
    export, _ = prepare_export(tmp_path, [sticker_xml(digest, URL)])
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(503)

    result, assets, _ = run_fetch(tmp_path, export, [digest], handler, monkeypatch)
    assert len(calls) == 2
    assert result["ready"] == 0 and "503" in assets[digest]["reason"]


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
