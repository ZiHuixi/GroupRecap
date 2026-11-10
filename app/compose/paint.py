"""Fill an instance from references without modifying analysis facts."""
from copy import deepcopy

from ..declare.registry import ITEMS_BY_ID
from ..declare.schemas import supports
from ..declare.history import stored_output, output_notice
from ..view.present import present
from ..view.ops import merge_ops
from ..view.availability import has_payload
from .manifest import LayoutError, accepts, source_ref


def available(analysis, ref):
    result = analysis.get("results", {}).get(ref["itemId"], {})
    measure = analysis.get("measures", {}).get(ref["itemId"], {}).get(ref["outputId"])
    if result.get("status") != "ok" or measure is None:
        return False
    output = stored_output(analysis, ITEMS_BY_ID[ref["itemId"]], ref["outputId"])
    if output is None or not supports(output, result.get("outputRevisions", {}).get(ref["outputId"])):
        return False
    return has_payload(present(measure, output, analysis.get("roster", ())), output.prim)


def paint(manifest, analysis, node):
    module_id = node.get("module")
    module = manifest["modules"].get(module_id)
    if module is None:
        raise LayoutError("模板没有这个模块：" + str(module_id))
    ops = merge_ops(module.get("ops"), node.get("ops"))
    options = {key: deepcopy(spec.get("default")) for key, spec in module.get("options", {}).items()}
    options.update(deepcopy(node.get("options", {})))
    instance = {"module": module_id, "span": module.get("span", "full"), "ops": ops, "options": options}
    def payload(ref):
        if not available(analysis, ref):
            raise LayoutError(ITEMS_BY_ID[ref["itemId"]].name + "没有符合条件的展示结果，已略过")
        output = stored_output(analysis, ITEMS_BY_ID[ref["itemId"]], ref["outputId"])
        state = analysis["results"][ref["itemId"]]
        if not supports(output, state.get("outputRevisions", {}).get(ref["outputId"])):
            raise LayoutError("分析输出结构不兼容，需要重新分析")
        rendered = present(analysis["measures"][ref["itemId"]][ref["outputId"]], output,
                           analysis["roster"], ops=ops)
        notice = output_notice(ref["itemId"], state, ref["outputId"])
        if notice:
            rendered["note"] = "；".join(part for part in (rendered.get("note"), notice) if part)
        return rendered
    if module.get("inputs"):
        instance["inputs"] = {alias: payload(ref) for alias, ref in module["inputs"].items()}
    if module.get("accepts"):
        ref = node.get("source")
        if ref:
            ref = source_ref(ref)
            if not accepts(module, ref):
                raise LayoutError("模块不支持这个分析输出")
        else:
            ref = next(({"itemId": item.id, "outputId": "main"} for item in ITEMS_BY_ID.values()
                        if accepts(module, {"itemId": item.id, "outputId": "main"})
                        and available(analysis, {"itemId": item.id, "outputId": "main"})), None)
            if ref is None:
                raise LayoutError("模块没有可用的兼容输出")
        instance["source"] = ref
        instance["payload"] = payload(ref)
    return instance
