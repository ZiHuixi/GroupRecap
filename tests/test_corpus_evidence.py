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
