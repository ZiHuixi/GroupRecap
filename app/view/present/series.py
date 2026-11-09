"""series presenter."""
from .common import select, row_payload, payload_base


def present(measure, output, roster=(), rule=None, ops=None):
    selected, effective = select(measure, output, roster, rule, ops)
    rows = [row_payload(row, output) for row in selected]
    for row in rows:
        pass
        row.setdefault("x", row["key"])
    payload = payload_base(output, ops, measure)
    payload["points"] = rows
    return payload
