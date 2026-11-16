"""Published run reachability protects private evidence from cache collection."""
from app.corpus.maintenance import prune_evidence
from app.corpus.evidence import EvidenceStore
from app.corpus.identity import identity_index
from app.corpus.snapshot import open_export
from app.corpus.store import Corpus,corpus_id,corpus_path
from app.view.text_review_context import ReviewSource,_terms_pattern,_search
from tests.test_corpus import raw


def test_evidence_gc_preserves_published_queries_and_cascades_abandoned_hits(tmp_path):
    root = tmp_path/'napcat'
    with Corpus(corpus_path(root,corpus_id('123','456')),account='123',group='456') as corpus:
        corpus.ingest([raw(1,'保留原文，删除其他缓存')])
        corpus.project()
        dataset = corpus.freeze(0,2**53).as_dict()
    export = open_export(root,dataset)
    source = ReviewSource(export,{},identity=identity_index(export))
    store = source.evidence
    keep,orphan = _terms_pattern('保留',{}),_terms_pattern('删除',{})
    assert _search(source,keep)[0]==1 and _search(source,orphan)[0]==1
    reports = tmp_path/'analyses'
    reports.mkdir()
    (reports/'ready.json').write_text('{}',encoding='utf-8')
    with store.connect() as db:
        db.executemany('INSERT INTO review_query_pins VALUES(?,?)',[('ready',store.key(keep.pattern)),('abandoned',store.key(orphan.pattern))])
        db.executemany('INSERT INTO review_patterns VALUES(?,?,?,?,?,?)',[(ident,'word','text',0,'{}','{}') for ident in ('ready','abandoned')])
    assert prune_evidence(store.path,tmp_path)==1
    assert store.get(keep.pattern) is not None
    assert store.get(orphan.pattern) is None
    with store.connect() as db:
        assert db.execute('SELECT count(*) FROM review_matches').fetchone()[0]==1
