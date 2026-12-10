# -*- coding: utf-8 -*-
"""归一化数据模型。

设计约束：

* 全部为 frozen dataclass + slots —— 8 万条消息常驻内存时，属性字典是主要开销。
* 不引用任何配置模块；所有可调参数都由调用方显式传入。
* MessageKind 由 content.elements 推导，**不**使用 msg.type——
  实测纯图消息的 msg.type 仍然是 "text"（16287 条）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional, Tuple

#: 东八区相对 UTC 的固定偏移（秒）。中国大陆 1991 年后无夏令时。
SHANGHAI_OFFSET_SECONDS = 8 * 3600
_MS_PER_HOUR = 3_600_000

# Native QQ can report INT64_MAX when the file size is unavailable.
UNKNOWN_FILE_SIZE = (1 << 63) - 1


class MessageKind(str, Enum):
    """消息主类型（按优先级从高到低判定，见 ingest.elements）。"""

    SYSTEM = "system"
    FORWARD = "forward"
    CARD = "card"
    TEXT = "text"
    STICKER = "sticker"
    IMAGE = "image"
    VIDEO = "video"
    AUDIO = "audio"
    FILE = "file"
    FACE = "face"
    WALLET = "wallet"
    EMPTY = "empty"


@dataclass(frozen=True, slots=True)
class Resource:
    """content.resources / 图片元素里的一个附件。"""

    kind: str
    filename: str = ""
    size: int = 0
    width: int = 0
    height: int = 0
    url: str = ""
    md5: str = ""
    subtype: str = ""
    #: Playback length in whole seconds. Zero when the source did not state one.
    duration: int = 0


@dataclass(frozen=True, slots=True)
class SenderRef:
    """单条消息上携带的发送者原始字段（可能只出现一部分）。

    实测 sender 的 key 组合共 13 种，uin 缺失的 3870 条全部是系统消息。
    """

    uin: Optional[str] = None
    uid: Optional[str] = None
    name: str = ""
    nickname: str = ""
    group_card: str = ""
    remark: str = ""
    title: str = ""


@dataclass(frozen=True, slots=True)
class Sender:
    """身份归并后的一个人。

    key 是归并主键：真实 uin 优先，否则 uid:<uid>，否则 unknown。
    aliases 只包含群名片、昵称及非私人备注的导出名称（去重、保序）。
    """

    key: str
    uin: Optional[str]
    uid: Optional[str]
    display_name: str
    aliases: Tuple[str, ...]
    group_cards: Tuple[str, ...] = ()
    nicknames: Tuple[str, ...] = ()
    remarks: Tuple[str, ...] = ()
    message_count: int = 0
    is_bot: bool = False
    #: 群头衔（QQ 群里的「专属头衔」）。同一 uin 的头衔实测恒定，所以是静态属性。
    title: str = ""


@dataclass(frozen=True, slots=True)
class Mention:
    """一个 @ 元素。at_type 1 = @全体成员，2 = @某人。"""

    uid: str = ""
    uin: Optional[str] = None
    name: str = ""
    at_type: int = 0


@dataclass(frozen=True, slots=True)
class Interact:
    """一次「互动动作」（戳一戳 / 拍一拍那一类）。

    NapCat 灰条的结构化条目提供双方的身份和动作。正文里的昵称可能包含
    空格或标点，也可能被截断，无法可靠地用来识别成员。
    """

    verb: str
    from_uid: str = ""
    from_name: str = ""
    to_uid: str = ""
    to_name: str = ""
    #: 动词后面那段尾巴（「的尸体，噫，恶心」），空串表示没有
    tail: str = ""


@dataclass(frozen=True, slots=True)
class Face:
    """一个 QQ 自带表情（face 元素）。

    实测 800 条 face 元素的字段：id / name / faceType 三条恒在，
    另有 66 条带 packId / stickerId / sourceType / stickerType / randomType /
    chainCount（那是「表情连发」的扩展字段，这里只留包号，别的用不上）。
    """

    name: str = ""
    face_id: str = ""
    face_type: int = 0
    #: 少数 face 属于某个表情包（66/800），没有就是 0。
    pack_id: int = 0
    #: 内置表情所属素材集（如 "qq-faces" / "wechat-faces"）；空串按源默认集合解释。
    collection: str = ""


@dataclass(frozen=True, slots=True)
class MarketFace:
    """一个 QQ 表情商城表情（market_face 元素）。

    实测 187 条的字段：name / tabName / key / emojiId / emojiPackageId /
    url / fallbackUrl。**名字与包号都在元素里**，所以「最常用商城表情」与
    「表情来自哪些包」都不用去猜 —— 早期版本只计数，这两件信息就丢了。
    """

    name: str = ""
    emoji_id: str = ""
    package_id: int = 0
    url: str = ""


@dataclass(frozen=True, slots=True)
class ReplyRef:
    """回复元素的引用目标。"""

    message_id: str = ""
    sender_uin: Optional[str] = None
    sender_name: str = ""
    preview: str = ""
    sender_uid: str = ""


@dataclass(frozen=True, slots=True)
class NormalizedMessage:
    """一条被归一化后的消息。

    text 是**只由 text 元素拼出来的**正文：content.text 里含
    "[图片:xxx]" / "@名字" 之类的占位符，实测比 text 元素多出 1,042,665 字符，
    因此不能拿 content.text 再正则剥占位符。
    """

    index: int
    message_id: str
    seq: str
    timestamp_ms: int
    hour: int
    kind: MessageKind
    text: str
    sender: SenderRef
    mentions: Tuple[Mention, ...] = ()
    reply_to: Optional[ReplyRef] = None
    resources: Tuple[Resource, ...] = ()
    has_link: bool = False
    is_system: bool = False
    is_recalled: bool = False
    system_subtype: Optional[int] = None
    image_count: int = 0
    sticker_count: int = 0
    #: QQ 自带表情个数（face 元素）。
    face_count: int = 0
    #: QQ 表情商城表情个数（market_face 元素）。与 face 分开：两者是不同的
    #: 表情来源，混成一个数就再也拆不开。
    market_face_count: int = 0
    forward_count: int = 0
    forward_message_count: int = 0
    #: 合并转发中未提供内含消息数量的份数；不能把未知内含量当成零。
    forward_unknown_count: int = 0
    #: 仅来自系统结构化入群证据的目标身份，绝不由首次发言推断。
    joined_members: Tuple[SenderRef, ...] = ()
    card_title: str = ""
    #: 卡片链接（json 卡片才有），用于「链接域名」「卡片来源」两类分析项。
    card_url: str = ""
    has_video: bool = False
    has_audio: bool = False
    has_file: bool = False
    has_wallet: bool = False
    #: 互动动作（拍/戳/踢那一类）。非互动消息为 None。
    interact: Optional[Interact] = None
    #: QQ 自带表情逐个（name / id / faceType）。face_count 是条数，这里是明细 ——
    #: 「最常用小黄脸」「自带表情情绪分类」要的是名字，不是个数。
    faces: Tuple[Face, ...] = ()
    #: 商城表情逐个（name / emojiId / emojiPackageId）。同理：计数拆不出包。
    market_faces: Tuple[MarketFace, ...] = ()
    #: Structured provider evidence kept separately from original message bytes.
    source_details: Dict[str, Any] = field(default_factory=dict)

    @property
    def char_count(self) -> int:
        return len(self.text)

    @property
    def sender_key_hint(self) -> str:
        """未归并前的临时键，仅用于给 build_identity_index 参考。"""

        if self.sender.uin and self.sender.uin not in ("", "0"):
            return self.sender.uin
        if self.sender.uid:
            return "uid:" + self.sender.uid
        return "unknown"


def hour_from_ms(timestamp_ms: int) -> int:
    """毫秒时间戳 → 东八区小时（0-23），整数运算，不构造 datetime。"""

    return ((timestamp_ms // _MS_PER_HOUR) + 8) % 24


@dataclass(frozen=True, slots=True)
class ChatInfo:
    """Conversation metadata."""

    name: str = ""
    group_id: str = ""
    member_count: int = 0
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ExportMeta:
    """Capture metadata."""

    exported_at: str = ""
    exporter: str = ""
    raw: Dict[str, Any] = field(default_factory=dict)
