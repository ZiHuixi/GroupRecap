"""Build exact candidate evidence in one message pass before publication."""
from __future__ import annotations

from collections import defaultdict

from ..view.text_review import candidates
from ..view.text_review_context import (ReviewSource,_review_pattern,_hits,_NumericPattern,
    _NormalizedPattern,_ValidatedBodyPattern,_notify)
from ..measure.toolkit.matching import PhraseMatcher
from ..measure.toolkit.word_keys import word_key
from ..measure.toolkit.memes import clean_text,normalize_text
from .evidence import bulk_review
from .review_plan import ReviewPlan


@bulk_review
def build_review(snapshot,export,identity,*,should_stop=None,progress=None):
    source = ReviewSource(export,snapshot['provenance']['inputSettings'],identity=identity,
        should_stop=should_stop)
    store = source.evidence
    if store is None:
        return
    source.private_roster(snapshot['roster'])
    catalog = candidates(snapshot)
    prepared = ReviewPlan(snapshot)
    from .report_evidence import save_pattern
    plans,raw,normalized = {},defaultdict(set),defaultdict(set)
    patterns = []
    targets = {(row['domain'],row['word']) for row in catalog}
    targets.update(('meme',variant['text']) for row in catalog if row['domain']=='meme'
        for variant in row.get('variants',()) if isinstance(variant,dict) and isinstance(variant.get('text'),str))
    for domain,word in sorted(targets):
        for variant_only in (False,True) if domain == 'meme' else (False,):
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
            target = normalized if isinstance(pattern,_NormalizedPattern) else raw
            for term in terms:
                target[word_key(term)].add(key)
    raw_matcher,normalized_matcher = PhraseMatcher(raw),PhraseMatcher(normalized)
    try:
        if plans:
            for position,message in enumerate(source.messages):
                if position%256 == 0:
                    _notify(progress,should_stop,'evidence',scanned=position,total=len(source.messages))
                text = message.text or ''
                keys = set()
                for term in raw_matcher.matches(word_key(text)):
                    keys.update(raw[term])
                if normalized:
                    for term in normalized_matcher.matches(word_key(normalize_text(clean_text(text)))):
                        keys.update(normalized[term])
                for key in keys:
                    plan,pattern = plans[key],plans[key]['pattern']
                    if isinstance(pattern,_NormalizedPattern) and not pattern.accepts(message):
                        continue
                    if isinstance(pattern,_NumericPattern):
                        hits,embedded,owners = pattern.classify(message)
                        if not hits and not embedded:
                            continue
                        for label,count in (('independentMatches',len(hits)),('independentMessages',bool(hits)),
                            ('embeddedMatches',len(embedded)),('embeddedMessages',bool(embedded))):
                            plan['counts'][label] += count
                        for owner,count in owners.items():
                            related = plan['related'].setdefault(owner,dict(word=owner,count=pattern.expressions[owner]['count'],
                                embeddedMatches=0,embeddedMessages=0))
                            related['embeddedMatches'] += count
                            related['embeddedMessages'] += 1
                        plan['total'] += len(embedded)
                    else:
                        hits = _hits(text,pattern)
                        if not hits:
                            continue
                    plan['total'] += len(hits)
                    plan['messages'] += 1
                    plan['writer'].append(position,len(hits))
            for plan in plans.values():
                summary = dict(plan['counts'],exampleScope='independent-numeric',
                    relatedExpressions=sorted(plan['related'].values(),key=lambda row:(-row['embeddedMessages'],row['word']))) if isinstance(plan['pattern'],_NumericPattern) else {}
                plan['writer'].finish(plan['total'],plan['messages'],summary)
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
        raise
