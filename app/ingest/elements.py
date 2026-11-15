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

from .models import Face, Interact, MarketFace, MessageKind, Mention, ReplyRef, Resource, SenderRef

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
    #: QQ 自带表情（face 元素）。与 market_face 分开计数：这两类在导出里是
    #: 两种元素，混在一起就再也分不出「自带表情用了多少」。
    face_count: int = 0
    #: QQ 表情商城（market_face 元素）。表情包的包名与名字都在这个元素里。
    market_face_count: int = 0
    forward_count: int = 0
    forward_message_count: int = 0
    forward_unknown_count: int = 0
    joined_members: Tuple[SenderRef, ...] = ()
    card_title: str = ""
    #: 卡片链接（json 元素的 data.url / data.preview）。正文里的裸 URL 已被剥掉，
    #: 所以「链接指向哪个域名」「卡片来自哪个 App」只能靠这个字段。
    card_url: str = ""
    system_subtype: Optional[int] = None
    has_video: bool = False
    has_audio: bool = False
    has_file: bool = False
    has_wallet: bool = False
    interact: Optional[Interact] = None
    #: 自带表情明细（name / id / faceType）。计数留 face_count，明细走这里 ——
    #: 「最常用小黄脸」要的是名字，不是个数。
    faces: Tuple[Face, ...] = ()
    #: 商城表情明细（name / emojiId / emojiPackageId）。包号只在元素里，
    #: 只留计数的话「这些表情来自哪些包」就永远算不出来。
    market_faces: Tuple[MarketFace, ...] = ()


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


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


#: 互动动作的图标标记。真实导出 3,821 条 subType=17 里 3,803 条带它；
#: 剩下 18 条是「被设为了精华」「红包运气王」这类**长得像**的系统灰条。
_NUDGE_MARK = "nudgeaction"


def _parse_interact(items: Any) -> Optional[Interact]:
    """items 数组 → Interact。不是互动动作就返回 None。

    真实结构（5 项，占 3,180/3,821）：

        [0] qq  发起者 {text, uid}
        [1] img nudge 图标 {src}
        [2] nor 动词 {text:"踢了踢"}
        [3] qq  受者 {text, uid}
        [4] nor 尾巴 {text:"的尸体，噫，恶心"}

    还有 4 项（没有尾巴，612 条）、以及 4 项但 qq 顺序打乱（11 条，
    「的电子木鱼」）——所以按类型找位置，不按下标取。
    """

    if not isinstance(items, list) or not items:
        return None
    icon_at = -1
    for pos, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        if item.get("type") == "img" and _NUDGE_MARK in str(item.get("src") or ""):
            icon_at = pos
            break
    if icon_at < 0:
        return None

    verb = ""
    verb_at = -1
    for pos in range(icon_at + 1, len(items)):
        item = items[pos]
        if isinstance(item, dict) and item.get("type") == "nor":
            verb = str(item.get("text") or "").strip()
            verb_at = pos
            break
    if not verb or verb_at < 0:
        return None

    def _qq_in(indices) -> Optional[Dict[str, Any]]:
        for pos in indices:
            item = items[pos]
            if isinstance(item, dict) and item.get("type") == "qq":
                return item
        return None

    source = _qq_in(range(icon_at - 1, -1, -1))
    target = _qq_in(range(verb_at + 1, len(items)))
    if source is None or target is None:
        return None

    tail = ""
    for pos in range(verb_at + 1, len(items)):
        item = items[pos]
        if isinstance(item, dict) and item.get("type") == "nor":
            tail = str(item.get("text") or "").strip()
            break

    return Interact(
        verb=verb,
        from_uid=str(source.get("uid") or ""),
        from_name=str(source.get("text") or ""),
        to_uid=str(target.get("uid") or ""),
        to_name=str(target.get("text") or ""),
        tail=tail,
    )


