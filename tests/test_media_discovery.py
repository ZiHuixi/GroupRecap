"""Portable discovery, identity-safe relocation and deeper native retrieval."""
from hashlib import md5
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import threading
import zlib

from PIL import Image
import pytest

from app.media import discovery, qce


def image(path, color="red"):
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = BytesIO()
    Image.new("RGB", (12, 12), color).save(stream, format="PNG")
    path.write_bytes(stream.getvalue())
    return stream.getvalue()


def raw_cache(path, records=()):
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE messages(id TEXT PRIMARY KEY, raw BLOB)")
        db.executemany("INSERT INTO messages VALUES(?,?)", [
            (row["msgId"], zlib.compress(json.dumps(row).encode())) for row in records])


def locate(config, tmp_path, **kw):
    return discovery.locate(qce.settings(config), home=tmp_path / "home",
                            documents=tmp_path / "redirected-docs", drives=[tmp_path / "drive"],
                            process_dirs=[], probe=False, **kw)


def test_discovers_redirected_documents_nested_drive_accounts_and_custom_qce_exports(tmp_path):
    first = tmp_path / "redirected-docs/Tencent Files/123456/nt_qq/nt_data"
    second = tmp_path / "drive/Tencent Files/Tencent Files/987654/nt_qq/nt_data"
    resource = tmp_path / "home/.qq-chat-exporter/resources/image"
    for path in (first, second, resource):
        path.mkdir(parents=True)
    custom = tmp_path / "different-export-location/group_123456/download-cache.sqlite3"
    raw_cache(custom)
    (tmp_path / "home/.qq-chat-exporter/config.json").write_text(
        json.dumps(dict(outputRootDir=str(custom.parent.parent))), encoding="utf-8")
    result = locate({}, tmp_path)
    rows = {Path(r["path"]): r for r in result["cacheRoots"]}
    assert set(rows) == {first.resolve(), second.resolve(), resource.resolve()}
    assert rows[first.resolve()]["account"] == "123456"
    assert rows[second.resolve()]["account"] == "987654"
    assert [Path(r["path"]) for r in result["rawCaches"]] == [custom.resolve()]
    assert not result["limited"]


def test_custom_search_reports_invalid_paths_and_ignores_unrelated_and_wrong_sqlite(tmp_path):
    root = tmp_path / "my-export"
    raw_cache(root / "group_234567/download-cache.sqlite3")
    unrelated = root / "unrelated/private/photos"
    unrelated.mkdir(parents=True)
    raw_cache(unrelated / "download-cache.sqlite3")
    (root / "download-cache.sqlite3").write_text("not sqlite")
    result = locate(dict(searchRoots=[str(root), str(tmp_path / "missing")],
                         cacheRoots=[str(tmp_path / "gone")], rawCache=str(root / "download-cache.sqlite3")), tmp_path)
    assert len(result["rawCaches"]) == 1
    assert len(result["issues"]) == 3


def test_log_endpoint_is_probed_but_settings_are_not_changed(tmp_path, monkeypatch):
    logs = tmp_path / "home/.qq-chat-exporter/logs"
    logs.mkdir(parents=True)
    (logs / "qce-runtime.log").write_text("bridge ready on port 49999\nbridge ready on port 70000", encoding="utf-8")
    class Bridge:
        def __init__(self, url, **kw):
            self.url = url
        def health(self):
            if self.url.endswith(":49999"):
                return dict(connected=True, account="123456")
            raise ValueError("offline")
        def close(self):
            pass
    monkeypatch.setattr(discovery, "Bridge", Bridge)
    config = qce.settings()
    result = discovery.locate(config, home=tmp_path / "home", documents=tmp_path / "docs",
                              drives=[], process_dirs=[], probe=True)
    assert [r["url"] for r in result["bridges"] if r["connected"]] == ["http://127.0.0.1:49999"]
    assert config == qce.settings()


def test_old_windows_source_path_is_relocated_but_other_accounts_are_rejected(tmp_path):
    root = tmp_path / "123456/nt_qq/nt_data"
    data = image(root / "Emoji/emoji-recv/original.png")
    source = r"D:\old-user\Tencent Files\123456\nt_qq\nt_data\Emoji\emoji-recv\original.png"
    result, evidence = qce.linked_image(dict(sourcePath=source), [str(root)])
    assert result == data and evidence == "relocated-message-cache"
    other = tmp_path / "987654/nt_qq/nt_data"
    image(other / "Emoji/emoji-recv/original.png", "blue")
    with pytest.raises(ValueError):
        qce.linked_image(dict(sourcePath=source), [str(other)])
    duplicate = tmp_path / "another/123456/nt_qq/nt_data"
    image(duplicate / "Emoji/emoji-recv/original.png", "green")
    with pytest.raises(ValueError):
        qce.linked_image(dict(sourcePath=source), [str(root), str(duplicate)])


