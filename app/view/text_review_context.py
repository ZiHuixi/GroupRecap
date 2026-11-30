"""Bounded, local source evidence and previews for per-report lexical review."""
from collections import OrderedDict
from collections.abc import Mapping
import hashlib
import json
import re
import threading
from datetime import datetime, timezone, timedelta

from ..ingest.identity import build_identity_index
from ..ingest.privacy import build_alias_map
from ..measure.preprocess import Preprocessing
from ..measure.datasets.culture import expression_variants
from ..measure.toolkit.memes import normalization_map as _normalization_map
from ..measure.toolkit.text_clean import URL_RE, strip_urls
from ..measure.toolkit.word_keys import word_key


class ContextCancelled(Exception):
    """The browser left or selected another candidate."""


def _notify(progress, should_stop, stage, **details):
    if should_stop and should_stop():
        raise ContextCancelled()
    if progress:
        progress(dict(stage=stage, **details))


class ReviewSource:
    def __init__(self, export, settings, *, identity=None, progress=None, should_stop=None):
        self.identity = identity if identity is not None else build_identity_index(export.messages)
        _notify(progress, should_stop, 'scope')
        self.preprocessing = Preprocessing(export, self.identity, input_settings=settings)
        self.messages = self.preprocessing.messages({}, {}).kept
        self.evidence = None
        if hasattr(self.messages,'scope_id'):
            from ..corpus.evidence import EvidenceStore
            self.evidence = EvidenceStore(self.messages,settings)
        self._segmenters = {}
        self._word_resolvers = OrderedDict()
        self._searches = OrderedDict()
        self._redactions = OrderedDict()
        self._numeric_patterns = OrderedDict()
        self._lock = threading.RLock()

    def private_roster(self,rows=None):
        if self.evidence:
            import zstandard
            with self.evidence.connect() as db:
                if rows is not None:
                    db.execute('INSERT OR REPLACE INTO review_rosters VALUES(?,?)',
                        (self.evidence.base,zstandard.ZstdCompressor(level=3).compress(json.dumps(rows,ensure_ascii=False).encode())))
                    return rows
                row = db.execute('SELECT payload FROM review_rosters WHERE signature=?',(self.evidence.base,)).fetchone()
                if row:
                    return json.loads(zstandard.ZstdDecompressor().decompress(row[0]))
        counts = {}
        for message in self.messages:
            key = self.identity.key_of(message.sender)
            counts[key] = counts.get(key,0)+1
        identity,_,_ = self.preprocessing.member_scope()
        rows = [dict(pid=key,address=member.uin or key,name=member.display_name,
            aliases=list(member.aliases),messages=counts.get(key,0)) for key,member in identity.senders.items()]
        if self.evidence:
            self.private_roster(rows)
        return rows

    def segmenter(self, values_json, *, domain='word'):
        if domain not in ('word', 'meme'):
            raise ValueError('未知文字审核领域')
        key = domain, values_json
        if key not in self._segmenters:
            if len(self._segmenters) >= 4:
                self._segmenters.clear()
            build = self.preprocessing.baseline_segmenter if domain == 'meme' else self.preprocessing.segmenter
            self._segmenters[key] = build({}, json.loads(values_json))
        return self._segmenters[key]


class ReviewSourceCache:
    """Two corpus-backed filtered scopes, serialized during cold construction."""
    def __init__(self):
        self.sources = OrderedDict()
        self.lock = threading.Lock()

    def get_corpus(self,root,reference,settings,*,progress=None,should_stop=None):
        from ..corpus.snapshot import open_export
        from ..corpus.identity import identity_index
        key = ('corpus',str(root),settings_json(reference),settings)
        while not self.lock.acquire(timeout=.1):
            _notify(progress,should_stop,'waiting')
        try:
            _notify(progress,should_stop,'source')
            if key not in self.sources:
                export = open_export(root,reference)
                self.sources[key] = ReviewSource(export,json.loads(settings),identity=identity_index(export),
                    progress=progress,should_stop=should_stop)
                while len(self.sources)>2:
                    self.sources.popitem(last=False)
            self.sources.move_to_end(key)
            return self.sources[key]
        finally:
            self.lock.release()


def settings_json(settings):
    return json.dumps(settings, sort_keys=True, ensure_ascii=False)