def joined_members(data):
    """Accept identified system targets, never a sender or a display-name guess."""
    group = data.get("groupElement") or {}
    if isinstance(group, dict) and group.get("type") in (1, "1") and isinstance(group.get("memberAdd"), dict):
        uid = str(group.get("memberUid") or "")
        uin = str(group.get("memberUin") or "")
        if uid or (uin and uin != "0"):
            return (SenderRef(uid=uid or None, uin=uin or None,
                              name=str(group.get("memberNick") or "")),)
    # JSON/XML gray tips retain typed qq nodes. In invitation tips the joining
    # target is the qq node immediately before the explicit join action.
    previous = None
    result = []
    for item in data.get("items") or ():
        if not isinstance(item, dict):
            continue
        if item.get("type") == "qq":
            previous = item
        elif item.get("type") in ("nor", "text") and re.match(r"^\s*(?:加入(?:了)?(?:本群|群聊|群)|已加入(?:本群|群聊|群))", str(item.get("text") or item.get("txt") or "")):
            if previous:
                uid = str(previous.get("uid") or "")
                uin = str(previous.get("uin") or "")
                if uid or (uin and uin != "0"):
                    result.append(SenderRef(uid=uid or None, uin=uin or None,
                                            name=str(previous.get("text") or previous.get("nm") or "")))
            previous = None
    return tuple(result)