def test_joint_raw_caches_can_resolve_a_middle_occurrence_after_relocation(tmp_path):
    key = "a" * 32
    root = tmp_path / "123456/nt_qq/nt_data"
    data = image(root / "Emoji/emoji-recv/source.png")
    ref = dict(messageId="5", peerUid="group", seq="5", chatType=2)
    raw = dict(msgId="5", peerUid="group", elements=[dict(elementId="pic", picElement=dict(
        md5HexStr=key, sourcePath=r"C:\old\123456\nt_qq\nt_data\Emoji\emoji-recv\source.png"))])
    first, second = tmp_path / "one.sqlite3", tmp_path / "two.sqlite3"
    raw_cache(first)
    raw_cache(second, [raw])
    class Offline:
        available = False
    result, evidence = qce.acquire(key, [ref], dict(rawCaches=[str(first), str(second)], cacheRoots=[str(root)]), Offline(), tmp_path / "unused")
    assert result == data and evidence == "relocated-message-cache"
    # Matching a different conversation must never establish image identity.
    with pytest.raises(ValueError):
        qce.acquire(key, [{**ref, "peerUid": "another"}], dict(rawCaches=[str(second)], cacheRoots=[str(root)]), Offline(), tmp_path / "unused")


def test_qq_image_folder_suffix_and_malformed_source(tmp_path):
    root = tmp_path / "123456/Image"
    data = image(root / "Group2/original.png")
    source = r"D:\previous-user\Tencent Files\123456\Image\Group2\original.png"
    assert qce.linked_image(dict(sourcePath=source), [str(root)]) == (data, "relocated-message-cache")
    with pytest.raises(ValueError):
        qce.linked_image(dict(sourcePath={"invalid": True}), [str(root)])


def test_renamed_original_is_found_by_size_and_byte_hash_even_in_thumbnail_folder(tmp_path):
    data = image(tmp_path / "Thumb/another-name.jpg")
    key = md5(data).hexdigest()
    original = tmp_path / "Thumb/another-name.jpg"
    result = qce.cache_index([tmp_path, tmp_path / "Thumb"], [key], sizes={key: {len(data)}})
    assert result[key] == [original]
    class Offline:
        available = False
    assert qce.acquire(key, [], {}, Offline(), tmp_path / "unused", result[key]) == (data, "md5-cache")
    # A merely similarly-sized image must not enter the candidates by content.
    assert not qce.cache_index([tmp_path], ["a" * 32], sizes={"a" * 32: {len(data)}})["a" * 32]


def test_size_matching_can_recover_animated_original_without_flattening(tmp_path):
    stream = BytesIO()
    frames = [Image.new("RGB", (12, 12), color) for color in ("red", "blue")]
    frames[0].save(stream, format="GIF", save_all=True, append_images=frames[1:], duration=[80, 120], loop=2)
    data = stream.getvalue()
    path = tmp_path / "Thumb/unrelated_720.jpg"
    path.parent.mkdir()
    path.write_bytes(data)
    key = md5(data).hexdigest()
    result = qce.cache_index([tmp_path], [key], sizes={key: {len(data)}})
    assert result[key] == [path]
    with Image.open(BytesIO(qce.read_image(result[key][0]))) as image_file:
        assert image_file.n_frames == 2 and image_file.info["loop"] == 2


def test_native_retry_reaches_middle_occurrences_and_honors_cancellation(tmp_path):
    refs = [dict(messageId=str(i), seq=str(i), peerUid="group", chatType=2) for i in range(10)]
    data = image(tmp_path / "source.png")
    key = md5(data).hexdigest()
    class Bridge:
        available = True
        def __init__(self):
            self.calls = []
        def messages(self, ref):
            self.calls.append(ref["messageId"])
            if ref["messageId"] == "5":
                return [dict(msgId="5", peerUid="group", elements=[dict(elementId="right", picElement=dict(md5HexStr=key))])]
            return []
        def download(self, ref, element, destination):
            assert ref["messageId"] == "5" and element == "right"
            return data
    bridge = Bridge()
    result, evidence = qce.acquire(key, refs, dict(onlineAttempts=12), bridge, tmp_path / "unused")
    assert result == data and evidence == "qce-native" and "5" in bridge.calls
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(InterruptedError):
        qce.acquire(key, refs, {}, bridge, tmp_path / "unused", cancel=cancel)
    with pytest.raises(InterruptedError):
        qce.cache_index([tmp_path], [key], cancel)


def test_media_discovery_api_does_not_save_unsaved_configuration(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.server import create_app
    seen = []
    def find(config):
        seen.append(config)
        return dict(cacheRoots=[], rawCaches=[], bridges=[], issues=[], limited=False)
    monkeypatch.setattr(discovery, "locate", find)
    with TestClient(create_app(str(tmp_path / "app"))) as client:
        original = client.get("/api/settings/qce").json()
        body = {**original, "searchRoots": [str(tmp_path)]}
        response = client.post("/api/settings/qce/discover", json=body)
        assert response.status_code == 200 and seen[-1] == body
        assert client.get("/api/settings/qce").json() == original
        assert client.post("/api/settings/qce/discover", json={**body, "onlineAttempts": 51}).status_code == 400
        assert client.post("/api/settings/qce/discover", json=body, headers={"Origin":"https://outside.invalid"}).status_code == 403
