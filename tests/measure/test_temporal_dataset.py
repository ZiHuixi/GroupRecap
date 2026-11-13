from types import SimpleNamespace

import pytest

from app.measure.datasets.temporal import TemporalDataset


def message(pid, timestamp, hour):
    return SimpleNamespace(sender=pid, timestamp_ms=timestamp, hour=hour, char_count=0, image_count=0, kind="text")


def test_temporal_dataset_is_the_shared_calendar_fact_table():
    dataset = TemporalDataset.build(
        [
            message("a", 1_767_226_800_000, 5),
            message("a", 1_767_226_800_000, 5),
            message("b", 1_767_270_000_000, 17),
        ],
        lambda sender: sender,
    )

    assert dataset.message_count == 3
    assert len(dataset.group_hour) == 24
    assert dataset.group_hour[5] == 2
    assert dataset.hours_for("a")[5] == 2
    assert sum(dataset.hours_for("a")) == 2
    assert sum(dataset.group_day.values()) == 3
    assert sum(dataset.months_for("b").values()) == 1
    assert sum(dataset.weekdays_for("b")) == 1
    with pytest.raises(TypeError):
        dataset.group_day[0] = 99
