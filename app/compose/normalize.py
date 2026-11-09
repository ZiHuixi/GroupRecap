"""Plan v5 normalization with a read adapter for existing v4 plans."""
from copy import deepcopy

from .manifest import LayoutError, source_ref


def normalize_plan(raw, template_id):
    if raw is None:
        return {"version": 5, "template": template_id, "mode": "default", "overrides": {}}
    if not isinstance(raw, dict) or raw.get("version", 4) not in (4, 5):
        raise LayoutError("不支持的版面版本")
    plan = deepcopy(raw)
    legacy = plan.get("version", 4) != 5
    plan["version"] = 5
    plan["template"] = plan.pop("theme", plan.get("template", template_id))
    if plan["template"] != template_id:
        raise LayoutError("版面与模板不匹配")
    if "items" in plan:
        plan["nodes"] = plan.pop("items")
    plan.setdefault("mode", "custom" if plan.get("nodes") else "default")
    if plan["mode"] not in ("default", "custom"):
        raise LayoutError("不支持的版面模式")
    plan.setdefault("overrides", {})
    count = 0
    def normalize(value, depth=0):
        nonlocal count
        if depth > 16:
            raise LayoutError("版面嵌套超过上限")
        if isinstance(value, list):
            for entry in value:
                normalize(entry, depth + 1)
        elif isinstance(value, dict):
            if "module" in value:
                count += 1
            if value.get("source"):
                value["source"] = source_ref(value["source"], legacy=legacy)
            if "data" in value:
                value["ops"] = value.pop("data")
            if "tier" in value:
                value["span"] = value.pop("tier")
            for key, entry in list(value.items()):
                if key not in ("source", "ops", "options"):
                    normalize(entry, depth + 1)
    normalize(plan.get("nodes", []))
    normalize(plan["overrides"])
    if count > 480:
        raise LayoutError("版面模块数超过上限")
    return plan
