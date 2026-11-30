"""Demand deduplication, native addressing, animation and bounded delivery."""

from hashlib import md5
from io import BytesIO
import json

import httpx
from PIL import Image
import pytest

from app.media.images import prepare
from app.media.plan import demand, settings
from app.media.qce import Bridge, acquire, matching_elements


def analysis(lists):
    return {
        "measures": {
            "pack.top": {
                "personal": {
                    "rows": {
                        str(pid): {
                            "x": {
                                "top": [dict(md5=key, count=10 - i) for i, key in enumerate(rows)]
                            }
                        }
                        for pid, rows in enumerate(lists)
                    }
                }
            }
        }
    }


PERSONAL = {"scenes": [{"modules": [{"source": "pack.top::personal"}]}]}


def test_two_thousand_people_share_fifty_pictures_and_still_get_ten_each():
    snapshot = analysis([[str((person + i) % 50) for i in range(10)] for person in range(2000)])
    result = demand(snapshot, {}, PERSONAL)
    assert result["recommendedPersonalTop"] == 10
    assert len(result["selected"]) == 50
    assert len(result["personal"]) == 2000
    assert all(len(rows) == 10 for rows in result["personal"].values())
    assert not result["affectedMembers"]


def test_distinct_budget_and_placed_module_counts_are_enforced():
    snapshot = analysis([[str(p * 10 + i) for i in range(10)] for p in range(40)])
    group = {
        "scenes": [
            {
                "modules": [
                    {
                        "source": "pack.top::main",
                        "options": {"visibleCount": 10},
                        "payload": {"bins": [{"key": "group" + str(i)} for i in range(30)]},
                    }
                ]
            }
        ]
    }
    result = demand(snapshot, group, PERSONAL)
    assert result["recommendedPersonalTop"] == 2
    assert result["groupDistinct"] == 10
    assert len(result["selected"]) == 100
    assert result["omitted"] == 310
    assert result["selected"][:10] == ["group" + str(i) for i in range(10)]
    assert demand(snapshot, {}, {})["selected"] == []
    with pytest.raises(ValueError):
        settings({"limit": 101})


def test_a_single_personal_favorite_can_exceed_budget_without_lying_about_coverage():
    result = demand(analysis([[str(i)] for i in range(200)]), {}, PERSONAL)
    assert result["recommendedPersonalTop"] == 1
    assert not result["recommendationComplete"]
    assert result["affectedMembers"] == result["omitted"] == 100


def test_missing_pictures_draw_from_deeper_group_and_personal_candidates():
    group = {"scenes": [{"modules": [{
        "inputSources": {"pictures": "pack.top::main"},
        "inputs": {"pictures": {"rows": [{"key": key} for key in ("g1", "g2", "g3")]}},
        "options": {"visibleCount": 2},
    }]}]}
    expanded = demand(analysis([["p1", "p2", "p3"]]), group, PERSONAL,
                      {"personalTop": 2}, unavailable={"g1", "p1"})
    assert expanded["selected"] == ["g2", "g3", "p2", "p3"]
    assert [row["md5"] for row in expanded["personal"]["0"]] == ["p2", "p3"]


def test_animated_source_keeps_motion_and_frame_timing():
    out = BytesIO()
    frames = [Image.new("RGBA", (512, 512), color) for color in ("red", "green", "blue")]
    frames[0].save(
        out, format="GIF", save_all=True, append_images=frames[1:], duration=[80, 120, 160], loop=2
    )
    encoded, info = prepare(out.getvalue(), 192)
    assert info["animated"] and info["frames"] == 3
    with Image.open(BytesIO(encoded)) as check:
        assert check.n_frames == 3 and check.info["loop"] == 2
        durations = []
        for i in range(check.n_frames):
            check.seek(i)
            check.load()
            durations.append(check.info["duration"])
        assert durations == [80, 120, 160]


def test_native_query_falls_back_and_downloads_only_requested_element(tmp_path):
    calls = []
    png = BytesIO()
    Image.new("RGB", (16, 16), "red").save(png, format="PNG")
    key = md5(png.getvalue()).hexdigest()
    ref = dict(messageId="123", seq="51", peerUid="456", chatType=2)

    def handle(request):
        body = json.loads(request.content)
        calls.append(body)
        if body["method"] == "MsgService.getMsgsBySeqRange":
            return httpx.Response(200, json={"ok": False})
        if body["method"] == "MsgApi.getMsgsBySeqRange":
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "result": {
                        "msgList": [
                            dict(
                                msgId="123",
                                peerUid="456",
                                elements=[
                                    dict(elementId="wrong", picElement=dict(md5HexStr="other")),
                                    dict(elementId="image", picElement=dict(md5HexStr=key)),
                                ],
                            )
                        ]
                    },
                },
            )
        assert body["method"] == "FileApi.downloadMedia"
        assert body["params"][:4] == ["123", 2, "456", "image"]
        target = __import__("pathlib").Path(body["params"][5])
        target.write_bytes(png.getvalue())
        return httpx.Response(200, json={"ok": True, "result": str(target)})

    bridge = Bridge("http://127.0.0.1:40654", transport=httpx.MockTransport(handle))
    try:
        data, evidence = acquire(key, [ref], {"rawCache": ""}, bridge, tmp_path / "download.bin")
    finally:
        bridge.close()
    assert data == png.getvalue() and evidence == "qce-native"
    assert len(calls) == 3
    assert not list(matching_elements(dict(msgId="wrong", peerUid="456", elements=[]), key, ref))


