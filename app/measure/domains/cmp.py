# -*- coding: utf-8 -*-
"""K 对比排名（9 项）。"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from ..people import write_people, write_unavailable, write_projection

from ..context import (
    InsightContext,
    date_label,
    day_start_ms,
    is_question,
    local_day,
    ratio,
    register_item,
    sample_min,
)

from ..projection import own_indices

#: 环比变化：上月至少这么多条才参与比较（太少的月份波动没意义）。
CHANGE_MIN_MONTH = 20

#: 环比变化：两个月合计至少这么多条。
CHANGE_MIN_TOTAL = 100

#: 榜单稳定度：看每个月的前几名。
STABILITY_TOP = 10


def _month_champions(ctx: InsightContext) -> List[Tuple[str, str, int]]:
    """「(月份, 冠军 key, 条数)」按月份升序。"""

    by_month: Dict[int, Counter] = defaultdict(Counter)
    for index, day in enumerate(ctx.days):
        key = ctx.keys[index]
        if key:
            by_month[date_label(day)[:7]][key] += 1
    champions: List[Tuple[int, str, int]] = []
    for month, counts in sorted(by_month.items()):
        if not counts:
            continue
        key, value = max(counts.items(), key=lambda kv: (kv[1], ctx.sort_key(kv[0])))
        champions.append((month, key, value))
    return champions


@register_item("cmp.stability", layer="stats", native=True)
def _stability(ctx: InsightContext, out) -> None:
    """每个月的前几名换了几拨人。"""

    by_month: Dict[int, Counter] = defaultdict(Counter)
    for index, day in enumerate(ctx.days):
        key = ctx.keys[index]
        if key:
            by_month[date_label(day)[:7]][key] += 1
    if not by_month:
        write_unavailable(ctx, out)
        return
    appearances: Counter = Counter()
    months = 0
    for month, counts in sorted(by_month.items()):
        ordered = sorted(counts.items(), key=lambda kv: (-kv[1], ctx.sort_key(kv[0])))[:ctx.param('threshold.cmp.stability_top')]
        if not ordered:
            continue
        months += 1
        for key, _value in ordered:
            appearances[key] += 1
    if not appearances:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, dict(appearances), unit="个月")
    full = sum(1 for value in appearances.values() if value == months)
    note = "每月前 %d 名：%d 个月里出现过 %d 人，其中 %d 人月月上榜" % (
        ctx.param('threshold.cmp.stability_top'),
        months,
        len(appearances),
        full,
    )
    out.facts("main", note=note, total=months)


@register_item("cmp.oneDayKing", layer="stats", attach=True, native=True)
def _one_day_king(ctx: InsightContext, out) -> None:
    """某一天发得特别多的人。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    write_projection(ctx, out, lambda key: _own_one_day_king(ctx, key), unit="条")

    best_count = 0
    best_key = ""
    best_day = 0
    for key, counts in ctx.day_count_by_key.items():
        for day, value in counts.items():
            if value > best_count:
                best_count = value
                best_key = key
                best_day = day
    if not best_key:
        return None
    #: 这一项是**纪录**：只报全年最高的那一次「单人单日」。
    #: 具体到某一天的明细本来就不该摊成一张榜（同一个人会重复上榜，读者也记不住）。
    pairs = len(ctx.day_count_by_key)
    days = sum(len(counts) for counts in ctx.day_count_by_key.values())
    note = "全年单人单日条数的最高纪录；一共统计了 %d 个人、%d 个「人 × 天」组合" % (pairs, days)
    out.group("main", ".", v=best_count, x={"pid": best_key, "ts": day_start_ms(best_day), "text": date_label(best_day)})
    out.facts("main", note=note)


