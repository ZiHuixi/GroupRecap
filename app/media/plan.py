"""Plan the union of pictures used by the actual group and personal layouts."""

from collections import Counter

DEFAULTS = dict(limit=100, personalTop=10, edge=256, mediaBytes=60_000_000)
IMAGE_SOURCES = {"pack.top::main", "pack.favorite::main", "media.hotImage::main"}


def settings(value=None):
    result = {**DEFAULTS, **(value or {})}
    if set(result) != set(DEFAULTS):
        raise ValueError("未知素材选项")
    for key, low, high in (
        ("limit", 1, 100),
        ("personalTop", 0, 10),
        ("edge", 128, 512),
        ("mediaBytes", 1_000_000, 60_000_000),
    ):
        if type(result[key]) is not int or not low <= result[key] <= high:
            raise ValueError("素材选项超出范围：" + key)
    return result


def modules(layout):
    for scene in layout.get("scenes", []):
        yield from scene.get("modules", [])


def resource_key(row, source):
    return str(row.get("md5") or (row.get("key") if source != "pack.favorite::main" else "") or "")


def demand(analysis, group_layout, personal_layout, options=None, *, unavailable=()):
    options = settings(options)
    unavailable = set(unavailable)
    group = []
    additional_group = []
    shared = []
    references = Counter()
    for module in modules(group_layout):
        display = module.get("options", {})
        limit = int(display.get("visibleCount", 6))
        minimum = display.get("minimumValue", 0)
        primary_count = {"recap-stickers": 8, "stickers": 9}.get(module.get("module"), 6)
        sources = [(module.get("source"), module.get("payload"))]
        sources.extend((source, module.get("inputs", {}).get(alias))
                       for alias, source in module.get("inputSources", {}).items())
        for source, payload in sources:
            if not payload:
                continue
            if source == "pack.spread::main":
                for row in payload.get("pairs", []):
                    keys = (key for key in row.get("stickerIds", []) if key not in unavailable)
                    if key := next(keys, None):
                        shared.append(key)
                        references[key] += 1
                continue
            if source not in IMAGE_SOURCES:
                continue
            rows = payload.get("rows") or payload.get("bins") or []
            keys = [resource_key(row, source) for row in rows if not row.get("state")
                    and (not minimum or isinstance(row.get("value"), (int, float)) and row["value"] >= minimum)]
            keys = [key for key in dict.fromkeys(keys) if key and key not in unavailable]
            shown = keys[:limit] if limit > 0 else keys
            group.extend(shown[:primary_count])
            additional_group.extend(shown[primary_count:])
            for key in shown:
                references[key] += 1
    personal_enabled = any(
        module.get("source") == "pack.top::personal"
        or any(
            value.get("personalSource") == "pack.top::personal"
            for value in module.get("inputs", {}).values()
        )
        for module in modules(personal_layout)
    )
    people = analysis.get("measures", {}).get("pack.top", {}).get("personal", {}).get("rows", {})
    lists = (
        {pid: [row for row in cell.get("x", {}).get("top", ()) if row["md5"] not in unavailable]
         for pid, cell in people.items()}
        if personal_enabled
        else {}
    )
    group_keys = list(dict.fromkeys(group + shared + additional_group))
    candidates = []
    unions = {}
    for top in range(11):
        union = set(group_keys)
        for rows in lists.values():
            union.update(row["md5"] for row in rows[:top])
        unions[top] = union
        candidates.append(
            dict(personalTop=top, distinct=len(union), fits=len(union) <= options["limit"])
        )
    recommended = max((top for top in range(11) if len(unions[top]) <= options["limit"]), default=0)
    # If top-1 cannot cover everybody, use the budget for the widest shared
    # top-1 coverage and expose omissions instead of silently disabling galleries.
    complete_recommendation = recommended > 0 or not any(lists.values())
    if not complete_recommendation:
        recommended = 1
    requested = options["personalTop"]
    # Round-robin by position, then shared popularity; group placements first.
    selected = group_keys[: options["limit"]]
    selected_set = set(selected)
    for top in range(requested):
        layer = Counter(row["md5"] for rows in lists.values() for row in rows[top : top + 1])
        references.update(layer)
        for key in sorted(layer, key=lambda key: (-layer[key], key)):
            if key not in selected_set and len(selected) < options["limit"]:
                selected.append(key)
                selected_set.add(key)
    affected = sum(
        any(row["md5"] not in selected_set for row in rows[:requested]) for rows in lists.values()
    )
    visible = {
        pid: [dict(row) for row in rows[:requested] if row["md5"] in selected_set]
        for pid, rows in lists.items()
    }
    return dict(
        options=options,
        recommendedPersonalTop=recommended,
        recommendationComplete=complete_recommendation,
        choices=candidates,
        requestedDistinct=len(unions[requested]),
        selected=selected,
        groupDistinct=len(set(group_keys)),
        personalMembers=len(lists),
        affectedMembers=affected,
        personal=visible,
        resources=[dict(key=key, uses=references[key]) for key in selected],
        omitted=len(unions[requested] - selected_set),
    )
