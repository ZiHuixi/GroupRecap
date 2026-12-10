"""Template contract and explicit named-output references."""
from copy import deepcopy
from datetime import date
from math import isfinite
import re
from urllib.parse import urlsplit
from ..declare.registry import ITEMS_BY_ID
from ..versioning import parse_release_version
from ..view.ops import OPS, RENAME_FIELDS, ROW_SLOTS

DATA_CONTROLS = {"unit", "note", "limit", "drop", "rename"}
OPTION_TYPES = {"text", "longtext", "number", "range", "bool", "select", "color"}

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
    if not isinstance(raw, dict) or set(raw) - {"id", "name", "version", "description", "tagline", "author", "default", "theme", "entry", "page", "assets", "sharedAssets", "rasterAvatars", "posterScopes", "reviewExpressions", "aiStyle", "updatedAt", "releaseNotes", "modules", "slotModules", "groups", "defaultPlan", "personalPlan", "personalImageLimit", "motions", "defaultMotion", "aiSlots"}:
        raise LayoutError("模板清单包含无效字段")
    if "reviewExpressions" in raw and not isinstance(raw["reviewExpressions"], bool):
        raise LayoutError("reviewExpressions 必须为布尔值")
    if not isinstance(raw.get("modules"), dict):
        raise LayoutError("模板缺少模块表")
    for key in ("groups", "slotModules", "motions"):
        if not isinstance(raw.get(key, {}), dict):
            raise LayoutError(f"{key} 必须是对象")
    for slot_id, slot in raw.get("slotModules", {}).items():
        if not isinstance(slot, dict) or not isinstance(slot.get("slots"), list) or any(
            not isinstance(name, str) for name in slot["slots"]
        ):
            raise LayoutError(f"{slot_id}: slots 必须是槽位名称数组")
    assets = raw.get("assets", [])
    if not isinstance(assets, list) or any(
        not isinstance(asset, dict) or not isinstance(asset.get("path"), str) or not asset["path"].strip()
        for asset in assets
    ):
        raise LayoutError("assets 必须列出包内资源路径")
    shared = raw.get('sharedAssets', [])
    if not isinstance(shared, list) or any(not isinstance(path, str) or not path.strip() for path in shared):
        raise LayoutError('sharedAssets 必须列出共享资源路径')
    manifest = deepcopy(raw)
    if "posterScopes" in manifest:
        plans = {"group": "defaultPlan", "person": "personalPlan"}
        scopes = manifest["posterScopes"]
        if (not isinstance(scopes, list)
                or any(not isinstance(scope, str) or scope not in plans for scope in scopes)
                or len(scopes) != len(set(scopes))):
            raise LayoutError("posterScopes 必须列出不重复的 group / person")
        if any(not manifest.get(plans[scope]) for scope in scopes):
            raise LayoutError("posterScopes 只能声明具有非空默认版式的视角")
    if "updatedAt" in manifest:
        try:
            if date.fromisoformat(manifest["updatedAt"]).isoformat() != manifest["updatedAt"]:
                raise ValueError
        except (TypeError, ValueError):
            raise LayoutError("模板 updatedAt 必须是 YYYY-MM-DD 格式的日期") from None
    if "releaseNotes" in manifest and (not isinstance(manifest["releaseNotes"], str)
            or not manifest["releaseNotes"].strip() or len(manifest["releaseNotes"]) > 500):
        raise LayoutError("模板 releaseNotes 必须是 1–500 字的更新说明")
    if "author" in manifest:
        author = manifest["author"]
        if (not isinstance(author, dict) or set(author) - {"name", "url"}
                or not isinstance(author.get("name"), str) or not author["name"].strip()):
            raise LayoutError("author 需要填写公开署名 name，可选填写 url")
        author["name"] = " ".join(author["name"].split())
        if "url" in author:
            url = author["url"]
            try:
                link = urlsplit(url) if isinstance(url, str) else None
                valid = (link and link.scheme in {"http", "https"} and link.hostname
                         and link.username is None and not re.search(r"[\s\x00-\x1f\x7f\\]", url))
            except ValueError:
                valid = False
            if not valid:
                raise LayoutError("author.url 必须是公开的 HTTP(S) 链接")
    image_limit = manifest.get("personalImageLimit", 10)
    if type(image_limit) is not int or not 0 <= image_limit <= 2**53 - 1:
        raise LayoutError("personalImageLimit 必须是非负安全整数")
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
        if not isinstance(module, dict) or set(module) - {"name", "label", "description", "scope", "review", "tier", "renderer", "inputs", "optionalInputs", "requiresAnyInput", "personalWhen", "accepts", "data", "dataControls", "editableInputRows", "options", "slots", "aiSlots", "sharedAssets", "reportImages", "personalImageSlots"}:
            raise LayoutError("模块定义包含无效字段")
        if module.get("scope", "group") not in ("group", "person"):
            raise LayoutError("模块 scope 必须是 group 或 person")
        if module.get("review", "primary") not in ("primary", "reference"):
            raise LayoutError("模块 review 必须是 primary 或 reference")
        if not isinstance(module.get("inputs", {}), dict):
            raise LayoutError(f"{module_id}: inputs 必须是对象")
        if not isinstance(module.get("renderer", ""), str):
            raise LayoutError(f"{module_id}: renderer 必须是名称")
        module.setdefault("name", module.get("label", module_id))
        selectors = module.get("accepts", [])
        if not isinstance(selectors, list) or any(not isinstance(entry, str) for entry in selectors):
            raise LayoutError(f"{module_id}: accepts 必须列出兼容的数据源")
        validate_editor(module_id, module)
        slots = module.get("personalImageSlots", image_limit)
        if "personalImageSlots" in module and (
            module.get("scope") != "person" or type(slots) is not int or not 0 <= slots <= image_limit
        ):
            raise LayoutError("personalImageSlots 仅用于个人模块，且不能超过模板的配图上限")
        images = module.get("reportImages", [])
        if not isinstance(images, list) or len(images) > 12 or images and module.get("scope", "group") != "group":
            raise LayoutError("reportImages 仅用于群聊模块，最多十二条规则")
        for rule in images:
            fields = {"input", "limit", "limitOption", "minimumOption", "eligibleOnly", "representative", "primary"}
            if not isinstance(rule, dict) or set(rule) - fields:
                raise LayoutError("reportImages 包含无效字段")
            if "input" in rule and (not isinstance(rule["input"], str) or rule["input"] not in module.get("inputs", {})):
                raise LayoutError("reportImages 引用了未声明的输入")
            if "limit" in rule and (type(rule["limit"]) is not int or rule["limit"] < 0):
                raise LayoutError("reportImages.limit 必须为非负整数")
            for field in ("limitOption", "minimumOption"):
                if field in rule and (not isinstance(rule[field], str) or
                        module.get("options", {}).get(rule[field], {}).get("type") not in {"number", "range"}):
                    raise LayoutError("reportImages 需要引用已声明的数值选项")
            if any(type(rule[flag]) is not bool for flag in ("eligibleOnly", "representative", "primary") if flag in rule):
                raise LayoutError("reportImages 的标志必须为布尔值")
        shared = module.get('sharedAssets', [])
        if not isinstance(shared, list):
            raise LayoutError('模块 sharedAssets 必须为数组')
        for rule in shared:
            fields = {'collection', 'collectionFrom', 'source', 'input', 'field', 'idField', 'limit',
                      'limitOption', 'minimumOption', 'enabledOption', 'personalChoices'}
            if (not isinstance(rule, dict) or set(rule) - fields
                    or not isinstance(rule.get('collection'), str)
                    or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,31}', rule['collection'])):
                raise LayoutError('模块 sharedAssets 需要有效的共享集合')
            if 'collectionFrom' in rule and (not isinstance(rule['collectionFrom'], str) or not rule['collectionFrom'].strip()):
                raise LayoutError('模块 sharedAssets.collectionFrom 必须是非空路径')
            if 'source' in rule:
                source_ref(rule['source'])
            if 'input' in rule and rule['input'] not in module.get('inputs', {}):
                raise LayoutError('模块 sharedAssets 引用了未声明的输入')
            if 'limit' in rule and (type(rule['limit']) is not int or rule['limit'] < 1):
                raise LayoutError('模块 sharedAssets.limit 必须为正整数')
            if any(rule[option] not in module.get('options', {})
                   for option in ('limitOption', 'minimumOption', 'enabledOption') if option in rule):
                raise LayoutError('模块 sharedAssets 引用了未声明的选项')
            if rule.get('personalChoices') and (module.get('scope') != 'person' or 'source' not in rule or 'limit' not in rule):
                raise LayoutError('个人共享资源需要指定个人输出和数量')
        checks = module.get('personalWhen', [])
        if not isinstance(checks, list) or len(checks) > 12 or checks and module.get('scope') != 'person':
            raise LayoutError('personalWhen 仅用于个人模块，最多十二个条件')
        for check in checks:
            if not isinstance(check, dict) or set(check) != {'input', 'field', 'test'} or not isinstance(check['input'], str) or check['input'] not in module.get('inputs', {}) or not isinstance(check['field'], str) or not check['field'].isidentifier() or check['test'] not in ('valid', 'positive', 'nonempty'):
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
        editable = module.get("editableInputRows")
        if editable is not None and (module.get("scope", "group") != "group"
                or not isinstance(editable, dict) or set(editable) - set(module.get("inputs", {}))
                or any(not isinstance(labels, list) or any(not isinstance(label, str) for label in labels)
                       for labels in editable.values())):
            raise LayoutError("editableInputRows 必须按群报告输入列出可隐藏的记录标签")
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
    if parse_release_version(raw.get("version")) is None:
        raise LayoutError("模板 version 必须使用 1.0.0 或 1.0.0-rc.1 格式")
    return manifest