@register_item("cmp.imageTextRatio", layer="stats", attach=True, native=True)
def _image_text_ratio(ctx: InsightContext, out) -> None:
    """图多还是字多。"""

    floor = max(5, sample_min(ctx))
    ctx.declare_floor(floor)
    scored: Dict[str, float] = {}
    for key, bucket in ctx.per.items():
        if bucket.count < floor:
            continue
        visual = bucket.images + bucket.stickers + bucket.faces + bucket.market_faces
        scored[key] = ratio(visual, bucket.count)
    if not scored:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, scored, unit="%", fmt=lambda value: "%.1f%%" % (value * 100.0), min_n=floor)
    overall = ratio(
        sum(
            bucket.images + bucket.stickers + bucket.faces + bucket.market_faces
            for bucket in ctx.per.values()
        ),
        ctx.total,
    )
    note = "带图（含贴纸与 QQ 表情）的消息 ÷ 总条数；全群 %.1f%%" % (overall * 100.0)
    out.facts("main", note=note, total=len(scored))


@register_item("cmp.dayNight", layer="stats", attach=True, native=True)
def _day_night(ctx: InsightContext, out) -> None:
    """白天说话多还是夜里多。"""

    floor = max(5, sample_min(ctx))
    ctx.declare_floor(floor)
    scored: Dict[str, float] = {}
    for key, bucket in ctx.per.items():
        if bucket.count < floor:
            continue
        scored[key] = ratio(bucket.nights, bucket.count)
    if not scored:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, scored, unit="%", fmt=lambda value: "%.1f%%" % (value * 100.0), min_n=floor)
    nights = sum(bucket.nights for bucket in ctx.per.values())
    note = "%d–%d 点（终点不含）发言 ÷ 总条数；全群 %.1f%%" % (
        ctx.param("night.start_hour"), ctx.param("night.end_hour"), ratio(nights, ctx.total) * 100.0)
    out.facts("main", note=note, total=len(scored))