def _terms_pattern(word, settings, variants=(), *, ascii_casefold=False):
    key = word_key if ascii_casefold else lambda text: text
    terms = {word, *(alias for alias, target in settings.get('mergedWords', {}).items() if key(target) == key(word))}
    terms.update(term for term in variants if isinstance(term, str) and term)
    if ascii_casefold:
        terms = {key(term) for term in terms}
    patterns = []
    for term in sorted(terms, key=lambda x: (-len(x), x)):
        left = r'(?<![A-Za-z0-9_])' if term[0].isascii() and (term[0].isalnum() or term[0] == '_') else ''
        right = r'(?![A-Za-z0-9_])' if term[-1].isascii() and (term[-1].isalnum() or term[-1] == '_') else ''
        # ASCII folding follows the token-count identity without introducing
        # Unicode IGNORECASE equivalences such as I/ı or K/K. Character classes
        # preserve every original codepoint and its highlight offsets.
        literal = ''.join('[' + char + char.upper() + ']' if ascii_casefold and 'a' <= char <= 'z'
                          else re.escape(char) for char in term)
        patterns.append(left + literal + right)
    return re.compile('|'.join(patterns))


def _hits(text, pattern):
    if isinstance(pattern, _NumericPattern):
        return pattern.numeric_hits(text)
    if isinstance(pattern, _NormalizedPattern):
        return pattern.hits(text)
    # Most messages do not contain the candidate. URL matching is significantly
    # more expensive and only needed after a possible candidate was found.
    matches = list(pattern.finditer(text))
    if not matches:
        return []
    urls = [(match.start(), match.end()) for match in URL_RE.finditer(text)]
    return [match for match in matches
            if not any(match.start() < end and match.end() > start for start, end in urls)]


class _Span:
    def __init__(self, start, end):
        self.left, self.right = start, end

    def start(self):
        return self.left

    def end(self):
        return self.right


class _ExactExpressionPattern:
    def __init__(self, key):
        self.pattern = tuple(key)

    def spans(self, store, position):
        with store.connect() as db:
            row = db.execute('''SELECT e.spans FROM review_exact_spans e JOIN review_queries q
                ON e.query_id=q.query_id WHERE q.signature=? AND e.position=?''',
                (store.key(self.pattern), position)).fetchone()
        if row is None:
            raise ValueError('缺少审核命中的原文位置')
        return json.loads(row[0])

    def hits(self, store, position, text):
        urls = list(URL_RE.finditer(text))

        def original_offset(offset):
            removed = 0
            for url in urls:
                if offset <= url.start() - removed:
                    break
                removed += url.end() - url.start() - 1
            return offset + removed

        return [_Span(original_offset(start), original_offset(end)) for start, end in self.spans(store, position)]


class _CountedWordPattern(_ExactExpressionPattern):
    def hits(self, store, position, text):
        return [_Span(start, end) for start, end in self.spans(store, position)]


def _counted_word_search(source, pattern, word, expected, resolver, values, progress, should_stop):
    store = source.evidence
    cached = store.get(pattern.pattern)
    if cached is not None:
        return cached
    key = pattern.pattern[1]
    if key not in source._word_resolvers:
        _notify(progress, should_stop, 'segment')
        source._word_resolvers[key] = resolver()
        while len(source._word_resolvers) > 2:
            source._word_resolvers.popitem(last=False)
    resolve = source._word_resolvers[key]
    source._word_resolvers.move_to_end(key)
    segmenter = source.segmenter(settings_json(values))
    prep = source.preprocessing
    target = word_key(word)
    total = len(source.messages)
    total_matches = matched_messages = 0
    writer = store.begin(pattern.pattern)
    try:
        for position, row in enumerate(source.messages.fact_rows(('text',))):
            if position % 512 == 0:
                _notify(progress, should_stop, 'scan', scanned=position, total=total)
            raw = row.text
            if not raw:
                continue
            text = prep.lexical_text(raw) if prep._merge_pattern else raw
            if target not in word_key(text):
                continue
            if not prep._merge_pattern:
                text = strip_urls(raw)
            base_tokens = segmenter.cut(text)
            tokens = segmenter.filter_stopwords(base_tokens)
            protected = prep.protected_split_token_spans([text], [tokens])
            assignments = resolve(text, tokens, protected[0] if protected else (), base_tokens)
            hits = [(start + len(token) - len(token.lstrip()), start + len(token.rstrip()))
                    for start, token in assignments if word_key(token.strip()) == target]
            if not hits:
                continue
            if text != raw:
                offsets = prep.lexical_source_offsets(raw)
                hits = [(offsets[start][0], offsets[end - 1][1]) for start, end in hits]
            writer.append(position, len(hits), spans=hits)
            total_matches += len(hits)
            matched_messages += 1
        _notify(progress, should_stop, 'scan', scanned=total, total=total)
        if total_matches != expected:
            writer.abort()
            return None
        return writer.finish(total_matches, matched_messages, {})
    except BaseException:
        writer.abort()
        raise


