"""Record with typed identity/time/text fields."""
from .stat import present as scalar


def present(measure, output, roster=(), rule=None, ops=None):
    payload = scalar(measure, output, roster, rule, ops)
    members = {row["pid"]: row for row in roster}
    if "pid" in payload:
        payload["who"] = members.get(payload["pid"], {}).get("name", payload["pid"])
    reference = output.format.get("transitionFrom")
    if reference and payload.get(reference):
        name = members.get(payload[reference], {}).get("name", payload[reference])
        payload["text"] = name + " → " + payload.get("who", "")
    return payload
