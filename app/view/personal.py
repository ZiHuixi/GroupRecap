"""Personal views over Analysis v2 facts, including explicit row states."""
from copy import deepcopy

from ..declare.registry import DOMAIN_NAMES, PERSON_OUTPUTS, ITEMS_BY_ID
from ..declare.history import personal_source, output_notice
from ..declare.rules import default_rule
from .availability import has_payload
from .blocks import blocks
from .names import extra_names, extra_display
from .roster import summary


def _rank_values(values, sort):
    if sort == "none":
        return None
    sign = -1.0 if sort == "desc" else 1.0
    picked = []
    for index, value in enumerate(values):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        number = abs(float(value)) if sort == "absdesc" else float(value)
        picked.append((sign * number, index))
    picked.sort()
    ranks = [None] * len(values)
    previous = None
    rank = 0
    for position, (number, index) in enumerate(picked):
        if position == 0 or number != previous:
            previous, rank = number, position + 1
        ranks[index] = rank
    if not picked:
        return None
    values_by_index = [values[index] for _, index in picked]
    return {"ranks": ranks, "of": len(picked),
            "avg": round(sum(float(value) for value in values_by_index) / len(values_by_index), 2)}


def _group_items(analysis):
    item_ids = [item_id for item_id, item in ITEMS_BY_ID.items()
                if item.outputs["main"].subject == "group"]
    rendered = blocks(analysis, items=item_ids, output="main")["blocks"]
    result = {}
    for item_id, outputs in rendered.items():
        declaration = ITEMS_BY_ID[item_id].outputs["main"]
        payload = outputs.get("main")
        if isinstance(payload, dict) and has_payload(payload, declaration.prim):
            result[item_id] = payload
    return result


def personal(analysis, pid):
    roster = list(analysis["roster"])
    members = {row["pid"]: row for row in roster}
    roster_ids = [row["pid"] for row in roster]
    roster_index = {owner: index for index, owner in enumerate(roster_ids)}
    member = members.get(pid)
    if member is None:
        raise KeyError(pid)
    cells, items, rankings, diagnostics = {}, [], {}, []
    shape = {}
    for item_id, output_id in PERSON_OUTPUTS:
        state = analysis.get("results", {}).get(item_id)
        if not state:
            cell = {"state": "not_computed"}
        else:
            item = ITEMS_BY_ID[item_id]
            output = item.outputs[output_id]
            if state["status"] != "ok":
                cell = {"state": state["status"], "reasonCode": state.get("reasonCode", "")}
            else:
                declaration, measure = personal_source(analysis, item, output_id)
                output = declaration
                rows = (measure or {}).get("rows", {})
                cell = deepcopy(rows.get(pid, {"state": "no_result"}))
                if cell.get("x"):
                    cell["x"] = extra_names(cell["x"], declaration, members)
                    if not cell.get("d") and (derived := extra_display(cell["x"], declaration)):
                        cell["d"] = derived
                sort = default_rule(declaration)["rank"]
                rank = _rank_values([(rows.get(owner) or {}).get("v") for owner in roster_ids], sort)
                if rank is not None:
                    rankings.setdefault(item_id, {})[output_id] = {
                        "rank": rank["ranks"][roster_index[pid]], "of": rank["of"], "avg": rank["avg"]}
                if item_id in ("time.hour", "time.weekday"):
                    bins = (cell.get("x") or {}).get("bins")
                    if isinstance(bins, list):
                        shape["hour" if item_id == "time.hour" else "week"] = bins
                    cell["x"].pop("bins", None)
                if not cell.get("d"):
                    if cell.get("state") == "insufficient":
                        cell["d"] = "需要 %s 个样本，目前 %s 个" % (cell.get("minN", 0), cell.get("n", 0))
                    elif cell.get("state") == "not_applicable":
                        cell["d"] = "不适用"
            unit = str(output.format.get("unit", ""))
            rows = analysis.get("measures", {}).get(item_id, {}).get(output_id, {}).get("rows", {})
            items.append({
                "itemId": item_id, "outputId": output_id, "name": item.name,
                "unit": unit, "prim": output.prim, "domain": item.domain,
                "domainName": DOMAIN_NAMES.get(item.domain, item.domain),
                "tier": item.grade, "sort": default_rule(output)["rank"],
                "minN": max((value.get("minN", 0) for value in rows.values()), default=0),
                "desc": item.desc,
                "designUnit": str(item.outputs["main"].format.get("unit", "")),
                "note": output_notice(item_id, state, output_id),
            })
        cells.setdefault(item_id, {})[output_id] = cell
        notice = output_notice(item_id, state or {}, output_id)
        if notice:
            diagnostics.append({"itemId": item_id, "outputId": output_id, "code": "historical_emoji_scope", "message": notice})
    return {"analysisId": analysis["analysisId"], "addressing": analysis["addressing"],
            "person": deepcopy(member), "cells": cells, "items": items,
            "rankings": rankings, "shape": shape, "group": summary(analysis),
            "groupItems": _group_items(analysis), "diagnostics": diagnostics}
