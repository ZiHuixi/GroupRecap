"""Contiguous section identity is independent of repeated section names."""


def annotate(scenes):
    index, first = -1, 0
    for position, scene in enumerate(scenes):
        token = scene.pop("_sectionToken")
        if position == 0 or token != scenes[position - 1].get("_sectionTokenValue"):
            index += 1
            first = position
        scene["sectionIndex"] = index
        scene["_sectionTokenValue"] = token
        scene["_sectionOffset"] = position - first
    for position, scene in enumerate(scenes):
        before = position > 0 and scenes[position - 1]["sectionIndex"] == scene["sectionIndex"]
        after = position + 1 < len(scenes) and scenes[position + 1]["sectionIndex"] == scene["sectionIndex"]
        scene["groupBoundary"] = "inside" if before and after else "end" if before else "start" if after else "cut"
        scene.pop("_sectionTokenValue", None)
    return scenes
