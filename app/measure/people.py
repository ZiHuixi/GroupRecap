"""Write complete personal facts without a ranking, payload or ledger stage."""
from copy import deepcopy

from .context import fmt_num


def write_unavailable(ctx, out):
    """Record the declared sample floor even when no value can be calculated."""
    write_people(ctx, out, {}, min_n=ctx._floors.get(out.item.id, 0), absent=None)


def write_people(ctx, out, scored, *, unit="", fmt=None, min_n=0,
                 n_of=None, extra_of=None, roster=None, text_of=None, absent=0.0):
    output_id = "main" if out.item.outputs["main"].subject == "person" else "personal"
    if output_id not in out.item.outputs:
        raise ValueError("This item has no personal output")
    people = list(roster) if roster is not None else list(dict.fromkeys(
        [*ctx.keys_of(), *(pid for pid in scored if pid in out.roster)]))
    people = [pid for pid in people if pid not in getattr(ctx, "hidden_keys", ())]
    for pid in people:
        count = int(n_of(pid)) if min_n and n_of is not None else ctx.count_of(pid)
        if min_n and count < min_n:
            out.person(output_id, pid, n=count, minN=min_n, state="insufficient")
            continue
        value = scored.get(pid)
        if value is None:
            value = absent
        cell = {"n": count}
        if min_n:
            cell["minN"] = min_n
        if type(value) in (int, float):
            cell["v"] = value
        elif value is not None:
            cell["x"] = {"value": deepcopy(value)}
        text = text_of(pid) if text_of is not None else None
        if text is None and fmt is not None and value is not None:
            candidate = fmt(value)
            if candidate != fmt_num(value, unit):
                text = candidate
        if text:
            cell["d"] = text
        extra = extra_of(pid) if extra_of else None
        if extra:
            cell.setdefault("x", {}).update(deepcopy(extra))
        if not any(key in cell for key in ("v", "d", "x")):
            cell["state"] = "not_applicable"
        out.person(output_id, pid, **cell)


def write_projection(ctx, out, compute, *, unit="", fmt=None, min_n=0, absent=0.0):
    from .projection import collect
    values, labels, extras, counts = collect(ctx, compute)
    write_people(ctx, out, values, unit=unit, fmt=fmt, min_n=min_n,
                 n_of=(lambda pid: counts.get(pid, 0)) if min_n else None,
                 text_of=labels.get if labels else None,
                 extra_of=extras.get if extras else None, absent=absent)
