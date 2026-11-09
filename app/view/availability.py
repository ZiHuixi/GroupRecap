"""A successful empty fact table is distinct from a usable presentation."""
def has_payload(payload, primitive):
    if primitive in ("stat", "record"):
        return "value" in payload or bool(payload.get("text"))
    if primitive == "compare":
        return bool(payload.get("left") and payload.get("right"))
    slot = {"rank": "rows", "person": "rows", "pairs": "pairs", "dist": "bins", "series": "points",
            "calendar": "cells", "cloud": "words", "graph": "nodes", "meta": "checks"}[primitive]
    return bool(payload.get(slot))
