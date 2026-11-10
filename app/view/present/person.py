"""person presenter."""
from .common import select, row_payload, payload_base
from collections import Counter


def present(measure, output, roster=(), rule=None, ops=None):
    selected, effective = select(measure, output, roster, rule, ops)
    rows = [row_payload(row, output) for row in selected]
    for row in rows:
        pass
    payload = payload_base(output, ops, measure)
    if output.format.get("typeCounts"):
        all_cells = measure.get("rows", {}).values()
        types = Counter(cell.get("x", {}).get("type") for cell in all_cells)
        payload["undetermined"] = types.pop(None, 0)
        payload["types"] = [{"label": name, "value": value, "display": "%d 人" % value}
                            for name, value in sorted(types.items(), key=lambda item: (-item[1], item[0]))]
    payload["rows"] = rows
    return payload
