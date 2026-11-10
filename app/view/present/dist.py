"""dist presenter."""
from .common import select, row_payload, payload_base


def present(measure, output, roster=(), rule=None, ops=None):
    selected, effective = select(measure, output, roster, rule, ops)
    rows = [row_payload(row, output) for row in selected]
    for row in rows:
        row.setdefault("x", row.get("label", row["key"]))
    if output.format.get("share"):
        total = sum(cell.get("v", 0) for cell in measure.get("rows", {}).values())
        for row in rows:
            if total and not measure["rows"][row["key"]].get("d") and "value" in row:
                row["display"] += " · %.1f%%" % (100 * row["value"] / total)
    payload = payload_base(output, ops, measure)
    payload["bins"] = rows
    return payload
