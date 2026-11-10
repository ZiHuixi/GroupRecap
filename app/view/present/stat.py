"""Scalar and optional detail facts."""
from .common import row_payload, payload_base, display


def present(measure, output, roster=(), rule=None, ops=None):
    payload = payload_base(output, ops, measure)
    payload.update(row_payload({"key": ".", **measure.get("rows", {}).get(".", {})}, output))
    if measure.get("detail"):
        raw_cells = {row["key"]: row["cell"] for row in measure["detail"]}
        payload["detail"] = [row_payload({"key": row["key"], **row["cell"]}, output) for row in measure["detail"]]
        for row in payload["detail"]:
            fmt = output.format.get("detailFormats", {}).get(row["key"])
            if fmt and not raw_cells[row["key"]].get("d"):
                row["display"] = display(row.get("value"), fmt)
    return payload
