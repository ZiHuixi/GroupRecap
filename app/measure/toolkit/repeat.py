# -*- coding: utf-8 -*-
"""复读检测：同一个群里反复刷同一句话。

同文延续只由本模块发现，接龙可按去重参与人数筛选同一批事件。

所以这里一次扫描同时产出三样东西（三榜共用，不重复扫）：

1. **复读事件**：同一句话（去空白 + casefold）连续出现 >= min_event_count 条
2. **复读者**：本人每接着复读一次记 1 —— **包含只有两个人那种**，包括同一个人重复，这是个人榜
3. **首发者**：谁第一个刷，且这条事件够格（>= min_event_count 条）

判据：

  * 同文本：`normalize_chain_text`（去空白 + casefold，保留标点）
  * 时间：相邻两条间隔 <= window_seconds（默认 1800 秒）
  * 间隔：两条之间夹的别的消息 <= max_skipped（默认 3 条）
  * 长度：min_chars <= len <= max_chars（默认 2–200）

事件怎么切分有两种口径，这里用**宽松**那个：一组复读只要相邻两次满足上面
三条就一直算同一个事件，中间夹了**别的**复读也不断开。理由是群聊里很常见
「A 复读 → 别人插一句别的复读 → 继续复读同一句」，严格口径（被打断就收尾）
会把它切成两个事件。

严格和宽松口径通过参数选择。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from app.measure.toolkit.chains import normalize_chain_text
from ..artifacts import CURRENT_BUILD, spooled, row_buffer
from collections import deque


@dataclass(frozen=True, slots=True)
class RepeatOptions:
    """复读三榜的阈值。"""

    #: 相邻两条同文本消息的最大间隔（秒）。30 分钟：再长就不像「接着刷」了
    window_seconds: float = 1800.0
    #: 两条之间允许夹的别的消息条数
    max_skipped: int = 3
    #: 太短的不算（「1」「6」刷屏是正常聊天）
    min_chars: int = 2
    #: 太长的不算（长文重复概率极低，且展示不下）
    max_chars: int = 200
    #: 事件榜的门槛：同一句话至少连着出现几条
    min_event_count: int = 3
    #: 榜单条数
    top_n: int = 10


@dataclass(frozen=True, slots=True)
class RepeatEvent:
    """一条复读事件。"""

    text: str
    count: int
    participants: Tuple[str, ...]
    duration_seconds: float
    start_ts: int
    initiator: str
    initiator_uin: str
    initiator_key: str
    first_index: int
    participant_keys: Tuple[str, ...] = ()

    @property
    def sender_count(self) -> int:
        return len(self.participants)

    def as_dict(self) -> Dict[str, object]:
        return {
            "text": self.text,
            "count": self.count,
            "senders": self.sender_count,
            "duration_s": round(self.duration_seconds, 1),
            "start_ts": self.start_ts,
            "initiator": self.initiator,
            "initiator_uin": self.initiator_uin,
            "initiator_key": self.initiator_key,
            "participants": list(self.participants),
        }


@dataclass(slots=True)
class RepeatResult:
    """三榜的原料。"""

    #: 事件榜（已按 count 降序，截到 top_n）
    events: List[RepeatEvent] = field(default_factory=list)
    #: 复读者：当前跟随发送者 key -> 跟随次数（含两条及同人重复）
    followers: Dict[str, int] = field(default_factory=dict)
    #: 首发者：key -> 发起过几条够格的复读事件
    initiators: Dict[str, int] = field(default_factory=dict)
    stats: Dict[str, int] = field(default_factory=dict)

    def top_events(self, n: int = 10) -> List[RepeatEvent]:
        return self.events[:n]


@dataclass(slots=True)
class _Open:
    """扫描过程中的「正在复读的这句话」。"""

    norm: str
    text: str
    count: int
    first_ts: int
    last_ts: int
    last_pos: int
    first_index: int
    initiator: str
    initiator_uin: str
    initiator_key: str
    participants: List[str]
    seen: Dict[str, int]

    def add(self, key: str, name: str, uin: str, ts: int, pos: int) -> None:
        self.count += 1
        self.last_ts = ts
        self.last_pos = pos
        if key not in self.seen:
            self.seen[key] = 1
            self.participants.append(name or uin or key)


@spooled
def detect_repeats(
    messages: Sequence,
    *,
    options: Optional[RepeatOptions] = None,
    key_of=None,
    name_of=None,
    retain_all: bool = False,
    excluded=None,
) -> RepeatResult:
    """一次扫描产出复读事件 + 复读者 + 首发者。

    messages 的每一项需要 .text / .timestamp_ms / .sender.uin / .sender.name。
    key_of / name_of 与 `chains.detect_chains` 同义：key_of 收 SenderRef 返回
    归并主键，name_of 收**归并主键**返回展示名（不是 SenderRef）。
    """

    opt = options or RepeatOptions()
    norm_fn = normalize_chain_text
    window_ms = opt.window_seconds * 1000.0
    min_chars = opt.min_chars
    max_chars = opt.max_chars

    #: 归一化文本 -> (上一次的时间戳, 上一次的位置, 上一次的 key)
    last: Dict[str, Tuple[int, int, str]] = {}
    open_events: Dict[str, _Open] = {}
    events = row_buffer("repeat-events")
    recent = deque()
    at_least_two = 0
    followers: Dict[str, int] = {}
    initiators: Dict[str, int] = {}
    follows = 0

    def finish(state):
        nonlocal at_least_two
        at_least_two += 1
        if state.count < opt.min_event_count:
            return
        initiators[state.initiator_key] = initiators.get(state.initiator_key, 0) + 1
        events.append(
            RepeatEvent(
                text=state.text,
                count=state.count,
                participants=tuple(state.participants),
                duration_seconds=max(0.0, (state.last_ts - state.first_ts) / 1000.0),
                start_ts=state.first_ts,
                initiator=state.initiator,
                initiator_uin=state.initiator_uin,
                initiator_key=state.initiator_key,
                first_index=state.first_index,
                participant_keys=tuple(state.seen),
            )
        )


    from ...corpus.projections import fact_rows
    for pos, msg in enumerate(fact_rows(messages, ('index', 'text', 'timestamp_ms', 'sender'))):
        while recent and recent[0][0] < pos - opt.max_skipped - 1:
            old_position, old_norm = recent.popleft()
            if last.get(old_norm, (None,None,None))[1] == old_position:
                last.pop(old_norm, None)
                expired = open_events.pop(old_norm, None)
                if expired is not None:
                    finish(expired)
        raw = msg.text or ""
        text = raw.strip()
        if len(text) < min_chars or len(text) > max_chars or (excluded and excluded(text)):
            #: 短消息不参与判定，但它照样占一个位置，会被算进 max_skipped
            continue
        norm = norm_fn(text)
        if not norm:
            continue

        sender = msg.sender
        uin = str(getattr(sender, "uin", "") or "")
        key = (key_of(sender) if key_of else uin) or uin
        name = (name_of(key) if name_of else getattr(sender, "name", "")) or ""
        ts = msg.timestamp_ms

        prev = last.get(norm)
        last[norm] = (ts, pos, key)
        recent.append((pos, norm))
        if prev is None:
            expired = open_events.pop(norm, None)
            if expired is not None:
                finish(expired)
            continue

        gap_ok = (ts - prev[0]) <= window_ms
        skipped_ok = (pos - prev[1] - 1) <= opt.max_skipped
        if not (gap_ok and skipped_ok):
            #: 时间或间隔越界，立即封存这句话上一轮的完整事件。
            expired = open_events.pop(norm, None)
            if expired is not None:
                finish(expired)
            continue

        follows += 1
        followers[key] = followers.get(key, 0) + 1

        state = open_events.get(norm)
        if state is None:
            #: 第一次被跟：即「上一条」是首发。count 先记 1（首发那一条），
            #: 当前这条由下面的 state.add() 加上去 —— 不要在这里写 2，否则
            #: 首条会被重复计数一次（每轮都多 1，事件门槛就形同虚设）。
            state = _Open(
                norm=norm,
                text=text,
                count=1,
                first_ts=prev[0],
                last_ts=ts,
                last_pos=pos,
                first_index=prev[1],
                initiator=(name_of(prev[2]) if name_of else "") or prev[2],
                initiator_uin="",
                initiator_key=prev[2],
                participants=[(name_of(prev[2]) if name_of else "") or prev[2]],
                seen={prev[2]: 1},
            )
            open_events[norm] = state
        state.add(key, name, uin, ts, pos)

    for state in open_events.values():
        finish(state)
    if CURRENT_BUILD.get():
        from .meme_storage import working_database
        store, signature = CURRENT_BUILD.get()
        rows = events.finish(indexed=True)
        with working_database() as db:
            db.execute('CREATE TABLE ordering(position INTEGER PRIMARY KEY,n INTEGER,duration REAL,first_index INTEGER)')
            db.executemany('INSERT INTO ordering VALUES(?,?,?,?)',
                ((index,event.count,event.duration_seconds,event.first_index) for index,event in enumerate(rows)))
            events = store.rows(signature,'repeat-ordered',(rows[index] for index, in
                db.execute('SELECT position FROM ordering ORDER BY n DESC,duration DESC,first_index')))
    else:
        events = list(events.finish())
        events.sort(key=lambda e: (-e.count, -e.duration_seconds, e.first_index))
    stats = {
        "messages": len(messages),
        "events": len(events),
        "eventsAtLeastTwo": at_least_two,
        "follows": follows,
        "followers": len(followers),
        "initiators": len(initiators),
    }
    return RepeatResult(
        events=events if retain_all else events[: opt.top_n],
        followers=followers,
        initiators=initiators,
        stats=stats,
    )
