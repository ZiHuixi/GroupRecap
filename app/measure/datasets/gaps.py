"""Adjacent message timestamps and personal gap summaries, independent of thresholds."""
from ..artifacts import spooled, row_buffer
from ...corpus.projections import fact_rows
from dataclasses import dataclass

from .frozen import freeze


@dataclass(frozen=True, slots=True)
class GapDataset:
    timestamps: tuple
    people: tuple
    personal: object
    texts: tuple

    @classmethod
    @spooled
    def build(cls, messages, key_of):
        from ..artifacts import ColumnSequence
        rows, last, personal = row_buffer('gap-observations'), {}, {}
        for message in fact_rows(messages, ('sender', 'timestamp_ms', 'text')):
            ts, pid = message.timestamp_ms, key_of(message.sender)
            rows.append((ts, pid, message.text))
            if pid:
                if pid in last:
                    count, longest = personal.get(pid, (0, 0))
                    personal[pid] = count+1, max(longest, ts-last[pid])
                last[pid] = ts
        observations = rows.finish()
        return cls(ColumnSequence(observations, 0), ColumnSequence(observations, 1),
                   freeze(personal), ColumnSequence(observations, 2))
