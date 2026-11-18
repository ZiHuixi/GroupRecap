"""Review score reuse never reuses a message's identity, version or position."""
from types import SimpleNamespace
import json

import pytest

from app.corpus import Corpus
from app.corpus.identity import identity_index
from app.corpus.review_build import _ReviewCache,_score_message,build_review
from app.corpus.snapshot import open_export
from app.corpus.store import corpus_id,corpus_path
from app.measure.toolkit.matching import PhraseMatcher
from app.measure.toolkit.memes import clean_text,normalize_text,_is_pure_text
from app.view.text_review import candidates
from app.view.text_review_context import (
    ReviewSource,_ExpressionCoverage,_NumericPattern,_NormalizedPattern,
    _ValidatedBodyPattern,_terms_pattern,_review_pattern,_search,_hits,
)


def pattern_fixture():
    expressions = [dict(word='456研讨会今天开始',terms=['456研讨会今天开始'],count=20,
        item='meme.stats',supportScope=None,long=True)]
    coverage = _ExpressionCoverage(expressions,{'meme.stats':{}})
    return {
        'raw':dict(pattern=_terms_pattern('cat',{},ascii_casefold=True)),
        'long':dict(pattern=_NormalizedPattern({'456研讨会今天开始'},{})),
        'bodies':dict(pattern=_ValidatedBodyPattern({'456研讨会今天开始'})),
        'numeric':dict(pattern=_NumericPattern('456',expressions,coverage,'scope-test')),
    }


@pytest.mark.parametrize('text',[
    '456研讨会今天开始','【456】研讨会，今天开始',
    '独立456然后456研讨会今天开始','456研讨会今天开始'+'文'*301,
    'https://example.com/456 456研讨会今天开始','cat CAT scatter cat2',
    '1456 abc456','https://example.com/cat','没有查询词','',
])
@pytest.mark.parametrize('image_count',[0,1])
def test_compact_scores_match_independent_pattern_scans(text,image_count):
    plans = pattern_fixture()
    raw = {'cat':{'raw'},'456':{'numeric'}}
    normalized = {'456研讨会今天开始':{'long'}}
    bodies = {'456研讨会今天开始':{'bodies'}}
    message = SimpleNamespace(text=text,image_count=image_count)
    actual = {key:(count,embedded,dict(owners)) for key,count,embedded,owners in
        _score_message(message,plans,raw,PhraseMatcher(raw),normalized,PhraseMatcher(normalized),bodies)}
    expected = {}
    for key,plan in plans.items():
        pattern = plan['pattern']
        if isinstance(pattern,_NormalizedPattern) and not pattern.accepts(message):
            continue
        if isinstance(pattern,_NumericPattern):
            hits,embedded,owners = pattern.classify(message)
            if hits or embedded:
                expected[key] = len(hits),len(embedded),owners
        else:
            hits = _hits(text,pattern)
            if hits:
                expected[key] = len(hits),0,{}
    assert actual == expected


def test_score_cache_separates_pure_scope_and_bounds_storage():
    cache = _ReviewCache(budget=4096,entries=2)
    cache.put((1,True),'text',(('long',1,0,()),))
    cache.put((1,False),'text',())
    assert cache.get((1,True),'text') == (('long',1,0,()),)
    assert cache.get((1,False),'text') == ()
    cache.put((2,True),'other',())
    assert len(cache.values) == 2 and (1,True) not in cache.values
    large = '文'*16385
    cache.put((3,True),large,())
    assert cache.get((3,True),large) is None and (3,True) not in cache.values
    assert cache.bytes<=cache.budget
    small = _ReviewCache(budget=600)
    small.put(('fallback',True),'fallback',(('raw',1,0,()),))
    assert not small.values


@pytest.mark.parametrize('memory_gib,expected_mib',[(3,96),(4,128),(6,128)])
def test_score_cache_budget_tracks_the_frozen_execution_budget(memory_gib,expected_mib):
    from app.infra.analysis_execution import execution_scope
    with execution_scope({'maxWorkers':1,'maxMemoryGiB':memory_gib}):
        cache = _ReviewCache()
    assert cache.budget == expected_mib * 1024**2
    assert cache.limit == cache.budget//512


def test_score_cache_replacement_and_operational_counts_are_bounded_and_private():
    cache = _ReviewCache(budget=4096,entries=2)
    scores = (('private-pattern-key',1,0,()),)
    cache.put(('private-body',True),'private text',scores)
    before = cache.bytes
    cache.put(('private-body',True),'private text',scores)
    assert cache.bytes == before
    assert cache.get(('private-body',True),'private text') == scores
    assert cache.get(('other-body',True),'private text') is None
    cache.put(('other-body',True),'private text',scores)
    cache.put(('third-body',True),'private text',scores)
    cache.put(('large-body',True),'文'*16385,())
    stats = cache.statistics()
    assert stats['hits'] == stats['misses'] == stats['evictions'] == stats['skippedWrites'] == 1
    assert stats['entries'] == 2 and stats['peakChargeBytes'] <= cache.budget
    assert 'private' not in json.dumps(stats)


def test_whole_body_lookup_does_not_use_substring_prefilter():
    plans = {'body':dict(pattern=_ValidatedBodyPattern({'完整原句abc'}))}
    class ForbiddenMatcher:
        def matches(self,text):
            raise AssertionError('Whole-body terms must not use the substring matcher')
    raw = PhraseMatcher(())
    body = {'完整原句abc':{'body'}}
    found = _score_message(SimpleNamespace(text='【完整】原句ＡＢＣ！'),plans,{},raw,{},ForbiddenMatcher(),body)
    assert found == (('body',1,0,()),)
    absent = _score_message(SimpleNamespace(text='前缀完整原句ABC'),plans,{},raw,{},ForbiddenMatcher(),body)
    assert absent == ()


