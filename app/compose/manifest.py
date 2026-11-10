"""Pure template normalization and explicit named-output references."""
from copy import deepcopy

from ..declare.registry import ITEMS_BY_ID


class LayoutError(ValueError):
    pass


def source_ref(raw, *, legacy=False):
    if isinstance(raw, str) and legacy:
        # The compatibility editor keeps both coordinates in one string so its
        # existing select control cannot accidentally bind a personal output to
        # main. Persisted native plans still contain only the full object form.
        item_id, separator, output_id = raw.partition("::")
        raw = {"itemId": item_id, "outputId": output_id if separator and output_id else "main"}
    if not isinstance(raw, dict) or set(raw) != {"itemId", "outputId"}:
        raise LayoutError("数据源必须明确指定 itemId 和 outputId")
    item = ITEMS_BY_ID.get(raw["itemId"])
    if item is None or raw["outputId"] not in item.outputs:
        raise LayoutError("没有这个分析输出")
    return dict(raw)


def normalize_manifest(raw):
    if not isinstance(raw, dict) or type(raw.get("formatVersion")) is not int or raw["formatVersion"] not in (1, 4, 5):
        raise LayoutError("不支持的模板清单版本")
    manifest = deepcopy(raw)
    legacy = manifest["formatVersion"] != 5
    manifest["formatVersion"] = 5
    for key in ("theme", "default", "version"):
        manifest.pop(key, None)
    if not isinstance(manifest.get("modules"), dict):
        raise LayoutError("模板缺少模块表")
    for module_id, module in manifest["modules"].items():
        module.setdefault("name", module_id)
        module["span"] = module.pop("tier", module.get("span", "full"))
        module.pop("kind", None)
        module.pop("renderer", None)
        accepts = []
        for entry in module.get("accepts", []):
            accepts.append(entry if isinstance(entry, str) and entry.startswith(("prim:", "domain:")) else source_ref(entry, legacy=legacy))
        if "accepts" in module:
            module["accepts"] = accepts
        if "inputs" in module:
            module["inputs"] = {key: source_ref(value, legacy=legacy) for key, value in module["inputs"].items()}
        if "data" in module:
            module["ops"] = module.pop("data")
    for definition in manifest.get("slotModules", {}).values():
        definition["span"] = definition.pop("tier", definition.get("span", "full"))
    def normalize_nodes(nodes):
        if not isinstance(nodes, list):
            raise LayoutError("版面节点必须是数组")
        for node in nodes:
            if not isinstance(node, dict):
                raise LayoutError("版面节点必须是对象")
            if node.get("source"):
                node["source"] = source_ref(node["source"], legacy=legacy)
            if "data" in node:
                node["ops"] = node.pop("data")
            if "contents" in node:
                normalize_nodes(list(node["contents"].values()))
    normalize_nodes(manifest.get("defaultPlan", []))
    for definition in manifest.get("groups", {}).values():
        normalize_nodes(definition.get("items", []))
    return manifest


def accepts(module, ref):
    output = ITEMS_BY_ID[ref["itemId"]].outputs[ref["outputId"]]
    for entry in module.get("accepts", []):
        if isinstance(entry, dict) and entry == ref:
            return True
        if ref["outputId"] != "main":
            continue
        if entry == "prim:" + output.prim or entry == "domain:" + ITEMS_BY_ID[ref["itemId"]].domain:
            return True
    return False
