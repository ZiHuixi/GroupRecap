"""Every check retains its value, state and hint."""
from .common import row_payload, payload_base


def present(measure, output, roster=(), rule=None, ops=None):
    payload = payload_base(output, ops, measure)
    payload["checks"] = [row_payload({"key": row["key"], **row["cell"]}, output) for row in measure.get("detail", [])]
    return payload
