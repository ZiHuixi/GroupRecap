# -*- coding: utf-8 -*-
"""G 话题语义（9 项）。"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from ..people import write_people, write_unavailable

from ..context import (
    InsightContext,
    _month_of_day,
    cloud_payload,
    compare_payload,
    day_label,
    day_start_ms,
    date_label,
    dist_payload,
    domain_of,
    fmt_num,
    is_question,
    keyed_rows,
    median,
    pairs_payload,
    ratio,
    record_payload,
    register_item,
    sample_min,
    series_payload,
    stat_payload,
)

from ..projection import best_of, hand, own_indices, own_messages, text_index

#: 话题突增：某词某天条数偏离日均多少个标准差。
SURGE_Z = 4.0

#: 话题突增：这个词总量至少这么多才参与。
SURGE_MIN_TOTAL = 30

#: 共现：同条出现次数少于这个不算一对。
COOCCUR_MIN = 15

#: 共现：只看前这么多词，否则 O(n²) 会爆。
COOCCUR_TOP = 300

#: 话题迁移：每月取前多少个词。
MIGRATION_TOP = 300

#: 个人版话题突增：同一个词至少出现这么多次才参与（群级门槛 30 对个人太高）。
SURGE_PERSON_MIN = 3

#: 个人版话题突增：偏离他自己的日均多少标准差算「刷起来」。
SURGE_PERSON_Z = 2.0

#: 个人版共现：同一条消息里一起出现至少这么多次才算一对（群级 15 同理）。
COOCCUR_PERSON_MIN = 2

#: 个人版话题迁移：每月取前多少个词算 Jaccard。
MIGRATION_PERSON_TOP = 30

#: 个人版话题迁移：至少要跨这么多个月才有「迁移」可言（同时也是 n 列的口径）。
MIGRATION_MIN_MONTHS = 2

#: 个人版情绪：正负词合计至少命中这么多次，占比才有意义。
SENTIMENT_MIN_HITS = 5


#: 情绪：自建词表（正面 / 负面各 40 个）。
POSITIVE_WORDS = frozenset(
    "开心 高兴 快乐 喜欢 爱 好棒 厉害 牛 强 赞 完美 优秀 满意 舒服 幸福 期待 惊喜 可爱 好看 好听 "
    "好玩 有趣 感动 温暖 贴心 靠谱 给力 太强 无敌 美滋滋 爽 治愈 好评 支持 加油 谢谢 感谢 辛苦 不错".split()
)
NEGATIVE_WORDS = frozenset(
    "难过 伤心 生气 烦 累 崩 破防 无语 恶心 讨厌 难受 焦虑 压力 绝望 摆烂 躺平 麻了 完了 糟糕 失败 "
    "垃圾 坑 烂 差 惨 哭死 想哭 心累 头疼 折磨 抑郁 沮丧 失望 遗憾 抱怨 吐槽 疯了 吐了 烦躁 委屈".split()
)

#: 链接内容类型（按域名归类）。
LINK_TYPES = (
    ("视频", ("bilibili", "b23.tv", "youtube", "youtu.be", "douyin", "iesdouyin", "vimeo", "ixigua")),
    ("代码仓库", ("github", "gitee", "gitlab", "stackoverflow")),
    ("文章/问答", ("zhihu", "juejin", "csdn", "cnblogs", "medium", "sspai", "weixin", "mp.weixin")),
    ("社交", ("weibo", "xiaohongshu", "xhslink", "tieba", "douban", "twitter", "x.com")),
    ("音乐", ("music.163", "y.qq.com", "qqmusic", "spotify")),
    ("购物", ("taobao", "tmall", "jd.com", "pinduoduo")),
    ("文档/网盘", ("pan.baidu", "docs.qq", "shimo", "notion", "yuque")),
    ("游戏", ("steam", "nga", "miyoushe", "hoyolab")),
)


def _link_type(url: str) -> str:
    host = domain_of(url)
    if not host:
        return ""
    for name, hints in LINK_TYPES:
        for hint in hints:
            if hint in host:
                return name
    return "其他"


def _monthly_words(ctx: InsightContext) -> Dict[int, Counter]:
    """每个月的词频。"""

    by_month: Dict[int, Counter] = defaultdict(Counter)
    tokens = ctx.tokens
    if not tokens:
        return {}
    for index, day in enumerate(ctx.days):
        if index >= len(tokens):
            continue
        month = _month_of_day(day)
        for token in tokens[index]:
            if len(token) >= 2:
                by_month[month][token] += 1
    return by_month


@register_item("topic.surge", layer="mining")
def _surge(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """哪个词某天突然被刷起来。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_surge(ctx, key), unit="条")

    tokens = ctx.tokens
    if not tokens:
        return None
    daily: Dict[str, Counter] = defaultdict(Counter)
    totals: Counter = Counter()
    for index, day in enumerate(ctx.days):
        if index >= len(tokens):
            continue
        for token in tokens[index]:
            if len(token) >= 2:
                daily[token][day] += 1
                totals[token] += 1
    candidates = [word for word, value in totals.items() if value >= ctx.param('threshold.topic.surge_min_total')]
    best_z = 0.0
    best_word = ""
    best_day = 0
    best_count = 0
    rows: List[Dict[str, Any]] = []
    for word in candidates:
        series = daily[word]
        values = [float(series.get(day, 0)) for day in range(ctx.start_day, ctx.end_day + 1)]
        if not values:
            continue
        mean = sum(values) / len(values)
        variance = sum((value - mean) ** 2 for value in values) / len(values)
        deviation = variance ** 0.5
        if deviation <= 0:
            continue
        peak = max(values)
        z = (peak - mean) / deviation
        if z < ctx.param('threshold.topic.surge_z'):
            continue
        day = ctx.start_day + values.index(peak)
        rows.append(
            {
                "key": word,
                "label": word,
                "value": round(z, 2),
                "display": "%s 那天 %d 次（z=%.1f）" % (date_label(day), int(peak), z),
                "word": word,
                "day": date_label(day),
                "count": int(peak),
                "ts": day_start_ms(day),
            }
        )
        if z > best_z:
            best_z = z
            best_word = word
            best_day = day
            best_count = int(peak)
    if not rows:
        return None
    #: 这一项是**纪录**（规范里是「纪录」原语）：只报最猛的那一次突增。
    #: 其余突增过的词留在 note 里给出总数，不占卡片位置。
    note = "总量 ≥%d 次的词里，某天条数偏离日均 ≥%.1f 个标准差算突增；共 %d 个词突增过" % (
        ctx.param('threshold.topic.surge_min_total'),
        ctx.param('threshold.topic.surge_z'),
        len(rows),
    )
    return record_payload(
        best_count,
        "%s 那天 %d 次（z=%.1f）" % (date_label(best_day), best_count, best_z),
        ts=day_start_ms(best_day),
        text=best_word,
        unit="次",
        note=note,
    )


