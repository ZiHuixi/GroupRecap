# -*- coding: utf-8 -*-
"""三层过滤 + bot 识别。

层 1（消息级）：系统消息 / 撤回消息 / bot 发言
层 2（内容级）：卡片 / 合并转发 / 纯图片 / 纯表情包
层 3（身份级）：exclude_uins / only_uins / 最短文本

bot 识别**不能只看重复率**：实测真人复读率也能到 20-30%。这里用多信号：

* 名字信号（硬）：display name / 任一别名命中 机器人 / 管家 / 助手 / 喵娘 / 自动回复 …
* 名字信号（软）：命中 bot 这一个词
* 模板信号：正文命中 B 站推送卡片、固定欢迎语、「第 N 个起床」等模板句

判定规则（宁缺毋滥，但**名字不再单独定罪**）：

  - 硬名字命中 **且** 模板证据达标（>= bot_min_hits 条 或 占比 >= bot_min_ratio）
  - 软名字命中 **且** 模板占比 >= bot_min_ratio
  - 仅模板信号命中 -> 需要 >= bot_min_hits 条且占比 >= bot_min_ratio

昵称可能包含英文子串 bot。分类须同时检查消息内容。
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from typing import Dict, FrozenSet, List, Optional, Sequence, Tuple

from .identity import IdentityIndex, UNKNOWN_KEY, is_system_sender
from .models import MessageKind, NormalizedMessage, Sender

#: 硬名字词：出现即可疑，但**还要模板证据**才定罪。
BOT_NAME_HARD_PATTERN = re.compile(
    r"(?i)(?:机器人|管家|助手|小助手|喵娘|猫娘|自动回复|auto[_-]?reply)"
)
#: 软名字词：最弱的一档，单独命中时只在模板占比达标时才算 bot。
#: 不能把 bot 并进硬词表——实测会误杀昵称里带 Bot 的真人（见模块 docstring）。
BOT_NAME_SOFT_PATTERN = re.compile(r"(?i)bot")
#: 固定模板句 / 推送卡片文案。命中任一条即算一次模板命中。
BOT_TEMPLATE_PATTERNS: Tuple[re.Pattern, ...] = (
    re.compile(r"UP主[:：].*点赞[:：]"),
    re.compile(r"点赞[:：]\s*\d+.*投币[:：]"),
    re.compile(r"第\s*\d+\s*个起床"),
    re.compile(r"正在为你找好吃的"),
    re.compile(r"思考中[，,]\s*请再等"),
    re.compile(r"欢迎大佬加入群聊"),
    re.compile(r"BiliBili\s*返回错误代码"),
    re.compile(r"欢迎新人积极水群"),
    re.compile(r"^\s*欢迎加入本群"),
)


@dataclass(frozen=True, slots=True)
class BotCandidate:
    """一个被判为 bot 的身份。"""

    key: str
    display_name: str
    uin: Optional[str]
    message_count: int
    name_hits: int
    template_hits: int
    reasons: Tuple[str, ...]

    @property
    def hit_ratio(self) -> float:
        return self.template_hits / self.message_count if self.message_count else 0.0


@dataclass(frozen=True, slots=True)
class FilterRules:
    """过滤开关。全部有默认值，构造后不可变。"""

    drop_bots: bool = True
    drop_system: bool = True
    drop_recalled: bool = True
    drop_cards: bool = False
    drop_pure_image: bool = False
    drop_forward: bool = False
    drop_sticker: bool = False
    exclude_uins: FrozenSet[str] = frozenset()
    exclude_interaction_uins: FrozenSet[str] = frozenset()
    only_uins: FrozenSet[str] = frozenset()
    #: 丢弃完全没有正文的消息（默认 **关**：纯图/表情包消息要靠 image_count
    #: 等计数进「图片狂魔」「表情帝」榜，丢了这些榜就空了）
    drop_empty_text: bool = False
    #: 文本短于该长度的消息不参与分词（0 = 不过滤）
    min_text_length: int = 0
    #: 仅模板信号时的判 bot 门槛
    bot_min_hits: int = 5
    bot_min_ratio: float = 0.10


@dataclass(slots=True)
class FilterStats:
    """过滤统计。字段名用于生成筛选诊断。"""

    total_input: int = 0
    kept: int = 0
    dropped_system: int = 0
    dropped_recalled: int = 0
    dropped_bot: int = 0
    dropped_card: int = 0
    dropped_forward: int = 0
    dropped_pure_image: int = 0
    dropped_sticker: int = 0
    dropped_excluded: int = 0
    dropped_excluded_interaction: int = 0
    dropped_not_only: int = 0
    dropped_short: int = 0
    dropped_empty: int = 0
    #: 保留但没有任何正文的消息数（不参与分词，但参与图片/表情榜）
    textless_kept: int = 0
    #: 保留且有正文的消息数（分词语料）
    text_messages: int = 0
    bots: List[BotCandidate] = field(default_factory=list)
    dropped_unknown_sender: int = 0

    @property
    def dropped_total(self) -> int:
        return self.total_input - self.kept

    def scope_metadata(self) -> Dict[str, object]:
        """Keep the existing QQ scope format when the WeChat count is unused."""
        metadata = asdict(self)
        if not self.dropped_unknown_sender:
            del metadata["dropped_unknown_sender"]
        if not self.dropped_excluded_interaction:
            del metadata["dropped_excluded_interaction"]
        return metadata

    def as_dict(self) -> Dict[str, object]:
        unknown = getattr(self, "dropped_unknown_sender", 0)
        return {
            "totalInput": self.total_input,
            "kept": self.kept,
            "textMessages": self.text_messages,
            "textlessKept": self.textless_kept,
            "droppedTotal": self.dropped_total,
            "dropped": {
                "system": self.dropped_system,
                "recalled": self.dropped_recalled,
                "bot": self.dropped_bot,
                "card": self.dropped_card,
                "forward": self.dropped_forward,
                "pureImage": self.dropped_pure_image,
                "sticker": self.dropped_sticker,
                "excluded": self.dropped_excluded,
                **({"excludedInteraction": self.dropped_excluded_interaction} if self.dropped_excluded_interaction else {}),
                "notOnly": self.dropped_not_only,
                "short": self.dropped_short,
                "empty": self.dropped_empty,
                **({"unknownSender": unknown} if unknown else {}),
            },
            "bots": [
                {
                    "key": b.key,
                    "uin": b.uin,
                    "name": b.display_name,
                    "messages": b.message_count,
                    "nameHits": b.name_hits,
                    "templateHits": b.template_hits,
                    "hitRatio": round(b.hit_ratio, 4),
                    "reasons": list(b.reasons),
                }
                for b in self.bots
            ],
        }


def _bot_name_hits(sender: Sender) -> Tuple[str, str]:
    """返回 (硬词命中, 软词命中)——各自是命中的那个词，没命中是空串。

    硬词优先：同一个名字里既有「管家」又有 Bot 时只报硬词，不重复计数。
    """

    haystack = " ".join([sender.display_name] + list(sender.aliases))
    hard = BOT_NAME_HARD_PATTERN.search(haystack)
    if hard:
        return hard.group(0), ""
    soft = BOT_NAME_SOFT_PATTERN.search(haystack)
    if soft:
        return "", soft.group(0)
    return "", ""


def _template_hit(text: str) -> bool:
    if not text:
        return False
    for pattern in BOT_TEMPLATE_PATTERNS:
        if pattern.search(text):
            return True
    return False


def detect_bots(
    messages: Sequence[NormalizedMessage],
    identity: IdentityIndex,
    rules: Optional[FilterRules] = None,
) -> Tuple[BotCandidate, ...]:
    """扫描全部消息，返回判为 bot 的身份列表（按发言数降序）。"""

    rule_set = rules or FilterRules()
    counts: Dict[str, int] = {}
    template_hits: Dict[str, int] = {}
    cached_template_hit = lru_cache(maxsize=32768)(_template_hit)
    weighted_texts = getattr(messages, 'weighted_sender_texts', None)
    if callable(weighted_texts):
        import json
        from .models import SenderRef
        last_sender, key = None, None
        for sender_id, raw_sender, text, weight in weighted_texts():
            if sender_id != last_sender:
                last_sender = sender_id
                key = identity.key_of(SenderRef(**json.loads(raw_sender)))
            if key not in identity.senders:
                continue
            counts[key] = counts.get(key, 0) + weight
            matched = (cached_template_hit(text) if len(text or '') <= 128 else _template_hit(text))
            if matched:
                template_hits[key] = template_hits.get(key, 0) + weight
    else:
        from ..corpus.projections import fact_rows
        for message in fact_rows(messages, ('sender', 'text')):
            key = identity.key_of(message.sender)
            if key not in identity.senders:
                continue
            counts[key] = counts.get(key, 0) + 1
            text = message.text
            if (cached_template_hit(text) if len(text or '') <= 128 else _template_hit(text)):
                template_hits[key] = template_hits.get(key, 0) + 1

    found: List[BotCandidate] = []
    for key, sender in identity.senders.items():
        total = counts.get(key, 0)
        if not total:
            continue
        hits = template_hits.get(key, 0)
        hard_word, soft_word = _bot_name_hits(sender)
        ratio = hits / total
        enough_hits = hits >= rule_set.bot_min_hits
        enough_ratio = ratio >= rule_set.bot_min_ratio
        reasons: List[str] = []
        if hard_word and (enough_hits or enough_ratio):
            # 硬词是强证据，模板侧**或**的关系就够（管家类 bot 往往只发几条）
            reasons.append("name-hard:" + hard_word)
        elif soft_word and enough_ratio:
            # 软词只认比例，不认绝对条数：昵称里带 Bot 的真人发得多，
            # 用 5 条绝对门槛反而会让「发得多的真人」更容易被误判。
            reasons.append("name-soft:" + soft_word)
        if enough_hits and enough_ratio:
            reasons.append("template:" + str(hits) + "/" + str(total))
        if not reasons:
            continue
        found.append(
            BotCandidate(
                key=key,
                display_name=sender.display_name,
                uin=sender.uin,
                message_count=total,
                name_hits=total if (hard_word or soft_word) else 0,
                template_hits=hits,
                reasons=tuple(reasons),
            )
        )
    found.sort(key=lambda b: (-b.message_count, b.key))
    return tuple(found)


def _resolve_member_keys(raw_ids: FrozenSet[str], identity: IdentityIndex) -> FrozenSet[str]:
    resolved = set()
    for value in raw_ids:
        text = (value or "").strip()
        if not text:
            continue
        resolved.add(text)
        mapped = identity.key_of_uin(text)
        if mapped:
            resolved.add(mapped)
    return frozenset(resolved)


def _interacts_with_excluded(
    message: NormalizedMessage,
    identity: IdentityIndex,
    interaction_keys: FrozenSet[str],
    raw_interaction_ids: FrozenSet[str],
    excluded_message_ids: FrozenSet[str],
) -> bool:
    for mention in message.mentions:
        if mention.at_type == 1:
            continue
        target_key = identity.key_of_mention(mention)
        if target_key and target_key in interaction_keys:
            return True
        if (mention.uin or "") in raw_interaction_ids:
            return True
        if mention.uid and identity.uid_to_key.get(mention.uid) in interaction_keys:
            return True
    reply = message.reply_to
    if reply is not None:
        target_key = identity.key_of_reply(reply)
        if target_key and target_key in interaction_keys:
            return True
        if (reply.sender_uin or "") in raw_interaction_ids:
            return True
        if reply.sender_uid and identity.uid_to_key.get(reply.sender_uid) in interaction_keys:
            return True
        if reply.message_id and reply.message_id in excluded_message_ids:
            return True
    return False


def _drop_reason(
    message: NormalizedMessage,
    sender_key: str,
    rules: FilterRules,
    bot_keys: FrozenSet[str],
    separate_unknown_senders: bool = False,
    *,
    identity: Optional[IdentityIndex] = None,
    exclude_keys: FrozenSet[str] = frozenset(),
    interaction_keys: FrozenSet[str] = frozenset(),
    excluded_message_ids: FrozenSet[str] = frozenset(),
) -> Optional[str]:
    """返回丢弃原因；None 表示保留。顺序即优先级（统计只记第一个原因）。"""

    # ---- 层 1：消息级 ----
    if sender_key == UNKNOWN_KEY:
        # A message without both uin and uid cannot belong to a report member.
        # Keep it out of all person-scoped facts, including empty messages.
        if separate_unknown_senders and not (message.is_system or message.kind is MessageKind.SYSTEM
                                             or is_system_sender(message.sender)):
            return "unknownSender"
        return "system"
    if ((sender_key == UNKNOWN_KEY or sender_key.startswith("uid:")) and is_system_sender(message.sender)) or (
        (rules.drop_system or sender_key == UNKNOWN_KEY) and (message.is_system or message.kind is MessageKind.SYSTEM)
    ):
        return "system"
    if rules.drop_recalled and message.is_recalled:
        return "recalled"
    if rules.drop_bots and sender_key in bot_keys:
        return "bot"

    # ---- 层 2：内容级 ----
    if rules.drop_forward and message.kind is MessageKind.FORWARD:
        return "forward"
    if rules.drop_cards and message.kind is MessageKind.CARD:
        return "card"
    if rules.drop_sticker and message.sticker_count and not message.text:
        return "sticker"
    if rules.drop_pure_image and message.kind is MessageKind.IMAGE:
        return "pureImage"

    # ---- 层 3：身份级 ----
    if (rules.exclude_uins or rules.exclude_interaction_uins) and (
        sender_key in exclude_keys
        or sender_key in interaction_keys
        or sender_key in rules.exclude_uins
        or sender_key in rules.exclude_interaction_uins
        or (message.sender.uin or "") in rules.exclude_uins
        or (message.sender.uin or "") in rules.exclude_interaction_uins
    ):
        return "excluded"
    if (
        rules.exclude_interaction_uins
        and identity is not None
        and _interacts_with_excluded(
            message,
            identity,
            interaction_keys,
            rules.exclude_interaction_uins,
            excluded_message_ids,
        )
    ):
        return "excludedInteraction"
    if rules.only_uins and sender_key not in rules.only_uins and (message.sender.uin or "") not in rules.only_uins:
        return "notOnly"

    if rules.drop_empty_text and not message.text:
        return "empty"
    if rules.min_text_length and message.text and len(message.text) < rules.min_text_length:
        return "short"
    return None


_ATTR_BY_REASON = {
    "system": "dropped_system",
    "unknownSender": "dropped_unknown_sender",
    "recalled": "dropped_recalled",
    "bot": "dropped_bot",
    "forward": "dropped_forward",
    "card": "dropped_card",
    "sticker": "dropped_sticker",
    "pureImage": "dropped_pure_image",
    "excluded": "dropped_excluded",
    "excludedInteraction": "dropped_excluded_interaction",
    "notOnly": "dropped_not_only",
    "short": "dropped_short",
    "empty": "dropped_empty",
}


def apply_filters(
    messages: Sequence[NormalizedMessage],
    identity: IdentityIndex,
    rules: Optional[FilterRules] = None,
    *,
    sender_keys: Optional[Sequence[str]] = None,
    collector=None,
) -> Tuple[List[NormalizedMessage], FilterStats]:
    """三层过滤。返回 (保留的消息, 统计)。

    注意：kept 里的消息仍保留 image_count / sticker_count 等计数，
    所以榜单统计可以只跑在 kept 上，不会因为「纯图消息被丢」而失真
    （默认也不丢纯图，见 FilterRules.drop_pure_image）。
    """

    rule_set = rules or FilterRules()
    #: 检测与「是否丢弃」必须分开：drop_bots=False 时照样要认出机器人，
    #: 否则 cross.botHuman 这类「机器人 vs 真人」的分析项永远没有输入。
    bots = detect_bots(messages, identity, rule_set)
    bot_keys = frozenset(b.key for b in bots) if rule_set.drop_bots else frozenset()
    exclude_keys = _resolve_member_keys(rule_set.exclude_uins, identity)
    interaction_keys = _resolve_member_keys(rule_set.exclude_interaction_uins, identity)
    excluded_message_ids: FrozenSet[str] = frozenset()
    if rule_set.exclude_interaction_uins:
        from ..corpus.projections import fact_rows

        collected_ids = set()
        for row in fact_rows(messages, ("message_id", "sender")):
            if not row.message_id:
                continue
            row_key = identity.key_of(row.sender)
            if row_key in interaction_keys or (row.sender.uin or "") in rule_set.exclude_interaction_uins:
                collected_ids.add(row.message_id)
        excluded_message_ids = frozenset(collected_ids)

    stats = FilterStats(total_input=len(messages), bots=list(bots))
    keys = iter(sender_keys) if sender_keys is not None else None
    def retained():
        from ..corpus.projections import fact_rows
        # A collector retains immutable corpus ordinals, so unrelated message
        # details need never be decoded. Ordinary callers still receive the
        # original complete message objects.
        fields = ('index', 'sender', 'text', 'kind', 'is_system', 'is_recalled', 'sticker_count')
        if rule_set.exclude_interaction_uins:
            fields += ('mentions', 'reply_to')
        observations = fact_rows(messages, fields) if collector else messages
        for message in observations:
            sender_key = next(keys) if keys is not None else identity.key_of(message.sender)
            reason = _drop_reason(
                message,
                sender_key,
                rule_set,
                bot_keys,
                identity.separate_unknown_senders,
                identity=identity,
                exclude_keys=exclude_keys,
                interaction_keys=interaction_keys,
                excluded_message_ids=excluded_message_ids,
            )
            if reason is None:
                stats.kept += 1
                stats.text_messages += bool(message.text)
                yield message
                continue
            attr = _ATTR_BY_REASON[reason]
            setattr(stats, attr, getattr(stats, attr) + 1)
        stats.textless_kept = stats.kept - stats.text_messages
    kept = collector(retained(),stats) if collector is not None else list(retained())
    stats.textless_kept = stats.kept - stats.text_messages
    return kept, stats
