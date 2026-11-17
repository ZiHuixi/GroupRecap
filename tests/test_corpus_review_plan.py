"""Bulk query preparation must preserve report scope and numeric ownership."""
from collections import OrderedDict
import json
from pathlib import Path
import random
from types import SimpleNamespace

import pytest

from app.corpus.review_plan import ReviewPlan
from app.view.text_review_context import (_review_pattern, _variants,
    _long_candidate_source, _validated_body_terms, _NumericPattern)


def varied_report():
    rng = random.Random(429)
    report = {'measures': {}, 'params': {}}
    for item in ('meme.shortStats', 'meme.stats', 'meme.hot'):
        outputs = report['measures'][item] = {}
        for number in range(2):
            rows = []
            for index in range(25):
                name = rng.choice(['共同表达', '另一表达', '123', '独立原句', '前缀123表达'])
                rows.append(dict(text=name, count=index+1,
                    source=rng.choice(['A1', 'shared', 'short', 'group']),
                    supportScope=rng.choice(['validated_bodies', None]),
                    variants=[dict(text=rng.choice(['共同表达', '完整原句', '原句变体', '另一表达']))]))
            outputs[str(number)] = dict(subject='group',
                rows={str(index): dict(v=row['count'],x=row) for index,row in enumerate(rows[:5])},
                facts=dict(allCandidates=rows[5:18],suppressedCandidates=rows[18:],
                    families=[dict(id='family',count=10,members=[dict(text='家族甲',count=7),dict(text='家族乙',count=3)])]))
    return report


@pytest.mark.parametrize('snapshot', [varied_report(), json.loads(Path('templates/_toolkit/dataset/analysis.json').read_text(encoding='utf-8'))])
def test_bulk_plan_matches_individual_query_semantics(snapshot):
    prepared = ReviewPlan(snapshot)
    source = SimpleNamespace(preprocessing=SimpleNamespace(input_settings={}),_numeric_patterns=OrderedDict())
    words = {'未出现', '123', '999', '家族甲', '家族乙', '完整原句', '原句变体', '独立原句'}
    words.update(term for term in prepared.variants if isinstance(term,str))
    words.update(term for term in prepared.long_sources if isinstance(term,str))
    for word in words:
        assert prepared.variants.get(word,set()) == _variants(snapshot,word)
        assert prepared.long_sources.get(word) == _long_candidate_source(snapshot,word)
        for variant in (False,True):
            for item in ('meme.hot','meme.stats'):
                assert prepared.bodies.get((item,word,variant)) == _validated_body_terms(snapshot,word,item,variant_only=variant)
            for domain in ('word','meme'):
                original,scope = _review_pattern(snapshot,source,word,domain,variant)
                indexed,indexed_scope = _review_pattern(snapshot,source,word,domain,variant,prepared=prepared)
                assert type(indexed) is type(original)
                assert indexed_scope == scope
                assert indexed.pattern == original.pattern
                if isinstance(indexed,_NumericPattern):
                    assert indexed.expressions == original.expressions
