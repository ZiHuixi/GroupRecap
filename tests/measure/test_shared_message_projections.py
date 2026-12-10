"""Consumers share one projected pass while preserving all aligned text rows."""
from types import SimpleNamespace

import pytest

from app.ingest.models import SenderRef
from app.measure.analysis import AnalysisSession
from app.measure.artifacts import ArtifactStore, close_readers
from app.measure.preprocess import Preprocessing
from app.measure.toolkit.text_clean import strip_urls


class Once:
    def __init__(self, rows):
        self.rows = rows
        self.scans = 0

    def __iter__(self):
        self.scans += 1
        assert self.scans == 1, 'consumer repeated the input scan'
        return iter(self.rows)


class Projected:
    def __init__(self, rows):
        self.rows = rows
        self.scans = 0

    def __iter__(self):
        raise AssertionError('projection consumer decoded complete messages')

    def fact_rows(self, fields):
        assert fields == ('text', 'sender', 'has_link', 'timestamp_ms')
        self.scans += 1
        assert self.scans == 1
        return iter(self.rows)


@pytest.mark.parametrize('projected', [False, True])
@pytest.mark.parametrize('disk', [False, True])
def test_clean_corpus_one_pass_alignment_and_restart(tmp_path, projected, disk):
    texts = ('', '   ', '😀合成\0文本', 'https://example.test/path', '甲 https://a.test 乙')
    rows = [SimpleNamespace(text=texts[n % len(texts)], sender=SenderRef(uin=str(n % 3)),
                            has_link=n % 7 == 0, timestamp_ms=n * 13) for n in range(1200)]
    messages = Projected(rows) if projected else Once(rows)
    owner = object.__new__(Preprocessing)
    owner._text_cleaner = strip_urls
    owner.identity = SimpleNamespace(key_of=lambda sender: sender.uin)
    owner.artifacts = ArtifactStore(tmp_path) if disk else None
    owner.graph = SimpleNamespace(building_signature='clean-one-pass')
    result = owner.clean_corpus({'messages': SimpleNamespace(kept=messages)}, {})
    assert result.messages is messages
    columns = (result.texts, result.keys, result.links, result.stamps, result.positions)
    if disk:
        # The nonpersistent test adapter is not a production message handle.
        owner.artifacts.save('columns', columns)
        close_readers()
        restored, _ = ArtifactStore(tmp_path).load('columns')
        actual = tuple(list(column) for column in restored)
    else:
        actual = tuple(list(column) for column in columns)
    selected = [row for row in rows if row.text]
    assert actual == ([strip_urls(row.text) for row in selected],
                      [row.sender.uin for row in selected],
                      [bool(row.has_link) for row in selected],
                      [row.timestamp_ms for row in selected],
                      [index for index, row in enumerate(rows) if row.text])
    assert messages.scans == 1
    close_readers()


@pytest.mark.parametrize('projected', [False, True])
def test_roster_merges_historical_sender_counts_and_preserves_zero_members(projected):
    counts = [(SenderRef(uin='old-alias'), 7), (SenderRef(uin='current'), 5),
              (SenderRef(uin='another'), 3), (SenderRef(), 2)]
    def key_of(sender):
        return {'old-alias': 'person', 'current': 'person', 'another': 'other'}.get(sender.uin, '')
    class Counts:
        calls = 0
        def __iter__(self):
            raise AssertionError('roster must not decode complete messages')
        def sender_counts(self):
            self.calls += 1
            assert self.calls == 1
            return iter(counts)
    messages = Counts() if projected else Once([
        SimpleNamespace(sender=sender) for sender, count in counts for _ in range(count)])
    people = {key: SimpleNamespace(uin=uin, display_name=name, aliases=aliases)
              for key, uin, name, aliases in [('person', 'current', '合成成员', ('旧名',)),
                                             ('other', '', '其他成员', ()),
                                             ('silent', 'silent', '未发言成员', ())]}
    session = object.__new__(AnalysisSession)
    session.identity = SimpleNamespace(key_of=key_of)
    session.preprocessing = SimpleNamespace(messages=lambda *_: SimpleNamespace(kept=messages),
        member_scope=lambda: (SimpleNamespace(senders=people), None, None))
    assert session.roster() == [
        dict(pid='person', address='current', name='合成成员', aliases=['旧名'], messages=12),
        dict(pid='other', address='other', name='其他成员', aliases=[], messages=3),
        dict(pid='silent', address='silent', name='未发言成员', aliases=[], messages=0)]
    close_readers()
