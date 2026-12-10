"""Plan the union of pictures used by the actual group and personal layouts."""

from collections import Counter

from .budget import Allocation

DEFAULTS = dict(personalTop=10, edge=256, memberScope="all", memberValue=1, groupImages=True, maxTotal=0)
LEGACY_OPTIONS = {"limit", "mediaBytes"}
IMAGE_SOURCES = {"pack.top::main", "pack.favorite::main", "media.hotImage::main"}

#: Shown on every tier above the group-page one when vendor CDN requests are required.
NETWORK_RISK_NOTE = "需从腾讯服务器下载图片；第三方客户端批量取图对账号的影响未知"

#: The group page alone needs about a handful of pictures, which is a page view
#: rather than a batch. It still leaves a request, so it says so without the
#: unknown-risk clause that the larger tiers carry.
NETWORK_LIGHT_NOTE = "需从腾讯服务器下载 {count} 张图片"


def _is_cdn_channel(key, channels, network):
    if channels is not None:
        channel = channels.get(key)
        value = channel.value if hasattr(channel, "value") else channel
        return value == "vendor_cdn"
    return bool(network)


def settings(value=None):
    result = {**DEFAULTS, **{key: item for key, item in (value or {}).items() if key not in LEGACY_OPTIONS}}
    if set(result) != set(DEFAULTS):
        raise ValueError("未知素材选项")
    if result["memberScope"] not in ("all", "top", "minMessages"):
        raise ValueError("未知个人页成员范围")
    if type(result["groupImages"]) is not bool:
        raise ValueError("素材选项超出范围：groupImages")
    for key, low, high in (
        ("personalTop", 0, 2**53 - 1),
        ("edge", 128, 512),
        ("memberValue", 1, 2**53 - 1),
        ("maxTotal", 0, 2**53 - 1),
    ):
        if type(result[key]) is not int or not low <= result[key] <= high:
            raise ValueError("素材选项超出范围：" + key)
    return result


def modules(layout):
    for scene in layout.get("scenes", []):
        yield from scene.get("modules", [])


def uses_personal_images(module):
    return module.get("source") == "pack.top::personal" or any(
        value.get("personalSource") == "pack.top::personal" for value in module.get("inputs", {}).values()
    )


