"""Write heterogeneous measurement checks without producing view payloads."""
from copy import deepcopy


def write_checks(out, checks, *, note=""):
    for index, check in enumerate(checks):
        cell = {}
        value = check.get("value")
        if type(value) in (int, float):
            cell["v"] = value
        extras = {key: deepcopy(value) for key, value in check.items() if key not in ("value", "display")}
        if "value" in check and type(value) not in (int, float):
            extras["value"] = deepcopy(value)
        if extras:
            cell["x"] = extras
        if check.get("display"):
            cell["d"] = str(check["display"])
        out.detail("main", str(index), **cell)
    if note:
        out.facts("main", note=note)
