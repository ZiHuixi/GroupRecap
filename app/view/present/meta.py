"""Every check retains its value, state and hint."""
from .common import row_payload, payload_base


def present(measure, output, roster=(), rule=None, ops=None):
    payload = payload_base(output, ops, measure)
    drop = (ops or {}).get("drop")
    omitted = {key for key in drop if isinstance(key, str)} if isinstance(drop, list) else set()
    if omitted and not isinstance((ops or {}).get("note"), str):
        payload.pop("note", None)
    payload["checks"] = [row_payload({"key": row["key"], **row["cell"]}, output)
                         for row in measure.get("detail", []) if row["key"] not in omitted]
    return payload