class _NormalizedPattern:
    """Saved long-expression evidence uses mining's normalized document scope."""
    def __init__(self, terms, values, *, options=None):
        from ..measure.toolkit.memes import MemeOptions
        from ..measure.options import options_for
        self.options = options if options is not None else options_for('memes', MemeOptions, values)
        # These are already normalized mining keys. Applying tail-particle
        # removal a second time could alter a candidate mined inside a sentence.
        normalized = set(terms)
        self.terms = frozenset(normalized)
        self.regex = re.compile('|'.join(re.escape(term) for term in sorted(normalized - {''}, key=lambda term: (-len(term), term))))
        self.pattern = ('normalized-long', self.regex.pattern, self.options.pure_text_only,
                        self.options.min_len, self.options.doc_cap)

    def accepts(self, message):
        from ..measure.toolkit.memes import _is_pure_text
        return not self.options.pure_text_only or _is_pure_text(message)

    def count(self, normalized):
        """Count exact nonoverlapping matches without constructing highlights.

        Bulk publication already normalized this body. Source offset projection
        is needed only when the reader actually requests highlighted examples.
        """
        if not self.options.min_len <= len(normalized) <= self.options.doc_cap:
            return 0
        return sum(1 for _ in self.regex.finditer(normalized))

    def hits(self, text):
        from ..measure.toolkit.memes import clean_text, normalize_text
        normalized = normalize_text(clean_text(text))
        if not self.options.min_len <= len(normalized) <= self.options.doc_cap:
            return []
        matches = list(self.regex.finditer(normalized))
        if not matches:
            return []
        mapped, spans = _normalization_map(text)
        if mapped != normalized:
            # Avoid attaching an incorrect highlight if a future normalization
            # rule changes without its source-offset projection being updated.
            raise ValueError('原文规范化规则已变化，无法准确定位例句')
        return [_Span(spans[match.start()][0], spans[match.end() - 1][1]) for match in matches]


class _ValidatedBodyPattern(_NormalizedPattern):
    """Reconciled evidence admits only saved, source-qualified whole bodies."""
    def __init__(self, terms):
        self.terms = frozenset(terms)
        self.pattern = ('validated-bodies', tuple(sorted(self.terms)))

    def accepts(self, message):
        return True  # Each saved body already passed its contributing source.

    def count(self, normalized):
        return int(normalized in self.terms)

    def hits(self, text):
        from ..measure.toolkit.memes import clean_text, normalize_text
        normalized = normalize_text(clean_text(text))
        if not normalized or normalized not in self.terms:
            return []
        projected, spans = _normalization_map(text)
        if projected != normalized:
            raise ValueError('原文规范化规则已变化，无法准确定位例句')
        return [_Span(spans[0][0], spans[-1][1])]


def _redaction(snapshot, evidence_source):
    hide = set(snapshot.get('privacy', {}).get('hide', ()))
    visible = {member['pid']: member for member in snapshot['roster']}
    if not hide.intersection({'uin', 'nickname', 'group_name', 'group_id'}):
        def member_name(message):
            key = evidence_source.identity.key_of(message.sender)
            return visible.get(key, {}).get('name', evidence_source.identity.name_of(key))
        return lambda text: text, member_name
    # Include non-speaking, evidenced members in the same alias ordering used
    # by AnalysisSession.roster so pseudonyms agree with the current report.
    private_roster = evidence_source.private_roster()
    senders = [{'key': row['pid'], 'uin': row['address'], 'message_count': row['messages']} for row in private_roster]
    people = {row['pid']:row for row in private_roster}
    aliases = build_alias_map(senders)
    replacements = {}
    for member in senders:
        key = member['key']
        person = people[key]
        pseudo = aliases[key]
        if 'uin' in hide:
            for raw in (key, person['address']):
                if raw:
                    replacements.setdefault(raw, pseudo)
        if 'nickname' in hide:
            for raw in (person['name'], *person['aliases']):
                if raw:
                    replacements.setdefault(raw, pseudo)
    for field, key in (('group_name', 'name'), ('group_id', 'group_id')):
        if field in hide:
            original = getattr(evidence_source.preprocessing.export.chat_info, key, '')
            if original:
                replacements[str(original)] = '本群' if key == 'name' else ''
    pattern = re.compile('|'.join(re.escape(key) for key in sorted(replacements, key=len, reverse=True))) if replacements else None
    def redact(text):
        return pattern.sub(lambda match: replacements[match.group()], text) if pattern else text
    def member_name(message):
        key = evidence_source.identity.key_of(message.sender)
        row = visible.get(aliases.get(key, key) if 'uin' in hide else key)
        return row['name'] if row else ('群友' if 'nickname' in hide else evidence_source.identity.name_of(key))
    return redact, member_name


