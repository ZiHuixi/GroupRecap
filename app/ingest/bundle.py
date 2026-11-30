"""Read current QCE JSON/manifest+JSONL exports as one ordered conversation.

Only declared chunks are read. Download caches, logs and conversion scratch files
are never messages. A disk-backed merge bounds memory even for overlapping parts.
"""
from contextlib import contextmanager
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import sqlite3
import tempfile
from ..infra import paths as data_paths
import zipfile

MAX_INPUT_BYTES = 512 * 1024 * 1024


def safe_relative(name):
    path = PurePosixPath(name.replace("\\", "/"))
    if path.is_absolute() or not path.parts or any(p in ("..", "") or ":" in p for p in path.parts):
        raise ValueError("导出包包含不安全的相对路径")
    return Path(*path.parts)


def _json(path):
    with path.open(encoding="utf-8-sig") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError("导出文件的根节点必须是 JSON 对象")
    return value


def _manifests(root):
    return sorted(p for p in root.rglob("manifest.json")
                  if not any(part.startswith(".") for part in p.relative_to(root).parts))


def _inside(root, path):
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("导出分片必须位于所选目录内")
    return path


def _sources(paths):
    sources = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            candidates = _manifests(path)
            if not candidates:
                candidates = sorted(p for p in path.glob("*.json") if not p.name.startswith("."))
            sources.extend(candidates)
        else:
            sources.append(path)
    parts, consumed = [], set()
    for path in sources:
        path = path.resolve()
        if path in consumed:
            continue
        consumed.add(path)
        header = _json(path) if path.stat().st_size < 2 * 1024 * 1024 else None
        if header is None:
            from .qce import _read_header
            try:
                header = _read_header(str(path))
            except ImportError:
                header = _json(path)
        if not isinstance(header.get("chatInfo"), dict):
            # Sidecars in a selected directory are not chat exports.
            continue
        if "chunked" in header:
            spec = header["chunked"]
            if not isinstance(spec, dict) or spec.get("format") != "jsonl" or not isinstance(spec.get("chunks"), list) or not spec["chunks"]:
                raise ValueError("分份导出的 manifest 缺少有效 JSONL 分片清单")
            chunks, seen = [], set()
            for chunk in spec["chunks"]:
                if not isinstance(chunk, dict) or not isinstance(chunk.get("relativePath"), str):
                    raise ValueError("分片清单缺少 relativePath")
                target = _inside(path.parent, path.parent / safe_relative(chunk["relativePath"]))
                if target in seen or not target.is_file():
                    raise ValueError("导出分片重复或缺失，请选择包含 manifest 和 chunks 的完整目录")
                seen.add(target)
                if type(chunk.get("count")) is not int or chunk["count"] < 0:
                    raise ValueError("分片清单缺少有效消息条数")
                if "bytes" in chunk and target.stat().st_size != chunk["bytes"]:
                    raise ValueError("导出分片大小与清单不一致，文件可能尚未导出完成")
                chunks.append((target, chunk["count"]))
            parts.append((path, header, chunks))
        else:
            if header.get("chatInfo", {}).get("type") not in (None, "group"):
                raise ValueError("目前仅支持群聊导出")
            parts.append((path, header, None))
    if not parts:
        raise ValueError("没有找到可读取的聊天记录。分份导出需要 manifest.json 及其声明的 chunks/*.jsonl")
    groups = {str(h["chatInfo"].get("peerUid") or h["chatInfo"].get("groupId") or h["chatInfo"].get("uin") or "") for _, h, _ in parts}
    if len(groups) != 1 or len(parts) > 1 and "" in groups:
        raise ValueError("只能合并同一个群的导出，请按群分别导入")
    if any(h["chatInfo"].get("type") not in (None, "group") for _, h, _ in parts):
        raise ValueError("目前仅支持群聊导出")
    return sorted(parts, key=lambda p: str(p[0]))


def _messages(path, chunks):
    if chunks is None:
        from .qce import iter_raw_messages
        yield from iter_raw_messages(str(path))
        return
    for chunk, expected in chunks:
        count = 0
        with chunk.open(encoding="utf-8-sig") as handle:
            for line_no, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    raw = json.loads(line)
                except ValueError:
                    raise ValueError(f"JSONL 分片第 {line_no} 行不是完整 JSON") from None
                if not isinstance(raw, dict) or not isinstance(raw.get("content"), dict):
                    raise ValueError(f"JSONL 分片第 {line_no} 行缺少有效的消息内容")
                count += 1
                yield raw
        if count != expected:
            raise ValueError("分片实际消息条数与清单不一致，请重新导出或补齐文件")


