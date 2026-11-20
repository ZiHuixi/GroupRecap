"""Indexed message observations and counts shared by behaviour and record metrics."""

from collections import Counter, defaultdict
from ...corpus.projections import fact_rows
from dataclasses import dataclass

from ..context import punct_count, _PARTICLES
from .frozen import freeze


@dataclass(frozen=True, slots=True)
class MessageDataset:
    rows: tuple
    count: object
    chars: object
    length_counts: object
    personal_lengths: object
    hour_length_totals: object
    personal_hour_length_totals: object
    text_lengths: object
    punctuation: object
    particles: object
    typing_gaps: object
    reply_latency: object
    other_gaps: object
    chances: object
    texts: object
    personal_texts: object
    longest: object
    personal_longest: object
    visual: object
    second_people: object
    minute_people: object
    flags: object
    particle_people: object

    @classmethod
    def build(cls, messages, key_of, *, rows_factory=tuple):
        from ..artifacts import CURRENT_BUILD
        if CURRENT_BUILD.get() and hasattr(messages,'id_positions'):
            from .messages_sql import build
            return build(messages,key_of,rows_factory=rows_factory)
        rows = rows_factory(
            (key_of(m.sender), m.timestamp_ms, m.char_count, m.text, m.image_count)
            for m in fact_rows(messages, ('sender', 'timestamp_ms', 'char_count', 'text', 'image_count'))
        )
        count, chars, length_counts = Counter(), Counter(), Counter()
        personal_lengths = defaultdict(Counter)
        hour_length_totals = defaultdict(lambda: [0, 0])
        personal_hour_length_totals = defaultdict(lambda: defaultdict(lambda: [0, 0]))
        text_lengths, punctuation, particles = Counter(), Counter(), Counter()
        particle_people = defaultdict(Counter)
        typing_gaps, reply_latency, other_gaps = (
            defaultdict(list),
            defaultdict(list),
            defaultdict(list),
        )
        chances, texts, personal_texts = Counter(), Counter(), defaultdict(Counter)
        longest, personal_longest, visual = None, {}, Counter()
        second_people, minute_people = defaultdict(set), defaultdict(set)
        ids = messages.id_positions() if hasattr(messages,'id_positions') else {m.message_id: i for i, m in enumerate(messages) if m.message_id}
        flags = {key: Counter() for key in ("forwards", "forward_messages", "forward_contained", "forward_unknown", "links")}
        last = {}
        for index, (message, row) in enumerate(zip(messages, rows)):
            pid, ts, length, text, images = row
            length_counts[length] += 1
            bucket = hour_length_totals[message.hour]
            bucket[0] += length
            bucket[1] += 1
            if longest is None or length > longest[2]:
                longest = row
            body = text.strip()
            if body:
                texts[body] += 1
                if body[-1] in _PARTICLES:
                    particles[body[-1]] += 1
                    if pid:
                        particle_people[body[-1]][pid] += 1
            if pid:
                flags["forwards"][pid] += message.forward_count
                flags["forward_messages"][pid] += int(message.forward_count > 0)
                flags["forward_contained"][pid] += message.forward_message_count
                flags["forward_unknown"][pid] += message.forward_unknown_count
                flags["links"][pid] += bool(message.has_link)
                count[pid] += 1
                chars[pid] += length
                personal_lengths[pid][length] += 1
                bucket = personal_hour_length_totals[pid][message.hour]
                bucket[0] += length
                bucket[1] += 1
                text_lengths[pid] += len(text)
                punctuation[pid] += punct_count(text)
                visual[pid] += (
                    images + message.sticker_count + message.face_count + message.market_face_count
                )
                if body:
                    personal_texts[pid][body] += 1
                else:
                    # Keep the inventory aligned; text-only metrics explicitly omit this key.
                    personal_texts[pid][""] += 1
                if pid not in personal_longest or length > personal_longest[pid][2]:
                    personal_longest[pid] = row
                if pid in last and 0 <= ts - last[pid] <= 3600000:
                    typing_gaps[pid].append((ts - last[pid]) / 1000)
                last[pid] = ts
                second_people[ts // 1000].add(pid)
                minute_people[ts // 60000].add(pid)
            reply = message.reply_to
            ref = ids.get(reply.message_id) if reply and reply.message_id else None
            if (
                ref is not None
                and ref < index
                and 0 <= ts - rows[ref][1] <= 86400000
                and rows[ref][0]
            ):
                reply_latency[rows[ref][0]].append((ts - rows[ref][1]) / 1000)
        # Nearest later message by another sender, O(messages), including tails
        # Negative encodes an observed tail with no later other sender; metrics
        # exclude it when that observation is shorter than their threshold.
        first, second = None, None
        for index in range(len(rows) - 1, -1, -1):
            pid, ts, *_ = rows[index]
            target = first if first is not None and first[0] != pid else second
            if index < len(rows) - 1 and pid:
                chances[pid] += 1
                other_gaps[pid].append((target[1] - ts) / 1000 if target else -(rows[-1][1]-ts)/1000-1)
            if first is None or first[0] != pid:
                second, first = first, (pid, ts)
            else:
                first = pid, ts
        return cls(
            rows,
            *(
                freeze(value)
                for value in (
                    count,
                    chars,
                    length_counts,
                    personal_lengths,
                    hour_length_totals,
                    personal_hour_length_totals,
                    text_lengths,
                    punctuation,
                    particles,
                    typing_gaps,
                    reply_latency,
                    other_gaps,
                    chances,
                    texts,
                    personal_texts,
                    longest,
                    personal_longest,
                    visual,
                    second_people,
                    minute_people,
                    flags,
                    particle_people,
                )
            ),
        )
