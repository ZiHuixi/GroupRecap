"""Personal counts must use the same eligible messages as candidate admission."""
from types import SimpleNamespace

from app.measure.metric_culture import candidate_use


def test_authoritative_usage_does_not_rematch_ineligible_or_unnormalized_text():
    dataset = SimpleNamespace(
        mode="meme",
        candidates=({"text": "今天猫猫真可爱", "count": 2, "verdict": "梗"},),
        suppressed=(), stats={}, verdicts={"梗": 1},
        rows=(("a", 1, 8, "今天，猫猫真可爱！", 0),
              ("a", 2, 8, "今天猫猫真可爱", 0),
              ("b", 3, 8, "今天猫猫真可爱", 1)),
        usage={"今天猫猫真可爱": {"a": 2}},
    )
    result = candidate_use(dataset)
    assert result["best"]["a"] == ("今天猫猫真可爱", 2)
    assert "b" not in result["best"]
    assert sum(row[1] for row in result["best"].values()) == 2


def test_empty_authoritative_entry_is_not_repopulated_by_fallback():
    dataset = SimpleNamespace(
        mode="meme", candidates=({"text": "空证据", "count": 0, "verdict": "梗"},),
        suppressed=(), stats={}, verdicts={}, rows=(("a", 1, 3, "空证据", 0),),
        usage={"空证据": {}},
    )
    assert not candidate_use(dataset)["best"]


def test_numeric_samples_survive_authoritative_usage_without_double_counts():
    dataset = SimpleNamespace(
        mode="numeric", candidates=({"text": "666", "count": 1},),
        suppressed=(), stats={}, verdicts={}, rows=(("a", 1, 5, "真好666", 0),),
        usage={"666": {"a": 1}},
    )
    result = candidate_use(dataset)
    assert result["best"]["a"] == ("666", 1)
    assert result["examples"]["666"] == ("真好666",)


def test_complete_usage_avoids_a_second_scan_of_the_message_corpus():
    class UnneededRows:
        def __iter__(self):
            raise AssertionError('Complete mining evidence already supplies personal counts')

    dataset = SimpleNamespace(
        mode="meme", candidates=({"text": "固定表达", "count": 2, "verdict": "梗"},),
        suppressed=(), stats={}, verdicts={}, rows=UnneededRows(),
        usage={"固定表达": {"a": 2}},
    )
    assert candidate_use(dataset)["best"]["a"] == ("固定表达", 2)
