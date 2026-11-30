"""Text and token facts aligned with their actual sender and calendar day."""

from collections import Counter, defaultdict, OrderedDict
from collections.abc import Sequence
from ..artifacts import CURRENT_BUILD
from ...infra.performance import span
from dataclasses import dataclass
from functools import lru_cache
from types import MappingProxyType

from ..context import cjk_count, is_punct_only, abbrevs, emoji_position, date_label, local_day
from ..toolkit.topic_labels import POSITIVE_WORDS, NEGATIVE_WORDS
from .frozen import freeze, freeze_pairs
from ..toolkit.text_clean import strip_urls
from ..toolkit.word_keys import word_key, word_labels

PUNCT_FEATURES = (
    "，",
    "。",
    "！",
    "？",
    "、",
    "；",
    "：",
    "…",
    "～",
    "—",
    "“",
    "”",
    "（",
    "）",
    "【",
    "】",
    "·",
)
_PUNCT_FEATURE_SET = frozenset(PUNCT_FEATURES)


class _FeatureCache:
    """Build-local LRU with conservative retained-byte and entry limits.

    A large or evicted input is still computed in full. Cached values are
    immutable observations; aggregation and insertion order always follow the
    original message and token streams.
    """
    def __init__(self, build, budget, charge, *, entries=32768):
        self.build,self.budget,self.charge = build,budget,charge
        self.limit,self.bytes,self.values = entries,0,OrderedDict()
        self.hits = self.misses = 0

    def get(self, key):
        found = self.values.get(key)
        if found is not None:
            self.hits += 1
            self.values.move_to_end(key)
            return found[0]
        self.misses += 1
        value = self.build(key)
        size = self.charge(key,value)
        if size <= self.budget:
            while self.values and (self.bytes+size>self.budget or len(self.values)>=self.limit):
                _,(_,removed) = self.values.popitem(last=False)
                self.bytes -= removed
            self.values[key] = value,size
            self.bytes += size
        return value


def _token_features(word):
    return (word_key(word),len(word)>=2,bool(word) and not is_punct_only(word),
            word in POSITIVE_WORDS,word in NEGATIVE_WORDS)


def _body_features(text):
    marks = Counter(char for char in text if char in _PUNCT_FEATURE_SET)
    return cjk_count(text),is_punct_only(text),emoji_position(text),len(text),MappingProxyType(marks)


class LanguageRows(Sequence):
    """Source-ordered language evidence backed by the shared lexical projection."""

    def __init__(self, lexical):
        self.lexical = lexical

    def __len__(self):
        return len(self.lexical)

    def __iter__(self):
        for person, timestamp, text, tokens in self.lexical.project((1, 3, 0, 5)):
            yield person, local_day(timestamp), text, tokens

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[key] for key in range(*index.indices(len(self)))]
        text, person, _, timestamp, _, tokens, _ = self.lexical[index]
        return person, local_day(timestamp), text, tokens


