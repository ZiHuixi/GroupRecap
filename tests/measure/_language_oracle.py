"""Independent pre-optimization language algorithm for exact regression checks."""

from collections import Counter, defaultdict
from app.measure.artifacts import spooled, row_buffer, CURRENT_BUILD
from dataclasses import dataclass

from app.measure.context import cjk_count, is_punct_only, abbrevs, emoji_position, date_label, local_day
from app.measure.toolkit.topic_labels import POSITIVE_WORDS, NEGATIVE_WORDS
from app.measure.datasets.frozen import freeze, freeze_pairs
from app.measure.toolkit.text_clean import strip_urls
from app.measure.toolkit.word_keys import word_key, word_labels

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


@dataclass(frozen=True, slots=True)
class OracleLanguageDataset:
    rows: tuple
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
    excluded_words: tuple = ()
    word_labels: object = None

    @classmethod
    @spooled
    def build(cls, messages, identity, tokens=None):
        token_rows = iter(tokens.tokens) if tokens else None
        lexical_rows = iter(tokens.texts) if tokens else None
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
        first_last, rows = {}, row_buffer("language-rows")
        forms = defaultdict(Counter)
        abbreviation_forms = defaultdict(Counter)
        from app.corpus.projections import fact_rows
        for message in fact_rows(messages, ('sender', 'timestamp_ms', 'text')):
            pid, day = identity.key_of(message.sender), local_day(message.timestamp_ms)
            if pid:
                first, last = first_last.get(pid, (day, day))
                first_last[pid] = min(first, day), max(last, day)
            if not message.text:
                continue
            text = message.text
            items = tuple(next(token_rows)) if token_rows is not None else ()
            month = date_label(day)[:7]
            lexical = next(lexical_rows) if lexical_rows is not None else strip_urls(text)
            row = pid, day, lexical, items
            rows.append(row)
            for word in abbrevs(lexical):
                if tokens is None or not tokens.segmenter.excludes(word):
                    abbreviations[word_key(word)] += 1
                    abbreviation_forms[word_key(word)][word] += 1
            if position := emoji_position(text):
                positions[position] += 1
                if pid:
                    personal_positions[pid][position] += 1
            for word in items:
                forms[word_key(word)][word] += 1
            contents = [word_key(word) for word in items if len(word) >= 2]
            monthly[month].update(contents)
            for word in contents:
                daily[word][day] += 1
            pos = sum(word in POSITIVE_WORDS for word in items)
            neg = sum(word in NEGATIVE_WORDS for word in items)
            if pos or neg:
                sentiment[month][0] += pos
                sentiment[month][1] += neg
            if not pid:
                continue
            clean = [word_key(word) for word in items if word and not is_punct_only(word)]
            profiles[pid].update(clean)
            content_profiles[pid].update(contents)
            cjk[pid] += cjk_count(text)
            token_count[pid] += len(clean)
            if clean:
                repeat_maxima[pid][max(Counter(clean).values())] += 1
            punct_only[pid] += is_punct_only(text)
            punctuation[pid].update(char for char in text if char in PUNCT_FEATURES)
            text_lengths[pid] += len(text)
            personal_monthly[pid][month].update(contents)
            for word in contents:
                personal_daily[pid][word][day] += 1
            personal_sentiment[pid][0] += pos
            personal_sentiment[pid][1] += neg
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
            rows.finish(),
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
                )
            ),
            excluded_words=tuple(tokens.segmenter.excluded_words) if tokens else (),
            word_labels=freeze(word_labels(forms, getattr(tokens.segmenter, 'preferred_words', ()) if tokens else ())),
        )
