"""Named-output views and explicit diagnostics for absent/incompatible facts."""
from ..declare.registry import ITEMS_BY_ID
from ..declare.schemas import supports
from ..declare.history import stored_outputs, output_notice
from .present import present


def blocks(analysis, *, items=None, output="main", rule=None):
    selected = tuple(ITEMS_BY_ID if items is None else items)
    result, diagnostics = {}, []
    for item_id in selected:
        item = ITEMS_BY_ID.get(item_id)
        if item is None:
            diagnostics.append({"itemId": item_id, "code": "unknown_item"})
            continue
        state = analysis.get("results", {}).get(item_id)
        if not state or state.get("status") != "ok":
            diagnostics.append({"itemId": item_id, "code": state.get("status", "not_computed") if state else "not_computed"})
            continue
        declarations = stored_outputs(item, state)
        if declarations is not item.outputs:
            diagnostics.append({"itemId": item_id, "code": "legacy_personal_only"})
        for output_id in declarations if output == "*" else (output,):
            decl = declarations.get(output_id)
            if decl is None:
                diagnostics.append({"itemId": item_id, "outputId": output_id, "code": "unknown_output"})
                continue
            skipped = state.get("outputStates", {}).get(output_id)
            if skipped:
                diagnostics.append({"itemId": item_id, "outputId": output_id, "code": skipped["status"]})
                continue
            measure = analysis.get("measures", {}).get(item_id, {}).get(output_id)
            if measure is None:
                diagnostics.append({"itemId": item_id, "outputId": output_id, "code": "missing_output"})
                continue
            if not supports(decl, state.get("outputRevisions", {}).get(output_id)):
                diagnostics.append({"itemId": item_id, "outputId": output_id, "code": "incompatible_revision"})
                continue
            payload = present(measure, decl, analysis.get("roster", ()), rule)
            notice = output_notice(item_id, state, output_id)
            if notice:
                diagnostics.append({"itemId": item_id, "outputId": output_id, "code": "historical_emoji_scope", "message": notice})
                payload["note"] = "；".join(part for part in (payload.get("note"), notice) if part)
            if item_id == "word.cloud":
                stored = len(measure["rows"])
                requested = (rule or {}).get("top", decl.rule.get("top", 50))
                payload.update(storedCount=stored, requestedTop=requested, truncated=requested > stored and measure.get("facts", {}).get("truncated", False))
            result.setdefault(item_id, {})[output_id] = payload
    return {"analysisId": analysis["analysisId"], "blocks": result, "diagnostics": diagnostics}
