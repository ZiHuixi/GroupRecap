"""Personal projection includes explicit item/output and row states."""
from copy import deepcopy

from ..declare.registry import PERSON_OUTPUTS


def personal(analysis, pid):
    member = next((row for row in analysis["roster"] if row["pid"] == pid), None)
    if member is None:
        raise KeyError(pid)
    cells = {}
    for item_id, output_id in PERSON_OUTPUTS:
        state = analysis.get("results", {}).get(item_id)
        if not state:
            cell = {"state": "not_computed"}
        elif state["status"] != "ok":
            cell = {"state": state["status"], "reasonCode": state.get("reasonCode", "")}
        else:
            measure = analysis.get("measures", {}).get(item_id, {}).get(output_id)
            cell = deepcopy((measure or {}).get("rows", {}).get(pid, {"state": "no_result"}))
        cells.setdefault(item_id, {})[output_id] = cell
    return {"analysisId": analysis["analysisId"], "person": deepcopy(member), "cells": cells}
