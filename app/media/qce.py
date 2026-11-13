"""Selective native downloads through the same local bridge used by QCE.

QCE's public download-file route serves exports, not arbitrary media. This
adapter therefore explicitly requires its local NapCat bridge, on the computer
running QQ. No claim is made that its public HTTP API exposes this operation.
"""

from hashlib import md5, sha256
from pathlib import Path, PureWindowsPath
import os
import time
from io import BytesIO
from PIL import Image
import json
import re
import sqlite3
from urllib.parse import urlparse
import zlib

import httpx

from ..ingest.bundle import _sources, _messages
from .images import MAX_SOURCE_BYTES

DEFAULTS = dict(bridgeUrl="http://127.0.0.1:40654", cacheRoots=[], rawCache="",
                autoLocate=True, searchRoots=[], onlineAttempts=12)


def settings(value=None):
    result = {**DEFAULTS, **(value or {})}
    if set(result) != set(DEFAULTS):
        raise ValueError("未知 QCE 设置")
    if not isinstance(result["bridgeUrl"], str):
        raise ValueError("QCE 桥接地址须为字符串")
    parsed = urlparse(result["bridgeUrl"])
    try:
        parsed.port
    except ValueError:
        raise ValueError("QCE 桥接端口无效") from None
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
    ):
        raise ValueError("QCE 桥接地址须为本机 HTTP 地址，如 http://127.0.0.1:40654")
    for field in ("cacheRoots", "searchRoots"):
        if (not isinstance(result[field], list) or len(result[field]) > 20
                or any(not isinstance(p, str) for p in result[field])):
            raise ValueError("缓存/查找目录须为最多 20 个本地目录")
        result[field] = list(dict.fromkeys(os.path.expandvars(p.strip().strip('"'))
                                         for p in result[field] if p.strip()))
    if not isinstance(result["rawCache"], str):
        raise ValueError("原始消息缓存须为本地文件路径")
    result["rawCache"] = os.path.expandvars(result["rawCache"].strip().strip('"'))
    if not isinstance(result["autoLocate"], bool):
        raise ValueError("自动定位须为开关")
    if type(result["onlineAttempts"]) is not int or not 1 <= result["onlineAttempts"] <= 50:
        raise ValueError("每张图的在线实例尝试数须为 1–50")
    result["bridgeUrl"] = result["bridgeUrl"].rstrip("/")
    return result


class Bridge:
    def __init__(self, url, *, transport=None, timeout=25):
        self.available = True
        self.client = httpx.Client(base_url=url, timeout=timeout, trust_env=False, transport=transport)

    def close(self):
        self.client.close()

    def rpc(self, method, params):
        cancel = getattr(self, "cancel", None)
        if cancel is not None and cancel.is_set():
            raise InterruptedError()
        deadline = getattr(self, "deadline", None)
        if deadline is not None and deadline <= time.monotonic():
            raise ValueError("本张图片在线获取超时")
        response = self.client.post(
            "/rpc", json=dict(id="groupreport", method=method, params=params),
            **({"timeout": min(25, max(.1, deadline - time.monotonic()))} if deadline else {}),
        )
        response.raise_for_status()
        body = response.json()
        if body.get("ok") is not True:
            raise ValueError("QCE 桥接调用未成功：" + method)
        return body.get("result")

    def health(self):
        response = self.client.get("/healthz")
        response.raise_for_status()
        if response.json().get("ok") is not True:
            raise ValueError("桥接服务未就绪")
        info = self.rpc("Core.selfInfo", [])
        return dict(
            connected=True, account=str(info.get("uin") or "") if isinstance(info, dict) else ""
        )

    def messages(self, ref):
        if not self.available:
            return []
        peer = dict(chatType=ref["chatType"], peerUid=ref["peerUid"], guildId="")
        if ref.get("seq") and ref["seq"] != "0":
            for method in ("MsgService.getMsgsBySeqRange", "MsgApi.getMsgsBySeqRange"):
                try:
                    result = self.rpc(method, [peer, ref["seq"], ref["seq"]])
                    if any(
                        str(row.get("msgId")) == ref["messageId"] for row in raw_messages(result)
                    ):
                        return result
                except (ValueError, httpx.HTTPError):
                    continue
        for method in ("MsgService.getMsgsIncludeSelf", "MsgApi.getMsgHistory"):
            try:
                result = self.rpc(method, [peer, ref["messageId"], 1, True])
                if any(str(row.get("msgId")) == ref["messageId"] for row in raw_messages(result)):
                    return result
            except (ValueError, httpx.HTTPError):
                continue
        return []

    def download(self, ref, element_id, destination):
        if not self.available:
            raise ValueError("QCE 桥接未连接")
        destination = Path(destination).resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        result = self.rpc(
            "FileApi.downloadMedia",
            [
                ref["messageId"],
                ref["chatType"],
                ref["peerUid"],
                element_id,
                "",
                str(destination),
                15000,
                True,
            ],
        )
        # SourcePath is a requested output path, not a portable cache guess.
        path = (
            destination
            if destination.is_file()
            else Path(result if isinstance(result, str) else (result or {}).get("path", ""))
        )
        return read_image(path)

    def original_url(self, pic):
        # Let the user's own NapCat resolve access parameters. Never persist
        # the signed address or include it in a report/job error.
        return self.rpc("FileApi.getImageUrl", [pic])