def _variants(snapshot, word):
    """Only union spellings saved in this report; never rerun candidate mining."""
    terms = set()
    for item_id, outputs in snapshot.get('measures', {}).items():
        if not item_id.startswith('meme.'):
            continue
        for measure in outputs.values():
            for key, row in measure.get('rows', {}).items():
                extra = row.get('x') or {}
                if (extra.get('text') or extra.get('word') or key) == word:
                    terms.update(v['text'] for v in expression_variants(extra, text=word))
            facts = measure.get('facts', {})
            for pool in ('allCandidates', 'suppressedCandidates'):
                for candidate in facts.get(pool, ()):
                    if candidate.get('text') == word:
                        terms.update(v['text'] for v in expression_variants(candidate))
            for family in facts.get('families', ()):
                if family.get('candidateText') == word:
                    terms.update(v['text'] for v in family.get('members', ()) if isinstance(v.get('text'), str))
    return terms


def _long_candidate_source(snapshot, word):
    sources = {'A1', 'A2', 'shared', 'family'}
    def observed(row, name=None):
        return (name or row.get('text')) == word or any(
            variant['text'] == word for variant in expression_variants(row, text=name))
    def long(row):
        return row.get('source') in sources or row.get('supportScope') == 'validated_bodies'
    # A candidate can be present in both outputs; prefer its published hot
    # scope, then the stats pool's own independently configured scope.
    for item_id in ('meme.hot', 'meme.stats'):
        outputs = snapshot.get('measures', {}).get(item_id, {})
        for measure in outputs.values():
            for key, row in measure.get('rows', {}).items():
                extra = row.get('x') or {}
                if long(extra) and (observed(extra, extra.get('text') or extra.get('word') or key)
                                    or (extra.get('word') or key) == word):
                    return item_id
            facts = measure.get('facts', {})
            for pool in ('allCandidates', 'suppressedCandidates'):
                if any(long(row) and observed(row) for row in facts.get(pool, ())):
                    return item_id
            if any(family.get('candidateText') == word or any(member.get('text') == word for member in family.get('members', ()))
                   for family in facts.get('families', ())):
                return item_id
    return None


def _is_long_candidate(snapshot, word):
    return _long_candidate_source(snapshot, word) is not None


def _validated_body_terms(snapshot, word, item_id, *, variant_only=False):
    for measure in snapshot.get('measures', {}).get(item_id, {}).values():
        candidates = list(measure.get('facts', {}).get('allCandidates', ()))
        for key, cell in measure.get('rows', {}).items():
            extra = cell.get('x') or {}
            candidates.append(dict(extra, text=extra.get('text') or extra.get('word') or key))
        for row in candidates:
            if row.get('supportScope') != 'validated_bodies':
                continue
            bodies = {variant['text'] for variant in row.get('variants', ())
                      if isinstance(variant, dict) and isinstance(variant.get('text'), str) and variant['text']}
            if variant_only and word in bodies:
                return {word}
            if row.get('text') == word:
                return bodies
            if word in bodies:
                return {word}
    return None


def _accepted_expressions(snapshot):
    """Read only accepted expression outputs, never words or suppressed pools."""
    found = {}
    for item_id in ('meme.hot', 'meme.stats'):
        for measure in snapshot.get('measures', {}).get(item_id, {}).values():
            candidates = list(measure.get('facts', {}).get('allCandidates', ()))
            if item_id == 'meme.hot':
                for key, cell in measure.get('rows', {}).items():
                    extra = cell.get('x') or {}
                    candidates.append(dict(extra, text=extra.get('text') or extra.get('word') or key,
                                           count=cell.get('v', 0)))
            for candidate in candidates:
                word, count = candidate.get('text'), candidate.get('count', 0)
                if not isinstance(word, str) or not word or not isinstance(count, (int, float)) or count <= 0:
                    continue
                if word.isascii() and word.isdigit():
                    continue
                variants = {row['text'] for row in expression_variants(candidate) if row['text']}
                validated = candidate.get('supportScope') == 'validated_bodies'
                if candidate.get('source') == 'group' and not validated:
                    continue  # Reconciled rows need explicit source-qualified bodies.
                if not validated:
                    variants.add(word)
                prior = found.get(word)
                if prior:
                    # Priority chooses scope; spellings present only in a
                    # differently configured output cannot expand that scope.
                    if prior['item'] == item_id:
                        prior['terms'].update(variants)
                        prior['count'] = max(prior['count'], count)
                    continue
                found[word] = dict(word=word, count=count, item=item_id, terms=variants,
                                   supportScope=candidate.get('supportScope'),
                                   long=candidate.get('source') in {'A1', 'A2', 'shared', 'family'})
    return [dict(row, terms=sorted(row['terms'])) for row in sorted(found.values(), key=lambda row: row['word'])]


