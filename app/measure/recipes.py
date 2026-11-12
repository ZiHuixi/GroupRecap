"""Compile interpretation recipes into canonical, presentation-independent outputs."""

from ..declare.recipes import RECIPES
from ..declare.analysis import fingerprint
from .context import sample_min
from .people import write_people
from .recipe_resources import sticker_recipe, spread_recipe, media_recipe
from .recipe_activity import calendar_recipe, silence_recipe, rhythm_recipe, weekend_recipe, lunch_recipe


def execute(recipe, ctx, out):
    def resolve(value):
        if isinstance(value, str) and value.startswith("$"):
            return ctx.param(value[1:])
        if value in ("@start_day", "@end_day"):
            return getattr(ctx, value[1:])
        return value
    arguments = {key: resolve(value) for key, value in recipe.arguments}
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
    elif recipe.operation.startswith("sticker:"):
        sticker_recipe(recipe.operation.split(":", 1)[1], metric, ctx, out)
    elif recipe.operation == "sticker-spread":
        spread_recipe(metric, ctx, out)
    elif recipe.operation.startswith("media:"):
        media_recipe(recipe.operation.split(":", 1)[1], metric, ctx, out)
    elif recipe.operation.startswith("calendar:"):
        calendar_recipe(recipe.operation.split(":", 1)[1], metric, ctx, out)
    elif recipe.operation.startswith("silence:"):
        silence_recipe(recipe.operation.split(":", 1)[1], metric, ctx, out)
    elif recipe.operation == "rhythm":
        rhythm_recipe(metric, ctx, out)
    elif recipe.operation == "weekend":
        weekend_recipe(metric, ctx, out)
    elif recipe.operation == "lunch":
        lunch_recipe(metric, ctx, out)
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
