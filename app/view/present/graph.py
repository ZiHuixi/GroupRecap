"""Graph view preserves endpoint integrity after node selection."""
from copy import deepcopy
from .common import select, row_payload, payload_base


def present(measure, output, roster=(), rule=None, ops=None):
    selected, effective = select(measure, output, roster, rule, ops)
    nodes = [row_payload(row, output) for row in selected]
    people = {row["pid"]: row for row in roster}
    if output.format.get("nodes") == "person":
        for node in nodes:
            node["name"] = people.get(node["key"], {}).get("name", node["key"])
    elif output.format.get("nodes") == "community":
        for node in nodes:
            if "members" not in node:
                continue  # Revision 1 retained only its already-composed label.
            members = sorted(node.get("members", []), key=lambda key: (-people.get(key, {}).get("messages", 0), key))
            node["name"] = "、".join(people.get(key, {}).get("name", key) for key in members[:5]) + ("…" if len(members) > 5 else "")
    for node in nodes:
        node.setdefault("id", node["key"])
        node.setdefault("label", node.get("name", node["key"]))
    keys = {row["key"] for row in nodes}
    edges = []
    for edge in measure.get("edges", []):
        if edge["source"] not in keys or edge["target"] not in keys:
            continue
        row = deepcopy(edge)
        if "v" in row:
            row["value"] = row.pop("v")
        if output.format.get("nodes") == "person":
            row["source_name"] = people.get(row["source"], {}).get("name", row["source"])
            row["target_name"] = people.get(row["target"], {}).get("name", row["target"])
        edges.append(row)
    payload = payload_base(output, ops, measure)
    payload.update(nodes=nodes, edges=edges)
    if keys and output.format.get("focus") == "message_volume":
        payload["focus"] = min(keys, key=lambda key: (-people.get(key, {}).get("messages", 0), key))
    return payload
