"""Expand an editable plan into scenes; all data comes from pure views."""
from copy import deepcopy

from .manifest import LayoutError, normalize_manifest
from .motion import motion_spec, assign
from .normalize import normalize_plan
from .paint import paint
from .section import annotate
from ..view.ops import capabilities


def expand(manifest, analysis, plan=None, *, viewport="deck", scope="group", member=None, view_cache=None):
    if scope not in ("group", "person"):
        raise LayoutError("报告 scope 必须是 group 或 person")
    if member is not None and not any(row["pid"] == member for row in analysis.get("roster", [])):
        raise LayoutError("预览成员不在这份报告中")
    manifest = normalize_manifest(manifest)
    plan = normalize_plan(plan, manifest["id"])
    if scope == "person":
        plan = normalize_plan(plan.get("personal"), manifest["id"])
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
                walk(children, section=group_id or "", section_token=token, motion=own,
                     prefix=(prefix + "/" + identity).strip("/"), stack=stack + (group_id or identity,))
                continue
            node_id = str(node.get("id") or f"node-{position}")
            if not node_id or len(node_id) > 128:
                raise LayoutError("版面节点标识长度不合法")
            entries.append({"id": (prefix + "/" + node_id).strip("/"),
                "node": node, "section": section, "token": section_token,
                "motion": motion or motion_spec(None)})
            if len(entries) > 500:
                raise LayoutError("展开后的屏数超过上限")

    nodes = plan["items"] if plan["mode"] == "custom" else manifest.get("personalPlan" if scope == "person" else "defaultPlan", [])
    walk(nodes, motion=motion_spec(None))
    overrides, used = plan["overrides"], set()

    def patch(node, qualified):
        for key in (qualified,):
            if key not in overrides:
                continue
            used.add(key)
            override = overrides[key]
            if not isinstance(override, dict):
                raise LayoutError("版面覆盖必须是对象")
            for field in ("source", "hidden"):
                if field in override:
                    node[field] = deepcopy(override[field])
            for field in ("options", "data"):
                if field in override:
                    node[field] = dict(node.get(field, {}), **deepcopy(override[field]))
        return node

    scenes = []
    for entry in entries:
        base_node = entry["node"]
        node = patch(dict(base_node), entry["id"])
        if node.get("hidden"):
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
                    base_child = child
                    child = patch(dict(base_child), entry["id"] + "." + str(index))
                    if not child.get("hidden"):
                        try:
                            instance = paint(manifest, analysis, child, scope=scope, member=member, cache=view_cache,
                                             base_node=base_child)
                        except LayoutError as error:
                            unavailable_slots += 1
                            issues.append({"where": entry["id"] + "." + str(index), "code": "instance", "message": str(error)})
                            continue
                        instance["slot"] = slot
                        instance["slotIndex"] = index
                        scene["modules"][index] = instance
                if unavailable_slots and not any(it.get("module") for it in scene["modules"]):
                    continue
                if slot_id in manifest["modules"]:
                    scene["backgroundInstance"] = paint(manifest, analysis, node, scope=scope, member=member, cache=view_cache)
            else:
                scene["modules"].append(paint(manifest, analysis, node, scope=scope, member=member, cache=view_cache,
                                              base_node=base_node))
                scene["tier"] = node.get("tier", module.get("tier", "full"))
            if scene["modules"] or scene.get("background"):
                scenes.append(scene)
        except LayoutError as error:
            issues.append({"where": entry["id"], "code": "instance", "message": str(error)})
    for key in overrides:
        if key not in used:
            issues.append({"where": key, "code": "unused_override", "message": "没有找到唯一的节点；重复模块组请使用完整节点标识"})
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
