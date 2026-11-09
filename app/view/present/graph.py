"""Graph view preserves endpoint integrity after node selection."""
from copy import deepcopy
from .common import select, row_payload, payload_base


def present(measure, output, roster=(), rule=None, ops=None):
    selected, effective = select(measure, output, roster, rule, ops)
    nodes = [row_payload(row, output) for row in selected]
    keys = {row["key"] for row in nodes}
    edges = []
    for edge in measure.get("edges", []):
        if edge["source"] not in keys or edge["target"] not in keys:
            continue
        row = deepcopy(edge)
        if "v" in row:
            row["value"] = row.pop("v")
        edges.append(row)
    payload = payload_base(output, ops, measure)
    payload.update(nodes=nodes, edges=edges)
    return payload
