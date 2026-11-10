# -*- coding: utf-8 -*-
"""G 话题语义（9 项）。"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from ..people import write_people, write_projection

from ..context import (
    InsightContext,
    date_label,
    domain_of,
    is_question,
    median,
    ratio,
    register_item,
    sample_min,
)

from ..projection import best_of, own_indices, own_messages, text_index, aligned_tokens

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


def _monthly_words(ctx):
    by_month = defaultdict(Counter)
    for index, _text, tokens in aligned_tokens(ctx):
        by_month[date_label(ctx.days[index])[:7]].update(token for token in tokens if len(token) >= 2)
    return by_month


@register_item("topic.surge", layer="mining", native=True)
def _surge(ctx, out):
    write_projection(ctx, out, lambda key: _own_surge(ctx, key), unit="条")
    daily, totals = defaultdict(Counter), Counter()
    for index, _text, tokens in aligned_tokens(ctx):
        for token in tokens:
            if len(token) >= 2:
                daily[token][ctx.days[index]] += 1
                totals[token] += 1
    candidates = []
    for word, count in totals.items():
        if count < ctx.param("threshold.topic.surge_min_total"):
            continue
        values = [daily[word][day] for day in range(ctx.start_day, ctx.end_day+1)]
        if not values:
            continue
        mean = sum(values)/len(values)
        deviation = (sum((value-mean)**2 for value in values)/len(values))**.5
        if not deviation:
            continue
        peak = max(values)
        z = (peak-mean)/deviation
        if z >= ctx.param("threshold.topic.surge_z"):
            candidates.append({"word": word, "day": date_label(ctx.start_day+values.index(peak)),
                               "count": peak, "z": z, "mean": mean, "deviation": deviation, "total": count})
    if candidates:
        best = max(candidates, key=lambda row: row["z"])
        out.group("main", ".", v=best["count"], x={"text": best["word"], "day": best["day"], "z": best["z"]})
        out.facts("main", note="总量 ≥%d 次的词里，单日偏离日均 ≥%.1f 个标准差算突增；共 %d 个词突增过" %
                  (ctx.param("threshold.topic.surge_min_total"), ctx.param("threshold.topic.surge_z"), len(candidates)), candidates=candidates)


@register_item("topic.question", layer="stats", attach=True, native=True)
def _question(ctx, out):
    asked = Counter(ctx.keys[index] for index, message in enumerate(ctx.messages) if ctx.keys[index] and is_question(message.text))
    floor = max(3, sample_min(ctx)//2)
    write_people(ctx, out, dict(asked), unit="次", min_n=floor, n_of=lambda key: asked[key])
    out.facts("main", note="提问 = 含问号，或以句首/句尾疑问词开头结尾（只数问号会漏掉大部分）；全群 %d 条提问" % sum(asked.values()), total=sum(asked.values()))


@register_item("topic.answerRate", layer="stats", native=True)
def _answer_rate(ctx, out):
    asks, answered, delays = 0, 0, []
    for index, message in enumerate(ctx.messages):
        if not is_question(message.text):
            continue
        asks += 1
        for cursor in range(index+1, ctx.n):
            gap = ctx.ts[cursor]-message.timestamp_ms
            if gap > 600_000:
                break
            if ctx.keys[cursor] and ctx.keys[cursor] != ctx.keys[index]:
                answered += 1
                delays.append(gap/1000)
                break
    if not asks:
        return
    out.group("main", ".", v=round(answered/asks*100, 1), n=asks)
    out.detail("main", "asks", v=asks, x={"label": "提问数"})
    out.detail("main", "answered", v=answered, x={"label": "被回答"})
    if delays:
        out.detail("main", "medianDelay", v=round(median(delays), 1), n=len(delays), x={"label": "首次回应中位"})
    else:
        out.detail("main", "medianDelay", n=0, state="not_applicable", x={"label": "首次回应中位"})
    out.facts("main", note="提问后 10 分钟内有人开口算被回答；共 %d 个提问，%d 个被回答" % (asks, answered), delaysSeconds=delays)


@register_item("topic.proper", layer="mining", native=True)
def _proper(ctx, out):
    items = {word: count for word, count in (ctx.word_freq or {}).items()
             if len(word) >= 2 and (ctx.known_words is None or word not in ctx.known_words)}
    for word, count in items.items():
        out.group("main", word, v=count)
    if items:
        out.facts("main", note="分词词典里没有的高频词：%d 个（人名 / 梗 / 黑话都在这一类）" % len(items))


def _cooccurrences(ctx):
    allowed = {word for word, _count in sorted((ctx.word_freq or {}).items(), key=lambda row: (-row[1], row[0]))[:ctx.param("threshold.topic.cooccur_top")]}
    pairs, occurrences, total = Counter(), Counter(), 0
    for _index, _text, tokens in aligned_tokens(ctx):
        words = sorted(set(tokens) & allowed)
        if len(words) < 2:
            continue
        total += 1
        occurrences.update(words)
        for left in range(len(words)):
            for right in range(left+1, len(words)):
                pairs[words[left], words[right]] += 1
    return allowed, pairs, occurrences, total


@register_item("topic.cooccur", layer="mining", native=True)
def _cooccur(ctx, out):
    write_projection(ctx, out, lambda key: _own_cooccur(ctx, key), unit="次")
    allowed, pairs, counts, total = _cooccurrences(ctx)
    if len(allowed) < 10:
        return
    for (left, right), count in pairs.items():
        if count < ctx.param("threshold.topic.cooccur_min"):
            continue
        pmi = math.log2(count*total/(counts[left]*counts[right]))
        out.group("main", left+"→"+right, v=round(pmi, 2), x={"from": left, "to": right,
                  "count": count, "leftCount": counts[left], "rightCount": counts[right]})
    out.facts("main", note="只看前 %d 个高频词，同一条消息里一起出现 ≥%d 次才算一对" %
              (ctx.param("threshold.topic.cooccur_top"), ctx.param("threshold.topic.cooccur_min")),
              populationWords=sorted(allowed), eligibleMessages=total)


@register_item("topic.migration", layer="mining", native=True)
def _migration(ctx, out):
    write_projection(ctx, out, lambda key: _own_migration(ctx, key), unit="", fmt=lambda value: "留存 %.0f%%" % (value*100), min_n=ctx.param("threshold.topic.migration_min_months"))
    by_month = _monthly_words(ctx)
    months, transitions = sorted(by_month), []
    for previous, current in zip(months, months[1:]):
        before = {word for word, _count in by_month[previous].most_common(ctx.param("threshold.topic.migration_top"))}
        after = {word for word, _count in by_month[current].most_common(ctx.param("threshold.topic.migration_top"))}
        if not before or not after:
            continue
        shared, union = len(before & after), len(before | after)
        transitions.append({"from": previous, "to": current, "jaccard": round(shared/union, 3),
                            "shared": shared, "fresh": len(after-before), "removed": len(before-after),
                            "beforeWords": sorted(before), "afterWords": sorted(after)})
    if not transitions:
        return
    latest = transitions[-1]
    out.group("main", "left", v=latest["shared"], x={"label": latest["from"]})
    out.group("main", "right", v=latest["fresh"], x={"label": latest["to"]})
    out.facts("main", note="相邻有词月份的 top %d 词集合 Jaccard 相似度；展示最近一次，越高说明话题越稳定" % ctx.param("threshold.topic.migration_top"), transitions=transitions)


@register_item("topic.sentiment", layer="mining", native=True)
def _sentiment(ctx, out):
    write_projection(ctx, out, lambda key: _own_sentiment(ctx, key), unit="", fmt=lambda value: "正词 %.0f%%" % (value*100), min_n=ctx.param("threshold.topic.sentiment_min_hits"))
    by_month = defaultdict(lambda: [0, 0])
    for index, _text, tokens in aligned_tokens(ctx):
        positive = sum(token in POSITIVE_WORDS for token in tokens)
        negative = sum(token in NEGATIVE_WORDS for token in tokens)
        if positive or negative:
            bucket = by_month[date_label(ctx.days[index])[:7]]
            bucket[0] += positive
            bucket[1] += negative
    for month, (positive, negative) in by_month.items():
        out.group("main", month, v=round(positive/(positive+negative)*100, 2), n=positive+negative,
                  x={"positive": positive, "negative": negative})
    if by_month:
        out.facts("main", note="自建正负词表，按月算正面词占比；只统计命中词的消息")


@register_item("topic.linkType", layer="stats", native=True)
def _link_type_item(ctx, out):
    write_projection(ctx, out, lambda key: _own_link_type(ctx, key), unit="条")
    counts = Counter()
    for message in ctx.messages:
        for url in [message.card_url, *(resource.url for resource in message.resources)]:
            kind = _link_type(url)
            if kind:
                counts[kind] += 1
    for kind, count in counts.items():
        out.group("main", kind, v=count)
    if counts:
        out.facts("main", note="按域名归类链接内容：共 %d 条链接" % sum(counts.values()))


@register_item("topic.cluster", layer="mining", native=True)
def _cluster(ctx, out):
    allowed, pairs, counts, total = _cooccurrences(ctx)
    strong = {pair: count for pair, count in pairs.items() if count >= 8}
    if len(allowed) < 20 or not strong:
        return
    for word, count in counts.items():
        out.group("main", word, v=count)
    for (left, right), count in strong.items():
        out.edge("main", left+"→"+right, left, right, v=count)
    out.facts("main", note="前 %d 高频词里同条共现 ≥8 次的词对构成话题网络；保留全部参与词节点" % ctx.param("threshold.topic.cooccur_top"),
              populationWords=sorted(allowed), eligibleMessages=total, minimumCooccurrences=8)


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
        month = date_label(day)[:7]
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
        "%s → %s 留存 %.0f%%（%d 个词）" % (previous, current, jaccard * 100.0, shared),
        {"months": len(months), "shared": shared, "fresh": len(after-before), "removed": len(before-after)},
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
