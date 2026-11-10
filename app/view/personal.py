"""Personal projection includes explicit item/output and row states."""
from copy import deepcopy

from ..declare.registry import PERSON_OUTPUTS, ITEMS_BY_ID
from ..declare.history import personal_source, output_notice
from .names import extra_names, extra_display


def personal(analysis, pid):
    members = {row["pid"]: row for row in analysis["roster"]}
    member = members.get(pid)
    if member is None:
        raise KeyError(pid)
    cells, diagnostics = {}, []
    for item_id, output_id in PERSON_OUTPUTS:
        state = analysis.get("results", {}).get(item_id)
        if not state:
            cell = {"state": "not_computed"}
        elif state["status"] != "ok":
            cell = {"state": state["status"], "reasonCode": state.get("reasonCode", "")}
        else:
            declaration, measure = personal_source(analysis, ITEMS_BY_ID[item_id], output_id)
            cell = deepcopy((measure or {}).get("rows", {}).get(pid, {"state": "no_result"}))
            if cell.get("x"):
                cell["x"] = extra_names(cell["x"], declaration, members)
                if not cell.get("d") and (derived := extra_display(cell["x"], declaration)):
                    cell["d"] = derived
        cells.setdefault(item_id, {})[output_id] = cell
        notice = output_notice(item_id, state or {}, output_id)
        if notice:
            diagnostics.append({"itemId": item_id, "outputId": output_id, "code": "historical_emoji_scope", "message": notice})
    return {"analysisId": analysis["analysisId"], "person": deepcopy(member), "cells": cells, "diagnostics": diagnostics}
