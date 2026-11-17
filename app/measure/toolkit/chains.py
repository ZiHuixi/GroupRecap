"""Text normalization and optional repeat collapse for preprocessing.

Report repeat events are discovered only by toolkit.repeat.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple
import re
from collections import deque
from array import array
from contextlib import ExitStack
from ..artifacts import CURRENT_BUILD, spooled, close_after_build

_WS = re.compile(r"\s+")

def normalize_chain_text(text: str) -> str:
    return _WS.sub("", text).casefold()


@dataclass(frozen=True, slots=True)
class CollapseOptions:
    """「剔除复读内容」的判据（用户第 15 条）。

    这里是预处理去重，与统计复读事件的口径分开配置。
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


@spooled
def collapse_repeats(
    messages: Sequence,
    *,
    key_of=None,
    options: Optional[CollapseOptions] = None,
    collector=None,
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
    recent = deque()
    if CURRENT_BUILD.get():
        from .meme_storage import working_database
        stack = close_after_build(ExitStack())
        db = stack.enter_context(working_database())
        db.execute('CREATE TABLE dropped(position INTEGER PRIMARY KEY)')
    else:
        db = None
    chain_count = 0

    def close(state: List) -> None:
        nonlocal chain_count
        positions = state[2]
        if len(positions) >= opt.min_count:
            chain_count += 1
            if db is None:
                dropped_positions.extend(positions[1:])
            else:
                from itertools import islice
                db.executemany('INSERT OR IGNORE INTO dropped VALUES(?)', ((pos,) for pos in islice(positions, 1, None)))

    for pos, msg in enumerate(messages):
        while recent and recent[0][0] < pos - opt.max_skipped - 1:
            old_position, old_norm = recent.popleft()
            previous = active.get(old_norm)
            if previous is not None and previous[0] == old_position:
                close(active.pop(old_norm))
        text = msg.text or ""
        if len(text) < opt.min_chars or len(text) > opt.max_chars:
            continue
        norm = norm_fn(text)
        if not norm:
            continue
        recent.append((pos, norm))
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
        active[norm] = [pos, msg.timestamp_ms, array("q", [pos])]

    for state in active.values():
        close(state)

    if db is None:
        dropped = set(dropped_positions)
        count = len(dropped)
        retained = (msg for pos, msg in enumerate(messages) if pos not in dropped)
    else:
        count = db.execute('SELECT count(*) FROM dropped').fetchone()[0]
        def keep():
            dropped = iter(db.execute('SELECT position FROM dropped ORDER BY position'))
            next_drop = next(dropped, (None,))[0]
            for pos, message in enumerate(messages):
                if pos == next_drop:
                    next_drop = next(dropped, (None,))[0]
                else:
                    yield message
        retained = keep()
    return (collector(retained) if collector else list(retained)), count, chain_count
