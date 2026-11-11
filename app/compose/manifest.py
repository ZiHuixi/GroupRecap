"""Template contract and explicit named-output references."""
from copy import deepcopy
from ..declare.registry import ITEMS_BY_ID

class LayoutError(ValueError):
    pass

def source_ref(raw):
    if not isinstance(raw, str) or len(raw.split("::")) != 2:
        raise LayoutError("数据源必须明确指定 itemId::outputId")
    item_id, output_id = raw.split("::")
    item = ITEMS_BY_ID.get(item_id)
    if item is None or output_id not in item.outputs:
        raise LayoutError("没有这个分析输出")
    return {"itemId": item_id, "outputId": output_id}

def normalize_manifest(raw):
    if not isinstance(raw, dict) or set(raw) - {"id", "name", "description", "tagline", "default", "theme", "entry", "page", "assets", "modules", "slotModules", "groups", "defaultPlan", "personalPlan", "motions", "defaultMotion", "aiSlots"}:
        raise LayoutError("模板清单包含无效字段")
    if not isinstance(raw.get("modules"), dict):
        raise LayoutError("模板缺少模块表")
    manifest = deepcopy(raw)
    from .copy import slots_for, validate_slots
    if not isinstance(manifest.get("aiSlots", {}), dict):
        raise LayoutError("aiSlots 必须按 renderer 索引")
    for slots in manifest.get("aiSlots", {}).values():
        validate_slots(slots)
    for module_id, module in manifest["modules"].items():
        if not isinstance(module, dict) or set(module) - {"name", "label", "description", "scope", "review", "tier", "renderer", "inputs", "accepts", "data", "options", "slots", "aiSlots"}:
            raise LayoutError("模块定义包含无效字段")
        if module.get("scope", "group") not in ("group", "person"):
            raise LayoutError("模块 scope 必须是 group 或 person")
        if module.get("review", "primary") not in ("primary", "reference"):
            raise LayoutError("模块 review 必须是 primary 或 reference")
        module.setdefault("name", module.get("label", module_id))
        if "aiSlots" in module:
            validate_slots(module["aiSlots"])
        resolved_slots = slots_for(manifest, module)
        validate_slots(resolved_slots)
        for spec in resolved_slots.values():
            if set(spec.get("inputs", [])) - {"source", *module.get("inputs", {})}:
                raise LayoutError("AI 槽位引用了未声明的输入别名")
        for entry in module.get("accepts", []):
            if not isinstance(entry, str) or not entry.startswith(("prim:", "domain:")):
                ref = source_ref(entry)
                if module.get("scope") == "person" and ITEMS_BY_ID[ref["itemId"]].outputs[ref["outputId"]].subject != "person":
                    raise LayoutError("个人模块只能绑定个人输出")
        for entry in module.get("inputs", {}).values():
            ref = source_ref(entry)
            if module.get("scope") == "person" and ITEMS_BY_ID[ref["itemId"]].outputs[ref["outputId"]].subject != "person":
                raise LayoutError("个人模块只能绑定个人输出")
    from .normalize import normalize_plan
    for group in manifest.get("groups", {}).values():
        if not isinstance(group, dict) or set(group) - {"name", "label", "description", "scope", "items", "motion"}:
            raise LayoutError("模块组包含未知字段")
        if group.get("scope", "group") not in ("group", "person"):
            raise LayoutError("模块组 scope 必须是 group 或 person")
        normalize_plan({"theme": manifest.get("id"), "mode": "custom", "items": group.get("items", [])}, manifest.get("id"))
    normalize_plan({"theme": manifest.get("id"), "mode": "custom", "items": manifest.get("defaultPlan", [])}, manifest.get("id"))
    normalize_plan({"theme": manifest.get("id"), "mode": "custom", "items": manifest.get("personalPlan", [])}, manifest.get("id"))
    return manifest

def accepts(module, ref):
    item = ITEMS_BY_ID[ref["itemId"]]
    output = item.outputs[ref["outputId"]]
    token = ref["itemId"] + "::" + ref["outputId"]
    return any(entry == token or ref["outputId"] == "main" and entry in ("prim:" + output.prim, "domain:" + item.domain)
               for entry in module.get("accepts", []))
