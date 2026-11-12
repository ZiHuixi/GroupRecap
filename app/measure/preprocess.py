"""Build source instances from a parsed export, using each insight's own options."""
from __future__ import annotations

from dataclasses import dataclass, replace
from collections import Counter
from copy import copy

from .options import options_for
from ..declare.input_settings import input_settings as normalize_input_settings
from ..ingest.filters import apply_filters, FilterRules
from .context import InsightContext
from .datasets.temporal import TemporalDataset
from .datasets.resources import ResourceDataset
from .datasets.repeats import RepeatDataset
from .datasets.gaps import GapDataset
from .engine import SourceGraph
from .metrics import MetricStore
from .toolkit.chains import ChainOptions, CollapseOptions, collapse_repeats, detect_chains
from .toolkit.extra import ExtraBoards, RESOURCE_LABELS
from .toolkit.memes import MemeOptions, build_stage1, mine_memes_cached
from .toolkit.repeat import RepeatOptions, detect_repeats
from .toolkit.segment import SegmentOptions, Segmenter, load_stopwords
from .toolkit.shortmeme import ShortMemeOptions, NumericOptions, mine_short_memes, mine_numeric_strings
from .toolkit.wordpair import WordPairOptions, mine_word_pairs
from .toolkit.words import WordMiner, WordMiningOptions, finalize_word_frequency




@dataclass
class Messages:
    kept: list
    stats: object
    bots: tuple


@dataclass
class Tokens:
    texts: list
    tokens: list
    keys: list
    links: list
    segmenter: Segmenter
    messages: list


@dataclass
class Mining:
    raw: object
    dedup: object | None


