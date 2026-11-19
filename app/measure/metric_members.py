"""Member profile and experimental similarity formulae."""

from .context import median
from .datasets.frozen import freeze


def member_summary(dataset):
    return dataset


def member_returns(dataset, *, days):
    return freeze(
        {
            pid: sum((b - a >= days for a, b in zip(sorted(row["days"]), sorted(row["days"])[1:])))
            for pid, row in dataset.people.items()
        }
    )


def behaviour_vector(row, start, end):
    count = row["count"]
    hours = range(start, end) if start < end else (*range(start, 24), *range(end))
    return (
        count,
        row["chars"] / count,
        (row["images"] + row["stickers"]) / count,
        (row["faces"] + row["market"]) / count,
        sum((row["hours"][h] for h in hours)) / count,
        row["replies"] / count,
        row["mentions"] / count,
        row["links"] / count,
        len(row["days"]),
    )


def member_twins(dataset, *, minimum, top, start, end):
    eligible = {pid: row for pid, row in dataset.people.items() if row["count"] >= minimum}
    reference = sorted(
        eligible, key=lambda pid: (-eligible[pid]["count"], eligible[pid]["sort_key"])
    )[:top]
    if len(reference) < 2:
        return None
    vectors = {pid: behaviour_vector(row, start, end) for pid, row in eligible.items()}
    means = [sum((vectors[pid][i] for pid in reference)) / len(reference) for i in range(9)]
    deviations = [
        max(
            (sum(((vectors[pid][i] - means[i]) ** 2 for pid in reference)) / len(reference)) ** 0.5,
            1e-09,
        )
        for i in range(9)
    ]
    normal = {
        pid: tuple(((row[i] - means[i]) / deviations[i] for i in range(9)))
        for pid, row in vectors.items()
    }

    # Identical vectors have distance zero. Keep the lowest two IDs so a
    # member can exclude itself while preserving the original tie rule.
    groups = {}
    for pid in sorted(normal):
        same = groups.setdefault(normal[pid], [])
        same.append(pid)

    def tree(nodes):
        if not nodes:
            return None
        # Avoid splitting on constant features such as reply rates when nobody
        # replies. A wider split separates the remaining points sooner.
        axis = max(range(9), key=lambda i: max(point[i] for point, _ in nodes)
                   - min(point[i] for point, _ in nodes))
        nodes.sort(key=lambda node: (node[0][axis], node[1]))
        mid = len(nodes) // 2
        point, pid = nodes[mid]
        return point, pid, axis, tree(nodes[:mid]), tree(nodes[mid + 1:])

    root = tree([(point, pids[0]) for point, pids in groups.items()])
    nearest, partners = {}, {}

    def squared_distance(left, right):
        return sum((x - y) ** 2 for x, y in zip(left, right))

    for point, pids in groups.items():
        if len(pids) > 1:
            for pid in pids:
                nearest[pid] = 0.0
                partners[pid] = pids[1] if pid == pids[0] else pids[0]
            continue
        pid = pids[0]
        best_distance, best_partner = float('inf'), ''

        def visit(node):
            nonlocal best_distance, best_partner
            other_point, other, axis, left, right = node
            delta = point[axis] - other_point[axis]
            if other != pid:
                value = squared_distance(point, other_point)
                if value < best_distance or (value == best_distance and other < best_partner):
                    best_distance, best_partner = value, other
            near, far = (left, right) if delta < 0 else (right, left)
            if near is not None:
                visit(near)
            if far is not None and delta ** 2 <= best_distance:
                visit(far)

        visit(root)
        nearest[pid] = round(best_distance ** 0.5, 3)
        partners[pid] = best_partner
    ordered = sorted(reference)
    pairs = {
        (a, b): round(squared_distance(normal[a], normal[b]) ** 0.5, 3)
        for i, a in enumerate(ordered)
        for b in ordered[i + 1 :]
    }
    return freeze(
        dict(
            reference=reference,
            vectors=vectors,
            means=means,
            deviations=deviations,
            nearest={pid: nearest[pid] for pid in normal},
            partners={pid: partners[pid] for pid in normal},
            pairs=pairs,
        )
    )


def playful_types(dataset, *, floor, long_chars, edge_ratio):
    raw = {}
    for pid, row in dataset.people.items():
        n = row["count"]
        if n < floor:
            continue
        raw[pid] = dict(
            EI=(row["mentions"] + row["replies"]) / n,
            SN=sum((n for length, n in row["lengths"].items() if length >= long_chars)) / n,
            TF=(row["images"] + row["stickers"] + row["faces"] + row["market"]) / n,
            JP=len(row["days"]) / (dataset.active_days or 1),
        )
    if len(raw) < 4:
        return freeze(dict(raw=raw, cutoffs={}, details={}, edge_people=0))
    cutoffs = {
        axis: median([row[axis] for row in raw.values()]) for axis in ("EI", "SN", "TF", "JP")
    }
    detail = {}
    for pid, row in raw.items():
        letters = "".join(
            (
                (
                    ("E", "I")
                    if axis == "EI"
                    else ("S", "N")
                    if axis == "SN"
                    else ("T", "F")
                    if axis == "TF"
                    else ("J", "P")
                )[0 if row[axis] >= cutoffs[axis] else 1]
                for axis in cutoffs
            )
        )
        detail[pid] = dict(
            type=letters,
            edge=any(
                (
                    cutoffs[axis] > 0
                    and abs(row[axis] - cutoffs[axis]) < cutoffs[axis] * edge_ratio
                    for axis in cutoffs
                )
            ),
            axes={axis: round(value, 4) for axis, value in row.items()},
        )
    return freeze(
        dict(
            raw=raw,
            cutoffs=cutoffs,
            details=detail,
            edge_people=sum((row["edge"] for row in detail.values())),
        )
    )