class _ExpressionCoverage:
    """One multi-pattern matcher per accepted expression document scope."""
    def __init__(self, expressions, params):
        from ..measure.toolkit.matching import PhraseMatcher
        self.groups = {}
        scopes = {}
        for row in expressions:
            validated = row['supportScope'] == 'validated_bodies'
            # Coverage uses the grouped literal matcher below; each scope only
            # supplies its document predicate. Compiling another regex for
            # every accepted expression adds no information to that predicate.
            scope_key = ('bodies',) if validated else ('long',row['item']) if row['long'] else ('raw',)
            if scope_key not in scopes:
                scopes[scope_key] = _ValidatedBodyPattern(()) if validated else (
                    _NormalizedPattern((),params.get(row['item'],{})) if row['long'] else None)
            scope = scopes[scope_key]
            key = ('validated-bodies',) if validated else scope.pattern[2:] if scope else ('raw',)
            group = self.groups.setdefault(key, dict(scope=scope, terms={}))
            for term in row['terms']:
                group['terms'].setdefault(term, set()).add(row['word'])
        for group in self.groups.values():
            group['matcher'] = PhraseMatcher(group['terms'])
            group['raw_patterns'] = {term: _terms_pattern(term, {}) for term in group['terms']} if not group['scope'] else {}

    def spans(self, message):
        from ..measure.toolkit.memes import clean_text, normalize_text
        text, normalized, mapped = message.text or '', None, None
        result = {}
        for group in self.groups.values():
            scope = group['scope']
            if scope:
                if not scope.accepts(message):
                    continue
                if normalized is None:
                    normalized = normalize_text(clean_text(text))
                if not isinstance(scope, _ValidatedBodyPattern) and not scope.options.min_len <= len(normalized) <= scope.options.doc_cap:
                    continue
                searched = normalized
            else:
                searched = text
            terms = group['matcher'].matches(searched)
            if terms and scope and mapped is None:
                projected, mapped = _normalization_map(text)
                if projected != normalized:
                    raise ValueError('原文规范化规则已变化，无法准确定位例句')
            for term in terms:
                if isinstance(scope, _ValidatedBodyPattern) and term != normalized:
                    continue
                if scope:
                    positions, start = [], 0
                    while (start := searched.find(term, start)) >= 0:
                        positions.append((mapped[start][0], mapped[start + len(term) - 1][1],
                                          tuple(mapped[start:start + len(term)])))
                        start += 1
                else:
                    positions = [(hit.start(), hit.end(), None) for hit in _hits(text, group['raw_patterns'][term])]
                for owner in group['terms'][term]:
                    result.setdefault(owner, set()).update(positions)
        return result


class _NumericPattern:
    def __init__(self, word, expressions, coverage, signature):
        self.word = word
        self.expressions = expressions if isinstance(expressions,Mapping) else {row['word']: row for row in expressions}
        self.coverage = coverage
        self.pattern = ('independent-numeric', word, signature)

    def numeric_hits(self, text):
        from ..measure.toolkit.shortmeme import NUMERIC_RE
        # Numeric mining observes complete digit runs, including those next to
        # ASCII letters. Never search the queried spelling inside a longer run.
        matches = [match for match in NUMERIC_RE.finditer(text) if match.group() == self.word]
        if not matches:
            return []
        urls = [(match.start(), match.end()) for match in URL_RE.finditer(text)]
        return [match for match in matches if not any(match.start() < right and match.end() > left for left, right in urls)]

    def classify(self, message, *, coverage=None, matches=None):
        if matches is None:
            matches = self.numeric_hits(message.text or '')
        if not matches:
            return [], [], {}
        if coverage is None:
            coverage = self.coverage.spans(message)
        independent, embedded, owners = [], [], {}
        for match in matches:
            containing = [word for word, spans in coverage.items()
                          if any(left <= match.start() and match.end() <= right
                                 and (projected is None or all(any(start <= index < end for start, end in projected)
                                     for index in range(match.start(), match.end())))
                                 for left, right, projected in spans)]
            (embedded if containing else independent).append(match)
            for word in containing:
                owners[word] = owners.get(word, 0) + 1
        return independent, embedded, owners


