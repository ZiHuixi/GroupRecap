"""Cross-dimensional projections of fully calculated metrics."""

from .people import write_projection
from .context import sample_min
from .recipe_topic import thaw
from ..declare.analysis import fingerprint


def cross_recipe(op, m, ctx, out):
    floor = max(5, sample_min(ctx))
    if op in ("timeCrowd", "emojiHour", "imageHour", "typeHour"):

        def own(pid):
            if pid not in m["personal"]:
                return None
            label, row = m["personal"][pid]
            v = row["value"]
            n = row["messages"]
            if op == "timeCrowd":
                return int(v), label, {"bucket": label, "total": ctx.count_of(pid)}
            if op == "typeHour":
                return (
                    round(v, 3),
                    "%s · %s 占 %.1f%%" % (label, row["top"], v),
                    {"bucket": label, "top": row["top"], "messages": n},
                )
            return (
                round(v, 3),
                "%s · %.2f %s/条" % (label, v, "个" if op == "emojiHour" else "张"),
                {"bucket": label, "messages": n},
            )

        write_projection(
            ctx,
            out,
            own,
            unit="条"
            if op == "timeCrowd"
            else "%"
            if op == "typeHour"
            else "个/条"
            if op == "emojiHour"
            else "张/条",
            **({} if op == "timeCrowd" else {"min_n": floor}),
        )
        if not ctx.total:
            return
        for label, row in m["group"].items():
            if op == "timeCrowd":
                out.group(
                    "main",
                    label,
                    v=row["value"],
                    x={"people": len(row["members"]), "members": list(row["members"])},
                )
                continue
            extra = {"messages": row["messages"]}
            if op == "typeHour":
                extra.update(
                    top=row["top"],
                    counts=[
                        {"kind": kind, "count": n} for kind, n in sorted(row["counts"].items())
                    ],
                )
            else:
                extra["amount"] = row["amount"]
            if row["value"] is None:
                out.group("main", label, n=0, state="not_applicable", x=extra)
            else:
                out.group(
                    "main",
                    label,
                    v=round(row["value"], 1 if op == "typeHour" else 3),
                    n=row["messages"],
                    x=extra,
                )
        notes = {
            "timeCrowd": "按七个时段分桶，看条数与人数的分布",
            "emojiHour": "每条消息里平均带几个 QQ 表情、商城表情和贴纸；本实验项不含 Unicode 表情",
            "imageHour": "每条消息里平均带几张图",
            "typeHour": "每个时段里占比最高的消息类型；保留所有类型的完整计数",
        }
        out.facts("main", note=notes[op])
    elif op in ("lengthCrowd", "titleBehavior", "deadAirBond"):

        def own(pid):
            row = m["personal"].get(pid)
            if row is None:
                return None
            if op == "lengthCrowd":
                return (
                    row["value"],
                    "平均 %.1f 字/条" % row["average"],
                    {"messages": row["messages"]},
                )
            if op == "titleBehavior":
                return (
                    row["value"],
                    "平均 %.1f 字（全群 %.1f）" % (row["average"], row["baseline"]),
                    {"messages": row["messages"]},
                )
            return (
                row["value"],
                "冷场 %d/%d 次" % (row["cold"], row["chance"]),
                {"chance": row["chance"]},
            )

        write_projection(
            ctx,
            out,
            own,
            unit="字" if op == "lengthCrowd" else "%" if op == "deadAirBond" else "",
            min_n=floor,
        )
        if not m["groups"]:
            return
        labels = (
            ("发言多的那半", "发言少的那半")
            if op == "lengthCrowd"
            else ("有头衔", "没头衔")
            if op == "titleBehavior"
            else ("最容易冷场的四分之一", "最不容易冷场的四分之一")
        )
        for side, label, row in zip(("left", "right"), labels, m["groups"]):
            extra = thaw(row)
            v = extra.pop("value")
            extra["label"] = label
            out.group(
                "main", side, v=v, **({"n": row["chances"]} if op == "deadAirBond" else {}), x=extra
            )
        if op == "lengthCrowd":
            out.facts(
                "main",
                note="按活跃者发言条数中位数（%d 条）分组，比较各组平均每条字数；同条数的人留在同组"
                % m["cutoff"],
                sampleFloor=floor,
            )
        elif op == "titleBehavior":
            out.facts(
                "main", note="头衔来自消息里的 title 字段；只比发言够多的人", sampleFloor=floor
            )
        else:
            out.facts(
                "main",
                note="实验项：相邻两条消息间隔超过 %d 分钟算冷场；按个人比例取首尾各四分之一，不推断关系强弱。"
                % (ctx.param("threshold.cross.dead_air_seconds") // 60),
                observations=thaw(m["observations"]),
            )
    elif op == "cardCrowd":

        def own(pid):
            row = m.get(pid)
            return (
                (row["count"], "发过 %d 条卡片" % row["count"], {"total": ctx.count_of(pid)})
                if row
                else None
            )

        write_projection(ctx, out, own, unit="条")
        for pid, row in m.items():
            out.group(
                "main", fingerprint([pid]), v=row["count"], x={"from": pid, "share": row["share"]}
            )
        if m:
            out.facts("main", note="卡片消息最多的人；share 是他自己发言里卡片占的比例")
    elif op == "replyBond":

        def own(pid):
            n = m["personal"].get(pid, 0)
            return (n, "回别人 %d 次" % n, {"total": ctx.count_of(pid)}) if n else None

        write_projection(ctx, out, own, unit="次")
        for side, label, row in zip(("left", "right"), ("互动 ≥20 次", "互动 <20 次"), m["groups"]):
            extra = {"label": label, "people": row["people"]}
            if row["value"] is None:
                out.group(
                    "main",
                    side,
                    n=0,
                    state="not_applicable",
                    reasonCode="empty_relation_group",
                    x=extra,
                )
            else:
                out.group("main", side, v=row["value"], n=row["people"], x=extra)
        pairs = [
            {
                "from": r["fromPid"],
                "to": r["toPid"],
                **{k: v for k, v in thaw(r).items() if k not in ("fromPid", "toPid")},
            }
            for r in m["pairs"]
        ]
        out.facts(
            "main",
            note="每对至少 3 个回复样本；互动 ≥20 次算强关系；分组中位数使用全部合格关系，展示条数不改变统计。至少 4 对关系才展示对比。",
            pairs=pairs,
        )
    elif op == "botHuman":
        for pid in sorted(out.roster):
            n = ctx.count_of(pid)
            if pid in m["bots"]:
                out.person("personal", pid, n=n, state="not_applicable", reasonCode="bot_account")
            elif n < floor:
                out.person("personal", pid, n=n, minN=floor, state="insufficient")
            elif m["human"]:
                out.person(
                    "personal",
                    pid,
                    v=round(n / m["human"] * 100, 3),
                    n=n,
                    minN=floor,
                    x={"messages": n, "humanMessages": m["human"]},
                )
            else:
                out.person(
                    "personal",
                    pid,
                    n=n,
                    state="not_applicable",
                    reasonCode="empty_human_population",
                )
        if not m["total"]:
            return
        for side, key, label in (("left", "bot", "机器人"), ("right", "human", "人类")):
            out.group(
                "main",
                side,
                v=m[key],
                x={"label": label, "people": m[key + "People"], "share": m[key + "Share"]},
            )
        out.facts(
            "main",
            note="按同一时间、成员和消息类型筛选统计；此诊断对比暂保留被识别的机器人，两个群体互不重叠。",
            totalMessages=m["total"],
        )
    else:
        raise ValueError(op)
