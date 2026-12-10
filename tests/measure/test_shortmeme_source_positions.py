"""Mining ordinals must map to retained message positions, including gaps."""
from types import SimpleNamespace

import pytest

from app.measure.artifacts import ArtifactStore, CURRENT_BUILD, close_readers
from app.measure.preprocess import Preprocessing
from app.measure.toolkit.meme_storage import Workspace, working_database
from app.measure.toolkit.short_storage import ShortDocuments, ShortEvidence
from app.measure.toolkit.text_clean import strip_urls


@pytest.mark.parametrize('disk', (False, True))
def test_short_source_preserves_sparse_evidence_and_documents(tmp_path, disk):
    messages = [SimpleNamespace(text='' if n % 3 == 0 else '合成文本', timestamp_ms=n // 4,
                                sender=f'p{n % 7}', has_link=n % 23 == 0)
                for n in range(900)]
    positions = [n for n, row in enumerate(messages) if row.text]
    class Messages:
        scans = 0
        def __iter__(self):
            self.scans += 1
            assert self.scans == 1, 'source must not decode messages a second time'
            return iter(messages)
    rows = Messages()
    store = ArtifactStore(tmp_path) if disk else None
    owner = SimpleNamespace(artifacts=store, stopped=lambda: False, filter_candidates=lambda x: x, clean_text=strip_urls,
        identity=SimpleNamespace(key_of=str), rows=(lambda label, values, **kwargs: store.rows('shared', label, values, **kwargs)) if disk
        else (lambda _, values, **kwargs: tuple(values)))
    token = CURRENT_BUILD.set((store, 'short-positions')) if disk else None
    try:
        shared = Preprocessing.clean_corpus(owner, {'messages': SimpleNamespace(kept=rows)}, {})
        texts = shared.texts
        data = SimpleNamespace(texts=texts, keys=shared.keys, links=shared.links,
            stamps=shared.stamps, positions=shared.positions, raw_tokens=[('合成', '文本')]*len(texts),
            segmenter=SimpleNamespace(known_words={}))
        assert list(shared.stamps) == [messages[n].timestamp_ms for n in positions]
        assert list(shared.positions) == positions
        result = Preprocessing.short_memes(owner, {'baseline_tokens': data}, {})
        if disk:
            store.save('short-result', result)
            close_readers()
            result, _ = ArtifactStore(tmp_path).load('short-result')
        assert list(result._candidate_evidence) == ['合成文本']
        hits = result._candidate_evidence['合成文本']
        assert list(hits) == positions
        for hit in hits.values():
            # The full match and the completions from both halves retain their
            # separate evidence rows even when they share an original span.
            assert list(hit) == [dict(text='合成文本', span=(0, 4), left='', right='')] * 3
        assert dict(result._source_documents.items()) == {
            n: dict(message=n, body=texts[i], sender=data.keys[i], link=data.links[i],
                    ts=messages[n].timestamp_ms) for i, n in enumerate(positions)}
        assert hits[positions[-1]][-1]['span'] == (0, 4)
        assert result._source_documents[positions[-1]]['message'] == positions[-1]
        with pytest.raises(KeyError):
            hits[0]
        with pytest.raises(KeyError):
            result._source_documents[0]
        assert rows.scans == 1
    finally:
        if token is not None:
            CURRENT_BUILD.reset(token)
        close_readers()


def test_short_source_checks_cancellation_before_mining(monkeypatch):
    monkeypatch.setattr('app.measure.preprocess.mine_short_memes',
                        lambda *args, **kwargs: pytest.fail('cancelled source reached miner'))
    owner = SimpleNamespace(stopped=lambda: True)
    data = SimpleNamespace(keys=(), links=(), texts=(),
                           messages=[SimpleNamespace(text='合成', timestamp_ms=0)])
    with pytest.raises(InterruptedError):
        Preprocessing.short_memes(owner, {'baseline_tokens': data}, {})


def test_short_seal_filters_owners_and_preserves_both_index_orders(tmp_path):
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'short-retained'))
    try:
        with working_database() as db:
            workspace = Workspace(db)
            docs = ShortDocuments(workspace, (), (), (), ())
            hits = ShortEvidence(workspace)
            source_indices = (30, 5, 13)
            for doc, source in enumerate(source_indices):
                docs.append(doc, 'sender', doc == 1, '哈哈哈哈', 10 + doc, source)
            first = [('哈哈', 0, 2, '', '哈哈'), ('哈哈', 1, 3, '哈', '哈')]
            hits.add('甲', 0, first)
            hits.add('甲', 1, first)
            hits.add('乙', 1, first[:1])
            hits.add('丙', 2, first[:1])
            positions, documents = hits.seal({'甲', '乙', '无命中'}, docs, source_indices.__getitem__)
        assert set(positions) == {'甲', '乙'}
        assert list(positions['甲']) == [5, 30]
        assert list(positions['乙']) == [5]
        assert list(documents) == [30, 5]
        assert documents[5]['link'] is True
        assert documents[30]['link'] is False
        assert [row['span'] for row in positions['甲'][30]] == [(0, 2), (1, 3)]
        assert len(list(tmp_path.glob('*.documents.sqlite3'))) == 1
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()
