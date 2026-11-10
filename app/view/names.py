"""Resolve declared person references from an explicit roster."""


def extra_names(extra, output, members):
    result = dict(extra)
    if output.format.get("wordsTop") and "preferences" in extra:
        ranked = sorted(extra["preferences"], key=lambda row: (-row["score"], row["word"]))
        result["words"] = [row["word"] for row in ranked[:output.format["wordsTop"]]]
        result.pop("preferences", None)
    for reference, name_field in output.format.get("references", ()):
        if result.get(reference):
            result[name_field] = members.get(result[reference], {}).get("name", result[reference])
    return result


def extra_display(extra, output):
    if output.format.get("wordsTop"):
        return "、".join(extra.get("words", ()))
    return ""