def test_misleading_cache_filename_is_never_accepted(tmp_path):
    key = "a" * 32
    path = tmp_path / (key + ".gif")
    path.write_bytes(b"not-the-requested-file")

    class Offline:
        def messages(self, ref):
            raise ValueError("offline")

    with pytest.raises(ValueError, match="未取到原图"):
        acquire(key, [], {"rawCache": ""}, Offline(), tmp_path / "unused", candidates=[path])


def test_media_api_recovers_assets_and_exports_one_animated_file(tmp_path, monkeypatch):
    import time
    import zipfile
    from fastapi.testclient import TestClient
    from app.server import create_app
    from app.deliver.html import read_manifest, template_dir
    from app.infra import asset_store
    from app.media import qce, store, discovery
    from tests._helpers import msg, user, image_element, write_export, site_scripts, confirm_text_review
    from pathlib import Path

    stream = BytesIO()
    frames = [Image.new("RGB", (64, 64), color) for color in ("red", "blue", "green")]
    frames[0].save(
        stream,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=[80, 120, 160],
        loop=0,
    )
    data = stream.getvalue()
    key = md5(data).hexdigest()
    cache = tmp_path / "qq-images"
    cache.mkdir()
    (cache / (key + ".gif")).write_bytes(data)
    source = tmp_path / "input"
    source.mkdir()
    raw = write_export(
        source,
        [
            msg(
                msg_id=str(i),
                seq=i + 1,
                ts=1793080800000 + i * 1000,
                sender=user(str(10001 + i % 2), "甲" if i % 2 == 0 else "乙"),
                elements=[image_element("sticker", md5=key)],
            )
            for i in range(12)
        ],
    ).read_bytes()

    class Offline:
        available = False

        def __init__(self, url):
            pass

        def health(self):
            raise ValueError("offline")

        def close(self):
            pass

        def messages(self, ref):
            return []

        def download(self, *args):
            raise ValueError("offline")

    monkeypatch.setattr(qce, "Bridge", Offline)
    monkeypatch.setattr(discovery, "locate", lambda config: dict(cacheRoots=[], rawCaches=[], bridges=[]))
    theme = read_manifest(template_dir("standard"))

    def node(source, scope):
        module = next(
            k
            for k, m in theme["modules"].items()
            if m.get("scope", "group") == scope
            and source in m.get("accepts", [])
            and m["tier"] == "full"
        )
        return dict(id=scope, module=module, source=source, options=dict(visibleCount=1))

    plan = dict(
        theme="standard",
        mode="custom",
        items=[node("pack.top::main", "group")],
        personal=dict(
            theme="standard", mode="custom", items=[node("pack.top::personal", "person")]
        ),
    )
    with TestClient(create_app(str(tmp_path / "app-data"))) as client:
        snapshot = client.post("/api/analysis/sync", files={"file": ("chat.json", raw)}).json()
        base = "/api/analysis/" + snapshot["analysisId"]
        settings_response = client.put(
            "/api/settings/qce",
            json=dict(bridgeUrl="http://127.0.0.1:40654", cacheRoots=[str(cache)], rawCache=""),
        )
        assert settings_response.status_code == 200
        context = dict(template="standard", plan=plan)
        manifest = client.post(base + "/media/manifest", json=context).json()
        assert (
            manifest["selected"] == [key]
            and manifest["ready"] == 0
            and manifest["recommendedPersonalTop"] == 10
        )
        assert client.post(base + "/media/fetch", json={**context, "keys": []}).status_code == 409
        preview = client.post(base + "/html", json=context)
        assert preview.status_code == 200
        assert preview.headers["X-Report-Media"] == "0"
        assert preview.headers["X-Report-Media-Selected"] == "1"

        def fetch():
            response = client.post(base + "/media/fetch", json={**context, "keys": [key]})
            assert response.status_code == 200, response.text
            until = time.monotonic() + 30
            while time.monotonic() < until:
                job = client.get("/api/media/jobs/" + response.json()["jobId"]).json()
                if job["done"]:
                    assert not job.get("error"), job
                    assert job["result"]["ready"] == 1
                    assert job["message"] == "已获取 1 / 1 张"
                    return
                time.sleep(0.01)
            raise AssertionError("media job did not finish")

        fetch()
        manifest = client.post(base + "/media/manifest", json=context).json()
        assert manifest["ready"] == 1 and manifest["resources"][0]["animated"]
        preview = client.post(base + "/html", json=context)
        assert preview.status_code == 200
        assert preview.headers["X-Report-Media"] == "1"
        assert preview.headers["X-Report-Media-Selected"] == "1"
        personal_only = {**plan, "items": []}
        preview = client.post(base + "/html", json={**context, "plan": personal_only,
                              "privacy": {"hide": ["personal_entry"]}})
        assert preview.status_code == 200
        assert preview.headers["X-Report-Media"] == "0"
        assert preview.headers["X-Report-Media-Selected"] == "0"
        saved = store.state(client.app.state.paths, snapshot["analysisId"])
        asset = saved["assets"][key]
        target = asset_store.resource_path(
            client.app.state.paths.assets, snapshot["provenance"]["uploadId"], asset["resourceId"]
        )
        target.write_bytes(b"corrupted")
        assert client.post(base + "/media/manifest", json=context).json()["ready"] == 0
        fetch()
        assert client.get(base + "/media/image/" + key).status_code == 200
        confirm_text_review(client, snapshot["analysisId"])
        response = client.post(base + "/exports", json=context)
        assert response.status_code == 200, response.text
        output = Path(response.json()["path"])
        with zipfile.ZipFile(output) as archive:
            images = [name for name in archive.namelist() if name.startswith("assets/")]
            expected = asset_store.read(
                client.app.state.paths.assets,
                snapshot["provenance"]["uploadId"],
                asset["resourceId"],
            )
            acquired = [name for name in images if archive.read(name) == expected]
            assert len(acquired) == 1  # Other files are the theme QQ face icons.
            with Image.open(BytesIO(archive.read(acquired[0]))) as image:
                assert image.n_frames == 3
            assert max(row.file_size for row in archive.infolist()) <= 25_000_000
            assert sum(row.file_size for row in archive.infolist()) <= 100_000_000
        scripts = site_scripts(output)
        assert str(cache).replace("\\", "\\\\") not in scripts
        assert "download-cache.sqlite3" not in scripts
        assert (
            client.put(
                base + "/media/options", json={**manifest["options"], "edge": 192}
            ).status_code
            == 200
        )
        assert client.post(base + "/media/manifest", json=context).json()["ready"] == 0


