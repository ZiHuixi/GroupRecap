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


def _group_placements(module):
    display = module.get("options", {})
    rules = module.get("reportImages")
    if rules is None:
        # Older themes can still use the generic image galleries. Statistics
        # such as pack.spread do not imply a need for an original image.
        rules = [dict(limit=display.get("visibleCount", 6), minimumOption="minimumValue")]
        rules.extend({**rules[0], "input": alias} for alias in module.get("inputSources", {}))
    for rule in rules:
        alias = rule.get("input")
        if alias is None:
            source, payload = module.get("source"), module.get("payload")
        else:
            source = module.get("inputSources", {}).get(alias)
            payload = module.get("inputs", {}).get(alias)
        if not payload or source not in IMAGE_SOURCES | {"pack.spread::main"}:
            continue
        limit = display.get(rule.get("limitOption"), rule.get("limit", 6))
        minimum = display.get(rule.get("minimumOption"), 0)
        rows = payload.get("rows") or payload.get("bins") or payload.get("pairs") or []
        rows = [row for row in rows if not row.get("state") or row["state"] == "ok"]
        if rule.get("eligibleOnly"):
            rows = [row for row in rows if row.get("eligible") is not False]
        if minimum and minimum > 0:
            rows = [row for row in rows if type(row.get("value")) in (int, float) and row["value"] >= minimum]
        visible = rows[:int(limit)] if limit > 0 else rows
        if source == "pack.spread::main" and rule.get("representative"):
            yield rule.get("primary", False), [row.get("stickerIds", []) for row in visible]
        elif source in IMAGE_SOURCES:
            yield rule.get("primary", False), [[resource_key(row, source)] for row in visible]


def demand(analysis, group_layout, personal_layout, options=None, *, unavailable=(), preferred=()):
    options = settings(options)
    unavailable, preferred = set(unavailable), set(preferred)
    references = Counter()
    placements = [placement for module in modules(group_layout) for placement in _group_placements(module)]
    group = []
    planned = set()
    for _, tiles in sorted(placements, key=lambda placement: not placement[0]):
        for candidates in tiles:
            eligible = [key for key in candidates if key and key not in unavailable]
            if not eligible:
                continue
            key = next((key for key in eligible if key in planned), eligible[0])
            group.append(key)
            planned.add(key)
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
        {pid: cell.get("x", {}).get("top", ()) for pid, cell in people.items()}
        if personal_enabled
        else {}
    )
    group_keys = list(dict.fromkeys(group))
    candidates = []
    unions = {}
    for top in range(11):
        union = set(group_keys)
        for rows in lists.values():
            union.update(row["md5"] for row in rows[:top] if row["md5"] not in unavailable)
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
        layer = Counter(row["md5"] for rows in lists.values() for row in rows[top : top + 1]
                        if row["md5"] not in unavailable)
        references.update(layer)
        for key in sorted(layer, key=lambda key: (-layer[key], key not in preferred, key)):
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
