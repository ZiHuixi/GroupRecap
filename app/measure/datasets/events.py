"""Report-scoped system observations and monthly message types."""

from collections import Counter, defaultdict
from functools import lru_cache
from dataclasses import dataclass
from ...corpus.projections import event_facts, fact_rows
from .frozen import freeze
from ..context import date_label, local_day

SYSTEM_SUBTYPES = {
    1: "撤回",
    2: "踢出群",
    3: "退群",
    4: "加群",
    5: "设置管理员",
    6: "取消管理员",
    7: "禁言",
    8: "解除禁言",
    9: "改群名",
    10: "改群头像",
    11: "精华消息",
    12: "拍一拍",
    13: "群文件",
    14: "红包",
    15: "直播",
    16: "群待办",
    17: "戳一戳",
}
KIND_LABELS = (
    ("text", "文字"),
    ("image", "图片"),
    ("sticker", "贴纸"),
    ("face", "表情"),
    ("card", "卡片"),
    ("forward", "转发"),
    ("video", "视频"),
    ("audio", "语音"),
    ("file", "文件"),
    ("system", "系统"),
    ("wallet", "红包"),
    ("empty", "空消息"),
)


@dataclass(frozen=True, slots=True)
class EventDataset:
    monthly: object
    personal_types: object
    systems: object
    personal_systems: object
    recalls: object
    event_count: int
    joins: object
    join_unknown: int
    newcomer_activity: object

    @classmethod
    def build(cls, messages, events, identity):
        systems, own, recalls = Counter(), defaultdict(Counter), Counter()
        joins, join_unknown = {}, 0
        seen_join_events = set()
        for m in event_facts(events, ('sender', 'is_system', 'message_id', 'timestamp_ms',
                                   'seq', 'system_subtype', 'joined_members', 'is_recalled')):
            pid = identity.key_of(m.sender)
            if m.is_system:
                event_key = m.message_id or (m.timestamp_ms, m.seq)
                if event_key not in seen_join_events:
                    seen_join_events.add(event_key)
                    if m.system_subtype == 4 and not m.joined_members:
                        join_unknown += 1
                    for target in m.joined_members:
                        joined = identity.key_of(target)
                        if joined in identity.senders:
                            row = joins.setdefault(joined, {"ts": m.timestamp_ms, "events": 0})
                            row["ts"] = min(row["ts"], m.timestamp_ms)
                            row["events"] += 1
            if m.is_system:
                label = SYSTEM_SUBTYPES.get(m.system_subtype, "其他")
                systems[label] += 1
                if pid:
                    own[pid][label] += 1
            if pid and ((m.is_system and m.system_subtype == 1) or m.is_recalled):
                recalls[pid] += 1
        monthly, personal = defaultdict(Counter), defaultdict(Counter)
        newcomer_counts, newcomer_days = Counter(), defaultdict(set)
        month_of = lru_cache(maxsize=4096)(lambda day: date_label(day)[:7])
        for m in fact_rows(messages, ('kind', 'timestamp_ms', 'sender')):
            kind = m.kind.value if hasattr(m.kind, "value") else str(m.kind)
            day = local_day(m.timestamp_ms)
            monthly[month_of(day)][kind] += 1
            pid = identity.key_of(m.sender)
            if pid:
                personal[pid][kind] += 1
            if joins and (joined := joins.get(pid)) and m.timestamp_ms >= joined['ts']:
                newcomer_counts[pid] += 1
                newcomer_days[pid].add(day)
        activity = {pid: (newcomer_counts[pid], len(newcomer_days[pid])) for pid in joins}
        return cls(
            freeze(monthly),
            freeze(personal),
            freeze(systems),
            freeze(own),
            freeze(recalls),
            len(events),
            freeze(joins),
            join_unknown,
            freeze(activity),
        )
