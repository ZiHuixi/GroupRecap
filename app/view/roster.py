"""Member ordering/rank is derived from message facts, not separately persisted."""
from copy import deepcopy


def roster(analysis):
    rows = sorted(deepcopy(analysis.get("roster", [])), key=lambda row: (-row.get("messages", 0), row["pid"]))
    previous, rank = None, 0
    for position, row in enumerate(rows, 1):
        count = row.get("messages", 0)
        if count != previous:
            previous, rank = count, position
        row["volumeRank"] = rank
    return rows


def summary(analysis):
    """Report scope presented to member readers without duplicating facts."""
    group = analysis["group"]
    selected = group.get("selectedRange", group.get("range", []))
    return {
        "name": group.get("name", ""),
        "id": str(group.get("id", "")),
        "range": list(group.get("range", [])),
        "selectedRange": list(selected),
        "days": group.get("days", 0),
        "selectedDays": group.get("selectedDays", 0),
        "totalMessages": group.get("totalMessages", 0),
        "scopeMessages": group.get("scopeMessages", group.get("totalMessages", 0)),
        "analyzedMessages": group.get("analyzedMessages", 0),
        "people": len(analysis.get("roster", [])),
    }
