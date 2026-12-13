"""Expand an editable plan into scenes; all data comes from pure views."""
from copy import deepcopy

from .manifest import LayoutError, normalize_manifest
from .motion import motion_spec, assign
from .normalize import normalize_plan
from .paint import NoDisplayData, paint
from .section import annotate
from ..view.ops import capabilities
from ..view.availability import has_group_content


def plan_entries(manifest, plan, scope):
    """Resolve node and slot addresses before any data-dependent filtering."""
    groups = manifest.get("groups", {})
    entries, issues = [], []
    addresses = set()
    token = 0

    def reserve(address):
        if not address:
            raise LayoutError("版面节点标识不能为空")
        if address in addresses:
            raise LayoutError("版面节点标识重复：" + address)
        addresses.add(address)

    def walk(nodes, *, section="", section_token=0, motion=None, prefix="", stack=()):
        nonlocal token
        if len(stack) > 8:
            raise LayoutError("模块组嵌套超过上限")
        for position, raw in enumerate(nodes):
            node = deepcopy(raw)
            group_id = node.get("group")
            if group_id or "items" in node and "module" not in node:
                if group_id and group_id in stack:
                    raise LayoutError("模块组包含循环引用")
                definition = groups.get(group_id, {})
                if group_id and definition.get("scope", "group") != scope:
                    raise LayoutError("模块组与报告视角不匹配")
                children = node["items"] if "items" in node else definition.get("items")
                if children is None:
                    issues.append({"where": group_id, "code": "missing_group", "message": "模板中没有这个模块组"})
                    continue
                token += 1
                own = motion_spec(node.get("motion") or definition.get("motion"))
                if not own["name"] and not own["sequence"]:
                    own = motion
                identity = node["id"] if "id" in node else f"{group_id or 'section'}-{position}"
                address = (prefix + "/" + identity).strip("/")
                if identity:
                    reserve(address)
                walk(children, section=group_id or "", section_token=token, motion=own,
                     prefix=address, stack=stack + (group_id or identity,))
                continue
            node_id = str(node.get("id") or f"node-{position}")
            if not node_id or len(node_id) > 128:
                raise LayoutError("版面节点标识长度不合法")
            address = (prefix + "/" + node_id).strip("/")
            reserve(address)
            module = manifest["modules"].get(node.get("module"), {})
            slots = manifest.get("slotModules", {}).get(node["background"], {}) if node.get("background") else module
            for index, _ in enumerate(slots.get("slots", [])):
                reserve(f"{address}.{index}")
            entries.append({"id": address,
                "node": node, "section": section, "token": section_token,
                "motion": motion or motion_spec(None)})
            if len(entries) > 500:
                raise LayoutError("展开后的屏数超过上限")

    nodes = plan["items"] if plan["mode"] == "custom" else manifest.get("personalPlan" if scope == "person" else "defaultPlan", [])
    walk(nodes, motion=motion_spec(None))
    return entries, issues


def _analysis_capabilities(analysis):
    provenance = analysis.get("provenance") or {}
    declared = provenance.get("capabilities")
    if isinstance(declared, list):
        return frozenset(declared)
    from .. import providers
    return providers.get(provenance.get("provider")).static_capabilities


def _matches_when(when, caps):
    if not when:
        return True
    if "allCapabilities" in when and not set(when["allCapabilities"]) <= caps:
        return False
    if "anyCapabilities" in when and not set(when["anyCapabilities"]).intersection(caps):
        return False
    if "notCapabilities" in when and set(when["notCapabilities"]).intersection(caps):
        return False
    return True


def _apply_option_overrides(base_node, caps):
    rules = base_node.get("optionOverrides")
    if not rules:
        return base_node
    merged = dict(base_node.get("options", {}))
    changed = False
    for rule in rules:
        if isinstance(rule, dict) and _matches_when(rule.get("when"), caps) and isinstance(rule.get("options"), dict):
            merged.update(deepcopy(rule["options"]))
            changed = True
    return {**base_node, "options": merged} if changed else base_node


