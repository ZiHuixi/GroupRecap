"""pairs presenter."""
from .common import select, row_payload, payload_base, display


def present(measure, output, roster=(), rule=None, ops=None):
    selected, effective = select(measure, output, roster, rule, ops)
    rows = [row_payload(row, output) for row in selected]
    if output.format.get("countTo"):
        for row in rows:
            row["to"] = row["toName"] = display(row.get("value"), output.format)
    if output.format.get("metricValues"):
        for row in rows:
            if "before" in row and "after" in row:
                fmt = {"unit": row.get("unit", "")}
                row["from"] = row.get("metric", row["key"])
                row["fromName"] = display(row["before"], fmt)
                row["to"] = row["toName"] = display(row["after"], fmt)
                row["display"] = row["fromName"] + " → " + row["toName"] + "（%+.1f%%）" % row["value"]
    field = output.format.get("durationTo")
    if field:
        for row in rows:
            if type(row.get(field)) in (int, float):
                row["to"] = row["toName"] = "%.1f 小时" % row[field]
    payload = payload_base(output, ops, measure)
    payload["pairs"] = rows
    return payload
