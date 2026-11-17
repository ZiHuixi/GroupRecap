"""Exact persisted review indexes, including deep pages and cancellation."""
import pytest

from app.corpus import Corpus
from app.corpus.store import corpus_id,corpus_path
from app.corpus.snapshot import open_export,ScopedMessageSequence
from app.corpus.identity import identity_index
from app.view.text_review_context import ReviewSource,_terms_pattern,_search,ContextCancelled


def test_deep_examples_survive_restart_without_scanning_messages(tmp_path,monkeypatch):
    with Corpus(corpus_path(tmp_path,corpus_id('123','456')),account='123',group='456') as store:
        for start in range(0,10040,500):
            store.ingest(dict(msgId=str(2**70+n),msgSeq=str(n+1),msgTime=str(1700000000+n),
                peerUid='456',chatType=2,senderUin='123',sendNickName='成员',
                elements=[dict(textElement=dict(content='猫猫😀原文'+str(n)))]) for n in range(start,min(start+500,10040)))
        store.project()
        reference = store.freeze(0,2**53).as_dict()
    export = open_export(tmp_path,reference)
    source = ReviewSource(export,{},identity=identity_index(export))
    pattern = _terms_pattern('猫猫',{})
    total,messages,distinct,indices,summary = _search(source,pattern)
    assert (total,messages,distinct) == (10040,10040,10040)
    assert indices[10025:10040] == list(range(10025,10040))
    restarted = ReviewSource(open_export(tmp_path,reference),{},identity=identity_index(export))
    def forbidden(_):
        raise AssertionError('A persisted query must not scan messages')
    monkeypatch.setattr(ScopedMessageSequence,'__iter__',forbidden)
    again = _search(restarted,pattern)
    assert again[:3] == (total,messages,distinct)
    assert again[3][10025:10040] == list(range(10025,10040))


def test_cancelled_query_never_becomes_ready(tmp_path):
    with Corpus(corpus_path(tmp_path,corpus_id('123','456')),account='123',group='456') as store:
        store.ingest([dict(msgId='1',msgSeq='1',msgTime='1700000000',peerUid='456',chatType=2,
            senderUin='123',elements=[dict(textElement=dict(content='测试消息'))])])
        store.project()
        reference = store.freeze(0,2**53).as_dict()
    export = open_export(tmp_path,reference)
    source = ReviewSource(export,{},identity=identity_index(export))
    with pytest.raises(ContextCancelled):
        _search(source,_terms_pattern('测试',{}),should_stop=lambda:True)
    with source.evidence.connect() as db:
        assert db.execute('SELECT COUNT(*) FROM review_queries').fetchone()[0] == 0


def test_evidence_batch_resolves_only_incoming_positions(tmp_path):
    import sqlite3
    with Corpus(corpus_path(tmp_path,corpus_id('123','456')),account='123',group='456') as store:
        db = sqlite3.connect(':memory:')
        try:
            db.execute('ATTACH DATABASE ? AS corpus',(str(store.path),))
            db.execute('CREATE TEMP TABLE incoming(position INTEGER PRIMARY KEY,occurrences INTEGER)')
            plan = db.execute('''EXPLAIN QUERY PLAN SELECT i.position,i.occurrences,d.mvid,v.body_id
                FROM incoming i CROSS JOIN corpus.scoped_messages d ON d.ordinal=i.position
                CROSS JOIN corpus.message_versions v ON v.mvid=d.mvid WHERE d.scope_id=?''',(1,)).fetchall()
            details = [row[3] for row in plan]
            assert details[0]=='SCAN i'
            assert any('SEARCH d USING PRIMARY KEY (scope_id=? AND ordinal=?)' in row for row in details)
        finally:
            db.close()


@pytest.mark.parametrize('fail',[False,True])
def test_bulk_evidence_commits_complete_queries_and_rolls_back_interrupted_build(tmp_path,fail):
    from app.corpus.evidence import bulk_review
    with Corpus(corpus_path(tmp_path,corpus_id('123','456')),account='123',group='456') as store:
        store.ingest(dict(msgId=str(n+1),msgSeq=str(n+1),msgTime=str(1700000000+n),
            peerUid='456',chatType=2,senderUin='123',elements=[dict(textElement=dict(content='测试'+str(n)))])
            for n in range(300))
        store.project()
        reference = store.freeze(0,2**53).as_dict()
    export = open_export(tmp_path,reference)
    source = ReviewSource(export,{},identity=identity_index(export))
    prior = source.evidence.begin('published')
    prior.append(0,1)
    prior.finish(1,1,{})

    @bulk_review
    def build(snapshot,export,identity):
        writer = source.evidence.begin('new')
        for position in range(300):
            writer.append(position,1)
        writer.finish(300,300,{})
        if fail:
            raise InterruptedError()

    if fail:
        with pytest.raises(InterruptedError):
            build(None,None,None)
    else:
        build(None,None,None)
    restarted = ReviewSource(open_export(tmp_path,reference),{},identity=identity_index(export))
    assert restarted.evidence.get('published')[:3] == (1,1,1)
    result = restarted.evidence.get('new')
    if fail:
        assert result is None
        with restarted.evidence.connect() as db:
            assert db.execute('SELECT count(*) FROM review_queries').fetchone()[0] == 1
    else:
        assert result[:3] == (300,300,300)
        assert result[3][295:] == list(range(295,300))
