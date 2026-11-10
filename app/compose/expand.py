"""Expand a v5 plan into scenes; all data comes from pure views."""
from collections import Counter
from copy import deepcopy

from .manifest import LayoutError, normalize_manifest
from .motion import motion_spec, assign
from .normalize import normalize_plan
from .paint import paint
from .section import annotate


def expand(manifest, analysis, plan=None, *, viewport="deck"):
    manifest = normalize_manifest(manifest)
    plan = normalize_plan(plan, manifest["id"])
    groups = manifest.get("groups", {})
    entries, issues = [], []
    token = 0

    def walk(nodes, *, section="", section_token=0, motion=None, prefix="", stack=()):
        nonlocal token
        if len(stack) > 8:
            raise LayoutError("模块组嵌套超过上限")
        for position, raw in enumerate(nodes):
            node = deepcopy(raw)
            group_id = node.get("group")
            if node.get("kind") == "group" or group_id or "items" in node and "module" not in node:
                if group_id and group_id in stack:
                    raise LayoutError("模块组包含循环引用")
                definition = groups.get(group_id, {})
                children = node.get("items") or definition.get("items")
                if children is None:
                    issues.append({"id": group_id, "code": "missing_group", "message": "模板中没有这个模块组"})
                    continue
                token += 1
                own = motion_spec(node.get("motion") or definition.get("motion"))
                if not own["name"] and not own["sequence"]:
                    own = motion
                identity = node.get("id") or f"{group_id or 'section'}-{position}"
                walk(children, section=group_id or "", section_token=token, motion=own,
                     prefix=(prefix + "/" + identity).strip("/"), stack=stack + (group_id or identity,))
                continue
            node_id = str(node.get("id") or f"node-{position}")
            if not node_id or len(node_id) > 128:
                raise LayoutError("版面节点标识长度不合法")
            entries.append({"id": (prefix + "/" + node_id).strip("/"), "baseId": node_id,
                "node": node, "section": section, "token": section_token,
                "motion": motion or motion_spec(None)})
            if len(entries) > 500:
                raise LayoutError("展开后的屏数超过上限")

    nodes = plan.get("nodes", []) if plan["mode"] == "custom" else manifest.get("defaultPlan", [])
    walk(nodes, motion=motion_spec(None))
    counts = Counter(entry["baseId"] for entry in entries)
    overrides, used = plan["overrides"], set()

    def patch(node, qualified, base_id=None):
        candidates = [qualified]
        if base_id and base_id != qualified and counts[base_id] == 1:
            candidates.append(base_id)
        for key in candidates:
            if key not in overrides:
                continue
            used.add(key)
            override = overrides[key]
            if not isinstance(override, dict):
                raise LayoutError("版面覆盖必须是对象")
            for field in ("source", "hidden"):
                if field in override:
                    node[field] = deepcopy(override[field])
            for field in ("options", "ops"):
                if field in override:
                    node[field] = dict(node.get(field, {}), **deepcopy(override[field]))
        return node

    scenes = []
    for entry in entries:
        node = patch(entry["node"], entry["id"], entry["baseId"])
        if node.get("hidden"):
            continue
        scene = {"id": entry["id"], "section": entry["section"], "_sectionToken": entry["token"],
                 "_motion": entry["motion"], "instances": []}
        try:
            module = manifest["modules"].get(node.get("module"), {})
            slot_id = node.get("slotModule") or node.get("background")
            slots = manifest.get("slotModules", {}).get(slot_id, {}) if slot_id else module
            if node.get("kind") == "slot-page" or node.get("modules") is not None or slots.get("slots"):
                slot_id = slot_id or node.get("module")
                slot_names = slots.get("slots", [])
                if not slot_names or len(slot_names) > 4:
                    raise LayoutError("槽位模块必须声明一到四个槽")
                scene["background"] = slot_id
                scene["span"] = slots.get("span", node.get("span", "full"))
                scene["options"] = deepcopy(node.get("options", {}))
                contents = node.get("contents", {})
                legacy_slots = node.get("modules", [])
                unavailable_slots = 0
                for index, slot in enumerate(slot_names):
                    child = contents.get(slot) if isinstance(contents, dict) else None
                    if child is None and index < len(legacy_slots):
                        child = legacy_slots[index]
                    if isinstance(child, str):
                        child = {"module": child}
                    if not isinstance(child, dict) or not child.get("module"):
                        continue
                    child = patch(deepcopy(child), entry["id"] + "." + str(index))
                    if not child.get("hidden"):
                        try:
                            instance = paint(manifest, analysis, child)
                        except LayoutError as error:
                            unavailable_slots += 1
                            issues.append({"id": entry["id"] + "." + str(index), "code": "instance", "message": str(error)})
                            continue
                        instance["slot"] = slot
                        instance["slotIndex"] = index
                        scene["instances"].append(instance)
                if unavailable_slots and not scene["instances"]:
                    continue
                if slot_id in manifest["modules"]:
                    scene["backgroundInstance"] = paint(manifest, analysis, node)
            else:
                scene["instances"].append(paint(manifest, analysis, node))
                scene["span"] = node.get("span", module.get("span", "full"))
            if scene["instances"] or scene.get("background"):
                scenes.append(scene)
        except LayoutError as error:
            issues.append({"id": entry["id"], "code": "instance", "message": str(error)})
    for key in overrides:
        if key not in used:
            issues.append({"id": key, "code": "unused_override", "message": "没有找到唯一的节点；重复模块组请使用完整节点标识"})
    annotate(scenes)
    assign(scenes, manifest)
    for index, scene in enumerate(scenes):
        scene["index"], scene["no"] = index, f"{index + 1:02d}"
    return {"version": 5, "template": manifest["id"], "mode": plan["mode"],
            "viewport": viewport, "scenes": scenes, "issues": issues}