def merge_exports(paths, target):
    """Write a single current QCE input, rejecting conflicts rather than guessing."""
    target = Path(target)
    if target.exists():
        raise FileExistsError("合并目标已存在，不覆盖已有文件")
    parts = _sources(paths)
    total_bytes = sum(p.stat().st_size + sum(c.stat().st_size for c, _ in chunks or ()) for p, _, chunks in parts)
    if total_bytes > MAX_INPUT_BYTES:
        raise ValueError("选中的消息文件总量超过 512 MiB，请缩小导出范围")
    count = duplicates = 0
    with tempfile.TemporaryDirectory(prefix="merge-", dir=data_paths.get().cache) as directory:
        db = sqlite3.connect(str(Path(directory) / "merge.sqlite3"))
        try:
            db.execute("CREATE TABLE messages (identity TEXT PRIMARY KEY, stamp INTEGER, seq INTEGER, digest TEXT, payload TEXT)")
            for path, header, chunks in parts:
                part_count = 0
                for raw in _messages(path, chunks):
                    stamp = raw.get("timestamp")
                    if type(stamp) not in (int, float) or not math.isfinite(stamp) or stamp <= 0 or not isinstance(raw.get("content"), dict):
                        raise ValueError("导出中有无效时间或消息结构")
                    raw["timestamp"] = int(stamp)
                    part_count += 1
                    count += 1
                    key = "id:" + str(raw["id"]) if raw.get("id") else "seq:" + str(raw["seq"]) if raw.get("seq") and str(raw["seq"]) != "0" else "unidentified:" + str(count)
                    sender = raw.get("sender") or {}
                    comparable = {k: raw.get(k) for k in ("id", "seq", "timestamp", "recalled", "system", "type")}
                    comparable.update(sender={k: sender.get(k) for k in ("uid", "uin")}, elements=raw["content"].get("elements"))
                    digest = hashlib.sha256(json.dumps(comparable, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                    previous = db.execute("SELECT digest FROM messages WHERE identity=?", (key,)).fetchone()
                    if previous:
                        if previous[0] != digest:
                            raise ValueError("相同消息标识的内容不一致，无法安全合并；请检查是否混入不同导出或修改过的分片")
                        duplicates += 1
                        continue
                    seq = str(raw.get("seq", ""))
                    db.execute("INSERT INTO messages VALUES (?,?,?,?,?)", (key, raw["timestamp"], int(seq) if seq.isdecimal() and len(seq) < 19 else 0, digest, json.dumps(raw, ensure_ascii=False, separators=(",", ":"))))
                expected = header.get("statistics", {}).get("totalMessages")
                if chunks is not None and expected is not None and expected != part_count:
                    raise ValueError("导出总条数与分片清单不一致")
            if not count:
                raise ValueError("导出中没有消息")
            db.commit()
            info = {"parts": len(parts), "chunks": sum(len(chunks) if chunks is not None else 1 for _, _, chunks in parts),
                    "inputMessages": count, "duplicateMessages": duplicates, "messages": count - duplicates}
            header = {k: v for k, v in parts[-1][1].items() if k not in ("messages", "chunked", "statistics")}
            header["statistics"] = {"totalMessages": count - duplicates}
            header.setdefault("metadata", {})["groupReportImport"] = info
            try:
                with target.open("x", encoding="utf-8", newline="\n") as handle:
                    encoded = json.dumps(header, ensure_ascii=False, separators=(",", ":"))
                    handle.write(encoded[:-1] + ',"messages":[')
                    first = True
                    for (payload,) in db.execute("SELECT payload FROM messages ORDER BY stamp,seq,identity"):
                        if not first:
                            handle.write(",")
                        handle.write(payload)
                        first = False
                    handle.write("]}")
            except Exception:
                target.unlink(missing_ok=True)
                raise
        finally:
            db.close()
    return info


@contextmanager
def export_source(path):
    """Materialize a directory/ZIP source for the existing one-file reader."""
    path = Path(path)
    if not path.is_dir() and path.suffix.lower() != ".zip" and path.name != "manifest.json":
        # Recognize renamed manifests by structure as well as the usual filename.
        # Ordinary large JSON exports keep their existing streaming fast path.
        manifest = False
        if path.stat().st_size < 2 * 1024 * 1024:
            try:
                manifest = "chunked" in _json(path)
            except (ValueError, UnicodeError):
                # Ordinary malformed JSON is still handled by the analysis job,
                # whose errors deliberately omit local filenames and raw input.
                pass
        if not manifest:
            yield path
            return
    with tempfile.TemporaryDirectory(prefix="input-", dir=data_paths.get().cache) as directory:
        root = Path(directory)
        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path) as archive:
                entries = archive.infolist()
                if len(entries) > 10000 or sum(i.file_size for i in entries) > MAX_INPUT_BYTES:
                    raise ValueError("导出包文件过多或解压后超过 512 MiB")
                seen = set()
                for entry in entries:
                    relative = safe_relative(entry.filename)
                    if entry.is_dir():
                        continue
                    if relative.suffix.lower() not in (".json", ".jsonl") or any(p.startswith(".") for p in relative.parts):
                        continue
                    dest = root / "source" / relative
                    if dest in seen:
                        raise ValueError("导出包包含重复路径")
                    seen.add(dest)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(entry) as src, dest.open("xb") as out:
                        import shutil
                        shutil.copyfileobj(src, out)
            path = root / "source"
        target = root / "merged.json"
        merge_exports([path], target)
        yield target
