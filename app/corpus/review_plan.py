"""Index an immutable report once while preparing all private review queries."""
from collections import defaultdict
import hashlib

from ..measure.datasets.culture import expression_variants
from ..view.text_review_context import _accepted_expressions, _ExpressionCoverage, settings_json


class ReviewPlan:
    def __init__(self, snapshot):
        self.variants = defaultdict(set)
        self.long_sources = {}
        self.bodies = {}
        self.numeric = None
        self.snapshot = snapshot
        sources = {'A1', 'A2', 'shared', 'family'}

        def spellings(row):
            text = row.get('text') or row.get('word') or row.get('_key')
            return {v['text'] for v in expression_variants(row, text=text)}

        for item, outputs in snapshot.get('measures', {}).items():
            if not item.startswith('meme.'):
                continue
            for measure in outputs.values():
                rows = [dict(cell.get('x') or {}, _key=key) for key, cell in measure.get('rows', {}).items()]
                facts = measure.get('facts', {})
                pools = [*facts.get('allCandidates', ()), *facts.get('suppressedCandidates', ())]
                for row in (*rows, *pools):
                    name = (row.get('text') or row.get('word') or row['_key']) if '_key' in row else row.get('text')
                    self.variants[name].update(spellings(row))
                for family in facts.get('families', ()):
                    terms = {v['text'] for v in family.get('members', ()) if isinstance(v.get('text'), str)}
                    if owner := family.get('candidateText'):
                        self.variants[owner].update(terms)

        # Scope priority is hot before stats, rows before candidate pools.
        for item in ('meme.hot', 'meme.stats'):
            for measure in snapshot.get('measures', {}).get(item, {}).values():
                rows = [dict(cell.get('x') or {}, _key=key) for key, cell in measure.get('rows', {}).items()]
                facts = measure.get('facts', {})
                for row in (*rows, *facts.get('allCandidates', ()), *facts.get('suppressedCandidates', ())):
                    if row.get('source') in sources or row.get('supportScope') == 'validated_bodies':
                        terms = spellings(row) | {row.get('text')}
                        if '_key' in row:
                            terms.add(row.get('word') or row['_key'])
                        for term in terms:
                            self.long_sources.setdefault(term, item)
                for family in facts.get('families', ()):
                    terms = {v.get('text') for v in family.get('members', ())}
                    terms.add(family.get('candidateText'))
                    for term in terms:
                        self.long_sources.setdefault(term, item)
                # Validated bodies have a different priority: pool before rows.
                for row in (*facts.get('allCandidates', ()), *rows):
                    if row.get('supportScope') != 'validated_bodies':
                        continue
                    bodies = {term for term in spellings(row) if term}
                    name = (row.get('text') or row.get('word') or row['_key']) if '_key' in row else row.get('text')
                    for variant_only in (False, True):
                        self.bodies.setdefault((item, name, variant_only),
                            {name} if variant_only and name in bodies else bodies)
                        for term in bodies:
                            self.bodies.setdefault((item, term, variant_only), {term})

    def numeric_context(self):
        if self.numeric is None:
            expressions = _accepted_expressions(self.snapshot)
            params = {item: self.snapshot.get('params', {}).get(item, {}) for item in ('meme.hot', 'meme.stats')}
            signature = hashlib.sha256(settings_json(dict(expressions=expressions, params=params)).encode()).hexdigest()
            self.numeric = {row['word']:row for row in expressions}, signature, _ExpressionCoverage(expressions, params)
        return self.numeric
