"""Resolved reply, mention and interaction events plus reusable graph indices."""

from collections import Counter, defaultdict
from ..artifacts import spooled, row_buffer
from ...corpus.projections import event_facts, fact_rows, reply_facts
from functools import lru_cache
from dataclasses import dataclass
from bisect import bisect_right
from array import array

from ..context import is_question
from .frozen import freeze


@dataclass(frozen=True, slots=True)
class RelationDataset:
    at: object
    replies: object
    combined: object
    outgoing: object
    adjacency: object
    weighted: object
    degree: object
    received: object
    sent: object
    mentioned: object
    mentions_sent: object
    count: object
    interactions: object
    interaction_sent: object
    interaction_received: object
    verbs: object
    personal_verbs: object
    reply_chain: object
    self_reply: object
    ignored_gaps: object
    qa: object
    necro: object
    personal_necro: object
    sort_keys: object
    question_count: object
    answer_delays: tuple
    reply_samples: object
    reply_references: object
    chain_targets: object
    necro_records: tuple
    question_examples: object
    interact_tails: object

    @classmethod
    @spooled
    def build(cls, messages, identity, events):
        interned = {key:key for key in identity.senders}
        keys, stamps, questions = [], array('q'), bytearray()
        question_count, count = Counter(), Counter()
        question_examples = defaultdict(list)
        recognize = lru_cache(maxsize=16384)(is_question)
        # Repeated timestamp/question point reads used to decode whole corpus
        # pages, including unrelated media. These immutable columns cost 9 bytes
        # per message and serve all neighbours, reply targets and mention gaps.
        for message in fact_rows(messages, ('sender', 'timestamp_ms', 'text')):
            key = identity.key_of(message.sender)
            stamp = message.timestamp_ms
            if key:
                count[key] += 1
            keys.append(interned.setdefault(key, key))
            stamps.append(stamp)
            text = message.text
            question = recognize(text) if len(text) <= 128 else is_question(text)
            questions.append(question)
            if question:
                question_count[key] += 1
                if len(question_examples[key]) < 3:
                    question_examples[key].append(text[:600])
        if hasattr(messages, "id_positions"):
            from ..artifacts import close_after_build
            ids = close_after_build(messages.id_positions(first=True))
        else:
            ids = {}
            for i, message in enumerate(messages):
                if message.message_id:
                    ids.setdefault(message.message_id, i)
        at, replies, received, sent, mentioned, mentions_sent = (Counter() for _ in range(6))
        combined = Counter()
        positions = defaultdict(lambda: array("q"))
        for index, pid in enumerate(keys):
            if pid:
                positions[pid].append(index)
        ignored_gaps, qa = defaultdict(lambda: array("d")), Counter()
        reply_chain, self_reply = Counter(), Counter()
        last, necro, personal_necro = None, (0.0, -1, -1, 0), {}
        reply_references = Counter()
        reply_samples = defaultdict(lambda: array("d"))
        chain_targets, necro_records = defaultdict(Counter), []
        answer_delays = row_buffer("relation-answer-delays")
        if question_count:
            next_other = array("q", [-1]) * len(messages)
            first, second = None, None
            for index in range(len(messages) - 1, -1, -1):
                pid = keys[index]
                if questions[index]:
                    target = first if first is not None and keys[first] != pid else second
                    next_other[index] = target if target is not None else -1
                if pid:
                    if first is None or keys[first] != pid:
                        second, first = first, index
                    else:
                        first = index
            for index, later in enumerate(next_other):
                if later >= 0 and stamps[later] - stamps[index] <= 600000:
                    answer_delays.append((stamps[later] - stamps[index]) / 1000)
        for index, message in reply_facts(messages):
            pid, ts = keys[index], stamps[index]
            reply = message.reply_to
            # Keep the separate event totals, but count a message only once
            # per recipient in the combined graph (e.g. a reply with an @).
            recipients = {}
            target, ref = "", None
            if reply:
                if pid and reply.message_id:
                    reply_references[pid] += 1
                if pid:
                    sent[pid] += 1
                target = identity.key_of_reply(reply) or ""
                ref = ids.get(reply.message_id) if reply.message_id else None
                if not target and ref is not None:
                    target = keys[ref]
                if target:
                    received[target] += 1
                    if pid and pid != target:
                        replies[pid, target] += 1
                        recipients[target] = None
                    if pid:
                        if last == (pid, target):
                            reply_chain[pid] += 1
                            chain_targets[pid][target] += 1
                        last = pid, target
                if pid and target == pid:
                    self_reply[pid] += 1
                if ref is not None:
                    source = keys[ref]
                    gap = (ts - stamps[ref]) / 1000
                    if ref < index and source and pid and source != pid and 0 < gap <= 86400:
                        reply_samples[pid, source].append(gap)
                    if source and pid and source != pid and questions[ref]:
                        qa[source, pid] += 1
                    if ref < index and ts > stamps[ref]:
                        days = (ts - stamps[ref]) / 86400000
                        # A bounded heap keeps the longest references, not every message body.
                        import heapq
                        heapq.heappush(necro_records, (days, index, ref))
                        if len(necro_records) > 20:
                            heapq.heappop(necro_records)
                        best, at_index, reference, n = necro
                        necro = (
                            (days, index, ref, n + 1)
                            if days > best
                            else (best, at_index, reference, n + 1)
                        )
                        old = personal_necro.get(source, (0.0, -1, -1, 0))
                        personal_necro[source] = (
                            (days, index, ref, old[3] + 1)
                            if days > old[0]
                            else (*old[:3], old[3] + 1)
                        )
            for mention in message.mentions:
                if mention.at_type == 1:
                    continue
                target = identity.key_of_mention(mention)
                if pid:
                    mentions_sent[pid] += 1
                if not target:
                    continue
                mentioned[target] += 1
                if pid and pid != target:
                    at[pid, target] += 1
                    recipients[target] = None
                later = positions.get(target, ())
                pos = bisect_right(later, index)
                ignored_gaps[target].append(
                    (stamps[later[pos]] - ts) / 1000
                    if pos < len(later)
                    else -(stamps[-1] - ts) / 1000 - 1
                )
            for other in recipients:
                combined[pid, other] += 1
        interactions, interaction_sent, interaction_received, verbs, interact_tails = (Counter() for _ in range(5))
        personal_verbs = defaultdict(Counter)
        for message in event_facts(events, ('interact',), interactions=True):
            action = message.interact
            if action is None:
                continue
            source, target = (
                identity.uid_to_key.get(action.from_uid),
                identity.uid_to_key.get(action.to_uid),
            )
            if source:
                interaction_sent[source] += 1
            if target:
                interaction_received[target] += 1
            if source and target and source != target:
                interactions[source, target] += 1
            if action.verb:
                verbs[action.verb] += 1
                if source:
                    personal_verbs[source][action.verb] += 1
            tail = (getattr(action, "tail", "") or "").strip()[:60]
            if tail:
                interact_tails[tail] += 1
        outgoing, adjacency, weighted, degree = (
            defaultdict(dict),
            defaultdict(set),
            defaultdict(Counter),
            Counter(),
        )
        for (source, target), value in combined.items():
            outgoing[source][target] = value
            adjacency[source].add(target)
            adjacency[target].add(source)
            weighted[source][target] += value
            weighted[target][source] += value
            degree[source] += 1
            degree[target] += 1

        def evidence(row):
            days, index, ref, n = row
            return (
                (
                    days,
                    index,
                    ref,
                    n,
                    keys[ref],
                    keys[index],
                    stamps[ref],
                    messages[ref].text,
                )
                if ref >= 0
                else None
            )

        return cls(
            *(
                freeze(value)
                for value in (
                    at,
                    replies,
                    combined,
                    outgoing,
                    adjacency,
                    weighted,
                    degree,
                    received,
                    sent,
                    mentioned,
                    mentions_sent,
                    count,
                    interactions,
                    interaction_sent,
                    interaction_received,
                    verbs,
                    personal_verbs,
                    reply_chain,
                    self_reply,
                    ignored_gaps,
                    qa,
                    evidence(necro),
                    {pid: evidence(row) for pid, row in personal_necro.items()},
                    {pid: identity.sort_key(pid) for pid in identity.senders},
                    question_count,
                    answer_delays.finish(),
                    reply_samples,
                    reply_references,
                    chain_targets,
                    tuple(dict(value=round(days, 2), pid=keys[index], sourcePid=keys[ref],
                               ts=stamps[ref], end_ts=stamps[index],
                               text="原消息：" + messages[ref].text[:600] + "\n引用回复：" + messages[index].text[:600])
                          for days, index, ref in sorted(necro_records, reverse=True)),
                    question_examples,
                    interact_tails,
                )
            )
        )