def test_raw_cache_checks_middle_occurrences_before_online_calls(tmp_path):
    import sqlite3
    import zlib
    from app.media.qce import acquire

    image = BytesIO()
    Image.new("RGB", (8, 8), "blue").save(image, format="PNG")
    data = image.getvalue()
    key = "a" * 32  # QQ may re-encode sourcePath bytes.
    source = tmp_path / "actual.png"
    source.write_bytes(data)
    cache = tmp_path / "download-cache.sqlite3"
    refs = [dict(messageId=str(i), seq=str(i), peerUid="group", chatType=2) for i in range(10)]
    with sqlite3.connect(cache) as db:
        db.execute("CREATE TABLE messages(id TEXT PRIMARY KEY, raw BLOB)")
        raw = dict(
            msgId="5",
            peerUid="group",
            elements=[
                dict(elementId="pic", picElement=dict(md5HexStr=key, sourcePath=str(source)))
            ],
        )
        db.execute(
            "INSERT INTO messages VALUES(?,?)", ("5", zlib.compress(json.dumps(raw).encode()))
        )

    class NoNetwork:
        def messages(self, ref):
            raise AssertionError("All local occurrences must be checked first")

    result, evidence = acquire(
        key, refs, {"rawCache": str(cache)}, NoNetwork(), tmp_path / "unused"
    )
    assert result == data and evidence == "raw-message-cache"


def test_single_play_gif_is_not_changed_to_infinite_loop():
    out = BytesIO()
    frames = [Image.new("RGB", (32, 32), color) for color in ("red", "blue")]
    frames[0].save(out, format="GIF", save_all=True, append_images=frames[1:], duration=[80, 120])
    data, info = prepare(out.getvalue())
    assert data == out.getvalue() and info["animated"]
    with Image.open(BytesIO(data)) as image:
        assert image.n_frames == 2 and "loop" not in image.info


def test_lowered_byte_budget_agrees_between_manifest_and_export(tmp_path):
    from app.infra import asset_store
    from app.infra.paths import _build
    from app.media import store

    paths = _build(tmp_path, True).ensure()
    snapshot = {"analysisId": "budget", "provenance": {"uploadId": "budget"}, "measures": {}}
    assets = {}
    for key in ("first", "second"):
        data = key.encode()[:1] * 600_000
        resource = asset_store.publish(paths.assets, "budget", data)
        assets[key] = dict(
            status="ready", resourceId=resource, bytes=len(data), edge=256, mime="image/webp"
        )
    store.save(paths, "budget", dict(options=settings({"mediaBytes": 1_000_000}), assets=assets))
    layout = {
        "scenes": [
            {
                "modules": [
                    {
                        "source": "pack.top::main",
                        "options": {"visibleCount": 2},
                        "payload": {"rows": [{"key": key} for key in assets]},
                    }
                ]
            }
        ]
    }
    manifest = store.selection(paths, snapshot, layout, {})
    bundle = store.bundle(paths, snapshot, layout, {})
    assert manifest["ready"] == bundle["summary"]["ready"] == 1
    assert manifest["bytes"] == bundle["summary"]["bytes"] == 600_000
    assert list(bundle["images"]) == ["first"]
