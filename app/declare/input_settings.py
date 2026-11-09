"""Report-wide message selection, distinct from per-item algorithm parameters."""
from .params import PARAMS

FILTER_SPECS = {spec.field: PARAMS.get(spec.derived_from, spec) if spec.derived else spec
                for spec in PARAMS.values() if spec.group == "filters"}


def input_settings(raw=None):
    raw = {} if raw is None else raw
    if not isinstance(raw, dict) or set(raw) - {"startMs", "endMs", "filters"}:
        raise ValueError("Unknown report input settings")
    filters = raw.get("filters", {})
    if not isinstance(filters, dict) or set(filters) - set(FILTER_SPECS):
        raise ValueError("Unknown report filter settings")
    result = {"filters": {}}
    for field, spec in FILTER_SPECS.items():
        default = list(spec.default) if isinstance(spec.default, tuple) else spec.default
        result["filters"][field] = spec.validate(filters.get(field, default))
    for key in ("startMs", "endMs"):
        value = raw.get(key, 0)
        if type(value) is not int or value < 0:
            raise ValueError(key + " must be a nonnegative millisecond timestamp")
        result[key] = value
    if result["endMs"] and result["startMs"] > result["endMs"]:
        raise ValueError("Report start time must not exceed end time")
    return result
