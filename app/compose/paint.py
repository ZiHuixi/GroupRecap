"""Fill an instance from references without modifying analysis facts."""
from copy import deepcopy
import json

from ..declare.registry import ITEMS_BY_ID
from ..declare.schemas import supports
from ..view.present import present
from ..view.ops import OPS, merge_ops, outline
from ..view.availability import has_payload
from .manifest import LayoutError, accepts, source_ref


class NoDisplayData(LayoutError):
    pass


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


def _map_exclusions(config, ref, alias, analysis, row_keys):
    text = (ref["itemId"] == "rec.topText" and ref["outputId"] == "main"
            and {"excerpts", "nickname", "uin"}.intersection(analysis.get("privacy", {}).get("hide", ())))
    mapping = row_keys.get("text" if text else "identity", {})
    keys = analysis["measures"]["rec.topText"]["main"]["rows"] if text else None

    def mapped(key):
        if isinstance(key, str):
            value = mapping.get(key, key)
            return value if keys is None or value in keys else None
        return key if keys is None and type(key) is int else None

    if alias is None:
        if isinstance(config.get("drop"), list):
            config["drop"] = [value for key in config["drop"] if (value := mapped(key)) is not None]
        if isinstance(config.get("rename"), dict):
            config["rename"] = {value: label for key, label in config["rename"].items()
                                if (value := mapped(key)) is not None}
    else:
        drops = config.get("inputDrops")
        if isinstance(drops, dict) and isinstance(drops.get(alias), list):
            config["inputDrops"] = {**drops, alias: [v for k in drops[alias] if (v := mapped(k)) is not None]}


def paint(manifest, analysis, node, *, scope="group", member=None, cache=None, base_node=None, row_keys=None):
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
    allow_empty = (module.get('options', {}).get('showEmpty', {}).get('type') == 'bool'
                   and options.get('showEmpty') is True)
    if scope == 'person' and module.get('personalWhen') and not allow_empty:
        instance['personalWhen'] = deepcopy(module['personalWhen'])
    if "reportImages" in module:
        instance["reportImages"] = deepcopy(module["reportImages"])

    def payload(ref, alias=None):
        if scope == "person":
            output = ITEMS_BY_ID[ref["itemId"]].outputs[ref["outputId"]]
            if output.subject != "person":
                raise LayoutError("个人模块只能绑定个人输出")
            if ops:
                raise LayoutError("个人模块使用个人投影；请通过模块选项调整展示")
            return {"personalSource": ref["itemId"] + "::" + ref["outputId"], "prim": output.prim}
        if not available(analysis, ref, cache):
            raise NoDisplayData(ITEMS_BY_ID[ref["itemId"]].name + "没有符合条件的展示结果，已略过")
        if row_keys is not None or ref["itemId"] == "rec.topText":
            for config in (ops, instance["dataDefaults"]):
                _map_exclusions(config, ref, alias, analysis, row_keys or {})
        input_drops = ops.get("inputDrops", {})
        source_ops = {key: value for key, value in ops.items() if key != "inputDrops" and (alias is None or key != "drop")}
        if alias is not None and isinstance(input_drops, dict) and alias in input_drops:
            source_ops["drop"] = input_drops[alias]
        rendered = _present(analysis, ref, source_ops, cache)
        output = ITEMS_BY_ID[ref["itemId"]].outputs[ref["outputId"]]
        if "drop" in OPS[output.prim]:
            drop = source_ops.get("drop")
            rows = outline(rendered, output.prim, limit=200)
            if isinstance(drop, list) and drop:
                base_ops = {key: value for key, value in source_ops.items() if key != "drop"}
                base = outline(_present(analysis, ref, base_ops, cache), output.prim, limit=200)
                merged = {row["key"]: row for row in rows["rows"]}
                merged.update({row["key"]: row for row in base["rows"] if row["key"] in drop})
                rows = {**rows, "rows": list(merged.values()), "count": max(base["count"], len(merged))}
            if alias is None:
                instance["outline"] = rows
            else:
                labels = module.get("editableInputRows", {}).get(alias)
                if labels is not None:
                    visible = [row for row in rows["rows"] if row["label"] in labels]
                    rows = {"rows": visible, "count": len(visible)}
                if rows["rows"]:
                    instance.setdefault("inputOutlines", {})[alias] = rows
        return rendered
    if module.get("inputs"):
        instance["inputs"] = {}
        instance["inputSources"] = dict(module["inputs"])
        optional = set(module.get("optionalInputs", []))
        for alias, raw_ref in module["inputs"].items():
            ref = source_ref(raw_ref)
            if scope == "group" and alias in optional and not available(analysis, ref, cache):
                continue
            instance["inputs"][alias] = payload(ref, alias)
        if module.get("requiresAnyInput") and not instance["inputs"]:
            raise NoDisplayData("组合模块没有符合条件的展示结果，已略过")
    if module.get("accepts"):
        ref = node.get("source")
        if ref:
            ref = source_ref(ref)
            if not accepts(module, ref):
                raise LayoutError("模块不支持这个分析输出")
            if scope == "group" and not available(analysis, ref, cache) and node.get("fallbackSources"):
                for raw_fb in node["fallbackSources"]:
                    candidate = source_ref(raw_fb)
                    if accepts(module, candidate) and available(analysis, candidate, cache):
                        ref = candidate
                        break
        else:
            candidates = _compatible_refs(module, scope)
            ref = next((ref for ref in candidates if scope == "person" or available(analysis, ref, cache)), None)
            if ref is None:
                raise NoDisplayData("模块没有可用的兼容输出")
        instance["source"] = ref["itemId"] + "::" + ref["outputId"]
        instance["prim"] = ITEMS_BY_ID[ref["itemId"]].outputs[ref["outputId"]].prim
        instance["name"] = ITEMS_BY_ID[ref["itemId"]].name
        instance["payload"] = payload(ref)
        if "outline" not in instance:
            instance["outline"] = outline(instance["payload"], instance["prim"])
        selectors = module["accepts"]
        if len(selectors) > 1 or selectors[0].startswith(("prim:", "domain:")):
            instance["sourceChoices"] = [candidate["itemId"] + "::" + candidate["outputId"]
                for candidate in _compatible_refs(module, scope)
                if scope == "person" or available(analysis, candidate, cache)]
    if row_keys is not None:
        # Optional inputs may have disappeared since the plan was saved.
        for config in (ops, instance["dataDefaults"]):
            if "payload" not in instance:
                config.pop("drop", None)
                config.pop("rename", None)
            if isinstance(config.get("inputDrops"), dict):
                config["inputDrops"] = {k: v for k, v in config["inputDrops"].items() if k in instance.get("inputs", {})}
    from .copy import attach_copy
    attach_copy(manifest, analysis, module, instance, scope=scope, member=member)
    return instance
