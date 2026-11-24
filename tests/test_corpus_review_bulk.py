"""Bulk publication preserves the independent interactive evidence oracle."""
from types import SimpleNamespace

import pytest

from app.corpus import Corpus
from app.corpus.identity import identity_index
from app.corpus.review_build import build_review
from app.corpus.snapshot import open_export
from app.corpus.store import corpus_id,corpus_path
from app.measure.toolkit.memes import clean_text,normalize_text
from app.view.text_review import candidates
from app.view.text_review_context import (
    ReviewSource,_NormalizedPattern,_ValidatedBodyPattern,_review_pattern,_search,
)


@pytest.mark.parametrize('text',[
    '😀小甲发布《星河》 第１期 ＡＢＣ！',
    '小甲发布星河第1期abc小甲发布星河第1期abc',
    'https://example.com/a 小甲发布星河第1期abc',
    'e\u0301 ﬃ 第１期，小甲发布星河',
    '短句', '背景'*180,
])
def test_count_only_normalized_path_matches_source_highlights(text):
    normalized = normalize_text(clean_text(text))
    for pattern in (
        _NormalizedPattern({'小甲发布星河','发布星河','第1期abc'},{}),
        _NormalizedPattern({normalized},{'memes.min_len':1,'memes.doc_cap':1000}),
        _ValidatedBodyPattern({normalized}),
    ):
        assert pattern.count(normalized) == len(pattern.hits(text))


def test_complete_bulk_catalog_matches_independent_scans_across_batches(tmp_path):
    lines = ['456研讨会今天开始','独立456然后456研讨会今天开始','456','1456','abc456',
        'https://example.com/456','【456】研讨会，今天开始','456读书会 456',
        '789研讨会今天开始','cat CAT scatter cat2 K K ı I',
        'https://example.com/cat cat','😀小甲发布《星河》 第１期 ＡＢＣ！',
        '小乙发布《星河》 第２期 abc！','456研讨会今天开始'+'文'*301]
    with Corpus(corpus_path(tmp_path,corpus_id('123','456')),account='123',group='456') as corpus:
        for n in range(620):
            elements = [dict(textElement=dict(content=lines[n%len(lines)]))]
            if n%19 == 0:
                elements.append(dict(picElement=dict(fileName='synthetic.jpg')))
            corpus.ingest([dict(msgId=str(n+1),msgSeq=str(n+1),msgTime=str(1700000000+n),
                peerUid='456',chatType=2,senderUin='123',elements=elements)])
        corpus.project()
        reference = corpus.freeze(0,2**53).as_dict()
    export = open_export(tmp_path,reference)
    identity = identity_index(export)
    original = ReviewSource(SimpleNamespace(messages=tuple(export.messages),chat_info=export.chat_info),{},identity=identity)
    first,second = (normalize_text(clean_text(lines[index])) for index in (11,12))
    snapshot = dict(analysisId='bulk-test',privacy={'hide':[]},roster=[],params={'meme.stats':{}},
        provenance={'inputSettings':{}},measures={
            'word.cloud':{'main':{'rows':{word:{'v':1} for word in ('cat','K','I','456词语表达')}}},
            'meme.stats':{'main':{'facts':{'allCandidates':[
                dict(text='456',source='short',count=1),
                dict(text='789',source='short',count=1),
                dict(text='456研讨会今天开始',source='family',count=4,
                    variants=[dict(text='456研讨会今天开始'),dict(text='789研讨会今天开始')]),
                dict(text='456读书会',source='short',count=1),
                dict(text=first,source='A1',count=2,variants=[dict(text=first),dict(text=second)]),
                dict(text='研讨会',source='A2',count=2,supportScope='validated_bodies',
                    variants=[dict(text='456研讨会今天开始')]),
            ]}}}})
    targets = {(row['domain'],row['word']) for row in candidates(snapshot)}
    targets.update(('meme',value) for value in (first,second,'789研讨会今天开始'))
    expected = {}
    for domain,word in sorted(targets):
        for variant in (False,True) if domain=='meme' else (False,):
            pattern,_ = _review_pattern(snapshot,original,word,domain,variant)
            found = _search(original,pattern)
            expected[pattern.pattern] = (*found[:3],list(found[3]),found[4])
    build_review(snapshot,export,identity)
    persisted = ReviewSource(export,{},identity=identity)
    for pattern,wanted in expected.items():
        found = persisted.evidence.get(pattern)
        assert found is not None
        assert (*found[:3],list(found[3]),found[4]) == wanted
    # Repeated publication must reuse exact signatures and preserve deep pages.
    build_review(snapshot,export,identity)
    with persisted.evidence.connect() as db:
        assert db.execute('SELECT count(*) FROM review_queries').fetchone()[0] == len(expected)


