"""Compile interpretation recipes into canonical, presentation-independent outputs."""

from ..declare.recipes import RECIPES
from ..declare.analysis import fingerprint
from .context import sample_min
from .people import write_people
from .recipe_resources import sticker_recipe, spread_recipe, media_recipe
from .recipe_activity import (
    calendar_recipe,
    silence_recipe,
    rhythm_recipe,
    weekend_recipe,
    lunch_recipe,
)


def resolve_arguments(recipe, ctx):
    def resolve(value):
        if isinstance(value, str) and value.startswith("$"):
            return ctx.param(value[1:])
        if value == "@active_floor":
            return max(5, sample_min(ctx))
        if value == "@qa_floor":
            return max(2, sample_min(ctx) // 4)
        if value == "@people":
            return len(ctx.per)
        if value == "@known_words":
            return tuple(sorted(ctx.known_words)) if ctx.known_words is not None else None
        if value == "@frequencies":
            return tuple((ctx.word_freq or {}).items())
        if value == "@counts":
            return tuple((pid, ctx.count_of(pid)) for pid in ctx.keys_of())
        if value == "@sample_floor":
            return sample_min(ctx)
        if value == "@word_settings":
            return tuple(ctx._params.items())
        if value == "@word_pairs":
            return tuple(
                (row.get("a", ""), row.get("b", ""), row.get("ab", ""))
                for row in ctx.word_pairs or ()
            )
        if value == "@sort_keys":
            return tuple((pid, ctx.sort_key(pid)) for pid in ctx.keys_of())
        if value == "@coverage_start_day":
            return max(ctx.start_day, ctx.coverage_days[0])
        if value == "@coverage_end_day":
            return min(ctx.end_day, ctx.coverage_days[1])
        if value in ("@start_day", "@end_day"):
            return getattr(ctx, value[1:])
        return value

    return {key: resolve(value) for key, value in recipe.arguments}


def execute(recipe, ctx, out):
    arguments = resolve_arguments(recipe, ctx)
    metric = ctx.metrics.evaluate(ctx, recipe.metric, arguments)
    if recipe.operation.startswith("culture:"):
        from .recipe_culture import culture_recipe

        return culture_recipe(recipe.operation.split(":", 1)[1], metric, ctx, out)
    if recipe.operation.startswith("cross:"):
        from .recipe_cross import cross_recipe

        return cross_recipe(recipe.operation.split(":", 1)[1], metric, ctx, out)
    if recipe.operation.startswith("play:"):
        from .recipe_play import play_recipe

        return play_recipe(recipe.operation.split(":", 1)[1], metric, ctx, out)
    if recipe.operation.startswith("share:"):
        from .recipe_shares import share_recipe

        return share_recipe(recipe.operation.split(":", 1)[1], metric, ctx, out)
    if recipe.operation.startswith("member:"):
        from .recipe_members import member_recipe

        return member_recipe(recipe.operation.split(":", 1)[1], metric, ctx, out)
    if recipe.operation.startswith("report:"):
        from .recipe_report import report_recipe

        return report_recipe(recipe.operation.split(":", 1)[1], metric, ctx, out)
    if recipe.operation.startswith("history:"):
        from .recipe_history import history_recipe

        return history_recipe(recipe.operation.split(":", 1)[1], metric, ctx, out)
    if recipe.operation.startswith("structure:"):
        from .recipe_structure import structure_recipe

        return structure_recipe(recipe.operation.split(":", 1)[1], metric, ctx, out)
    if recipe.operation == "person-share":
        group, people = metric
        floor = sample_min(ctx)
        write_people(
            ctx,
            out,
            {pid: row.value for pid, row in people.items()},
            min_n=floor,
            absent=None,
            extra_of=lambda pid: (
                {"numerator": people[pid].numerator, "denominator": people[pid].denominator}
                if pid in people
                else None
            ),
        )
        out.facts(
            "main",
            total=sum(row.n >= floor and (row.value or 0) > 0 for row in people.values()),
            numerator=group.numerator,
            denominator=group.denominator,
            note="%d–%d 点（终点不含）；%d / %d 条消息；个人样本门槛 %d 条"
            % (arguments["start"], arguments["end"], group.numerator, group.denominator, floor),
        )
    elif recipe.operation == "distribution":
        from .recipe_calendar import distribution_details
        details, personal_details, annotations = distribution_details(ctx, arguments["dimension"])
        for index, (label, count) in enumerate(zip(metric.labels, metric.group)):
            key = label if arguments["dimension"] == "month" else str(index)
            out.group("main", key, v=count, x={"x": label, **details.get(key, {})})
        for pid in sorted(out.roster):
            vector = metric.people.get(pid, ())
            if not vector or not sum(vector):
                out.person("personal", pid, n=0, state="not_applicable")
                continue
            peak = max(range(len(vector)), key=lambda index: (vector[index], -index))
            field = {"hour": "hour", "weekday": "weekday", "month": "month"}[arguments["dimension"]]
            extra = {
                field: metric.labels[peak] if field == "month" else peak,
                "total": sum(vector),
                "bins": list(vector),
            }
            if field == "month":
                extra["labels"] = list(metric.labels)
            extra.update(personal_details.get(pid, {}))
            out.person("personal", pid, v=vector[peak], n=sum(vector), x=extra)
        if annotations:
            out.facts("main", **annotations)
        if sum(metric.group):
            peak = max(range(len(metric.group)), key=lambda index: (metric.group[index], -index))
            out.facts("main", note="最热闹 %s（%d 条）" % (metric.labels[peak], metric.group[peak]))
    elif recipe.operation in ("pairs", "network"):
        pairs = {
            (a, b): value
            for (a, b), value in metric.pair_counts.items()
            if a in out.roster and b in out.roster
        }
        if recipe.operation == "pairs":
            write_people(
                ctx,
                out,
                metric.member_counts,
                unit="段",
                extra_of=lambda pid: {"events": metric.for_person(pid)},
            )
            for (a, b), count in pairs.items():
                out.group("main", fingerprint([a, b]), v=count, x={"a": a, "b": b})
        else:
            nodes = {pid for pair in pairs for pid in pair}
            for pid in sorted(nodes):
                out.group("main", pid, v=metric.for_person(pid))
            for (a, b), count in pairs.items():
                out.edge("main", fingerprint([a, b]), a, b, v=count)
        out.facts(
            "main", note="同一段复读每人计一次，每对成员共同参与计一次；共 %d 组关系" % len(pairs)
        )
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
    elif recipe.operation == "time-window:golden":
        from .recipe_calendar import golden_recipe
        golden_recipe(metric, ctx, out)
    elif recipe.operation.startswith("comparison:"):
        from . import recipe_comparison

        getattr(recipe_comparison, "_" + recipe.operation.split(":")[1])(metric, ctx, out)
    elif recipe.operation.startswith("message:"):
        from .recipe_messages import message_recipe

        message_recipe(recipe.operation.split(":")[1], metric, ctx, out)
    elif recipe.operation.startswith("record:"):
        from .recipe_records import record_recipe

        record_recipe(recipe.operation.split(":")[1], metric, ctx, out)
    elif recipe.operation.startswith("social:"):
        from .recipe_social import social_recipe

        social_recipe(recipe.operation.split(":")[1], metric, ctx, out)
    elif recipe.operation.startswith("relation:"):
        from .recipe_relations import relation_recipe

        relation_recipe(recipe.operation.split(":")[1], metric, ctx, out)
    elif recipe.operation.startswith("language:"):
        from .recipe_language import language_recipe

        language_recipe(recipe.operation.split(":")[1], metric, ctx, out)
    elif recipe.operation.startswith("topic:"):
        from .recipe_topic import topic_recipe

        topic_recipe(recipe.operation.split(":")[1], metric, ctx, out)
    elif recipe.operation.startswith("expression:"):
        from . import recipe_emoji, recipe_face, recipe_market
        from .recipe_emote import emote_recipe

        _, domain, operation = recipe.operation.split(":")
        if domain == "emote":
            emote_recipe(operation, metric, ctx, out)
        else:
            module = {"emoji": recipe_emoji, "face": recipe_face, "market": recipe_market}[domain]
            getattr(module, "_" + operation)(metric, ctx, out)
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
