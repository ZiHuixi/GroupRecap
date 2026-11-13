"""Project structure metric readings into named outputs."""

from .context import ratio, median
from .people import write_projection


def _pareto(metric, ctx, out) -> None:
    """前 20% 的人占了多少条。"""
    counts = metric["counts"]
    if len(counts) < 5:
        return
    total, top, share = (metric["total"], metric["top"], metric["share"])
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


def structure_recipe(op, metric, ctx, out):
    _pareto(metric, ctx, out)
