# -*- coding: utf-8 -*-
"""Report scope, recipe parameters and shared mathematical helpers.

Named outputs are written and validated by Emit. This context only supplies
report participant counts and immutable per-item parameter reads.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, Iterable, List, Sequence

from ..ingest.models import SHANGHAI_OFFSET_SECONDS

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
    """字节 -> 人读文本（MB / KB / B），按 1024 进位。"""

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


class InsightContext:
    """Lightweight report scope plus isolated recipe parameters.

    Datasets own message indices and aggregates. This scope retains only the
    participant counts and active days required by sample rules and labels.
    """

    __slots__ = (
        "identity",
        "per",
        "active_day_counts",
        "total",
        "start_day",
        "end_day",
        "day_count",
        "known_words",
        "word_freq",
        "word_pairs",
        "coverage_days",
        "metrics",
        "source_signatures",
        "repeats",
        "repeat_facts",
        "resource_facts",
        "memes",
        "short_memes",
        "numerics",
        "event_facts",
        "report_facts",
        "report_quality",
        "member_facts",
        "meme_facts",
        "short_meme_facts",
        "numeric_facts",
        "language_facts",
        "word_mining",
        "relation_facts",
        "message_facts",
        "emote_facts",
        "temporal",
        "message_gaps",
        "bot_population",
        "current_item",
        "_floors",
        "_params",
    )

    def __init__(self, messages, identity, *, start_ms=0, end_ms=0):
        from types import MappingProxyType

        self.identity = identity
        counts, active_day_counts = {}, {}
        first, last = None, None
        if hasattr(messages, 'activity_summary'):
            for pid, count, days, low, high in messages.activity_summary(identity.key_of):
                first = low if first is None else min(first, low)
                last = high if last is None else max(last, high)
                if pid:
                    counts[pid] = count
                    active_day_counts[pid] = days
        else:
            counts, active = Counter(), defaultdict(set)
            source = (messages.activity_rows() if hasattr(messages, 'activity_rows') else
                      ((message.sender, message.timestamp_ms) for message in messages))
            for sender, stamp in source:
                day = local_day(stamp)
                first = day if first is None else min(first, day)
                last = day if last is None else max(last, day)
                pid = identity.key_of(sender)
                if pid:
                    counts[pid] += 1
                    active[pid].add(day)
            active_day_counts = {key: len(days) for key, days in active.items()}
        self.per = MappingProxyType(dict(counts))
        self.active_day_counts = MappingProxyType(active_day_counts)
        self.total = sum(counts.values())
        self.start_day = local_day(start_ms) if start_ms else (first or 0)
        self.end_day = local_day(end_ms) if end_ms else (last or 0)
        self.day_count = (
            max(0, self.end_day - self.start_day + 1)
            if first is not None or start_ms or end_ms
            else 0
        )
        self.current_item = ""
        self.source_signatures = {}
        self._floors, self._params = {}, {}

    def name_of(self, key):
        return self.identity.name_of(key) if key else ""

    def keys_of(self):
        return list(self.per)

    def count_of(self, key):
        return self.per.get(key, 0)

    def sort_key(self, key):
        return self.identity.sort_key(key)

    def active_days(self, key):
        return self.active_day_counts.get(key, 0)

    def param(self, key):
        from ..declare.params import PARAMS

        return self._params.get(key, PARAMS[key].default)

    def declare_floor(self, min_n):
        if self.current_item:
            self._floors[self.current_item] = int(min_n)


# ---------------------------------------------------------------- 文本工具

#: 中文标点（用于「纯标点消息」与「标点密度」）。
_PUNCT_CHARS = frozenset(
    "，。！？、；：…·—～「」『』（）()《》〈〉【】[]{}“”‘’\"'.,!?;:~-<>/\\|@#$%^&*+=_"
)

#: 句尾语气词（§1.12 msg.particle 的 12 个字）。
_PARTICLES = ("呢", "吧", "啊", "哦", "嘛", "呗", "哈", "呀", "啦", "咯", "嗷", "诶")

#: 表示「提问」的句首词 / 句尾词（§1.12 第 127 项：只数问号会漏 80.7%）。
_Q_HEAD = (
    "有没有",
    "有无",
    "谁",
    "哪",
    "怎么",
    "为什么",
    "多少",
    "是不是",
    "能不能",
    "可不可以",
    "请问",
    "求问",
    "求推荐",
    "有人",
    "求个",
    "哪家",
    "值不值",
    "哪个好",
    "怎么选",
)
_Q_TAIL = (
    "吗",
    "么",
    "呢",
    "不",
    "没",
    "什么",
    "咋",
    "如何",
    "怎么办",
    "好不好",
    "行不行",
    "对不对",
    "有没有",
)

#: 求助 / 求推荐的正则（§1.12 第 073 项 topic.ask 的口径）。
_ASK_RE = re.compile(r"有没有|推荐|哪个好|怎么选|求个|哪家|值不值|求问|有无|求推荐|怎么弄|咋整")

#: 缩写 / 字母词（§1.12 第 036 项）：2 个以上字母，全大写或不超过 5 个字母。
_ABBREV_RE = re.compile(r"[A-Za-z]{2,}")
_ABBREV_SKIP = frozenset(
    {
        "http",
        "https",
        "www",
        "qq",
        "bilibili",
        "com",
        "cn",
        "org",
        "net",
        "html",
        "jpg",
        "png",
        "gif",
        "mp4",
    }
)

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
    pattern = (
        _KAOMOJI_RE
        if max_chars == 12
        else re.compile(r"[(（\[【]([^一-鿿A-Za-z0-9]{1,%d})[)）\]】]" % max_chars)
    )
    match = pattern.search(text)
    if not match:
        return ""
    body = match.group(1)
    if any(is_cjk_char(char) or char.isalnum() for char in body):
        return ""
    return match.group(0)


def abbrevs(text: str) -> List[str]:
    # Case is evidence for an abbreviation, not proof. Strip whole URL/path
    # spans before tokenizing so their components cannot become fake slang.
    text = re.sub(r"https?://\S+|www\.\S+|[A-Za-z]:[\\/][^\s]+|(?<!\w)(?:[\w.-]+[/\\]){1,}[\w./\\-]+", " ", text)
    found: List[str] = []
    for match in _ABBREV_RE.finditer(text):
        word = match.group(0)
        lowered = word.lower()
        if lowered in _ABBREV_SKIP or lowered in {"hello", "world", "test", "this", "that", "with", "have", "the", "and", "you", "for", "not", "yes", "true", "false"}:
            continue
        if word.isupper() and 2 <= len(word) <= 10:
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
    if (
        len(rest) >= 6
        and rest[-6:].strip()
        and any(cluster in rest[-6:] for cluster, _norm in items)
    ):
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
