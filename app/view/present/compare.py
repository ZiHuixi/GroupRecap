"""Two complete comparison sides, never inferred from a single delta."""
from .common import row_payload, payload_base


def present(measure, output, roster=(), rule=None, ops=None):
    payload = payload_base(output, ops, measure)
    for side in ("left", "right"):
        if side in measure.get("rows", {}):
            payload[side] = row_payload({"key": side, **measure["rows"][side]}, output)
    return payload