def recommended_depth(choices, scores, highest):
    """Keep the first ranks that provide most of the image coverage."""
    depth = next(top for top in range(highest + 1) if scores[top] >= scores[highest] * .9)
    while depth and depth < highest and (
        scores[depth + 1] > scores[depth]
        and choices[depth + 1]["selectedCount"] == choices[depth]["selectedCount"]
    ):
        depth += 1
    return depth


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
           unavailable=(), available_only=False, with_presets=True, network=False, channels=None):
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
    personal_enabled = any(uses_personal_images(module) for module in modules(personal_layout))
    people = analysis.get("measures", {}).get("pack.top", {}).get("personal", {}).get("rows", {})
    lists = (
        {pid: cell.get("x", {}).get("top", ()) for pid, cell in people.items()}
        if personal_enabled
        else {}
    )
    group_keys = list(dict.fromkeys(group))
    limit = min(personal_layout.get("personalImageLimit", DEFAULTS["personalTop"]),
                max((len(rows) for rows in lists.values()), default=0))
    requested = options["personalTop"] = min(options["personalTop"], limit)
    eligible = {pid: rows for pid, rows in lists.items() if rows}
    members = {row["pid"]: row.get("messages", 0) for row in analysis.get("roster", [])}
    ranked = sorted(members.keys() | eligible.keys(), key=lambda pid: (-members.get(pid, 0), pid))

    def scoped(scope, value):
        if scope == "top":
            return {pid: eligible[pid] for pid in ranked[:value] if pid in eligible}
        if scope == "minMessages":
            return {pid: rows for pid, rows in eligible.items() if members.get(pid, 0) >= value}
        return eligible

    def evaluate(people, max_top, capture=None, group_keys=(), max_total=0):
        selected, considered = {}, set()
        choices, scores = [], []
        requested_keys, requested_visible = [], {}
        allocation = Allocation(budget)
        known_bytes = unknown = placements = 0
        covered = set()
        score = 0.0
        layers = [[] for _ in range(max_top + 1)]
        for pid, rows in people.items():
            for rank, row in enumerate(rows[:max_top], 1):
                if available(row["md5"]):
                    layers[rank].append((pid, row["md5"]))

        def add(keys):
            nonlocal known_bytes, unknown
            for key in keys:
                if key in considered:
                    continue
                considered.add(key)
                if max_total > 0 and len(selected) >= max_total:
                    continue
                size = sizes.get(key, estimated_size)
                if not allocation.add(size):
                    continue
                selected[key] = size
                if key in sizes:
                    known_bytes += size
                else:
                    unknown += 1

        add(group_keys)
        for top, layer_rows in enumerate(layers):
            if top:
                layer = Counter(key for _, key in layer_rows)
                if capture is not None and top <= capture:
                    references.update(layer)
                add(sorted(layer, key=lambda key: (-layer[key], sizes.get(key, estimated_size), key not in sizes, key)))
                included = [(pid, key) for pid, key in layer_rows if key in selected]
                covered.update(pid for pid, _ in included)
                placements += len(included)
                score += len(included) / (top * top)
            scores.append(score)
            cdn_count = sum(1 for key in selected if _is_cdn_channel(key, channels, network))
            choices.append(dict(personalTop=top, distinct=len(considered), selectedCount=len(selected),
                                cdnCount=cdn_count,
                                knownBytes=known_bytes, estimatedBytes=known_bytes + unknown * estimated_size,
                                unknown=unknown, coveredMembers=len(covered), placements=placements,
                                fits=len(considered) == len(selected)))
            if top == capture:
                requested_keys = list(selected)
                requested_visible = {pid: [row for row in rows[:top] if available(row["md5"]) and row["md5"] in selected]
                                     for pid, rows in people.items()} if top else {}
        return choices, scores, requested_keys, requested_visible

    selected_people = scoped(options["memberScope"], options["memberValue"])
    current_group = group_keys if options["groupImages"] else []
    choices, scores, requested_keys, requested_visible = evaluate(
        selected_people, limit, requested, current_group, max_total=options["maxTotal"],
    )
    current = choices[requested]
    presets = []
    preferred = None
    if with_presets:
        # Tier 0 fetches nothing, so it needs no capacity, no request and no warning.
        presets.append({**evaluate(eligible, 0)[0][0], "tier": 0, "groupImages": False,
                        "memberScope": "all", "memberValue": 1, "maxTotal": 0})
        all_choices, all_scores = choices, scores
        if selected_people is not eligible or not options["groupImages"] or options["maxTotal"] > 0:
            all_choices, all_scores, _, _ = evaluate(eligible, limit, group_keys=group_keys)
        presets.append({**all_choices[0], "tier": 1, "groupImages": True,
                        "memberScope": "all", "memberValue": 1, "maxTotal": 0})
        preferred = presets[1]
        if eligible and limit and all_choices[1]["fits"]:
            highest = max(choice["personalTop"] for choice in all_choices if choice["fits"])
            suitable = recommended_depth(all_choices, all_scores, highest)
            presets.append({**all_choices[1], "tier": 2, "groupImages": True,
                            "memberScope": "all", "memberValue": 1, "maxTotal": 0})
            if 1 < suitable < highest:
                presets.append({**all_choices[suitable], "tier": 3, "groupImages": True,
                                "memberScope": "all", "memberValue": 1, "maxTotal": 0})
            if highest > 1:
                presets.append({**all_choices[highest], "tier": 4, "groupImages": True,
                                "memberScope": "all", "memberValue": 1, "maxTotal": 0})
            has_cdn = any(preset.get("cdnCount", 0) > 0 for preset in presets[1:])
            if not has_cdn:
                # Tier 0 also has personalTop 0, so it must never win this lookup.
                preferred = next(choice for choice in presets[1:] if choice["personalTop"] == suitable)
        elif eligible and limit and all_choices[0]["fits"]:
            # The longest prefix of the activity ranking that can receive its
            # first image. Shared images and existing group images cost once.
            allocation = Allocation(budget)
            keys = set(group_keys)
            for key in group_keys:
                allocation.add(sizes.get(key, estimated_size))
            cutoff = 0
            for position, pid in enumerate(ranked, 1):
                if pid not in eligible:
                    continue
                key = eligible[pid][0]["md5"]
                if not available(key):
                    continue
                if key not in keys and not allocation.add(sizes.get(key, estimated_size)):
                    break
                keys.add(key)
                cutoff = position
            if cutoff:
                choice = evaluate(scoped("top", cutoff), 1, group_keys=group_keys)[0][1]
                presets.append({**choice, "tier": 2, "groupImages": True,
                                "memberScope": "top", "memberValue": cutoff, "maxTotal": 0})
                if not any(preset.get("cdnCount", 0) > 0 for preset in presets[1:]):
                    preferred = presets[-1]
        for preset in presets[1:]:
            cdn_count = preset.get("cdnCount", 0)
            if not cdn_count:
                continue
            if preset["tier"] == 1:
                preset["risk"] = NETWORK_LIGHT_NOTE.format(count=cdn_count)
                preset["riskLevel"] = "light"
            else:
                preset["risk"] = NETWORK_RISK_NOTE
                preset["riskLevel"] = "strong"
    has_any_cdn = any(choice.get("cdnCount", 0) > 0 for choice in choices)
    recommended = preferred or choices[0 if has_any_cdn else recommended_depth(choices, scores, limit)]
    return dict(
        options=options,
        personalImageLimit=limit,
        recommendedPersonalTop=recommended["personalTop"],
        recommendationComplete=recommended["coveredMembers"] == len(eligible if preferred else selected_people),
        recommendedOptions=({key: preferred[key] for key in ("personalTop", "memberScope", "memberValue", "groupImages")}
                            if preferred else {}),
        presets=presets,
        choices=choices,
        requestedDistinct=current["distinct"],
        selected=requested_keys,
        groupDistinct=len(group_keys),
        personalMembers=len(eligible),
        affectedMembers=sum(len(requested_visible.get(pid, ())) < len(rows[:requested])
                            for pid, rows in selected_people.items()),
        personal=requested_visible,
        resources=[dict(key=key, uses=references[key]) for key in requested_keys],
        omitted=current["distinct"] - len(requested_keys),
    )
