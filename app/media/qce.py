"""Selective native downloads through the same local bridge used by QCE.

QCE's public download-file route serves exports, not arbitrary media. This
adapter therefore explicitly requires its local NapCat bridge, on the computer
running QQ. No claim is made that its public HTTP API exposes this operation.
"""

from hashlib import md5, sha256
from pathlib import Path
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

DEFAULTS = dict(bridgeUrl="http://127.0.0.1:40654", cacheRoots=[], rawCache="")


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
    if (
        not isinstance(result["cacheRoots"], list)
        or len(result["cacheRoots"]) > 20
        or any(not isinstance(p, str) for p in result["cacheRoots"])
    ):
        raise ValueError("缓存目录须为最多 20 个本地目录")
    if not isinstance(result["rawCache"], str):
        raise ValueError("原始消息缓存须为本地文件路径")
    result["bridgeUrl"] = result["bridgeUrl"].rstrip("/")
    return result


class Bridge:
    def __init__(self, url, *, transport=None):
        self.available = True
        self.client = httpx.Client(base_url=url, timeout=25, trust_env=False, transport=transport)

    def close(self):
        self.client.close()

    def rpc(self, method, params):
        response = self.client.post(
            "/rpc", json=dict(id="groupreport", method=method, params=params)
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


def local_records(path, refs):
    db = None
    try:
        if path and Path(path).is_file():
            try:
                db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
            except sqlite3.Error:
                pass
        for ref in refs:
            records = []
            if db is not None:
                try:
                    row = db.execute(
                        "SELECT raw FROM messages WHERE id=?", (ref["messageId"],)
                    ).fetchone()
                    if row:
                        records = [
                            json.loads(
                                zlib.decompress(row[0]) if isinstance(row[0], bytes) else row[0]
                            )
                        ]
                except (ValueError, sqlite3.Error, zlib.error):
                    pass
            yield ref, records
    finally:
        if db is not None:
            db.close()


def cache_index(roots, keys):
    result = {key: [] for key in keys}
    for root in roots:
        path = Path(root).expanduser()
        if not path.is_dir():
            continue
        for candidate in path.rglob("*"):
            if not candidate.is_file() or "thumb" in str(candidate.parent).lower():
                continue
            match = re.match(r"([0-9a-fA-F]{32})(?:[_.-]|$)", candidate.name)
            if match and match[1].lower() in result:
                result[match[1].lower()].append(candidate)
    return result


def acquire(key, refs, config, bridge, destination, candidates=()):
    # Filename alone is never sufficient evidence of image identity.
    for path in candidates:
        try:
            data = read_image(path)
            if md5(data).hexdigest() == key:
                return data, "md5-cache"
        except (OSError, ValueError):
            continue
    online_refs = list(
        dict.fromkeys(range(min(2, len(refs))))
        | dict.fromkeys(range(max(0, len(refs) - 2), len(refs)))
    )
    raw_for_online = {}
    for index, (ref, local) in enumerate(local_records(config["rawCache"], refs)):
        if index in online_refs:
            raw_for_online[index] = local
        for raw in local:
            for element, pic in matching_elements(raw, key, ref):
                source = pic.get("sourcePath")
                if source:
                    try:
                        # Exact raw message + matching MD5 is a traceable link;
                        # QQ may have re-encoded the cached bytes.
                        return read_image(source), "raw-message-cache"
                    except (OSError, ValueError):
                        pass
    for index in online_refs:
        ref = refs[index]
        local = raw_for_online.get(index, [])
        try:
            online = list(raw_messages(bridge.messages(ref)))
        except (ValueError, httpx.HTTPError):
            online = []
        for raw in online + local:
            for element, pic in matching_elements(raw, key, ref):
                if element.get("elementId"):
                    try:
                        return bridge.download(
                            ref, str(element["elementId"]), destination
                        ), "qce-native"
                    except (OSError, ValueError, httpx.HTTPError):
                        continue
    raise ValueError("未取到原图：请确认同账号 QQ 与 QCE 在线、原消息仍可访问；可补充缓存后重试")
