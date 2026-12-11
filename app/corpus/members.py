"""List resolved group members and bot detections from a frozen corpus."""
from __future__ import annotations

from collections import Counter
from typing import Iterable

from ..declare.analysis import fingerprint
from ..ingest.filters import detect_bots
from ..ingest.identity import UNKNOWN_KEY, is_system_sender
from ..ingest.models import SenderRef
from .snapshot import MessageSequence


def list_corpus_members(
    export,
    identity,
    *,
    start_ms: int = 0,
    end_ms: int = 0,
    include_keys: Iterable[str] = (),
) -> list[dict]:
    """Return speaking members (plus requested keys) sorted by message count descending."""
    if start_ms or end_ms:
        if isinstance(export.messages, MessageSequence):
            scoped = export.messages.select_range(
                fingerprint(["scope-v1", export.messages.dataset.as_dict(), start_ms, end_ms]),
                start_ms=start_ms,
                end_ms=end_ms,
            )
        else:
            scoped = [
                message
                for message in export.messages
                if (not start_ms or message.timestamp_ms >= start_ms)
                and (not end_ms or message.timestamp_ms <= end_ms)
            ]
    else:
        scoped = export.messages

    if hasattr(scoped, "sender_counts"):
        counts: Counter = Counter()
        cached = (
            scoped.cached_sender_counts()
            if scoped is export.messages and hasattr(scoped, "cached_sender_counts")
            else None
        )
        for sender, count in (scoped.sender_counts() if cached is None else cached):
            counts[identity.key_of(sender)] += count
    else:
        counts = Counter(identity.key_of(message.sender) for message in scoped)

    bots = detect_bots(scoped, identity)
    bot_by_key = {candidate.key: candidate for candidate in bots}
    forced = {key for key in include_keys if key}

    members = []
    for key, sender in identity.senders.items():
        if key == UNKNOWN_KEY:
            continue
        if is_system_sender(SenderRef(uin=sender.uin, uid=sender.uid, name=sender.display_name)):
            continue
        msg_count = int(counts.get(key, 0))
        if msg_count <= 0 and key not in forced:
            continue
        bot = bot_by_key.get(key)
        members.append(
            {
                "pid": key,
                "address": sender.uin or key,
                "name": sender.display_name,
                "aliases": list(sender.aliases),
                "messages": msg_count,
                "isBot": bot is not None,
                "botReasons": list(bot.reasons) if bot is not None else [],
            }
        )

    members.sort(key=lambda row: (-row["messages"], identity.sort_key(row["pid"])))
    return members