@register_item("cmp.monthlyChampion", layer="stats", native=True)
def _monthly_champion(ctx: InsightContext, out) -> None:
    """每个月的发言冠军。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    write_projection(ctx, out, lambda key: _own_monthly_champion(ctx, key), unit="次", fmt=lambda value: "%d 次" % value)

    champions = _month_champions(ctx)
    if not champions:
        return None
    for month, key, value in champions:
        out.group("main", month, v=value, x={"x": month, "pid": key})
    distinct = len({key for _month, key, _value in champions})
    note = "%d 个月的冠军一共换过 %d 个人" % (len(champions), distinct)
    out.facts("main", note=note)


def _comparison_months(ctx):
    """Adjacent natural months bounded by the export and report selection."""
    raw_days = [local_day(message.timestamp_ms) for message in ctx.all_messages]
    if not raw_days:
        return [], ""
    low, high = max(ctx.start_day, min(raw_days)), min(ctx.end_day, max(raw_days))
    if low > high:
        return [], ""
    start, end = date_label(low), date_label(high)
    first = int(start[:4])*12 + int(start[5:7])-1
    last = int(end[:4])*12 + int(end[5:7])-1
    excluded = ""
    if int(start[8:10]) > ctx.param("threshold.cmp.month_start_max_day"):
        excluded = start[:7]
        first += 1
    return ["%04d-%02d" % (value//12, value%12+1) for value in range(first, last+1)], excluded


def _month_change_cell(before, after, previous, current, floor, total_floor=0):
    evidence = {"from": previous, "to": current, "before": before, "after": after}
    if not before:
        return {"n": 0, "state": "not_applicable", "reasonCode": "zero_baseline", "x": evidence}
    if before < floor:
        return {"n": before, "minN": floor, "state": "insufficient", "reasonCode": "baseline_samples", "x": evidence}
    if before+after < total_floor:
        return {"n": before+after, "minN": total_floor, "state": "insufficient", "reasonCode": "combined_samples", "x": evidence}
    return {"v": round((after-before)/before*100, 1), "n": before, "x": evidence}


@register_item("cmp.monthOverMonth", layer="stats", native=True)
def _month_over_month(ctx: InsightContext, out) -> None:
    """Compare adjacent natural months without inventing a preceding month."""
    months, excluded = _comparison_months(ctx)
    floor = ctx.param("threshold.cmp.change_min_month")
    combined_floor = ctx.param("threshold.cmp.change_min_total")
    by_month, personal = Counter(), defaultdict(Counter)
    for index, day in enumerate(ctx.days):
        month = date_label(day)[:7]
        by_month[month] += 1
        personal[ctx.keys[index]][month] += 1
    pairs = list(zip(months, months[1:]))
    for previous, current in pairs:
        out.group("main", previous+"→"+current,
                  **_month_change_cell(by_month[previous], by_month[current], previous, current, floor, combined_floor))
    for pid in sorted(out.roster):
        observations = [_month_change_cell(personal[pid][previous], personal[pid][current], previous, current, floor)
                        for previous, current in pairs]
        valid = [cell for cell in observations if "v" in cell]
        if valid:
            cell = max(valid, key=lambda row: abs(row["v"]))
            out.person("personal", pid, **{**cell, "minN": floor, "x": {**cell["x"], "months": len(months),
                       "transitions": [{**row["x"], **({"change": row["v"]} if "v" in row else {}),
                                        "state": row.get("state", "ok")} for row in observations]}})
        elif observations and any(cell.get("state") == "insufficient" for cell in observations):
            count = max(cell["n"] for cell in observations if cell.get("state") == "insufficient")
            out.person("personal", pid, n=count, minN=floor, state="insufficient", reasonCode="baseline_samples")
        else:
            out.person("personal", pid, n=0, state="not_applicable", reasonCode="zero_baseline" if observations else "no_adjacent_months")
    out.facts("main", note="只比较导出与报告范围内相邻的自然月；首月起始日须在 %d 日以内；上月 ≥%d 条、两月合计 ≥%d 条；无记录的中间月按 0 条，分母为 0 不比较。末月可能尚未结束。" %
              (ctx.param("threshold.cmp.month_start_max_day"), floor, combined_floor),
              months=months, excludedFirstMonth=excluded, startDayLimit=ctx.param("threshold.cmp.month_start_max_day"))


@register_item("cmp.halfYear", layer="stats", native=True)
def _half_year(ctx: InsightContext, out) -> None:
    """上半年和下半年差多少。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    write_projection(ctx, out, lambda key: _own_half_year(ctx, key), unit="%", fmt=lambda value: "%+.1f%%" % value, min_n=ctx.param('threshold.cmp.change_min_month'))

    if ctx.day_count <= 1:
        return None
    middle = ctx.start_day + ctx.day_count // 2
    first: Counter = Counter()
    second: Counter = Counter()
    first_people: Counter = Counter()
    second_people: Counter = Counter()
    for index, day in enumerate(ctx.days):
        key = ctx.keys[index]
        target = first if day < middle else second
        target["__total__"] += 1
        if key:
            (first_people if day < middle else second_people)[key] += 1
    left_total = first.get("__total__", 0)
    right_total = second.get("__total__", 0)
    if not left_total or not right_total:
        return None
    left_chars = sum(ctx.chars[index] for index, day in enumerate(ctx.days) if day < middle)
    right_chars = sum(ctx.chars[index] for index, day in enumerate(ctx.days) if day >= middle)
    #: 这一项是**配对**：一行一个指标，左边前半段、右边后半段，value 是后半段相对前半段的比值。
    #: 用配对而不是对比，是因为要逐指标看涨跌——对比原语只画两根柱子，装不下四五个指标。
    metrics: List[Tuple[str, float, float, str]] = [
        ("消息条数", float(left_total), float(right_total), "条"),
        ("活跃人数", float(len(first_people)), float(len(second_people)), "人"),
        (
            "人均条数",
            round(ratio(left_total, max(len(first_people), 1)), 1),
            round(ratio(right_total, max(len(second_people), 1)), 1),
            "条",
        ),
        (
            "平均字数",
            round(ratio(left_chars, left_total), 1),
            round(ratio(right_chars, right_total), 1),
            "字",
        ),
    ]
    for label, before, after, unit in metrics:
        change = ratio(after - before, before) * 100.0 if before else 0.0
        out.group("main", label, v=round(change, 1), x={"metric": label, "before": before, "after": after, "unit": unit})
    note = "按时间轴对半分：前 %d 天 vs 后 %d 天；value 是后半段相对前半段的变化百分比" % (
        middle - ctx.start_day,
        ctx.end_day - middle + 1,
    )
    out.facts("main", note=note, firstDays=middle-ctx.start_day, secondDays=ctx.end_day-middle+1,
              middleDate=date_label(middle))


