"""Context counts use lightweight activity rows without changing scope rules."""
from types import SimpleNamespace

import pytest

from app.ingest.models import SenderRef
from app.measure.context import InsightContext, local_day


@pytest.mark.parametrize('bounds', [(0, 0), (1000, 900000000), (1000, 0), (0, 1000)])
@pytest.mark.parametrize('empty', [False, True])
def test_activity_projection_matches_all_context_fields(bounds, empty):
    base = 1793080800000
    entries = [] if empty else [(SenderRef(uin=person), base+offset) for person, offset in
        [('a', 86400000*3), ('b', 0), ('alias', 1000), ('', -86400000),
         ('a', 0), ('b', 86400000), ('', 86400000*5)]]
    identity = SimpleNamespace(key_of=lambda sender: 'a' if sender.uin == 'alias' else sender.uin)
    class Projection:
        calls = 0
        def __iter__(self):
            raise AssertionError('context decoded complete messages')
        def activity_rows(self):
            self.calls += 1
            assert self.calls == 1
            return iter(entries)
    source = Projection()
    options = dict(start_ms=bounds[0], end_ms=bounds[1])
    expected = InsightContext([SimpleNamespace(sender=sender, timestamp_ms=stamp)
                               for sender, stamp in entries], identity, **options)
    actual = InsightContext(source, identity, **options)
    for field in ('per', 'active_day_counts', 'total', 'start_day', 'end_day', 'day_count',
                  'current_item', 'source_signatures', '_floors', '_params'):
        assert getattr(actual, field) == getattr(expected, field)
    assert actual.keys_of() == expected.keys_of()
    assert source.calls == 1
    if not empty:
        assert actual.total == 5 and dict(actual.per) == {'a': 3, 'b': 2}
        assert actual.active_days('a') == 2 and actual.active_days('b') == 2
        assert actual.count_of('') == 0 and actual.active_days('absent') == 0
        if bounds == (0, 0):
            assert actual.start_day == local_day(base-86400000)
            assert actual.end_day == local_day(base+86400000*5)