@register_item("topic.question", layer="stats", attach=True, native=True)
def _question(ctx: InsightContext, out) -> None:
    """谁最爱提问。"""

    asked: Counter = Counter()
    for index, msg in enumerate(ctx.messages):
        key = ctx.keys[index]
        if key and is_question(msg.text):
            asked[key] += 1
    if not asked:
        write_unavailable(ctx, out)
        return
    floor = max(3, sample_min(ctx) // 2)
    ctx.declare_floor(floor)
    scored = {key: value for key, value in asked.items() if value >= floor}
    if not scored:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, scored, unit="次", min_n=floor, n_of=lambda key: asked.get(key, 0))
    note = "提问 = 含问号，或以句首/句尾疑问词开头结尾（只数问号会漏掉大部分）；全群 %d 条提问" % sum(asked.values())
    out.facts("main", note=note, total=sum(asked.values()))


@register_item("topic.answerRate", layer="stats")
def _answer_rate(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """提问之后多久有人接。"""

    window = 600_000
    asks = 0
    answered = 0
    delays: List[float] = []
    for index, msg in enumerate(ctx.messages):
        if not is_question(msg.text):
            continue
        asks += 1
        cursor = index + 1
        while cursor < ctx.n and ctx.ts[cursor] - msg.timestamp_ms <= window:
            if ctx.keys[cursor] and ctx.keys[cursor] != ctx.keys[index]:
                answered += 1
                delays.append((ctx.ts[cursor] - msg.timestamp_ms) / 1000.0)
                break
            cursor += 1
    if not asks:
        return None
    rate = ratio(answered, asks)
    note = "提问后 10 分钟内有人开口算被回答；共 %d 个提问，%d 个被回答" % (asks, answered)
    return stat_payload(
        round(rate * 100.0, 1),
        "%.1f%%" % (rate * 100.0),
        unit="%",
        note=note,
        detail=[
            {"label": "提问数", "value": asks, "display": "%d 个" % asks},
            {"label": "被回答", "value": answered, "display": "%d 个" % answered},
            {"label": "首次回应中位", "value": round(median(delays), 1) if delays else 0, "display": "%.0f 秒" % median(delays) if delays else "—"},
        ],
    )


@register_item("topic.proper", layer="mining")
def _proper(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """词典里没有但出现很多的词。"""

    if not ctx.word_freq:
        return None
    known = ctx.known_words
    items: List[Tuple[str, int]] = []
    for word, value in ctx.word_freq.items():
        if len(word) < 2:
            continue
        if known is not None and word in known:
            continue
        items.append((word, value))
    if not items:
        return None
    items.sort(key=lambda kv: (-kv[1], kv[0]))
    rows = [
        {
            "rank": index + 1,
            "word": word,
            "label": word,
            "value": value,
            "display": fmt_num(value, " 次"),
        }
        for index, (word, value) in enumerate(items)
    ]
    note = "分词词典里没有、但出现 ≥2 次的高频词：%d 个（人名 / 梗 / 黑话都在这一类）" % len(items)
    return cloud_payload(rows, note=note)


@register_item("topic.cooccur", layer="mining")
def _cooccur(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """哪两个词总是同时出现。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_cooccur(ctx, key), unit="次")

    tokens = ctx.tokens
    if not tokens:
        return None
    top = [word for word, _value in sorted(ctx.word_freq.items(), key=lambda kv: (-kv[1], kv[0]))[:ctx.param('threshold.topic.cooccur_top')]]
    if len(top) < 10:
        return None
    allowed = set(top)
    pair_counts: Counter = Counter()
    word_counts: Counter = Counter()
    for index in range(min(len(tokens), ctx.n)):
        words = sorted({token for token in tokens[index] if token in allowed})
        if len(words) < 2:
            continue
        for word in words:
            word_counts[word] += 1
        for left_index in range(len(words)):
            for right_index in range(left_index + 1, len(words)):
                pair_counts[(words[left_index], words[right_index])] += 1
    total = sum(1 for index in range(min(len(tokens), ctx.n)) if len({token for token in tokens[index] if token in allowed}) >= 2)
    if not pair_counts:
        return None
    rows: List[Dict[str, Any]] = []
    for (left, right), value in pair_counts.items():
        if value < ctx.param('threshold.topic.cooccur_min'):
            continue
        #: PMI：log2(P(a,b) / (P(a)·P(b)))；共现越独特，值越大。
        probability = ratio(value, total or 1)
        left_share = ratio(word_counts.get(left, 0), total or 1)
        right_share = ratio(word_counts.get(right, 0), total or 1)
        if left_share <= 0 or right_share <= 0:
            continue
        pmi = math.log(probability / (left_share * right_share), 2)
        rows.append(
            {
                "from": left,
                "fromName": left,
                "to": right,
                "toName": right,
                "value": round(pmi, 2),
                "display": "%s + %s（%d 次，PMI %.1f）" % (left, right, value, pmi),
                "count": value,
            }
        )
    if not rows:
        return None
    rows.sort(key=lambda row: (-row["value"], row["from"]))
    rows = rows
    for index, row in enumerate(rows):
        row["rank"] = index + 1
    note = "只看前 %d 个高频词，同一条消息里一起出现 ≥%d 次才算一对" % (ctx.param('threshold.topic.cooccur_top'), ctx.param('threshold.topic.cooccur_min'))
    return pairs_payload(rows, unit="PMI", note=note)


@register_item("topic.migration", layer="mining")
def _migration(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """上个月聊的词这个月还在不在。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_migration(ctx, key), unit="", fmt=lambda value: "留存 %.0f%%" % (value * 100.0), min_n=ctx.param('threshold.topic.migration_min_months'))

    by_month = _monthly_words(ctx)
    if len(by_month) < 2:
        return None
    months = sorted(by_month)
    rows: List[Dict[str, Any]] = []
    for index in range(1, len(months)):
        previous = months[index - 1]
        current = months[index]
        before = {word for word, _value in by_month[previous].most_common(ctx.param('threshold.topic.migration_top'))}
        after = {word for word, _value in by_month[current].most_common(ctx.param('threshold.topic.migration_top'))}
        if not before or not after:
            continue
        shared = len(before & after)
        union = len(before | after)
        jaccard = ratio(shared, union)
        rows.append(
            {
                "from": "%02d 月" % previous,
                "fromName": "%02d 月" % previous,
                "to": "%02d 月" % current,
                "toName": "%02d 月" % current,
                "value": round(jaccard, 3),
                "display": "%.2f（%d 个词留下、%d 个新词）" % (jaccard, shared, union - shared),
                "shared": shared,
                "fresh": union - shared,
            }
        )
    if not rows:
        return None
    #: 这一项是**对比**：只看最近的一次月度迁移（上个月 vs 这个月）画两根柱子。
    #: 全年的逐月明细不丢，挂在 payload["transitions"] 上，模板要画趋势线时取它。
    latest = rows[-1]
    previous_row = rows[-2] if len(rows) >= 2 else None
    left = {
        "label": latest["from"],
        "value": latest["shared"],
        "display": "%d 个词留下" % latest["shared"],
    }
    right = {
        "label": latest["to"],
        "value": latest["fresh"],
        "display": "%d 个新词" % latest["fresh"],
    }
    delta = "上个月的高频词这个月还留下 %.0f%%（相似度 %.2f）" % (
        latest["value"] * 100.0,
        latest["value"],
    )
    if previous_row is not None:
        delta += "；上一次迁移（%s → %s）是 %.2f" % (
            previous_row["from"],
            previous_row["to"],
            previous_row["value"],
        )
    note = "相邻两个月的 top %d 词集合 Jaccard 相似度；这里画的是最近一次迁移，越高说明话题越稳定" % ctx.param('threshold.topic.migration_top')
    payload = compare_payload(left, right, unit="个词", note=note, delta=delta)
    payload["transitions"] = rows
    return payload


@register_item("topic.sentiment", layer="mining")
def _sentiment(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """按月看整体情绪正负变化。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_sentiment(ctx, key), unit="", fmt=lambda value: "正词 %.0f%%" % (value * 100.0), min_n=ctx.param('threshold.topic.sentiment_min_hits'))

    tokens = ctx.tokens
    if not tokens:
        return None
    by_month: Dict[int, List[int]] = defaultdict(lambda: [0, 0])
    for index, day in enumerate(ctx.days):
        if index >= len(tokens):
            continue
        positive = sum(1 for token in tokens[index] if token in POSITIVE_WORDS)
        negative = sum(1 for token in tokens[index] if token in NEGATIVE_WORDS)
        if positive or negative:
            bucket = by_month[_month_of_day(day)]
            bucket[0] += positive
            bucket[1] += negative
    if not by_month:
        return None
    points: List[Dict[str, Any]] = []
    for month, (positive, negative) in sorted(by_month.items()):
        total = positive + negative
        share = ratio(positive, total) if total else 0.0
        points.append(
            {
                "x": "%02d 月" % month,
                "y": round(share * 100.0, 2),
                "label": "%d 正 / %d 负" % (positive, negative),
            }
        )
    note = "自建 40 正 + 40 负词表，按月算正面词占比；只统计命中词的消息"
    return series_payload(points, unit="%", note=note, axis="x")


@register_item("topic.linkType", layer="stats")
def _link_type_item(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """分享的链接是视频/文章/代码仓库。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_link_type(ctx, key), unit="条")

    counts: Counter = Counter()
    for msg in ctx.messages:
        name = _link_type(msg.card_url)
        if name:
            counts[name] += 1
    for msg in ctx.messages:
        for resource in msg.resources:
            name = _link_type(resource.url)
            if name:
                counts[name] += 1
    if not counts:
        return None
    total = sum(counts.values())
    bins = [
        {
            "label": name,
            "value": value,
            "display": "%d 条 · %.1f%%" % (value, ratio(value, total) * 100.0),
        }
        for name, value in counts.most_common()
    ]
    note = "按域名归类链接内容：共 %d 条链接" % total
    return dist_payload(bins, unit="条", note=note)


@register_item("topic.cluster", layer="mining")
def _cluster(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """把消息按话题自动聚成几堆。"""

    tokens = ctx.tokens
    if not tokens:
        return None
    top = [word for word, _value in sorted(ctx.word_freq.items(), key=lambda kv: (-kv[1], kv[0]))[:ctx.param('threshold.topic.cooccur_top')]]
    if len(top) < 20:
        return None
    allowed = set(top)
    #: 每个词当成一个节点，同条出现的词对连边（权重 = 共现次数）。
    edges: Counter = Counter()
    word_counts: Counter = Counter()
    for index in range(min(len(tokens), ctx.n)):
        words = sorted({token for token in tokens[index] if token in allowed})
        if len(words) < 2:
            continue
        for word in words:
            word_counts[word] += 1
        for left_index in range(len(words)):
            for right_index in range(left_index + 1, len(words)):
                edges[(words[left_index], words[right_index])] += 1
    strong = {pair: value for pair, value in edges.items() if value >= 8}
    if not strong:
        return None
    nodes = [
        {"id": word, "label": word, "value": value}
        for word, value in word_counts.most_common()
    ]
    keep = {node["id"] for node in nodes}
    rows = [
        {"source": left, "target": right, "value": value}
        for (left, right), value in sorted(strong.items(), key=lambda kv: -kv[1])
        if left in keep and right in keep
    ]
    if not rows:
        return None
    note = "前 %d 高频词里同条共现 ≥8 次的词对构成话题网络；节点取出现最多的 40 个词" % ctx.param('threshold.topic.cooccur_top')
    return {"prim": "graph", "nodes": nodes, "edges": rows, "note": note}


#: 个人版投影用的小工具（topic 五项）。口径与 spec §4.4 一致：个人格 = 一个可排序
#: 标量 + 一句短标签 + 少量标识，向量本身不进台账。


def _own_surge(ctx: InsightContext, key: str) -> Optional[Tuple[Any, str, Optional[Dict[str, Any]], int]]:
    """他自己哪个词哪天突然被刷起来。"""

    indices = own_indices(ctx, key)
    if not indices:
        return None
    daily: Dict[str, Counter] = defaultdict(Counter)
    for day, tokens in _own_token_rows(ctx, key):
        for token in tokens:
            if len(token) >= 2:
                daily[token][day] += 1
    best: Optional[Tuple[float, int, str, int]] = None
    first_day = min(ctx.days[index] for index in indices)
    last_day = max(ctx.days[index] for index in indices)
    span = range(first_day, last_day + 1)
    for word, series in daily.items():
        values = [float(series.get(day, 0)) for day in span]
        peak = max(values)
        if peak < ctx.param('threshold.topic.surge_person_min'):
            continue
        mean = sum(values) / len(values)
        variance = sum((value - mean) ** 2 for value in values) / len(values)
        deviation = variance ** 0.5
        z = (peak - mean) / deviation if deviation > 0 else 0.0
        if best is None or (z, peak) > (best[0], best[3]):
            best = (z, first_day + values.index(peak), word, int(peak))
    if best is None:
        return None
    z, day, word, peak = best
    return (
        float(peak),
        "「%s」%s 那天 %d 次（z=%.1f）" % (word, date_label(day), peak, z),
        {"word": word, "day": date_label(day), "z": round(z, 2)},
        peak,
    )


def _own_token_rows(ctx: InsightContext, key: str) -> List[Tuple[int, List[str]]]:
    """这个人有正文的那些消息：(天, tokens)。"""

    indices = text_index(ctx)
    if indices is None:
        return []
    tokens = ctx.tokens or []
    owned = set(own_indices(ctx, key))
    return [(ctx.days[index], tokens[position]) for position, index in enumerate(indices) if index in owned]


def _own_cooccur(ctx: InsightContext, key: str) -> Optional[Tuple[Any, str, Optional[Dict[str, Any]], int]]:
    """他自己哪两个词总是同时出现。"""

    rows = _own_token_rows(ctx, key)
    if not rows:
        return None
    counts: Counter = Counter()
    for _day, tokens in rows:
        words = sorted(set(tokens))
        for left in range(len(words)):
            for right in range(left + 1, len(words)):
                counts[(words[left], words[right])] += 1
    if not counts:
        return None
    (left, right), value = min(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    if value < ctx.param('threshold.topic.cooccur_person_min'):
        return None
    return (
        int(value),
        "「%s + %s」同条 %d 次" % (left, right, value),
        {"left": left, "right": right, "pairs": len(counts)},
        int(value),
    )


def _own_migration(ctx: InsightContext, key: str) -> Optional[Tuple[Any, str, Optional[Dict[str, Any]], int]]:
    """他自己的高频词上个月到这个月还留下多少。"""

    by_month: Dict[int, Counter] = defaultdict(Counter)
    for day, tokens in _own_token_rows(ctx, key):
        month = _month_of_day(day)
        for token in tokens:
            if len(token) >= 2:
                by_month[month][token] += 1
    months = sorted(by_month)
    if not months:
        return None
    #: 只跨了一个月的人照样要把 n 交上去（`n` 记的是「有词的月份数」）：
    #: 值算不出来就交 None，让 `hand` 按门槛把它置空 —— 如果在这里直接
    #: return None，`n` 会退化成「没样本 = 0」，跟真实的 1 个月对不上。
    if len(months) < ctx.param('threshold.topic.migration_min_months'):
        return (None, None, None, len(months))
    previous = months[-2]
    current = months[-1]
    before = {word for word, _value in by_month[previous].most_common(ctx.param('threshold.topic.migration_person_top'))}
    after = {word for word, _value in by_month[current].most_common(ctx.param('threshold.topic.migration_person_top'))}
    if not before or not after:
        return None
    shared = len(before & after)
    union = len(before | after)
    jaccard = ratio(shared, union)
    return (
        round(jaccard, 3),
        "%02d 月 → %02d 月 留存 %.0f%%（%d 个词）" % (previous, current, jaccard * 100.0, shared),
        {"months": len(months), "shared": shared, "fresh": union - shared},
        len(months),
    )


def _own_sentiment(ctx: InsightContext, key: str) -> Optional[Tuple[Any, str, Optional[Dict[str, Any]], int]]:
    """他自己说话时正负词的占比。"""

    positive = 0
    negative = 0
    for _day, tokens in _own_token_rows(ctx, key):
        for token in tokens:
            if token in POSITIVE_WORDS:
                positive += 1
            elif token in NEGATIVE_WORDS:
                negative += 1
    hits = positive + negative
    if not hits:
        return None
    #: 命中 1 次的人也要如实交 n=1（不是 0）：「没样本」和「样本不够」是两件事，
    #: 个人页上 null 的 n 必须能对上真实样本量（spec §3.2 不变量②）。
    share = ratio(positive, hits)
    return (
        round(share, 4),
        "%d 正 / %d 负" % (positive, negative),
        {"positive": positive, "negative": negative},
        hits,
    )


def _own_link_type(ctx: InsightContext, key: str) -> Optional[Tuple[Any, str, Optional[Dict[str, Any]], int]]:
    """他分享出去的链接都是什么内容。"""

    counts: Counter = Counter()
    for msg in own_messages(ctx, key):
        name = _link_type(msg.card_url)
        if name:
            counts[name] += 1
        for resource in msg.resources:
            name = _link_type(resource.url)
            if name:
                counts[name] += 1
    if not counts:
        return None
    label, value = best_of(counts)
    total = sum(counts.values())
    return (
        int(value),
        "%s %d 条（共 %d 条链接）" % (label, value, total),
        {"type": label, "total": total, "kinds": len(counts)},
        int(value),
    )
