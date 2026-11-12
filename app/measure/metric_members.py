"""Member profile and experimental similarity formulae."""

from .context import median
from .datasets.frozen import freeze


def member_summary(dataset):
    return dataset


def member_ghost(dataset, *, days):
    return freeze(
        {
            pid: sum(b - a >= days for a, b in zip(sorted(row["days"]), sorted(row["days"])[1:]))
            for pid, row in dataset.people.items()
        }
    )


def member_air(dataset, *, maximum):
    return freeze(
        {
            pid: row["count"] <= maximum and not row["received"] and not row["mentioned"]
            for pid, row in dataset.people.items()
            if row["count"]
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
        sum(row["hours"][h] for h in hours) / count,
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
    means = [sum(vectors[pid][i] for pid in reference) / len(reference) for i in range(9)]
    deviations = [
        max(
            (sum((vectors[pid][i] - means[i]) ** 2 for pid in reference) / len(reference)) ** 0.5,
            1e-9,
        )
        for i in range(9)
    ]
    normal = {
        pid: tuple((row[i] - means[i]) / deviations[i] for i in range(9))
        for pid, row in vectors.items()
    }

    # Exact nearest neighbour lookup. The reference cohort only determines scale;
    # every eligible member remains a candidate in the personal result.
    def tree(keys, depth=0):
        if not keys:
            return None
        axis = depth % 9
        keys = sorted(keys, key=lambda pid: (normal[pid][axis], pid))
        mid = len(keys) // 2
        return keys[mid], axis, tree(keys[:mid], depth + 1), tree(keys[mid + 1 :], depth + 1)

    root = tree(list(normal))
    nearest = {}
    partners = {}

    def distance(a, b):
        return sum((x - y) ** 2 for x, y in zip(normal[a], normal[b]))

    for pid in normal:
        best = [float("inf"), ""]

        def visit(node):
            if node is None:
                return
            other, axis, left, right = node
            delta = normal[pid][axis] - normal[other][axis]
            if other != pid:
                value = distance(pid, other)
                if (value, other) < tuple(best):
                    best[:] = value, other
            near, far = (left, right) if delta < 0 else (right, left)
            visit(near)
            if delta * delta <= best[0]:
                visit(far)

        visit(root)
        nearest[pid] = round(best[0] ** 0.5, 3)
        partners[pid] = best[1]
    ordered = sorted(reference)
    pairs = {
        (a, b): round(distance(a, b) ** 0.5, 3)
        for i, a in enumerate(ordered)
        for b in ordered[i + 1 :]
    }
    return freeze(
        dict(
            reference=reference,
            vectors=vectors,
            means=means,
            deviations=deviations,
            nearest=nearest,
            partners=partners,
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
            SN=sum(n for length, n in row["lengths"].items() if length >= long_chars) / n,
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
        detail[pid] = dict(
            type=letters,
            edge=any(
                cutoffs[axis] > 0 and abs(row[axis] - cutoffs[axis]) < cutoffs[axis] * edge_ratio
                for axis in cutoffs
            ),
            axes={axis: round(value, 4) for axis, value in row.items()},
        )
    return freeze(
        dict(
            raw=raw,
            cutoffs=cutoffs,
            details=detail,
            edge_people=sum(row["edge"] for row in detail.values()),
        )
    )