def expand(manifest, analysis, plan=None, *, viewport="deck", scope="group", member=None, view_cache=None, text_keys=None):
    if scope not in ("group", "person"):
        raise LayoutError("报告 scope 必须是 group 或 person")
    if member is not None and not any(row["pid"] == member for row in analysis.get("roster", [])):
        raise LayoutError("预览成员不在这份报告中")
    manifest = normalize_manifest(manifest)
    plan = normalize_plan(plan, manifest["id"])
    if scope == "person":
        plan = normalize_plan(plan.get("personal"), manifest["id"])
    entries, issues = plan_entries(manifest, plan, scope)
    overrides, used = plan["overrides"], set()
    analysis_caps = _analysis_capabilities(analysis)

    def patch(node, qualified):
        if qualified not in overrides:
            return node
        used.add(qualified)
        override = overrides[qualified]
        for field in ("source", "hidden"):
            if field in override:
                node[field] = deepcopy(override[field])
        if "source" in override:
            node.pop("fallbackSources", None)
        for field in ("options", "data"):
            if field in override:
                node[field] = dict(node.get(field, {}), **deepcopy(override[field]))
        return node

    scenes = []
    for entry in entries:
        base_node = _apply_option_overrides(entry["node"], analysis_caps)
        node = patch(dict(base_node), entry["id"])
        if node.get("hidden") or not _matches_when(node.get("when"), analysis_caps):
            continue
        scene = {"id": entry["id"], "group": entry["section"], "_sectionToken": entry["token"],
                 "_motion": entry["motion"], "modules": []}
        try:
            module = manifest["modules"].get(node.get("module"), {})
            slot_id = node.get("background")
            slots = manifest.get("slotModules", {}).get(slot_id, {}) if slot_id else module
            if node.get("modules") is not None or slots.get("slots"):
                slot_id = slot_id or node.get("module")
                slot_names = slots.get("slots", [])
                if not slot_names or len(slot_names) > 4:
                    raise LayoutError("槽位模块必须声明一到四个槽")
                scene["background"] = {"module": slot_id, "tier": slots.get("tier", node.get("tier", "half")), "options": deepcopy(node.get("options", {}))}
                scene["tier"] = slots.get("tier", node.get("tier", "full"))
                scene["options"] = deepcopy(node.get("options", {}))
                children = node.get("modules", [])
                unavailable_slots = 0
                for index, slot in enumerate(slot_names):
                    child = children[index] if index < len(children) else {}
                    scene["modules"].append({"module": "", "tier": scene["tier"], "source": "", "payload": None})
                    if not isinstance(child, dict) or not child.get("module"):
                        continue
                    base_child = _apply_option_overrides(child, analysis_caps)
                    child = patch(dict(base_child), entry["id"] + "." + str(index))
                    if not child.get("hidden") and _matches_when(child.get("when"), analysis_caps):
                        try:
                            instance = paint(manifest, analysis, child, scope=scope, member=member, cache=view_cache, text_keys=text_keys,
                                             base_node=base_child)
                        except LayoutError as error:
                            unavailable_slots += 1
                            issues.append({"where": entry["id"] + "." + str(index), "code": "no_display_data" if isinstance(error, NoDisplayData) else "instance", "message": str(error)})
                            continue
                        instance["slot"] = slot
                        instance["slotIndex"] = index
                        scene["modules"][index] = instance
                if unavailable_slots and not any(it.get("module") for it in scene["modules"]):
                    continue
                if slot_id in manifest["modules"]:
                    scene["backgroundInstance"] = paint(manifest, analysis, node, scope=scope, member=member, cache=view_cache, text_keys=text_keys)
            else:
                instance = paint(manifest, analysis, node, scope=scope, member=member, cache=view_cache, text_keys=text_keys,
                                 base_node=base_node)
                if scope == "group" and plan["mode"] == "default" and not has_group_content(instance):
                    raise NoDisplayData("本屏没有可展示的实际记录，已略过")
                scene["modules"].append(instance)
                scene["tier"] = node.get("tier", module.get("tier", "full"))
            if scene["modules"] or scene.get("background"):
                scenes.append(scene)
        except LayoutError as error:
            issues.append({"where": entry["id"], "code": "no_display_data" if isinstance(error, NoDisplayData) else "instance", "message": str(error)})
    for key in overrides:
        if key not in used:
            issues.append({"where": key, "code": "unused_override", "message": "版面覆盖找不到对应的节点"})
    if scope == 'person' and member is not None and any(it.get('personalWhen') for sc in scenes for it in sc['modules']):
        from .visibility import scene_ids
        from ..view.reader import reader
        allowed = set(scene_ids({'scenes': scenes}, reader(analysis, member=member), member))
        scenes = [sc for sc in scenes if sc['id'] in allowed]
    annotate(scenes)
    assign(scenes, manifest)
    for index, scene in enumerate(scenes):
        scene["index"], scene["no"] = index, f"{index + 1:02d}"
    return {"theme": manifest["id"], "mode": plan["mode"], "plan": plan, "scope": scope, "member": member,
            "capabilities": capabilities(), "viewport": viewport, "scenes": scenes, "issues": issues}
