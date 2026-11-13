"""Audit and collect only the custom stickers referenced by current QCE exports.

No network calls or original-file copies are made. Cache filename matches are
only candidates: previews require a content MD5 match or an exact sourcePath
link from a matching raw message; these two evidence levels remain distinct.
All private indexes and previews belong in an ignored output directory.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import md5, sha256
import html
import json
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import time
import zlib

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ingest.bundle import _messages, _sources

HASH = re.compile(r"^[0-9a-f]{32}$")
CACHE_NAME = re.compile(r"^([0-9a-fA-F]{32})(?:[_.-]|$)")


def file_md5(path):
    digest = md5()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def catalog_exports(paths):
    """Stream one conversation, deduplicating overlapping parts on disk."""
    parts = _sources(paths)
    stickers, stats = {}, Counter(parts=len(parts))
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="groupreport-stickers-") as temp:
        db = sqlite3.connect(str(Path(temp) / "seen.sqlite"))
        try:
            db.execute("CREATE TABLE seen (id TEXT PRIMARY KEY, digest BLOB)")
            for path, header, chunks in parts:
                for message in _messages(path, chunks):
                    stats["inputMessages"] += 1
                    mid = str(message.get("id") or "")
                    canonical = json.dumps(message, ensure_ascii=False, sort_keys=True,
                                           separators=(",", ":")).encode("utf8")
                    digest = sha256(canonical).digest()
                    identity = mid or "content:" + digest.hex()
                    prior = db.execute("SELECT digest FROM seen WHERE id=?", (identity,)).fetchone()
                    if prior:
                        if prior[0] != digest:
                            raise ValueError("同一消息ID出现不同内容，停止素材统计，请先处理导出冲突")
                        stats["duplicateMessages"] += 1
                        continue
                    db.execute("INSERT INTO seen VALUES (?,?)", (identity, digest))
                    stats["messages"] += 1
                    for element in message.get("content", {}).get("elements", []):
                        data = element.get("data") or {}
                        kind = element.get("type")
                        if kind in ("face", "market_face"):
                            stats[kind + "Elements"] += 1
                        if kind != "image" or data.get("subType") != "sticker":
                            continue
                        stats["stickerOccurrences"] += 1
                        token = str(data.get("md5") or "").lower()
                        if not HASH.fullmatch(token):
                            stats["unidentifiedOccurrences"] += 1
                            continue
                        size = max(0, int(data.get("size") or 0))
                        stats["occurrenceDeclaredBytes"] += size
                        row = stickers.setdefault(token, {
                            "md5": token, "count": 0, "declaredBytes": 0,
                            "sizes": set(), "senders": set(), "references": [],
                            "httpUrlOccurrences": 0, "relativeUrlOccurrences": 0,
                        })
                        row["count"] += 1
                        row["declaredBytes"] = max(row["declaredBytes"], size)
                        row["sizes"].add(size)
                        sender = message.get("sender") or {}
                        row["senders"].add(str(sender.get("uin") or sender.get("uid") or ""))
                        ref = {"messageId": mid, "seq": str(message.get("seq") or ""),
                               "timestamp": message.get("timestamp"),
                               "peerUid": str(header["chatInfo"].get("peerUid") or "")}
                        # Keep the earliest occurrence and two recent alternatives.
                        if len(row["references"]) < 3:
                            row["references"].append(ref)
                        else:
                            row["references"][1:] = [row["references"][-1], ref]
                        url = str(data.get("url") or "")
                        if url.startswith(("http://", "https://")):
                            row["httpUrlOccurrences"] += 1
                        elif url:
                            row["relativeUrlOccurrences"] += 1
            db.commit()
        finally:
            db.close()
    rows = sorted(stickers.values(), key=lambda r: (-r["count"], r["md5"]))
    for rank, row in enumerate(rows, 1):
        row["rank"] = rank
        row["people"] = len(row.pop("senders") - {""})
        row["sizeVariants"] = sorted(row.pop("sizes"))
    stats["distinctStickers"] = len(rows)
    stats["uniqueDeclaredBytes"] = sum(r["declaredBytes"] for r in rows)
    stats["unknownSizeStickers"] = sum(r["declaredBytes"] == 0 for r in rows)
    stats["scanSeconds"] = round(time.perf_counter() - started, 3)
    return rows, dict(stats)


def index_cache(roots, wanted):
    """Index only matching MD5 filenames under explicitly selected directories.

    A path under Thumb is a fallback preview, never evidence of an original.
    Filename extensions do not determine the actual image format.
    """
    candidates, stats = {}, Counter()
    for root in dict.fromkeys(Path(p).resolve() for p in roots):
        if not root.is_dir():
            raise ValueError("缓存目录不存在：" + str(root))
        for path in root.rglob("*"):
            if not path.is_file() or path.is_symlink():
                continue
            stats["filesScanned"] += 1
            match = CACHE_NAME.match(path.name)
            if not match or (token := match[1].lower()) not in wanted:
                continue
            if not path.resolve().is_relative_to(root):
                continue
            thumb = any(p.lower() in ("thumb", "thumbnail", "thumbnails") for p in path.parts)
            candidates.setdefault(token, []).append({
                "path": str(path), "bytes": path.stat().st_size,
                "kind": "thumbnail" if thumb else "originalCandidate",
            })
    for values in candidates.values():
        values.sort(key=lambda v: (v["kind"] == "thumbnail", -v["bytes"], v["path"]))
    stats["matchedNames"] = len(candidates)
    stats["originalCandidateNames"] = sum(any(v["kind"] == "originalCandidate" for v in vs)
                                            for vs in candidates.values())
    return candidates, dict(stats)


def native_references(rows, raw_cache):
    """Recover QCE download addressing from the read-only, compressed raw cache.

    The cache is an optional investigation input, not a required QCE format.
    No RPC is executed; bridge availability and download success are unproven.
    """
    db = sqlite3.connect(Path(raw_cache).resolve().as_uri() + "?mode=ro", uri=True)
    stats = Counter()
    try:
        for row in rows:
            jobs = []
            for reference in row["references"]:
                found = db.execute("SELECT raw FROM messages WHERE id=?",
                                   (reference["messageId"],)).fetchone()
                if not found:
                    continue
                blob = found[0]
                try:
                    raw = json.loads(zlib.decompress(blob) if isinstance(blob, bytes) else blob)
                except (ValueError, zlib.error):
                    stats["invalidRawMessages"] += 1
                    continue
                if str(raw.get("msgId") or "") != reference["messageId"]:
                    continue
                peer = str(raw.get("peerUid") or "")
                if not peer or peer != reference["peerUid"]:
                    stats["wrongConversation"] += 1
                    continue
                for element in raw.get("elements", []):
                    pic = element.get("picElement") or {}
                    if str(pic.get("md5HexStr") or "").lower() != row["md5"]:
                        continue
                    eid = str(element.get("elementId") or "")
                    if not eid:
                        continue
                    jobs.append({"method": "FileApi.downloadMedia",
                                 "messageId": reference["messageId"],
                                 "chatType": raw.get("chatType"), "peerUid": peer,
                                 "elementId": eid, "sourcePath": pic.get("sourcePath") or "",
                                 "note": "需同账号在线NapCat；找到寻址不表示下载成功"})
            row["nativeDownloadCandidates"] = jobs
            stats["addressableStickers"] += bool(jobs)
    finally:
        db.close()
    return dict(stats)


def collect_previews(rows, candidates, output, size=192, budget=60 * 1024 * 1024):
    from PIL import Image, ImageOps
    started = time.perf_counter()
    previews = Path(output) / "previews"
    previews.mkdir(parents=True, exist_ok=True)
    stats = Counter(requested=len(rows), previewBytes=0, verifiedOriginal=0,
                    messageLinkedCache=0, verifiedOriginalBytes=0,
                    linkedCacheBytes=0, coveredOccurrences=0, missing=0)
    for row in rows:
        result = {"status": "missing"}
        thumbnail = None
        linked_paths = {Path(j["sourcePath"]).resolve()
                        for j in row.get("nativeDownloadCandidates", []) if j.get("sourcePath")}
        eligible = []
        for candidate in candidates.get(row["md5"], []):
            path = Path(candidate["path"])
            if candidate["kind"] == "thumbnail":
                thumbnail = thumbnail or candidate
                continue
            try:
                actual_md5 = file_md5(path)
                verified = actual_md5 == row["md5"]
                if not verified and path.resolve() not in linked_paths:
                    stats["rejectedHashCandidates"] += 1
                    continue
                eligible.append((not verified, path, actual_md5))
            except OSError:
                stats["unreadableCandidates"] += 1
        # Prefer a byte-identical original even when a larger linked copy was
        # encountered first. A corrupt verified image may still fall back.
        eligible.sort(key=lambda value: value[0])
        for weaker, path, actual_md5 in eligible:
            verified = not weaker
            try:
                with Image.open(path) as image:
                    image.seek(0)
                    frame = ImageOps.exif_transpose(image).convert("RGBA")
                    frame.thumbnail((size, size), Image.Resampling.LANCZOS)
                    import io
                    buffer = io.BytesIO()
                    frame.save(buffer, "WEBP", quality=78, method=4)
                    data = buffer.getvalue()
                    if stats["previewBytes"] + len(data) > budget:
                        result = {"status": "budgetSkipped"}
                        break
                    dest = previews / (row["md5"] + ".webp")
                    dest.write_bytes(data)
                    result = {"status": "verifiedOriginal" if verified else "messageLinkedCache",
                              "contentMd5": actual_md5, "md5Verified": verified,
                              "preview": "previews/" + dest.name,
                              "previewBytes": len(data), "sourceBytes": path.stat().st_size,
                              "sourceFormat": image.format,
                              "sourceFrames": getattr(image, "n_frames", 1),
                              "previewFrames": 1, "width": frame.width, "height": frame.height}
                    stats["previewBytes"] += len(data)
                    stats["verifiedOriginalBytes" if verified else "linkedCacheBytes"] += path.stat().st_size
                    stats["coveredOccurrences"] += row["count"]
                    stats["animatedOriginals"] += getattr(image, "n_frames", 1) > 1
                    break
            except (OSError, ValueError, Image.DecompressionBombError):
                stats["unreadableCandidates"] += 1
        if result["status"] == "missing" and thumbnail:
            # Report a candidate without silently treating its filename as proof.
            result["thumbnailCandidate"] = True
        row["asset"] = result
        stats[result["status"]] += 1
    stats["seconds"] = round(time.perf_counter() - started, 3)
    return dict(stats)


def coverage(rows, candidates):
    reports = []
    for count in dict.fromkeys([min(n, len(rows)) for n in (20, 50, 100, len(rows))]):
        selected = rows[:count]
        matches = [r for r in selected if any(v["kind"] == "originalCandidate"
                   for v in candidates.get(r["md5"], []))]
        reports.append({"top": count, "declaredUniqueBytes": sum(r["declaredBytes"] for r in selected),
                        "filenameMatchedOriginals": len(matches),
                        "occurrences": sum(r["count"] for r in selected),
                        "filenameMatchedOccurrences": sum(r["count"] for r in matches)})
    return reports


def write_gallery(rows, output):
    cards = []
    for row in rows:
        asset = row.get("asset", {})
        image = ('<img loading="lazy" src="' + html.escape(asset["preview"], quote=True) + '">' if
                 asset.get("preview") else '<div class="missing">缺少已验证原图</div>')
        cards.append('<article>' + image + '<h2>#' + str(row["rank"]) + ' · ' +
                     str(row["count"]) + ' 次 / ' + str(row["people"]) + ' 人</h2><code>' +
                     row["md5"] + '</code><p>' + html.escape(asset.get("status", "notCollected")) +
                     '</p></article>')
    page = ('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            '<title>表情包素材追溯实测</title><style>body{font:16px system-ui;margin:24px;'
            'background:#f5f5f2;color:#222}main{display:grid;grid-template-columns:repeat('
            'auto-fill,minmax(240px,1fr));gap:16px}article{background:white;padding:16px;'
            'border-radius:12px}img,.missing{width:100%;height:192px;object-fit:contain}'
            '.missing{display:grid;place-items:center;color:#777}h2{font-size:17px}'
            'code{font-size:11px;overflow-wrap:anywhere}</style><h1>表情包素材追溯实测</h1>'
            '<p>仅匹配所选导出中的自定义表情包。verifiedOriginal表示内容MD5一致；'
            'messageLinkedCache表示原生消息明确指向该缓存文件，但字节MD5不同，不冒充原件。'
            '动图预览只取第一帧。'
            '“首次出现”仅能解释为本次导出内首次观测。</p><main>' + ''.join(cards) + '</main>')
    (Path(output) / "gallery.html").write_text(page, encoding="utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--cache", action="append", type=Path, default=[])
    parser.add_argument("--raw-cache", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--top", type=int, default=50)
    selection.add_argument("--all", action="store_true")
    selection.add_argument("--md5", action="append")
    parser.add_argument("--collect", action="store_true")
    parser.add_argument("--size", type=int, default=192)
    parser.add_argument("--gallery-limit", type=int, default=100)
    parser.add_argument("--budget-mb", type=float, default=60)
    args = parser.parse_args()
    if args.top < 1 or args.gallery_limit < 1 or not 32 <= args.size <= 1024 or args.budget_mb <= 0:
        parser.error("top和gallery-limit需为正数，size需在32–1024之间，budget-mb需为正数")
    # A separate run directory makes size accounting and resumption unambiguous.
    if args.output.exists():
        parser.error("输出目录已存在，请选择新目录，不覆盖已有素材")
    rows, stats = catalog_exports(args.inputs)
    candidates, cache_stats = index_cache(args.cache, {r["md5"] for r in rows})
    if args.md5:
        tokens = {token.lower() for token in args.md5}
        if not all(HASH.fullmatch(token) for token in tokens):
            parser.error("md5必须是32位十六进制摘要")
        selected = [r for r in rows if r["md5"] in tokens]
        if tokens - {r["md5"] for r in selected}:
            parser.error("请求的部分MD5不存在于所选导出中")
    else:
        selected = rows if args.all else rows[:args.top]
    summary = {"scope": "current export custom stickers, no network, no original copies",
               "export": stats, "cache": cache_stats,
               "coverageByFilenameOnly": coverage(rows, candidates), "selected": len(selected)}
    if args.raw_cache:
        summary["nativeReferences"] = native_references(selected, args.raw_cache)
    args.output.mkdir(parents=True)
    if args.collect:
        summary["collection"] = collect_previews(selected, candidates, args.output, args.size,
                                                 int(args.budget_mb * 1024 * 1024))
    (args.output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                                             encoding="utf8")
    (args.output / "inventory.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf8")
    (args.output / "selected.json").write_text(json.dumps(selected, ensure_ascii=False, indent=2),
                                              encoding="utf8")
    write_gallery(selected[:args.gallery_limit], args.output)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
