"""Build source instances from a parsed export, using each insight's own options."""
from __future__ import annotations

from dataclasses import dataclass, fields

from ..declare.params import PARAMS
from ..declare.input_settings import input_settings as normalize_input_settings
from ..ingest.filters import apply_filters, detect_bots, FilterRules
from .context import InsightContext
from .engine import SourceGraph
from .toolkit.chains import ChainOptions, CollapseOptions, collapse_repeats, detect_chains
from .toolkit.emoji import EmojiOptions, mine_emoji
from .toolkit.extra import ExtraBoards, compute_resource_stats
from .toolkit.memes import MemeOptions, build_stage1, mine_memes_cached
from .toolkit.repeat import RepeatOptions, detect_repeats
from .toolkit.segment import SegmentOptions, Segmenter, load_stopwords
from .toolkit.shortmeme import ShortMemeOptions, NumericOptions, mine_short_memes, mine_numeric_strings
from .toolkit.wordpair import WordPairOptions, mine_word_pairs
from .toolkit.words import WordMiner, WordMiningOptions, finalize_word_frequency


def options_for(group, cls, values):
    options = {}
    for field in fields(cls):
        key = group + "." + field.name
        spec = PARAMS.get(key)
        if spec is None:
            continue
        canonical = spec.derived_from if spec.derived else key
        if canonical in PARAMS:
            options[field.name] = values.get(canonical, PARAMS[canonical].default)
    if group in ("chains", "repeat"):
        options["top_n"] = 10 ** 9  # Persist event facts before any view truncation.
    return cls(**options)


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
        self.graph = SourceGraph({
            "messages": self.messages, "texts": self.texts,
            "known_words": self.segmenter, "tokens": self.tokens,
            "word_freq": self.words, "emoji": self.emoji,
            "chains": self.chains, "repeats": self.repeats,
            "memes": self.memes, "short_memes": self.short_memes,
            "numerics": self.numerics, "word_pairs": self.word_pairs,
            "extras": lambda p, v: ExtraBoards(resource_stats=compute_resource_stats(p["messages"].kept)),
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
        bots = detect_bots(self.export.messages, self.identity, rules) if rules.drop_bots else ()
        kept, stats = apply_filters(self.scoped, self.identity, rules)
        self._messages = Messages(list(kept), stats, tuple(bots))
        return self._messages

    def texts(self, parents, values):
        return [m.text for m in parents["messages"].kept if m.text]

    def segmenter(self, parents, values):
        options = options_for("segment", SegmentOptions, values)
        return Segmenter(options, set(load_stopwords()) if options.use_stopwords else set())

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
        return Mining(raw, dedup)

    def emoji(self, parents, values):
        return mine_emoji(parents["messages"].kept, self.identity,
                         options=options_for("emoji", EmojiOptions, values),
                         start_ms=min((m.timestamp_ms for m in self.export.messages), default=0),
                         end_ms=max((m.timestamp_ms for m in self.export.messages), default=0))

    def chains(self, parents, values):
        return detect_chains(parents["messages"].kept, options=options_for("chains", ChainOptions, values),
                             key_of=self.identity.key_of, name_of=self.identity.name_of).chains

    def repeats(self, parents, values):
        return detect_repeats(parents["messages"].kept, options=options_for("repeat", RepeatOptions, values),
                              key_of=self.identity.key_of, name_of=self.identity.name_of)

    def memes(self, parents, values):
        segmenter = parents["known_words"]
        stage = build_stage1(parents["messages"].kept, key_of=self.identity.key_of, cut=segmenter.cut)
        return mine_memes_cached(stage, cut=segmenter.cut, options=options_for("memes", MemeOptions, values))

    def short_memes(self, parents, values):
        data = parents["tokens"]
        return mine_short_memes(data.texts, data.tokens, data.keys, data.links,
                  word_freq=parents["word_freq"].raw.word_freq, known_words=data.segmenter.known_words,
                  options=options_for("shortmeme", ShortMemeOptions, values))

    def numerics(self, parents, values):
        messages = [m for m in parents["messages"].kept if m.text]
        return mine_numeric_strings([m.text for m in messages], [self.identity.key_of(m.sender) for m in messages],
                                    options=options_for("numeric", NumericOptions, values))

    def word_pairs(self, parents, values):
        segmenter = parents["known_words"]
        result = mine_word_pairs(parents["texts"], segmenter.cut,
                  known_words=segmenter.known_words, options=options_for("wordpair", WordPairOptions, values))
        return [row.as_dict() for row in result.suggested]

    def context(self, context):
        sources = context.sources
        bundle = sources["messages"]
        tokens = sources.get("tokens")
        mining = sources.get("word_freq")
        optional = {key: sources.get(key) for key in ("emoji", "chains", "repeats", "extras", "memes", "short_memes", "numerics", "word_pairs")}
        stamps = [m.timestamp_ms for m in self.export.messages]
        return InsightContext(bundle.kept, self.identity,
            texts=tokens.texts if tokens else sources.get("texts"), tokens=tokens.tokens if tokens else None,
            word_freq=mining.raw.word_freq if mining else None,
            known_words=tokens.segmenter.known_words if tokens else sources["known_words"].known_words if "known_words" in sources else None,
            all_messages=self.export.messages, export=self.export, filter_stats=bundle.stats,
            bot_keys=[bot.key for bot in bundle.bots], bot_senders=bundle.bots,
            start_ms=min(stamps, default=0), end_ms=max(stamps, default=0),
            params=context.params, **optional)

    def word_cloud(self, context, out):
        data = context.source("word_freq")
        keep = context.param("topWords.keep")
        options = options_for("words", WordMiningOptions, context.params)
        # Asking for one more entry records whether the persisted list has a tail.
        from dataclasses import replace
        options = replace(options, top_n=keep + 1)
        for output_id, mining in (("main", data.raw), ("dedup", data.dedup)):
            if mining is None:
                continue
            entries = finalize_word_frequency(mining, options, identity=self.identity)
            out.facts(output_id, truncated=len(entries) > keep, totalOccurrences=sum(mining.word_freq.values()))
            for entry in entries[:keep]:
                extra = {"sample": entry.sample}
                if entry.top_sender:
                    extra["topSenderPid"] = entry.top_sender
                out.group(output_id, entry.word, v=entry.freq, x=extra)