def validate_editor(module_id, module):
    controls = module.get("dataControls", [])
    if (not isinstance(controls, list)
            or any(not isinstance(key, str) or key not in DATA_CONTROLS for key in controls)
            or len(controls) != len(set(controls))):
        raise LayoutError(f"{module_id}: dataControls 必须列出有效且不重复的展示操作")
    if controls:
        if module.get("scope", "group") != "group" or not module.get("accepts") or module.get("inputs"):
            raise LayoutError(f"{module_id}: dataControls 需要一个独立的群报告数据源；组合模块请使用 options")
        selectors = module["accepts"]
        if any(entry.startswith(("prim:", "domain:")) for entry in selectors):
            prims = {output.prim for item in ITEMS_BY_ID.values() for output_id, output in item.outputs.items()
                     if accepts(module, {"itemId": item.id, "outputId": output_id})}
        else:
            refs = [source_ref(entry) for entry in selectors]
            prims = {ITEMS_BY_ID[ref["itemId"]].outputs[ref["outputId"]].prim for ref in refs}
        for key in controls:
            op = "caption" if key in ("unit", "note") else key
            if not prims or any(op not in OPS.get(prim, ()) or
                                key == "rename" and (prim not in RENAME_FIELDS or prim not in ROW_SLOTS) for prim in prims):
                raise LayoutError(f"{module_id}: 数据源不支持 {key} 展示操作")
    options = module.get("options", {})
    if not isinstance(options, dict):
        raise LayoutError(f"{module_id}: options 必须是对象")
    for key, option in options.items():
        if (not isinstance(option, dict) or not isinstance(option.get("type"), str)
                or option["type"] not in OPTION_TYPES or not isinstance(option.get("label"), str)
                or not option["label"].strip() or "default" not in option
                or option.get("section", "appearance") not in ("content", "appearance")):
            raise LayoutError(f"{module_id}.{key}: 选项需要有效的 type、label、default 和 section")
        default, kind = option["default"], option["type"]
        valid = (type(default) is bool if kind == "bool" else
                 type(default) in (int, float) if kind in ("number", "range") else isinstance(default, str))
        if not valid:
            raise LayoutError(f"{module_id}.{key}: 选项默认值与控件类型不匹配")
        if kind == "select":
            choices = option.get("choices")
            if not isinstance(choices, list) or any(
                not isinstance(choice, dict) or not isinstance(choice.get("value"), str)
                or not choice["value"] or not isinstance(choice.get("label"), str)
                for choice in choices
            ):
                raise LayoutError(f"{module_id}.{key}: choices 需要可显示的值与标签")
            values = [choice["value"] for choice in choices]
            if len(values) != len(set(values)) or default not in values:
                raise LayoutError(f"{module_id}.{key}: choices 必须互异且包含默认值")
        if kind == "color" and not re.fullmatch(r"#[0-9a-fA-F]{6}", default):
            raise LayoutError(f"{module_id}.{key}: 颜色默认值需要使用 #RRGGBB")
        if kind in ("number", "range"):
            for bound in ("min", "max", "step"):
                if bound in option and (type(option[bound]) not in (int, float) or not isfinite(option[bound])):
                    raise LayoutError(f"{module_id}.{key}: {bound} 必须是有限数字")
            low = option.get("min", 0 if kind == "range" else float("-inf"))
            high = option.get("max", 100 if kind == "range" else float("inf"))
            if not isfinite(default) or option.get("step", 1) <= 0 or not low <= default <= high:
                raise LayoutError(f"{module_id}.{key}: 默认值或步长超出了选项约束")


def accepts(module, ref):
    item = ITEMS_BY_ID[ref["itemId"]]
    output = item.outputs[ref["outputId"]]
    token = ref["itemId"] + "::" + ref["outputId"]
    return any(entry == token or ref["outputId"] == "main" and entry in ("prim:" + output.prim, "domain:" + item.domain)
               for entry in module.get("accepts", []))