def _numeric_pattern(snapshot, evidence_source, word, prepared=None):
    if prepared is not None:
        expressions, signature, coverage = prepared.numeric_context()
    else:
        expressions = _accepted_expressions(snapshot)
        params = {item: snapshot.get('params', {}).get(item, {}) for item in ('meme.hot', 'meme.stats')}
        signature = hashlib.sha256(settings_json(dict(expressions=expressions, params=params)).encode()).hexdigest()
        coverage = None
    key = word, signature
    if key not in evidence_source._numeric_patterns:
        coverage = coverage or next((pattern.coverage for cached_key, pattern in evidence_source._numeric_patterns.items()
                                    if cached_key[1] == signature), None)
        if coverage is None:
            coverage = _ExpressionCoverage(expressions, params)
        evidence_source._numeric_patterns[key] = _NumericPattern(word, expressions, coverage, signature)
        while len(evidence_source._numeric_patterns) > 4:
            evidence_source._numeric_patterns.popitem(last=False)
    evidence_source._numeric_patterns.move_to_end(key)
    return evidence_source._numeric_patterns[key]


def _search(evidence_source, pattern, *, progress=None, should_stop=None):
    key = pattern.pattern
    total = len(evidence_source.messages)
    evidence = getattr(evidence_source,'evidence',None)
    if evidence:
        stored = evidence.get(key)
        if stored is not None:
            _notify(progress,should_stop,'scan',scanned=total,total=total,cached=True)
            return stored
    if isinstance(pattern, _ExactExpressionPattern):
        raise ValueError('缺少表达审核的统计证据')
    if key in evidence_source._searches:
        evidence_source._searches.move_to_end(key)
        _notify(progress, should_stop, 'scan', scanned=total, total=total, cached=True)
        return evidence_source._searches[key]
    writer = evidence.begin(key) if evidence else None
    try:
        previous = evidence.get(pattern.previous_pattern) if evidence and getattr(pattern, 'previous_pattern', None) else None
        if previous is not None:
            # Every removed term contains the retained core. The old index
            # still lists exactly the matching messages; recount the spans.
            from contextlib import closing
            with closing(previous[3].positions()) as positions:
                return _scan_search(evidence_source,pattern,writer,progress,should_stop,
                                    positions=positions,total=previous[1])
        return _scan_search(evidence_source,pattern,writer,progress,should_stop)
    except BaseException:
        if writer:
            writer.abort()
        raise


def _scan_search(evidence_source,pattern,writer,progress,should_stop,*,positions=None,total=None):
    key = pattern.pattern
    messages = evidence_source.messages
    selected = enumerate(messages) if positions is None else ((index, messages[index]) for index in positions)
    total = len(messages) if total is None else total
    seen, indices = set(), []
    total_matches = matched_messages = 0
    numeric = isinstance(pattern, _NumericPattern)
    counts = dict(independentMatches=0, independentMessages=0, embeddedMatches=0, embeddedMessages=0)
    related = {}
    _notify(progress, should_stop, 'scan', scanned=0, total=total)
    for ordinal, (index, message) in enumerate(selected):
        if ordinal and ordinal % 512 == 0:
            _notify(progress, should_stop, 'scan', scanned=ordinal, total=total)
        text = message.text or ''
        if isinstance(pattern, _NormalizedPattern) and not pattern.accepts(message):
            continue
        if numeric:
            matches, embedded, owners = pattern.classify(message)
            if not matches and not embedded:
                continue
            counts['independentMatches'] += len(matches)
            counts['independentMessages'] += bool(matches)
            counts['embeddedMatches'] += len(embedded)
            counts['embeddedMessages'] += bool(embedded)
            for word, hits in owners.items():
                row = related.setdefault(word, dict(word=word, count=pattern.expressions[word]['count'],
                                                    embeddedMatches=0, embeddedMessages=0))
                row['embeddedMatches'] += hits
                row['embeddedMessages'] += 1
            total_matches += len(embedded)
        else:
            matches = _hits(text, pattern)
            if not matches:
                continue
        matched_messages += 1
        total_matches += len(matches)
        if writer:
            writer.append(index,len(matches))
            continue
        if not matches:
            continue
        if text not in seen:
            seen.add(text)
            indices.append(index)
    _notify(progress, should_stop, 'scan', scanned=total, total=total)
    summary = dict(counts, exampleScope='independent-numeric',
                   relatedExpressions=sorted(related.values(), key=lambda row: (-row['embeddedMessages'], row['word']))) if numeric else {}
    result = writer.finish(total_matches,matched_messages,summary) if writer else (total_matches, matched_messages, len(seen), indices, summary)
    evidence_source._searches[key] = result
    while len(evidence_source._searches) > 12:
        evidence_source._searches.popitem(last=False)
    return result


