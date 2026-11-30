"""Complete, read-only candidates for contextual statistical review."""
from ..declare.registry import ITEMS_BY_ID
from .blocks import blocks
from .names import extra_names
from .ops import ROW_SLOTS
from .present.common import row_payload
from .present.record import ordered_candidates


def _count(measure, output):
    if output.format.get("reviewCandidates") and measure.get("facts", {}).get("candidates"):
        return len(measure["facts"]["candidates"])
    if output.prim == "meta":
        return len(measure.get("detail", []))
    return len(measure.get("rows", {})) + len(measure.get("detail", []))


def review_catalog(analysis):
    rows = []
    for item in ITEMS_BY_ID.values():
        for output_id, output in item.outputs.items():
            result = analysis.get("results", {}).get(item.id, {})
            measure = analysis.get("measures", {}).get(item.id, {}).get(output_id) or {}
            output_state = result.get("outputStates", {}).get(output_id, {})
            rows.append({"source": item.id + "::" + output_id, "itemId": item.id,
                         "name": item.name, "outputId": output_id, "domain": item.domain,
                         "subject": output.subject, "prim": output.prim,
                         "status": output_state.get("status", result.get("status", "not_computed")),
                         "reasonCode": output_state.get("reasonCode", ""), "count": _count(measure, output)})
    return rows


def _candidates(measure, output, rendered, members):
    prim = output.prim
    if prim == "meta":
        return rendered.get("checks", [])
    if prim in ("stat", "record"):
        candidates = measure.get("facts", {}).get("candidates") if output.format.get("reviewCandidates") else None
        if candidates:
            return [row_payload({"key": row["word"], "v": row["count"], "x": row}, output)
                    for row in ordered_candidates(candidates)]
        scalar = [rendered] if "." in measure.get("rows", {}) else []
        return scalar + rendered.get("detail", [])
    if prim == "compare":
        return [rendered[side] for side in ("left", "right") if side in rendered]

    rows = list(rendered.get(ROW_SLOTS.get(prim), []))
    included = {row["key"] for row in rows}
    for key, cell in measure.get("rows", {}).items():
        if key not in included:
            row = {**cell, "key": key, "state": cell.get("state", "not_ranked")}
            if output.subject == "person":
                row["name"] = members.get(key, {}).get("name", key)
            if cell.get("x"):
                row["x"] = extra_names(cell["x"], output, members)
            rows.append(row_payload(row, output))
    return rows


def _examples(row, item_id, *, hide_excerpts):
    if hide_excerpts:
        return []
    examples = []

    def add(text, *, excerpt=False):
        if not isinstance(text, str) or not text.strip():
            return
        clipped = text[:12000]
        if all(clipped != example["text"] for example in examples):
            examples.append({"text": clipped, "excerpt": excerpt or len(text) > len(clipped)})

    if item_id == "rec.longest" and row["key"] == ".":
        # The scalar keeps a short teaser. The stored records can provide
        # the full text for the same sender, timestamp and character count.
        teaser = row.get("text", "")
        matching = next((record for record in row.get("records", [])
                         if record.get("pid") == row.get("pid") and record.get("ts") == row.get("ts")
                         and record.get("value") == row.get("value") and isinstance(record.get("text"), str)
                         and record["text"].strip().replace("\n", " ").startswith(teaser)), None)
        if matching is not None:
            add(matching["text"], excerpt=matching.get("truncated", False))
        else:
            add(teaser, excerpt=True)
    elif item_id in ("time.golden", "life.silence") and row["key"] == ".":
        matching = next((record for record in row.get("records", [])
                         if record.get("ts") == row.get("ts") and record.get("text")), None)
        if matching:
            for text in matching["text"].split("\n\n"):
                add(text, excerpt=True)
    elif item_id in ("rec.longest", "rec.topText", "msg.flood", "meme.repeatInitiators",
                      "word.repeatInMsg", "topic.question"):
        add(row.get("text"), excerpt=row.get("truncated", False) or item_id != "rec.longest")
    add(row.get("sample"), excerpt=True)
    for sample in (row.get("samples") or [])[:5]:
        add(sample, excerpt=True)
    for field in ("examples", "startedExamples", "followedExamples"):
        for sample in (row.get(field) or [])[:5]:
            if isinstance(sample, dict):
                add(sample.get("text"), excerpt=True)
    if item_id == "meme.repeat" and row["key"] != ".":
        add(row.get("label"), excerpt=True)
    return examples[:5]


def _row_label(row, item_name, members):
    key = row["key"]
    pair = " · ".join(str(row[field]) for field in ("a_name", "b_name") if row.get(field))
    sender = members.get(row.get("pid"), {}).get("name")
    return str(row.get("name") or row.get("label") or row.get("word") or sender or row.get("who") or pair
               or row.get("fromName") or row.get("date") or row.get("x")
               or {".": item_name, "left": "左侧", "right": "右侧"}.get(key, key))


def review_rows(analysis, source, query="", offset=0, limit=100):
    item_id, output_id = source.split("::")
    item = ITEMS_BY_ID[item_id]
    output = item.outputs[output_id]
    view = blocks(analysis, items=[item_id], output=output_id, rule={"top": None})
    measure = analysis.get("measures", {}).get(item_id, {}).get(output_id)
    if view["diagnostics"] or measure is None:
        return {"rows": [], "total": 0, "diagnostics": view["diagnostics"], "payload": {}}

    rendered = view["blocks"][item_id][output_id]
    members = {row["pid"]: row for row in analysis["roster"]}
    hidden = analysis.get("privacy", {}).get("hide", [])
    needle = query.strip().casefold()
    total = 0
    rows = []
    for row in _candidates(measure, output, rendered, members):
        key = row["key"]
        label = _row_label(row, item.name, members)
        display = row["display"]
        if item_id == "topic.surge" and output_id == "main":
            label = row.get("word") or row.get("text") or label
            if "total" in row and "mean" in row:
                display += f' · 全期 {row["total"]} 次 · 日均 {row["mean"]:.2f} 次'
        if needle not in " ".join((label, key, str(row.get("pid", "")), display)).casefold():
            continue
        total += 1
        if not offset < total <= offset + limit:
            continue
        entry = {"key": key, "label": label, "display": display, "rank": row.get("rank"),
                 "state": row.get("state", "ok" if row.get("ok", True) else "check")}
        if row.get("hint"):
            entry["hint"] = row["hint"]
        if type(row.get("ts")) is int:
            entry.update(timestamp=row["ts"], dateOnly="precise_time" in hidden)
        examples = _examples(row, item_id, hide_excerpts="excerpts" in hidden)
        if examples:
            entry["examples"] = examples
        rows.append(entry)
    return {"rows": rows, "total": total, "diagnostics": [],
            "payload": {"note": rendered.get("note", "")}}
