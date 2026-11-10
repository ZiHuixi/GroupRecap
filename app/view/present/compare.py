"""Two complete comparison sides, never inferred from a single delta."""
from .common import row_payload, payload_base


def present(measure, output, roster=(), rule=None, ops=None):
    payload = payload_base(output, ops, measure)
    for side in ("left", "right"):
        if side in measure.get("rows", {}):
            payload[side] = row_payload({"key": side, **measure["rows"][side]}, output)
    transitions = payload.get("transitions", [])
    if output.format.get("vocabularyTransitions") and transitions and "jaccard" in transitions[-1]:
        for transition in transitions:
            transition["value"] = transition["jaccard"]
            transition["fromName"], transition["toName"] = transition["from"], transition["to"]
            transition["display"] = "%.2f（%d 个词留下、%d 个新词、%d 个不再出现）" % (
                transition["jaccard"], transition["shared"], transition["fresh"], transition["removed"])
            transition.pop("beforeWords", None)
            transition.pop("afterWords", None)
        latest = transitions[-1]
        payload["delta"] = "高频词集合相似度 %.2f；%d 个词留下、%d 个新词" % (latest["jaccard"], latest["shared"], latest["fresh"])
        for side, field, suffix in (("left", "shared", "个词留下"), ("right", "fresh", "个新词")):
            if side in payload:
                payload[side]["display"] = "%d %s" % (latest[field], suffix)
    return payload
