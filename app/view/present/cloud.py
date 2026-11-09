"""cloud presenter."""
from .common import select, row_payload, payload_base


def present(measure, output, roster=(), rule=None, ops=None):
    selected, effective = select(measure, output, roster, rule, ops)
    rows = [row_payload(row, output) for row in selected]
    for row in rows:
        pass
        row.setdefault("word", row["key"])
        row.setdefault("label", row["word"])
    payload = payload_base(output, ops, measure)
    payload["words"] = rows
    return payload
