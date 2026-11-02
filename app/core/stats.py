# -*- coding: utf-8 -*-
"""13 个常规榜单。

所有榜单都是「按发言人聚合 + 排序 + 取前 N」，共享同一份聚合结果，
避免每榜各扫一遍消息。原始实现把 14 个榜散落在 get_fun_rankings 里、
每个榜单独建 dict，真实数据下多扫了十几遍。

原来的 `repeater`（复读机：与上一条文本相同且非同一人）**已经删掉**：
它的口径「只看相邻两条」名不副实，而且它想抓的东西已经被
`app/core/repeat.py` 的「复读者榜」完整覆盖（那边按时间窗 + 跳过数判定，
包含只有两个人的情形）。见 docs/UX-UPGRADE-PLAN.md §1.4。

榜单口径：

| key            | 中性 label（后端） | 口径                                          |
|----------------|--------------------|-----------------------------------------------|
| talkative      | 按消息条数         | 消息条数                                      |
| characters     | 按文本字数         | 文本总字数（不含标点占位符）                  |
| long_winded    | 按平均每条字数     | 平均每条字数，仅统计 >= 10 条者               |
| image_lover    | 按图片张数         | 图片元素数（**不含 sticker**）                |
| forward_king   | 按合并转发条数     | 合并转发消息条数                              |
| replier        | 按回复条数         | 带 reply 元素的消息条数                       |
| replied        | 按被回复次数       | 被他人 reply 引用的次数                       |
| at_sender      | 按发出 @ 次数      | 发出的 @ 次数（按 at 元素计）                 |
| at_received    | 按被 @ 次数        | 被 @ 的次数                                   |
| emoji_king     | 按贴纸个数         | 收藏表情包（sticker）张数，不含 QQ 自带表情    |
| link_sharer    | 按带链接消息数     | 含链接的消息条数                              |
| night_owl      | 按深夜消息数       | 0-5 点消息条数（Asia/Shanghai）               |
| early_bird     | 按清晨消息数       | 6-8 点消息条数（Asia/Shanghai）               |

**title 只放中性 label**：趣味名（「话痨榜」「图片狂魔」）是模板层的事，
存在前端 `web/src/store.ts` 的 `BOARD_ORDER` 里。同一套中文名以前有 4
份副本（本模块的表 + 本模块 docstring + extra/report 的常量 + 前端），
改一个名要动 4 处；现在只有 2 处，而且职责清楚：后端说「这一栏算的是什么」，
前端说「这一栏叫什么好听」。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple

from ..ingest.identity import IdentityIndex
from ..ingest.models import SHANGHAI_OFFSET_SECONDS, NormalizedMessage

#: 深夜档：0..5 点
NIGHT_HOURS = tuple(range(0, 6))
#: 早起档：6..8 点
MORNING_HOURS = tuple(range(6, 9))
#: 长文王的最小样本量（少于此数不参与平均，避免「一条 200 字」夺冠）
LONG_WINDED_MIN_MESSAGES = 10

LEADERBOARD_TITLES: Tuple[Tuple[str, str, str], ...] = (
    ("talkative", "按消息条数", "条"),
    ("characters", "按文本字数", "字"),
    ("long_winded", "按平均每条字数", "字/条"),
    ("image_lover", "按图片张数", "张"),
    ("forward_king", "按合并转发条数", "条"),
    ("replier", "按回复条数", "条"),
    ("replied", "按被回复次数", "次"),
    ("at_sender", "按发出 @ 次数", "次"),
    ("at_received", "按被 @ 次数", "次"),
    ("emoji_king", "按贴纸个数", "个"),
    ("link_sharer", "按带链接消息数", "条"),
    ("night_owl", "按深夜消息数", "条"),
    ("early_bird", "按清晨消息数", "条"),
)


@dataclass(frozen=True, slots=True)
class LeaderboardEntry:
    """榜单一行。"""

    rank: int
    sender_key: str
    uin: Optional[str]
    name: str
    value: float
    display: str
    message_count: int


@dataclass(frozen=True, slots=True)
class Leaderboard:
    """一个榜单。"""

    key: str
    title: str
    unit: str
    entries: Tuple[LeaderboardEntry, ...]

    @property
    def is_empty(self) -> bool:
        return not self.entries

    def top(self, n: int) -> Tuple[LeaderboardEntry, ...]:
        return self.entries[:n]


@dataclass(slots=True)
class _Bucket:
    """单个发言人的聚合桶。"""

    message_count: int = 0
    char_count: int = 0
    text_messages: int = 0
    image_count: int = 0
    sticker_count: int = 0
    forward_count: int = 0
    reply_count: int = 0
    replied_count: int = 0
    at_sent: int = 0
    at_received: int = 0
    face_count: int = 0
    market_face_count: int = 0
    link_count: int = 0
    night_count: int = 0
    morning_count: int = 0


@dataclass(slots=True)
class LeaderboardSet:
    """13 个常规榜 + 小时分布 + 每人聚合桶。"""

    leaderboards: Dict[str, Leaderboard]
    hour_distribution: Tuple[int, ...]
    sender_stats: Dict[str, _Bucket]
    total_messages: int

    def get(self, key: str) -> Leaderboard:
        return self.leaderboards[key]

    def as_list(self) -> List[Leaderboard]:
        return [self.leaderboards[key] for key, _, _ in LEADERBOARD_TITLES]

    @property
    def empty_boards(self) -> List[str]:
        return [lb.key for lb in self.as_list() if lb.is_empty]


def hour_distribution(messages: Iterable[NormalizedMessage]) -> Tuple[int, ...]:
    """24 项小时分布（已按 +8 时区换算，见 models.hour_from_ms）。"""

    buckets = [0] * 24
    for msg in messages:
        buckets[msg.hour] += 1
    return tuple(buckets)


def calendar_distribution(messages: Iterable[NormalizedMessage]) -> Tuple[List[int], List[int]]:
    """月分布（12 项）与星期分布（7 项，0=周一）。

    只为了两个小柱状图存在，所以跟 hour_distribution 一样用整数运算解出
    年月日，不构造 datetime —— 6.6 万条消息构造 6.6 万个 datetime 要多花
    0.4 秒，而这里只需要整除取模。

    时间戳是 UTC 毫秒，先加 8 **小时**再整除成日序号，才与「本地时间」的
    月/星期一致（跨年那 61 条 UTC 口径会落到前一年，正是这个偏移造成的）。

    注意别写成 `ts // 86400000 + 8`：那加的是 8 天，不是 8 小时。加 8 天会让
    月初/月末各 8 天的消息跨月，实测把 10 月的 1,308 条错算成 11 月。
    """

    months = [0] * 12
    weekdays = [0] * 7
    local_offset_ms = SHANGHAI_OFFSET_SECONDS * 1000
    for msg in messages:
        day = (msg.timestamp_ms + local_offset_ms) // 86_400_000  # 东八区日序号（相对 1970-01-01）
        # 1970-01-01 是周四，故 (day + 3) % 7 == 0 表示周一
        weekdays[(day + 3) % 7] += 1
        months[_month_of_day(day) - 1] += 1
    return months, weekdays


def _month_of_day(day: int) -> int:
    """日序号 -> 月（1..12）。civil_from_days 的简化版，只取月。"""

    z = day + 719_468
    era = (z if z >= 0 else z - 146_096) // 146_097
    doe = z - era * 146_097
    yoe = (doe - doe // 1460 + doe // 36_524 - doe // 146_096) // 365
    y = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    return mp + 3 if mp < 10 else mp - 9


def _replied_targets(
    messages: Sequence[NormalizedMessage],
    identity: IdentityIndex,
) -> Counter:
    """统计「被回复」次数。

    优先用 reply.sender_uin 直接定位；缺失时回退到 message_id -> sender
    的映射（实测本数据集里回退命中 0 条——被引用的源消息不在导出范围内，
    但仍保留该路径，因为部分导出会包含更早的历史消息）。
    """

    by_message_id: Dict[str, str] = {}
    for msg in messages:
        key = identity.key_of(msg.sender)
        if key and msg.message_id:
            by_message_id.setdefault(msg.message_id, key)

    counter: Counter = Counter()
    for msg in messages:
        reply = msg.reply_to
        if reply is None:
            continue
        target: Optional[str] = None
        if reply.sender_uin:
            target = identity.key_of_uin(reply.sender_uin)
        if target is None and reply.message_id:
            target = by_message_id.get(reply.message_id)
        if target:
            counter[target] += 1
    return counter


def _at_targets(
    messages: Sequence[NormalizedMessage],
    identity: IdentityIndex,
) -> Counter:
    """统计「被 @」次数。"""

    counter: Counter = Counter()
    for msg in messages:
        for mention in msg.mentions:
            key = identity.key_of_mention(mention)
            if key:
                counter[key] += 1
    return counter


def compute_leaderboards(
    messages: Sequence[NormalizedMessage],
    identity: IdentityIndex,
    *,
    top_n: int = 10,
    min_messages_for_average: int = LONG_WINDED_MIN_MESSAGES,
    exclude_keys: FrozenSet[str] = frozenset(),
) -> LeaderboardSet:
    """一次扫描算出全部 13 个常规榜。

    exclude_keys 用来把机器人挡在**所有**榜外面。注意不能只靠「bot 的消息
    被过滤掉了」——被回复最多 / 被艾特最多 两个榜统计的是**别人**的消息里
    指向 bot 的引用，bot 自己的消息被删了也照样上榜（实测 TestBotReader 在
    这两个榜都是第一）。所以必须在出榜时显式排除。
    """

    buckets: Dict[str, _Bucket] = defaultdict(_Bucket)
    hours = [0] * 24

    key_of = identity.key_of
    for msg in messages:
        key = key_of(msg.sender)
        if not key:
            continue
        bucket = buckets[key]
        bucket.message_count += 1
        hours[msg.hour] += 1

        text = msg.text or ""
        if text:
            bucket.char_count += len(text)
            bucket.text_messages += 1

        bucket.image_count += msg.image_count
        bucket.sticker_count += msg.sticker_count
        bucket.face_count += msg.face_count
        bucket.market_face_count += msg.market_face_count
        bucket.forward_count += msg.forward_count
        if msg.reply_to is not None:
            bucket.reply_count += 1
        bucket.at_sent += len(msg.mentions)
        if msg.has_link:
            bucket.link_count += 1
        if msg.hour in NIGHT_HOURS:
            bucket.night_count += 1
        elif msg.hour in MORNING_HOURS:
            bucket.morning_count += 1

    replied = _replied_targets(messages, identity)
    at_received = _at_targets(messages, identity)
    for key, count in replied.items():
        buckets[key].replied_count = count
    for key, count in at_received.items():
        buckets[key].at_received = count

    boards: Dict[str, Leaderboard] = {}
    for board_key, title, unit in LEADERBOARD_TITLES:
        entries = _build_entries(
            board_key, title, unit, buckets, identity, top_n, min_messages_for_average, exclude_keys
        )
        boards[board_key] = Leaderboard(key=board_key, title=title, unit=unit, entries=entries)

    return LeaderboardSet(
        leaderboards=boards,
        hour_distribution=tuple(hours),
        sender_stats=dict(buckets),
        total_messages=len(messages),
    )


def _metric(board_key: str, bucket: _Bucket) -> float:
    if board_key == "talkative":
        return float(bucket.message_count)
    if board_key == "characters":
        return float(bucket.char_count)
    if board_key == "long_winded":
        if bucket.message_count < LONG_WINDED_MIN_MESSAGES:
            return 0.0
        return bucket.char_count / bucket.message_count
    if board_key == "image_lover":
        return float(bucket.image_count)
    if board_key == "forward_king":
        return float(bucket.forward_count)
    if board_key == "replier":
        return float(bucket.reply_count)
    if board_key == "replied":
        return float(bucket.replied_count)
    if board_key == "at_sender":
        return float(bucket.at_sent)
    if board_key == "at_received":
        return float(bucket.at_received)
    if board_key == "emoji_king":
        # 口径：只数贴纸（收藏表情包）。QQ 自带表情与商城表情属于 E 组
        # 的独立分析项（H-4），不再混进「表情之王」。
        return float(bucket.sticker_count)
    if board_key == "link_sharer":
        return float(bucket.link_count)
    if board_key == "night_owl":
        return float(bucket.night_count)
    if board_key == "early_bird":
        return float(bucket.morning_count)
    raise KeyError(board_key)


def _format(value: float, unit: str) -> str:
    if unit == "字/条":
        return "%.1f 字/条" % value
    return "%d %s" % (int(value), unit)


def _build_entries(
    board_key: str,
    title: str,
    unit: str,
    buckets: Dict[str, _Bucket],
    identity: IdentityIndex,
    top_n: int,
    min_messages_for_average: int,
    exclude_keys: FrozenSet[str] = frozenset(),
) -> Tuple[LeaderboardEntry, ...]:
    scored: List[Tuple[float, str]] = []
    for key, bucket in buckets.items():
        if key in exclude_keys:
            continue
        if board_key == "long_winded" and bucket.message_count < min_messages_for_average:
            continue
        value = _metric(board_key, bucket)
        if value <= 0:
            continue
        scored.append((value, key))

    # 同分时按 uin 升序，保证结果稳定可复现（不依赖 dict 插入顺序）。
    scored.sort(key=lambda item: (-item[0], identity.sort_key(item[1])))

    entries: List[LeaderboardEntry] = []
    for rank, (value, key) in enumerate(scored[:top_n], start=1):
        sender = identity.senders.get(key)
        name = sender.display_name if sender else key
        uin = sender.uin if sender else None
        entries.append(
            LeaderboardEntry(
                rank=rank,
                sender_key=key,
                uin=uin,
                name=name,
                value=value,
                display=_format(value, unit),
                message_count=buckets[key].message_count,
            )
        )
    return tuple(entries)
