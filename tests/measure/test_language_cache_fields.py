"""Per-person vocabulary tables stay lazy even below the generic key cutoff."""
from collections.abc import Mapping, Sequence
from dataclasses import fields
from types import MappingProxyType, SimpleNamespace

import pytest

from app.measure.artifacts import ArtifactStore, CURRENT_BUILD, PagedMapping, close_readers
from app.measure.datasets.language import LanguageDataset


EXTERNAL = ('profiles', 'content_profiles', 'personal_daily', 'personal_monthly')


def plain(value):
    if isinstance(value, Mapping):
        return {key: plain(row) for key, row in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return tuple(plain(row) for row in value)
    return value


@pytest.mark.parametrize('empty', [False, True])
def test_language_all_fields_survive_lazy_person_tables_and_restart(tmp_path, monkeypatch, empty):
    messages, rows = [], []
    for n in range(0 if empty else 3000):
        words = ('合成词'+str(n % 31), 'AI' if n % 2 else 'ai', '😀', '！')
        text = ' '.join(words) if n % 11 else ''
        messages.append(SimpleNamespace(text=text, sender='person-'+str(n % 150),
            timestamp_ms=1793080800000+(n % 77)*86400000))
        if text:
            rows.append(words)
    segmenter = SimpleNamespace(excludes=lambda _word: False, excluded_words=('排除词',),
                                preferred_words=('AI',))
    tokens = SimpleNamespace(tokens=rows, texts=[m.text for m in messages if m.text], segmenter=segmenter)
    identity = SimpleNamespace(key_of=lambda sender: sender)
    expected = LanguageDataset.build(messages, identity, tokens)
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'language-fields'))
    try:
        actual = LanguageDataset.build(messages, identity, tokens)
        for name in EXTERNAL:
            assert isinstance(getattr(actual, name), PagedMapping)
        # Small scalar summaries remain cheap in-memory values.
        assert isinstance(actual.cjk, MappingProxyType)
        assert isinstance(actual.first_last, MappingProxyType)
        assert {f.name: plain(getattr(actual, f.name)) for f in fields(actual)} == {
            f.name: plain(getattr(expected, f.name)) for f in fields(expected)}
        store.save('language-result', actual)
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()
    with monkeypatch.context() as guard:
        guard.setattr('app.measure.artifacts._unpack',
                      lambda *args, **kwargs: pytest.fail('source load decoded a nested person table'))
        restored, _ = ArtifactStore(tmp_path).load('language-result')
    for name in EXTERNAL:
        assert isinstance(getattr(restored, name), PagedMapping)
    assert {f.name: plain(getattr(restored, f.name)) for f in fields(restored)} == {
        f.name: plain(getattr(expected, f.name)) for f in fields(expected)}
    close_readers()
