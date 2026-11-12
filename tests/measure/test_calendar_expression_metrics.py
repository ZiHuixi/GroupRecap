"""Shared observations, parameter isolation and corrected calendar boundaries."""

from collections import Counter

import pytest

from app.measure.datasets.emotes import EmoteDataset
from app.measure.metric_calendar import densest_window
from tests.measure.test_emote_facts import fixture_session
from tests.measure.test_lifecycle_facts import session_for


def test_expression_families_build_one_dataset_and_share_inventory_metrics(tmp_path, monkeypatch):
    datasets = []
    build = EmoteDataset.build.__func__

    def counted(cls, *args):
        result = build(cls, *args)
        datasets.append(result)
        return result

    monkeypatch.setattr(EmoteDataset, "build", classmethod(counted))
    session = fixture_session(tmp_path)
    from app.declare.recipes import RECIPES

    items = [key for key, recipe in RECIPES.items() if recipe.metric.startswith("expression.")]
    result = session.run("all-expressions", item_ids=items)
    assert not session.engine.errors
    assert len(datasets) == 1
    assert session.preprocessing.metrics.evaluations == {
        "expression.summary": 1,
        "expression.inventory": 2,
    }
    assert result["measures"]["emoji.count"]["main"]["rows"]["10002"]["v"] == 4
    with pytest.raises(TypeError):
        datasets[0].personal_names["emoji"]["10002"]["😀"] = 100


def test_dense_window_advances_to_real_fifteen_minute_peak():
    # The previous 30-minute left boundary hid the 14..28 peak completely.
    assert densest_window(Counter({0: 1, 14: 10, 28: 10})) == (20, 14, 28)
    assert densest_window(Counter({0: 10, 15: 10})) == (10, 0, 0)
    assert densest_window({}) == (0, 0, 0)


def test_drift_keeps_year_and_only_compares_adjacent_nonempty_months(tmp_path):
    session = session_for(
        tmp_path,
        [
            ("2025-12-01T10:00:00", "10001", "甲"),
            ("2026-01-01T11:00:00", "10001", "甲"),
            ("2026-03-01T12:00:00", "10001", "甲"),
            ("2026-12-01T13:00:00", "10001", "甲"),
        ],
    )
    result = session.run("drift", item_ids=["time.drift"])
    assert not session.engine.errors
    assert set(result["measures"]["time.drift"]["main"]["rows"]) == {"2025-12→2026-01"}
    assert result["measures"]["time.drift"]["main"]["rows"]["2025-12→2026-01"]["v"] == 1


def test_phase_excludes_late_first_month_and_does_not_invent_zero_baseline(tmp_path):
    session = session_for(
        tmp_path,
        [
            ("2026-02-15T10:00:00", "10001", "甲"),
            ("2026-03-01T10:00:00", "10001", "甲"),
            ("2026-05-01T10:00:00", "10001", "甲"),
        ],
    )
    before = session.run(
        "phase",
        item_ids=["life.phase", "cmp.monthOverMonth"],
        changes={"life.phase": {"threshold.life.phase_min_points": 2}},
    )
    assert not session.engine.errors
    rows = before["measures"]["life.phase"]["main"]["rows"]
    assert set(rows) == {"2026-03", "2026-04", "2026-05"}
    assert rows["2026-04"]["x"]["change"] == -100
    assert "change" not in rows["2026-03"]["x"]
    assert "change" not in rows["2026-05"]["x"]
    after = session.run(
        "relaxed",
        previous=before,
        item_ids=["life.phase", "cmp.monthOverMonth"],
        changes={"life.phase": {"threshold.cmp.month_start_max_day": 20}},
    )
    assert "2026-02" in after["measures"]["life.phase"]["main"]["rows"]
    assert after["measures"]["cmp.monthOverMonth"] == before["measures"]["cmp.monthOverMonth"]
