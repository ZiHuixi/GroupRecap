# -*- coding: utf-8 -*-
"""表情维度：从内存里的 kept 消息算出报告顶层的 `emoji` 键。

契约是 `docs/EMOJI-PAYLOAD.md`（字段名一个都不许改）。算法移植自
`_archive/old-trees/design/emoji-report/build-payload.py` —— 那份脚本是唯一的参考实现，差异只有三处：

* **不碰头像**：后端头像已经是 96x96 的外置 webp，契约里的 `people[]` 也没有 `av`；
* **不重扫 uploads**：输入就是流水线内存里的 `kept`（docs/DATA-CATALOG.md §0 第一条）；
* **丝带的起止由调用方给**（与 `meta.time_range` 同源），不自己读报告 meta。

纯函数 + dataclass：不做 I/O、不读文件、不持有跨调用的全局缓存。

两处刻意的确定性修正（只影响同分时的顺序，数值逐项一致）：

* `champion.users` 按 `(-次数, 名字)` 排：参考实现从 `set` 里取，字符串 set 的
  迭代顺序随 PYTHONHASHSEED 变，同分时两次跑会给出不同的顺序。
* 其余 `most_common` 都走 Counter 的插入序，与扫描顺序绑定，本身可复现。

主扫描后对候选字形进行第二次扫描，先用子串筛选缩小范围。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.ingest.identity import IdentityIndex
from app.ingest.models import SHANGHAI_OFFSET_SECONDS

# ------------------------------------------------------------------ 常量

#: 会被当成「表情基字」的码点区间。与 build-payload.py 的 RANGES 逐段一致（15 段）。
RANGES: Tuple[Tuple[int, int], ...] = (
    (0x1F600, 0x1F64F),
    (0x1F300, 0x1F5FF),
    (0x1F680, 0x1F6FF),
    (0x1F1E0, 0x1F1FF),
    (0x2702, 0x27B0),
    (0x1F900, 0x1F9FF),
    (0x1FA00, 0x1FA6F),
    (0x1FA70, 0x1FAFF),
    (0x2600, 0x26FF),
    (0x2300, 0x23FF),
    (0x1F000, 0x1F02F),
    (0x1F0A0, 0x1F0FF),
    (0x1F100, 0x1F1FF),
    (0x2B00, 0x2BFF),
    (0x1F650, 0x1F67F),
)

#: 肤色修饰符（单独出现不算表情，归一化时剥掉）。
SKIN = frozenset(range(0x1F3FB, 0x1F400))
#: 区域指示符（两个一组是国旗）。
REGIONAL = frozenset(range(0x1F1E6, 0x1F200))
#: 变体选择符。**不含** 0x20E3（那是键帽的组合符，含进去会把 1️⃣ 削成 "1"）。
VS = frozenset({0xFE0E, 0xFE0F})
#: 键帽组合符。
KEYCAP = 0x20E3
#: 实测在本机渲染成黑白字形、或根本不是彩色表情的「伪表情」。
BW = frozenset("✓✗✘☐☑☒✧⌒❛❜♫♪♩♬※→←↑↓↔")
#: 国旗开关。Windows 不画国旗，所以默认不算表情（与参考实现一致）。
FLAG_OK = False

#: 归一化时要剥掉的不可见修饰符。
_INVISIBLE = SKIN | VS

#: symbol 类（这些区段里的基字算「符号」而不是「表情」，仅作 kind 标注）。
_SYMBOL_RANGES: Tuple[Tuple[int, int], ...] = (
    (0x2600, 0x27BF),
    (0x2300, 0x23FF),
    (0x2B00, 0x2BFF),
)


def _build_base() -> frozenset:
    """RANGES 展开成码点集合，并剔掉肤色与变体选择符（= is_emoji_base 的语义）。

    参考实现是 `any(a <= c <= b for a,b in RANGES)`（15 次比较/字符）；换成集合
    查询之后，7.4 万条语料的单遍扫描才可能压进 1 秒以内。
    """

    codes: set = set()
    for low, high in RANGES:
        codes.update(range(low, high + 1))
    codes -= SKIN
    codes -= VS
    return frozenset(codes)


#: 表情基字的码点集合（O(1) 查询）。
EMOJI_BASE = _build_base()

#: 情绪分类。键序 = 优先级（先哭后笑…），值是按字面归类的字形串（宁窄不宽）。
#: 与参考实现逐字符一致：多字形的项（`❤️` / `✌️` / `🖐️`）在归一化剥掉 VS 之后
#: 仍能命中，因为 `in` 是子串判定。
CAT: Dict[str, str] = {
    "哭": "😭😢😿🥺😹😭😖😣😞😔😟😥😦😧😨😩😪😫😰😱😲😳🥹🤧",
    "笑": "😂🤣😄😃😀😁😆😊☺🙂😉😌🤪🤩😝😜🤗",
    "怒": "😡😠👿😤🤬😾😡💢🗯",
    "惊": "😱😨😰🙀😲😮😯😳🤯😵",
    "爱": "❤️🧡💛💚💙💜🖤🤍💔💕💞💓💗💖🥰😍😘💘❣",
    "赞": "👍👏🙌🙏💪🤝🫡👌✌️🤞🖐️✋☝️👆👇👉👈🤙🫲🤟",
    "食": "🍺🍻🍅🍊🍭🍛🥤🍜🍚🍖🍗🍕🍔🍟🍰🎂🍉🍇🍓🍑🍒🥭🍍🥥🥝🍇🧋☕🍵🥃🍷",
    "兽": "🐔🐮🐷🐇🐹🐯🦌🐸🐼🐨🐵🐶🐱🐺🦊🐻🐷🐗🐴🦄🐍🦋🐝🐟🐠🦐🦀",
    "物": "🌪🌫🌞🌙⭐✨💫🔥💧❄️🌈☀️🌊🍃🌺🌸🌹🌻",
}

#: 九类 + 「杂」（不在九类里的）。输出 `cats` / `catTop` 永远按这个顺序给全键。
CAT_ORDER: Tuple[str, ...] = ("哭", "笑", "怒", "惊", "爱", "赞", "食", "兽", "物", "杂")

#: 面类（人格四维里 `emo` 只看这五类）。
FACE_CATS = frozenset({"哭", "笑", "怒", "惊", "爱"})

#: 星期名，下标 0 = 周一（与 weekdayDistribution 一致）。
WEEK_NAMES: Tuple[str, ...] = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")

#: 多表情榜里「同字重复 / 混合」各自取几个代表（契约写死 4 人，参考实现也是 4）。
_SPLIT_PEOPLE_TOP = 4
#: 浓度榜的候选池：只有发言量前 30 的人参与排名（参考实现的 30）。
_FLAT_POOL = 30
#: 传染链先取前 60 个 (表情, 发起人, 接棒人) 三元组，再按判据筛到 contagion_top 条。
_CONTAGION_POOL = 60
#: 每条多表情串带几个发的人。
_MULTI_NAMES = 3

_MS_PER_HOUR = 3_600_000
_MS_PER_DAY = 86_400_000
_EPOCH_DATE = date(1970, 1, 1)


# ------------------------------------------------------------------ 切簇


def is_emoji_base(char: str) -> bool:
    """这个字符能不能当表情簇的起点（肤色 / 变体选择符不算）。"""

    return ord(char) in EMOJI_BASE


def clusters(text: str) -> List[Tuple[str, str]]:
    """把一段正文切成表情簇，返回 `[(cluster, kind)]`。

    kind ∈ `emoji` / `symbol` / `flag` / `keycap`，与参考实现逐分支一致：

    * 区域指示符两两成国旗（奇数尾巴单独一个 flag）；
    * 键帽 `1️⃣` / `#️⃣` 只有「数字或 #/* 紧跟 0x20E3（中间可夹一个 FE0F）」才算；
    * 基字后面跟着的变体选择符 / 肤色会被吞进同一个簇，`ZWJ + 基字` 也继续吞
      （家庭 / 职业这类组合表情靠这条）。

    不是表情的字符原样跳过（它们不进结果，也不影响后面的切分）。
    """

    out: List[Tuple[str, str]] = []
    if not text:
        return out
    base = EMOJI_BASE
    length = len(text)
    index = 0
    while index < length:
        char = text[index]
        code = ord(char)
        if code in REGIONAL:
            stop = index
            while stop < length and ord(text[stop]) in REGIONAL:
                stop += 1
            run = text[index:stop]
            for step in range(0, len(run) - 1, 2):
                out.append((run[step:step + 2], "flag"))
            if len(run) % 2:
                out.append((run[-1], "flag"))
            index = stop
            continue
        if code not in base:
            if char in "0123456789#*" and index + 1 < length:
                nxt = ord(text[index + 1])
                if nxt == KEYCAP or (
                    nxt == 0xFE0F and index + 2 < length and ord(text[index + 2]) == KEYCAP
                ):
                    stop = index + 1
                    if ord(text[stop]) == 0xFE0F:
                        stop += 1
                    if stop < length and ord(text[stop]) == KEYCAP:
                        out.append((text[index:stop + 1], "keycap"))
                        index = stop + 1
                        continue
            index += 1
            continue
        stop = index + 1
        kind = "emoji"
        for low, high in _SYMBOL_RANGES:
            if low <= code <= high:
                kind = "symbol"
                break
        while stop < length:
            nxt = ord(text[stop])
            if nxt in VS or nxt in SKIN:
                stop += 1
                continue
            if nxt == 0x200D and stop + 1 < length and ord(text[stop + 1]) in base:
                stop += 2
                continue
            break
        out.append((text[index:stop], kind))
        index = stop
    return out


def norm(cluster: str) -> str:
    """剥掉肤色与变体选择符；剥空了就返回原簇（不制造空串）。"""

    stripped = "".join(char for char in cluster if ord(char) not in _INVISIBLE)
    return stripped or cluster


def cat_of(glyph: str) -> str:
    """字形 -> 九类之一，认不出就是「杂」。多字形项按首字符兜底（❤️ → 爱）。"""

    for name, chars in CAT.items():
        if glyph in chars or (len(glyph) > 1 and glyph[0] in chars):
            return name
    return "杂"


# ------------------------------------------------------------------ 选项


@dataclass(frozen=True, slots=True)
class EmojiOptions:
    """表情维度的可调参数。默认值 = 参考实现里那些硬编码常量。

    每条都登记进 `app/core/params.py`（组 `emoji`，层 `emoji`）：改任何一个都会
    重跑 `emoji` 这一层，不牵连 memes / chains。
    """

    #: overview.all 留多少个字形
    top_glyphs: int = 120
    #: 「独占表情」的最少次数（只有一个人用过，且至少这么多次）
    solo_min_count: int = 3
    #: 传染链的时间窗（秒）：同一表情上一次是别人发的、间隔不超过它
    contagion_window_seconds: float = 120.0
    #: 传染链最多列几条
    contagion_top: int = 10
    #: 个人画像 / 多表情 / 裸发 各取几个人的代表
    person_top: int = 5
    #: 表情浓度榜留几条
    flat_top: int = 6
    #: 「新表情」从几月起算（下半年才第一次出现的）
    fresh_from_month: int = 7
    #: 夜猫档起点（含）
    night_start_hour: int = 22
    #: 夜猫档终点（不含）
    night_end_hour: int = 5
    #: 年度表情带几个「用最多的人」
    champion_users: int = 8
    #: 多表情串（同字重复 / 混合）各留几条
    multi_top: int = 12
    #: 裸发表情留几个字形
    bare_top: int = 10
    #: 每类情绪留几个代表字形
    cat_top: int = 6
    #: 独占表情榜留几条（soloCount 仍是全量）
    solo_top: int = 18
    #: 新表情榜留几条
    fresh_top: int = 24
    #: 只给前几个人算四维人格
    persona_top: int = 24


# ------------------------------------------------------------------ 小工具


def _local_seconds(timestamp_ms: int) -> int:
    """毫秒时间戳 -> 东八区「自 1970-01-01 00:00 起的秒数」。整数运算，不构造 datetime。"""

    return timestamp_ms // 1000 + SHANGHAI_OFFSET_SECONDS


def _day_index(timestamp_ms: int) -> int:
    """毫秒时间戳 -> 东八区的「第几天」（自 1970-01-01）。"""

    return _local_seconds(timestamp_ms) // 86_400


def _top1(counter: Counter) -> List[Any]:
    """Counter -> `[glyph, n]`；空档给 `["", 0]`（前端不用判断 null）。"""

    best = counter.most_common(1)
    if not best:
        return ["", 0]
    return [best[0][0], best[0][1]]


# ------------------------------------------------------------------ 主入口


def mine_emoji(
    messages: Sequence[NormalizedMessage],
    identity: IdentityIndex,
    *,
    options: Optional[EmojiOptions] = None,
    start_ms: int = 0,
    end_ms: int = 0,
) -> Optional[Dict[str, Any]]:
    """扫一遍 kept 消息，产出 `report["emoji"]` 那一整块。

    一条表情都没有（或没有消息）时返回 `None` —— 契约要求「整个键不出现」，
    而不是给一个空壳让模板画出一片 0。

    `start_ms` / `end_ms` 是 `ribbon`（逐日丝带）的起止，必须与 `meta.time_range`
    同源（调用方传 export 的首末消息）。不给就退化成「这批消息自己的首末」。
    """

    opt = options or EmojiOptions()
    if not messages:
        return None

    #: 每一格都是「表情出现次数」；容器全部按整数下标铺满，避免 defaultdict 的开销。
    emoji_counts: Counter = Counter()
    who: Dict[str, set] = defaultdict(set)
    per: Dict[str, Counter] = defaultdict(Counter)
    by_hour = [0] * 24
    by_month = [0] * 12
    by_week = [0] * 7
    heat = [[0] * 24 for _ in range(7)]
    hour_top = [Counter() for _ in range(24)]
    month_top = [Counter() for _ in range(12)]
    week_top = [Counter() for _ in range(7)]
    first_seen: Dict[str, int] = {}
    last_seen: Dict[str, int] = {}
    repeat: Counter = Counter()
    repeat_by: Dict[str, Counter] = defaultdict(Counter)
    mix: Counter = Counter()
    mix_by: Dict[str, Counter] = defaultdict(Counter)
    bare: Counter = Counter()
    bare_by: Counter = Counter()
    month_msgs = [0] * 12
    month_emoji = [0] * 12
    multi_by = Counter()
    repeat_by_key = Counter()
    mix_by_key = Counter()
    msgs_by: Counter = Counter()
    emoji_by: Counter = Counter()
    last_use: Dict[str, Tuple[str, int]] = {}
    contagion: Counter = Counter()
    day_emoji: Counter = Counter()
    day_all: Counter = Counter()
    cat_counts: Counter = Counter()
    night_by: Counter = Counter()

    kept_count = 0
    emoji_msgs = 0
    latest: Optional[Tuple[int, str, str, str]] = None
    ts_min = 0
    ts_max = 0
    window_ms = int(opt.contagion_window_seconds * 1000)
    bw = BW
    flag_ok = FLAG_OK
    night_start = opt.night_start_hour
    night_end = opt.night_end_hour

    #: 天 -> (月份, "MM-DD")。一次调用内的小缓存：一天只构造一次 date，7.4 万条
    #: 消息也只有 ~300 个不同的天。
    day_meta: Dict[int, Tuple[int, str]] = {}

    for message in messages:
        kept_count += 1
        stamp = message.timestamp_ms
        local = stamp // 1000 + SHANGHAI_OFFSET_SECONDS
        day = local // 86_400
        hour = (local // 3_600) % 24
        weekday = (day + 3) % 7  # 1970-01-01 是周四，weekday(): 周一 = 0
        meta_day = day_meta.get(day)
        if meta_day is None:
            date_value = _EPOCH_DATE + timedelta(days=day)
            meta_day = (date_value.month, date_value.strftime("%m-%d"))
            day_meta[day] = meta_day
        month = meta_day[0]
        sender_key = identity.key_of(message.sender)
        msgs_by[sender_key] += 1
        month_msgs[month - 1] += 1
        day_all[day] += 1
        if stamp < ts_min or kept_count == 1:
            ts_min = stamp
        if stamp > ts_max:
            ts_max = stamp

        text = message.text
        if not text:
            continue
        found = [(norm(cluster), kind) for cluster, kind in clusters(text)]
        found = [
            item
            for item in found
            if item[0] and item[0][0] not in bw and not (item[1] == "flag" and not flag_ok)
        ]
        if not found:
            continue
        emoji_msgs += 1
        emoji_by[sender_key] += 1
        sequence = [item[0] for item in found]
        for glyph in sequence:
            cat_counts[cat_of(glyph)] += 1
        if hour >= night_start or hour < night_end:
            night_by[sender_key] += 1

        if len(sequence) >= 2:
            joined = "".join(sequence)
            if len(set(sequence)) == 1:
                repeat[joined] += 1
                repeat_by[joined][sender_key] += 1
                repeat_by_key[sender_key] += 1
            else:
                mix[joined] += 1
                mix_by[joined][sender_key] += 1
                mix_by_key[sender_key] += 1
            multi_by[sender_key] += 1
        if len(sequence) == 1 and text.strip() == sequence[0]:
            bare[sequence[0]] += 1
            bare_by[sender_key] += 1

        for glyph in sequence:
            emoji_counts[glyph] += 1
            who[glyph].add(sender_key)
            per[sender_key][glyph] += 1
            by_hour[hour] += 1
            by_month[month - 1] += 1
            by_week[weekday] += 1
            month_emoji[month - 1] += 1
            heat[weekday][hour] += 1
            hour_top[hour][glyph] += 1
            month_top[month - 1][glyph] += 1
            week_top[weekday][glyph] += 1
            previous_first = first_seen.get(glyph)
            if previous_first is None or stamp < previous_first:
                first_seen[glyph] = stamp
            previous_last = last_seen.get(glyph)
            if previous_last is None or stamp > previous_last:
                last_seen[glyph] = stamp
            previous_use = last_use.get(glyph)
            if (
                previous_use is not None
                and previous_use[0] != sender_key
                and stamp - previous_use[1] <= window_ms
            ):
                contagion[(glyph, previous_use[0], sender_key)] += 1
            last_use[glyph] = (sender_key, stamp)
        day_emoji[day] += 1
        if latest is None or stamp > latest[0]:
            latest = (stamp, sender_key, sequence[0], text[:40])

    if not emoji_counts:
        return None

    # ---- 个人画像
    people: List[Dict[str, Any]] = []
    for sender_key, counter in per.items():
        sender = identity.senders.get(sender_key)
        if sender is None:
            continue
        total = sum(counter.values())
        top = counter.most_common(opt.person_top)
        people.append(
            {
                "name": sender.display_name,
                "uin": sender.uin or "",
                "n": total,
                "top": [[glyph, count] for glyph, count in top],
                "share": round(top[0][1] / max(total, 1) * 100, 1) if top else 0,
                "msgShare": round(total / max(msgs_by[sender_key], 1) * 100, 1),
                "night": round(night_by[sender_key] / max(total, 1) * 100, 1),
            }
        )
    people.sort(key=lambda row: -row["n"])

    # ---- 独占 / 只出现一次 / 新表情
    solo: List[Dict[str, Any]] = []
    for glyph, count in emoji_counts.items():
        users = who[glyph]
        if len(users) == 1 and count >= opt.solo_min_count:
            solo.append(
                {"e": glyph, "n": count, "who": identity.name_of(next(iter(users)))}
            )
    solo.sort(key=lambda row: (-row["n"], row["e"]))
    solo_count = len(solo)

    once: List[Dict[str, Any]] = [
        {"e": glyph, "d": day_meta[_day_index(first_seen[glyph])][1]}
        for glyph, count in emoji_counts.items()
        if count == 1
    ]
    once.sort(key=lambda row: row["d"])

    fresh_rows: List[Tuple[str, int, int]] = []
    for glyph, count in emoji_counts.items():
        day = _day_index(first_seen[glyph])
        if day_meta.get(day) is None:
            date_value = _EPOCH_DATE + timedelta(days=day)
            day_meta[day] = (date_value.month, date_value.strftime("%m-%d"))
        if day_meta[day][0] >= opt.fresh_from_month and count >= 2:
            fresh_rows.append((glyph, day, count))
    fresh_rows.sort(key=lambda row: row[1])
    fresh = [
        {"e": glyph, "d": day_meta[day][1], "n": count}
        for glyph, day, count in fresh_rows[: opt.fresh_top]
    ]

    # ---- 年度表情（第二遍：只对含该字形的消息重新切簇）
    champion_glyph = emoji_counts.most_common(1)[0][0]
    champion_count = emoji_counts[champion_glyph]
    champion_day: Counter = Counter()
    lead = champion_glyph[0]
    for message in messages:
        text = message.text
        if not text or lead not in text:
            continue
        for cluster, _kind in clusters(text):
            if norm(cluster) == champion_glyph:
                champion_day[_day_index(message.timestamp_ms)] += 1

    # ---- 逐日丝带（长度 = 起止天数，含首尾）
    low = start_ms or ts_min
    high = end_ms or ts_max
    start_day = _day_index(low)
    end_day = _day_index(high)
    span = end_day - start_day + 1 if end_day >= start_day else 0
    ribbon_day = [day_emoji.get(start_day + step, 0) for step in range(span)]
    ribbon_msgs = [day_all.get(start_day + step, 0) for step in range(span)]
    ribbon_density = [
        round(ribbon_day[index] / ribbon_msgs[index] * 100, 1) if ribbon_msgs[index] else 0
        for index in range(span)
    ]

    # ---- 极端值
    if day_emoji:
        peak_day, peak_count = max(day_emoji.items(), key=lambda item: item[1])
    else:  # pragma: no cover - emoji_counts 非空时 day_emoji 必然非空
        peak_day, peak_count = start_day, 0
    if day_meta.get(peak_day) is None:
        date_value = _EPOCH_DATE + timedelta(days=peak_day)
        day_meta[peak_day] = (date_value.month, date_value.strftime("%m-%d"))
    best = 0
    current = 0
    for step in range(span):
        if day_emoji.get(start_day + step, 0) > 0:
            current += 1
            if current > best:
                best = current
        else:
            current = 0
    if latest is not None:
        latest_day = _day_index(latest[0])
        latest_local = latest[0] // 1000 + SHANGHAI_OFFSET_SECONDS
        latest_stamp = "%s %02d:%02d" % (
            day_meta.setdefault(
                latest_day,
                (
                    (_EPOCH_DATE + timedelta(days=latest_day)).month,
                    (_EPOCH_DATE + timedelta(days=latest_day)).strftime("%m-%d"),
                ),
            )[1],
            (latest_local // 3_600) % 24,
            (latest_local // 60) % 60,
        )
        latest_payload = {
            "t": latest_stamp,
            "who": identity.name_of(latest[1]),
            "e": latest[2],
            "text": latest[3],
        }
    else:  # pragma: no cover - emoji_counts 非空时 latest 必然有值
        latest_payload = {"t": "", "who": "", "e": "", "text": ""}

    days = round((high - low) / _MS_PER_DAY, 1) or 1

    # ---- 每类的代表字形
    cat_top_counts: Dict[str, Counter] = {name: Counter() for name in CAT_ORDER}
    for glyph, count in emoji_counts.items():
        cat_top_counts[cat_of(glyph)][glyph] = count

    # ---- 多表情
    repeat_top = [
        [
            joined,
            count,
            [
                [identity.name_of(sender_key), name_count]
                for sender_key, name_count in repeat_by[joined].most_common(_MULTI_NAMES)
            ],
        ]
        for joined, count in repeat.most_common(opt.multi_top)
    ]
    mix_top = [
        [
            joined,
            count,
            [
                [identity.name_of(sender_key), name_count]
                for sender_key, name_count in mix_by[joined].most_common(_MULTI_NAMES)
            ],
        ]
        for joined, count in mix.most_common(opt.multi_top)
    ]

    # ---- 表情浓度榜（只在发言量前 _FLAT_POOL 的人里排）
    flat: List[Dict[str, Any]] = []
    for sender_key, count in msgs_by.most_common(_FLAT_POOL):
        sender = identity.senders.get(sender_key)
        if sender is None:
            continue
        flat.append(
            {
                "name": sender.display_name,
                "msgs": count,
                "emoji": emoji_by[sender_key],
                "pct": round(emoji_by[sender_key] / max(count, 1) * 100, 1),
            }
        )
    flat.sort(key=lambda row: (row["pct"], -row["msgs"]), reverse=True)
    flat = flat[: opt.flat_top]

    # ---- 传染链
    contagion_rows: List[Dict[str, Any]] = []
    seen_pairs: set = set()
    for (glyph, source_key, target_key), count in contagion.most_common(_CONTAGION_POOL):
        if count < 2 or source_key == target_key:
            continue
        pair = (source_key, target_key)
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        contagion_rows.append(
            {
                "e": glyph,
                "from": identity.name_of(source_key),
                "to": identity.name_of(target_key),
                "n": count,
            }
        )
        if len(contagion_rows) >= opt.contagion_top:
            break

    # ---- 四维人格（只给前 persona_top 个人）
    shares = sorted(row["msgShare"] for row in people) or [0]
    median_share = shares[len(shares) // 2]
    for row in people[: opt.persona_top]:
        top_total = sum(count for _glyph, count in row["top"])
        face_total = sum(
            count for glyph, count in row["top"] if cat_of(glyph) in FACE_CATS
        )
        row["persona"] = {
            "dense": row["msgShare"] >= median_share,
            "single": row["share"] >= 45,
            "night": row["night"] >= 45,
            "emo": face_total / max(top_total, 1) >= 0.5,
        }

    # ---- 年度表情的「用最多的人」
    champion_users = sorted(
        ((identity.name_of(sender_key), per[sender_key][champion_glyph]) for sender_key in who[champion_glyph]),
        key=lambda item: (-item[1], item[0]),
    )[: opt.champion_users]

    champion_series = [
        champion_day.get(start_day + step, 0) for step in range(span)
    ]

    return {
        "overview": {
            "occ": sum(emoji_counts.values()),
            "msgs": emoji_msgs,
            "pct": round(emoji_msgs / max(kept_count, 1) * 100, 2),
            "distinct": len(emoji_counts),
            "people": len(people),
            "all": [
                [glyph, count, len(who[glyph])]
                for glyph, count in emoji_counts.most_common(opt.top_glyphs)
            ],
        },
        "byHour": by_hour,
        "byMonth": by_month,
        "byWeek": by_week,
        "monthMsgs": month_msgs,
        "monthEmoji": month_emoji,
        "heat": heat,
        "hTop": [_top1(counter) for counter in hour_top],
        "mTop": [_top1(counter) for counter in month_top],
        "wTop": [_top1(counter) for counter in week_top],
        "weekNames": list(WEEK_NAMES),
        "cats": {name: cat_counts.get(name, 0) for name in CAT_ORDER},
        "catTop": {
            name: [[glyph, count] for glyph, count in cat_top_counts[name].most_common(opt.cat_top)]
            for name in CAT_ORDER
        },
        "multi": {
            "msgs": sum(repeat.values()) + sum(mix.values()),
            "repeatCount": sum(repeat.values()),
            "mixCount": sum(mix.values()),
            "repeatTop": repeat_top,
            "mixTop": mix_top,
            "peopleTop": [
                [identity.name_of(sender_key), count]
                for sender_key, count in multi_by.most_common(opt.person_top)
            ],
            "repeatPeople": [
                [identity.name_of(sender_key), count]
                for sender_key, count in repeat_by_key.most_common(_SPLIT_PEOPLE_TOP)
            ],
            "mixPeople": [
                [identity.name_of(sender_key), count]
                for sender_key, count in mix_by_key.most_common(_SPLIT_PEOPLE_TOP)
            ],
        },
        "bare": {
            "total": sum(bare.values()),
            "people": len(bare_by),
            "items": [[glyph, count] for glyph, count in bare.most_common(opt.bare_top)],
            "top": [
                [identity.name_of(sender_key), count]
                for sender_key, count in bare_by.most_common(opt.person_top)
            ],
        },
        "solo": {
            "solo": solo[: opt.solo_top],
            "soloCount": solo_count,
            "onceCount": len(once),
            "once": once,
            "fresh": fresh,
        },
        "contagion": contagion_rows,
        "champion": {
            "e": champion_glyph,
            "n": champion_count,
            "p": len(who[champion_glyph]),
            "first": day_meta[_day_index(first_seen[champion_glyph])][1],
            "last": day_meta[_day_index(last_seen[champion_glyph])][1],
            "users": [{"name": name, "n": count} for name, count in champion_users],
            "series": champion_series,
            "perDay": round(champion_count / days, 2),
            "every": int(kept_count / max(champion_count, 1)),
        },
        "ribbon": {
            "day": ribbon_day,
            "msgs": ribbon_msgs,
            "density": ribbon_density,
        },
        "people": people,
        "flat": flat,
        "extremes": {
            "latest": latest_payload,
            "peakDay": {"d": day_meta[peak_day][1], "n": peak_count},
            "streak": best,
            "quiet": {"n": sum(1 for value in ribbon_day if value == 0)},
        },
    }


__all__ = [
    "BW",
    "CAT",
    "CAT_ORDER",
    "EMOJI_BASE",
    "EmojiOptions",
    "FLAG_OK",
    "KEYCAP",
    "RANGES",
    "REGIONAL",
    "SKIN",
    "VS",
    "WEEK_NAMES",
    "cat_of",
    "clusters",
    "is_emoji_base",
    "mine_emoji",
    "norm",
]
