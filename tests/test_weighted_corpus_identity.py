"""Weighted identities preserve every count, observation tie and ordered alias."""
from collections import OrderedDict
from dataclasses import asdict
import json
from random import Random
from types import SimpleNamespace

import pytest

from app.corpus import Corpus
from app.corpus.snapshot import MessageSequence
from app.corpus.store import corpus_id, corpus_path
from app.ingest.identity import build_identity_index
from app.ingest.models import SenderRef
from tests.test_corpus import raw


def ordered(identity):
    return json.dumps(asdict(identity), ensure_ascii=False, sort_keys=False)


def weighted(refs):
    groups = OrderedDict()
    for position, (ref, speaking) in enumerate(refs):
        key = ref, speaking
        if key not in groups:
            groups[key] = [0, position, position]
        row = groups[key]
        row[0] += 1
        row[2] = position
    return tuple((ref, speaking, *values) for (ref, speaking), values in groups.items())


def test_weighted_identity_preserves_all_counts_name_backfills_and_order():
    refs = (
        SenderRef(uin='1', uid='shared', group_card='卡甲', nickname='昵称甲', title='先'),
        SenderRef(uin='2', uid='shared', group_card='卡乙', nickname='昵称乙', title='后'),
        SenderRef(uin='0', uid='shared', name='导出名'),
        SenderRef(uin=None, name='卡甲', nickname='回填昵称'),
        SenderRef(uin='null'),
        SenderRef(uin='3', name='私密', remark='私密', nickname='公开'),
        SenderRef(uin=None, uid='unique', title='仅UID'),
    )
    rng = Random(17031)
    observations = [(refs[rng.randrange(len(refs))], True) for _ in range(1200)]
    observations += [(SenderRef(uin='4', group_card='仅加入', title='加入头衔'), False)] * 7
    expected = build_identity_index((), references=lambda: iter(observations))
    rows = weighted(observations)
    actual = build_identity_index((), weighted_references=lambda: iter(rows))
    assert ordered(actual) == ordered(expected)
    assert actual.senders['4'].message_count == 0
    assert len(rows) < 10


def test_grouped_last_title_uses_latest_original_occurrence():
    refs = [SenderRef(uin='1')] * 101
    for position in (0, 100):
        refs[position] = SenderRef(uin='1', group_card='甲', title='最晚')
    for position in (10, 20):
        refs[position] = SenderRef(uin='1', group_card='乙', title='最晚')
    for position in (30, 40, 50, 90):
        refs[position] = SenderRef(uin='1', group_card='丙', title='同票')
    observations = [(ref, True) for ref in refs]
    expected = build_identity_index((), references=lambda: iter(observations))
    actual = build_identity_index((), weighted_references=lambda: iter(weighted(observations)))
    assert ordered(actual) == ordered(expected)
    assert actual.senders['1'].title == '最晚'
    assert actual.senders['1'].group_cards == ('甲', '乙', '丙')


@pytest.mark.parametrize('scoped', (False, True))
def test_sql_weighted_factory_preserves_nested_endpoint_positions_and_scope_duplicates(tmp_path, scoped):
    with Corpus(corpus_path(tmp_path, corpus_id('123', '456')), account='123', group='456') as corpus:
        corpus.ingest([dict(raw(index + 1), senderUin=str(1 + index % 3),
                            senderUid='uid-' + str(index % 2), sendNickName='昵称' + str(index % 5))
                       for index in range(600)])
        corpus.project()
        endpoints = json.dumps([asdict(SenderRef(uin='4', group_card='仅加入', title='甲')),
                                asdict(SenderRef(uin='4', group_card='仅加入', title='乙')),
                                asdict(SenderRef(uin='4', group_card='仅加入', title='甲'))])
        corpus.db.execute("UPDATE message_versions SET detail=json_set(detail,'$.joined_members',json(?)) WHERE body_id IS NOT NULL AND mid%7=0", (endpoints,))
        corpus.db.commit()
        source = MessageSequence(corpus.path, corpus.freeze(0, 2**53))
    if scoped:
        rows = list(source)
        positions = [9, 6, 2, 9, 13, 6, 100, 6]
        source = source.select('weighted-reordered', lambda: (rows[index] for index in positions))
    raw_refs = list(source.identity_references())
    expected_rows = weighted(raw_refs)
    actual_rows = tuple(source.weighted_identity_references())
    assert actual_rows == expected_rows
    expected = build_identity_index((), references=lambda: iter(raw_refs))
    actual = build_identity_index((), weighted_references=source.weighted_identity_references)
    assert ordered(actual) == ordered(expected)
    assert actual.senders['4'].message_count == 0
    assert actual.senders['4'].title == '甲'
    # The two later passes consume only the compact sealed projection.
    source._weighted_identity_refs = actual_rows
    source.path = tmp_path / 'missing.sqlite3'
    assert tuple(source.weighted_identity_references()) == actual_rows
    source.should_stop = lambda: True
    with pytest.raises(InterruptedError):
        next(source.weighted_identity_references())


def test_unused_projection_joins_are_omitted_without_changing_values(tmp_path, monkeypatch):
    import sqlite3
    with Corpus(corpus_path(tmp_path, corpus_id('123', '456')), account='123', group='456') as corpus:
        corpus.ingest([raw(index + 1) for index in range(10)])
        corpus.project()
        source = MessageSequence(corpus.path, corpus.freeze(0, 2**53))
    traces = []
    original = sqlite3.connect
    def connect(*args, **kwargs):
        db = original(*args, **kwargs)
        db.set_trace_callback(lambda sql: traces.append(sql) if sql.startswith('SELECT d.ordinal,') else None)
        return db
    monkeypatch.setattr(sqlite3, 'connect', connect)
    assert len(list(source.fact_rows(('index', 'kind', 'is_system')))) == 10
    assert traces and all('JOIN senders' not in sql and 'JOIN messages m' not in sql
                          and 'JOIN message_bodies' not in sql for sql in traces)
