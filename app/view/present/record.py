"""Record with typed identity/time/text fields."""
from .common import row_payload
from .stat import present as scalar


def ordered_candidates(candidates):
    return sorted(candidates, key=lambda row: (-row["z"], -row["count"], row["word"], row["day"]))


def present(measure, output, roster=(), rule=None, ops=None):
    payload = scalar(measure, output, roster, rule, ops)
    candidate_limit = output.format.get("candidateLimit")
    if candidate_limit and "candidates" in payload:
        candidates = payload["candidates"]
        payload["candidateCount"] = len(candidates)
        candidates = ordered_candidates(candidates)
        dropped = (ops or {}).get("drop", [])
        shown = [row for row in candidates if row["word"] not in dropped] if isinstance(dropped, list) else candidates
        payload["candidates"] = shown[:candidate_limit]
        if shown != candidates:
            # The summary follows the first visible candidate, including
            # renderers that read only the scalar record.
            for field in ("text", "day", "z", "value", "display"):
                payload.pop(field, None)
            if shown:
                best = shown[0]
                payload.update(row_payload({"v": best["count"], "x": {"text": best["word"],
                               "day": best["day"], "z": best["z"]}}, output))
    members = {row["pid"]: row for row in roster}
    if "records" in payload:
        drop = (ops or {}).get("drop")
        omitted = {key for key in drop if isinstance(key, str)} if isinstance(drop, list) else set()
        payload["records"] = [dict(row, key=f"record:{index}",
                                   label=row.get("text", "").splitlines()[0][:80] if row.get("text") else
                                   members.get(row.get("pid"), {}).get("name", f"第 {index + 1} 条"))
                              for index, row in enumerate(payload["records"]) if f"record:{index}" not in omitted]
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
