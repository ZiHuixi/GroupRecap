"""Report-wide message selection and explicit vocabulary corrections."""
from .params import PARAMS
from ..core.word_keys import word_key

FILTER_SPECS = {spec.field: PARAMS.get(spec.derived_from, spec) if spec.derived else spec
                for spec in PARAMS.values() if spec.group == "filters"}


def input_settings(raw=None):
    raw = {} if raw is None else raw
    if not isinstance(raw, dict) or set(raw) - {"startMs", "endMs", "filters", "excludedWords", "excludedMemes", "mergedWords", "joinedWords", "splitWords"}:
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
    memes = raw.get("excludedMemes", [])
    if not isinstance(memes, list) or len(memes) > 10000 or any(not isinstance(text, str) or not text.strip() or len(text) > 1000 for text in memes):
        raise ValueError("excludedMemes must contain at most 10000 nonempty expressions, each at most 1000 characters")
    if memes:
        result["excludedMemes"] = list(dict.fromkeys(text.strip() for text in memes))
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
    folded_merges = {}
    for alias, target in normalized.items():
        key = word_key(alias)
        if key in folded_merges and folded_merges[key] != target:
            raise ValueError("同一个词的大小写变体不能归并到多个目标写法")
        folded_merges[key] = target
    if any(word_key(target) != alias and word_key(target) in folded_merges
           and word_key(folded_merges[word_key(target)]) != word_key(target)
           for alias, target in folded_merges.items()):
        raise ValueError("不能链式或循环归并，请直接选择最终统一写法")
    if normalized:
        result["mergedWords"] = normalized
    joined = raw.get("joinedWords", [])
    if not isinstance(joined, list) or len(joined) > 10000 or any(
        not isinstance(word, str) or not word.strip() or len(word) > 120 for word in joined
    ):
        raise ValueError("joinedWords must contain at most 10000 nonempty words, each at most 120 characters")
    joined = list(dict.fromkeys(word.strip() for word in joined))
    split = raw.get("splitWords", {})
    if not isinstance(split, dict) or len(split) > 10000:
        raise ValueError("splitWords must be a map of at most 10000 forced splits")
    normalized_split = {}
    split_keys = {}
    for word, parts in split.items():
        if not isinstance(word, str) or not word.strip() or len(word) > 120:
            raise ValueError("拆分词不能为空，且不能超过120字")
        word = word.strip()
        if not isinstance(parts, list) or len(parts) < 2 or any(
            not isinstance(part, str) or not part.strip() or len(part) > 120 for part in parts
        ):
            raise ValueError("拆分词必须包含至少两个非空部分")
        parts = [part.strip() for part in parts]
        if "".join(parts) != word:
            raise ValueError("拆分部分必须按顺序拼接成原词")
        split_key = word_key(word)
        folded_parts = tuple(word_key(part) for part in parts)
        if split_key in split_keys and split_keys[split_key] != folded_parts:
            raise ValueError("同一个词的大小写变体不能使用不同的拆分边界")
        split_keys[split_key] = folded_parts
        normalized_split[word] = parts
    if {word_key(word) for word in joined} & set(split_keys):
        raise ValueError("同一个词不能同时强制成词和强制拆词")
    override_words = {word_key(word) for word in joined} | set(split_keys)
    if override_words & set(folded_merges):
        raise ValueError("强制成词/拆词不能同时作为归并别名")
    if joined:
        result["joinedWords"] = joined
    if normalized_split:
        result["splitWords"] = normalized_split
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