def read_image(path):
    path = Path(path)
    if not path.is_file() or path.stat().st_size > MAX_SOURCE_BYTES:
        raise ValueError("图片文件缺失或过大")
    data = path.read_bytes()
    if not data:
        raise ValueError("图片文件为空")
    with Image.open(BytesIO(data)) as image:
        if image.format not in {"PNG", "JPEG", "GIF", "WEBP"}:
            raise ValueError("缓存文件不是支持的图片")
        image.verify()
    return data


def references(paths, keys, cancel=None):
    """Stream only addressing for requested keys; do not load a full raw cache."""
    wanted = set(keys)
    result = {key: [] for key in wanted}
    seen = {key: set() for key in wanted}
    for path, header, chunks in _sources(paths):
        chat = header.get("chatInfo", {})
        peer = str(chat.get("peerUid") or chat.get("groupCode") or "")
        chat_type = 2 if str(chat.get("type", "group")) in {"group", "2"} else 1
        for message in _messages(path, chunks):
            if cancel is not None and cancel.is_set():
                raise InterruptedError()
            for element in message.get("content", {}).get("elements", []):
                if element.get("type") != "image":
                    continue
                data = element.get("data") or {}
                url = str(data.get("url") or "")
                key = str(data.get("md5") or "").lower() or (
                    "url:" + sha256(url.encode()).hexdigest()
                    if url.startswith(("https://", "http://"))
                    else ""
                )
                if key not in wanted:
                    continue
                ref = dict(
                    messageId=str(message.get("id") or ""),
                    seq=str(message.get("seq") or ""),
                    peerUid=peer,
                    chatType=chat_type,
                )
                if url:
                    ref["url"] = url
                if type(data.get("size")) is int and 0 < data["size"] <= MAX_SOURCE_BYTES:
                    ref["bytes"] = data["size"]
                # Keep every selected occurrence for cheap indexed local lookups.
                # A cached original may belong to a middle occurrence, not the ends.
                token = (ref["messageId"], ref["peerUid"], ref["chatType"])
                if token not in seen[key]:
                    seen[key].add(token)
                    result[key].append(ref)
    return result


def raw_messages(value):
    if isinstance(value, list):
        for child in value:
            yield from raw_messages(child)
    elif isinstance(value, dict):
        if "elements" in value and "msgId" in value:
            yield value
        else:
            for key in ("msgList", "msgs", "messages", "data", "result"):
                if key in value:
                    yield from raw_messages(value[key])


def matching_elements(raw, key, ref):
    if (
        str(raw.get("msgId") or "") != ref["messageId"]
        or str(raw.get("peerUid") or "") != ref["peerUid"]
    ):
        return
    for element in raw.get("elements", []):
        pic = element.get("picElement") or {}
        if str(pic.get("md5HexStr") or "").lower() == key:
            yield element, pic


