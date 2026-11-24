"""Build exact candidate evidence in one message pass before publication."""
from __future__ import annotations

from collections import defaultdict,namedtuple,OrderedDict

from ..view.text_review import candidates
from ..view.text_review_context import (ReviewSource,_review_pattern,_NumericPattern,_ExactExpressionPattern,
    _NormalizedPattern,_ValidatedBodyPattern,_notify)
from ..measure.toolkit.matching import PhraseMatcher
from ..measure.toolkit.word_keys import word_key
from ..measure.toolkit.memes import clean_text,normalize_text,_is_pure_text
from ..measure.toolkit.text_clean import URL_RE
from .evidence import bulk_review
from .review_plan import ReviewPlan
from .review_batch import ReviewBatch
from .snapshot import MessageSequence


_REVIEW_FIELDS = ('text','image_count','sticker_count','forward_count','card_title',
    'has_video','has_audio','has_file','has_wallet')
_ReviewMessage = namedtuple('ReviewMessage',_REVIEW_FIELDS)


class _ReviewCache:
    """Reuse immutable body scores, never source positions or mutable totals."""
    def __init__(self, budget=None, entries=None):
        from ..infra.analysis_execution import memory_budget_bytes
        # A sequential corpus can revisit a body only after thousands of other
        # distinct spellings. A small fixed cache discarded the whole working
        # set before that reuse. Keep a bounded fraction of the same hard task
        # budget, even when a task is run outside the supervised worker.
        self.budget = min(128*1024**2, max(16*1024**2, memory_budget_bytes()//32)) if budget is None else budget
        self.limit = max(1, self.budget//512) if entries is None else entries
        self.bytes,self.values = 0,OrderedDict()
        self.hits = self.misses = self.evictions = self.skipped = self.peak = 0

    def get(self,key,text):
        if len(text)>16384:
            self.misses += 1
            return None
        found = self.values.get(key)
        if found is not None:
            self.hits += 1
            self.values.move_to_end(key)
            return found[0]
        self.misses += 1
        return None

    def put(self,key,text,scores):
        if len(text)>16384:
            self.skipped += 1
            return
        size = 512+4*len(text)+sum(256+sum(192+4*len(owner) for owner,_ in owners)
            for _,_,_,owners in scores)
        if size>self.budget:
            self.skipped += 1
            return
        previous = self.values.pop(key,None)
        if previous is not None:
            self.bytes -= previous[1]
        while self.values and (self.bytes+size>self.budget or len(self.values)>=self.limit):
            _,(_,removed) = self.values.popitem(last=False)
            self.bytes -= removed
            self.evictions += 1
        self.values[key] = scores,size
        self.bytes += size
        self.peak = max(self.peak,self.bytes)

    def statistics(self):
        """Operational counts only; never expose text, IDs, keys or scores."""
        return dict(budgetBytes=self.budget,entryLimit=self.limit,entries=len(self.values),
            currentChargeBytes=self.bytes,peakChargeBytes=self.peak,hits=self.hits,
            misses=self.misses,evictions=self.evictions,skippedWrites=self.skipped)


def _score_message(message,plans,raw,raw_matcher,normalized,normalized_matcher,bodies):
    """Evaluate one body/scope; repeated messages still publish separate rows."""
    text = message.text or ''
    keys = set()
    for term in raw_matcher.matches(word_key(text)):
        keys.update(raw[term])
    normalized_text = normalize_text(clean_text(text)) if normalized or bodies else None
    if normalized:
        # Mining normalization already lowercases every ASCII letter.
        for term in normalized_matcher.matches(normalized_text):
            keys.update(normalized[term])
    if bodies:
        keys.update(bodies.get(normalized_text,()))
    coverage_cache,urls,scores = {},None,[]
    for key in keys:
        pattern = plans[key]['pattern']
        if isinstance(pattern,_NormalizedPattern) and not pattern.accepts(message):
            continue
        embedded_count,owners = 0,()
        if isinstance(pattern,_NumericPattern):
            hits = pattern.numeric_hits(text)
            if not hits:
                continue
            coverage_key = id(pattern.coverage)
            if coverage_key not in coverage_cache:
                coverage_cache[coverage_key] = pattern.coverage.spans(message)
            hits,embedded,related = pattern.classify(message,coverage=coverage_cache[coverage_key],matches=hits)
            count,embedded_count,owners = len(hits),len(embedded),tuple(related.items())
        elif isinstance(pattern,_NormalizedPattern):
            count = pattern.count(normalized_text)
        else:
            if urls is None:
                urls = [(match.start(),match.end()) for match in URL_RE.finditer(text)] if ':' in text or '.' in text else []
            count = sum(1 for match in pattern.finditer(text)
                if not any(match.start()<end and match.end()>start for start,end in urls))
        if count or embedded_count:
            scores.append((key,count,embedded_count,owners))
    return tuple(scores)


def _count_scores(plans, scores, weight=1):
    for key, count, embedded, owners in scores:
        plan = plans[key]
        pattern = plan['pattern']
        if isinstance(pattern, _NumericPattern):
            for label, value in (('independentMatches', count), ('independentMessages', bool(count)),
                                 ('embeddedMatches', embedded), ('embeddedMessages', bool(embedded))):
                plan['counts'][label] += value * weight
            for owner, value in owners:
                related = plan['related'].setdefault(owner, dict(word=owner,
                    count=pattern.expressions[owner]['count'], embeddedMatches=0, embeddedMessages=0))
                related['embeddedMatches'] += value * weight
                related['embeddedMessages'] += weight
        plan['total'] += (count + embedded) * weight
        plan['messages'] += weight


def _write_exact_expressions(store, analysis_id, evidence, should_stop):
    from .report_evidence import exact_variant_key
    from ..measure.datasets.culture_review import _outer

    patterns = []
    for owner, hits in evidence.items():
        writers = {}

        def append(word, position, spans):
            if word not in writers:
                pattern = _ExactExpressionPattern(('review-positions-v1', analysis_id, word))
                writers[word] = (pattern, store.begin(pattern.pattern), [0, 0])
            _, writer, counts = writers[word]
            accepted = [(start, end) for start, end, _ in _outer(spans)]
            writer.append(position, len(accepted), spans=accepted)
            counts[0] += len(accepted)
            counts[1] += 1

        try:
            for ordinal, (position, spans) in enumerate(hits.items()):
                if ordinal % 256 == 0:
                    _notify(None, should_stop, 'evidence')
                append(owner, position, spans)
                by_form = defaultdict(list)
                for span in spans:
                    by_form[span[2]].append(span)
                for form, matches in by_form.items():
                    append(exact_variant_key(owner, form), position, matches)
            for word, (pattern, writer, (total, count)) in writers.items():
                variant = word != owner
                summary = dict(exampleScope='variant') if variant else {}
                writer.finish(total, count, summary)
                patterns.append(('meme', word, variant, pattern, summary))
        except BaseException:
            for _, writer, _ in writers.values():
                writer.abort()
            raise
    return patterns


@bulk_review
def build_review(snapshot,export,identity,*,should_stop=None,progress=None,expression_evidence=None):
    source = ReviewSource(export,snapshot['provenance']['inputSettings'],identity=identity,
        should_stop=should_stop)
    store = source.evidence
    if store is None:
        return
    source.private_roster(snapshot['roster'])
    catalog = candidates(snapshot)
    prepared = ReviewPlan(snapshot)
    from .report_evidence import save_pattern
    plans,raw,normalized,bodies = {},defaultdict(set),defaultdict(set),defaultdict(set)
    expression_evidence = expression_evidence or {}
    patterns = _write_exact_expressions(store, snapshot['analysisId'], expression_evidence, should_stop)
    targets = {(row['domain'],row['word']) for row in catalog}
    targets.update(('meme',variant['text']) for row in catalog if row['domain']=='meme'
        for variant in row.get('variants',()) if isinstance(variant,dict) and isinstance(variant.get('text'),str))
    for domain,word in sorted(targets):
        for variant_only in (False,True) if domain == 'meme' else (False,):
            if domain == 'meme' and word in expression_evidence and not variant_only:
                continue
            pattern,scope = _review_pattern(snapshot,source,word,domain,variant_only,prepared=prepared)
            patterns.append((domain,word,variant_only,pattern,scope))
            key = store.key(pattern.pattern)
            if key in plans or store.get(pattern.pattern) is not None:
                continue
            plan = dict(pattern=pattern,writer=store.begin(pattern.pattern),total=0,messages=0,
                counts=dict(independentMatches=0,independentMessages=0,embeddedMatches=0,embeddedMessages=0),related={})
            plans[key] = plan
            if isinstance(pattern,_ValidatedBodyPattern):
                terms = pattern.terms
            elif isinstance(pattern,_NormalizedPattern):
                terms = {word,*prepared.variants.get(word,())}
            else:
                terms = {word,*(prepared.variants.get(word,()) if domain == 'meme' else ())}
                if domain == 'word':
                    terms.update(alias for alias,target in source.preprocessing.input_settings.get('mergedWords',{}).items()
                        if word_key(target) == word_key(word))
            target = bodies if isinstance(pattern,_ValidatedBodyPattern) else normalized if isinstance(pattern,_NormalizedPattern) else raw
            for term in terms:
                if not term:
                    continue
                target[term if target is bodies else word_key(term)].add(key)
    raw_matcher,normalized_matcher = PhraseMatcher(raw),PhraseMatcher(normalized)
    score_cache = _ReviewCache()
    batch = None
    try:
        if plans:
            def score(message):
                return _score_message(message, plans, raw, raw_matcher, normalized, normalized_matcher, bodies)

            def notify(scanned, total=None):
                _notify(progress, should_stop, 'evidence', scanned=scanned,
                        total=len(source.messages) if total is None else total)

            if isinstance(source.messages, MessageSequence):
                batch = ReviewBatch(store, plans, _count_scores, should_stop)
                batch.run(lambda text, pure: score(_ReviewMessage(text, not pure, 0, 0, None,
                    False, False, False, False)), notify)
            else:
                for position, message in enumerate(source.messages):
                    if position % 256 == 0:
                        notify(position)
                    text = message.text or ''
                    cache_key = (text, _is_pure_text(message))
                    scores = score_cache.get(cache_key, text)
                    if scores is None:
                        scores = score(message)
                        score_cache.put(cache_key, text, scores)
                    _count_scores(plans, scores)
                    for key, count, _, _ in scores:
                        plans[key]['writer'].append(position, count)
                notify(len(source.messages))
            for plan in plans.values():
                summary = dict(plan['counts'],exampleScope='independent-numeric',
                    relatedExpressions=sorted(plan['related'].values(),key=lambda row:(-row['embeddedMessages'],row['word']))) if isinstance(plan['pattern'],_NumericPattern) else {}
                plan['writer'].finish(plan['total'],plan['messages'],summary)
            if batch:
                batch.prune()
        # The catalog is private and independently queryable, with exact source
        # signatures; a report becomes ready only after its catalog is complete.
        with store.connect() as db:
            expressions,signature,_ = prepared.numeric_context()
            from .codec import dumps
            db.execute('INSERT OR IGNORE INTO numeric_context VALUES(?,?)',(snapshot['analysisId'],dumps(dict(
                expressions=list(expressions.values()),signature=signature,
                params={item:snapshot['params'].get(item,{}) for item in ('meme.hot','meme.stats')}))))
            for domain,word,variant,pattern,scope in patterns:
                save_pattern(db,snapshot['analysisId'],domain,word,variant,pattern,scope,snapshot)
                db.execute('INSERT OR IGNORE INTO review_query_pins VALUES(?,?)',(snapshot['analysisId'],store.key(pattern.pattern)))
            db.execute('INSERT OR IGNORE INTO review_scope_pins VALUES(?,?)',(snapshot['analysisId'],store.base))
    except BaseException:
        for plan in plans.values():
            plan['writer'].abort()
        if batch:
            batch.prune()
        raise
    finally:
        from ..infra.performance import CURRENT
        if recorder := CURRENT.get():
            recorder.write(dict(event='reviewScoreCache',**score_cache.statistics()))