@pytest.mark.parametrize('source', ['shared', 'family'])
def test_legacy_normalized_context_distinguishes_whole_message_samples_from_variants(tmp_path, source):
    import json
    from copy import deepcopy

    from app.corpus.report_evidence import publish_projection, save_pattern
    from app.corpus.review_plan import ReviewPlan
    from app.view.text_review_context import context

    core = '荒野大镖客'
    sentence = '讨论荒野大镖客然后再玩荒野大镖客'
    lines = [sentence, sentence, core + '２很好玩', '今天聊别的']
    with Corpus(corpus_path(tmp_path, corpus_id('123', '456')), account='123', group='456') as corpus:
        corpus.ingest([dict(msgId=str(i), msgSeq=str(i), msgTime=str(1700000000+i),
            peerUid='456', chatType=2, senderUin='123', elements=[dict(textElement=dict(content=text))])
            for i, text in enumerate(lines, 1)])
        corpus.project()
        reference = corpus.freeze(0, 2**53).as_dict()
    export = open_export(tmp_path, reference)
    evidence = ReviewSource(export, {}, identity=identity_index(export))
    row = dict(text=core, source=source, count=3,
               variants=[dict(text=core, count=1), dict(text=sentence, count=2)])
    snapshot = dict(analysisId='legacy-highlight', roster=[], privacy={'hide': []}, params={},
        provenance={'inputSettings': {}}, measures={'meme.stats': {'main': {'facts': {'allCandidates': [row]}}}})
    old = _NormalizedPattern({core, sentence}, {})
    assert _search(evidence, old)[:3] == (3, 3, 2)
    with evidence.evidence.connect() as db:
        save_pattern(db, snapshot['analysisId'], 'meme', core, False, old, {}, snapshot)
        spec = json.loads(db.execute('SELECT spec FROM review_patterns').fetchone()[0])
        del spec['expressionVariants']
        db.execute('UPDATE review_patterns SET spec=?', (json.dumps(spec),))
    published = deepcopy(snapshot)
    publish_projection(evidence.evidence, snapshot, published)
    header = {key: value for key, value in published.items() if key != 'measures'}

    # A corrected lookup must reuse the old matching positions, not run a
    # new full-corpus scan. Duplicated messages still contribute separately.
    class IndexedOnly:
        def __len__(self):
            return len(evidence.evidence.messages)

        def __getitem__(self, index):
            assert index < 3
            return evidence.evidence.messages[index]

        def __iter__(self):
            pytest.fail('existing message membership should be reused')

    evidence.private_roster()
    evidence.messages = IndexedOnly()
    result = context(header, evidence, core, domain='meme', load_snapshot=lambda: deepcopy(published))
    assert result['matchedMessages'] == 3
    assert [example['text'] for example in result['examples']] == [lines[0], lines[2]]
    first = result['examples'][0]
    marked = [first['text'][span['start']:span['end']] for span in first['highlights']]
    if source == 'shared':
        assert marked == [core, core]
        assert result['totalMatches'] == 5
    else:
        assert marked == [sentence]
        assert result['totalMatches'] == 3
    for prepared in (None, ReviewPlan(snapshot)):
        pattern, _ = _review_pattern(snapshot, evidence, core, 'meme', prepared=prepared)
        assert pattern.terms == ({core} if source == 'shared' else {core, sentence})
