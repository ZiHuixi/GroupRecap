"""Scalar and optional detail facts."""
from .common import row_payload, payload_base


def present(measure, output, roster=(), rule=None, ops=None):
    payload = payload_base(output, ops, measure)
    payload.update(row_payload({"key": ".", **measure.get("rows", {}).get(".", {})}, output))
    if measure.get("detail"):
        payload["detail"] = [row_payload({"key": row["key"], **row["cell"]}, output) for row in measure["detail"]]
    return payload
