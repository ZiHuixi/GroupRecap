"""Primitive-independent formatting and stable row selection."""
from copy import deepcopy
from math import floor
import re

from ...declare.rules import merge_rules
from ...infra.formatting import human_bytes
from ..names import extra_names, extra_display
from ..ops import OPS


def numeric(value):
    return type(value) in (int, float)


def display(value, fmt):
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "是" if value else "否"
    if not numeric(value):
        text = str(value)
        return text[:fmt["truncate"]] if fmt.get("truncate") else text
    value *= fmt.get("scale", 1)
    if fmt.get("style") == "hours":
        return "%.0f 分钟" % (value*60) if value < 1 else "%.1f 小时" % value if value < 24 else "%.1f 天" % (value/24)
    if fmt.get("style") == "bytes":
        return human_bytes(value, fmt.get("digits", 1))
    if fmt.get("style") == "percent":
        return f'{value * 100:.{fmt.get("digits", 1)}f}%'
    digits = fmt.get("digits", 1)
    text = f"{int(value):,}" if value == int(value) else f"{value:,.{digits}f}"
    return text + fmt.get("unit", "")


def select(measure, output, roster, override=None, ops=None):
    rule = merge_rules(output, override)
    members = {row["pid"]: row for row in roster}
    rows = []
    for key, cell in measure.get("rows", {}).items():
        value = cell.get("v")
        eligibility = output.format.get("eligibleField")
        if eligibility and rule["filter"] != "all" and cell.get("x", {}).get(eligibility) is False:
            continue
        if output.prim == "rank" and cell.get("state") in ("insufficient", "not_applicable"):
            continue
        if output.prim != "person" and rule["filter"] in ("nonzero", "positive") and not numeric(value):
            continue
        if numeric(value) and (rule["filter"] == "nonzero" and value == 0 or rule["filter"] == "positive" and value <= 0):
            continue
        row = {"key": key, **deepcopy(cell)}
        if output.subject == "person":
            row["name"] = members.get(key, {}).get("name", key)
        if row.get("x"):
            row["x"] = extra_names(row["x"], output, members)
        rows.append(row)
    pct = rule.get("pct")
    if pct is not None:
        if not isinstance(pct, dict) or pct.get("side") not in ("low", "high") or not numeric(pct.get("q")) or not 0 <= pct["q"] <= 1:
            raise ValueError("pct requires q in [0,1] and side low/high")
        values = sorted(row["v"] for row in rows if numeric(row.get("v")))
        if values:
            pos = (len(values) - 1) * pct["q"]
            lower = floor(pos)
            threshold = values[lower] + (values[min(lower + 1, len(values) - 1)] - values[lower]) * (pos - lower)
            rows = [row for row in rows if numeric(row.get("v")) and (row["v"] <= threshold if pct["side"] == "low" else row["v"] >= threshold)]
        else:
            rows = []
    rank = rule["rank"]
    if rank == "none":
        axis = output.format.get("axis", "key")
        order = output.format.get("order")
        indices = {str(key): i for i, key in enumerate(order or ())}
        def axis_key(row):
            key = row["key"]
            if order:
                return indices.get(key, len(indices)), key
            if axis == "number":
                return float(key)
            if axis == "natural":
                return tuple(int(part) if part.isdecimal() else part for part in re.split(r"(\d+)", key))
            return key
        rows.sort(key=axis_key)
    else:
        rows.sort(key=lambda row: (not numeric(row.get("v")), score(row.get("v"), rank), row["key"]))
        assign_ranks(rows, rank)
    ops = ops or {}
    limit = ops.get("limit")
    if limit is not None and (type(limit) is not int or not 1 <= limit <= 5000):
        raise ValueError("Invalid instance limit")
    if "drop" in OPS[output.prim] and isinstance(ops.get("drop"), list):
        omitted = {key for key in ops["drop"] if isinstance(key, str)}
        rows = [row for row in rows if row["key"] not in omitted]
    # Presentation omissions fill from the complete candidate pool. They do
    # not change statistical ranks (shared with personal reports).
    top = limit if limit is not None else rule.get("top")
    if top is not None:
        rows = rows[:top]
    for row in rows:
        patch = ops.get("rename", {}).get(row["key"], {})
        for field in ("name", "label", "word"):
            if isinstance(patch.get(field), str):
                row[field] = patch[field][:120]
    return rows, rule


def score(value, rank):
    if not numeric(value):
        return 0
    return value if rank == "asc" else -abs(value) if rank == "absdesc" else -value


def assign_ranks(rows, rank):
    previous, number = object(), 0
    for position, row in enumerate(rows, 1):
        if not numeric(row.get("v")):
            row.pop("rank", None)
            continue
        current = score(row["v"], rank)
        if current != previous:
            number, previous = position, current
        row["rank"] = number


def expand_hour_details(extra):
    """Restore the 24 independent detail objects expected by both reader APIs."""
    if "hoursByIndex" in extra:
        details = extra.pop("hoursByIndex")
        extra["hours"] = [
            details[str(hour)] if str(hour) in details else
            {"images": 0, "expressions": 0, "people": 0, "members": [], "types": []}
            for hour in range(24)
        ]


def row_payload(row, output):
    cell = deepcopy(row)
    extras = cell.pop("x", {})
    if output.schema == "time.hour/personal":
        expand_hour_details(extras)
    value = cell.pop("v", None)
    note = cell.pop("d", None)
    # 旧快照的 d 把被引用频次写成了百分比，按原始每条读数重新格式化。
    if output.schema == "social.cited/main" and numeric(value):
        note = None
    payload = dict(extras, **cell)
    if value is not None:
        payload["value"] = value
    if payload.get("state") == "insufficient":
        payload["display"] = f'需要 {payload["minN"]} 个样本，目前 {payload["n"]} 个'
    elif payload.get("state") == "not_applicable":
        payload["display"] = note or "不适用"
    else:
        payload["display"] = note or extra_display(payload, output, value) or display(payload.get("value"), output.format)
        if not note:
            for field, fmt in output.format.get("details", ()):
                if field in payload:
                    payload["display"] += " · " + fmt.get("prefix", "") + display(payload[field], fmt) + fmt.get("suffix", "")
    return payload


def payload_base(output, ops, measure=None):
    omitted = output.format.get("omitFacts", ())
    result = {key: deepcopy(value) for key, value in (measure or {}).get("facts", {}).items() if key not in omitted}
    result.update(prim=output.prim, unit=output.format.get("unit", ""))
    for key in ("unit", "note"):
        if isinstance((ops or {}).get(key), str):
            result[key] = ops[key][:120]
    return result
