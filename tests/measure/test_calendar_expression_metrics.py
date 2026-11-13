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
