from .recipe_calendar import month_change_cell

"""K 对比排名（9 项）。"""
from typing import List, Tuple
from .people import write_people, write_unavailable, write_projection
from .context import InsightContext, date_label, day_start_ms

CHANGE_MIN_MONTH = 20
CHANGE_MIN_TOTAL = 100
STABILITY_TOP = 10


def _month_champions(metric, ctx: InsightContext) -> List[Tuple[str, str, int]]:
    """「(月份, 冠军 key, 条数)」按月份升序。"""
    return metric[2]


def _stability(metric, ctx: InsightContext, out) -> None:
    """每个月的前几名换了几拨人。"""
    months, appearances, champions, podium = metric
    if not appearances:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, dict(appearances), unit="个月")
    full = sum((1 for value in appearances.values() if value == months))
    note = "每月前 %d 名：%d 个月里出现过 %d 人，其中 %d 人月月上榜" % (
        ctx.param("threshold.cmp.stability_top"),
        months,
        len(appearances),
        full,
    )
    out.facts("main", note=note, total=months)


def _one_day_king(metric, ctx: InsightContext, out) -> None:
    """某一天发得特别多的人。"""
    write_projection(ctx, out, lambda key: _own_one_day_king(metric, ctx, key), unit="条")
    best_count, best_key, best_day, pairs, days = metric["record"]
    if not best_key:
        return None
    note = "全年单人单日条数的最高纪录；一共统计了 %d 个人、%d 个「人 × 天」组合" % (pairs, days)
    out.group(
        "main",
        ".",
        v=best_count,
        x={"pid": best_key, "ts": day_start_ms(best_day), "text": date_label(best_day)},
    )
    out.facts("main", note=note, records=[dict(row) for row in sorted(metric["records"], key=lambda r:(-r["value"],r["ts"],r["pid"]))[:20]])


def _monthly_champion(metric, ctx: InsightContext, out) -> None:
    """每个月的发言冠军。"""
    write_projection(
        ctx,
        out,
        lambda key: _own_monthly_champion(metric, ctx, key),
        unit="次",
        fmt=lambda value: "%d 次" % value,
    )
    champions = _month_champions(metric, ctx)
    if not champions:
        return None
    for month, key, value in champions:
        out.group("main", month, v=value, x={"x": month, "pid": key})
    distinct = len({key for _month, key, _value in champions})
    note = "%d 个月的冠军一共换过 %d 个人" % (len(champions), distinct)
    out.facts("main", note=note, podium=[dict(month=month, members=[dict(pid=pid, count=n) for pid,n in members])
                                      for month,members in metric[3]])


def _month_over_month(metric, ctx: InsightContext, out) -> None:
    """Compare adjacent natural months without inventing a preceding month."""
    months, excluded, group, personal = metric
    floor = ctx.param("threshold.cmp.change_min_month")
    combined_floor = ctx.param("threshold.cmp.change_min_total")
    pairs = list(zip(months, months[1:]))
    for previous, current in pairs:
        out.group(
            "main",
            previous + "→" + current,
            **month_change_cell(group[pairs.index((previous, current))]),
        )
    for pid in sorted(out.roster):
        observations = [month_change_cell(row) for row in personal.get(pid, ())]
        valid = [cell for cell in observations if "v" in cell]
        if valid:
            cell = max(valid, key=lambda row: abs(row["v"]))
            out.person(
                "personal",
                pid,
                **{
                    **cell,
                    "minN": floor,
                    "x": {
                        **cell["x"],
                        "months": len(months),
                        "transitions": [
                            {
                                **row["x"],
                                **({"change": row["v"]} if "v" in row else {}),
                                "state": row.get("state", "ok"),
                            }
                            for row in observations
                        ],
                    },
                },
            )
        elif observations and any((cell.get("state") == "insufficient" for cell in observations)):
            count = max((cell["n"] for cell in observations if cell.get("state") == "insufficient"))
            out.person(
                "personal",
                pid,
                n=count,
                minN=floor,
                state="insufficient",
                reasonCode="baseline_samples",
            )
        else:
            out.person(
                "personal",
                pid,
                n=0,
                state="not_applicable",
                reasonCode="zero_baseline" if observations else "no_adjacent_months",
            )
    out.facts(
        "main",
        note="只比较导出与报告范围内相邻的自然月；首月起始日须在 %d 日以内；上月 ≥%d 条、两月合计 ≥%d 条；无记录的中间月按 0 条，分母为 0 不比较。末月可能尚未结束。"
        % (ctx.param("threshold.cmp.month_start_max_day"), floor, combined_floor),
        months=list(months),
        excludedFirstMonth=excluded,
        startDayLimit=ctx.param("threshold.cmp.month_start_max_day"),
    )