@pytest.mark.parametrize('resolved_ids',[True,False])
@pytest.mark.parametrize('cache_budget',[1,96*1024**2])
def test_repeated_bodies_keep_every_version_and_match_across_batches(tmp_path,monkeypatch,resolved_ids,cache_budget):
    from app.corpus import review_build
    lines = ['456研讨会今天开始','独立456然后456研讨会今天开始',
        'https://example.com/456 456研讨会今天开始','456 789',
        'cat CAT scatter cat2 https://example.com/cat','没有查询词',
        '😀小甲发布《星河》 第１期 ＡＢＣ！','【456】研讨会，今天开始']
    def raw(index,sender=None):
        elements = [dict(textElement=dict(content=lines[index%len(lines)]))]
        if index%3==0:
            elements.append(dict(picElement=dict(fileName='synthetic.jpg')))
        return dict(msgId=str(index+1),msgSeq=str(index+1),msgTime=str(1700000000+index),
            peerUid='456',chatType=2,senderUin=sender or ('123' if index%2 else '789'),elements=elements)
    with Corpus(corpus_path(tmp_path,corpus_id('123','456')),account='123',group='456') as corpus:
        corpus.ingest(raw(index) for index in range(1080))
        corpus.project()
        before = corpus.db.execute('SELECT count(*) FROM message_versions').fetchone()[0]
        corpus.ingest([raw(0,sender='123')])
        corpus.project()
        assert corpus.db.execute('SELECT count(*) FROM message_versions').fetchone()[0] > before
        reference = corpus.freeze(0,2**53).as_dict()
    export = open_export(tmp_path,reference)
    identity = identity_index(export)
    source = ReviewSource(export,{},identity=identity)
    memory = ReviewSource(SimpleNamespace(messages=tuple(export.messages),chat_info=export.chat_info),{},identity=identity)
    long_word = normalize_text(clean_text(lines[6]))
    snapshot = dict(analysisId='cached-bulk',privacy={'hide':[]},roster=[],params={'meme.stats':{}},
        provenance={'inputSettings':{}},measures={
            'word.cloud':{'main':{'rows':{'cat':{'v':1}}}},
            'meme.stats':{'main':{'facts':{'allCandidates':[
                dict(text='456',source='short',count=1),dict(text='789',source='short',count=1),
                dict(text='456研讨会今天开始',source='A1',count=4),
                dict(text=long_word,source='A2',count=3),
                dict(text='研讨会',source='A2',count=2,supportScope='validated_bodies',
                    variants=[dict(text='456研讨会今天开始')]),
            ]}}}})
    targets = {(row['domain'],row['word']) for row in candidates(snapshot)}
    targets.add(('meme','456研讨会今天开始'))
    expected = {}
    for domain,word in sorted(targets):
        for variant in (False,True) if domain=='meme' else (False,):
            pattern,_ = _review_pattern(snapshot,memory,word,domain,variant)
            result = _search(memory,pattern)
            expected[pattern.pattern] = (pattern,(*result[:3],list(result[3]),result[4]))
    scored = []
    score = review_build._score_message
    def observe(message,*args):
        scored.append((message.text,_is_pure_text(message)))
        return score(message,*args)
    monkeypatch.setattr(review_build,'_score_message',observe)
    cache_type = review_build._ReviewCache
    monkeypatch.setattr(review_build,'_ReviewCache',lambda:cache_type(budget=cache_budget))
    if not resolved_ids:
        monkeypatch.setattr(review_build, 'MessageSequence', type('LegacyOnly', (), {}))
    from app.infra.performance import recording
    log = tmp_path/'review-cache.performance.jsonl'
    with recording(log):
        build_review(snapshot,export,identity)
    statistics = next(row for row in map(json.loads,log.read_text().splitlines())
        if row['event']=='reviewScoreCache')
    if not resolved_ids:
        assert statistics['hits'] + statistics['misses'] == len(source.messages)
    if resolved_ids:
        assert statistics['hits'] == statistics['misses'] == 0
        assert len(scored) == len(set(scored)) < len(source.messages)
    elif cache_budget == 1:
        assert len(scored) == len(source.messages) and statistics['hits'] == 0
    else:
        assert len(scored) == len(set(scored)) < len(source.messages)
        assert statistics['hits'] > 0 and statistics['evictions'] == 0
    with source.evidence.connect() as db:
        scope = list(source.messages._projected_rows('v.mvid,v.body_id'))
        for signature,(pattern,wanted) in expected.items():
            result = source.evidence.get(signature)
            assert (*result[:3],list(result[3]),result[4]) == wanted
            query = db.execute('SELECT query_id FROM review_queries WHERE signature=?',
                (source.evidence.key(signature),)).fetchone()[0]
            matched = []
            for position,message in enumerate(memory.messages):
                if isinstance(pattern,_NormalizedPattern) and not pattern.accepts(message):
                    continue
                if isinstance(pattern,_NumericPattern):
                    hits,embedded,_ = pattern.classify(message)
                    if not hits and not embedded:
                        continue
                else:
                    hits = _hits(message.text or '',pattern)
                    if not hits:
                        continue
                matched.append((position,scope[position]['mvid'],len(hits)))
            from app.corpus.evidence import match_rows
            actual = match_rows(db, query).fetchall()
            assert actual == matched
        assert max(value[1][1] for value in expected.values())>256
