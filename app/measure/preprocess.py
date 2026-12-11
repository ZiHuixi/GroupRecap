"""Build source instances from a parsed export, using each insight's own options."""

from __future__ import annotations

from dataclasses import dataclass, replace
from collections import Counter, OrderedDict
from copy import copy
import re
from typing import Sequence

from .options import options_for
from ..declare.analysis import fingerprint
from ..declare.input_settings import input_settings as normalize_input_settings
from ..ingest.filters import apply_filters, FilterRules
from ..ingest.identity import UNKNOWN_KEY
from .context import InsightContext
from .datasets.temporal import TemporalDataset
from .datasets.resources import ResourceDataset
from .datasets.repeats import RepeatDataset
from .datasets.gaps import GapDataset
from .datasets.emotes import EmoteDataset
from .datasets.messages import MessageDataset
from .datasets.language import LanguageDataset
from .datasets.relations import RelationDataset
from .engine import SourceGraph
from .metrics import MetricStore
from ..infra.performance import timed
from .toolkit.chains import CollapseOptions, collapse_repeats
from .toolkit.memes import MemeOptions, build_stage1, mine_memes_cached
from .toolkit.meme_storage import phrase_working_set
from .artifacts import CURRENT_BUILD
from .toolkit.repeat import RepeatOptions, detect_repeats
from .toolkit.segment import SegmentOptions, Segmenter, load_stopwords
from .toolkit.text_clean import build_text_cleaner, is_chain
from .toolkit.shortmeme import (
    ShortMemeOptions,
    NumericOptions,
    mine_short_memes,
    mine_numeric_strings,
)
from .toolkit.wordpair import WordPairOptions, mine_word_pairs
from .toolkit.words import WordMiner, WordMiningOptions, final_word_assigner
from .toolkit.word_keys import word_key


@dataclass
class Messages:
    kept: list
    stats: object
    bots: tuple


@dataclass(frozen=True)
class CleanCorpus:
    texts: tuple[str, ...]
    keys: tuple[str, ...]
    links: tuple[bool, ...]
    messages: tuple
    stamps: Sequence[int]
    positions: Sequence[int]


@dataclass(frozen=True)
class Tokens:
    texts: Sequence[str]
    tokens: Sequence[Sequence[str]]
    keys: Sequence[str]
    links: Sequence[bool]
    segmenter: Segmenter
    messages: Sequence
    raw_tokens: Sequence[Sequence[str]] = ()
    stamps: Sequence[int] = ()
    positions: Sequence[int] = ()


@dataclass
class Mining:
    raw: object
    dedup: object | None


