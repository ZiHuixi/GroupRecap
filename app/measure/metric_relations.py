"""Sparse graph and relationship readings over resolved event facts."""

from collections import Counter, defaultdict
from .context import quantile
from .datasets.frozen import freeze


def relation_events(dataset):
    return dataset


def relation_summary(dataset):
    pairs = {}
    for (a, b), n in dataset.combined.items():
        pair = tuple(sorted((a, b)))
        pairs[pair] = pairs.get(pair, 0) + n
    focus, balance, arrow = ({}, {}, {})
    for pid, targets in dataset.outgoing.items():
        target = max(targets, key=targets.get)
        focus[pid] = (targets[target] / sum(targets.values()), target)
        for other, n in targets.items():
            back = dataset.combined.get((other, pid), 0)
            if back:
                score, total = (min(n, back) / max(n, back), n + back)
                if pid not in balance or (score, total) > balance[pid][:2]:
                    balance[pid] = (score, total, other, n, back)
            elif pid not in arrow or n > arrow[pid][0]:
                arrow[pid] = (n, other)
    nearest = {}
    for (a, b), n in pairs.items():
        for me, other in ((a, b), (b, a)):
            if me not in nearest or (-n, dataset.sort_keys[other]) < (
                -nearest[me][0],
                dataset.sort_keys[nearest[me][1]],
            ):
                nearest[me] = (n, other)
    balanced_pairs = {}
    arrows = {}
    for (a, b), value in dataset.combined.items():
        back = dataset.combined.get((b, a), 0)
        pair = tuple(sorted((a, b)))
        if back and min(value, back) / max(value, back) >= 0.8 and (pair not in balanced_pairs):
            balanced_pairs[pair] = (
                value + back,
                min(value, back) / max(value, back),
                a,
                b,
                value,
                back,
            )
        if value >= 10 and (not back):
            arrows[a, b] = value
    return freeze(
        {
            "dataset": dataset,
            "pairs": pairs,
            "focus": focus,
            "balance": balance,
            "arrow": arrow,
            "nearest": nearest,
            "balancedPairs": balanced_pairs,
            "arrowPairs": arrows,
        }
    )


def graph_topology(dataset):
    adjacency = dataset.adjacency
    forward = {
        node: {other for other in neighbours if other > node}
        for node, neighbours in adjacency.items()
    }
    triangles = sum(
        (len(forward[node] & forward[other]) for node in forward for other in forward[node])
    )
    examples = []
    for node in sorted(forward):
        for other in sorted(forward[node]):
            for last in sorted(forward[node] & forward[other]):
                examples.append((node, other, last))
                if len(examples) >= 8:
                    break
            if len(examples) >= 8:
                break
        if len(examples) >= 8:
            break
    bridge = {}
    for node, neighbours in adjacency.items():
        reach = set().union(*(adjacency[other] for other in neighbours)) if neighbours else set()
        reach.discard(node)
        bridge[node] = len(neighbours) * len(reach - neighbours)
    labels = {pid: pid for pid in dataset.weighted}
    for _ in range(10):
        changed = False
        for pid, targets in dataset.weighted.items():
            weights = Counter()
            for other, n in targets.items():
                weights[labels[other]] += n
            if weights:
                best = max(weights, key=lambda label: (weights[label], label))
                if best != labels[pid]:
                    labels[pid], changed = (best, True)
        if not changed:
            break
    groups = defaultdict(list)
    for pid, label in labels.items():
        groups[label].append(pid)
    return freeze(
        {
            "nodes": len(adjacency),
            "edges": sum(map(len, adjacency.values())) // 2,
            "triangleIncidences": triangles * 3,
            "triangles": triangles,
            "examples": examples,
            "bridge": bridge,
            "communities": groups,
            "degree": {pid: len(adjacency.get(pid, ())) for pid in dataset.count},
            "degreeThreshold": quantile(
                [len(adjacency.get(pid, ())) for pid in dataset.count], 0.1
            ),
        }
    )


def pagerank(dataset, *, damping, rounds):
    edges = dataset.at
    nodes = dict.fromkeys((pid for pair in edges for pid in pair))
    if not nodes:
        return freeze({"scores": {}, "nodes": 0, "edges": 0})
    weight = Counter()
    for (source, target), n in edges.items():
        weight[source] += n
    scores = {pid: 1 / len(nodes) for pid in nodes}
    for _ in range(rounds):
        nxt = {pid: (1 - damping) / len(nodes) for pid in nodes}
        for (source, target), n in edges.items():
            nxt[target] += damping * n / weight[source] * scores[source]
        scores = nxt
    return freeze({"scores": scores, "nodes": len(nodes), "edges": len(edges)})


def ignored(dataset, *, seconds):
    return freeze(
        {
            pid: (sum((gap > seconds for gap in gaps)) / len(gaps), len(gaps))
            for pid, raw in dataset.ignored_gaps.items()
            if (
                gaps := [
                    gap if gap >= 0 else -gap - 1 for gap in raw if gap >= 0 or -gap - 1 > seconds
                ]
            )
        }
    )


def pair_readings(edges, sort_keys):
    merged = Counter()
    for (a, b), n in edges.items():
        if a != b:
            merged[tuple(sorted((a, b)))] += n
    personal = {}
    for (a, b), n in merged.items():
        for me, other in ((a, b), (b, a)):
            if me not in personal or (-n, sort_keys[other]) < (
                -personal[me][0],
                sort_keys[personal[me][1]],
            ):
                personal[me] = (n, other)
    return freeze((merged, personal))


def interaction_pairs(dataset):
    return pair_readings(dataset.interactions, dataset.sort_keys)


def one_arrow(dataset, *, minimum, factor):
    rows, best = ({}, {})
    for (source, target), n in dataset.combined.items():
        back = dataset.combined.get((target, source), 0)
        if n < minimum or (back and n < factor * back):
            continue
        score = (n - back) * n / (n + back)
        rows[source, target] = (n, back, score)
        if source not in best or score > best[source][0]:
            best[source] = (score, target, back, n)
    return freeze((rows, best))


def participation(dataset, *, floor, minimum):
    pet = {
        pid: (dataset.mentioned.get(pid, 0) + dataset.interaction_received.get(pid, 0)) / n
        for pid, n in dataset.count.items()
        if n >= floor
    }
    tendency = {
        pid: dataset.sent.get(pid, 0) / n for pid, n in dataset.count.items() if n >= minimum
    }
    cold = {
        pid: float(
            n >= minimum
            and (not dataset.received.get(pid, 0))
            and (not dataset.mentioned.get(pid, 0))
            and (not dataset.interaction_received.get(pid, 0))
        )
        for pid, n in dataset.count.items()
    }
    return freeze(dict(pet=pet, tendency=tendency, cold=cold, counts=dataset.count))


def cited_share(dataset):
    total = sum(dataset.count.values())
    return freeze(
        dict(
            scores={pid: dataset.received.get(pid, 0) / n for pid, n in dataset.count.items() if n},
            overall=sum((dataset.received.get(pid, 0) for pid in dataset.count)) / (total or 1),
        )
    )
