"""Adjacent message timestamps and personal gap summaries, independent of thresholds."""
from dataclasses import dataclass

from .frozen import freeze


@dataclass(frozen=True, slots=True)
class GapDataset:
    timestamps: tuple
    people: tuple
    personal: object
    texts: tuple

    @classmethod
    def build(cls, messages, key_of):
        timestamps, people, last, personal = [], [], {}, {}
        for message in messages:
            ts, pid = message.timestamp_ms, key_of(message.sender)
            timestamps.append(ts)
            people.append(pid)
            if pid:
                if pid in last:
                    count, longest = personal.get(pid, (0, 0))
                    personal[pid] = count+1, max(longest, ts-last[pid])
                last[pid] = ts
        return cls(tuple(timestamps), tuple(people), freeze(personal), tuple(message.text for message in messages))
