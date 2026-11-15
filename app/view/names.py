"""Resolve declared person references from an explicit roster."""


def extra_names(extra, output, members):
    result = dict(extra)
    if output.format.get("wordsTop") and "preferences" in extra:
        ranked = sorted(extra["preferences"], key=lambda row: (-row["score"], row["word"]))
        result["words"] = [row["word"] for row in ranked[:output.format["wordsTop"]]]
        result["wordDetails"] = [{"word": row["word"], "count": row["count"]}
                                 for row in ranked[:output.format["wordsTop"]] if "count" in row]
        result.pop("preferences", None)
    for reference, name_field in output.format.get("references", ()):
        if result.get(reference):
            result[name_field] = members.get(result[reference], {}).get("name", result[reference])
    for reference, name_field, limit in output.format.get("listReferences", ()):
        if reference in result:
            result[name_field] = sorted(members.get(pid, {}).get("name", pid) for pid in result[reference])[:limit]
    return result


def extra_display(extra, output):
    if output.format.get("partnerVerb") and extra.get("partnerName"):
        return "和 %s %s %d 次" % (extra["partnerName"], output.format["partnerVerb"], extra["total"])
    if output.format.get("accountLabel") and "hasAddress" in extra:
        return "号 " + extra["uin"] if extra.get("uin") else "号码已隐藏" if extra["hasAddress"] else "只有 uid"
    if output.format.get("wordsTop"):
        return "、".join(extra.get("words", ()))
    return ""