class Preprocessing:
    @timed('pipeline', 'preprocessing.init')
    def __init__(self, export, identity, *, resources=None, input_settings=None, prepared=None):
        from .. import providers

        self.export, self.identity = export, identity
        self.provider = providers.for_export(export)
        self._inline_syntax = bool(self.provider.identity.inline_text_syntax)
        member_names = []
        if self._inline_syntax and identity is not None:
            for sender in getattr(identity, "senders", {}).values():
                if getattr(sender, "display_name", ""):
                    member_names.append(sender.display_name)
                member_names.extend(getattr(sender, "aliases", ()))
        self._text_cleaner = build_text_cleaner(inline_syntax=self._inline_syntax, member_names=member_names)
        self.input_settings = normalize_input_settings(input_settings)
        from ..corpus.snapshot import MessageSequence
        from .artifacts import ArtifactStore
        self.artifacts = ArtifactStore(export.messages.path.parent / 'derived',should_stop=self.stopped) if isinstance(export.messages,MessageSequence) else None
        self.scoped = (prepared['scoped'] if prepared else
            export.messages.select_range(fingerprint(['scope-v1',export.messages.dataset.as_dict(),
                self.input_settings['startMs'],self.input_settings['endMs']]),
                start_ms=self.input_settings['startMs'], end_ms=self.input_settings['endMs'])
            if self.artifacts else [message for message in export.messages
                if (not self.input_settings['startMs'] or message.timestamp_ms >= self.input_settings['startMs'])
                and (not self.input_settings['endMs'] or message.timestamp_ms <= self.input_settings['endMs'])])
        from .context import local_day

        if isinstance(export.messages,MessageSequence):
            self.coverage_days = (local_day(export.messages[0].timestamp_ms),local_day(export.messages[-1].timestamp_ms)) if export.messages else (0,0)
        else:
            self.coverage_days = (min((local_day(m.timestamp_ms) for m in export.messages),default=0),
                max((local_day(m.timestamp_ms) for m in export.messages),default=0))
        merges = self.input_settings.get("mergedWords", {})
        self._lexical_merges = {word_key(alias): target for alias, target in merges.items()}
        self._joined_words = self.input_settings.get("joinedWords", ())
        self._split_words = self.input_settings.get("splitWords", {})
        self._forced_split_words = frozenset(self._split_words)
        patterns = []
        for alias in sorted(merges, key=lambda value: (-len(value), value)):
            left = r"(?<![A-Za-z0-9_])" if alias[0].isascii() and (alias[0].isalnum() or alias[0] == "_") else ""
            right = r"(?![A-Za-z0-9_])" if alias[-1].isascii() and (alias[-1].isalnum() or alias[-1] == "_") else ""
            patterns.append(left + re.escape(alias) + right)
        self._merge_pattern = re.compile("|".join(patterns), re.IGNORECASE | re.ASCII) if patterns else None
        self._messages = prepared['messages'] if prepared else None
        self._member_scope = prepared['member_scope'] if prepared else None
        self._activity = None
        self._activity_signature = prepared.get('activity_signature') if prepared else None
        self.metrics = MetricStore(self.artifacts)
        self.graph = SourceGraph(
            {
                "numeric_facts": self.numeric_facts,
                "short_meme_facts": self.short_meme_facts,
                "meme_facts": self.meme_facts,
                "culture_messages": self.culture_messages,
                "member_facts": self.member_facts,
                "report_facts": self.report_facts,
                "report_quality": self.report_quality,
                "event_facts": self.event_facts,
                "language_facts": self.language_facts,
                "relation_facts": self.relation_facts,
                "message_facts": self.message_facts,
                "emote_facts": self.emote_facts,
                "messages": self.messages,
                "clean_corpus": self.clean_corpus,
                "baseline_segmenter": self.baseline_segmenter,
                "baseline_tokens": self.baseline_tokens,
                "temporal": self.temporal,
                "message_gaps": self.message_gaps,
                "resource_facts": self.resource_facts,
                "share_facts": self.share_facts,
                "texts": self.texts,
                "bot_population": self.bot_population,
                "known_words": self.segmenter,
                "tokens": self.tokens,
                "word_freq": self.words,
                "repeats": self.repeats,
                "repeat_facts": self.repeat_facts,
                "memes": self.memes,
                "short_memes": self.short_memes,
                "numerics": self.numerics,
                "word_pairs": self.word_pairs,
            },
            resources=resources,
        )
        self.graph.artifacts = self.artifacts

    def stopped(self):
        graph = getattr(self,'graph',None)
        return bool(graph and graph.should_stop and graph.should_stop())

    def rows(self,label,values,*,force=False,plain=False):
        if self.artifacts:
            signature = self.graph.building_signature or fingerprint(['local-rows',self.export.meta.raw['dataset'],self.input_settings,label])
            return self.artifacts.rows(signature,label,values,force=force,plain=plain)
        return tuple(values)

    def selected(self,label,messages,predicate,*,fields=None):
        if self.artifacts:
            from ..corpus.projections import fact_rows
            signature = fingerprint(['selection-v1',self.export.meta.raw['dataset'],self.input_settings,label])
            return messages.select(signature,lambda:(m for m in
                (fact_rows(messages, ('index', *fields)) if fields else messages) if predicate(m)))
        return [m for m in messages if predicate(m)]

    def clean_text(self, text):
        return self._text_cleaner(text)

    def lexical_text(self, text):
        """Report-specific corrections affect linguistic inputs, never source records."""
        cleaned = self.clean_text(text)
        if self._merge_pattern:
            cleaned = self._merge_pattern.sub(lambda match: self._lexical_merges[word_key(match.group())], cleaned)
        return cleaned

    def lexical_source_offsets(self, raw):
        """Map lexical characters to the source, including manually merged spellings."""
        cleaned = self.clean_text(raw)
        offsets = [(index, index + 1) for index in range(len(raw))]
        spans = self._text_cleaner.spans(raw)
        if spans:
            if len(spans) == 1 and spans[0] == (0, len(raw)) and cleaned == "":
                offsets = []
            else:
                for start, end in reversed(spans):
                    offsets[start:end] = [(start, end)]
        if self._merge_pattern:
            for match in reversed(list(self._merge_pattern.finditer(cleaned))):
                target = self._lexical_merges[word_key(match.group())]
                original = offsets[match.start():match.end()]
                offsets[match.start():match.end()] = [(original[0][0], original[-1][1])] * len(target)
        return offsets

    def culture_messages(self, parents, values):
        # Meme attribution shares lexical cleaning, never word-specific corrections.
        from ..corpus.projections import fact_rows
        messages = parents['messages'].kept
        source = fact_rows(messages, ('sender', 'timestamp_ms', 'char_count', 'text', 'image_count'))
        return self.rows('culture-message-rows', (
            (self.identity.key_of(message.sender), message.timestamp_ms, message.char_count,
             self.clean_text(message.text), message.image_count)
            for message in source), plain=True)

    def word_messages(self, dataset):
        return replace(dataset, rows=self.rows('word-message-rows',((pid, ts, length, self.lexical_text(text), images)
                                          for pid, ts, length, text, images in dataset.rows)))

    def mining_expression_exclusions(self):
        excluded = set(self.input_settings.get("excludedMemes", ()))
        if excluded and (self.input_settings.get('mergedMemes') or self.input_settings.get('splitMemes')):
            from .datasets.culture_review import expression_rule_names
            excluded -= expression_rule_names(self.input_settings)
        return excluded

    def filter_candidates(self, mining):
        excluded = (self.mining_expression_exclusions() if hasattr(mining, '_excluded_texts')
                    else set(self.input_settings.get("excludedMemes", ())))
        if hasattr(mining, '_excluded_texts'):
            mining._excluded_texts = tuple(sorted(excluded))
        if excluded:
            if hasattr(mining, "family_documents"):
                from .toolkit.meme_families import prune_families
                prune_families(mining, excluded)
            for field in ("candidates", "suppressed", "items"):
                if hasattr(mining, field):
                    setattr(mining, field, [
                        row for row in getattr(mining, field)
                        if row.text not in excluded and not any(
                            variant.get("text") in excluded
                            for variant in getattr(row, "variants", ()))])
            for candidate in (*getattr(mining, "candidates", ()), *getattr(mining, "suppressed", ())):
                candidate.contains = [row for row in candidate.contains if row["text"] not in excluded]
                if candidate.contained_in in excluded:
                    candidate.contained_in = None
            if "kept" in mining.stats:
                mining.stats["kept"] = len(getattr(mining, "candidates", getattr(mining, "items", ())))
            if "suppressed" in mining.stats:
                mining.stats["suppressed"] = len(getattr(mining, "suppressed", ()))
        return self.externalize_mining(mining)

    def externalize_mining(self,mining):
        if self.artifacts:
            from .datasets.frozen import freeze
            for field in ('word_freq','word_contributors','word_samples','word_forms','word_labels','replay_priorities','merged','discovery_evidence','applied_terms','candidate_usage','temporal_evidence','_candidate_evidence','_source_documents'):
                if hasattr(mining,field):
                    setattr(mining,field,freeze(getattr(mining,field)))
        return mining

    def protected_split_token_spans(self, texts, token_lists):
        """Protect only split parts in messages that contain their source word."""
        if not self._split_words:
            return None
        from .artifacts import aligned_columns
        return [self._protected_split_indices(text, tokens) for text, tokens in aligned_columns(texts, token_lists)]

    def _protected_split_indices(self, text, tokens):
        protected = set()
        text_key = word_key(text)
        for source, parts in self._split_words.items():
            if word_key(source) not in text_key:
                continue
            part_keys = tuple(map(word_key, parts))
            width = len(part_keys)
            for start in range(len(tokens) - width + 1):
                if tuple(map(word_key, tokens[start:start + width])) == part_keys:
                    protected.update(range(start, start + width))
        return protected

    @timed('pipeline', 'messages.select')
    def messages(self, parents, values):
        if self._messages is not None:
            return self._messages
        selected = dict(self.input_settings["filters"])
        for key in ("exclude_uins", "exclude_interaction_uins", "only_uins"):
            selected[key] = frozenset(selected[key])
        rules = FilterRules(**selected)
        if self.artifacts:
            import json
            from ..corpus import Corpus
            from ..corpus.snapshot import ScopedMessageSequence
            from ..ingest.filters import FilterStats,BotCandidate
            from .. import providers
            provider = providers.for_export(self.export)
            revision = provider.identity.filter_cache_tag
            signature = fingerprint([revision,self.export.meta.raw['dataset'],self.input_settings['startMs'],self.input_settings['endMs'],self.input_settings['filters']])
            with Corpus(self.scoped.path,readonly=True) as store:
                cached = store.db.execute('SELECT scope_id,metadata FROM message_scopes WHERE signature=?',(signature,)).fetchone()
            if cached and cached['metadata'] != '{}':
                data = json.loads(cached['metadata'])
                data['bots'] = [BotCandidate(**dict(row,reasons=tuple(row['reasons']))) for row in data['bots']]
                stats = FilterStats(**data)
                kept = ScopedMessageSequence(self.scoped.path,self.scoped.dataset,cached['scope_id'])
            elif rules == FilterRules() and not cached:
                kept,stats = self.scoped.select_default_filter(signature,self.identity)
            else:
                kept,stats = apply_filters(self.scoped,self.identity,rules,
                    collector=lambda rows,stats:self.scoped.select(signature,lambda:rows,metadata=stats.scope_metadata))
        else:
            kept,stats = apply_filters(self.scoped,self.identity,rules)
        self._messages = Messages(kept, stats, tuple(stats.bots))
        return self._messages

    def event_facts(self, parents, values):
        from .datasets.events import EventDataset

        identity, events, _ = self.member_scope()
        return EventDataset.build(parents["messages"].kept, events, identity)

    def report_facts(self, parents, values):
        from .datasets.report import ReportDataset

        return ReportDataset.build(
            self.export,
            self.identity,
            parents["messages"].kept,
            parents["messages"].stats,
        )

    def report_quality(self, parents, values):
        from .datasets.report import quality_observations

        return quality_observations(self.export.messages)

    def member_facts(self, parents, values):
        from .datasets.members import MemberDataset

        identity, _, _ = self.member_scope()
        return MemberDataset.build(parents["messages"].kept, identity, parents["relation_facts"])

    def meme_facts(self, parents, values):
        from .datasets.culture import CultureDataset

        from ..corpus.projections import fact_rows
        from .datasets.lexical_rows import LexicalRows
        corpus = parents['clean_corpus']
        texts = corpus.texts
        lexical = getattr(texts, 'rows', None)
        return CultureDataset.build(parents['memes'], parents['culture_messages'], 'meme',
                                    parents['short_meme_facts'],
                                    body_weights=lexical.body_weights if isinstance(lexical, LexicalRows) else None,
                                    review_settings=self.input_settings,
                                    original_texts=lambda: (row.text for row in fact_rows(corpus.messages, ('text',))))

    def short_meme_facts(self, parents, values):
        from .datasets.culture import CultureDataset

        return CultureDataset.build(parents["short_memes"], parents["culture_messages"], "short")

    def numeric_facts(self, parents, values):
        from .datasets.culture import CultureDataset

        return CultureDataset.build(parents["numerics"], parents["culture_messages"], "numeric")

    def language_facts(self, parents, values):
        from .artifacts import ColumnSequence, aligned_columns
        from .datasets.lexical_rows import LexicalRows, project_tokens

        base = parents["tokens"]
        mining = parents["word_freq"].raw
        excluded = frozenset(map(word_key, (*base.segmenter.excluded_words, *self._forced_split_words)))
        if mining.replay_priorities or excluded:
            assign = final_word_assigner(mining.replay_priorities, self._forced_split_words, self._joined_words)

            def final_tokens(text, words):
                protected = self._protected_split_indices(text, words) if self._split_words else ()
                _, final = assign(text, words, protected)
                return tuple(word for raw in final if (word := raw.strip()) and word_key(word) not in excluded)

            lexical = getattr(base.tokens, 'rows', None)
            if isinstance(lexical, LexicalRows) and CURRENT_BUILD.get():
                rows = project_tokens(lexical, lambda text, words, bounded: (final_tokens(text, words), bounded),
                                      transform=True)
                base = replace(base, texts=ColumnSequence(rows, 0), tokens=ColumnSequence(rows, 5))
            else:
                rows = (final_tokens(text, words) for text, words in aligned_columns(base.texts, base.tokens))
                base = replace(base, tokens=self.rows('final-word-tokens', rows, plain=True))
        return LanguageDataset.build(base.messages, self.identity, base, word_labels_override=mining.word_labels)

    def relation_facts(self, parents, values):
        identity, events, excluded = self.member_scope()
        return RelationDataset.build(parents["messages"].kept, identity, events)

    def message_facts(self, parents, values):
        return MessageDataset.build(parents["messages"].kept, self.identity.key_of,
            rows_factory=lambda rows:self.rows('message-fact-rows',rows,force=True,plain=True))

    def emote_facts(self, parents, values):
        return EmoteDataset.build(parents["messages"].kept, self.identity.key_of)

    def temporal(self, parents, values):
        return TemporalDataset.build(parents["messages"].kept, self.identity.key_of)

    def message_gaps(self, parents, values):
        return GapDataset.build(parents["messages"].kept, self.identity.key_of)

    def resource_facts(self, parents, values):
        return ResourceDataset.build(parents["messages"].kept, self.identity.key_of)

    def share_facts(self, parents, values):
        from .datasets.shares import ShareDataset
        return ShareDataset.build(parents["messages"].kept, self.identity.key_of)

    def texts(self, parents, values):
        corpus = parents["clean_corpus"]
        if not self._merge_pattern:
            return corpus.texts
        return self.rows('lexical-texts',(self._merge_pattern.sub(lambda match: self._lexical_merges[word_key(match.group())], text)
                for text in corpus.texts))

    def clean_corpus(self, parents, values):
        from .artifacts import ColumnSequence
        from ..corpus.projections import fact_rows
        messages = parents["messages"].kept
        from ..corpus.snapshot import MessageSequence
        if CURRENT_BUILD.get() and isinstance(messages, MessageSequence):
            from .datasets.lexical_rows import project_text
            rows = project_text(messages, self.identity.key_of, clean=self.clean_text)
        else:
            source = fact_rows(messages, ('text', 'sender', 'has_link', 'timestamp_ms'))
            rows = self.rows('clean-text-rows', (
                (self.clean_text(m.text), self.identity.key_of(m.sender), bool(m.has_link), m.timestamp_ms, index)
                for index, m in enumerate(source) if m.text), plain=True)
        return CleanCorpus(ColumnSequence(rows, 0), ColumnSequence(rows, 1),
                           ColumnSequence(rows, 2), messages, ColumnSequence(rows, 3), ColumnSequence(rows, 4))

    def baseline_segmenter(self, parents, values):
        options = options_for("segment", SegmentOptions, values)
        return Segmenter(options, set(load_stopwords()) if options.use_stopwords else set())

    def baseline_tokens(self, parents, values):
        corpus, segmenter = parents["clean_corpus"], parents["baseline_segmenter"]
        from .artifacts import ColumnSequence
        def tokenize(text):
            tokens = segmenter.cut(text)
            filtered = tuple(segmenter.filter_stopwords(tokens))
            bounded, cursor = [], 0
            for token in tokens:
                start = text.find(token, cursor)
                if start > cursor:
                    bounded.append('')
                bounded.append(token)
                cursor = start + len(token)
            return filtered, tuple(bounded)

        from .datasets.lexical_rows import LexicalRows, project_tokens
        if CURRENT_BUILD.get() and isinstance(getattr(corpus.texts, 'rows', None), LexicalRows):
            rows = project_tokens(corpus.texts.rows, tokenize)
            segmenter.clear_cache()
            return Tokens(ColumnSequence(rows, 0), ColumnSequence(rows, 5), ColumnSequence(rows, 1),
                ColumnSequence(rows, 2), segmenter, corpus.messages, ColumnSequence(rows, 6),
                ColumnSequence(rows, 3), ColumnSequence(rows, 4))

        def token_rows():
            cache, charged, limit = OrderedDict(), 0, 24 * 1024**2
            for text in corpus.texts:
                if len(text) > 128:
                    yield tokenize(text)
                    continue
                hit = cache.get(text)
                if hit is not None:
                    cache.move_to_end(text)
                    yield hit[0]
                    continue
                value = tokenize(text)
                size = 320 + 4 * len(text) + 8 * len(value[0]) + sum(88 + 4 * len(token) for token in value[1])
                if size <= limit:
                    while charged + size > limit:
                        _, (_, old_size) = cache.popitem(last=False)
                        charged -= old_size
                    cache[text] = value, size
                    charged += size
                yield value
        rows = self.rows('baseline-token-rows',token_rows(),plain=True)
        segmenter.clear_cache()
        return Tokens(corpus.texts,ColumnSequence(rows,0),corpus.keys,corpus.links,
            segmenter,corpus.messages,ColumnSequence(rows,1),corpus.stamps,corpus.positions)

    def bot_population(self, parents, values):
        # Compare the same date/member/type scope on both sides. Temporarily
        # keeping bots changes only this explicit diagnostic population.
        selected = dict(self.input_settings["filters"], drop_bots=False)
        for key in ("exclude_uins", "exclude_interaction_uins", "only_uins"):
            selected[key] = frozenset(selected[key])
        counts = Counter()
        def collect(rows, stats):
            counts.update(self.identity.key_of(message.sender) for message in rows)
        apply_filters(self.scoped, self.identity, FilterRules(**selected), collector=collect)
        bots = {candidate.key for candidate in parents["messages"].bots}
        return {"counts": dict(counts), "botKeys": sorted(bots & counts.keys())}

    def segmenter(self, parents, values):
        if not any(self.input_settings.get(key) for key in ("mergedWords", "joinedWords", "splitWords", "excludedWords")) and "baseline_segmenter" in parents:
            return parents["baseline_segmenter"]
        options = options_for("segment", SegmentOptions, values)
        options = replace(options, extra_words=tuple(dict.fromkeys((*options.extra_words, *self._lexical_merges.values()))))
        return Segmenter(
            options,
            set(load_stopwords()) if options.use_stopwords else set(),
            excluded_words=self.input_settings.get("excludedWords", ()),
            joined_words=self._joined_words,
            split_words=self._split_words,
            preferred_words=tuple(self._lexical_merges.values()),
        )

    def tokens(self, parents, values):
        segmenter = parents["known_words"]
        baseline = parents.get("baseline_tokens")
        if baseline is not None and not any(self.input_settings.get(key) for key in
                ("mergedWords", "joinedWords", "splitWords", "excludedWords")):
            return baseline
        # Direct callers can still supply a message bundle; the DAG uses the shared corpus.
        corpus = parents.get("clean_corpus")
        all_messages = corpus.messages if corpus else parents["messages"].kept
        messages = self.selected('token-textual',all_messages,lambda m:bool(m.text),fields=('text',))
        texts = parents.get("texts")
        if texts is None:
            texts = self.rows('token-texts',(self.lexical_text(m.text) for m in messages))
        return Tokens(
            texts,
            self.rows('filtered-tokens',(segmenter.cut_filtered(t) for t in texts)),
            corpus.keys if corpus else self.rows('token-keys',(self.identity.key_of(m.sender) for m in messages)),
            corpus.links if corpus else self.rows('token-links',(bool(m.has_link) for m in messages)),
            segmenter,
            corpus.messages if corpus else parents["messages"].kept,
        )

    def words(self, parents, values, *, allow_latin_fragments=False):
        data = parents["tokens"]
        options = options_for("words", WordMiningOptions, values)
        miner = WordMiner(options, data.segmenter, allow_latin_fragments=allow_latin_fragments)
        raw = miner.discover(
            data.texts,
            data.tokens,
            freq_dict=data.segmenter.known_words,
            senders_per_text=data.keys,
            blocked_words=self._forced_split_words,
            protected_words=self._joined_words,
            protected_token_spans=self.protected_split_token_spans(data.texts, data.tokens),
        )
        dedup = None
        if values.get("analyze.collapse_repeats", False):
            messages, _, _ = collapse_repeats(
                data.messages,
                key_of=self.identity.key_of,
                options=options_for("collapse", CollapseOptions, values),
                collector=(lambda kept: data.messages.select(fingerprint(["collapsed-v2", self.graph.building_signature]), lambda: kept)) if self.artifacts else None,
            )
            from .artifacts import ColumnSequence
            def collapsed_rows():
                for message in messages:
                    if message.text:
                        text = self.lexical_text(message.text)
                        yield text, self.identity.key_of(message.sender), tuple(data.segmenter.cut_filtered(text))
            rows = self.rows('collapsed-word-rows', collapsed_rows())
            texts, keys, tokens = (ColumnSequence(rows, column) for column in range(3))
            dedup = miner.discover(
                texts, tokens, freq_dict=data.segmenter.known_words, senders_per_text=keys,
                blocked_words=self._forced_split_words, protected_words=self._joined_words,
                protected_token_spans=self.protected_split_token_spans(texts, tokens),
            )
        # The miner can rediscover phrases directly from raw text. Explicit
        # report corrections therefore also apply to its final vocabulary.
        for result in (raw, dedup):
            if result is not None:
                for word in (*self.input_settings.get("excludedWords", ()), *self._forced_split_words):
                    key = word_key(word)
                    for field in ('word_freq', 'word_contributors', 'word_samples', 'word_forms', 'word_labels'):
                        getattr(result, field).pop(key, None)
                    for field in ('merged', 'discovery_evidence', 'applied_terms'):
                        table = getattr(result, field)
                        for variant in tuple(table):
                            if word_key(variant) == key:
                                table.pop(variant, None)
                    for field in ('discovered', 'unapplied_discovered'):
                        table = getattr(result, field)
                        table.difference_update(variant for variant in tuple(table) if word_key(variant) == key)
        if dedup is not None:
            # A deduplicated count uses the same group-wide display spelling;
            # repetition collapse must not rename the same lexical key.
            dedup.word_labels = {key: raw.word_labels.get(key, label)
                                 for key, label in dedup.word_labels.items()}
        return Mining(self.externalize_mining(raw), self.externalize_mining(dedup) if dedup is not None else None)


    def repeats(self, parents, values):
        return detect_repeats(
            parents["messages"].kept,
            options=options_for("repeat", RepeatOptions, values),
            key_of=self.identity.key_of,
            name_of=self.identity.name_of,
            retain_all=True,
            excluded=is_chain if self._inline_syntax else None,
        )

    def repeat_facts(self, parents, values):
        return RepeatDataset.build(parents["repeats"])

    @phrase_working_set
    def memes(self, parents, values):
        segmenter = parents["baseline_segmenter"]
        messages = parents["messages"].kept
        options = options_for("memes", MemeOptions, values)
        from ..corpus.projections import fact_rows
        from ..corpus.snapshot import MessageSequence
        from .toolkit.long_stage import stage_frozen_messages
        from .toolkit.meme_storage import PHRASE_WORKSPACE
        if PHRASE_WORKSPACE.get() is not None and isinstance(messages, MessageSequence):
            stage = stage_frozen_messages(messages, key_of=self.identity.key_of,
                                          cut=segmenter.cut, options=options, clean_input=self.clean_text)
        else:
            fields = ('sender', 'text', 'timestamp_ms')
            if options.pure_text_only:
                fields += ('image_count', 'sticker_count', 'forward_count', 'card_title',
                           'has_video', 'has_audio', 'has_file', 'has_wallet')
            from .toolkit.long_stage import stage_documents
            stage = build_stage1(
                fact_rows(messages, fields), key_of=self.identity.key_of, cut=segmenter.cut,
                options=options, pair_factory=stage_documents if PHRASE_WORKSPACE.get() is not None else None,
                clean_input=self.clean_text, narrow=True,
            )
        return self.filter_candidates(mine_memes_cached(
            stage,
            cut=segmenter.cut,
            options=options,
            retain_all=True,
        ))

    def short_memes(self, parents, values):
        if self.stopped():
            raise InterruptedError()
        data = parents["baseline_tokens"]
        keys,links,texts = data.keys,data.links,data.texts
        result = mine_short_memes(
            texts,
            data.raw_tokens,
            keys,
            links,
            timestamps_per_text=data.stamps,
            source_indices=data.positions,
            word_freq=None,
            known_words=data.segmenter.known_words,
            options=replace(options_for("shortmeme", ShortMemeOptions, values), top_n=0),
        )
        return self.filter_candidates(result)

    def numerics(self, parents, values):
        corpus = parents["clean_corpus"]
        return self.filter_candidates(mine_numeric_strings(
            corpus.texts,
            corpus.keys,
            options=replace(options_for("numeric", NumericOptions, values), top_n=0),
        ))

    def word_pairs(self, parents, values):
        segmenter = parents["known_words"]
        result = mine_word_pairs(
            parents["texts"],
            segmenter.cut,
            known_words=segmenter.known_words,
            options=options_for("wordpair", WordPairOptions, values),
            retain_all=True,
        )
        suppressed = set(self.input_settings.get("excludedWords", ())) | self._forced_split_words
        return [row.as_dict() for row in result.suggested if row.ab not in suppressed]

    @timed('pipeline', 'members.scope')
    def member_scope(self):
        """One report-wide participant universe, including visible event endpoints."""
        if self._member_scope is not None:
            return self._member_scope
        bundle = self.messages({}, {})
        excluded = {
            key
            for uin in (*self.input_settings["filters"]["exclude_uins"],
                        *self.input_settings["filters"]["exclude_interaction_uins"])
            if (key := (uin if uin in self.identity.senders else self.identity.key_of_uin(uin)))
        }
        if self.input_settings["filters"]["drop_bots"]:
            excluded.update(bot.key for bot in bundle.bots)
        only = self.input_settings["filters"]["only_uins"]
        if only:
            included = {
                uin if uin in self.identity.senders else self.identity.key_of_uin(uin)
                for uin in only
            }
            excluded.update(set(self.identity.senders) - included)

        # Event analyses need system/recalled messages before message-type
        # preprocessing, but still share the report's date and member universe.
        def visible_event(message):
            if message.joined_members:
                return any(self.identity.key_of(target) not in excluded for target in message.joined_members)
            if message.interact is not None:
                participants = {
                    self.identity.uid_to_key.get(uid)
                    for uid in (message.interact.from_uid, message.interact.to_uid)
                }
                return not participants.intersection(excluded)
            return self.identity.key_of(message.sender) not in excluded

        fields = ('sender', 'joined_members', 'interact', 'mentions', 'reply_to')
        events = self.selected('events',self.scoped,visible_event,fields=fields) if excluded else self.scoped
        participants = set()
        from ..corpus.projections import fact_rows
        if hasattr(events, 'participant_keys'):
            participants = events.participant_keys(self.identity)
        for message in (() if hasattr(events, 'participant_keys') else fact_rows(events, fields)):
            participants.update(self.identity.participant_key(target) for target in message.joined_members)
            if message.interact is not None:
                participants.update(
                    self.identity.uid_to_key.get(uid)
                    for uid in (message.interact.from_uid, message.interact.to_uid)
                )
            else:
                participants.add(self.identity.participant_key(message.sender))
            participants.update(
                self.identity.key_of_mention(mention)
                for mention in message.mentions
                if mention.at_type != 1
            )
            if message.reply_to:
                reply_key = self.identity.key_of_reply(message.reply_to)
                if reply_key:
                    participants.add(reply_key)
        participants.intersection_update(self.identity.senders)
        participants.discard(UNKNOWN_KEY)
        participants.difference_update(excluded)
        scoped_identity = replace(
            self.identity,
            senders={
                pid: sender for pid, sender in self.identity.senders.items() if pid in participants
            },
            uid_to_key={
                uid: pid for uid, pid in self.identity.uid_to_key.items() if pid in participants
            },
            uin_to_key={
                uin: pid for uin, pid in self.identity.uin_to_key.items() if pid in participants
            },
            uid_to_uin={
                uid: uin
                for uid, uin in self.identity.uid_to_uin.items()
                if self.identity.uin_to_key.get(uin) in participants
            },
            name_to_uin={
                name: uin
                for name, uin in self.identity.name_to_uin.items()
                if self.identity.uin_to_key.get(uin) in participants
            },
        )
        self._member_scope = scoped_identity, events, set(self.identity.senders) - participants
        return self._member_scope

    @timed('pipeline', 'activity.summary')
    def activity(self, bundle):
        if self._activity is not None:
            return self._activity
        if self._activity_signature:
            stored = self.artifacts.load(self._activity_signature)
            if stored is not None:
                self._activity = stored[0]
                return self._activity
        from ..corpus.snapshot import MessageSequence
        messages = self.export.messages
        if isinstance(messages, MessageSequence):
            stamps = [messages[0].timestamp_ms, messages[-1].timestamp_ms] if messages else []
        else:
            stamps = [m.timestamp_ms for m in messages]
        identity, _, _ = self.member_scope()
        self._activity = InsightContext(
            bundle.kept, identity,
            start_ms=self.input_settings['startMs'] or min(stamps, default=0),
            end_ms=self.input_settings['endMs'] or max(stamps, default=0),
        )
        return self._activity

    def context(self, context):
        sources = context.sources
        bundle = sources["messages"]
        tokens = sources.get("tokens")
        mining = sources.get("word_freq")
        optional = {
            key: sources.get(key)
            for key in (
                "repeats",
                "repeat_facts",
                "resource_facts",
                "share_facts",
                "memes",
                "short_memes",
                "numerics",
                "word_pairs",
            )
        }
        optional["event_facts"] = sources.get("event_facts")
        optional["report_facts"] = sources.get("report_facts")
        optional["report_quality"] = sources.get("report_quality")
        optional["member_facts"] = sources.get("member_facts")
        optional["meme_facts"] = sources.get("meme_facts")
        optional["short_meme_facts"] = sources.get("short_meme_facts")
        optional["numeric_facts"] = sources.get("numeric_facts")
        optional["language_facts"] = sources.get("language_facts")
        optional["word_mining"] = mining
        optional["relation_facts"] = sources.get("relation_facts")
        optional["message_facts"] = sources.get("message_facts")
        optional["emote_facts"] = sources.get("emote_facts")
        optional["temporal"] = sources.get("temporal")
        optional["message_gaps"] = sources.get("message_gaps")
        # The report scope is immutable; each recipe owns only its parameters
        # and sample floors. Shared datasets remain in SourceGraph/MetricStore.
        ctx = copy(self._activity if self._activity is not None else self.activity(bundle))
        ctx._params = dict(context.params)
        ctx._floors = {}
        ctx.word_freq = mining.raw.word_freq if mining else None
        ctx.known_words = (
            tokens.segmenter.known_words
            if tokens
            else sources["known_words"].known_words
            if "known_words" in sources
            else None
        )
        ctx.bot_population = sources.get("bot_population")
        ctx.coverage_days = self.coverage_days
        ctx.metrics = self.metrics
        from .. import providers
        ctx.provider = providers.for_export(self.export)
        ctx.capabilities = ctx.provider.capabilities_for(self.export)
        ctx.source_signatures = dict(getattr(context,'signatures',None) or {})
        for name, value in optional.items():
            setattr(ctx, name, value)
        if context.item_id == "word.cloud" and ctx.message_facts:
            ctx.message_facts = self.word_messages(ctx.message_facts)
            ctx.source_signatures['message_facts'] = fingerprint([ctx.source_signatures.get('message_facts'),
                'lexical-message-rows',self.input_settings.get('mergedWords',{})])
        return ctx
