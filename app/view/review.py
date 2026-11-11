"""Complete, read-only candidates for contextual statistical review."""
from ..declare.registry import ITEMS_BY_ID
from .blocks import blocks
from .present.common import select, row_payload


def review_catalog(analysis):
    rows = []
    for item in ITEMS_BY_ID.values():
        for output_id, output in item.outputs.items():
            result = analysis.get("results", {}).get(item.id, {})
            measure = analysis.get("measures", {}).get(item.id, {}).get(output_id)
            rows.append({"source": item.id + "::" + output_id, "itemId": item.id,
                         "name": item.name, "outputId": output_id, "domain": item.domain,
                         "subject": output.subject, "prim": output.prim,
                         "status": result.get("outputStates", {}).get(output_id, {}).get("status", result.get("status", "not_computed")),
                         "count": len((measure or {}).get("rows", {})) or len((measure or {}).get("detail", []))})
    return rows


def review_rows(analysis, source, query="", offset=0, limit=100):
    item_id, output_id = source.split("::")
    output = ITEMS_BY_ID[item_id].outputs[output_id]
    view = blocks(analysis, items=[item_id], output=output_id, rule={"top": None})
    measure = analysis.get("measures", {}).get(item_id, {}).get(output_id)
    if view["diagnostics"] or measure is None:
        return {"rows": [], "total": 0, "diagnostics": view["diagnostics"], "payload": {}}
    rendered = view["blocks"].get(item_id, {}).get(output_id, {})
    if output.prim == "meta":
        rows = [{"key": cell["key"], "label": cell.get("label", cell["key"]),
                 "display": cell["display"], "state": "ok" if cell.get("ok", True) else "check",
                 "hint": cell.get("hint", "")} for cell in rendered.get("checks", [])]
        rows = [row for row in rows if query.casefold() in (row["label"] + " " + row["display"]).casefold()]
        return {"rows": rows[offset:offset + limit], "total": len(rows), "diagnostics": [],
                "payload": {"note": rendered.get("note", "")}}
    selected, _ = select(measure, output, analysis["roster"], {"top": None})
    # Retain the presentation's qualification/ranking policy. Rows excluded
    # by that policy remain inspectable, without an invented rank.
    included = {row["key"] for row in selected}
    members = {row["pid"]: row for row in analysis["roster"]}
    for key, cell in measure.get("rows", {}).items():
        if key not in included:
            selected.append({**cell, "key": key, "name": members.get(key, {}).get("name", key),
                             "state": cell.get("state", "not_ranked")})
    rows = []
    for row in selected:
        formatted = row_payload(row, output)
        label = row.get("name") or row.get("x", {}).get("word") or row.get("x", {}).get("label") or (ITEMS_BY_ID[item_id].name if row["key"] == "." else row["key"])
        if query.casefold() not in (str(label) + " " + row["key"]).casefold():
            continue
        rows.append({"key": row["key"], "label": str(label), "display": formatted["display"],
                     "rank": row.get("rank"), "state": row.get("state", "ok")})
    return {"rows": rows[offset:offset + limit], "total": len(rows), "diagnostics": [],
            "payload": view["blocks"].get(item_id, {}).get(output_id, {}) if not rows else {}}