def local_records(paths, refs):
    """Reuse read-only connections, including caches from several export sets."""
    if isinstance(paths, (str, Path)):
        paths = [paths]
    databases = []
    try:
        for path in dict.fromkeys(str(p) for p in paths if p):
            try:
                if Path(path).is_file():
                    databases.append(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=.2))
            except sqlite3.Error:
                continue
        for ref in refs:
            records = []
            for db in databases:
                try:
                    row = db.execute("SELECT raw FROM messages WHERE id=?", (ref["messageId"],)).fetchone()
                    if row:
                        record = json.loads(zlib.decompress(row[0]) if isinstance(row[0], bytes) else row[0])
                        if isinstance(record, dict):
                            records.append(record)
                except (ValueError, TypeError, sqlite3.Error, zlib.error, UnicodeError):
                    continue
            yield ref, records
    finally:
        for db in databases:
            db.close()


def relocated_paths(source, roots):
    """Map a raw message's stable QQ suffix to current roots, without fuzzy search."""
    parts = PureWindowsPath(str(source)).parts
    lower = [part.casefold() for part in parts]
    account = next((p for p in parts if re.fullmatch(r"[1-9]\d{4,12}", p)), "")
    anchors = {"nt_data", "nt_qq", "emoji", "resources", "image", "images", "pic"}
    seen = set()
    for directory in roots:
        root = Path(directory).expanduser()
        root_parts = root.parts
        root_account = next((p for p in root_parts if re.fullmatch(r"[1-9]\d{4,12}", p)), "")
        if account and root_account and account != root_account:
            continue
        root_lower = [p.casefold() for p in root_parts]
        for i, part in enumerate(lower):
            if part not in anchors:
                continue
            # Root may be nt_data itself, a subfolder, or its owning account.
            for j in range(i, len(parts) - 1):
                suffix = lower[i:j + 1]
                if len(root_lower) >= len(suffix) and root_lower[-len(suffix):] == suffix:
                    target = root.joinpath(*parts[j + 1:])
                    token = os.path.normcase(str(target))
                    if token not in seen:
                        seen.add(token)
                        yield target
            if account and root_account == account and root.name == account:
                target = root.joinpath(*parts[i:])
                token = os.path.normcase(str(target))
                if token not in seen:
                    seen.add(token)
                    yield target


def linked_image(pic, roots):
    source = pic.get("sourcePath")
    if not isinstance(source, str) or not source:
        raise ValueError("原消息未提供本地图片路径")
    try:
        return read_image(source), "raw-message-cache"
    except (OSError, ValueError):
        pass
    matches = {}
    for path in relocated_paths(source, roots):
        try:
            data = read_image(path)
            # Re-encoded bytes are allowed only by an unambiguous raw-record link.
            matches[sha256(data).hexdigest()] = data
        except (OSError, ValueError):
            continue
    if len(matches) == 1:
        return next(iter(matches.values())), "relocated-message-cache"
    raise ValueError("旧路径无可确认的唯一原图")


def occurrence_indices(count, limit):
    """Recent first, then oldest and spread-out occurrences, without duplicates."""
    if not count:
        return []
    positions = [count - 1, 0, count - 2, 1]
    positions += [round(i * (count - 1) / max(1, limit - 1)) for i in range(limit)]
    positions += list(range(count - 1, -1, -1))
    return list(dict.fromkeys(i for i in positions if 0 <= i < count))[:limit]


