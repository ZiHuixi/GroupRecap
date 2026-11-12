"""Project structure metric readings into named outputs."""

from .context import ratio, median

from .people import write_projection


def _gini(metric, ctx, out) -> None:
    """发言是不是高度集中。"""

    counts = metric["counts"]
    if metric["gini"] is None:
        return
    value = metric["gini"]
    note = "%d 个人的发言条数基尼系数；0 = 绝对平均，1 = 全是一个人说的" % len(counts)
    out.group("main", ".", v=round(value, 4), d="%.4f" % value)
    out.facts("main", note=note)


def _pareto(metric, ctx, out) -> None:
    """前 20% 的人占了多少条。"""

    counts = metric["counts"]
    if len(counts) < 5:
        return
    total, top, share = metric["total"], metric["top"], metric["share"]
    note = "%d 人里前 %d 人（前 20%%）说了 %d 条，占 %.1f%%" % (
        len(counts),
        top,
        int(sum(counts[:top])),
        share * 100.0,
    )
    out.group("main", ".", v=round(share * 100.0, 1), d="%.1f%%" % (share * 100.0))
    out.facts("main", note=note)
    out.detail("main", "0", v=len(counts), d="%d 人" % len(counts), x={"label": "人数"})
    out.detail("main", "1", v=top, d="%d 人" % top, x={"label": "前 20%"})
    out.detail(
        "main",
        "2",
        v=int(sum(counts[:top])),
        d="%d 条" % int(sum(counts[:top])),
        x={"label": "他们占的条数"},
    )


def _entropy(metric, ctx, out) -> None:
    """发言在 24 小时里摊得匀不匀。"""

    if not ctx.total:
        return
    value, ceiling = metric["entropy"], metric["ceiling"]
    note = "24 维小时分布的香农熵；上限 %.3f bit（完全摊平）" % ceiling
    out.group("main", ".", v=round(value, 4), d="%.3f bit" % value)
    out.facts("main", note=note)
    out.detail("main", "0", v=round(value, 4), d="%.3f bit" % value, x={"label": "实测"})
    out.detail("main", "1", v=round(ceiling, 4), d="%.3f bit" % ceiling, x={"label": "理论上限"})
    out.detail(
        "main",
        "2",
        v=round(ratio(value, ceiling), 4),
        d="%.1f%%" % (ratio(value, ceiling) * 100.0),
        x={"label": "占比"},
    )


def _hhi(metric, ctx, out) -> None:
    """发言集中度指数。"""

    if len(metric["counts"]) < 2:
        return
    value = metric["hhi"]
    note = "赫芬达尔指数（份额平方和）；越接近 0 越分散，1 表示一个人说了全部"
    out.group("main", ".", v=round(value, 4), d="%.4f" % value)
    out.facts("main", note=note)


def _density(metric, ctx, out) -> None:
    """@ 网络里实际连了多少条边。"""

    nodes, edges, possible, value = (
        metric["nodes"],
        metric["edges"],
        metric["possible"],
        metric["value"],
    )
    if value is None:
        return
    note = "%d 人、%d 条边；完全图会有 %.0f 条边" % (nodes, edges, possible)
    out.group("main", ".", v=round(value, 5), d="%.2f%%" % (value * 100.0))
    out.facts("main", note=note)
    out.detail("main", "0", v=nodes, d="%d 人" % nodes, x={"label": "人数"})
    out.detail("main", "1", v=edges, d="%d 条" % edges, x={"label": "实际边数"})
    out.detail("main", "2", v=int(possible), d="%d 条" % int(possible), x={"label": "完全图边数"})


def _length_entropy(metric, ctx, out) -> None:
    """消息长度分得散不散。"""

    if metric["buckets"] < 2:
        return
    values = range(metric["buckets"])
    value = metric["entropy"]
    note = "按 %d 字一桶算长度的香农熵；桶数 %d" % (
        ctx.param("threshold.struct.length_bucket"),
        len(values),
    )
    out.group("main", ".", v=round(value, 4), d="%.3f bit" % value)
    out.facts("main", note=note)
    out.detail("main", "0", v=len(values), d="%d 桶" % len(values), x={"label": "桶数"})


def _text_entropy(metric, ctx, out) -> None:
    """用词多样性。"""

    if metric["distinct"] < 10:
        return
    value, distinct = metric["entropy"], metric["distinct"]
    values = [metric["total"]]
    note = "%d 个不同词、共 %d 次出现的香农熵；越高越不重复" % (distinct, int(sum(values)))
    out.group("main", ".", v=round(value, 3), d="%.2f bit" % value)
    out.facts("main", note=note)
    out.detail("main", "0", v=distinct, d="%d 个" % distinct, x={"label": "不同词"})
    out.detail(
        "main", "1", v=int(sum(values)), d="%d 次" % int(sum(values)), x={"label": "出现次数"}
    )


def _zipf(metric, ctx, out) -> None:
    """词频分布是不是符合幂律。"""

    write_projection(
        ctx,
        out,
        lambda pid: _own_zipf(metric, pid),
        unit="",
        fmt=lambda value: "斜率 %.2f" % value,
        min_n=ctx.param("threshold.struct.zipf_person_min"),
    )
    items, slope, intercept = metric["group"]
    if len(items) < 50:
        return
    for index, (word, frequency) in enumerate(items):
        label = "第 %d 名" % (index + 1)
        out.group(
            "main", label, v=frequency, d="%d 次" % frequency, x={"label": label, "word": word}
        )
    note = "前 %d 个词的 log-log 线性拟合：斜率 %.2f、截距 %.2f（理想幂律斜率约 −1）" % (
        len(items),
        slope,
        intercept,
    )
    out.facts("main", note=note, slope=round(slope, 3), intercept=round(intercept, 3))


def _repeat_power(metric, ctx, out) -> None:
    """复读次数分布的长尾有多长。"""

    write_projection(ctx, out, lambda pid: _own_repeat_power(metric, pid), unit="段")
    lengths = metric["lengths"]
    if not lengths:
        return
    edges = (2, 3, 5, 10, 20, 50, float("inf"))
    labels = ("2 条", "3–4 条", "5–9 条", "10–19 条", "20–49 条", "50 条以上")
    for label, left, right in zip(labels, edges[:-1], edges[1:]):
        value = sum(1 for item in lengths if left <= item < right)
        out.group("main", label, v=value, d="%d 段" % value, x={"label": label})
    note = "复读事件共 %d 段，长度中位 %.0f 条、最长 %d 条" % (
        len(lengths),
        median([float(item) for item in lengths]),
        max(lengths),
    )
    out.facts("main", note=note)


def _own_zipf(metric, pid):
    row = metric["personal"].get(pid)
    if row is None:
        return None
    (items, slope, intercept), distinct = row
    if not items:
        return None
    return (
        round(slope, 3),
        "斜率 %.2f · %d 个词" % (slope, len(items)),
        {"words": len(items), "distinct": distinct},
        len(items),
    )


def _own_repeat_power(metric, pid):
    row = metric["personal"].get(pid)
    if row is None:
        return 0.0, "", None, 0
    best, n = row
    return (
        float(best),
        "最长一段 %d 条 · 参与 %d 段" % (best, n),
        {"segments": n, "longest": best},
        n,
    )


def structure_recipe(op, metric, ctx, out):
    functions = {
        "gini": _gini,
        "pareto": _pareto,
        "entropy": _entropy,
        "hhi": _hhi,
        "density": _density,
        "lengthEntropy": _length_entropy,
        "textEntropy": _text_entropy,
        "zipf": _zipf,
        "repeatPower": _repeat_power,
    }
    functions[op](metric, ctx, out)