def summarize_elements(
    elements: Optional[Sequence[Dict[str, Any]]],
    *,
    is_system: bool = False,
    declared_type: str = "",
) -> ElementSummary:
    """把元素数组压成 ElementSummary。"""

    # 快路径：单元素纯文本（实测 81016 条里占 61.7%）。
    # 走完整循环时这条消息要建 4 个 list、拼一次、判一次类型；这里直接算，
    # 结果与通用路径逐字段相同（空元素、非 dict、多元素都不进这条）。
    if elements:
        if len(elements) == 1:
            only = elements[0]
            if isinstance(only, dict) and (only.get("type") or "") == "text":
                piece = (only.get("data") or {}).get("text") or ""
                raw_text = piece.strip()
                text = _clean(raw_text)
                return ElementSummary(
                    kind=_classify(
                        is_system=is_system,
                        declared_type=declared_type,
                        text=text,
                        image_count=0,
                        sticker_count=0,
                        face_count=0,
                        market_face_count=0,
                        forward_count=0,
                        card_title="",
                        has_video=False,
                        has_audio=False,
                        has_file=False,
                        has_wallet=False,
                        has_reply=False,
                    ),
                    text=text,
                    has_link=bool(_URL_RE.search(raw_text)),
                )

    # 正文按「连续 text 攒成一段」处理：buf 攒当前这段，chunks 是已完成的段落。
    # 规则：连续 text 直接相连；at / reply 不打断句子也不贡献正文；其余元素
    # 两侧插换行，直接积累正文段落。
    buf: List[str] = []
    chunks: List[str] = []
    mentions: List[Mention] = []
    resources: List[Resource] = []
    reply_to: Optional[ReplyRef] = None
    image_count = 0
    sticker_count = 0
    face_count = 0
    market_face_count = 0
    forward_count = 0
    forward_message_count = 0
    forward_unknown_count = 0
    joins = []
    card_title = ""
    card_url = ""
    system_subtype: Optional[int] = None
    has_video = has_audio = has_file = has_wallet = False
    system_text = ""
    interact: Optional[Interact] = None
    faces: List[Face] = []
    market_faces: List[MarketFace] = []

    for element in elements or ():
        if not isinstance(element, dict):
            continue
        etype = element.get("type") or ""
        data = element.get("data") or {}

        if etype == "text":
            piece = data.get("text") or ""
            if piece:
                buf.append(piece)
            continue
        if etype == "at":
            uin = data.get("uin")
            mentions.append(
                Mention(
                    uid=str(data.get("uid") or ""),
                    uin=str(uin) if uin not in (None, "") else None,
                    name=str(data.get("name") or ""),
                    at_type=_as_int(data.get("atType")),
                )
            )
            continue
        if etype == "reply":
            message_id = str(data.get("messageId") or data.get("referencedMessageId") or "")
            sender_uin = data.get("senderUin")
            reply_to = ReplyRef(
                message_id=message_id,
                sender_uin=str(sender_uin) if sender_uin not in (None, "", "0") else None,
                sender_name=str(data.get("senderName") or ""),
                preview=str(data.get("content") or ""),
            )
            continue
        # 表情（face / market_face）只计数、不占正文位置，因此**不打断**
        # 前后的连续文本：它们与 at / reply 一样属于「内联元素」，不触发下面的
        # flush。这两支必须先于 flush 处理，否则「文字 + 表情 + 文字」会被
        # 拆成两段（实测 81106 条里会有 11 条多出换行）。
        if etype == "face":
            face_count += 1
            faces.append(
                Face(
                    name=str(data.get("name") or ""),
                    face_id=str(data.get("id") or ""),
                    face_type=_as_int(data.get("faceType")),
                    pack_id=_as_int(data.get("packId")),
                )
            )
            continue
        if etype == "market_face":
            market_face_count += 1
            market_faces.append(
                MarketFace(
                    name=str(data.get("name") or ""),
                    emoji_id=str(data.get("emojiId") or ""),
                    package_id=_as_int(data.get("emojiPackageId")),
                    url=str(data.get("url") or ""),
                )
            )
            continue

        # 其余元素（image / json / forward / video …）在正文两侧插换行：
        # 先把攒着的连续 text 收成一段，再记录本元素的信息。
        if buf:
            joined = "".join(buf).strip()
            if joined:
                chunks.append(joined)
            buf.clear()

        if etype == "image":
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
        elif etype == "json":
            card_title = str(data.get("title") or "")
            # 卡片链接藏在 data.url / data.preview 里，正文里没有裸 URL
            card_url = str(data.get("url") or "")
            if not card_url:
                card_url = str(data.get("preview") or "")
        elif etype == "forward":
            forward_count += 1
            inner_count = max(0, _as_int(data.get("messageCount")))
            forward_message_count += inner_count
            forward_unknown_count += int(inner_count == 0)
        elif etype == "video":
            has_video = True
            resources.append(_media_resource("video", data))
        elif etype == "audio":
            has_audio = True
            resources.append(_media_resource("audio", data))
        elif etype == "file":
            has_file = True
            resources.append(_media_resource("file", data))
        elif etype == "wallet":
            has_wallet = True
        elif etype == "system":
            system_subtype = _as_int(data.get("subType"), -1)
            system_text = str(data.get("text") or "")
            joins.extend(joined_members(data))
            # 互动动作（拍/戳/踢那一类）只在 subType=17 里出现。
            # 判「是不是互动」用**结构**：items 里必须有一个 nudge 图标，
            # 图标后面第一个 nor 是动词，动词前面最近的 qq 是发起者、
            # 后面最近的 qq 是受者。不用动词白名单 —— 换群可能多出新手势。
            if interact is None and system_subtype == 17:
                interact = _parse_interact(data.get("items"))

    # 链接必须在清洗**之前**判：_clean 会把 URL 替换成空格，
    # 在清洗后的文本上搜 http 永远是 False（第一版就是这个 bug，
    # 导致「链接分享王」整榜为空）。
    if buf:
        joined = "".join(buf).strip()
        if joined:
            chunks.append(joined)
    raw_text = _TEXT_GAP.join(chunks)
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
        market_face_count=market_face_count,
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
        market_face_count=market_face_count,
        forward_count=forward_count,
        forward_message_count=forward_message_count,
        forward_unknown_count=forward_unknown_count,
        joined_members=tuple(joins),
        card_title=card_title,
        card_url=card_url,
        system_subtype=system_subtype,
        interact=interact,
        faces=tuple(faces),
        market_faces=tuple(market_faces),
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
    market_face_count: int,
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
    if face_count or market_face_count:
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
