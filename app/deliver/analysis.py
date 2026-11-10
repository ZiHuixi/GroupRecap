"""Native analysis/scene delivery with a read adapter for format-1 templates."""
from copy import deepcopy

from ..view.report import report
from .html import render


def legacy_scene(layout):
    adapted = {"theme": layout["template"], "standard": 1, "mode": layout["mode"],
               "viewport": layout["viewport"], "issues": deepcopy(layout["issues"]),
               "motion": {}, "scenes": []}
    for scene in layout["scenes"]:
        target = deepcopy(scene)
        target["tier"] = target.pop("span", "full")
        target["group"] = target.pop("section", "")
        target["groupBoundary"] = target.pop("boundary")
        instances = target.pop("instances")
        target["modules"] = []
        if isinstance(target.get("background"), str):
            target["background"] = {"module": target["background"], "tier": target["tier"],
                                     "options": target.get("options", {})}
        for instance in instances:
            instance["tier"] = instance.pop("span", "full")
            if isinstance(instance.get("source"), dict):
                instance["sourceRef"] = dict(instance["source"])
                instance["source"] = instance["source"]["itemId"]
            slot = instance.pop("slotIndex", len(target["modules"]))
            while len(target["modules"]) <= slot:
                target["modules"].append({"module": "", "tier": target["tier"], "source": "", "payload": None})
            target["modules"][slot] = instance
        adapted["scenes"].append(target)
    return adapted


def render_analysis(analysis, layout, *, manifest_version=1, root=None, avatars=None):
    data = report(analysis) if manifest_version != 5 else analysis
    if avatars is not None:
        data = deepcopy(data)
        data["avatars"] = deepcopy(avatars)
    scenes = legacy_scene(layout) if manifest_version != 5 else layout
    return render(layout["template"], data, scenes, root=root)
