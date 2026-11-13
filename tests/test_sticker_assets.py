"""Resource investigation must not invent identities or count overlapping exports twice."""
import json
from pathlib import Path
import sqlite3
import zlib

import pytest

from tools.sticker_assets import (
    catalog_exports, collect_previews, file_md5, index_cache, native_references,
)


def message(token, mid="m1", size=100):
    return {"id": mid, "seq": "1", "timestamp": 123, "sender": {"uin": "1"},
            "content": {"elements": [{"type": "image", "data": {
                "md5": token, "filename": "same.jpg", "subType": "sticker", "size": size,
                "url": "/download?opaque-reference"}}]}}


def export(path, messages):
    path.write_text(json.dumps({"chatInfo": {"type": "group", "peerUid": "g1"},
                                "messages": messages}), encoding="utf8")
    return path


def test_catalog_deduplicates_overlapping_parts_but_counts_multiple_uses(tmp_path):
    token = "a" * 32
    a = export(tmp_path / "a.json", [message(token)])
    b = export(tmp_path / "b.json", [message(token), message(token, "m2", 101)])
    rows, stats = catalog_exports([a, b])
    assert stats["messages"] == 2 and stats["duplicateMessages"] == 1
    assert stats["stickerOccurrences"] == 2
    assert rows[0]["count"] == 2 and rows[0]["declaredBytes"] == 101
    assert rows[0]["sizeVariants"] == [100, 101]


def test_conflicting_message_ids_fail_instead_of_silently_deduplicating(tmp_path):
    a = export(tmp_path / "a.json", [message("a" * 32)])
    b = export(tmp_path / "b.json", [message("b" * 32)])
    with pytest.raises(ValueError, match="同一消息ID"):
        catalog_exports([a, b])


def test_no_md5_does_not_turn_filename_or_url_into_proven_identity(tmp_path):
    rows, stats = catalog_exports([export(tmp_path / "a.json", [message("")])])
    assert not rows and stats["unidentifiedOccurrences"] == 1


def test_collection_rejects_wrong_hash_and_does_not_mislabel_thumbnails(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    original = tmp_path / "image.png"
    Image.new("RGB", (20, 30), "red").save(original)
    token = file_md5(original)
    root = tmp_path / "cache"
    (root / "Ori").mkdir(parents=True)
    (root / "Thumb").mkdir()
    (root / "Ori" / (token + ".jpg")).write_bytes(b"a larger wrong file" * 50)
    (root / "Ori" / (token + ".png")).write_bytes(original.read_bytes())
    thumb_token = "b" * 32
    Image.new("RGB", (10, 10)).save(root / "Thumb" / (thumb_token + "_0.png"))
    candidates, _ = index_cache([root], {token, thumb_token})
    rows = [{"md5": token, "count": 4}, {"md5": thumb_token, "count": 7}]
    stats = collect_previews(rows, candidates, tmp_path / "result")
    assert stats["verifiedOriginal"] == 1 and stats["coveredOccurrences"] == 4
    assert stats["rejectedHashCandidates"] == 1
    assert rows[0]["asset"]["sourceFormat"] == "PNG"  # filename is not image format
    assert rows[1]["asset"] == {"status": "missing", "thumbnailCandidate": True}


def test_preview_budget_does_not_copy_original_or_exceed_limit(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    image = tmp_path / "image.png"
    Image.new("RGB", (50, 50), "blue").save(image)
    token = file_md5(image)
    rows = [{"md5": token, "count": 1}]
    candidates = {token: [{"path": str(image), "kind": "originalCandidate"}]}
    stats = collect_previews(rows, candidates, tmp_path / "result", budget=1)
    assert stats["budgetSkipped"] == 1 and not stats["previewBytes"]
    assert not list((tmp_path / "result" / "previews").iterdir())


def test_native_source_link_is_explicitly_weaker_than_content_hash(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    image = tmp_path / "linked.jpg"
    Image.new("RGB", (50, 50), "blue").save(image)
    token = "a" * 32
    rows = [{"md5": token, "count": 2,
             "nativeDownloadCandidates": [{"sourcePath": str(image)}]}]
    candidates = {token: [{"path": str(image), "kind": "originalCandidate"}]}
    stats = collect_previews(rows, candidates, tmp_path / "result")
    assert stats["messageLinkedCache"] == 1 and stats["verifiedOriginal"] == 0
    assert rows[0]["asset"]["md5Verified"] is False
    assert stats["coveredOccurrences"] == 2


def test_content_verified_file_takes_priority_over_linked_copy(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    original, linked = tmp_path / "original.png", tmp_path / "linked.png"
    Image.new("RGB", (20, 20), "red").save(original)
    Image.new("RGB", (20, 20), "blue").save(linked)
    token = file_md5(original)
    rows = [{"md5": token, "count": 2,
             "nativeDownloadCandidates": [{"sourcePath": str(linked)}]}]
    candidates = {token: [{"path": str(p), "kind": "originalCandidate"}
                          for p in (linked, original)]}
    collect_previews(rows, candidates, tmp_path / "result")
    assert rows[0]["asset"]["status"] == "verifiedOriginal"


def test_native_lookup_requires_matching_group_md5_and_element_id(tmp_path):
    token = "a" * 32
    path = tmp_path / "raw.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE messages (id TEXT PRIMARY KEY, raw BLOB)")
        for mid, peer in [("m1", "g1"), ("m2", "wrong")]:
            raw = {"msgId": mid, "peerUid": peer, "chatType": 2, "elements": [
                {"elementId": "e1", "picElement": {"md5HexStr": token}}]}
            db.execute("INSERT INTO messages VALUES (?,?)", (mid, zlib.compress(json.dumps(raw).encode())))
    rows = [{"md5": token, "references": [{"messageId": mid, "peerUid": "g1"}
                                            for mid in ["m1", "m2"]]}]
    stats = native_references(rows, path)
    assert stats["addressableStickers"] == 1 and stats["wrongConversation"] == 1
    jobs = rows[0]["nativeDownloadCandidates"]
    assert len(jobs) == 1 and jobs[0]["elementId"] == "e1" and jobs[0]["messageId"] == "m1"