def cache_index(roots, keys, cancel=None, *, sizes=None):
    result = {key: [] for key in keys}
    by_size = {}
    for key, values in (sizes or {}).items():
        if key in result:
            for size in values:
                if type(size) is int and 0 < size <= MAX_SOURCE_BYTES:
                    by_size.setdefault(size, set()).add(key)
    visited = set()
    pending = [Path(root).expanduser() for root in roots]
    while pending:
        if cancel is not None and cancel.is_set():
            raise InterruptedError()
        directory = pending.pop()
        token = os.path.normcase(str(directory.absolute()))
        if token in visited:
            continue
        visited.add(token)
        try:
            # Windows DirEntry supplies file sizes from directory enumeration;
            # avoid a separate filesystem stat for every cached image.
            with os.scandir(directory) as entries:
                for entry in entries:
                    if cancel is not None and cancel.is_set():
                        raise InterruptedError()
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if by_size or "thumb" not in entry.name.lower():
                            pending.append(Path(entry.path))
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    path = Path(entry.path)
                    match = re.match(r"([0-9a-fA-F]{32})(?:[_.-]|$)", entry.name)
                    if match and match[1].lower() in result and "thumb" not in str(directory).lower():
                        result[match[1].lower()].append(path)
                    if not by_size:
                        continue
                    size = entry.stat(follow_symlinks=False).st_size
                    if size not in by_size:
                        continue
                    # A renamed original (even in Thumb) is safe only when its
                    # actual bytes match a selected source's exact MD5.
                    with path.open("rb") as stream:
                        digest = md5()
                        remaining = size
                        while remaining > 0:
                            if cancel is not None and cancel.is_set():
                                raise InterruptedError()
                            data = stream.read(min(65536, remaining))
                            if not data:
                                break
                            digest.update(data)
                            remaining -= len(data)
                        if remaining or stream.read(1):
                            continue
                    key = digest.hexdigest()
                    if key in by_size[size] and path not in result[key]:
                        result[key].append(path)
        except InterruptedError:
            raise
        except OSError:
            continue
    return result


def acquire(key, refs, config, bridge, destination, candidates=(), cancel=None, remote=None):
    def check_cancel():
        if cancel is not None and cancel.is_set():
            raise InterruptedError()

    # Filename alone is never sufficient evidence of image identity.
    for path in candidates:
        check_cancel()
        try:
            data = read_image(path)
            if md5(data).hexdigest() == key:
                return data, "md5-cache"
        except (OSError, ValueError):
            continue
    online_refs = occurrence_indices(len(refs), config.get("onlineAttempts", 12))
    raw_for_online = {}
    linked_fallback = None
    paths = config.get("rawCaches", [config.get("rawCache", "")])
    for index, (ref, local) in enumerate(local_records(paths, refs)):
        check_cancel()
        if index in online_refs:
            raw_for_online[index] = local
        for raw in local:
            for element, pic in matching_elements(raw, key, ref):
                try:
                    linked = linked_image(pic, config.get("cacheRoots", []))
                    if remote is None or md5(linked[0]).hexdigest() == key:
                        return linked
                    linked_fallback = linked_fallback or linked
                except (OSError, ValueError):
                    pass
    if not getattr(bridge, "available", True):
        if linked_fallback:
            return linked_fallback
        raise ValueError("缓存未命中且 QCE 桥接未连接；请自动查找目录或启动同账号 QQ/QCE 后重试")
    deadline = time.monotonic() + 90
    bridge.deadline = deadline
    bridge.cancel = cancel
    try:
        for index in online_refs:
            check_cancel()
            if time.monotonic() >= deadline:
                break
            ref = refs[index]
            tried = set()
            for stage in ("local", "online"):
                if stage == "local":
                    records = raw_for_online.get(index, [])
                else:
                    try:
                        records = list(raw_messages(bridge.messages(ref)))
                    except (ValueError, httpx.HTTPError):
                        records = []
                for raw in records:
                    for element, pic in matching_elements(raw, key, ref):
                        check_cancel()
                        try:
                            linked = linked_image(pic, config.get("cacheRoots", []))
                            if remote is None or md5(linked[0]).hexdigest() == key:
                                return linked
                            linked_fallback = linked_fallback or linked
                        except (OSError, ValueError):
                            pass
                        element_id = str(element.get("elementId") or "")
                        if element_id and element_id not in tried:
                            tried.add(element_id)
                            if remote is not None:
                                try:
                                    url = bridge.original_url(pic)
                                    data, _ = remote.original(key, url, cancel, deadline=deadline)
                                    return data, "qce-url-md5"
                                except InterruptedError:
                                    raise
                                except (OSError, ValueError, httpx.HTTPError):
                                    pass
                            try:
                                return bridge.download(ref, element_id, destination), "qce-native"
                            except InterruptedError:
                                raise
                            except (OSError, ValueError, httpx.HTTPError):
                                continue
    finally:
        bridge.deadline = None
    if linked_fallback:
        return linked_fallback
    raise ValueError("未取到原图：请确认同账号 QQ 与 QCE 在线、原消息仍可访问；可增加实例尝试数或补充目录后重试")
