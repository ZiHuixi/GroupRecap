"""Computation registration and migration of existing calculator results to facts.

The row adapter is temporary while domain calculators move to Emit directly. It
never imports presenters and does not persist the old blocks/ledger containers.
"""
from __future__ import annotations

from copy import deepcopy
from importlib import import_module
import json

from ..declare.registry import DOMAIN_ORDER, ITEMS_BY_ID

CALCULATORS = {}


def register_item(item_id, **metadata):
    if item_id not in ITEMS_BY_ID:
        raise ValueError("Unrecognized calculator: " + item_id)

    def register(fn):
        if item_id in CALCULATORS:
            raise ValueError("Duplicate calculator: " + item_id)
        CALCULATORS[item_id] = fn
        fn.direct_emit = bool(metadata.get("native", False))
        fn.source_context = metadata.get("context") == "sources"
        return fn
    return register


def load_calculators():
    for domain in DOMAIN_ORDER:
        import_module(".domains." + domain, __package__)
    if set(CALCULATORS) != set(ITEMS_BY_ID):
        raise ValueError("Calculator/catalog mismatch")
    return CALCULATORS


def cell_from_row(row):
    cell = {}
    value = row.get("value")
    if type(value) in (int, float):
        cell["v"] = value
    extra = {key: deepcopy(value) for key, value in row.items()
             if key not in ("rank", "key", "value", "display", "uin", "sender_key", "prim", "unit", "note", "detail", "checks")}
    if "value" in row and type(value) not in (int, float):
        extra["value"] = deepcopy(value)
    if row.get("display"):
        cell["d"] = str(row["display"])
    if extra:
        cell["x"] = extra
    return cell or {"state": "not_applicable"}


def emit_calculator_result(ctx, out, payload):
    item = out.item
    personal_id = "main" if item.outputs["main"].subject == "person" else "personal"
    if personal_id in item.outputs:
        ledger = ctx._ledger.get(item.id, {})
        values = ledger.get("v", {})
        floor = ledger.get("minN", ctx._floors.get(item.id, 0))
        for pid in ctx.keys_of():
            value = values.get(pid)
            count = ledger.get("n", {}).get(pid, ctx.count_of(pid))
            cell = {"n": count}
            if floor and count < floor:
                cell.update(state="insufficient", minN=floor)
            elif type(value) in (int, float):
                cell["v"] = value
            elif value is not None:
                cell["x"] = {"value": deepcopy(value)}
            if floor:
                cell["minN"] = floor
            if pid in ledger.get("d", {}):
                cell["d"] = ledger["d"][pid]
            if pid in ledger.get("x", {}):
                cell.setdefault("x", {}).update(deepcopy(ledger["x"][pid]))
            if item.id in ("time.hour", "time.weekday"):
                bins = ctx.hour_vector(pid) if item.id == "time.hour" else ctx.weekday_vector(pid)
                cell.setdefault("x", {})["bins"] = list(bins)
            if not any(key in cell for key in ("v", "d", "x", "state")):
                cell["state"] = "not_applicable"
            out.person(personal_id, pid, **cell)
    if not payload:
        return
    prim = item.outputs["main"].prim
    metadata = {key: deepcopy(value) for key, value in payload.items()
                if key not in ("prim", "unit", "rows", "words", "pairs", "bins", "points", "cells", "nodes", "edges", "checks", "detail", "value", "display", "left", "right")}
    if metadata:
        # These explanations contain calculated sample counts/thresholds. They
        # are retained during migration instead of silently losing information.
        out.facts("main", **metadata)
    if prim == "graph":
        for index, row in enumerate(payload.get("nodes", [])):
            key = str(row.get("key", row.get("id", index)))
            out.group("main", key, **cell_from_row(row))
        for index, row in enumerate(payload.get("edges", [])):
            out.edge("main", str(row.get("key", index)), str(row["source"]), str(row["target"]),
                     v=row.get("value"), x={k: deepcopy(v) for k, v in row.items() if k not in ("source", "target", "value", "key")})
    elif prim in ("meta", "stat", "record", "compare"):
        if prim in ("stat", "record"):
            out.group("main", ".", **cell_from_row(payload))
        elif prim == "compare":
            for side in ("left", "right"):
                if side in payload:
                    out.group("main", side, **cell_from_row(payload[side]))
        for index, row in enumerate(payload.get("checks", payload.get("detail", []))):
            out.detail("main", str(row.get("key", index)), **cell_from_row(row))
    elif item.outputs["main"].subject == "group":
        slot = {"rank": "rows", "person": "rows", "cloud": "words", "pairs": "pairs", "dist": "bins", "series": "points", "calendar": "cells"}[prim]
        for index, row in enumerate(payload.get(slot, [])):
            key = next((str(row[k]) for k in ("key", "word", "date", "x", "label") if row.get(k) is not None), str(index))
            cell = cell_from_row(row)
            if prim == "calendar":
                key = str(row.get("date", row.get("x", index)))
                if "y" in row:
                    key = json.dumps([row.get("x"), row["y"]], ensure_ascii=False, separators=(",", ":"))
                if row.get("key") in out.roster:
                    cell.setdefault("x", {})["pid"] = row["key"]
            if item.outputs["main"].format.get("axis") == "number":
                key = str(index)
            out.group("main", key, **cell)


def computations(context_factory):
    calculators = load_calculators()
    result = {}
    for item_id, calculator in calculators.items():
        def compute(context, out, calculator=calculator, item_id=item_id):
            if calculator.direct_emit and calculator.source_context:
                calculator(context, out)
                return
            ctx = context_factory(context)
            ctx.current_item = item_id
            if calculator.direct_emit:
                calculator(ctx, out)
                return
            payload = calculator(ctx)
            emit_calculator_result(ctx, out, payload)
        result[item_id] = compute
    return result
