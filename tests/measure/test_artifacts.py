"""Restart-safe sources, bounded rows and exact output parity on synthetic history."""
from types import MappingProxyType

import pytest

from app.corpus import Corpus
from app.corpus.store import corpus_id,corpus_path
from app.corpus.snapshot import ScopedMessageSequence
from app.measure.artifacts import ArtifactStore,PagedSequence
from app.api.analysis import _corpus_session


def test_paged_rows_random_reverse_and_restart(tmp_path):
    store = ArtifactStore(tmp_path / 'derived')
    expected = [(n,'文本😀'+str(n),('词语',n)) for n in range(10000)]
    rows = store.rows('signature','tokens',iter(expected))
    assert isinstance(rows,PagedSequence)
    assert list(rows) == expected
    assert rows[-1] == expected[-1] and rows[73:80] == expected[73:80]
    assert rows[::-100] == expected[::-100]
    store.save('source',MappingProxyType(dict(rows=rows,total=len(rows))))
    loaded,charge = ArtifactStore(store.root).load('source')
    assert isinstance(loaded,MappingProxyType)
    assert list(loaded['rows']) == expected and charge > 0
    with pytest.raises(TypeError):
        loaded['total'] = 1


def test_integer_evidence_namespaces_share_one_file_and_survive_restart(tmp_path):
    from app.measure.artifacts import IndexedMapping,close_readers,ArtifactCorruption
    import sqlite3
    store = ArtifactStore(tmp_path)
    evidence = {str(n):store.positions('shared',[(0,((n,n+2),)),(100,((n+3,n+5),))]) for n in range(100)}
    assert len(list(tmp_path.glob('*.positions.sqlite3'))) == 1
    store.save('source',evidence)
    close_readers()

    loaded,_ = ArtifactStore(tmp_path).load('source')
    for n in range(100):
        rows = loaded[str(n)]
        assert isinstance(rows,IndexedMapping)
        assert len(rows)==2 and list(rows)==[0,100]
        assert dict(rows.items()) == {0:((n,n+2),),100:((n+3,n+5),)}
    rows = loaded['0']
    close_readers()
    with sqlite3.connect(rows.path) as db:
        db.execute('UPDATE positions SET value=? WHERE namespace=?',(b'corrupt',rows.namespace))
    db.close()
    with pytest.raises(ArtifactCorruption):
        rows[0]
    assert not rows.path.exists()


def test_namespace_metadata_reads_shared_file_once_and_rejects_deleted_namespace(tmp_path, monkeypatch):
    import sqlite3
    import app.measure.artifacts as artifacts
    store = ArtifactStore(tmp_path)
    evidence = {str(n): store.positions('shared', [(n, ((n, n + 1),))]) for n in range(40)}
    store.save('source', evidence)
    artifacts.close_readers()
    original = sqlite3.connect
    connections = []
    def connect(*args, **kwargs):
        connections.append(args[0])
        return original(*args, **kwargs)
    monkeypatch.setattr(sqlite3, 'connect', connect)
    restored, _charge = store.load('source')
    assert len(connections) == 1
    assert all(len(rows) == 1 for rows in restored.values())
    rows = restored['0']
    with original(rows.path) as db:
        db.execute('DELETE FROM namespaces WHERE namespace=?', (rows.namespace,))
    db.close()
    with pytest.raises(artifacts.ArtifactCorruption):
        artifacts.IndexedMapping(rows.path, rows.namespace)
    assert not rows.path.exists()


def test_individually_indexed_documents_preserve_order_slices_and_restart(tmp_path):
    from app.measure.artifacts import IndexedSequence,ColumnSequence,close_readers
    from app.measure.toolkit.memes import _Doc
    store = ArtifactStore(tmp_path)
    expected = [(_Doc(norm='合成文档'+str(n),sender=str(n%4),ts=n,source_index=n),('测试',str(n))) for n in range(1000)]
    rows = store.indexed_rows('sig','documents',iter(expected))
    assert isinstance(rows,IndexedSequence)
    assert list(rows)==expected
    assert rows[997]==expected[997] and rows[-1]==expected[-1]
    assert rows[10:50:3]==expected[10:50:3]
    with pytest.raises(IndexError): rows[len(rows)]
    store.save('indexed-source',ColumnSequence(rows,0))
    close_readers()
    loaded,_ = ArtifactStore(tmp_path).load('indexed-source')
    assert list(loaded)==[row[0] for row in expected]


