"""Fill an instance from references without modifying analysis facts."""
from copy import deepcopy
import json

from ..declare.registry import ITEMS_BY_ID
from ..declare.schemas import supports
from ..view.present import present
from ..view.ops import merge_ops, outline
from ..view.availability import has_payload
from .manifest import LayoutError, accepts, source_ref


def available(analysis, ref, cache=None):
    result = analysis.get("results", {}).get(ref["itemId"], {})
    measure = analysis.get("measures", {}).get(ref["itemId"], {}).get(ref["outputId"])
    if result.get("status") != "ok" or measure is None:
        return False
    output = ITEMS_BY_ID[ref["itemId"]].outputs.get(ref["outputId"])
    if output is None or not supports(output, result.get("outputRevisions", {}).get(ref["outputId"])):
        return False
    return has_payload(_present(analysis, ref, {}, cache), output.prim)


def _present(analysis, ref, ops, cache):
    key = (ref["itemId"], ref["outputId"], json.dumps(ops, sort_keys=True, ensure_ascii=False))
    cached = cache.get(key) if cache is not None else None
    if cached is not None:
        return cached
    output = ITEMS_BY_ID[ref["itemId"]].outputs[ref["outputId"]]
    value = present(analysis["measures"][ref["itemId"]][ref["outputId"]], output, analysis["roster"], ops=ops)
    if cache is not None:
        if len(cache) >= 256:
            cache.pop(next(iter(cache), None), None)
        cache[key] = value
    return value


def _compatible_refs(module, scope):
    for item in ITEMS_BY_ID.values():
        for output_id, output in item.outputs.items():
            if scope == "person" and output.subject != "person":
                continue
            ref = {"itemId": item.id, "outputId": output_id}
            if accepts(module, ref):
                yield ref


def paint(manifest, analysis, node, *, scope="group", member=None, cache=None, base_node=None):
    module_id = node.get("module")
    module = manifest["modules"].get(module_id)
    if module is None:
        raise LayoutError("模板没有这个模块：" + str(module_id))
    if module.get("scope", "group") != scope:
        raise LayoutError("模块与报告视角不匹配")
    ops = merge_ops(module.get("data"), node.get("data"))
    options = {key: deepcopy(spec.get("default")) for key, spec in module.get("options", {}).items()}
    base_node = node if base_node is None else base_node
    # Only declared options belong in the inspector baseline (e.g. not stored AI copy).
    option_defaults = dict(options)
    option_defaults.update({key: deepcopy(value) for key, value in base_node.get("options", {}).items()
                            if key in option_defaults})
    options.update(deepcopy(node.get("options", {})))
    instance = {"module": module_id, "tier": module.get("tier", "full"), "ops": ops, "options": options,
                "optionDefaults": option_defaults, "dataDefaults": merge_ops(module.get("data"), base_node.get("data"))}
    if scope == 'person' and module.get('personalWhen'):
        instance['personalWhen'] = deepcopy(module['personalWhen'])
    def payload(ref):
        if scope == "person":
            output = ITEMS_BY_ID[ref["itemId"]].outputs[ref["outputId"]]
            if output.subject != "person":
                raise LayoutError("个人模块只能绑定个人输出")
            if ops:
                raise LayoutError("个人模块使用个人投影；请通过模块选项调整展示")
            return {"personalSource": ref["itemId"] + "::" + ref["outputId"], "prim": output.prim}
        if not available(analysis, ref, cache):
            raise LayoutError(ITEMS_BY_ID[ref["itemId"]].name + "没有符合条件的展示结果，已略过")
        output = ITEMS_BY_ID[ref["itemId"]].outputs.get(ref["outputId"])
        state = analysis["results"][ref["itemId"]]
        if not supports(output, state.get("outputRevisions", {}).get(ref["outputId"])):
            raise LayoutError("分析输出结构不兼容，需要重新分析")
        rendered = _present(analysis, ref, ops, cache)
        return rendered
    if module.get("inputs"):
        instance["inputs"] = {}
        optional = set(module.get("optionalInputs", []))
        for alias, raw_ref in module["inputs"].items():
            ref = source_ref(raw_ref)
            if scope == "group" and alias in optional and not available(analysis, ref, cache):
                continue
            instance["inputs"][alias] = payload(ref)
        if module.get("requiresAnyInput") and not instance["inputs"]:
            raise LayoutError("组合模块没有符合条件的展示结果，已略过")
    if module.get("accepts"):
        ref = node.get("source")
        if ref:
            ref = source_ref(ref)
            if not accepts(module, ref):
                raise LayoutError("模块不支持这个分析输出")
        else:
            candidates = _compatible_refs(module, scope)
            ref = next((ref for ref in candidates if scope == "person" or available(analysis, ref, cache)), None)
            if ref is None:
                raise LayoutError("模块没有可用的兼容输出")
        instance["source"] = ref["itemId"] + "::" + ref["outputId"]
        instance["prim"] = ITEMS_BY_ID[ref["itemId"]].outputs[ref["outputId"]].prim
        instance["name"] = ITEMS_BY_ID[ref["itemId"]].name
        instance["payload"] = payload(ref)
        instance["outline"] = outline(instance["payload"], instance["prim"])
        selectors = module["accepts"]
        if len(selectors) > 1 or selectors[0].startswith(("prim:", "domain:")):
            instance["sourceChoices"] = [candidate["itemId"] + "::" + candidate["outputId"]
                for candidate in _compatible_refs(module, scope)
                if scope == "person" or available(analysis, candidate, cache)]
    from .copy import attach_copy
    attach_copy(manifest, analysis, module, instance, scope=scope, member=member)
    return instance
