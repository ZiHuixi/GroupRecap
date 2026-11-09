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
