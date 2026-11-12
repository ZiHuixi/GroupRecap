"""Compile interpretation recipes into canonical, presentation-independent outputs."""
from collections import Counter

from ..declare.recipes import RECIPES
from ..declare.analysis import fingerprint
from .context import sample_min
from .people import write_people


def execute(recipe, ctx, out):
    arguments = {key: ctx.param(value[1:]) if isinstance(value, str) and value.startswith("$") else value
                 for key, value in recipe.arguments}
    metric = ctx.metrics.evaluate(ctx, recipe.metric, arguments)
    if recipe.operation == "person-share":
        group, people = metric
        floor = sample_min(ctx)
        write_people(ctx, out, {pid: row.value for pid, row in people.items()}, min_n=floor, absent=None,
                     extra_of=lambda pid: {"numerator": people[pid].numerator, "denominator": people[pid].denominator} if pid in people else None)
        out.facts("main", total=sum(row.n >= floor and (row.value or 0) > 0 for row in people.values()),
                  numerator=group.numerator, denominator=group.denominator,
                  note="%d–%d 点（终点不含）；%d / %d 条消息；个人样本门槛 %d 条" % (arguments["start"], arguments["end"], group.numerator, group.denominator, floor))
    elif recipe.operation == "distribution":
        for index, (label, count) in enumerate(zip(metric.labels, metric.group)):
            key = label if arguments["dimension"] == "month" else str(index)
            out.group("main", key, v=count, x={"x": label})
        for pid in sorted(out.roster):
            vector = metric.people.get(pid, ())
            if not vector or not sum(vector):
                out.person("personal", pid, n=0, state="not_applicable")
                continue
            peak = max(range(len(vector)), key=lambda index: (vector[index], -index))
            field = {"hour": "hour", "weekday": "weekday", "month": "month"}[arguments["dimension"]]
            extra = {field: metric.labels[peak] if field == "month" else peak, "total": sum(vector), "bins": list(vector)}
            if field == "month":
                extra["labels"] = list(metric.labels)
            out.person("personal", pid, v=vector[peak], n=sum(vector), x=extra)
        if sum(metric.group):
            peak = max(range(len(metric.group)), key=lambda index: (metric.group[index], -index))
            out.facts("main", note="最热闹 %s（%d 条）" % (metric.labels[peak], metric.group[peak]))
    elif recipe.operation in ("pairs", "network"):
        pairs = {(a, b): value for (a, b), value in metric.pair_counts.items() if a in out.roster and b in out.roster}
        if recipe.operation == "pairs":
            write_people(ctx, out, metric.member_counts, unit="段", extra_of=lambda pid: {"events": metric.for_person(pid)})
            for (a, b), count in pairs.items():
                out.group("main", fingerprint([a, b]), v=count, x={"a": a, "b": b})
        else:
            nodes = {pid for pair in pairs for pid in pair}
            for pid in sorted(nodes):
                out.group("main", pid, v=metric.for_person(pid))
            for (a, b), count in pairs.items():
                out.edge("main", fingerprint([a, b]), a, b, v=count)
        out.facts("main", note="同一段复读每人计一次，每对成员共同参与计一次；共 %d 组关系" % len(pairs))
    elif recipe.operation == "stickers":
        personal = {}
        for md5, pid, _ts, _size in metric.sticker_events:
            personal.setdefault(pid, Counter())[md5] += 1
        for key, row in metric.stickers.items():
            out.group("main", key, v=row.count, x={"label": key[:8], "users": len(row.people), "members": list(row.people), "bytes": row.size, "first_ts": row.first_ts, "imageUrl": row.urls[0] if row.urls else ""})
        for pid in sorted(out.roster):
            counts = personal.get(pid)
            if not counts:
                out.person("personal", pid, v=0, n=0)
                continue
            md5, count = counts.most_common(1)[0]
            row = metric.stickers[md5]
            out.person("personal", pid, v=count, n=sum(counts.values()), x={"md5": md5[:8], "distinct": len(counts), "total": sum(counts.values()), "imageUrl": row.urls[0] if row.urls else ""})
        out.facts("main", note="按图片 MD5 去重；图像来自导出链接，加载失败时保留次数。", total=len(metric.stickers))
    else:
        raise ValueError("Unknown recipe operation")


def computations(context_factory):
    result = {}
    for item_id, recipe in RECIPES.items():
        def compute(context, out, recipe=recipe):
            ctx = context_factory(context)
            ctx.current_item = recipe.id
            execute(recipe, ctx, out)
        result[item_id] = compute
    return result
