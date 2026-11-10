"""pairs presenter."""
from .common import select, row_payload, payload_base


def present(measure, output, roster=(), rule=None, ops=None):
    selected, effective = select(measure, output, roster, rule, ops)
    rows = [row_payload(row, output) for row in selected]
    field = output.format.get("durationTo")
    if field:
        for row in rows:
            if type(row.get(field)) in (int, float):
                row["to"] = row["toName"] = "%.1f 小时" % row[field]
    payload = payload_base(output, ops, measure)
    payload["pairs"] = rows
    return payload
