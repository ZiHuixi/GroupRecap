"""Adjacent message timestamps and personal gap summaries, independent of thresholds."""
from dataclasses import dataclass
from functools import lru_cache
import json

from ...corpus import Corpus
from ...corpus.projections import TIMESTAMP_SQL, fact_rows
from ...corpus.snapshot import MessageSequence
from ...ingest.models import SenderRef
from ..artifacts import spooled, row_buffer

from .frozen import freeze


@dataclass(frozen=True, slots=True)
class GapDataset:
    timestamps: tuple
    people: tuple
    personal: object
    texts: tuple
    native: object = None

    @classmethod
    @spooled
    def build(cls, messages, key_of):
        from ..artifacts import ColumnSequence
        if isinstance(messages, MessageSequence):
            with Corpus(messages.path, readonly=True) as corpus:
                keys = freeze({sender: key_of(SenderRef(**json.loads(value)))
                               for sender, value in corpus.db.execute('SELECT sender_id,value FROM senders')})
            native = NativeGapRows(messages, keys)
            last, personal = {}, {}
            for stamp, person in native:
                _record_personal_gap(last, personal, stamp, person)
            return cls((), (), freeze(personal), (), native)
        rows, last, personal = row_buffer('gap-observations'), {}, {}
        for message in fact_rows(messages, ('sender', 'timestamp_ms', 'text')):
            ts, pid = message.timestamp_ms, key_of(message.sender)
            rows.append((ts, pid, message.text))
            _record_personal_gap(last, personal, ts, pid)
        observations = rows.finish()
        return cls(ColumnSequence(observations, 0), ColumnSequence(observations, 1),
                   freeze(personal), ColumnSequence(observations, 2))

    def adjacent(self):
        rows = iter(self.native) if self.native is not None else zip(self.timestamps, self.people)
        before = next(rows, None)
        for index, after in enumerate(rows, 1):
            yield index, before[0], after[0], before[1], after[1]
            before = after

    def text(self, index):
        return self.native.messages[index].text if self.native is not None else self.texts[index]


@dataclass(frozen=True, slots=True)
class NativeGapRows:
    messages: MessageSequence
    keys: object

    def __iter__(self):
        source = self.messages._projected_rows(f'{TIMESTAMP_SQL},v.sender_id', bodies=False, senders=False)
        # Bound the lookup cache even when historic sender dictionaries spill to disk.
        key_of = lru_cache(maxsize=8192)(self.keys.__getitem__)
        for _, stamp, sender in source:
            yield stamp, key_of(sender)


def _record_personal_gap(last, personal, stamp, person):
    if person:
        if person in last:
            count, longest = personal.get(person, (0, 0))
            personal[person] = count + 1, max(longest, stamp - last[person])
        last[person] = stamp
