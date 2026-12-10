"""Shared media facts used by resource, media and sticker views."""
from collections import defaultdict
from ..artifacts import spooled, row_buffer
from ...corpus.projections import fact_rows
from dataclasses import dataclass, replace
import hashlib
from typing import Mapping
from .frozen import freeze, freeze_pairs

from ...ingest.models import UNKNOWN_FILE_SIZE, Resource


def sticker_key(resource):
    """A hash proves identity; a shared URL is a weaker, explicit fallback.

    Filenames alone are not unique and must not conflate unrelated images.
    """
    return resource.md5 or ("url:" + hashlib.sha256(resource.url.encode('utf8')).hexdigest()
                            if resource.url.startswith(("https://", "http://")) else "")


def is_sticker(resource):
    """QQ marks stickers as an image subtype; WeChat gives them their own kind."""
    return resource.kind == "sticker" or (resource.kind == "image" and resource.subtype == "sticker")


@dataclass(frozen=True, slots=True)
class ResourceRecord:
    key: str
    count: int
    people: tuple[str, ...]
    size: int
    first_ts: int
    urls: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ResourceDataset:
    inventory: Mapping[str, ResourceRecord]
    by_person: Mapping[str, Mapping[str, int]]
    total: int
    occurrences: tuple[tuple[int, Resource], ...]
    sticker_events: tuple[tuple[str, str, int, int], ...]
    stickers: Mapping[str, ResourceRecord]
    person_bytes: Mapping[str, int]
    kind_bytes: Mapping[str, int]
    kind_counts: Mapping[str, int]
    resource_events: tuple
    cards: tuple
    person_images: Mapping[str, int]

    @classmethod
    @spooled
    def build(cls, messages, key_of):
        inventory = {}
        people = defaultdict(lambda: defaultdict(int))
        total = 0
        occurrences, sticker_events, resource_events, cards = (row_buffer("resource-"+label)
            for label in ("occurrences", "stickers", "events", "cards"))
        person_images = defaultdict(int)
        stickers, person_bytes, kind_bytes, kind_counts = {}, defaultdict(int), defaultdict(int), defaultdict(int)
        for index, message in enumerate(fact_rows(messages, ('sender', 'timestamp_ms', 'image_count', 'card_title', 'card_url', 'resources'))):
            person = key_of(message.sender)
            if person:
                person_images[person] += message.image_count
            if message.card_title or message.card_url:
                cards.append((person, message.card_title, message.card_url))
            for resource in message.resources:
                if resource.kind == "file" and resource.size >= UNKNOWN_FILE_SIZE:
                    resource = replace(resource, size=0)
                total += 1
                occurrences.append((index, resource))
                resource_events.append((person, message.timestamp_ms, resource))
                size = max(0, int(resource.size or 0))
                kind_bytes[resource.kind] += size
                kind_counts[resource.kind] += 1
                if person:
                    person_bytes[person] += size
                if is_sticker(resource) and (token := sticker_key(resource)):
                    sticker_events.append((token, person, message.timestamp_ms, size))
                    sticker = stickers.setdefault(token, {"count": 0, "people": set(), "size": 0, "first_ts": message.timestamp_ms, "urls": set()})
                    sticker["count"] += 1
                    if person:
                        sticker["people"].add(person)
                    sticker["size"] = max(sticker["size"], size)
                    sticker["first_ts"] = min(sticker["first_ts"], message.timestamp_ms)
                    if resource.url.startswith(("https://", "http://")):
                        sticker["urls"].add(resource.url)
                if not resource.md5:
                    continue
                key = resource.md5
                row = inventory.setdefault(key, {"count": 0, "people": set(), "size": 0, "first_ts": message.timestamp_ms, "urls": set()})
                row["count"] += 1
                if person:
                    row["people"].add(person)
                    people[person][key] += 1
                row["size"] = max(row["size"], int(resource.size or 0))
                row["first_ts"] = min(row["first_ts"], message.timestamp_ms)
                url = str(getattr(resource, "url", "") or "")
                if url.startswith(("https://", "http://")):
                    row["urls"].add(url)
        frozen = freeze_pairs((key, ResourceRecord(key, row["count"], tuple(sorted(row["people"])), row["size"], row["first_ts"], tuple(sorted(row["urls"])))) for key, row in inventory.items())
        sticker_rows = freeze_pairs((key, ResourceRecord(key, row["count"], tuple(sorted(row["people"])), row["size"], row["first_ts"], tuple(sorted(row["urls"])))) for key, row in stickers.items())
        return cls(freeze(frozen), freeze(people), total,
                   occurrences.finish(), sticker_events.finish(), freeze(sticker_rows), freeze(person_bytes), freeze(kind_bytes), freeze(kind_counts),
                   resource_events.finish(), cards.finish(), freeze(person_images))

    def for_person(self, person):
        return self.by_person.get(person, {})
