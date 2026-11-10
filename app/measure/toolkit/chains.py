# -*- coding: utf-8 -*-
"""接龙检测：一群人短时间内在刷同一句话。

产品动机（用户第 16 条）：接龙是群聊里最有画面感的行为之一，值得单独成榜——
「什么时间、哪句话、被连续复读了多少次、谁起的头、谁跟着刷」。

判据（三条同时满足才算一条链）：
  1. **时间**：相邻两条同文本消息的间隔 <= window_seconds（默认 7200 秒）
  2. **间隔**：两条之间夹的别的消息 <= max_skipped（默认 3 条）
  3. **规模**：链长 >= min_count（默认 5 条）且去重参与人数 >= min_participants（默认 5 人）

判据 1 用的是**相邻两条的间隔**而不是「首末跨度」：实测有一条「什么游戏」
拉了 7702 秒（2 小时 8 分），但每次复读的间隔都在几分钟内——那是同一个下午
群里反复玩同一个梗，不是一条持续两小时的链。用首末跨度卡会把这类真接龙全部漏掉。

判据 2 是「接龙」区别于「口头禅」的关键：口头禅是零散分布在几个月里的，
接龙是**连续刷屏**。没有这一条，「喵」「草」这类高频短句会被误判成上千条链。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

# 接龙的归一化：去掉所有空白 + 统一大小写。
# 不剥标点、不剥语气词——「谢谢老板！」和「谢谢老板」在接龙场景下就是同一句，
# 但「好耶」和「好耶~」如果连标点都归一，会把不同语气的刷屏混成一条。
import re

_WS = re.compile(r"\s+")


def normalize_chain_text(text: str) -> str:
    return _WS.sub("", text).casefold()


@dataclass(frozen=True, slots=True)
class ChainOptions:
    window_seconds: float = 7200.0
    max_skipped: int = 3
    min_count: int = 5
    min_participants: int = 5
    #: 太短的消息不参与（「1」「6」刷屏没有展示价值，而且极容易假阳性）
    min_chars: int = 2
    max_chars: int = 60
    top_n: int = 10


@dataclass(slots=True)
class Chain:
    text: str
    count: int
    participants: List[str]
    duration_seconds: float
    start_ts: int
    initiator: str
    initiator_uin: str
    initiator_key: str
    first_index: int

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
class ChainResult:
    chains: List[Chain] = field(default_factory=list)
    stats: Dict[str, int] = field(default_factory=dict)

    def top(self, n: int = 10) -> List[Chain]:
        return self.chains[:n]


@dataclass(slots=True)
class _Active:
    norm: str
    text: str
    first_ts: int
    last_ts: int
    last_pos: int
    first_index: int
    initiator: str
    initiator_uin: str
    initiator_key: str
    participants: List[str]
    seen: Dict[str, int]
    count: int

    def add(self, pos: int, ts: int, uin: str, name: str, key: str) -> None:
        self.last_ts = ts
        self.last_pos = pos
        self.count += 1
        if uin and uin not in self.seen:
            self.seen[uin] = 1
            self.participants.append(name or uin)
        elif not uin and key not in self.seen:
            self.seen[key] = 1
            self.participants.append(name or key)


def detect_chains(
    messages: Sequence,
    *,
    options: Optional[ChainOptions] = None,
    name_of=None,
    key_of=None,
    retain_all: bool = False,
) -> ChainResult:
    """扫描按时间排好序的消息序列，产出接龙链。

    messages 的每一项需要 .text / .timestamp_ms / .sender.uin / .sender.name。
    name_of / key_of 可选，用于把 sender 映射成展示名与稳定 key。
    """

    opt = options or ChainOptions()
    chain_text = normalize_chain_text
    min_chars = opt.min_chars
    max_chars = opt.max_chars
    window_ms = opt.window_seconds * 1000.0
    active: Dict[str, _Active] = {}
    finished: List[Chain] = []
    qualified = 0

    def finalize(state: _Active) -> None:
        nonlocal qualified
        if state.count < opt.min_count:
            return
        if len(state.participants) < opt.min_participants:
            return
        qualified += 1
        finished.append(
            Chain(
                text=state.text,
                count=state.count,
                participants=list(state.participants),
                duration_seconds=max(0.0, (state.last_ts - state.first_ts) / 1000.0),
                start_ts=state.first_ts,
                initiator=state.initiator,
                initiator_uin=state.initiator_uin,
                initiator_key=state.initiator_key,
                first_index=state.first_index,
            )
        )

    for pos, msg in enumerate(messages):
        text = msg.text or ""
        if len(text) < min_chars or len(text) > max_chars:
            continue
        norm = chain_text(text)
        if not norm:
            continue
        sender = msg.sender
        uin = str(getattr(sender, "uin", "") or "")
        key = (key_of(sender) if key_of else uin) or uin
        #: name_of 收的是**归并主键**而不是 SenderRef：早先这里传的是 sender
        #: 对象，IdentityIndex.name_of 查不到就回落成对象本身，participants
        #: 里塞进 SenderRef 导致 as_dict() 不可 JSON 序列化。先算 key 再取名。
        name = (name_of(key) if name_of else getattr(sender, "name", "")) or ""

        state = active.get(norm)
        if state is not None:
            gap_ok = (msg.timestamp_ms - state.last_ts) <= window_ms
            skipped_ok = (pos - state.last_pos - 1) <= opt.max_skipped
            if gap_ok and skipped_ok:
                state.add(pos, msg.timestamp_ms, uin, name, key)
                continue
            active.pop(norm, None)
            finalize(state)

        active[norm] = _Active(
            norm=norm,
            text=text,
            first_ts=msg.timestamp_ms,
            last_ts=msg.timestamp_ms,
            last_pos=pos,
            first_index=pos,
            initiator=name,
            initiator_uin=uin,
            initiator_key=key,
            participants=[name or uin or key],
            seen={uin or key: 1},
            count=1,
        )

    for state in active.values():
        finalize(state)

    finished.sort(key=lambda c: (-c.count, -c.duration_seconds, c.first_index))
    stats = {
        "messages": len(messages),
        "chains": len(finished),
        "qualifiedBeforeRanking": qualified,
    }
    return ChainResult(chains=finished if retain_all else finished[: opt.top_n], stats=stats)


def all_chains(messages: Sequence, *, options: Optional[ChainOptions] = None, name_of=None, key_of=None) -> ChainResult:
    """同上但返回全部合格链（给「导出全部接龙」之类的功能用）。"""

    opt = options or ChainOptions(top_n=10**9)
    return detect_chains(messages, options=opt, name_of=name_of, key_of=key_of)


def format_table(chains: Sequence[Chain], limit: int = 10) -> str:
    lines = [f"{'#':>3} {'次':>3} {'人':>3} {'时长s':>7}  文本"]
    for i, c in enumerate(chains[:limit], 1):
        lines.append(f"{i:3d} {c.count:3d} {c.sender_count:3d} {c.duration_seconds:7.1f}  {c.text[:40]}")
    return "\n".join(lines)


# ------------------------------------------------------------------ 剔除复读


@dataclass(frozen=True, slots=True)
class CollapseOptions:
    """「剔除复读内容」的判据（用户第 15 条）。

    与上面的接龙榜不同：接龙榜是**展示**（要求 5 人以上、量少而精）；
    这里是**去重**（3 条就算一轮复读，尽量把刷屏压掉）。两者阈值故意不同。
    """

    #: 相邻两条同文本消息的最大间隔（秒）。实测 600 秒即 99% 的接龙都能串起来，
    #: 放到 3600 秒会开始把「同一个人隔一小时又说了一遍」误判成接龙。
    window_seconds: float = 600.0
    #: 两条之间允许夹的别的消息条数
    max_skipped: int = 2
    #: 链长达到多少才算「复读」并折叠
    min_count: int = 3
    #: 太短的消息不折叠（「1」「6」反复发是正常聊天，不是接龙）
    min_chars: int = 2
    #: 太长的消息不折叠（长文重复概率极低，宁可不碰）
    max_chars: int = 200


def collapse_repeats(
    messages: Sequence,
    *,
    key_of=None,
    options: Optional[CollapseOptions] = None,
) -> Tuple[List, int, int]:
    """把接龙式复读折叠成一条，返回 (保留的消息, 折叠掉的条数, 链数)。

    折叠规则：同一句归一化文本、相邻两条间隔 <= window_seconds、中间夹的别的
    消息 <= max_skipped 条，连成一条链；链长 >= min_count 时**只保留第一条**，
    其余全部丢弃。

    接龙折叠作为可选视图开启。

    key_of 只为调用方签名统一保留：折叠是「同一句话」层面的事，与谁说的无关。
    """

    opt = options or CollapseOptions()
    norm_fn = normalize_chain_text
    window_ms = opt.window_seconds * 1000.0
    #: norm -> [last_pos, last_ts, [pos, ...]]
    active: Dict[str, List] = {}
    dropped_positions: List[int] = []
    chain_count = 0

    def close(state: List) -> None:
        nonlocal chain_count
        positions = state[2]
        if len(positions) >= opt.min_count:
            chain_count += 1
            dropped_positions.extend(positions[1:])

    for pos, msg in enumerate(messages):
        text = msg.text or ""
        if len(text) < opt.min_chars or len(text) > opt.max_chars:
            continue
        norm = norm_fn(text)
        if not norm:
            continue
        state = active.get(norm)
        if state is not None:
            gap_ok = (msg.timestamp_ms - state[1]) <= window_ms
            skipped_ok = (pos - state[0] - 1) <= opt.max_skipped
            if gap_ok and skipped_ok:
                state[0] = pos
                state[1] = msg.timestamp_ms
                state[2].append(pos)
                continue
            active.pop(norm, None)
            close(state)
        active[norm] = [pos, msg.timestamp_ms, [pos]]

    for state in active.values():
        close(state)

    dropped = set(dropped_positions)
    kept = [msg for pos, msg in enumerate(messages) if pos not in dropped]
    return kept, len(dropped), chain_count
