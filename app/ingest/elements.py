# -*- coding: utf-8 -*-
"""content.elements[] → 归一化摘要。

实测 13 种元素：text / image / at / reply / system / json / face / forward /
market_face / video / file / wallet / audio。这里逐元素取值，**不**使用
content.text（后者混有占位符与系统文案，实测多出 1,042,665 字符）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .models import MessageKind, Mention, ReplyRef, Resource

#: 正文里出现这些就算「分享了链接」。json 卡片（小程序/分享）单独判。
_URL_RE = re.compile(r"https?://|www\.", re.IGNORECASE)
#: 跨元素拼正文时，非文本元素（图片/卡片/转发…）两侧插入换行。
_TEXT_GAP = "\n"
_WS_RE = re.compile(r"[ \t\u3000]+")


@dataclass(frozen=True, slots=True)
class ElementSummary:
    """一条消息的元素级摘要。

    对应需求里的 (kind, text, has_link, mentions, reply_to, resources)，
    额外携带各类型的计数（榜单要用）与系统消息子类型。
    """

    kind: MessageKind
    text: str
    has_link: bool = False
    mentions: Tuple[Mention, ...] = ()
    reply_to: Optional[ReplyRef] = None
    resources: Tuple[Resource, ...] = ()
    image_count: int = 0
    sticker_count: int = 0
    face_count: int = 0
    forward_count: int = 0
    forward_message_count: int = 0
    card_title: str = ""
    system_subtype: Optional[int] = None
    has_video: bool = False
    has_audio: bool = False
    has_file: bool = False
    has_wallet: bool = False


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _join_text_parts(parts: Sequence[Tuple[str, str]]) -> str:
    """把 (kind, text) 序列拼成正文。

    * 连续 text 元素直接相连（QQ 会把一句话拆成多个 text 元素）。
    * 非 text 元素（image / json / forward / video …）两侧插换行。
    * at / reply 元素**不进入正文**：@名字 是别人，回复引用是别人的话。
    """

    chunks: List[str] = []
    buffer: List[str] = []

    def flush() -> None:
        if buffer:
            joined = "".join(buffer).strip()
            if joined:
                chunks.append(joined)
            buffer.clear()

    for kind, text in parts:
        if kind == "text":
            if text:
                buffer.append(text)
            continue
        if kind in ("at", "reply"):
            # 内联元素：不打断句子，也不贡献正文。
            continue
        flush()
    flush()
    return _TEXT_GAP.join(chunks)


def _clean(text: str) -> str:
    """去链接、压缩空白。链接本身由 has_link 记录。"""

    if not text:
        return ""
    if "http" in text or "www." in text:
        text = _URL_RE.sub(" ", text)
    if "\n" in text:
        lines = [_WS_RE.sub(" ", line).strip() for line in text.split("\n")]
        return "\n".join(line for line in lines if line).strip()
    return _WS_RE.sub(" ", text).strip()




def _media_resource(kind: str, data: Dict[str, Any]) -> Resource:
    """video / audio / file 元素里的附件信息。

    这三种元素在 QCE 导出里的 data 只有 @@filename@@ / @@size@@ / 可选 @@md5@@ 与
    @@duration@@（视频没有 url，下载链接要去 content.resources 里找）。
    不去 content.resources 抓 —— 那条路需要把每条消息的顶层数组也传进来，
    而文件名与体积这两件「做榜必需」的信息元素里本来就全有。
    """

    return Resource(
        kind=kind,
        filename=str(data.get("filename") or ""),
        size=_as_int(data.get("size")),
        md5=str(data.get("md5") or ""),
        subtype=str(data.get("duration") or ""),
    )


def summarize_elements(
    elements: Optional[Sequence[Dict[str, Any]]],
    *,
    is_system: bool = False,
    declared_type: str = "",
) -> ElementSummary:
    """把元素数组压成 ElementSummary。"""

    parts: List[Tuple[str, str]] = []
    mentions: List[Mention] = []
    resources: List[Resource] = []
    reply_to: Optional[ReplyRef] = None
    image_count = 0
    sticker_count = 0
    face_count = 0
    forward_count = 0
    forward_message_count = 0
    card_title = ""
    card_url = ""
    system_subtype: Optional[int] = None
    has_video = has_audio = has_file = has_wallet = False
    system_text = ""

    for element in elements or ():
        if not isinstance(element, dict):
            continue
        etype = element.get("type") or ""
        data = element.get("data") or {}

        if etype == "text":
            parts.append(("text", data.get("text") or ""))
        elif etype == "at":
            uin = data.get("uin")
            mentions.append(
                Mention(
                    uid=str(data.get("uid") or ""),
                    uin=str(uin) if uin not in (None, "") else None,
                    name=str(data.get("name") or ""),
                    at_type=_as_int(data.get("atType")),
                )
            )
        elif etype == "reply":
            message_id = str(data.get("messageId") or data.get("referencedMessageId") or "")
            sender_uin = data.get("senderUin")
            reply_to = ReplyRef(
                message_id=message_id,
                sender_uin=str(sender_uin) if sender_uin not in (None, "", "0") else None,
                sender_name=str(data.get("senderName") or ""),
                preview=str(data.get("content") or ""),
            )
            parts.append(("reply", ""))
        elif etype == "image":
            subtype = str(data.get("subType") or "")
            if subtype == "sticker":
                sticker_count += 1
            else:
                image_count += 1
            resources.append(
                Resource(
                    kind="image",
                    filename=str(data.get("filename") or ""),
                    size=_as_int(data.get("size")),
                    width=_as_int(data.get("width")),
                    height=_as_int(data.get("height")),
                    url=str(data.get("url") or ""),
                    md5=str(data.get("md5") or ""),
                    subtype=subtype,
                )
            )
            parts.append(("image", ""))
        elif etype == "face":
            face_count += 1
        elif etype == "market_face":
            face_count += 1
        elif etype == "json":
            card_title = str(data.get("title") or "")
            # 卡片链接藏在 data.url / data.preview 里，正文里没有裸 URL
            card_url = str(data.get("url") or "")
            if not card_url:
                card_url = str(data.get("preview") or "")
            parts.append(("json", ""))
        elif etype == "forward":
            forward_count += 1
            forward_message_count += _as_int(data.get("messageCount"))
            parts.append(("forward", ""))
        elif etype == "video":
            has_video = True
            resources.append(_media_resource("video", data))
            parts.append(("video", ""))
        elif etype == "audio":
            has_audio = True
            resources.append(_media_resource("audio", data))
            parts.append(("audio", ""))
        elif etype == "file":
            has_file = True
            resources.append(_media_resource("file", data))
            parts.append(("file", ""))
        elif etype == "wallet":
            has_wallet = True
            parts.append(("wallet", ""))
        elif etype == "system":
            system_subtype = _as_int(data.get("subType"), -1)
            system_text = str(data.get("text") or "")
            parts.append(("system", ""))

    # 链接必须在清洗**之前**判：_clean 会把 URL 替换成空格，
    # 在清洗后的文本上搜 http 永远是 False（第一版就是这个 bug，
    # 导致「链接分享王」整榜为空）。
    raw_text = _join_text_parts(parts)
    has_link = bool(_URL_RE.search(raw_text))
    if not has_link and card_url:
        has_link = True
    text = _clean(raw_text)
    if is_system and not text and system_text:
        text = _clean(system_text)

    kind = _classify(
        is_system=is_system,
        declared_type=declared_type,
        text=text,
        image_count=image_count,
        sticker_count=sticker_count,
        face_count=face_count,
        forward_count=forward_count,
        card_title=card_title,
        has_video=has_video,
        has_audio=has_audio,
        has_file=has_file,
        has_wallet=has_wallet,
        has_reply=reply_to is not None,
    )
    return ElementSummary(
        kind=kind,
        text=text,
        has_link=has_link,
        mentions=tuple(mentions),
        reply_to=reply_to,
        resources=tuple(resources),
        image_count=image_count,
        sticker_count=sticker_count,
        face_count=face_count,
        forward_count=forward_count,
        forward_message_count=forward_message_count,
        card_title=card_title,
        system_subtype=system_subtype,
        has_video=has_video,
        has_audio=has_audio,
        has_file=has_file,
        has_wallet=has_wallet,
    )


def _classify(
    *,
    is_system: bool,
    declared_type: str,
    text: str,
    image_count: int,
    sticker_count: int,
    face_count: int,
    forward_count: int,
    card_title: str,
    has_video: bool,
    has_audio: bool,
    has_file: bool,
    has_wallet: bool,
    has_reply: bool,
) -> MessageKind:
    """主类型判定。顺序即优先级。

    关键点：declared_type（msg.type）**只在元素为空时兜底**，因为实测
    纯图消息的 msg.type 仍然是 "text"。
    """

    if is_system or declared_type == "system":
        return MessageKind.SYSTEM
    if forward_count:
        return MessageKind.FORWARD
    if card_title:
        return MessageKind.CARD
    if text:
        return MessageKind.TEXT
    if sticker_count:
        return MessageKind.STICKER
    if image_count:
        return MessageKind.IMAGE
    if face_count:
        return MessageKind.FACE
    if has_video:
        return MessageKind.VIDEO
    if has_audio:
        return MessageKind.AUDIO
    if has_file:
        return MessageKind.FILE
    if has_wallet:
        return MessageKind.WALLET
    if has_reply:
        return MessageKind.EMPTY
    return MessageKind.EMPTY
