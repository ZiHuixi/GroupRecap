"""series presenter."""
from .common import select, row_payload, payload_base
from copy import deepcopy


def present(measure, output, roster=(), rule=None, ops=None):
    # The first migration revision retained a series ordinate as typed x.y.
    # Read it explicitly while those calculators move to canonical v writes.
    measure = deepcopy(measure)
    for cell in measure.get("rows", {}).values():
        ordinate = cell.get("x", {}).get("y")
        if "v" not in cell and type(ordinate) in (int, float):
            cell["v"] = ordinate
    selected, effective = select(measure, output, roster, rule, ops)
    rows = [row_payload(row, output) for row in selected]
    for row in rows:
        row.setdefault("x", row["key"])
    payload = payload_base(output, ops, measure)
    payload["points"] = rows
    payload["axis"] = "x"
    return payload