def context(snapshot, evidence_source, word, *, limit=5, offset=0, domain='word', progress=None, should_stop=None,
            variant_only=False, owner=None, load_snapshot=None, counted_word=None):
    if not evidence_source._lock.acquire(blocking=False):
        _notify(progress, should_stop, 'waiting')
        while not evidence_source._lock.acquire(timeout=.1):
            _notify(None, should_stop, 'waiting')
    try:
        return _context(snapshot, evidence_source, word, limit=limit, offset=offset, domain=domain,
                        progress=progress, should_stop=should_stop, variant_only=variant_only, owner=owner,
                        load_snapshot=load_snapshot, counted_word=counted_word)
    finally:
        evidence_source._lock.release()


def _review_pattern(snapshot, evidence_source, word, domain, variant_only=False, *, prepared=None):
    result = {}
    prep = evidence_source.preprocessing
    numeric = domain == 'meme' and re.fullmatch(r'[0-9]{2,}', word) is not None
    variants = ((prepared.variants.get(word, ()) if prepared is not None else _variants(snapshot, word))
                if domain == 'meme' and not numeric else ())
    long_source = ((prepared.long_sources.get(word) if prepared is not None else _long_candidate_source(snapshot, word))
                   if domain == 'meme' and not numeric else None)
    if numeric:
        pattern = _numeric_pattern(snapshot, evidence_source, word, prepared)
    elif long_source:
        bodies = (prepared.bodies.get((long_source,word,variant_only)) if prepared is not None
                  else _validated_body_terms(snapshot, word, long_source, variant_only=variant_only))
        if bodies is not None:
            pattern = _ValidatedBodyPattern(bodies)
            result['matchScope'] = dict(normalization='long-expression', wholeBody=True, supportScope='validated_bodies')
            if variant_only and bodies == {word}:
                result['exampleScope'] = 'variant'
        else:
            pattern = _NormalizedPattern({word, *variants}, snapshot.get('params', {}).get(long_source, {}))
            result['matchScope'] = dict(normalization='long-expression', pureTextOnly=pattern.options.pure_text_only,
                                       minLength=pattern.options.min_len, maxLength=pattern.options.doc_cap)
    else:
        pattern = _terms_pattern(word, prep.input_settings if domain == 'word' else {}, variants,
                                 ascii_casefold=domain == 'word')
    return pattern,result


