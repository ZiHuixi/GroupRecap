"""A successful empty fact table is distinct from a usable presentation."""
def has_payload(payload, primitive):
    if primitive in ("stat", "record"):
        return "value" in payload or bool(payload.get("text"))
    if primitive == "compare":
        return bool(payload.get("left") and payload.get("right"))
    slot = {"rank": "rows", "person": "rows", "pairs": "pairs", "dist": "bins", "series": "points",
            "calendar": "cells", "cloud": "words", "graph": "nodes", "meta": "checks"}[primitive]
    return bool(payload.get(slot))


def _group_observation(source, payload):
    """An empty cohort or an absent event cannot anchor a group story."""
    if source in ("life.newcomers::main", "social.forward::summary"):
        return (payload.get("value") or 0) > 0
    if source == "meme.stats::main":
        return not any(row.get("key") == "kept" and row.get("value") == 0
                       for row in payload.get("checks", ()))
    field = {"play.mbti::main": "type", "word.habit::main": "words",
             "word.punctPersona::main": "label", "pack.favorite::main": "md5"}.get(source)
    if field:
        return any(row.get(field) for row in payload.get("rows", ()))
    return True


def has_group_content(instance):
    """Keep secondary evidence when it can carry an otherwise empty default page."""
    sources = instance.get("inputSources", {})
    observations = [(sources[alias], value) for alias, value in instance.get("inputs", {}).items()]
    if instance.get("source"):
        observations.append((instance["source"], instance["payload"]))
    return not observations or any(_group_observation(*item) for item in observations)
