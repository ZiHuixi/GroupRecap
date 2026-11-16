from types import SimpleNamespace

import pytest

from app.measure.datasets.temporal import TemporalDataset


def test_external_calendar_aggregates_match_every_in_memory_field(tmp_path):
    from collections.abc import Mapping,Sequence
    from dataclasses import fields
    from app.measure.artifacts import ArtifactStore,CURRENT_BUILD,close_readers
    from app.measure.datasets.temporal_sql import build
    rows = [message(pid,1767226800000+index*21600000,(5+index*6)%24)
            for index,pid in enumerate(['a,b','b',None,'a,b','b',None]*5)]
    for index,row in enumerate(rows):
        row.char_count=index
        row.image_count=index%2
        row.kind='image' if index%3 else 'text'
    expected = TemporalDataset.build(rows,lambda value:value)
    token = CURRENT_BUILD.set((ArtifactStore(tmp_path),'calendar-parity'))
    try:
        actual = build(rows,lambda value:value)
        def plain(value):
            if isinstance(value,Mapping): return {key:plain(item) for key,item in value.items()}
            if isinstance(value,Sequence) and not isinstance(value,(str,bytes)):
                return tuple(plain(item) for item in value)
            return value
        for field in fields(expected):
            assert plain(getattr(actual,field.name))==plain(getattr(expected,field.name)),field.name
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()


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