def _context(snapshot, evidence_source, word, *, limit, offset, domain, progress, should_stop,
             variant_only, owner=None, load_snapshot=None, counted_word=None):
    if domain not in ('word', 'meme'):
        raise ValueError('未知文字审核领域')
    hide = set(snapshot.get('privacy', {}).get('hide', ()))
    result = {'analysisId': snapshot['analysisId'], 'word': word, 'domain': domain, 'available': True,
              'reason': None, 'totalMatches': 0, 'matchedMessages': 0, 'examples': [], 'hasMore': False}
    if 'excerpts' in hide:
        return dict(result, available=False, reason='本报告在分析时已隐藏聊天原文，无法展示原文例句。请使用保留原文的本地分析进行审核。')
    saved_pattern = None
    if counted_word is not None:
        expected, resolver = counted_word
        result['exampleScope'] = 'counted-word'
        if expected is None or evidence_source.evidence is None:
            return dict(result, available=False, reason='此词条没有可核对的最终词频。可以使用「查原文」查看写法。')
        pattern = _CountedWordPattern(('counted-word-v1', snapshot['analysisId'], word_key(word), expected))
        saved_pattern = pattern, {}
    if evidence_source.evidence and saved_pattern is None:
        from ..corpus.report_evidence import exact_variant_key,load_pattern,numeric_pattern,restore_pools

        def resolve_variants():
            if 'measures' in snapshot:
                return _variants(snapshot, word)
            if load_snapshot is not None:
                report = load_snapshot()
                restore_pools(evidence_source.evidence.path, report)
                return _variants(report, word)
            return None

        if owner and variant_only and domain == 'meme':
            saved_pattern = load_pattern(evidence_source.evidence,snapshot['analysisId'],domain,
                                         exact_variant_key(owner, word),True)
        saved_pattern = saved_pattern or load_pattern(evidence_source.evidence,snapshot['analysisId'],
            domain,word,variant_only,resolve_variants=resolve_variants)
        if saved_pattern is None and domain=='meme' and re.fullmatch(r'[0-9]{2,}',word):
            numeric = numeric_pattern(evidence_source.evidence,snapshot['analysisId'],word)
            if numeric is not None:
                saved_pattern = numeric,{}
    pattern,scope = saved_pattern or _review_pattern(snapshot,evidence_source,word,domain,variant_only)
    result.update(scope)
    prep = evidence_source.preprocessing
    numeric = isinstance(pattern,_NumericPattern)
    exact = isinstance(pattern,_ExactExpressionPattern)
    if counted_word is None:
        found = _search(evidence_source, pattern, progress=progress, should_stop=should_stop)
    else:
        values = snapshot['params']['word.cloud']
        found = _counted_word_search(evidence_source, pattern, word, expected, resolver, values, progress, should_stop)
        if found is None:
            return dict(result, available=False, reason='无法复现这份报告中的词频出处。重新分析可生成可核对的结果。')
    total_matches, matched_messages, distinct, indices, summary = found
    result.update(totalMatches=total_matches, matchedMessages=matched_messages,
                  hasMore=distinct > offset + limit)
    result.update(summary)
    page = indices[offset:offset + limit]
    if not page:
        return result
    _notify(progress, should_stop, 'examples')
    redaction_key = (tuple(sorted(hide)), tuple((member['pid'], member['name']) for member in snapshot['roster']))
    if redaction_key not in evidence_source._redactions:
        evidence_source._redactions[redaction_key] = _redaction(snapshot, evidence_source)
        while len(evidence_source._redactions) > 4:
            evidence_source._redactions.popitem(last=False)
    evidence_source._redactions.move_to_end(redaction_key)
    redact, member_name = evidence_source._redactions[redaction_key]
    values = snapshot.get('params', {}).get('meme.hot' if domain == 'meme' else 'word.cloud', {})
    segmenter = None
    if domain == 'word':
        _notify(progress, should_stop, 'segment')
        segmenter = evidence_source.segmenter(settings_json(values), domain=domain)
    for index in page:
        _notify(None, should_stop, 'examples')
        message = evidence_source.messages[index]
        text = message.text or ''
        matches = (pattern.hits(evidence_source.evidence,index,text) if exact else
                   pattern.classify(message)[0] if numeric else _hits(text, pattern))
        start = max(0, matches[0].start() - 240)
        end = min(len(text), max(start + 1000, matches[0].end() + 240))
        excerpt = ('…' if start else '') + text[start:end] + ('…' if end < len(text) else '')
        redacted = redact(excerpt)
        if numeric or exact:
            spans = [(match.start() - start + bool(start), match.end() - start + bool(start))
                     for match in matches if start <= match.start() and match.end() <= end]
            if excerpt != redacted:
                from difflib import SequenceMatcher
                # Only retain highlights in unchanged original text. Privacy
                # replacements can contain digits but are never new evidence.
                blocks = SequenceMatcher(None, excerpt, redacted, autojunk=False).get_matching_blocks()
                spans = [(block.b + left - block.a, block.b + right - block.a) for left, right in spans
                         for block in blocks if block.a <= left and right <= block.a + block.size]
            highlights = [dict(start=left, end=right) for left, right in spans]
        else:
            highlights = [{'start': match.start(), 'end': match.end()} for match in _hits(redacted, pattern)]
        excerpt = redacted
        analysis_text = prep.lexical_text(excerpt) if domain == 'word' else strip_urls(excerpt)
        instant = datetime.fromtimestamp(message.timestamp_ms / 1000, timezone(timedelta(hours=8)))
        result['examples'].append({'id': 'message-' + str(index), 'name': member_name(message),
            'time': instant.strftime('%Y-%m-%d' if 'precise_time' in hide else '%Y-%m-%d %H:%M:%S'),
            'text': excerpt, 'highlights': highlights, 'tokens': segmenter.cut(analysis_text) if segmenter else [],
            'analysisText': analysis_text, 'truncated': bool(start or end < len(text))})
    return result


def preview(snapshot, text, settings):
    # No source corpus or publication is needed: this is a private draft test.
    # An empty export supplies the same correction pipeline and options as a
    # real analysis, without modifying the source or the saved report settings.
    class EmptyExport:
        messages = ()
    identity = build_identity_index(())
    before = Preprocessing(EmptyExport(), identity, input_settings=snapshot['provenance']['inputSettings'])
    after = Preprocessing(EmptyExport(), identity, input_settings=settings)
    values = snapshot.get('params', {}).get('word.cloud', {})
    def evaluate(prep):
        analysis_text = prep.lexical_text(text)
        return {'text': analysis_text, 'tokens': prep.segmenter({}, values).cut(analysis_text)}
    old, new = evaluate(before), evaluate(after)
    return {'original': text, 'before': old, 'after': new, 'changed': old != new}