def test_external_cooccurrence_matches_all_personal_pairs_and_empty_people(tmp_path):
    from app.measure.artifacts import CURRENT_BUILD
    from app.measure.metric_language import cooccurrence
    from types import SimpleNamespace
    from collections.abc import Mapping,Sequence
    words = tuple('项目'+str(n) for n in range(110))
    data = SimpleNamespace(rows=[('p',1,'',words),('q',2,'',('AI','工具')),
        ('empty',3,'',()),('p',4,'',words)],word_labels={'ai':'AI'})
    frequencies = [(word,2) for word in words]+[('AI',1),('工具',1)]
    def plain(value):
        if isinstance(value,Mapping): return {key:plain(row) for key,row in value.items()}
        if isinstance(value,Sequence) and not isinstance(value,(str,bytes)): return [plain(row) for row in value]
        return value
    expected = cooccurrence(data,frequencies=frequencies,top=5)
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store,'cooccurrence-parity'))
    try:
        actual = cooccurrence(data,frequencies=frequencies,top=5)
        assert plain(actual)==plain(expected)
        assert len(actual[4]['p'])==5995
        assert not actual[4]['empty']
        assert not list(tmp_path.glob('*.tmp'))
        store.save('cooccurrence',actual)
    finally:
        CURRENT_BUILD.reset(token)
    restored,_ = ArtifactStore(tmp_path).load('cooccurrence')
    assert plain(restored)==plain(expected)


def test_cancelled_rows_never_publish_and_corrupt_cache_rebuilds(tmp_path):
    store = ArtifactStore(tmp_path,should_stop=lambda:True)
    with pytest.raises(InterruptedError):
        store.rows('sig','rows',range(100))
    assert not list(tmp_path.iterdir())
    store.should_stop = lambda:False
    store.save('sig',{'count':3})
    target = next(tmp_path.glob('*.source.zst'))
    target.write_bytes(b'partial')
    assert store.load('sig') is None
    assert not target.exists()


def test_large_frozen_mappings_and_vectors_reload_without_key_or_type_changes(tmp_path):
    from app.measure.artifacts import CURRENT_BUILD,PagedMapping
    from app.measure.datasets.frozen import freeze
    store = ArtifactStore(tmp_path)
    store.freeze_counter = 0
    token = CURRENT_BUILD.set((store,'aggregate'))
    try:
        expected = {n:dict(count=n,values=[n,n+1]) for n in range(5000)}
        mapping = freeze(expected)
        vector = freeze(list(range(6000)))
        assert isinstance(mapping,PagedMapping) and isinstance(vector,PagedSequence)
        assert mapping[4999]['values'] == (4999,5000)
        assert list(mapping) == list(expected)
        assert vector[-1] == 5999
        store.save('aggregate',(mapping,vector))
        loaded,_ = store.load('aggregate')
        assert loaded[0][42]['count'] == 42 and loaded[1][4000:4003] == [4000,4001,4002]
    finally:
        CURRENT_BUILD.reset(token)


def test_all_outputs_survive_source_restart_and_scope_reuse(tmp_path):
    root = tmp_path / 'napcat'
    with Corpus(corpus_path(root,corpus_id('123','456')),account='123',group='456') as corpus:
        records = []
        for n in range(80):
            text = ('测试成员今天又开始复读了','这个功能真的可以使用','好耶233好耶','Hello TEST','', '好耶233')[n%6]
            records.append(dict(msgId=str(2**70+n),msgSeq=str(n+1),msgTime=str(1700000000+n*3600),
                peerUid='456',chatType=2,senderUin=str(123+n%5),senderUid='u_'+str(n%5),sendNickName='成员'+str(n%5),
                elements=[dict(textElement=dict(content=text))] if text else [dict(picElement=dict(md5HexStr='a'*32,picWidth=16,picHeight=16))]))
        corpus.ingest(records)
        corpus.project()
        dataset = corpus.freeze(0,2**53,'合成群').as_dict()
    first = _corpus_session(root,dataset,{})
    one = first.run('first')
    assert not first.engine.errors,repr(first.engine.errors)
    assert isinstance(first.preprocessing.messages({},{}).kept,ScopedMessageSequence)
    second = _corpus_session(root,dataset,{})
    two = second.run('second')
    assert not second.engine.errors,repr(second.engine.errors)
    for field in ('group','roster','params','results','measures'):
        assert two[field] == one[field],field
    assert second.preprocessing.artifacts.hits > 10
    assert second.preprocessing.messages({},{}).stats.as_dict() == first.preprocessing.messages({},{}).stats.as_dict()


