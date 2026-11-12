# -*- coding: utf-8 -*-
"""Shared message aggregates and per-item calculator context.

Named outputs are written and validated by Emit. This context only supplies
selected messages, shared aggregates and immutable per-item parameter reads.
"""

from __future__ import annotations

import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from ..ingest.models import NormalizedMessage, SHANGHAI_OFFSET_SECONDS
from .runtime import register_item

# ---------------------------------------------------------------- 数值格式


def fmt_num(value: Any, unit: str = "", digits: int = 1) -> str:
    """数字 -> 展示串。整数不带小数点，小数留 ``digits`` 位。"""

    if value is None:
        return "-"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, int):
        return "%s%s" % (format(value, ","), unit)
    if isinstance(value, float):
        if value == int(value) and abs(value) < 1e15:
            return "%s%s" % (format(int(value), ","), unit)
        return "%.*f%s" % (digits, value, unit)
    return "%s%s" % (value, unit)


def human_bytes(value: float) -> str:
    """字节 -> 人读文本（MB / KB / B）。与 app/measure/toolkit/extra.py 的 _size_text 同口径。"""

    if value >= 1024.0 * 1024.0:
        return "%.1f MB" % (value / (1024.0 * 1024.0))
    if value >= 1024.0:
        return "%.1f KB" % (value / 1024.0)
    return "%d B" % int(value)

def pct(value: float, digits: int = 1) -> str:
    """0.123 -> "12.3%"。"""

    return "%.*f%%" % (digits, value * 100.0)


def ratio(num: float, den: float) -> float:
    return float(num) / float(den) if den else 0.0


def median(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[mid])
    return (float(ordered[mid - 1]) + float(ordered[mid])) / 2.0


def quantile(values: Sequence[float], q: float) -> float:
    """线性插值分位数（q 取 0..1）。空序列返回 0。"""

    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    pos = max(0.0, min(1.0, q)) * (len(ordered) - 1)
    low = int(pos)
    high = min(low + 1, len(ordered) - 1)
    frac = pos - low
    return float(ordered[low]) * (1.0 - frac) + float(ordered[high]) * frac


def entropy(counts: Iterable[float]) -> float:
    """香农熵（bit）。空 / 全零返回 0。"""

    import math

    total = float(sum(counts))
    if total <= 0:
        return 0.0
    acc = 0.0
    for value in counts:
        if value <= 0:
            continue
        p = value / total
        acc -= p * math.log2(p)
    return acc


def js_divergence(left: Sequence[float], right: Sequence[float]) -> float:
    """两个分布（等长、各自归一化后）的 JS 散度，底 2。"""

    import math

    ls = float(sum(left))
    rs = float(sum(right))
    if ls <= 0 or rs <= 0:
        return 0.0
    acc = 0.0
    for a, b in zip(left, right):
        p = a / ls
        q = b / rs
        m = (p + q) / 2.0
        if p > 0:
            acc += 0.5 * p * math.log2(p / m)
        if q > 0:
            acc += 0.5 * q * math.log2(q / m)
    return acc


def cosine(left: Sequence[float], right: Sequence[float]) -> float:
    import math

    dot = sum(a * b for a, b in zip(left, right))
    la = math.sqrt(sum(a * a for a in left))
    lb = math.sqrt(sum(b * b for b in right))
    if la <= 0 or lb <= 0:
        return 0.0
    return dot / (la * lb)


def gini(values: Sequence[float]) -> float:
    """基尼系数：2·Σ(i+1)·x / (n·S) − (n+1)/n（升序）。"""

    ordered = sorted(float(v) for v in values if v > 0)
    n = len(ordered)
    total = sum(ordered)
    if n == 0 or total <= 0:
        return 0.0
    acc = 0.0
    for index, value in enumerate(ordered):
        acc += (index + 1) * value
    return 2.0 * acc / (n * total) - (n + 1.0) / n