class Preprocessing:
    def __init__(self, export, identity, *, resources=None, input_settings=None):
        self.export, self.identity = export, identity
        self.input_settings = normalize_input_settings(input_settings)
        self.scoped = [m for m in export.messages
                       if (not self.input_settings["startMs"] or m.timestamp_ms >= self.input_settings["startMs"])
                       and (not self.input_settings["endMs"] or m.timestamp_ms <= self.input_settings["endMs"])]
        self._messages = None
        self._member_scope = None
        self._activity = None
        self.metrics = MetricStore()
        self.graph = SourceGraph({
            "messages": self.messages, "temporal": self.temporal, "message_gaps": self.message_gaps, "resource_facts": self.resource_facts, "texts": self.texts,
            "bot_population": self.bot_population,
            "known_words": self.segmenter, "tokens": self.tokens,
            "word_freq": self.words,
            "chains": self.chains, "repeats": self.repeats, "repeat_facts": self.repeat_facts,
            "memes": self.memes, "short_memes": self.short_memes,
            "numerics": self.numerics, "word_pairs": self.word_pairs,
            "extras": lambda p, v: ExtraBoards(resource_stats={kind: {
                "label": RESOURCE_LABELS.get(kind, kind), "count": count,
                "mb": round(p["resource_facts"].kind_bytes[kind] / 1048576, 1)}
                for kind, count in p["resource_facts"].kind_counts.items()}),
            "export": lambda p, v: self.export,
            "filter_stats": lambda p, v: p["messages"].stats,
            "scoped": lambda p, v: self.scoped,
        }, resources=resources)

    def messages(self, parents, values):
        if self._messages is not None:
            return self._messages
        selected = dict(self.input_settings["filters"])
        for key in ("exclude_uins", "only_uins"):
            selected[key] = frozenset(selected[key])
        rules = FilterRules(**selected)
        kept, stats = apply_filters(self.scoped, self.identity, rules)
        self._messages = Messages(list(kept), stats, tuple(stats.bots))
        return self._messages

    def temporal(self, parents, values):
        return TemporalDataset.build(parents["messages"].kept, self.identity.key_of)

    def message_gaps(self, parents, values):
        return GapDataset.build(parents["messages"].kept, self.identity.key_of)

    def resource_facts(self, parents, values):
        return ResourceDataset.build(parents["messages"].kept, self.identity.key_of)

    def texts(self, parents, values):
        return [m.text for m in parents["messages"].kept if m.text]

    def bot_population(self, parents, values):
        # Compare the same date/member/type scope on both sides. Temporarily
        # keeping bots changes only this explicit diagnostic population.
        selected = dict(self.input_settings["filters"], drop_bots=False)
        for key in ("exclude_uins", "only_uins"):
            selected[key] = frozenset(selected[key])
        messages, _stats = apply_filters(self.scoped, self.identity, FilterRules(**selected))
        counts = Counter(self.identity.key_of(message.sender) for message in messages)
        bots = {candidate.key for candidate in parents["messages"].bots}
        return {"counts": dict(counts), "botKeys": sorted(bots & counts.keys())}

    def segmenter(self, parents, values):
        options = options_for("segment", SegmentOptions, values)
        return Segmenter(options, set(load_stopwords()) if options.use_stopwords else set(),
                         excluded_words=self.input_settings.get("excludedWords", ()))

    def tokens(self, parents, values):
        segmenter = parents["known_words"]
        messages = [m for m in parents["messages"].kept if m.text]
        texts = [m.text for m in messages]
        return Tokens(texts, [segmenter.cut_filtered(t) for t in texts],
                      [self.identity.key_of(m.sender) for m in messages],
                      [bool(m.has_link) for m in messages], segmenter, parents["messages"].kept)

    def words(self, parents, values):
        data = parents["tokens"]
        options = options_for("words", WordMiningOptions, values)
        raw = WordMiner(options, data.segmenter).discover(data.texts, data.tokens,
                  freq_dict=data.segmenter.known_words, senders_per_text=data.keys)
        dedup = None
        if values.get("analyze.collapse_repeats", False):
            messages, _, _ = collapse_repeats(data.messages, key_of=self.identity.key_of,
                                            options=options_for("collapse", CollapseOptions, values))
            texts = [m.text for m in messages if m.text]
            keys = [self.identity.key_of(m.sender) for m in messages if m.text]
            tokens = [data.segmenter.cut_filtered(t) for t in texts]
            dedup = WordMiner(options, data.segmenter).discover(texts, tokens,
                    freq_dict=data.segmenter.known_words, senders_per_text=keys)
        # The miner can rediscover phrases directly from raw text. Explicit
        # report corrections therefore also apply to its final vocabulary.
        for result in (raw, dedup):
            if result is not None:
                for word in self.input_settings.get("excludedWords", ()):
                    result.word_freq.pop(word, None)
                    result.word_contributors.pop(word, None)
                    result.word_samples.pop(word, None)
                    result.discovered.discard(word)
                    result.merged.pop(word, None)
        return Mining(raw, dedup)

    def chains(self, parents, values):
        return detect_chains(parents["messages"].kept, options=options_for("chains", ChainOptions, values),
                             key_of=self.identity.key_of, name_of=self.identity.name_of, retain_all=True).chains

    def repeats(self, parents, values):
        return detect_repeats(parents["messages"].kept, options=options_for("repeat", RepeatOptions, values),
                              key_of=self.identity.key_of, name_of=self.identity.name_of, retain_all=True)

    def repeat_facts(self, parents, values):
        return RepeatDataset.build(parents["repeats"])

    def memes(self, parents, values):
        segmenter = parents["known_words"]
        stage = build_stage1(parents["messages"].kept, key_of=self.identity.key_of, cut=segmenter.cut)
        return mine_memes_cached(stage, cut=segmenter.cut, options=options_for("memes", MemeOptions, values), retain_all=True)

    def short_memes(self, parents, values):
        data = parents["tokens"]
        return mine_short_memes(data.texts, data.tokens, data.keys, data.links,
                  word_freq=parents["word_freq"].raw.word_freq, known_words=data.segmenter.known_words,
                  options=replace(options_for("shortmeme", ShortMemeOptions, values), top_n=0))

    def numerics(self, parents, values):
        messages = [m for m in parents["messages"].kept if m.text]
        return mine_numeric_strings([m.text for m in messages], [self.identity.key_of(m.sender) for m in messages],
                                    options=replace(options_for("numeric", NumericOptions, values), top_n=0))

    def word_pairs(self, parents, values):
        segmenter = parents["known_words"]
        result = mine_word_pairs(parents["texts"], segmenter.cut,
                  known_words=segmenter.known_words, options=options_for("wordpair", WordPairOptions, values), retain_all=True)
        return [row.as_dict() for row in result.suggested]

    def member_scope(self):
        """One report-wide participant universe, including visible event endpoints."""
        if self._member_scope is not None:
            return self._member_scope
        bundle = self.messages({}, {})
        excluded = {key for uin in self.input_settings["filters"]["exclude_uins"]
                    if (key := (uin if uin in self.identity.senders else self.identity.key_of_uin(uin)))}
        if self.input_settings["filters"]["drop_bots"]:
            excluded.update(bot.key for bot in bundle.bots)
        only = self.input_settings["filters"]["only_uins"]
        if only:
            included = {uin if uin in self.identity.senders else self.identity.key_of_uin(uin) for uin in only}
            excluded.update(set(self.identity.senders) - included)
        # Event analyses need system/recalled messages before message-type
        # preprocessing, but still share the report's date and member universe.
        def visible_event(message):
            if message.interact is not None:
                participants = {self.identity.uid_to_key.get(uid) for uid in
                                (message.interact.from_uid, message.interact.to_uid)}
                return not participants.intersection(excluded)
            return self.identity.key_of(message.sender) not in excluded
        events = [message for message in self.scoped if visible_event(message)]
        participants = set()
        for message in events:
            if message.interact is not None:
                participants.update(self.identity.uid_to_key.get(uid) for uid in
                                    (message.interact.from_uid, message.interact.to_uid))
            else:
                participants.add(self.identity.key_of(message.sender))
            participants.update(self.identity.key_of_mention(mention) for mention in message.mentions if mention.at_type != 1)
            if message.reply_to and message.reply_to.sender_uin:
                participants.add(self.identity.key_of_uin(message.reply_to.sender_uin))
        participants.intersection_update(self.identity.senders)
        participants.difference_update(excluded)
        scoped_identity = replace(self.identity,
            senders={pid: sender for pid, sender in self.identity.senders.items() if pid in participants},
            uid_to_key={uid: pid for uid, pid in self.identity.uid_to_key.items() if pid in participants},
            uin_to_key={uin: pid for uin, pid in self.identity.uin_to_key.items() if pid in participants},
            uid_to_uin={uid: uin for uid, uin in self.identity.uid_to_uin.items() if self.identity.uin_to_key.get(uin) in participants},
            name_to_uin={name: uin for name, uin in self.identity.name_to_uin.items() if self.identity.uin_to_key.get(uin) in participants})
        self._member_scope = scoped_identity, events, set(self.identity.senders)-participants
        return self._member_scope


    def context(self, context):
        sources = context.sources
        bundle = sources["messages"]
        tokens = sources.get("tokens")
        mining = sources.get("word_freq")
        optional = {key: sources.get(key) for key in ("chains", "repeats", "repeat_facts", "resource_facts", "extras", "memes", "short_memes", "numerics", "word_pairs")}
        optional["temporal"] = sources.get("temporal")
        optional["message_gaps"] = sources.get("message_gaps")
        if self._activity is None:
            stamps = [m.timestamp_ms for m in self.export.messages]
            identity, events, excluded = self.member_scope()
            self._activity = InsightContext(bundle.kept, identity, raw_identity=self.identity,
                all_messages=self.export.messages, events=events, scoped=self.scoped, export=self.export,
                filter_stats=bundle.stats, bot_keys=[bot.key for bot in bundle.bots], bot_senders=bundle.bots,
                hidden_keys=tuple(excluded),
                start_ms=self.input_settings["startMs"] or min(stamps, default=0),
                end_ms=self.input_settings["endMs"] or max(stamps, default=0))
        # Message/member scope is report-wide. Share its indices, but isolate
        # recipe options, mutable buckets, floors and scratch computations.
        ctx = copy(self._activity)
        ctx._params = dict(context.params)
        ctx._floors, ctx._cache = {}, {}
        ctx.per = {key: replace(bucket) for key, bucket in self._activity.per.items()}
        for key, bucket in ctx.per.items():
            vector = ctx.hour_by_key[key]
            bucket.nights = sum(count for hour, count in enumerate(vector) if ctx.in_night(hour))
            bucket.mornings = sum(count for hour, count in enumerate(vector) if hour < 9 and not ctx.in_night(hour))
        ctx.texts = tokens.texts if tokens else sources.get("texts")
        ctx.tokens = tokens.tokens if tokens else None
        ctx.word_freq = mining.raw.word_freq if mining else None
        ctx.known_words = tokens.segmenter.known_words if tokens else sources["known_words"].known_words if "known_words" in sources else None
        ctx.bot_population = sources.get("bot_population")
        ctx.metrics = self.metrics
        for name, value in optional.items():
            setattr(ctx, name, value)
        return ctx

