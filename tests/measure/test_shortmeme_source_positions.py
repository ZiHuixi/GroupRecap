"""Mining ordinals must map to retained message positions, including gaps."""
from types import SimpleNamespace

import pytest

from app.measure.artifacts import ArtifactStore, CURRENT_BUILD, close_readers
from app.measure.preprocess import Preprocessing


@pytest.mark.parametrize('disk', (False, True))
def test_short_source_preserves_sparse_evidence_and_documents(tmp_path, monkeypatch, disk):
    messages = [SimpleNamespace(text='' if n % 3 == 0 else '合成文本', timestamp_ms=n // 4)
                for n in range(900)]
    positions = [n for n, row in enumerate(messages) if row.text]
    class Messages:
        scans = 0
        def __iter__(self):
            self.scans += 1
            assert self.scans == 1, 'source must not decode messages a second time'
            return iter(messages)
    rows = Messages()
    texts = ['合成文本'] * len(positions)
    data = SimpleNamespace(messages=rows, texts=texts, keys=['p']*len(texts),
                           links=[False]*len(texts), raw_tokens=[('合成', '文本')]*len(texts),
                           segmenter=SimpleNamespace(known_words=set()))
    evidence = {'合成': {0: ((0, 2),), 254: ((0, 2),), 599: ((0, 2),)},
                '文本': {1: ((2, 4),), 254: ((2, 4),)}}
    documents = {n: dict(text=texts[n], sender='p', ts=messages[positions[n]].timestamp_ms,
                         message=n) for n in (0, 1, 254, 599)}
    def mine(given_texts, tokens, keys, links, **kwargs):
        assert given_texts is texts
        assert list(kwargs['timestamps_per_text']) == [messages[n].timestamp_ms for n in positions]
        assert kwargs['options'].top_n == 0
        return SimpleNamespace(_candidate_evidence=evidence, _source_documents=documents)
    monkeypatch.setattr('app.measure.preprocess.mine_short_memes', mine)
    store = ArtifactStore(tmp_path) if disk else None
    owner = SimpleNamespace(artifacts=store, stopped=lambda: False, filter_candidates=lambda x: x)
    token = CURRENT_BUILD.set((store, 'short-positions')) if disk else None
    try:
        result = Preprocessing.short_memes(owner, {'baseline_tokens': data}, {})
        if disk:
            store.save('short-result', result)
            close_readers()
            result, _ = ArtifactStore(tmp_path).load('short-result')
        assert {name: dict(hits.items()) for name, hits in result._candidate_evidence.items()} == {
            name: {positions[n]: spans for n, spans in hits.items()} for name, hits in evidence.items()}
        assert dict(result._source_documents.items()) == {
            positions[n]: dict(row, message=positions[n]) for n, row in documents.items()}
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
