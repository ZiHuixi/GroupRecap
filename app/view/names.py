"""Resolve declared person references from an explicit roster."""


def extra_names(extra, output, members):
    result = dict(extra)
    for reference, name_field in output.format.get("references", ()):
        if result.get(reference):
            result[name_field] = members.get(result[reference], {}).get("name", result[reference])
    return result
