"""Record with typed identity/time/text fields."""
from .stat import present as scalar


def present(measure, output, roster=(), rule=None, ops=None):
    payload = scalar(measure, output, roster, rule, ops)
    members = {row["pid"]: row for row in roster}
    if "pid" in payload:
        payload["who"] = members.get(payload["pid"], {}).get("name", payload["pid"])
    return payload
