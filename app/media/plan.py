"""Plan the union of pictures used by the actual group and personal layouts."""

from collections import Counter

DEFAULTS = dict(personalTop=10, edge=256)
LEGACY_OPTIONS = {"limit", "mediaBytes"}
IMAGE_SOURCES = {"pack.top::main", "pack.favorite::main", "media.hotImage::main"}


def settings(value=None):
    result = {**DEFAULTS, **{key: item for key, item in (value or {}).items() if key not in LEGACY_OPTIONS}}
    if set(result) != set(DEFAULTS):
        raise ValueError("未知素材选项")
    for key, low, high in (
        ("personalTop", 0, 10),
        ("edge", 128, 512),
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


def demand(analysis, group_layout, personal_layout, options=None, *, budget=None, sizes=None,
           unavailable=(), available_only=False):
    options = settings(options)
    unavailable, sizes = set(unavailable), sizes or {}

    def available(key):
        return key and key not in unavailable and (not available_only or key in sizes)
    # Use this report's processed files at the current edge as the sample.
    estimated_size = (sum(sizes.values()) // len(sizes) if sizes else 96 * 1024 * options["edge"] // 256)
    references = Counter()
    placements = [placement for module in modules(group_layout) for placement in _group_placements(module)]
    group = []
    planned = set()
    for _, tiles in sorted(placements, key=lambda placement: not placement[0]):
        for candidates in tiles:
            eligible = [key for key in candidates if available(key)]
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
    choices, scores = [], []
    requested = options["personalTop"]
    eligible = {pid: rows for pid, rows in lists.items() if rows}
    selected, considered = {}, set()
    known_bytes = unknown = used = 0

    def add(keys):
        nonlocal known_bytes, unknown, used
        for key in keys:
            if key in considered:
                continue
            considered.add(key)
            size = sizes.get(key, estimated_size)
            if budget is not None and not budget.fits(size, used, len(selected)):
                continue
            selected[key] = size
            used += budget.cost(size) if budget is not None else size
            if key in sizes:
                known_bytes += size
            else:
                unknown += 1

    add(group_keys)
    for top in range(DEFAULTS["personalTop"] + 1):
        if top:
            layer = Counter(rows[top - 1]["md5"] for rows in eligible.values()
                            if len(rows) >= top and available(rows[top - 1]["md5"]))
            if top <= requested:
                references.update(layer)
            add(sorted(layer, key=lambda key: (-layer[key], sizes.get(key, estimated_size), key not in sizes, key)))
        visible = {pid: [row for row in rows[:top] if row["md5"] in selected]
                   for pid, rows in eligible.items()} if top else {}
        score = sum(1 / (rank * rank) for rows in eligible.values()
                    for rank, row in enumerate(rows[:top], 1) if row["md5"] in selected)
        scores.append(score)
        choices.append(dict(personalTop=top, distinct=len(considered), selectedCount=len(selected),
                            knownBytes=known_bytes, estimatedBytes=known_bytes + unknown * estimated_size,
                            unknown=unknown, coveredMembers=sum(bool(rows) for rows in visible.values()),
                            fits=len(considered) == len(selected)))
        if top == requested:
            requested_keys = list(selected)
            requested_visible = visible
    # Keep the first rank as complete as capacity allows. Later ranks are optional
    # once they deliver 90% of the attainable rank-weighted personal coverage.
    recommended = next(top for top, score in enumerate(scores) if score >= scores[-1] * .9)
    while recommended and recommended < len(choices) - 1 and (
        scores[recommended + 1] > scores[recommended]
        and choices[recommended + 1]["selectedCount"] == choices[recommended]["selectedCount"]
    ):
        recommended += 1
    current = choices[requested]
    return dict(
        options=options,
        recommendedPersonalTop=recommended,
        recommendationComplete=choices[recommended]["coveredMembers"] == len(eligible),
        choices=choices,
        requestedDistinct=current["distinct"],
        selected=requested_keys,
        groupDistinct=len(group_keys),
        personalMembers=len(eligible),
        affectedMembers=sum(len(requested_visible.get(pid, ())) < len(rows[:requested])
                            for pid, rows in eligible.items()),
        personal=requested_visible,
        resources=[dict(key=key, uses=references[key]) for key in requested_keys],
        omitted=current["distinct"] - len(requested_keys),
    )
