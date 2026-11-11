"""Deliver analysis facts and composed scenes directly to a template."""
from copy import deepcopy
from .html import render
from ..view.reader import reader
from ..compose.expand import expand
from .html import read_manifest, template_dir

def render_analysis(analysis, layout, *, root=None, avatars=None):
    data = {key: deepcopy(analysis[key]) for key in
            ("analysisId", "group", "roster", "addressing", "privacy") if key in analysis}
    data["avatars"] = deepcopy(avatars or {})
    if analysis.get("addressing") == "uin" and not {"uin", "avatar"}.intersection(analysis.get("privacy", {}).get("hide", [])):
        data["avatars"].update({row["pid"]: row["avatarUrl"] for row in analysis.get("roster", []) if row.get("avatarUrl")})
    data["reader"] = reader(analysis)
    manifest = read_manifest(template_dir(layout["theme"], root))
    if "personalPlan" in manifest:
        if layout.get("scope") == "person":
            data["personalLayout"] = layout
        else:
            data["personalLayout"] = expand(manifest, analysis, layout.get("plan"), scope="person")
    return render(layout["theme"], data, layout, root=root)
