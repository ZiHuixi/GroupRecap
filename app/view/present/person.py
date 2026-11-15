"""person presenter."""
from .common import select, row_payload, payload_base
from collections import Counter


def behavior_maps(rows, cutoffs, cohort=None):
    """Display coordinates only; the four classifications remain analysis facts."""
    definitions = (("EI", "SN", "互动 / 消息", "长消息占比"),
                   ("TF", "JP", "图片表情 / 消息", "活跃日占比"))
    valid = [r for r in rows if r.get("state") in (None, "ok") and r.get("axes")]
    maps = []
    for x_axis, y_axis, x_label, y_label in definitions:
        maxima = {axis: max(cutoffs.get(axis, 0), max((r["axes"][axis] for r in (cohort or valid) if r.get("axes")), default=0))
                  for axis in (x_axis, y_axis)}
        def position(value, axis):
            maximum, cutoff = maxima[axis], cutoffs.get(axis, 0)
            if maximum == 0:
                return 0.0
            if cutoff <= 0:
                return value / maximum
            if maximum <= cutoff:
                return value / maximum
            return value / cutoff * .5 if value <= cutoff else .5 + (value-cutoff)/(maximum-cutoff)*.5
        maps.append({"xAxis": x_axis, "yAxis": y_axis, "xLabel": x_label, "yLabel": y_label,
                     "xMax": maxima[x_axis], "yMax": maxima[y_axis],
                     "xCutoff": cutoffs.get(x_axis, 0), "yCutoff": cutoffs.get(y_axis, 0),
                     "xSplit": position(cutoffs.get(x_axis, 0), x_axis),
                     "ySplit": position(cutoffs.get(y_axis, 0), y_axis),
                     "points": [{"key": r["key"], "x": position(r["axes"][x_axis], x_axis),
                                 "y": position(r["axes"][y_axis], y_axis)} for r in valid]})
    return maps


def present(measure, output, roster=(), rule=None, ops=None):
    selected, effective = select(measure, output, roster, rule, ops)
    rows = [row_payload(row, output) for row in selected]
    payload = payload_base(output, ops, measure)
    if output.format.get("typeCounts"):
        all_cells = measure.get("rows", {}).values()
        types = Counter(cell.get("x", {}).get("type") for cell in all_cells)
        payload["undetermined"] = types.pop(None, 0)
        payload["types"] = [{"label": name, "value": value, "display": "%d 人" % value}
                            for name, value in sorted(types.items(), key=lambda item: (-item[1], item[0]))]
        if payload.get("cutoffs"):
            cohort = [{**cell.get("x", {})} for cell in measure.get("rows", {}).values()]
            payload["behaviorMaps"] = behavior_maps(rows, payload["cutoffs"], cohort)
    payload["rows"] = rows
    return payload