def local_day(timestamp_ms: int) -> int:
    """毫秒 -> 东八区日序号（自 1970-01-01）。"""

    return (timestamp_ms + SHANGHAI_OFFSET_SECONDS * 1000) // 86_400_000

def day_start_ms(day: int) -> int:
    """东八区日序号 -> 那天 00:00 的毫秒时间戳。

    直接把 ``day * 86_400_000`` 当毫秒用是错的：日序号本身已经含了东八区偏移，
    再乘回去会落在当天 08:00，卡片上就会显示一个谁都没发过消息的时刻。
    """

    return day * 86_400_000 - SHANGHAI_OFFSET_SECONDS * 1000


def day_label(day: int) -> str:
    """日序号 -> "MM-DD"（不构造 datetime）。"""

    month = _month_of_day(day)
    return "%02d-%02d" % (month, day - _day_of_month_start(day) + 1)


def date_label(day: int) -> str:
    """日序号 -> "YYYY-MM-DD"。"""

    z = day + 719_468
    era = (z if z >= 0 else z - 146_096) // 146_097
    doe = z - era * 146_097
    yoe = (doe - doe // 1460 + doe // 36_524 - doe // 146_096) // 365
    year = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    day_of_month = doy - (153 * mp + 2) // 5 + 1
    month = mp + 3 if mp < 10 else mp - 9
    if month <= 2:
        year += 1
    return "%04d-%02d-%02d" % (year, month, day_of_month)


def _month_of_day(day: int) -> int:
    z = day + 719_468
    era = (z if z >= 0 else z - 146_096) // 146_097
    doe = z - era * 146_097
    yoe = (doe - doe // 1460 + doe // 36_524 - doe // 146_096) // 365
    y = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    return mp + 3 if mp < 10 else mp - 9


def _day_of_month_start(day: int) -> int:
    """该日所在月的 1 号对应日序号。"""

    return day - (_day_of_month(day) - 1)


def _day_of_month(day: int) -> int:
    z = day + 719_468
    era = (z if z >= 0 else z - 146_096) // 146_097
    doe = z - era * 146_097
    yoe = (doe - doe // 1460 + doe // 36_524 - doe // 146_096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    return doy - (153 * mp + 2) // 5 + 1


def hour_text(timestamp_ms: int) -> str:
    """毫秒 -> "MM-DD HH:MM"（东八区）。"""

    seconds = timestamp_ms // 1000 + SHANGHAI_OFFSET_SECONDS
    day = seconds // 86_400
    rest = seconds % 86_400
    return "%s %02d:%02d" % (day_label(day), rest // 3600, (rest % 3600) // 60)


def iso(timestamp_ms: int) -> str:
    """毫秒 -> "YYYY-MM-DD HH:MM:SS"。"""

    seconds = timestamp_ms // 1000 + SHANGHAI_OFFSET_SECONDS
    day = seconds // 86_400
    rest = seconds % 86_400
    return "%s %02d:%02d:%02d" % (date_label(day), rest // 3600, (rest % 3600) // 60, rest % 60)


def weekday_of(day: int) -> int:
    """日序号 -> 星期（0=周一，与 stats.py 的 (day+3)%7 一致）。"""

    return (day + 3) % 7


# ---------------------------------------------------------------- payload


# ---------------------------------------------------------------- 行构造


# ---------------------------------------------------------------- 上下文


@dataclass(slots=True)
class _Bucket:
    """一个人的聚合（一次扫描填满，所有分析项共用）。"""

    count: int = 0
    chars: int = 0
    text_msgs: int = 0
    images: int = 0
    stickers: int = 0
    faces: int = 0
    market_faces: int = 0
    links: int = 0
    nights: int = 0
    mornings: int = 0
    weekends: int = 0
    replies_sent: int = 0
    replied: int = 0
    at_sent: int = 0
    at_received: int = 0
    forwards: int = 0
    first_ts: int = 0
    last_ts: int = 0
    first_index: int = 0
    last_index: int = 0


class InsightContext:
    """一次分析的全部输入 + 共享聚合。

    设计原则：**聚合只算一遍**。207 个分析项如果各自扫一遍 7 万条消息，
    光 Python 层循环就要 20 秒以上；这里把「人人都有份」的聚合一次性算好，
    各分析项只做「按人取数 + 排序 + 格式化」。
    """

    __slots__ = (
        "messages",
        "all_messages",
        "known_words",
        "identity",
        "raw_identity",
        "texts",
        "tokens",
        "word_freq",
        "emoji",
        "chains",
        "repeats",
        "repeat_facts",
        "resource_facts",
        "extras",
        "start_ms",
        "end_ms",
        "keys",
        "ts",
        "hours",
        "days",
        "chars",
        "n",
        "total",
        "start_day",
        "end_day",
        "day_count",
        "day_totals",
        "day_people",
        "per",
        "day_by_key",
        "day_count_by_key",
        "hour_by_key",
        "weekday_by_key",
        "month_by_key",
        "week_hour",
        "by_key",
        "reply_edges",
        "at_edges",
        "replied",
        "at_received",
        "msg_by_id",
        "minute_counts",
        "second_people",
        "ms_counts",
        "pair_edges",
        "day_key_counts",
        "bot_keys",
        "bot_senders",
        "bot_population",
        "export",
        "filter_stats",
        "memes",
        "short_memes",
        "numerics",
        "word_pairs",
        "temporal",
        "message_gaps",
        "metrics",
        "scoped",
        "hidden_keys",
        "events",
        "current_item",
        "_floors",
        "_cache",
        "_params",
    )

    def __init__(
        self,
        messages: Sequence[NormalizedMessage],
        identity: Any,
        *,
        raw_identity: Any = None,
        texts: Optional[Sequence[str]] = None,
        tokens: Optional[Sequence[Sequence[str]]] = None,
        word_freq: Optional[Mapping[str, int]] = None,
        emoji: Optional[Mapping[str, Any]] = None,
        chains: Any = None,
        repeats: Any = None,
        repeat_facts: Any = None,
        resource_facts: Any = None,
        extras: Any = None,
        all_messages: Optional[Sequence[NormalizedMessage]] = None,
        known_words: Optional[Any] = None,
        start_ms: int = 0,
        end_ms: int = 0,
        bot_keys: Sequence[str] = (),
        bot_senders: Sequence[Any] = (),
        bot_population: Optional[Mapping[str, Any]] = None,
        export: Any = None,
        filter_stats: Any = None,
        memes: Any = None,
        short_memes: Any = None,
        numerics: Any = None,
        word_pairs: Any = None,
        temporal: Any = None,
        message_gaps: Any = None,
        scoped: Optional[Sequence[NormalizedMessage]] = None,
        hidden_keys: Sequence[str] = (),
        events: Optional[Sequence[NormalizedMessage]] = None,
        params: Optional[Mapping[str, Any]] = None,
    ) -> None:
        self._params = dict(params or {})
        self.messages = messages
        #: 全量消息（含 system）。互动动作 / 撤回 / 系统事件 / 序号缺口都在里面，
        #: 而 messages 是过滤后的 kept，那些一条都没有。
        self.all_messages = all_messages if all_messages is not None else messages
        #: 分词器词典（topic.proper 要用它判「词典里没有的词」）。
        self.known_words = known_words
        self.identity = identity
        self.raw_identity = raw_identity if raw_identity is not None else identity
        self.texts = texts
        self.tokens = tokens
        self.word_freq = word_freq
        self.emoji = emoji
        self.chains = chains
        self.repeats = repeats
        self.repeat_facts = repeat_facts
        self.resource_facts = resource_facts
        self.extras = extras
        #: 被过滤规则判定为机器人的 key（`FilterStats.bots`）。机器人已被过滤出 kept，
        #: 所以「机器人 vs 人类」只能靠这份名单，`identity.senders[*].is_bot` 恒为 False。
        self.bot_keys = frozenset(bot_keys)
        #: 机器人的完整记录（`FilterStats.bots` 的 `BotCandidate`，带 `message_count`）。
        #: 它们不在 `ctx.per` 里，所以条数只能从这份名单读。
        self.bot_senders = tuple(bot_senders)
        self.bot_population = bot_population
        #: 原始导出（chat_info / meta / statistics / 源文件大小）。群级元信息项要用
        #: 群名、群号、导出时间这些「消息以外」的事实。
        self.export = export
        #: 过滤统计（FilterStats）。群级元信息项要报「剔了多少、为什么剔」。
        self.filter_stats = filter_stats
        #: 梗三个来源。它们都是流水线里已经算过的对象，这里只读不重算。
        self.memes = memes
        self.short_memes = short_memes
        self.numerics = numerics
        #: 拼词建议（`mine_word_pairs` 的行）。word.pairs 直接用。
        self.word_pairs = word_pairs
        self.temporal = temporal
        self.message_gaps = message_gaps
        self.metrics = None
        #: 时间窗内、但**尚未**按过滤规则裁过的全量消息（app/measure/analysis.py 的 scoped）。
        #: 撤回提示 / 互动动作 / 系统事件都是 system 消息，kept 里一条都没有，
        #: 但它们必须与正文吃同一个时间窗与剔除名单 —— 扫 all_messages 会让窗口外
        #: 的人照样上榜（旧「手滑榜」修过一次的 bug）。
        self.scoped = list(scoped) if scoped is not None else list(self.all_messages)
        self.events = list(events) if events is not None else list(self.scoped)
        #: 已被剔除的人（机器人 + exclude_uins），吃全量消息的项要按它过滤。
        self.hidden_keys = frozenset(str(k) for k in hidden_keys if k)
        #: 域内记忆：一次扫描能被同一域多项复用的中间结果（例如 pack 的
        #: 「每条表情包资源 + 发送人 + 时间」）。只在**一个 ctx 的生命周期**内有效，
        #: 用完即弃；键名带域名前缀避免撞车。不用 @lru_cache，因为 ctx 每轮都是新对象。
        #: 当前分析项及其样本门槛，不保存任何输出表。
        self.current_item: str = ""
        self._floors: Dict[str, int] = {}
        self._cache: Dict[str, Any] = {}
        self.n = len(messages)

        key_of = identity.key_of
        keys: List[str] = [""] * self.n
        ts: List[int] = [0] * self.n
        hours: List[int] = [0] * self.n
        days: List[int] = [0] * self.n
        chars: List[int] = [0] * self.n
        per: Dict[str, _Bucket] = {}
        day_totals: Counter = Counter()
        day_people: Dict[int, set] = defaultdict(set)
        day_by_key: Dict[str, Counter] = defaultdict(Counter)
        #: 反向索引：`{天: {key: 当天条数}}`。`day_by_key` 是按人索引的，
        #: 按天聚合（life.concentration 这类）必须用这份，否则永远是空的。
        day_key_counts: Dict[int, Counter] = defaultdict(Counter)
        hour_by_key: Dict[str, List[int]] = {}
        #: 每人 7 维星期向量（0=周一）。与 hour_by_key 同一个循环里数出来，
        #: 「周三活跃 / 周末沉默」这类个人形状才有地方落。
        weekday_by_key: Dict[str, List[int]] = {}
        #: 每人 12 维月份向量（0=一月）。
        month_by_key: Dict[str, List[int]] = {}
        #: 每人 7×24 二维格子（星期 × 小时），个人活跃日历的数据源。
        week_hour: Dict[str, List[List[int]]] = {}
        #: 每人自己的消息下标（升序）。个人版投影一律按它扫「他自己的那几条」，
        #: 既不用为每个人重扫全表，也不会把别人的消息混进来。
        by_key: Dict[str, List[int]] = defaultdict(list)
        day_count_by_key: Dict[str, Counter] = defaultdict(Counter)

        for index, msg in enumerate(messages):
            key = key_of(msg.sender)
            keys[index] = key
            timestamp = msg.timestamp_ms
            ts[index] = timestamp
            hour = msg.hour
            hours[index] = hour
            day = local_day(timestamp)
            days[index] = day
            weekday = weekday_of(day)
            char_count = msg.char_count
            chars[index] = char_count
            day_totals[day] += 1
            if key:
                day_people[day].add(key)
                bucket = per.get(key)
                if bucket is None:
                    bucket = per[key] = _Bucket(first_ts=timestamp, first_index=index)
                    hour_by_key[key] = [0] * 24
                    weekday_by_key[key] = [0] * 7
                    month_by_key[key] = [0] * 12
                    week_hour[key] = [[0] * 24 for _ in range(7)]
                bucket.count += 1
                bucket.chars += char_count
                if char_count:
                    bucket.text_msgs += 1
                bucket.images += msg.image_count
                bucket.stickers += msg.sticker_count
                bucket.faces += msg.face_count
                bucket.market_faces += msg.market_face_count
                bucket.forwards += msg.forward_count
                if msg.has_link:
                    bucket.links += 1
                if self.in_night(hour):
                    bucket.nights += 1
                elif hour < 9:
                    bucket.mornings += 1
                if weekday >= 5:
                    bucket.weekends += 1
                if msg.reply_to is not None:
                    bucket.replies_sent += 1
                bucket.at_sent += sum(1 for item in msg.mentions if item.at_type != 1)
                bucket.last_ts = timestamp
                bucket.last_index = index
                hour_by_key[key][hour] += 1
                weekday_by_key[key][weekday] += 1
                month_by_key[key][_month_of_day(day) - 1] += 1
                week_hour[key][weekday][hour] += 1
                day_by_key[key][day] += 1
                day_count_by_key[key][day] += 1
                day_key_counts[day][key] += 1
                by_key[key].append(index)

        self.keys = keys
        self.ts = ts
        self.hours = hours
        self.days = days
        self.chars = chars
        self.per = per
        self.day_totals = day_totals
        self.day_people = day_people
        self.day_by_key = day_by_key
        self.day_count_by_key = day_count_by_key
        self.day_key_counts = day_key_counts
        self.hour_by_key = hour_by_key
        self.weekday_by_key = weekday_by_key
        self.month_by_key = month_by_key
        self.week_hour = week_hour
        self.by_key = dict(by_key)

        self.total = sum(bucket.count for bucket in per.values())
        self.start_day = min(days) if days else 0
        self.end_day = max(days) if days else 0
        self.day_count = (self.end_day - self.start_day + 1) if days else 0
        self.start_ms = start_ms or (min(ts) if ts else 0)
        self.end_ms = end_ms or (max(ts) if ts else 0)
        if start_ms or end_ms:
            self.start_day = local_day(self.start_ms)
            self.end_day = local_day(self.end_ms)
            self.day_count = max(0, self.end_day-self.start_day+1)

        # 引用 / @ 边：需要 message_id -> index 才能解析回复目标。
        msg_by_id: Dict[str, int] = {}
        for index, msg in enumerate(messages):
            if msg.message_id:
                msg_by_id.setdefault(msg.message_id, index)
        self.msg_by_id = msg_by_id

        reply_edges: Counter = Counter()
        at_edges: Counter = Counter()
        replied: Counter = Counter()
        at_received: Counter = Counter()
        for index, msg in enumerate(messages):
            source = keys[index]
            reply = msg.reply_to
            if reply is not None:
                target = ""
                if reply.sender_uin:
                    target = identity.key_of_uin(reply.sender_uin) or ""
                if not target and reply.message_id:
                    ref_index = msg_by_id.get(reply.message_id)
                    if ref_index is not None:
                        target = keys[ref_index]
                if target and target not in self.hidden_keys:
                    replied[target] += 1
                    if source and source != target:
                        reply_edges[(source, target)] += 1
            for mention in msg.mentions:
                if mention.at_type == 1:
                    continue
                target = identity.key_of_mention(mention) or ""
                if not target or target in self.hidden_keys:
                    continue
                at_received[target] += 1
                if source and source != target:
                    at_edges[(source, target)] += 1

        self.reply_edges = reply_edges
        self.at_edges = at_edges
        self.replied = replied
        self.at_received = at_received

        pair_edges: Counter = Counter(reply_edges)
        pair_edges.update(at_edges)
        self.pair_edges = pair_edges

        for key, bucket in per.items():
            bucket.replied = replied.get(key, 0)
            bucket.at_received = at_received.get(key, 0)

        # 分钟 / 秒 / 毫秒分桶（黄金 15 分钟、最热闹一分钟、一秒多人、同毫秒连发）
        minute_counts: Counter = Counter()
        second_people: Dict[int, set] = defaultdict(set)
        ms_counts: Counter = Counter()
        for index, timestamp in enumerate(ts):
            minute = timestamp // 60_000
            minute_counts[minute] += 1
            second_people[timestamp // 1000].add(keys[index])
            ms_counts[timestamp] += 1
        self.minute_counts = minute_counts
        self.second_people = second_people
        self.ms_counts = ms_counts

    # -------------------------------------------------------- 小工具

    def name_of(self, key: str) -> str:
        return self.identity.name_of(key) if key else ""

    def uin_of(self, key: str) -> str:
        sender = self.identity.get(key)
        return (sender.uin or "") if sender else ""

    def keys_of(self) -> List[str]:
        return list(self.per.keys())

    def count_of(self, key: str) -> int:
        bucket = self.per.get(key)
        return bucket.count if bucket else 0

    def sort_key(self, key: str) -> str:
        return self.identity.sort_key(key)

    def day_span(self, key: str) -> int:
        days = self.day_by_key.get(key)
        if not days:
            return 0
        return max(days) - min(days) + 1

    def active_days(self, key: str) -> int:
        return len(self.day_by_key.get(key, ()))

    def hour_vector(self, key: str) -> List[int]:
        return self.hour_by_key.get(key) or [0] * 24

    def weekday_vector(self, key: str) -> List[int]:
        return self.weekday_by_key.get(key) or [0] * 7

    def month_vector(self, key: str) -> List[int]:
        return self.month_by_key.get(key) or [0] * 12

    def week_hour_grid(self, key: str) -> List[List[int]]:
        return self.week_hour.get(key) or [[0] * 24 for _ in range(7)]

    def indices_of(self, key: str) -> List[int]:
        """这个人的消息在 ``ctx.messages`` 里的下标（升序）。"""

        return self.by_key.get(key) or []

    def minute_counts_of(self, key: str) -> Counter:
        """这个人自己的分钟桶（``分钟序号 -> 条数``）。"""

        return Counter(self.ts[index] // 60_000 for index in self.indices_of(key))

    def day_of(self, index: int) -> int:
        """消息下标 -> 东八区日序号。"""

        return self.days[index]

    # -------------------------------------------------------- 参数与样本门槛

    def param(self, key):
        from ..declare.params import PARAMS
        return self._params.get(key, PARAMS[key].default)

    def in_night(self, hour):
        start = self._params.get("night.start_hour", 0)
        end = self._params.get("night.end_hour", 6)
        return start <= hour < end if start < end else hour >= start or hour < end


    def declare_floor(self, min_n: int) -> None:
        """Record the current calculation's sample floor for unavailable cells."""

        if self.current_item:
            self._floors[self.current_item] = int(min_n)


# ---------------------------------------------------------------- 文本工具

#: 中文标点（用于「纯标点消息」与「标点密度」）。
_PUNCT_CHARS = frozenset("，。！？、；：…·—～「」『』（）()《》〈〉【】[]{}“”‘’\"'.,!?;:~-<>/\\|@#$%^&*+=_")

#: 句尾语气词（§1.12 msg.particle 的 12 个字）。
_PARTICLES = ("呢", "吧", "啊", "哦", "嘛", "呗", "哈", "呀", "啦", "咯", "嗷", "诶")

#: 表示「提问」的句首词 / 句尾词（§1.12 第 127 项：只数问号会漏 80.7%）。
_Q_HEAD = ("有没有", "有无", "谁", "哪", "怎么", "为什么", "多少", "是不是", "能不能", "可不可以", "请问", "求问", "求推荐", "有人", "求个", "哪家", "值不值", "哪个好", "怎么选")
_Q_TAIL = ("吗", "么", "呢", "不", "没", "什么", "咋", "如何", "怎么办", "好不好", "行不行", "对不对", "有没有")

#: 求助 / 求推荐的正则（§1.12 第 073 项 topic.ask 的口径）。
_ASK_RE = re.compile(r"有没有|推荐|哪个好|怎么选|求个|哪家|值不值|求问|有无|求推荐|怎么弄|咋整")

#: 缩写 / 字母词（§1.12 第 036 项）：2 个以上字母，全大写或不超过 5 个字母。
_ABBREV_RE = re.compile(r"[A-Za-z]{2,}")
_ABBREV_SKIP = frozenset({"http", "https", "www", "qq", "bilibili", "com", "cn", "org", "net", "html", "jpg", "png", "gif", "mp4"})

#: 颜文字（§1.12 第 044 项）：括号里 1–12 个字符，且不含汉字与字母数字。
_KAOMOJI_RE = re.compile(r"[(（\[【]([^一-鿿A-Za-z0-9]{1,12})[)）\]】]")

#: 域名（§1.12 第 062 项）：URL 只在 content.text 里，但 kept 的 text 已被剥掉，
#: 所以这里从「卡片链接」与「转发预览」这类仍在的资源里找；找不到就空。
_DOMAIN_RE = re.compile(r"https?://([^/\s:?#]+)", re.IGNORECASE)


def is_cjk_char(char: str) -> bool:
    """是不是汉字（基本区 + 扩展 A）。"""

    code = ord(char)
    return 0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF


def cjk_count(text: str) -> int:
    return sum(1 for char in text if is_cjk_char(char))


def punct_count(text: str) -> int:
    return sum(1 for char in text if char in _PUNCT_CHARS)


def has_punct(text: str) -> bool:
    return any(char in _PUNCT_CHARS for char in text)


def is_punct_only(text: str) -> bool:
    """去掉空白与标点后什么都不剩 —— 「纯标点消息」。"""

    stripped = text.strip()
    if not stripped:
        return False
    return all((char in _PUNCT_CHARS) or char.isspace() for char in stripped)


def is_question(text: str) -> bool:
    """是不是提问：问号 ∪ 句首疑问词 ∪ 句尾疑问词（§1.12 第 127 项口径）。"""

    body = text.strip()
    if not body:
        return False
    if "？" in body or "?" in body:
        return True
    if body.startswith(_Q_HEAD):
        return True
    tail = body.rstrip("。！？!?…～~ ")
    for word in _Q_TAIL:
        if tail.endswith(word):
            return True
    return False


def is_ask(text: str) -> bool:
    return bool(_ASK_RE.search(text))


def kaomoji_of(text: str, *, max_chars: int = 12) -> str:
    if max_chars <= 0:
        return ""
    pattern = _KAOMOJI_RE if max_chars == 12 else re.compile(r"[(（\[【]([^一-鿿A-Za-z0-9]{1,%d})[)）\]】]" % max_chars)
    match = pattern.search(text)
    if not match:
        return ""
    body = match.group(1)
    if any(is_cjk_char(char) or char.isalnum() for char in body):
        return ""
    return match.group(0)


def abbrevs(text: str) -> List[str]:
    found: List[str] = []
    for match in _ABBREV_RE.finditer(text):
        word = match.group(0)
        lowered = word.lower()
        if lowered in _ABBREV_SKIP:
            continue
        if word.isupper() or len(word) <= 5:
            found.append(word)
    return found


def domain_of(url: str) -> str:
    match = _DOMAIN_RE.match(url or "")
    if not match:
        return ""
    host = match.group(1).lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def emoji_position(text: str) -> str:
    """表情在消息里的位置三态：单独 / 句尾 / 句中（§1.12 第 037 项）。"""

    from .toolkit.emoji import clusters

    items = clusters(text)
    if not items:
        return ""
    total = sum(len(cluster) for cluster, _norm in items)
    rest = text.strip()
    if not rest:
        return ""
    if len(items) == 1 and total >= len(rest) - 2:
        return "单独"
    if len(rest) >= 6 and rest[-6:].strip() and any(cluster in rest[-6:] for cluster, _norm in items):
        return "句尾"
    return "句中"


# ---------------------------------------------------------------- 阈值

#: 阈值自适应的通用规则（§1.12.2 第 1 条）：按群规模算「够样本」的下限。
#: 默认 = 人均发言条数的 10%，下限 5、上限 200。
SAMPLE_FACTOR = 0.10
SAMPLE_MIN = 5
SAMPLE_MAX = 200


def sample_min(ctx: "InsightContext", factor: float = SAMPLE_FACTOR) -> int:
    """「发言够多才算」的条数下限（按群规模自适应）。"""

    people = len(ctx.per) or 1
    average = ctx.total / people
    factor = ctx._params.get("samples.factor", factor)
    minimum = ctx._params.get("samples.minimum", SAMPLE_MIN)
    maximum = ctx._params.get("samples.maximum", SAMPLE_MAX)
    return max(minimum, min(maximum, int(round(average * factor))))


def repeat_events(ctx: "InsightContext") -> List[Any]:
    """复读事件列表。

    ``ctx.repeats`` 有两种形态：pipeline 传的是 ``RepeatResult``（要三榜聚合时用），
    而报告层只传 ``repeats.events`` 这个 list。三个复读相关的分析项都只读事件本身，
    所以这里统一抹平——只认 ``.events`` 会让 list 形态静默返回空，那正是之前三项不出产出的原因。
    """

    repeats = ctx.repeats
    if repeats is None:
        return []
    events = getattr(repeats, "events", None)
    if events is None and isinstance(repeats, (list, tuple)):
        events = repeats
    return list(events or ())


def chain_events(ctx: "InsightContext") -> List[Any]:
    """接龙事件列表。

    ``ctx.chains`` 也有两种形态：pipeline 传的是 **``detect_chains(...).chains``
    这个 list**，而 ``ChainResult`` 整份对象是另一条路径（``app/measure/analysis.py`` 第 9
    段就是取 `.chains` 再传下来的）。只认 ``.chains`` 会让 list 形态静默返回空 ——
    这正是 ``meme.chain`` 在真实数据上不出产出的原因，与 repeat_events 同一个坑。
    """

    chains = ctx.chains
    if chains is None:
        return []
    events = getattr(chains, "chains", None)
    if events is None and isinstance(chains, (list, tuple)):
        events = chains
    return list(events or ())


def top_people(ctx: "InsightContext", *, limit: int = 0, min_count: int = 0) -> List[str]:
    """按发言条数降序的人（可只取前 limit 个、可要求至少 min_count 条）。"""

    items = [(key, bucket.count) for key, bucket in ctx.per.items() if bucket.count >= min_count]
    items.sort(key=lambda kv: (-kv[1], ctx.sort_key(kv[0])))
    keys = [key for key, _value in items]
    return keys[:limit] if limit else keys


# ---------------------------------------------------------------- 入口
