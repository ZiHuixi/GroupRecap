"""Deliver analysis facts and composed scenes directly to a template."""
from copy import deepcopy
from .html import render
from ..view.reader import reader
from ..compose.expand import expand
from .html import read_manifest, template_dir


def _without_copy_drafts(value):
    """Publish resolved copy only; editable plans may retain stale or hidden drafts."""
    if isinstance(value, dict):
        return {key: _without_copy_drafts(child) for key, child in value.items() if key != "_aiCopy"}
    if isinstance(value, list):
        return [_without_copy_drafts(child) for child in value]
    return value


def render_analysis(analysis, layout, *, root=None, avatars=None, preview=False, media=None):
    data = {key: deepcopy(analysis[key]) for key in
            ("analysisId", "group", "roster", "addressing", "privacy") if key in analysis}
    data["avatars"] = deepcopy(avatars or {})
    data["media"] = deepcopy(media or {"images": {}, "personal": {}, "summary": {}})
    if analysis.get("addressing") == "uin" and not {"uin", "avatar"}.intersection(analysis.get("privacy", {}).get("hide", [])):
        data["avatars"].update({row["pid"]: row["avatarUrl"] for row in analysis.get("roster", []) if row.get("avatarUrl")})
    data["reader"] = reader(analysis, member=layout.get("member") or "") if preview else reader(analysis)
    if preview:
        data["readerUrl"] = "/api/analysis/" + analysis["analysisId"] + "/preview-reader/"
    manifest = read_manifest(template_dir(layout["theme"], root))
    if "personalPlan" in manifest:
        if preview:
            data["personalLayout"] = {"scenes": []}
        elif layout.get("scope") == "person":
            data["personalLayout"] = layout
        else:
            data["personalLayout"] = expand(manifest, analysis, layout.get("plan"), scope="person")
    if "personalLayout" in data:
        data["personalLayout"] = _without_copy_drafts(data["personalLayout"])
    return render(layout["theme"], data, _without_copy_drafts(layout), root=root,
                  asset_url_prefix=("/api/templates/" + layout["theme"] + "/assets/") if preview else None)
