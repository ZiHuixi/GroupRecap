"""Record with typed identity/time/text fields."""
from .stat import present as scalar


def present(measure, output, roster=(), rule=None, ops=None):
    payload = scalar(measure, output, roster, rule, ops)
    candidate_limit = output.format.get("candidateLimit")
    if candidate_limit and "candidates" in payload:
        candidates = payload["candidates"]
        payload["candidateCount"] = len(candidates)
        payload["candidates"] = sorted(
            candidates,
            key=lambda row: (-row["z"], -row["count"], row["word"], row["day"]),
        )[:candidate_limit]
    members = {row["pid"]: row for row in roster}
    if "pid" in payload:
        payload["who"] = members.get(payload["pid"], {}).get("name", payload["pid"])
    reference = output.format.get("whoMembers")
    if reference and reference in payload:
        payload["who"] = "、".join(members.get(pid, {}).get("name", pid)
                                  for pid in payload[reference][:output.format.get("whoLimit")])
    reference = output.format.get("whoCount")
    if reference and reference in payload:
        payload["who"] = "%d 人" % payload[reference]
    reference = output.format.get("transitionFrom")
    if reference and payload.get(reference):
        name = members.get(payload[reference], {}).get("name", payload[reference])
        payload["text"] = name + " → " + payload.get("who", "")
    reference = output.format.get("replyAfter")
    if reference and payload.get(reference):
        name = members.get(payload[reference], {}).get("name", payload[reference])
        payload["text"] = "%s 隔了 %.1f 天才回复「%s」" % (name, payload["days"], payload.get("sample", ""))
    return payload