@register_item("cmp.qaRole", layer="stats", attach=True, native=True)
def _qa_role(ctx: InsightContext, out) -> None:
    """谁专门问、谁专门答。"""

    asked: Counter = Counter()
    answered: Counter = Counter()
    for index, msg in enumerate(ctx.messages):
        key = ctx.keys[index]
        if not key:
            continue
        if is_question(msg.text):
            asked[key] += 1
        #: 「答」= 这条消息是对别人的提问的回复。
        reply = msg.reply_to
        if reply is None:
            continue
        ref = ctx.msg_by_id.get(reply.message_id) if reply.message_id else None
        if ref is None:
            continue
        source = ctx.keys[ref]
        if source and source != key and is_question(ctx.messages[ref].text):
            answered[key] += 1
    #: 这一项是**配对**：提问者 ↔ 回答者。
    #: 只出「最爱提问 / 最爱回答」两张单人榜看不出谁答谁，配对才能读出群里的答疑关系。
    pairs: Counter = Counter()
    for index, msg in enumerate(ctx.messages):
        key = ctx.keys[index]
        if not key:
            continue
        reply = msg.reply_to
        if reply is None:
            continue
        ref = ctx.msg_by_id.get(reply.message_id) if reply.message_id else None
        if ref is None:
            continue
        source = ctx.keys[ref]
        if source and source != key and is_question(ctx.messages[ref].text):
            pairs[(source, key)] += 1
    floor = max(2, sample_min(ctx) // 4)
    scored = {pair: value for pair, value in pairs.items() if value >= floor}
    if not scored:
        scored = dict(pairs)
    #: 台账：这一项在群里是「配对」原语，落到个人就是「我问了多少、答了多少、
    #: 最常和谁构成问答」。v 取回答次数（有人问没人答时也照样是 0），
    #: 提问数与最强搭档进 x。
    qa_of: Dict[str, Counter] = defaultdict(Counter)
    for (source, target), value in pairs.items():
        qa_of[source]["ask"] += value
        qa_of[target]["answer"] += value
    partner_of: Dict[str, tuple] = {}
    for (source, target), value in pairs.items():
        for me, other in ((source, target), (target, source)):
            current = partner_of.get(me)
            if current is None or value > current[1]:
                partner_of[me] = (other, value)
    write_people(ctx, out,
        {key: float(qa_of.get(key, Counter()).get("answer", 0)) for key in out.roster},
        unit="次",
        extra_of=lambda key: {
            "asked": qa_of.get(key, Counter()).get("ask", 0),
            "answered": qa_of.get(key, Counter()).get("answer", 0),
            "partner": partner_of[key][0] if key in partner_of else "",
            "partnerTimes": partner_of[key][1] if key in partner_of else 0,
        },
    )
    for (source, target), value in pairs.items():
        out.group("main", source+"→"+target, v=value, x={"from": source, "to": target, "eligible": (source, target) in scored})
    note = "提问 = 含问号或句首/句尾疑问词；回答 = 回复别人的提问；同一对 ≥%d 次才上榜" % floor
    out.facts("main", note=note, minimumPairCount=floor, fallbackToAll=not any(value >= floor for value in pairs.values()))


@register_item("cmp.weekly", layer="stats", native=True)
def _weekly(ctx: InsightContext, out) -> None:
    """按周看群的活跃度。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    write_projection(ctx, out, lambda key: _own_weekly(ctx, key), unit="条")

    by_week: Counter = Counter()
    people: Dict[int, set] = defaultdict(set)
    for index, day in enumerate(ctx.days):
        week = day // 7
        by_week[week] += 1
        key = ctx.keys[index]
        if key:
            people[week].add(key)
    if not by_week:
        return None
    for week, value in by_week.items():
        out.group("main", date_label(week*7), v=value, x={"people": len(people.get(week) or ()), "week": week-min(by_week)+1})
    note = "共 %d 周；条数最多的一周 %d 条" % (len(by_week), max(by_week.values()))
    out.facts("main", note=note)


# ---------------------------------------------------------------- 个人投影
# 这一域五项都是「横向对比」。个人版一律落回「他自己跟自己比 / 他自己占了多少」。


def _own_one_day_king(ctx: InsightContext, key: str):
    """他自己最猛的那一天（群级找的是全年最高的那一个，个人版人人有自己的）。"""

    counts = ctx.day_count_by_key.get(key) or {}
    if not counts:
        return 0.0, "", None, 0
    day, value = max(counts.items(), key=lambda item: (item[1], -item[0]))
    label = "%s · %d 条" % (date_label(day), value)
    return float(value), label, {"day": day, "days": len(counts)}, value


def _own_monthly_champion(ctx: InsightContext, key: str):
    """他自己当过几次月度冠军（群级列的是每个月的冠军是谁）。"""

    champions = _month_champions(ctx)
    if not champions:
        return 0.0, "", None, 0
    wins = [(month, value) for month, holder, value in champions if holder == key]
    if not wins:
        return 0.0, "", None, 0
    best_month, best_value = min(wins, key=lambda item: (-item[1], item[0]))
    label = "拿过 %d 次月冠，最好 %d 条（%s）" % (len(wins), best_value, best_month)
    return float(len(wins)), label, {"wins": len(wins), "month": best_month, "value": best_value}, len(champions)


def _own_half_year(ctx: InsightContext, key: str):
    """他自己后半段相对前半段的变化。"""

    if ctx.day_count <= 1:
        return 0.0, "", None, 0
    middle = ctx.start_day + ctx.day_count // 2
    before = 0
    after = 0
    for index in own_indices(ctx, key):
        if ctx.days[index] < middle:
            before += 1
        else:
            after += 1
    if not before:
        #: 全程只在后半段说过话的人没有「变化」可言 —— 交 n=0 让台账写 null，
        #: 而不是编一个 0% 或 +100% 出来。
        return None
    change = ratio(after - before, before)
    label = "前 %d 天 %d 条 → 后 %d 条" % (middle - ctx.start_day, before, after)
    #: n 交**分母**（前半段条数），跟 minN 的口径对齐：门槛问的是「用来算变化率的
    #: 那个基数够不够」，而不是「两段加起来多少条」。
    return round(change * 100.0, 1), label, {"before": before, "after": after, "middle": middle}, before


def _own_weekly(ctx: InsightContext, key: str):
    """他自己最吵的那一周。"""

    weeks: Counter = Counter()
    for index in own_indices(ctx, key):
        weeks[ctx.days[index] // 7] += 1
    if not weeks:
        return 0.0, "", None, 0
    week, value = max(weeks.items(), key=lambda item: (item[1], -item[0]))
    start = min(weeks)
    label = "第 %d 周 · %d 条" % (week - start + 1, value)
    return float(value), label, {"week": week - start + 1, "weeks": len(weeks), "total": int(sum(weeks.values()))}, value
