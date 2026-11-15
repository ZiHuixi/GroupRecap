from copy import deepcopy

from app.declare.registry import ITEMS_BY_ID
from app.view.present.record import present


def test_surge_view_orders_and_bounds_evidence_without_mutating_measure():
    candidates = [
        dict(word=f"word-{i:02}", day="2026-01-01", count=i, z=float(i),
             mean=.1, deviation=.2, total=i)
        for i in range(20)
    ]
    measure = {"rows": {".": {"v": 19, "x": {"text": "word-19", "day": "2026-01-01", "z": 19.0}}},
               "facts": {"candidates": candidates}}
    original = deepcopy(measure)
    payload = present(measure, ITEMS_BY_ID["topic.surge"].outputs["main"])
    assert payload["candidateCount"] == 20
    assert len(payload["candidates"]) == 12
    assert payload["candidates"][0]["word"] == payload["text"]
    assert payload["candidates"][0]["mean"] == .1
    assert [row["count"] for row in payload["candidates"]] == list(range(19, 7, -1))
    assert measure == original
