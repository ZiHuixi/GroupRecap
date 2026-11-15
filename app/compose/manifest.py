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
    if not isinstance(raw, dict) or set(raw) - {"id", "name", "description", "tagline", "default", "theme", "entry", "page", "assets", "rasterAvatars", "aiStyle", "modules", "slotModules", "groups", "defaultPlan", "personalPlan", "motions", "defaultMotion", "aiSlots"}:
        raise LayoutError("模板清单包含无效字段")
    if not isinstance(raw.get("modules"), dict):
        raise LayoutError("模板缺少模块表")
    manifest = deepcopy(raw)
    raster = manifest.get('rasterAvatars', [])
    if not isinstance(raster, list) or len(raster) > 4:
        raise LayoutError('rasterAvatars 最多声明四组头像用途')
    for request in raster:
        if request == {'scope': 'person'}:
            continue
        if not isinstance(request, dict) or set(request) != {'source', 'limit'} or type(request['limit']) is not int or not 1 <= request['limit'] <= 12:
            raise LayoutError('rasterAvatars 需要 source 与 1–12 的 limit')
        ref = source_ref(request['source'])
        output = ITEMS_BY_ID[ref['itemId']].outputs[ref['outputId']]
        if output.subject != 'person' or output.prim != 'rank':
            raise LayoutError('rasterAvatars 只能引用成员排行榜')
    from .copy import slots_for, validate_slots, validate_style
    validate_style(manifest.get("aiStyle", {}))
    if not isinstance(manifest.get("aiSlots", {}), dict):
        raise LayoutError("aiSlots 必须按 renderer 索引")
    for slots in manifest.get("aiSlots", {}).values():
        validate_slots(slots)
    for module_id, module in manifest["modules"].items():
        if not isinstance(module, dict) or set(module) - {"name", "label", "description", "scope", "review", "tier", "renderer", "inputs", "optionalInputs", "requiresAnyInput", "personalWhen", "accepts", "data", "options", "slots", "aiSlots"}:
            raise LayoutError("模块定义包含无效字段")
        if module.get("scope", "group") not in ("group", "person"):
            raise LayoutError("模块 scope 必须是 group 或 person")
        if module.get("review", "primary") not in ("primary", "reference"):
            raise LayoutError("模块 review 必须是 primary 或 reference")
        module.setdefault("name", module.get("label", module_id))
        checks = module.get('personalWhen', [])
        if not isinstance(checks, list) or len(checks) > 12 or checks and module.get('scope') != 'person':
            raise LayoutError('personalWhen 仅用于个人模块，最多十二个条件')
        for check in checks:
            if not isinstance(check, dict) or set(check) != {'input', 'field', 'test'} or check['input'] not in module.get('inputs', {}) or not isinstance(check['field'], str) or not check['field'].isidentifier() or check['test'] not in ('valid', 'positive', 'nonempty'):
                raise LayoutError('personalWhen 必须引用声明输入与一个有效字段、测试')
            from ..declare.schemas import SCHEMAS
            from ..view.reader_contract import EXTENSIONS
            source = module['inputs'][check['input']]
            ref = source_ref(source)
            declared = ITEMS_BY_ID[ref['itemId']].outputs[ref['outputId']]
            fields = {'key', 'name', 'value', 'display', 'state', 'n', 'minN', 'rank', 'of'} | set(dict(SCHEMAS[declared.schema].extra.fields)) | set(EXTENSIONS.get(source, {}).get('rowExtensions', {}))
            if check['field'] not in fields:
                raise LayoutError('personalWhen 引用了未声明的个人字段：' + check['field'])
        optional = module.get("optionalInputs", [])
        if not isinstance(optional, list) or any(not isinstance(key, str) for key in optional) or len(set(optional)) != len(optional) or set(optional) - set(module.get("inputs", {})):
            raise LayoutError("optionalInputs 必须列出已声明且不重复的输入别名")
        if type(module.get("requiresAnyInput", False)) is not bool:
            raise LayoutError("requiresAnyInput 必须是布尔值")
        if module.get("requiresAnyInput") and not module.get("inputs"):
            raise LayoutError("requiresAnyInput 需要声明 inputs")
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
