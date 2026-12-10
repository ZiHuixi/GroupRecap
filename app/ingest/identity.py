# -*- coding: utf-8 -*-
"""身份归并：把 13 种 sender key 组合收敛成「一个人」。

归并分三遍：

1. uid -> uin 回填：同一 uid 取出现最多的真实 uin。
2. name -> uin 回填：只处理仍然没有 uin 的消息，且该名字在全量数据里
   只能对应**唯一**一个真实 uin（宁缺毋滥，避免同名误并）。
3. 聚合别名与展示名。

归并主键优先级：真实 uin > uid:<uid> > unknown。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .models import NormalizedMessage, Sender, SenderRef

#: uin 为这些值时视为「没有 uin」。
NULL_UINS = frozenset({"", "0", "None", "none", "null"})
#: 完全没有身份时的占位键。
UNKNOWN_KEY = "unknown"


def _norm(value: Optional[str]) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if text in NULL_UINS:
        return ""
    return text


def _dedupe(values: Iterable[str]) -> Tuple[str, ...]:
    seen: Dict[str, None] = {}
    for value in values:
        text = (value or "").strip()
        if text and text not in seen:
            seen[text] = None
    return tuple(seen)


def public_names(ref: SenderRef) -> Tuple[str, ...]:
    """Return display names with private account remarks excluded."""
    card, nick, name, remark = ((value or "").strip() for value in
                                (ref.group_card, ref.nickname, ref.name, ref.remark))
    return _dedupe((card, nick, name if name != remark or name in (card, nick) else ""))


def is_system_sender(ref: SenderRef) -> bool:
    return (_norm(ref.uin) in {"", "unknown"} and _norm(ref.uid) in {"", "unknown", "u_sys", "system"}
            and any(name in {"系统信息", "系统消息"} for name in public_names(ref)))


def _key_for(uin: str, uid: str) -> str:
    if uin:
        return uin
    if uid:
        return "uid:" + uid
    return UNKNOWN_KEY


@dataclass(frozen=True, slots=True)
class IdentityIndex:
    """一次归并的结果。"""

    senders: Dict[str, Sender]
    #: uid -> 真实 uin（回填用）
    uid_to_uin: Dict[str, str]
    #: name / groupCard / nickname -> 真实 uin（唯一匹配时才有）
    name_to_uin: Dict[str, str]
    #: uid -> 归并后的 sender key
    uid_to_key: Dict[str, str]
    #: uin -> 归并后的 sender key
    uin_to_key: Dict[str, str]
    #: 回填后仍出现 >1 种群名片的身份（真正「改过名片的人」）
    merged_keys: Tuple[str, ...]
    #: 原始 sender.uin 维度上出现 >1 种群名片的个数（含 "0" 伪身份，= 11）
    raw_multi_card_uins: Tuple[str, ...]
    #: 出现过 >1 个昵称的身份
    renamed_nicknames: Tuple[str, ...]
    #: uin 退化为 "0" 的消息数
    null_uin_messages: int
    #: 靠 name 回填成功合并的消息数
    name_backfilled: int
    #: 缺 uin 且缺 uid 的消息数
    no_identity_messages: int
    has_name_history: bool = True
    separate_unknown_senders: bool = False

    def get(self, key: str) -> Optional[Sender]:
        return self.senders.get(key)

    def name_of(self, key: str) -> str:
        sender = self.senders.get(key)
        return sender.display_name if sender else key

    def key_of(self, ref: SenderRef) -> str:
        """单条消息的 sender -> 归并主键。"""

        uid = (ref.uid or "").strip()
        uin = _norm(ref.uin) or self.uid_to_uin.get(uid, "")
        if not uin:
            for candidate in public_names(ref):
                text = (candidate or "").strip()
                if text:
                    resolved = self.name_to_uin.get(text, "")
                    if resolved:
                        uin = resolved
                        break
        return _key_for(uin, uid)

    def participant_key(self, ref: SenderRef) -> Optional[str]:
        # System/event messages often have no identity fields at all. They
        # can still contribute their parsed endpoints, but their sender must
        # never become the report's synthetic `unknown` member.
        if is_system_sender(ref) or not (_norm(ref.uin) or _norm(ref.uid)):
            return None
        key = self.key_of(ref)
        return None if key == UNKNOWN_KEY else key

    def key_of_uin(self, uin: Optional[str]) -> Optional[str]:
        """uin -> 归并主键；未登记返回 None（例如 @ 了一个已退群的人）。"""

        text = _norm(uin)
        if not text:
            return None
        return self.uin_to_key.get(text)

    def key_of_mention(self, mention) -> Optional[str]:
        """@ 元素 -> 归并主键。先按 uin，再按 uid，最后按名字。"""

        key = self.key_of_uin(getattr(mention, "uin", None))
        if key:
            return key
        uid = (getattr(mention, "uid", "") or "").strip()
        if uid:
            resolved = self.uid_to_key.get(uid)
            if resolved:
                return resolved
        name = (getattr(mention, "name", "") or "").strip()
        if name:
            uin = self.name_to_uin.get(name)
            if uin:
                return self.uin_to_key.get(uin)
        return None

    def key_of_reply(self, reply) -> Optional[str]:
        """引用回复目标发送者 -> 归并主键。先按 uin，再按 uid。"""

        if reply is None:
            return None
        key = self.key_of_uin(getattr(reply, "sender_uin", None))
        if key:
            return key
        uid = (getattr(reply, "sender_uid", "") or "").strip()
        if uid:
            return self.uid_to_key.get(uid)
        return None

    def sort_key(self, key: str) -> str:
        """稳定排序键：优先按 uin 的数值序，其次按 key 字面。

        同分榜单必须可复现，不能依赖 dict 插入顺序。
        """

        sender = self.senders.get(key)
        uin = sender.uin if sender and sender.uin else ""
        if uin.isdigit():
            return "0" + uin.zfill(12)
        return "1" + key


def build_identity_index(messages: Sequence[NormalizedMessage], *, references=None,
                         weighted_references=None) -> IdentityIndex:
    """三遍身份归并；加权观察保留首见顺序、次数及最后一次原始位置。"""

    # Structured event endpoints include members who never spoke. They belong
    # to the identity universe, but must not inflate any sender message count.
    def message_refs():
        # Preserve the original ordering: all senders, then event endpoints.
        for message in messages:
            yield message.sender, True
        for message in messages:
            for target in message.joined_members:
                yield target, False

    def refs():
        if weighted_references is not None:
            return weighted_references()
        source = references if references is not None else message_refs
        return ((ref, count_sender, 1, position, position)
                for position, (ref, count_sender) in enumerate(source()))

    # ---- pass 1: uid -> 真实 uin（取出现次数最多的那个） ----
    uid_uin_counter: Dict[str, Counter] = defaultdict(Counter)
    null_uin_messages = 0
    no_identity_messages = 0

    for ref, count_sender, weight, _first, _last in refs():
        uin = _norm(ref.uin)
        uid = (ref.uid or "").strip()
        if ref.uin is not None and not uin:
            null_uin_messages += weight
        if not uin and not uid:
            no_identity_messages += weight
        if uid and uin:
            uid_uin_counter[uid][uin] += weight

    uid_to_uin: Dict[str, str] = {
        uid: counter.most_common(1)[0][0] for uid, counter in uid_uin_counter.items()
    }

    # ---- pass 2: name -> 唯一真实 uin ----
    name_candidates: Dict[str, set] = defaultdict(set)
    for ref, count_sender, _weight, _first, _last in refs():
        uin = _norm(ref.uin) or uid_to_uin.get((ref.uid or "").strip(), "")
        if not uin:
            continue
        for candidate in public_names(ref):
            text = (candidate or "").strip()
            if text:
                name_candidates[text].add(uin)
    name_to_uin: Dict[str, str] = {
        name: next(iter(uins)) for name, uins in name_candidates.items() if len(uins) == 1
    }

    # ---- pass 3: 聚合 ----
    group_cards = defaultdict(dict)
    nicknames = defaultdict(dict)
    remarks = defaultdict(dict)
    names = defaultdict(dict)
    title_counts = defaultdict(Counter)
    title_last = defaultdict(dict)
    card_counter: Dict[str, Counter] = defaultdict(Counter)
    name_counter: Dict[str, Counter] = defaultdict(Counter)
    counts: Counter = Counter()
    uid_of_key: Dict[str, str] = {}
    uin_of_key: Dict[str, str] = {}
    name_backfilled = 0
    raw_card_map: Dict[str, set] = defaultdict(set)

    for ref, count_sender, weight, _first, last in refs():
        raw_uid = (ref.uid or "").strip()
        uin = _norm(ref.uin) or uid_to_uin.get(raw_uid, "")
        if not uin:
            for candidate in public_names(ref):
                text = (candidate or "").strip()
                if text:
                    resolved = name_to_uin.get(text, "")
                    if resolved:
                        uin = resolved
                        name_backfilled += weight
                        break
        key = _key_for(uin, raw_uid)
        counts[key] += int(count_sender) * weight
        if raw_uid and key not in uid_of_key:
            uid_of_key[key] = raw_uid
        if uin:
            uin_of_key[key] = uin
        if ref.group_card:
            group_cards[key][ref.group_card.strip()] = None
            card_counter[key][ref.group_card.strip()] += weight
        if ref.title:
            title_counts[key][ref.title.strip()] += weight
            title_last[key][ref.title.strip()] = max(last, title_last[key].get(ref.title.strip(), -1))
        if ref.nickname:
            nicknames[key][ref.nickname.strip()] = None
        if ref.remark:
            remarks[key][ref.remark.strip()] = None
        if ref.name and ref.name.strip() in public_names(ref):
            names[key][ref.name.strip()] = None
            name_counter[key][ref.name.strip()] += weight
        if ref.group_card:
            raw_card_map[_norm(ref.uin) or "0"].add(ref.group_card.strip())

    senders: Dict[str, Sender] = {}
    for key, count in counts.items():
        cards = _dedupe(group_cards[key])
        nicks = _dedupe(nicknames[key])
        rems = _dedupe(remarks[key])
        other_names = _dedupe(names[key])
        aliases = _dedupe(list(cards) + list(nicks) + list(other_names))
        display = _pick_display_name(
            cards, card_counter[key], _dedupe(names[key]), name_counter[key], nicks, rems, key
        )
        senders[key] = Sender(
            key=key,
            uin=uin_of_key.get(key),
            uid=uid_of_key.get(key),
            display_name=display,
            aliases=aliases,
            group_cards=cards,
            nicknames=nicks,
            remarks=rems,
            message_count=count,
            is_bot=False,
            title=max(title_counts[key],key=lambda title:(title_counts[key][title],title_last[key][title]),default=''),
        )

    merged = tuple(sorted(k for k, s in senders.items() if len(s.group_cards) > 1))
    renamed = tuple(sorted(k for k, s in senders.items() if len(s.nicknames) > 1))
    raw_multi = tuple(sorted(k for k, v in raw_card_map.items() if len(v) > 1))

    uin_to_key = {s.uin: k for k, s in senders.items() if s.uin}
    return IdentityIndex(
        senders=senders,
        uid_to_uin=uid_to_uin,
        name_to_uin=name_to_uin,
        uid_to_key={uid: key for key, uid in uid_of_key.items()},
        uin_to_key=uin_to_key,
        merged_keys=merged,
        raw_multi_card_uins=raw_multi,
        renamed_nicknames=renamed,
        null_uin_messages=null_uin_messages,
        name_backfilled=name_backfilled,
        no_identity_messages=no_identity_messages,
    )


def _pick_display_name(
    cards: Sequence[str],
    card_counts: Counter,
    names: Sequence[str],
    name_counts: Counter,
    nicknames: Sequence[str],
    remarks: Sequence[str],
    key: str,
) -> str:
    """展示名选择策略。

    1. 出现次数最多的群名片（同票取最后出现的）—— 年度报告里「他在这个群
       最常用的名字」比「最后一次改名」更有代表性
    2. QQ 昵称
    3. 已排除导出者私人备注的 sender.name
    4. uin / uid:<uid> / unknown。私人备注不作为公开展示名或别名。
    """

    if cards:
        order = {name: index for index, name in enumerate(cards)}
        return max(cards, key=lambda name: (card_counts[name], order[name]))
    if nicknames:
        return nicknames[-1]
    if names:
        order = {name: index for index, name in enumerate(names)}
        return max(names, key=lambda name: (name_counts[name], order[name]))
    return key


def _pick_title(titles: Sequence[str]) -> str:
    """群头衔取众数。

    实测同一 uin 的头衔恒定（既带又不带 title 的 uin = 0 个），所以这里只是
    为了稳妥：真出现多个取出现次数最多的，同票取最后出现的那个。
    """
    if not titles:
        return ""
    counter = Counter(titles)
    top = max(counter.values())
    for value in reversed(titles):
        if counter[value] == top:
            return value
    return titles[-1]

