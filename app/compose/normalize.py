"""Validate the sole editable plan contract without format conversion."""
from copy import deepcopy
from .manifest import LayoutError, source_ref

def normalize_plan(raw, template_id, *, personal=False):
    if raw is None:
        return {"theme": template_id, "mode": "default", "overrides": {}, "items": []}
    allowed = {"theme", "mode", "overrides", "items"} | (set() if personal else {"personal"})
    if not isinstance(raw, dict) or set(raw) - allowed:
        raise LayoutError("版面包含未知字段")
    plan = deepcopy(raw)
    if "personal" in plan:
        plan["personal"] = normalize_plan(plan["personal"], template_id, personal=True)
    if plan.get("theme") != template_id:
        raise LayoutError("版面与模板不匹配")
    plan.setdefault("items", [])
    plan.setdefault("mode", "default")
    plan.setdefault("overrides", {})
    if plan["mode"] not in ("default", "custom"):
        raise LayoutError("不支持的版面模式")
    if not isinstance(plan["overrides"], dict):
        raise LayoutError("版面覆盖必须是对象")
    count = 0
    def fields(node, allowed):
        if not isinstance(node, dict) or set(node) - allowed:
            raise LayoutError("版面节点包含未知字段")
        for key in ("id", "group", "module", "background", "source"):
            if key in node and not isinstance(node[key], str):
                raise LayoutError(key + " 必须是字符串")
        if "tier" in node and node["tier"] not in ("full", "half", "third"):
            raise LayoutError("不支持的模块档位")
        if node.get("source"):
            source_ref(node["source"])
        for key in ("data", "options"):
            if key in node and not isinstance(node[key], dict):
                raise LayoutError(key + " 必须是对象")
        if "_aiCopy" in node.get("options", {}):
            from .copy import validate_storage
            validate_storage(node["options"]["_aiCopy"])
        if "hidden" in node and type(node["hidden"]) is not bool:
            raise LayoutError("hidden 必须是布尔值")
        if "when" in node:
            from ..providers.capabilities import validate_capabilities
            when = node["when"]
            if not isinstance(when, dict) or set(when) - {"allCapabilities", "anyCapabilities", "notCapabilities"}:
                raise LayoutError("when 只能声明能力条件")
            for cap_key, values in when.items():
                if not isinstance(values, list) or any(not isinstance(item, str) for item in values):
                    raise LayoutError(f"when.{cap_key} 必须是能力标签数组")
                try:
                    validate_capabilities(values)
                except ValueError as error:
                    raise LayoutError(str(error)) from None
        if "fallbackSources" in node:
            fallbacks = node["fallbackSources"]
            if not isinstance(fallbacks, list) or len(fallbacks) > 8 or any(not isinstance(item, str) for item in fallbacks):
                raise LayoutError("fallbackSources 必须是最多八个数据源的数组")
            for item in fallbacks:
                source_ref(item)
    def nodes(items, depth=0):
        nonlocal count
        if not isinstance(items, list) or depth > 8:
            raise LayoutError("版面节点必须是数组，嵌套不超过八层")
        for node in items:
            count += 1
            if count > 480:
                raise LayoutError("版面模块数超过上限")
            fields(node, {"id", "group", "items", "motion", "tier", "module", "source", "fallbackSources", "when", "optionOverrides", "background", "modules", "options", "data", "hidden"})
            if "items" in node:
                nodes(node["items"], depth + 1)
            if "modules" in node:
                slots = node["modules"]
                if not isinstance(slots, list) or len(slots) > 4:
                    raise LayoutError("每屏最多四个槽位")
                for slot in slots:
                    fields(slot, {"module", "source", "fallbackSources", "when", "optionOverrides", "options", "data", "hidden"})
    nodes(plan["items"])
    for key, node in plan["overrides"].items():
        if not isinstance(key, str) or not key or len(key) > 512:
            raise LayoutError("无效的版面节点标识")
        fields(node, {"source", "hidden", "options", "data"})
    return plan
