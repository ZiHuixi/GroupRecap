"""Report which named analysis outputs a template can display."""

from ..declare.registry import OUTPUTS_BY_REF
from .expand import plan_entries
from .manifest import LayoutError, accepts, source_ref
from .paint import _compatible_refs


def coverage(manifest):
    refs = {f"{item}::{output}": {"itemId": item, "outputId": output}
            for item, output in OUTPUTS_BY_REF}
    matches = {key: [] for key in refs}
    for module_id, module in manifest["modules"].items():
        selectors = module.get("accepts", [])
        supported = set(selectors) | set(module.get("inputs", {}).values())
        if any(selector.startswith(("prim:", "domain:")) for selector in selectors):
            supported.update(key for key, ref in refs.items() if accepts(module, ref))
        for key in supported & refs.keys():
            matches[key].append(module_id)
    rows = [{"ref": key, "modules": modules} for key, modules in matches.items()]
    missing = [row["ref"] for row in rows if not row["modules"]]
    return {"total": len(rows), "covered": len(rows) - len(missing), "missing": missing, "outputs": rows}


def gallery_coverage(manifest):
    report = coverage(manifest)
    result = {"total": report["total"], "covered": report["covered"], "extra": None}
    try:
        default = _default_outputs(manifest)
    except LayoutError:
        return result
    result["extra"] = sum(bool(row["modules"]) and row["ref"] not in default for row in report["outputs"])
    return result


def _default_outputs(manifest):
    modules = manifest["modules"]
    default = set()
    for scope in ("group", "person"):
        entries, _ = plan_entries(manifest, {"mode": "default"}, scope)
        for entry in entries:
            node = entry["node"]
            if node.get("hidden"):
                continue
            background = node.get("background")
            slots = (manifest.get("slotModules", {}).get(background, {}) if background
                     else modules.get(node.get("module"), {}))
            children = node.get("modules", [])[:len(slots.get("slots", []))]
            for instance in (node, *children):
                module = modules.get(instance.get("module"))
                if not module or instance.get("hidden") or module.get("scope", "group") != scope:
                    continue
                default.update(module.get("inputs", {}).values())
                if not module.get("accepts"):
                    continue
                source = instance.get("source")
                if source:
                    if accepts(module, source_ref(source)):
                        default.add(source)
                else:
                    default.update(f"{ref['itemId']}::{ref['outputId']}" for ref in _compatible_refs(module, scope))
    return default
