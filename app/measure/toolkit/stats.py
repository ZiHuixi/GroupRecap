# -*- coding: utf-8 -*-
"""每人聚合桶与时间分布。

这里只做「把消息按发言人聚合成计数桶」这件事，供别处读取：

* `SenderStats.sender_stats` —— 报告 senders 表的 `analyzed_messages`；
* `SenderStats.hour_distribution` —— 报告的 `meta.hourDistribution`；
* `SenderStats.total_messages` —— 报告的 `meta.analyzedMessages`；
* `hour_distribution()` / `calendar_distribution()` —— 三个小柱状图。

**旧版这里有 13 个「entries 型」榜单**（话痨榜 / 图片狂魔 / 夜猫子 …），
已随 PLAN-207 整体删除：同一批口径现在由分析项 `msg.*` / `social.*` /
`media.*` / `meme.*` 直接产出，且带自己的排版与文案。保留两份数字只会
让读者看到两个不一样的「第一名」。前端 `web/src/store.ts` 的 `buildBoards()`
早已只读 `report.blocks`，从不读这些旧榜。

趣味名（「话痨榜」这类）从一开始就归前端：后端只给中性 label。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple

from app.ingest.identity import IdentityIndex
from app.ingest.models import SHANGHAI_OFFSET_SECONDS, NormalizedMessage

#: 深夜档：0..5 点
NIGHT_HOURS = tuple(range(0, 6))
#: 早起档：6..8 点
MORNING_HOURS = tuple(range(6, 9))
#: 长文王的最小样本量（少于此数不参与平均，避免「一条 200 字」夺冠）
LONG_WINDED_MIN_MESSAGES = 10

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
class SenderStats:
    """每人聚合桶 + 小时分布 + 参与统计的消息总数。

    旧版的 13 个「entries 型」榜单（谁最话痨、谁最常被 @ …）已随 PLAN-207 删除：
    同样的口径现在由分析项 `msg.*` / `social.*` / `media.*` / `meme.*` 直接产出，
    两边并存只会得出两份互相矛盾的数字。这里只保留**别的代码真会读**的聚合：

    * `sender_stats` —— `render/report.py` 的 senders 表要 `message_count`；
    * `hour_distribution` —— 报告的 `meta.hourDistribution` 柱状图；
    * `total_messages` —— 报告的 `meta.analyzedMessages`。
    """

    hour_distribution: Tuple[int, ...]
    sender_stats: Dict[str, _Bucket]
    total_messages: int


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


def compute_sender_stats(
    messages: Sequence[NormalizedMessage],
    identity: IdentityIndex,
    *,
    exclude_keys: FrozenSet[str] = frozenset(),
) -> SenderStats:
    """一次扫描算出每人聚合桶 + 小时分布。

    exclude_keys 是**真筛**，不是留个签名好看：被排除的人（机器人、被剔除者）
    自己的消息确实不在 kept 里，但别人的「回复他」「@ 他」仍然指向他 —— 只在
    建桶时跳过发送者是不够的，被回复/被 @ 那两张计数表也得把这些人摘掉，
    否则报告里的 analyzed_messages 会把一个机器人算成「被 @ 最多的人」。

    旧版这里有 13 个榜单要一起建，所以有 top_n / min_messages_for_average；
    榜单删掉之后这两个参数没有消费者，已随功能一并移除。
    """

    buckets: Dict[str, _Bucket] = defaultdict(_Bucket)
    hours = [0] * 24

    key_of = identity.key_of
    for msg in messages:
        key = key_of(msg.sender)
        if not key or key in exclude_keys:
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
        if key in exclude_keys:
            continue
        buckets[key].replied_count = count
    for key, count in at_received.items():
        if key in exclude_keys:
            continue
        buckets[key].at_received = count

    return SenderStats(
        hour_distribution=tuple(hours),
        sender_stats=dict(buckets),
        total_messages=len(messages),
    )