@dataclass(frozen=True, slots=True)
class LanguageDataset:
    rows: Sequence
    profiles: object
    content_profiles: object
    cjk: object
    token_count: object
    repeat_maxima: object
    punct_only: object
    abbreviations: object
    positions: object
    personal_positions: object
    punctuation: object
    text_lengths: object
    daily: object
    personal_daily: object
    monthly: object
    personal_monthly: object
    sentiment: object
    personal_sentiment: object
    first_last: object
    repeat_examples: object
    excluded_words: tuple = ()
    word_labels: object = None

    @classmethod
    def build(cls, messages, identity, tokens=None, *, word_labels_override=None):
        from ..artifacts import aligned_columns
        from .lexical_rows import LexicalRows
        lexical_rows = getattr(tokens.tokens, 'rows', None) if tokens else None
        if not isinstance(lexical_rows, LexicalRows) or getattr(tokens.texts, 'rows', None) is not lexical_rows:
            lexical_rows = None
        direct = lexical_rows is not None and len(lexical_rows) == len(messages)
        token_rows = iter(aligned_columns(tokens.texts, tokens.tokens)) if tokens and not direct else None
        profiles, content_profiles = defaultdict(Counter), defaultdict(Counter)
        cjk, token_count, punct_only, abbreviations, positions, text_lengths = (
            Counter() for _ in range(6)
        )
        repeat_maxima, personal_positions, punctuation = (
            defaultdict(Counter),
            defaultdict(Counter),
            defaultdict(Counter),
        )
        daily, personal_daily = defaultdict(Counter), defaultdict(lambda: defaultdict(Counter))
        monthly, personal_monthly = defaultdict(Counter), defaultdict(lambda: defaultdict(Counter))
        sentiment, personal_sentiment = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
        first_last = {}
        repeat_examples = {}
        forms = defaultdict(Counter)
        abbreviation_forms = defaultdict(Counter)
        token_features = _FeatureCache(_token_features,16*1024**2,
            lambda word,value:512+8*len(word))
        def token_observation(items):
            contents, clean, spellings = Counter(), Counter(), Counter()
            pos = neg = clean_size = 0
            for word in items:
                key, is_content, is_clean, positive, negative = token_features.get(word)
                spellings[key, word] += 1
                if is_content:
                    contents[key] += 1
                if is_clean:
                    clean[key] += 1
                    clean_size += 1
                pos += positive
                neg += negative
            return contents, clean, spellings, pos, neg, clean_size, max(clean.values(), default=0)

        token_observations = _FeatureCache(token_observation,64*1024**2,
            lambda items,value:1024+sum(300+12*len(word) for word in items))
        body_features = _FeatureCache(_body_features,24*1024**2,
            lambda text,value:512+4*len(text)+192*len(value[4]))
        def lexical_features(text):
            return tuple((word_key(word),word) for word in abbrevs(text)
                if tokens is None or not tokens.segmenter.excludes(word))
        lexical_abbreviations = _FeatureCache(lexical_features,4*1024**2,
            lambda text,value:512+4*len(text)+sum(256+8*len(word) for _,word in value))
        month_of = lru_cache(maxsize=4096)(lambda day:date_label(day)[:7])
        from ...corpus.projections import fact_rows
        def input_rows():
            if direct:
                for pid, timestamp, lexical, items in lexical_rows.project((1, 3, 0, 5)):
                    yield pid, timestamp, True, lexical, items
                return
            for message in fact_rows(messages, ('sender', 'timestamp_ms', 'text')):
                raw = message.text
                lexical, items = next(token_rows) if raw and token_rows is not None else (strip_urls(raw) if raw else '', ())
                yield identity.key_of(message.sender), message.timestamp_ms, raw, lexical, tuple(items)

        def token_stats(items):
            return token_observations.get(items) if len(items) <= 24 else token_observation(items)

        def count_body(pid, text, lexical, stats, weight):
            for key, word in lexical_abbreviations.get(lexical):
                abbreviations[key] += weight
                abbreviation_forms[key][word] += weight
            cjk_size, only_punct, position, text_size, marks = body_features.get(text)
            if position:
                positions[position] += weight
                if pid:
                    personal_positions[pid][position] += weight
            contents, clean, spellings, _, _, clean_size, max_repeats = stats
            peak = repeat_examples.get(pid)
            if peak is None or max_repeats > peak[0]:
                repeat_examples[pid] = (max_repeats, lexical[:1200])
            for (key, word), count in spellings.items():
                forms[key][word] += count * weight
            if not pid:
                return
            for table, counts in ((profiles, clean), (content_profiles, contents), (punctuation, marks)):
                target = table[pid]
                for key, count in counts.items():
                    target[key] += count * weight
            cjk[pid] += cjk_size * weight
            token_count[pid] += clean_size * weight
            if max_repeats:
                repeat_maxima[pid][max_repeats] += weight
            punct_only[pid] += only_punct * weight
            text_lengths[pid] += text_size * weight

        def observations():
            for pid, timestamp, text, lexical, items in input_rows():
                day = local_day(timestamp)
                if pid:
                    bounds = first_last.get(pid)
                    if bounds is None:
                        first_last[pid] = (day, day)
                    elif day < bounds[0]:
                        first_last[pid] = (day, bounds[1])
                    elif day > bounds[1]:
                        first_last[pid] = (bounds[0], day)
                if not text:
                    continue
                month = month_of(day)
                stats = token_stats(items)
                if lexical_rows is None:
                    count_body(pid, text, lexical, stats, 1)
                contents, _, _, pos, neg, _, _ = stats
                group_month = monthly[month]
                if pid:
                    member_month = personal_monthly[pid][month]
                    if contents:
                        member_day = personal_daily[pid]
                        for word, count in contents.items():
                            group_month[word] += count
                            member_month[word] += count
                            daily[word][day] += count
                            member_day[word][day] += count
                    personal_sentiment[pid][0] += pos
                    personal_sentiment[pid][1] += neg
                else:
                    group_month.update(contents)
                    for word, count in contents.items():
                        daily[word][day] += count
                if pos or neg:
                    sentiment[month][0] += pos
                    sentiment[month][1] += neg
                yield pid, day, lexical, items

        build = CURRENT_BUILD.get()
        if lexical_rows is not None:
            with span('language', 'body_counts'):
                for pid, items, weight, text, lexical in lexical_rows.person_token_weights(include_text=True):
                    count_body(pid, text, lexical, token_stats(items), weight)
        with span('language', 'observations') as timing:
            if lexical_rows is not None:
                for _ in observations():
                    pass
                rows = LanguageRows(lexical_rows)
            elif build:
                rows = build[0].rows(build[1], 'language-rows', observations(), force=True, plain=True)
            else:
                rows = tuple(observations())
            timing.update(tokenCacheHits=token_observations.hits, tokenCacheMisses=token_observations.misses,
                          bodyCacheHits=body_features.hits, bodyCacheMisses=body_features.misses)
        for cache in (token_features, token_observations, body_features, lexical_abbreviations):
            cache.values.clear()
        for key, counts in abbreviation_forms.items():
            if key not in forms:
                forms[key] = counts
        # These tables can contain millions of nested entries even with fewer
        # than 4096 people. Seal per-person values separately so loading a source
        # only restores lightweight references, not every person's vocabulary.
        external = (profiles, content_profiles, personal_daily, personal_monthly)
        def seal(value):
            if CURRENT_BUILD.get() and any(value is table for table in external):
                return freeze_pairs(value.items())
            return freeze(value)
        return cls(
            rows,
            *(
                seal(value)
                for value in (
                    profiles,
                    content_profiles,
                    cjk,
                    token_count,
                    repeat_maxima,
                    punct_only,
                    abbreviations,
                    positions,
                    personal_positions,
                    punctuation,
                    text_lengths,
                    daily,
                    personal_daily,
                    monthly,
                    personal_monthly,
                    sentiment,
                    personal_sentiment,
                    first_last,
                    repeat_examples,
                )
            ),
            excluded_words=tuple(tokens.segmenter.excluded_words) if tokens else (),
            word_labels=freeze({
                **word_labels(forms, getattr(tokens.segmenter, 'preferred_words', ()) if tokens else ()),
                **(word_labels_override or {}),
            }),
        )
