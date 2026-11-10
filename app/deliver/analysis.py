"""Deliver analysis facts and composed scenes directly to a template."""
from copy import deepcopy
from .html import render
from ..view.reader import reader

def render_analysis(analysis, layout, *, root=None, avatars=None):
    data = deepcopy(analysis)
    data["avatars"] = deepcopy(avatars or {})
    data["reader"] = reader(analysis)
    return render(layout["theme"], data, layout, root=root)
