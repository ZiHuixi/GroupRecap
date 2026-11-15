"""Report-wide message selection and explicit vocabulary corrections."""
from .params import PARAMS

FILTER_SPECS = {spec.field: PARAMS.get(spec.derived_from, spec) if spec.derived else spec
                for spec in PARAMS.values() if spec.group == "filters"}


def input_settings(raw=None):
    raw = {} if raw is None else raw
    if not isinstance(raw, dict) or set(raw) - {"startMs", "endMs", "filters", "excludedWords", "mergedWords"}:
        raise ValueError("Unknown report input settings")
    filters = raw.get("filters", {})
    if not isinstance(filters, dict) or set(filters) - set(FILTER_SPECS):
        raise ValueError("Unknown report filter settings")
    result = {"filters": {}}
    words = raw.get("excludedWords", [])
    if not isinstance(words, list) or len(words) > 10000 or any(not isinstance(word, str) or not word.strip() or len(word) > 120 for word in words):
        raise ValueError("excludedWords must contain at most 10000 nonempty words, each at most 120 characters")
    if words:
        result["excludedWords"] = list(dict.fromkeys(word.strip() for word in words))
    merged = raw.get("mergedWords", {})
    if not isinstance(merged, dict) or len(merged) > 10000:
        raise ValueError("mergedWords must be a map of at most 10000 aliases")
    normalized = {}
    for alias, target in merged.items():
        if any(not isinstance(word, str) or not word.strip() or len(word) > 120 for word in (alias, target)):
            raise ValueError("归并词不能为空，且每个词不能超过120字")
        alias, target = alias.strip(), target.strip()
        if alias == target:
            raise ValueError("归并前后的词不能相同")
        if alias in normalized and normalized[alias] != target:
            raise ValueError("同一个词不能归并到多个目标")
        normalized[alias] = target
    if set(normalized) & set(normalized.values()):
        raise ValueError("不能链式或循环归并，请直接选择最终统一写法")
    if normalized:
        result["mergedWords"] = normalized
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