def test_corrupt_page_is_discarded_and_a_retry_rebuilds_it(tmp_path):
    import sqlite3
    from app.measure.artifacts import ArtifactCorruption,close_readers
    store = ArtifactStore(tmp_path)
    rows = store.rows('corrupt-page','rows',range(100))
    with sqlite3.connect(rows.path) as db:
        db.execute('UPDATE pages SET payload=?',(b'not-zstd',))
    db.close()
    with pytest.raises(ArtifactCorruption):
        rows[0]
    assert not rows.path.exists()
    rebuilt = store.rows('corrupt-page','rows',range(100))
    assert list(rebuilt) == list(range(100))
    close_readers()


def test_idle_cache_eviction_preserves_identity_and_published_evidence(tmp_path):
    from app.measure.artifacts import trim_cache,close_readers
    root = tmp_path/'derived'
    store = ArtifactStore(root)
    rows = store.rows('sig','rows',range(100))
    assert rows[99] == 99  # Populate the bounded read handle pool.
    identity = tmp_path/'identity/index'
    identity.parent.mkdir()
    identity.write_bytes(b'private-frozen-identity')
    evidence = tmp_path/'evidence.sqlite3'
    evidence.write_bytes(b'published-evidence')
    assert trim_cache(root,max_bytes=1)>0
    assert not list(root.iterdir())
    assert identity.read_bytes()==b'private-frozen-identity'
    assert evidence.read_bytes()==b'published-evidence'
    close_readers()


def test_disk_phrase_working_sets_preserve_overlaps_and_ownership(tmp_path):
    from app.measure.artifacts import CURRENT_BUILD
    from app.measure.toolkit.memes import _Doc,_collect,_expression_ownership,MemeOptions
    from app.measure.toolkit.matching import PhraseMatcher
    assert list(PhraseMatcher(['哈哈','哈哈哈']).spans('哈哈哈')) == [
        ('哈哈',0,2),('哈哈哈',0,3),('哈哈',1,3)]
    docs = [_Doc(norm=text,sender=str(index%4),ts=1700000000000+index*86400000,
                 source_index=index)
            for index,text in enumerate(['今天又是美好的一天','美好的一天美好的一天',
                '独立使用美好的一天','今天又是美好的一天']*4)]
    phrases = ['今天又是美好的一天','美好的一天','独立使用美好的一天']
    options = MemeOptions(min_count=2)
    original = _collect(docs,phrases)
    retained,absorbed = _expression_ownership(docs,original,options,[],{})
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store,'disk-mining-parity'))
    try:
        actual = _collect(docs,phrases)
        owned,folded = _expression_ownership(docs,actual,options,[],{})
        def plain(value):
            from collections.abc import Mapping,Sequence
            if isinstance(value,Mapping): return {key:plain(item) for key,item in value.items()}
            if isinstance(value,Sequence) and not isinstance(value,(str,bytes)):
                return [plain(item) for item in value]
            return value
        assert plain(actual)==plain(original)
        assert plain(owned)==plain(retained)
        assert plain(folded)==plain(absorbed)
        assert not list(tmp_path.glob('*.tmp'))
    finally:
        CURRENT_BUILD.reset(token)


def test_paged_aggregate_thaw_is_valid_public_json(tmp_path):
    from app.measure.recipe_topic import thaw
    from app.declare.analysis import validate_json
    store = ArtifactStore(tmp_path)
    rows = store.rows('public','candidates',({'word':str(n),'values':(n,n+1)} for n in range(5000)))
    actual = thaw({'candidates':rows})
    validate_json(actual)
    assert len(actual['candidates'])==5000
    assert actual['candidates'][-1]=={'word':'4999','values':[4999,5000]}