def _half_year(metric, ctx: InsightContext, out) -> None:
    """上半年和下半年差多少。"""
    write_projection(
        ctx,
        out,
        lambda key: _own_half_year(metric, ctx, key),
        unit="%",
        fmt=lambda value: "%+.1f%%" % value,
        min_n=ctx.param("threshold.cmp.change_min_month"),
    )
    if ctx.day_count <= 1:
        return None
    middle = metric["middle"]
    left_total, right_total, _ = metric["totals"]
    first_people, second_people = range(metric["people"][0]), range(metric["people"][1])
    if not left_total or not right_total:
        return None
    for label, before, after, unit, change in metric["comparison"]:
        out.group(
            "main",
            label,
            v=round(change, 1),
            x={"metric": label, "before": before, "after": after, "unit": unit},
        )
    note = "按天数对半分：前半段 %s 至 %s（%d 天），后半段 %s 至 %s（%d 天）；变化相对前半段计算" % (
        date_label(ctx.start_day), date_label(middle-1), middle-ctx.start_day,
        date_label(middle), date_label(ctx.end_day), ctx.end_day-middle+1)
    out.facts(
        "main",
        note=note,
        firstDays=middle - ctx.start_day,
        secondDays=ctx.end_day - middle + 1,
        middleDate=date_label(middle),
    )


def _weekly(metric, ctx: InsightContext, out) -> None:
    """按周看群的活跃度。"""
    write_projection(ctx, out, lambda key: _own_weekly(metric, ctx, key), unit="条")
    by_week, people, personal = metric
    if not by_week:
        return None
    for week, value in by_week.items():
        out.group(
            "main",
            date_label(week * 7),
            v=value,
            x={"people": people.get(week, 0), "week": week - min(by_week) + 1},
        )
    note = "共 %d 周；条数最多的一周 %d 条" % (len(by_week), max(by_week.values()))
    out.facts("main", note=note)


def _own_one_day_king(metric, ctx: InsightContext, key: str):
    """他自己最猛的那一天（群级找的是全年最高的那一个，个人版人人有自己的）。"""
    row = metric["personal"].get(key)
    if not row:
        return 0.0, "", None, 0
    day, value, days = row
    label = "%s · %d 条" % (date_label(day), value)
    return (float(value), label, {"day": day, "days": days}, value)


def _own_monthly_champion(metric, ctx: InsightContext, key: str):
    """他自己当过几次月度冠军（群级列的是每个月的冠军是谁）。"""
    champions = _month_champions(metric, ctx)
    if not champions:
        return (0.0, "", None, 0)
    wins = [(month, value) for month, holder, value in champions if holder == key]
    if not wins:
        return (0.0, "", None, 0)
    best_month, best_value = min(wins, key=lambda item: (-item[1], item[0]))
    label = "拿过 %d 次月冠，最好 %d 条（%s）" % (len(wins), best_value, best_month)
    return (
        float(len(wins)),
        label,
        {"wins": len(wins), "month": best_month, "value": best_value},
        len(champions),
    )


def _own_half_year(metric, ctx: InsightContext, key: str):
    """他自己后半段相对前半段的变化。"""
    if ctx.day_count <= 1:
        return (0.0, "", None, 0)
    middle = metric["middle"]
    before, after, delta = metric["personal"].get(key, (0, 0, None))
    if not before:
        return None
    change = delta
    label = "前 %d 天 %d 条 → 后 %d 条" % (middle - ctx.start_day, before, after)
    return (
        round(change * 100.0, 1),
        label,
        {"before": before, "after": after, "middle": middle},
        before,
    )


def _own_weekly(metric, ctx: InsightContext, key: str):
    """他自己最吵的那一周。"""
    weeks = metric[2].get(key, {})
    if not weeks:
        return (0.0, "", None, 0)
    week, value = max(weeks.items(), key=lambda item: (item[1], -item[0]))
    start = min(weeks)
    label = "第 %d 周 · %d 条" % (week - start + 1, value)
    return (
        float(value),
        label,
        {"week": week - start + 1, "weeks": len(weeks), "total": int(sum(weeks.values()))},
        value,
    )
