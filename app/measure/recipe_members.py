"""Member and playful type output projections."""

from .people import write_people, write_unavailable
from .context import sample_min, date_label, local_day
from .recipe_topic import thaw
from ..declare.analysis import fingerprint


def member_recipe(op, m, ctx, out):
    if op == "ghost":
        counts = {pid: n for pid, n in m.items() if n}
        if not counts:
            return write_unavailable(ctx, out)
        write_people(ctx, out, counts, unit="次")
        out.facts(
            "main",
            note="相邻两次发言隔 ≥%d 天算一次；共 %d 人出现过 %d 次"
            % (ctx.param("threshold.person.ghost_days"), len(counts), sum(counts.values())),
            total=sum(counts.values()),
        )
    elif op == "air":
        details = {
            pid: {"count": ctx.count_of(pid), "days": ctx.active_days(pid)}
            for pid, value in m.items()
            if value
        }
        write_people(
            ctx,
            out,
            {pid: float(value) for pid, value in m.items()},
            unit="",
            fmt=lambda value: "是" if value else "否",
            extra_of=details.get,
        )
        if details:
            out.facts(
                "main",
                note="发言 ≤%d 条、被 @ 与被回复都是 0；共 %d 人"
                % (ctx.param("threshold.person.air_max_messages"), len(details)),
            )
    elif op == "twin":
        minimum = ctx.param("threshold.person.twin_min_messages")
        ctx.declare_floor(minimum)
        if m is None:
            return write_unavailable(ctx, out)
        write_people(
            ctx,
            out,
            m["nearest"],
            min_n=minimum,
            absent=None,
            extra_of=lambda pid: (
                {"like": m["partners"][pid], "vector": list(m["vectors"][pid])}
                if pid in m["partners"]
                else None
            ),
        )
        for (a, b), n in m["pairs"].items():
            out.group("main", fingerprint([a, b]), v=n, x={"from": a, "to": b})
        out.facts(
            "main",
            note="9 维行为向量标准化后的欧氏距离；只比发言 ≥%d 条的前 %d 人；个人最近邻覆盖全部合格成员"
            % (minimum, ctx.param("threshold.person.twin_top")),
            referencePeople=list(m["reference"]),
            means=list(m["means"]),
            deviations=list(m["deviations"]),
        )
    elif op in ("rename", "roster", "avatar"):
        values = {}
        details = {}
        for pid in out.roster:
            row = m.people.get(pid)
            if row is None:
                continue
            if op == "rename":
                aliases = [name for name in row["aliases"] if name]
                values[pid] = len(aliases)
                details[pid] = {
                    "names": aliases,
                    "eligible": len(aliases) >= 2,
                    "messageCount": row["count"],
                }
            elif op == "roster":
                values[pid] = row["count"]
                ts = row["first_ts"]
                details[pid] = {
                    "chars": row["chars"],
                    "days": len(row["days"]),
                    "first": date_label(local_day(ts)) if ts else "",
                    "first_ts": ts,
                    "aliases": list(row["aliases"]),
                    "title": row["title"],
                }
            else:
                details[pid] = {"uin": row["uin"], "hasAddress": bool(row["uin"])}
        write_people(
            ctx,
            out,
            values,
            unit="个" if op == "rename" else "条" if op == "roster" else "",
            extra_of=details.get,
        )
        if op == "rename":
            note = "名字来自群名片、昵称、备注的并集；共 %d 人有多个名字" % sum(
                row["eligible"] for row in details.values()
            )
        elif op == "roster":
            note = "共 %d 人；aliases 是导出里出现过的全部名字" % len(values)
        else:
            note = "%d 人里 %d 个能对上号（头像资源由交付层按隐私设置提供）" % (
                len(details),
                sum(row["hasAddress"] for row in details.values()),
            )
        if details:
            out.facts("main", note=note)
    elif op == "mbti":
        floor = max(5, sample_min(ctx))
        raw = m["raw"]
        detail = m["details"]
        for pid in sorted(out.roster):
            n = ctx.count_of(pid)
            if n < floor:
                out.person("main", pid, n=n, minN=floor, state="insufficient")
            elif len(raw) < 4:
                out.person(
                    "main",
                    pid,
                    n=n,
                    minN=floor,
                    state="not_applicable",
                    reasonCode="reference_cohort_too_small",
                    x={"axes": {axis: round(value, 4) for axis, value in raw[pid].items()}},
                )
            else:
                out.person(
                    "main",
                    pid,
                    n=n,
                    minN=floor,
                    x={**thaw(detail[pid]), "value": detail[pid]["type"], "messageCount": n},
                )
        if len(raw) < 4:
            out.facts(
                "main",
                note="至少需要 4 位发言样本充分的成员，才能按群内中位数划分四轴",
                cohortPeople=len(raw),
            )
        else:
            from .evidence import classification_examples
            out.facts(
                "main",
                note="四轴按群内中位数切分：主动 @/回复占比高记 E，长文占比高记 S，视觉资源/消息比高记 T，活跃日占比高记 J，低者分别 I/N/F/P。发言 <%d 条标未定，距切点 <%d%% 标边界型（%d 人）；行为字母卡，不是心理测验"
                % (floor, int(ctx.param("threshold.play.mbti_edge_ratio") * 100), m["edge_people"]),
                cutoffs={axis: round(value, 4) for axis, value in m["cutoffs"].items()},
                cohortPeople=len(raw),
                typeGroups=classification_examples({pid:row["type"] for pid,row in detail.items()}, maximum=6),
            )
    else:
        raise ValueError(op)
