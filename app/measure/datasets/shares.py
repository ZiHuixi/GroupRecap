"""Structured share & activity facts extracted from semantic `source_details`."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Mapping

from ...corpus.projections import fact_rows
from .frozen import freeze


@dataclass(frozen=True, slots=True)
class ShareDataset:
    mini_apps: Mapping[str, int]
    mini_app_people: Mapping[str, int]
    person_mini_apps: Mapping[str, Mapping[str, int]]
    video_feeds: Mapping[str, int]
    video_feed_people: Mapping[str, int]
    person_video_feeds: Mapping[str, Mapping[str, int]]
    person_video_live: Mapping[str, int]
    video_live_total: int
    articles: Mapping[str, int]
    article_people: Mapping[str, int]
    person_articles: Mapping[str, Mapping[str, int]]
    person_solitaires: Mapping[str, int]
    solitaire_total: int
    person_wallet_red_packets: Mapping[str, int]
    person_wallet_transfers: Mapping[str, int]
    wallet_red_packets: int
    wallet_transfers: int
    person_call_voice: Mapping[str, int]
    person_call_video: Mapping[str, int]
    call_voice: int
    call_video: int

    @classmethod
    def build(cls, messages, key_of):
        mini_apps, video_feeds, articles = Counter(), Counter(), Counter()
        mini_people = defaultdict(set)
        video_people = defaultdict(set)
        article_people = defaultdict(set)
        person_mini = defaultdict(Counter)
        person_video = defaultdict(Counter)
        person_video_live = Counter()
        person_article = defaultdict(Counter)
        person_solitaires = Counter()
        person_red_packets = Counter()
        person_transfers = Counter()
        person_call_voice = Counter()
        person_call_video = Counter()
        video_live_total = solitaire_total = red_packets = transfers = call_voice = call_video = 0

        for message in fact_rows(messages, ("sender", "source_details")):
            details = getattr(message, "source_details", None)
            if not details or not isinstance(details, dict):
                continue
            pid = key_of(message.sender)

            mini = details.get("mini_app")
            if isinstance(mini, dict):
                name = str(mini.get("name") or mini.get("title") or mini.get("appId") or "未命名小程序").strip()
                if name:
                    mini_apps[name] += 1
                    if pid:
                        mini_people[name].add(pid)
                        person_mini[pid][name] += 1

            feed = details.get("video_feed")
            if isinstance(feed, dict):
                author = str(feed.get("author") or "未署名作者").strip()
                is_live = bool(feed.get("live"))
                if is_live:
                    video_live_total += 1
                    if pid:
                        person_video_live[pid] += 1
                if author:
                    video_feeds[author] += 1
                    if pid:
                        video_people[author].add(pid)
                        person_video[pid][author] += 1

            article = details.get("article")
            if isinstance(article, dict):
                source = str(article.get("source") or "未署名来源").strip()
                if source:
                    articles[source] += 1
                    if pid:
                        article_people[source].add(pid)
                        person_article[pid][source] += 1

            if isinstance(details.get("solitaire"), dict):
                solitaire_total += 1
                if pid:
                    person_solitaires[pid] += 1

            wallet = details.get("wallet")
            if isinstance(wallet, dict):
                if wallet.get("kind") == "transfer":
                    transfers += 1
                    if pid:
                        person_transfers[pid] += 1
                else:
                    red_packets += 1
                    if pid:
                        person_red_packets[pid] += 1

            call = details.get("call")
            if isinstance(call, dict):
                if call.get("mode") == "video":
                    call_video += 1
                    if pid:
                        person_call_video[pid] += 1
                else:
                    call_voice += 1
                    if pid:
                        person_call_voice[pid] += 1

        return cls(
            freeze(mini_apps),
            freeze({k: len(v) for k, v in mini_people.items()}),
            freeze(person_mini),
            freeze(video_feeds),
            freeze({k: len(v) for k, v in video_people.items()}),
            freeze(person_video),
            freeze(person_video_live),
            video_live_total,
            freeze(articles),
            freeze({k: len(v) for k, v in article_people.items()}),
            freeze(person_article),
            freeze(person_solitaires),
            solitaire_total,
            freeze(person_red_packets),
            freeze(person_transfers),
            red_packets,
            transfers,
            freeze(person_call_voice),
            freeze(person_call_video),
            call_voice,
            call_video,
        )
