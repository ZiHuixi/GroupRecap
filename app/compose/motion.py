"""Resolve semantic motion names from explicit section configuration."""


def motion_spec(raw):
    if isinstance(raw, str):
        return {"name": raw, "sequence": [], "params": {}}
    raw = raw if isinstance(raw, dict) else {}
    return {"name": raw.get("name", ""), "sequence": list(raw.get("sequence", [])), "params": dict(raw.get("params", {}))}


def assign(scenes, manifest):
    names = manifest.get("motions", {})
    fallback = manifest.get("defaultMotion") or next(iter(names), "")
    for index, scene in enumerate(scenes):
        spec = scene.pop("_motion")
        offset = scene.pop("_sectionOffset")
        sequence = spec["sequence"]
        if sequence and offset < len(sequence):
            name = sequence[offset]
        elif index and scene["groupBoundary"] in ("start", "cut"):
            name = fallback
        else:
            name = spec["name"] or fallback
        scene["motion"] = {"name": name, "css": names.get(name, "none"), "params": spec["params"]}
    return scenes
