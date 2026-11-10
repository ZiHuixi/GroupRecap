"""Fill an instance from references without modifying analysis facts."""
from copy import deepcopy

from ..declare.registry import ITEMS_BY_ID
from ..declare.schemas import supports
from ..view.present import present
from ..view.ops import merge_ops, outline
from ..view.availability import has_payload
from .manifest import LayoutError, accepts, source_ref


def available(analysis, ref):
    result = analysis.get("results", {}).get(ref["itemId"], {})
    measure = analysis.get("measures", {}).get(ref["itemId"], {}).get(ref["outputId"])
    if result.get("status") != "ok" or measure is None:
        return False
    output = ITEMS_BY_ID[ref["itemId"]].outputs.get(ref["outputId"])
    if output is None or not supports(output, result.get("outputRevisions", {}).get(ref["outputId"])):
        return False
    return has_payload(present(measure, output, analysis.get("roster", ())), output.prim)


def paint(manifest, analysis, node, *, scope="group"):
    module_id = node.get("module")
    module = manifest["modules"].get(module_id)
    if module is None:
        raise LayoutError("模板没有这个模块：" + str(module_id))
    if module.get("scope", "group") != scope:
        raise LayoutError("模块与报告视角不匹配")
    ops = merge_ops(module.get("data"), node.get("data"))
    options = {key: deepcopy(spec.get("default")) for key, spec in module.get("options", {}).items()}
    options.update(deepcopy(node.get("options", {})))
    instance = {"module": module_id, "tier": module.get("tier", "full"), "ops": ops, "options": options}
    def payload(ref):
        if scope == "person":
            output = ITEMS_BY_ID[ref["itemId"]].outputs[ref["outputId"]]
            if output.subject != "person":
                raise LayoutError("个人模块只能绑定个人输出")
            if ops:
                raise LayoutError("个人模块使用个人投影；请通过模块选项调整展示")
            return {"personalSource": ref["itemId"] + "::" + ref["outputId"], "prim": output.prim}
        if not available(analysis, ref):
            raise LayoutError(ITEMS_BY_ID[ref["itemId"]].name + "没有符合条件的展示结果，已略过")
        output = ITEMS_BY_ID[ref["itemId"]].outputs.get(ref["outputId"])
        state = analysis["results"][ref["itemId"]]
        if not supports(output, state.get("outputRevisions", {}).get(ref["outputId"])):
            raise LayoutError("分析输出结构不兼容，需要重新分析")
        rendered = present(analysis["measures"][ref["itemId"]][ref["outputId"]], output,
                           analysis["roster"], ops=ops)
        return rendered
    if module.get("inputs"):
        instance["inputs"] = {alias: payload(source_ref(ref)) for alias, ref in module["inputs"].items()}
    if module.get("accepts"):
        ref = node.get("source")
        if ref:
            ref = source_ref(ref)
            if not accepts(module, ref):
                raise LayoutError("模块不支持这个分析输出")
        else:
            candidates = ({"itemId": item.id, "outputId": output_id}
                          for item in ITEMS_BY_ID.values() for output_id, output in item.outputs.items()
                          if (scope == "group" or output.subject == "person")
                          and accepts(module, {"itemId": item.id, "outputId": output_id}))
            ref = next((ref for ref in candidates if scope == "person" or available(analysis, ref)), None)
            if ref is None:
                raise LayoutError("模块没有可用的兼容输出")
        instance["source"] = ref["itemId"] + "::" + ref["outputId"]
        instance["prim"] = ITEMS_BY_ID[ref["itemId"]].outputs[ref["outputId"]].prim
        instance["name"] = ITEMS_BY_ID[ref["itemId"]].name
        instance["payload"] = payload(ref)
        instance["outline"] = outline(instance["payload"], instance["prim"])
    return instance
