"""Synthetic failure/recovery tests. Never reads the user's QQ history."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.napcat.client import AccountChanged, ConnectionError, NativeError, page
from app.napcat.history import History, Tasks, TZ, date_range
from app.ingest.napcat import NativeParser
from app.infra.diagnostics import DiagnosticError
from tests.fixture_messages import load_export
from app.corpus.snapshot import open_export
from app.corpus.store import corpus_path


BASE = int(datetime(2026, 1, 1, tzinfo=TZ).timestamp())


def message(n, seq=None):
    return dict(msgId=str(100000000000000000 + n), msgSeq=str(seq or n), msgTime=str(BASE + n),
                peerUid='456', chatType=2, senderUin='123', senderUid='u_test', sendNickName='测试',
                elements=[dict(elementType=1, textElement=dict(content='消息' + str(n)))])


class Fake:
    def __init__(self, messages=(), cap=500):
        self.messages = list(messages)
        self.cap = cap
        self.account = '123'
        self.calls = []
        self.hook = None

    def status(self):
        return dict(account=dict(uin=self.account))

    def query(self, op, account, **p):
        self.calls.append((op, p))
        if self.hook:
            result = self.hook(op, p)
            if result is not None:
                return result
        assert account == self.account
        ordered = sorted(self.messages, key=lambda m: (int(m['msgSeq']), int(m['msgTime']), int(m['msgId'])), reverse=True)
        if op == 'history':
            selected = [m for m in ordered if p['start'] <= int(m['msgTime']) <= p['end'] and (not int(p['cursor']) or int(m['msgSeq']) <= int(p['cursor']))]
            if p.get('ascending'):
                selected.reverse()
        elif op == 'historyById':
            ids = [m['msgId'] for m in ordered]
            selected = ordered[ids.index(p['message']):]
        else:
            raise AssertionError(op)
        return dict(result=0, msgList=selected[:min(self.cap, p['count'])])


def task(tmp_path, fake, **kwargs):
    ident = History.create(tmp_path, '123', '456', '测试群', '2026-01-01', '2026-01-07',
                           refresh=kwargs.pop('refresh', False))
    return History(tmp_path, ident, fake, wait=lambda _: None, **kwargs)


def test_end_date_cannot_overflow():
    with pytest.raises(ValueError, match='起止日期'):
        date_range('2026-01-01', '9999-12-31')


def test_short_pages_continue_and_native_snapshot_can_be_analyzed(tmp_path):
    fake = Fake([message(n) for n in range(1, 3100)], cap=90)
    h = task(tmp_path, fake)
    try:
        result = h.run()
        assert result['status'] == 'complete' and result['messages'] == 3099
        export = open_export(tmp_path,result['dataset'])
        assert len(export.messages) == 3099
        assert export.messages[0].message_id == message(1)['msgId']
        assert export.meta.raw['source'] == 'corpus'
        assert not (h.root / 'messages.json').exists()
        assert len(fake.calls) > 30
    finally:
        h.close()


def test_same_sequence_full_pages_are_backfilled_by_id(tmp_path):
    fake = Fake([message(n, 42) for n in range(1, 33)], cap=7)
    h = task(tmp_path, fake)
    try:
        result = h.run()
        assert result['status'] == 'complete' and result['messages'] == 32
        assert any(op == 'historyById' for op, _ in fake.calls)
    finally:
        h.close()


def test_resume_after_cancel_keeps_committed_cursor_and_no_duplicates(tmp_path):
    fake = Fake([message(n) for n in range(1, 100)], cap=10)
    cancel = threading.Event()
    h = task(tmp_path, fake, cancel=cancel)
    def stop(op, p):
        if len(fake.calls) == 3:
            cancel.set()
    fake.hook = stop
    ident = h.job_id
    assert h.run()['status'] == 'paused'
    count = h.db.execute('SELECT COUNT(*) FROM messages').fetchone()[0]
    assert 0 < count < 99
    h.close()
    fake.hook = None
    resumed = History(tmp_path, ident, fake, wait=lambda _: None)
    try:
        assert resumed.run()['messages'] == 99
        assert resumed.db.execute('SELECT COUNT(DISTINCT id) FROM messages').fetchone()[0] == 99
    finally:
        resumed.close()


def test_message_and_cursor_rollback_together(tmp_path):
    h = task(tmp_path, Fake())
    try:
        row = h.db.execute('SELECT * FROM segments').fetchone()
        # A checkpoint not owned by this task must roll back the whole page.
        wrong_row = dict(row,id=999999)
        with pytest.raises(DiagnosticError) as caught:
            h.save(wrong_row, h.validate([message(1)], row), 1)
        assert caught.value.code == 'archive.write.failed'
        assert h.db.execute('SELECT COUNT(*) FROM messages').fetchone()[0] == 0
        assert h.db.execute('SELECT cursor FROM segments').fetchone()[0] == 0
    finally:
        h.close()


def test_two_captures_share_records_and_freeze_independent_scope(tmp_path):
    first = task(tmp_path,Fake([message(1)]))
    initial = first.run()['dataset']
    first.close()
    second = task(tmp_path,Fake([message(1),message(2)]),refresh=True)
    try:
        updated = second.run()['dataset']
        assert second.db.execute('SELECT COUNT(*) FROM messages').fetchone()[0] == 2
        assert second.db.execute('SELECT COUNT(*) FROM raw_records').fetchone()[0] == 2
        assert initial['corpusId'] == updated['corpusId']
        assert len(open_export(tmp_path,initial).messages) == 1
        assert len(open_export(tmp_path,updated).messages) == 2
        assert len(list(tmp_path.rglob('corpus.sqlite3'))) == 1
        assert not list(tmp_path.rglob('messages.json'))
    finally:
        second.close()


def test_overlap_reuses_verified_coverage_and_keeps_uncovered_tail(tmp_path):
    next_day = dict(message(2), msgTime=str(BASE+86400+1))
    first = task(tmp_path, Fake([message(1),next_day]))
    assert first.run()['status'] == 'complete'
    assert first.db.execute('SELECT COUNT(*) FROM capture_checks WHERE reusable=1').fetchone()[0] == 1
    first.close()
    later = dict(message(3), msgTime=str(BASE+7*86400+1))
    fake = Fake([message(1),next_day,later])
    ident = History.create(tmp_path, '123', '456', '测试', '2026-01-02', '2026-01-08')
    history = History(tmp_path, ident, fake, wait=lambda _: None)
    try:
        state = history.run()
        assert state['status'] == 'complete' and state['messages'] == 2
        assert state['coverage']['reusedSegments'] == 1
        assert state['metrics']['queries'] == len(fake.calls)
        assert all(p['start'] == BASE+7*86400 for op,p in fake.calls if op == 'history')
        assert len(open_export(tmp_path,state['dataset']).messages) == 2
    finally:
        history.close()


def test_recent_or_empty_verified_dates_are_not_reused(tmp_path, monkeypatch):
    import app.napcat.history as history_module
    monkeypatch.setattr(history_module.time, 'time', lambda: BASE+7*86400+1)
    recent = dict(message(1), msgTime=str(BASE+6*86400+12))
    for day, messages, expected in [(7, [recent], 'complete'), (2, [], 'complete_with_warnings')]:
        date = f'2026-01-{day:02d}'
        for _ in range(2):
            fake = Fake(messages)
            ident = History.create(tmp_path, '123', '456', '测试', date, date)
            h = History(tmp_path, ident, fake, wait=lambda _: None)
            try:
                state = h.run()
                assert state['status'] == expected
                assert state['coverage']['reusedSegments'] == 0
                assert fake.calls
            finally:
                h.close()


@pytest.mark.parametrize('recover', [True, False])
def test_middle_gap_is_probed_and_exposed_if_unresolved(tmp_path, recover):
    all_messages = [message(i) for i in range(1, 251)]
    fake = Fake([m for m in all_messages if not 80 <= int(m['msgSeq']) <= 145])
    def probe(op, p):
        if recover and op == 'history' and p['count'] == 100:
            return dict(result=0, msgList=list(reversed(all_messages[78:146])))
    fake.hook = probe
    h = task(tmp_path, fake)
    try:
        state = h.run()
        assert state['messages'] == (250 if recover else 184)
        assert state['coverage']['suspectedGaps'] == (0 if recover else 1)
        assert state['status'] == ('complete' if recover else 'complete_with_warnings')
        assert sum(p['count'] == 100 for _,p in fake.calls) == 1
        assert h.db.execute('SELECT reusable FROM capture_checks').fetchone()[0] == recover
        if not recover:
            assert state['coverage']['samples'][0]['span'] == 66
            h.run()
            assert sum(p['count'] == 100 for _,p in fake.calls) == 1
    finally:
        h.close()


def test_partial_gap_repair_keeps_small_residual_visible(tmp_path):
    messages = [message(i) for i in range(1,251)]
    fake = Fake(messages[:79] + messages[189:])
    def probe(op, params):
        if op == 'history' and params['count'] == 100 and params['cursor'] == '190':
            edge = int(params['cursor'])
            return dict(result=0,msgList=messages[max(0,edge-100):edge][::-1])
    fake.hook = probe
    h = task(tmp_path, fake)
    try:
        state = h.run()
        assert state['messages'] == 239
        assert state['status'] == 'complete_with_warnings'
        assert state['coverage']['samples'][0]['span'] == 11
    finally:
        h.close()


def test_invalid_gap_page_keeps_checkpoint_and_later_retries_within_budget(tmp_path):
    messages = [message(i) for i in range(1, 251)]
    fake = Fake(messages[:79] + messages[145:])
    bad = dict(messages[145], peerUid='private-other-peer')

    def reject_gap(op, params):
        if op == 'history' and params['count'] == 100:
            return dict(result=0, msgList=[bad])

    fake.hook = reject_gap
    h = task(tmp_path, fake)
    try:
        state = h.run()
        assert state['status'] == 'paused'
        assert state['messages'] == 184
        value = state['diagnostic']
        assert value['code'] == 'acquire.page.peer_mismatch'
        assert value['stage'] == 'coverage'
        assert value['recoveryState'] == 'checkpoint_preserved'
        assert value['evidence']['entryIndex'] == 1
        assert 'private-other-peer' not in json.dumps(value)
        assert h.db.execute('SELECT COUNT(*) FROM capture_probes').fetchone()[0] == 0
        assert h.db.execute('SELECT COUNT(*) FROM capture_probe_attempts').fetchone()[0] == 1
        ident = h.job_id
    finally:
        h.close()

    def repair(op, params):
        if op == 'history' and params['count'] == 100:
            return dict(result=0, msgList=list(reversed(messages[78:146])))

    fake.hook = repair
    resumed = History(tmp_path, ident, fake, wait=lambda _: None)
    try:
        state = resumed.run()
        assert state['status'] == 'complete' and state['messages'] == 250
        assert resumed.db.execute('SELECT COUNT(*) FROM capture_probe_attempts').fetchone()[0] == 2
        assert resumed.db.execute('SELECT COUNT(*) FROM capture_probes').fetchone()[0] == 1
    finally:
        resumed.close()


@pytest.mark.parametrize('cap, expected_calls', [(100, 1), (40, 2)])
def test_nearby_gaps_share_a_query_only_if_both_anchors_are_seen(tmp_path, cap, expected_calls):
    fake = Fake([message(i) for i in range(1, 101)], cap=cap)
    h = task(tmp_path, fake)
    try:
        known = [m for m in fake.messages if int(m['msgSeq']) in {1, 36} or int(m['msgSeq']) >= 71]
        h.save({}, h.validate(known))
        result = h.check_coverage()
        assert result['suspectedGaps'] == 0
        assert h.message_count == 100
        assert len(fake.calls) == expected_calls
        assert h.db.execute('SELECT COUNT(*) FROM capture_probes').fetchone()[0] == 2
        assert h.db.execute('SELECT COUNT(*) FROM capture_shared_probes').fetchone()[0] == 2 - expected_calls
    finally:
        h.close()


def test_shared_gap_probe_survives_restart_without_resetting_query_budget(tmp_path):
    fake = Fake([message(i) for i in range(1, 221)])
    h = task(tmp_path, fake)
    try:
        known = [m for m in fake.messages if int(m['msgSeq']) in {1, 36, 71, 220}]
        h.save({}, h.validate(known))
        with h.db:
            h.db.executemany('INSERT INTO capture_probes VALUES(?,?,?)',
                             [(h.job_id, 300+n, 400+n) for n in range(3)])
        assert h.check_coverage()['suspectedGaps'] == 1
        assert len(fake.calls) == 1
        assert h.db.execute('SELECT COUNT(*) FROM capture_shared_probes').fetchone()[0] == 1
        ident = h.job_id
    finally:
        h.close()
    resumed = History(tmp_path, ident, fake, wait=lambda _: None)
    try:
        assert resumed.check_coverage()['suspectedGaps'] == 1
        assert len(fake.calls) == 1
    finally:
        resumed.close()


@pytest.mark.parametrize('cap', [1000, 2000])
def test_dense_pages_grow_only_on_full_pages_and_fall_back_at_engine_cap(tmp_path, cap):
    fake = Fake([message(i) for i in range(1, 9001)], cap=cap)
    h = task(tmp_path, fake)
    try:
        result = h.run()
        counts = [p['count'] for op,p in fake.calls if op == 'history' and p['count'] != 10]
        assert result['status'] == 'complete' and result['messages'] == 9000
        assert counts[:5] == [1000]*5
        assert max(counts) == 2000
        assert (counts.count(2000) == 1) == (cap == 1000)
    finally:
        h.close()


@pytest.mark.parametrize('latencies, expected', [([10, 17, 11], 2000), ([17, 16.5, 15], 1000), ([19], 1000)])
def test_dense_page_size_follows_effective_native_throughput(tmp_path, latencies, expected):
    h = task(tmp_path, Fake())
    try:
        for latency in (8, 8, 9, 7, 8):
            h.adapt_page_size(1000, 1000, latency, False)
        assert h.page_size == 2000
        for latency in latencies:
            h.adapt_page_size(2000, 2000, latency, False)
        assert h.page_size == expected
        if expected == 1000:
            for _ in range(10):
                h.adapt_page_size(1000, 1000, 8, False)
            assert h.page_size == 1000
    finally:
        h.close()


def test_busy_status_waits_locally_and_offline_status_pauses(tmp_path):
    fake = Fake([message(1)])
    states = iter([dict(busy=True),dict(busy=True),{},dict(account=dict(uin='123',online=False))])
    def status():
        return dict(dict(account=dict(uin='123',online=True)), **next(states, {}))
    fake.status = status
    h = task(tmp_path, fake)
    try:
        waits = []
        h.wait = waits.append
        result = h.run()
        assert result['status'] == 'paused'
        assert '在 QQ 窗口登录' in result['message']
        assert len(fake.calls) == 1
        assert waits[:2] == [2,2]
        assert h.db.execute('SELECT cursor FROM segments').fetchone()[0] == 1
    finally:
        h.close()


def test_transport_recovery_gets_fresh_window_after_long_segment(tmp_path, monkeypatch):
    import app.napcat.history as history_module
    now = [10.0]
    monkeypatch.setattr(history_module.time, 'monotonic', lambda: now[0])
    fake = Fake([message(1),message(2)], cap=1)
    def interrupt(op, params):
        if len(fake.calls) == 1:
            now[0] += 601
        if len(fake.calls) == 2:
            raise ConnectionError('局部连接故障')
    fake.hook = interrupt
    h = task(tmp_path, fake)
    try:
        state = h.run()
        assert state['status'] == 'complete' and state['messages'] == 2
        assert fake.calls[1][1]['cursor'] == fake.calls[2][1]['cursor']
    finally:
        h.close()


def test_forward_budget_keeps_outer_messages_and_resumes_untouched_first(tmp_path, monkeypatch):
    import app.napcat.history as history_module
    monkeypatch.setattr(history_module, 'FORWARD_QUERY_LIMIT', 1)
    outers = [dict(message(i), elements=[dict(multiForwardMsgElement=dict(resId=f'root-{i}'))]) for i in (1,2,3)]
    fake = Fake(outers)
    attempts = []
    def forwards(op, params):
        if op != 'forwards':
            return None
        attempts.append(params['root'])
        return dict(result=0,msgList=[] if len(attempts) == 1 else [message(10)])
    fake.hook = forwards
    h = task(tmp_path, fake)
    try:
        for failures in (3,2,1):
            state = h.run()
            assert state['status'] == 'complete_with_warnings' and state['messages'] == 3
            assert state['forwardFailures'] == failures
        assert set(attempts) == {item['msgId'] for item in outers}
        assert h.run()['status'] == 'complete'
        assert attempts[-1] == attempts[0]
    finally:
        h.close()


def test_consecutive_forward_failures_stop_expansion_but_publish_history(tmp_path):
    outers = [dict(message(i), elements=[dict(multiForwardMsgElement=dict(resId=f'root-{i}'))])
              for i in range(1, 14)]
    fake = Fake(outers)
    def fail(op, params):
        if op == 'forwards':
            raise NativeError('无法展开转发')
    fake.hook = fail
    h = task(tmp_path, fake)
    try:
        result = h.run()
        assert result['status'] == 'complete_with_warnings'
        assert result['forwardFailures'] == len(outers)
        assert result['metrics']['forwardQueries'] == 10
        assert len(open_export(tmp_path, result['dataset']).messages) == len(outers)
        assert sum(op == 'forwards' for op, _ in fake.calls) == 10
    finally:
        h.close()


def test_changed_account_stops_before_query(tmp_path):
    fake = Fake([message(1)])
    h = task(tmp_path, fake)
    fake.account = '789'
    try:
        assert h.run()['status'] == 'paused'
        assert not fake.calls
    finally:
        h.close()


def test_wrong_group_never_saved_or_split(tmp_path):
    raw = message(1)
    raw['peerUid'] = '999'
    h = task(tmp_path, Fake([raw]))
    try:
        assert h.run()['status'] == 'paused'
        assert h.db.execute('SELECT COUNT(*) FROM messages').fetchone()[0] == 0
        assert h.db.execute('SELECT COUNT(*) FROM segments').fetchone()[0] == 1
    finally:
        h.close()


@pytest.mark.parametrize('code', [2004007, 9999])
def test_native_failure_never_becomes_empty_success(code):
    with pytest.raises(NativeError):
        page(dict(result=code, msgList=[]))
    assert page(dict(result=2004000, msgList=[message(1)])) == ([message(1)], True)


@pytest.mark.parametrize('code', [0, 2004000])
def test_transient_empty_retries_before_completing(tmp_path, code):
    fake = Fake([message(1)])
    fake.hook = lambda op, p: dict(result=code, msgList=[]) if len(fake.calls) == 1 else None
    h = task(tmp_path, fake)
    try:
        assert h.run()['messages'] == 1
    finally:
        h.close()


def test_confirmed_empty_tail_skips_retry_but_checks_edges(tmp_path):
    fake = Fake([message(1)])
    fake.hook = lambda op, p: dict(result=2004000, msgList=[]) if p.get('cursor') == '1' else None
    h = task(tmp_path, fake)
    try:
        waits = []
        h.wait = waits.append
        result = h.run()
        assert result['status'] == 'complete' and result['messages'] == 1
        assert [p['cursor'] for _, p in fake.calls] == ['0', '1', '0', '0']
        assert [p['ascending'] for _, p in fake.calls[-2:]] == [True, False]
        assert 2 not in waits
    finally:
        h.close()


@pytest.mark.parametrize('older_message', [False, True])
def test_ascending_edge_corroborates_empty_page_after_boundary_walk(tmp_path, older_message):
    newest = message(3)
    fake = Fake([message(1), newest] if older_message else [newest])

    def hook(op, params):
        if op == 'history' and not params.get('ascending'):
            cursor = params['cursor']
            if cursor in ('0', '3') and params['count'] != 10:
                return dict(result=0, msgList=[newest])
            if cursor == '2' and sum(p.get('cursor') == '2' for _, p in fake.calls) == 1:
                return dict(result=0, msgList=[])

    fake.hook = hook
    h = task(tmp_path, fake)
    try:
        result = h.run()
        assert result['status'] == 'complete'
        assert result['messages'] == (2 if older_message else 1)
        older_queries = [p for _, p in fake.calls if p.get('cursor') == '2']
        assert len(older_queries) == (2 if older_message else 1)
        if not older_message:
            assert [p['ascending'] for _, p in fake.calls if 'ascending' in p] == [True, False]
    finally:
        h.close()


def test_out_of_range_boundary_and_ascending_edge_skip_older_page(tmp_path):
    outside = message(1)
    outside['msgTime'] = str(BASE - 1)
    fake = Fake([outside, message(3), message(4)])
    h = task(tmp_path, fake)
    try:
        result = h.run()
        assert result['status'] == 'complete' and result['messages'] == 2
        assert [(op, p.get('cursor'), p.get('ascending')) for op, p in fake.calls] == [
            ('history', '0', None), ('history', '3', None), ('historyById', None, None),
            ('history', '0', True), ('history', '0', False),
        ]
        assert fake.calls[2][1]['count'] == 64
    finally:
        h.close()


def test_small_boundary_probe_expands_when_equal_sequences_fill_page(tmp_path):
    messages = [message(n, seq=200) for n in range(2, 132)]
    outside = message(1)
    outside['msgTime'] = str(BASE - 1)
    fake = Fake([outside, *messages], cap=1000)
    fake.hook = lambda op, p: dict(result=0, msgList=messages[-1:]) if op == 'history' and p['count'] > 10 else None
    h = task(tmp_path, fake)
    try:
        result = h.run()
        assert result['status'] == 'complete' and result['messages'] == len(messages)
        assert [p['count'] for op, p in fake.calls if op == 'historyById'] == [64, 1000]
    finally:
        h.close()


@pytest.mark.parametrize('hidden_older', [False, True])
def test_short_first_page_checks_both_directions_before_another_page(tmp_path, hidden_older):
    outside = message(1)
    outside['msgTime'] = str(BASE - 1)
    newest = message(4)
    newest['msgTime'] = str(BASE + 6 * 86400)
    fake = Fake([outside, message(2), message(3), newest] if hidden_older else [outside, message(3), newest])
    if hidden_older:
        def hide_first_page(op, params):
            if len(fake.calls) == 1:
                return dict(result=0, msgList=[newest, message(3)])
        fake.hook = hide_first_page
    h = task(tmp_path, fake)
    try:
        result = h.run()
        assert result['status'] == 'complete'
        assert result['messages'] == (3 if hidden_older else 2)
        assert fake.calls[1][1]['ascending'] is True
        if hidden_older:
            assert any(p.get('cursor') == '3' for _, p in fake.calls)
        else:
            assert len(fake.calls) == 4
            assert fake.calls[2][0] == 'historyById'
            assert fake.calls[3][1]['ascending'] is False
    finally:
        h.close()


@pytest.mark.parametrize('hidden_older', [False, True])
def test_short_tail_after_full_pages_can_skip_repeated_cursor(tmp_path, hidden_older):
    outside = message(1)
    outside['msgTime'] = str(BASE - 1)
    messages = [message(n) for n in range(2, 141)]
    for raw in messages:
        if int(raw['msgSeq']) >= 30:
            raw['msgTime'] = str(int(raw['msgTime']) + 6 * 86400)
    fake = Fake([outside, *messages], cap=100)
    if hidden_older:
        def hide_second_page(op, params):
            if op == 'history' and params['cursor'] == '41':
                return dict(result=0, msgList=messages[1:40][::-1])
        fake.hook = hide_second_page
    h = task(tmp_path, fake)
    try:
        h.page_size = 100
        result = h.run()
        assert result['status'] == 'complete'
        assert result['messages'] == len(messages)
        assert (any(p.get('cursor') == '3' for _, p in fake.calls)) == hidden_older
        if not hidden_older:
            assert [(op, p.get('cursor'), p.get('ascending')) for op, p in fake.calls] == [
                ('history', '0', None), ('history', '41', None), ('history', '0', True),
                ('historyById', None, None), ('history', '0', False),
            ]
    finally:
        h.close()


def test_failed_queries_shrink_and_have_finite_retries(tmp_path):
    fake = Fake([message(1)])
    fake.hook = lambda op, p: dict(result=2004007, msgList=[]) if len(fake.calls) < 3 else None
    h = task(tmp_path, fake)
    try:
        assert h.run()['messages'] == 1
        assert [p['count'] for _, p in fake.calls[:3]] == [1000, 500, 250]
    finally:
        h.close()


def test_snapshot_cutoff_frozen_and_unsafe_id_rejected(tmp_path):
    start, end = date_range('2026-01-01', '2026-01-07', BASE + 3600)
    assert end == BASE + 3600
    assert start == BASE
    with pytest.raises(ValueError):
        History(tmp_path, '../oops', Fake())


def test_parser_keeps_typed_mentions_reply_sticker_and_interaction():
    first = message(1)
    second = message(2)
    second['elements'] += [dict(textElement=dict(atType=2, atUid='123', atNtUid='u_test', content='@测试')),
                           dict(replyElement=dict(replayMsgSeq='1')),
                           dict(picElement=dict(fileName='a.gif', fileSize='10', md5HexStr='a'*32, picSubType=1))]
    third = message(3)
    third['elements'] = [dict(grayTipElement=dict(subElementType=17, jsonGrayTipElement=dict(jsonStr=json.dumps(dict(items=[
        dict(type='qq', uid='u_test', nm='测试'), dict(type='img', src='nudgeaction'), dict(type='nor', txt='拍了拍'),
        dict(type='qq', uid='u_other', nm='对方')])))))]
    p = NativeParser([first, second, third])
    normalized = p.normalize(second, 1)
    assert normalized.reply_to.message_id == first['msgId']
    assert normalized.mentions[0].uid == 'u_test'
    assert normalized.sticker_count == 1 and normalized.resources[0].md5 == 'a'*32
    assert p.normalize(third, 2).interact.verb == '拍了拍'


def test_ambiguous_reply_is_not_guessed():
    a, b, c = message(1, 8), message(2, 8), message(3)
    c['elements'].append(dict(replyElement=dict(replayMsgSeq='8')))
    p = NativeParser([a,b,c])
    assert p.normalize(c, 2).reply_to.message_id == ''
    assert p.warnings['unresolvedReplies'] == 1


def test_api_rejects_foreign_origins_and_download_without_completed_task(tmp_path):
    from app.server import create_app
    app = create_app(str(tmp_path))
    with TestClient(app) as client:
        assert client.post('/api/napcat/start', headers={'Origin':'https://example.com'}).status_code == 403
        ident = History.create(app.state.napcat.root, '123', '456', '测试', '2026-01-01', '2026-01-02')
        assert client.get('/api/napcat/tasks/'+ident+'/download').status_code == 409
        assert client.post('/api/napcat/tasks/'+ident+'/analyze', json={}).status_code == 409
        assert client.get('/api/napcat/tasks').json()[0]['id'] == ident


def test_delete_capture_releases_only_its_snapshot_pin_and_removes_record(tmp_path):
    from app.corpus import Corpus
    from app.corpus.store import corpus_path
    from app.napcat.locking import Lease
    from app.server import create_app

    app = create_app(str(tmp_path))
    root = app.state.napcat.root
    capture = task(root, Fake([message(1), message(2)]))
    try:
        reference = capture.run()['dataset']
        path = corpus_path(root, reference['corpusId'])
        capture.corpus.pin('existing-analysis', capture.corpus.dataset(reference['datasetId']))
    finally:
        capture.close()
    sibling = History.create(root, '123', '456', '同群的其他记录', '2026-01-01', '2026-01-03')
    uri = f'/api/napcat/tasks/{capture.job_id}'
    with TestClient(app) as client:
        rows = client.get('/api/napcat/tasks').json()
        expected = sum(file.stat().st_size for file in path.parent.glob('corpus.sqlite3*') if file.is_file())
        assert {row['id']: row['corpusDbBytes'] for row in rows} == {capture.job_id: expected, sibling: expected}
        assert client.get(uri).json()['corpusDbBytes'] == expected
        derived = path.parent / 'derived'
        derived.mkdir(exist_ok=True)
        (derived / 'fixture.bin').write_bytes(b'x' * 2048)
        storage = {row['key']: row for row in client.get(uri + '/storage').json()['rows']}
        assert storage['messages']['bytes'] == expected and storage['messages']['shared']
        assert storage['derived']['bytes'] == 2048 and storage['derived']['shared']
        assert not storage['task']['shared']
        assert client.delete(uri, headers={'Origin': 'https://example.com'}).status_code == 403
        lease = Lease(root / 'tasks.lock')
        assert lease.acquire()
        try:
            assert client.delete(uri).status_code == 409
        finally:
            lease.release()
        assert client.get('/api/napcat/corpora/unreferenced').json() == []
        response = client.delete(uri).json()
        assert response == {'id': capture.job_id, 'removed': True,
                            'archiveRemoved': False, 'reclaimedBytes': 0}
        assert client.get(uri).status_code == client.delete(uri).status_code == 404
        assert [row['id'] for row in client.get('/api/napcat/tasks').json()] == [sibling]
    assert not capture.root.exists()
    with Corpus(path, readonly=True) as corpus:
        assert corpus.db.execute('SELECT 1 FROM segments WHERE task_id=?', (capture.job_id,)).fetchone() is None
        assert [tuple(row) for row in corpus.db.execute('SELECT * FROM dataset_pins')] == [
            ('existing-analysis', reference['datasetId'])
        ]
    assert len(open_export(root, reference).messages) == 2


def test_deleting_last_unpinned_capture_removes_its_message_archive(tmp_path):
    from app.server import create_app

    app = create_app(str(tmp_path))
    root = app.state.napcat.root
    capture = task(root, Fake([message(1), message(2)]))
    try:
        reference = capture.run()['dataset']
        path = corpus_path(root, reference['corpusId']).parent
    finally:
        capture.close()
    assert path.is_dir()
    with TestClient(app) as client:
        assert client.get('/api/napcat/corpora/unreferenced').json() == []
        response = client.delete(f'/api/napcat/tasks/{capture.job_id}').json()
        assert response['removed'] and response['archiveRemoved']
        assert response['reclaimedBytes'] > 0
        assert client.get('/api/napcat/tasks').json() == []
        assert client.get('/api/napcat/corpora/unreferenced').json() == []
    assert not path.exists()


def test_orphan_archive_can_be_cleaned_later_with_reclaimed_size(tmp_path):
    from app.napcat.locking import Lease
    from app.server import create_app

    app = create_app(str(tmp_path))
    root = app.state.napcat.root
    capture = task(root, Fake([message(1), message(2)]))
    try:
        reference = capture.run()['dataset']
    finally:
        capture.close()
    corpus_folder = corpus_path(root, reference['corpusId']).parent
    worker_lease = Lease(root.parent / 'jobs' / 'worker.lock')
    assert worker_lease.acquire()
    try:
        with TestClient(app) as client:
            response = client.delete(f'/api/napcat/tasks/{capture.job_id}').json()
            assert response['removed'] and not response['archiveRemoved']
            candidates = client.get('/api/napcat/corpora/unreferenced').json()
            assert len(candidates) == 1 and candidates[0]['corpusId'] == reference['corpusId']
            assert candidates[0]['bytes'] > 0
            assert client.delete(f"/api/napcat/corpora/{reference['corpusId']}").status_code == 409
    finally:
        worker_lease.release()
    with TestClient(app) as client:
        response = client.delete(f"/api/napcat/corpora/{reference['corpusId']}")
        assert response.status_code == 200
        assert response.json()['reclaimedBytes'] > 0
    assert not corpus_folder.exists()


def test_download_preserves_native_json_and_snapshot_order(tmp_path):
    import zstandard
    from app.corpus.codec import dumps
    from app.server import create_app

    app = create_app(str(tmp_path))
    messages = [message(n) for n in range(1, 270)]
    for raw in messages:
        raw['elements'][0]['textElement']['content'] *= 80
    messages[0]['elements'][0]['textElement']['content'] = '含有\n换行'
    h = task(app.state.napcat.root, Fake(reversed(messages)))
    try:
        result = h.run()
    finally:
        h.close()
    with TestClient(app) as client:
        response = client.get(f'/api/napcat/tasks/{h.job_id}/download')
    assert response.status_code == 200
    assert response.headers['content-type'] == 'application/zstd'
    with zstandard.ZstdDecompressor().stream_reader(response.content) as reader:
        header, *records = reader.read().splitlines()
    assert json.loads(header)['dataset'] == result['dataset']
    assert records == [dumps(raw).encode() for raw in messages]


def test_capture_estimate_uses_observed_work_not_reused_coverage(tmp_path):
    h = task(tmp_path, Fake())
    try:
        h.capture_started = BASE
        three_days = BASE + 3 * 86400
        rows = [dict(status='complete', start=BASE, end=three_days-1),
                dict(status='pending', start=three_days, end=h.spec['end'])]
        h.active_range = dict(start=three_days, end=h.spec['end'])
        progress = h.capture_progress(rows, 'running')
        assert progress['coveredSeconds'] == 3 * 86400
        assert progress['remainingSeconds'] is None
        assert progress['remainingRange'] is None
        h.estimate_samples = [(15, 86400)]
        progress = h.capture_progress(rows, 'running')
        estimate = progress['remainingSeconds']
        assert estimate > 60
        assert progress['remainingRange']['minSeconds'] < 60 < estimate < progress['remainingRange']['maxSeconds']
        saved = h.state('running', '估算样本已保存')
        assert saved['estimateSamples'] == [[15, 86400]]
        job_id = h.job_id
        h.close()
        resumed = History(tmp_path, job_id, Fake(), wait=lambda _: None)
        try:
            assert resumed.estimate_samples == [(15, 86400)]
            assert resumed.capture_started == BASE
            assert resumed.capture_progress(rows, 'running')['remainingSeconds'] == estimate
            progress = resumed.capture_progress(rows, 'waiting')
            assert progress['remainingSeconds'] is None and progress['activeRange'] is None
        finally:
            resumed.close()
    finally:
        h.close()


def test_capture_estimate_switches_to_early_page_sample(tmp_path, monkeypatch):
    h = task(tmp_path, Fake())
    try:
        split = BASE + 3 * 86400
        rows = [dict(status='pending', start=BASE, end=split-1),
                dict(status='pending', start=split, end=h.spec['end'])]
        h.active_range = dict(start=BASE, end=split-1)
        assert h.capture_progress(rows, 'running')['remainingSeconds'] is None

        monkeypatch.setattr('app.napcat.history.time.monotonic', lambda: 105)
        h.page_time_bounds = BASE + 2 * 86400, BASE + 86400, 100
        progress = h.capture_progress(rows, 'running')
        assert progress['remainingSeconds'] > 30
        assert progress['coveredSeconds'] == 0 < progress['overallFraction']
        assert progress['estimateSamples'] == 1
    finally:
        h.close()


def test_estimate_range_uses_a_robust_band_for_uneven_capture_rates():
    middle, spread = History._estimate_range(3, [(60, 1), (120, 1), (10000, 1)])
    assert middle == 120 * 3
    assert spread[0] < middle < spread[1]
    assert History._estimate_range(3, [(10, 1)]) == (30, (20, 48))
    assert History._estimate_range(3, []) == (None, None)


def test_capture_progress_and_eta_include_the_rest_of_the_task(tmp_path, monkeypatch):
    outer = message(1)
    outer['elements'] = [dict(multiForwardMsgElement=dict(resId='forward'))]
    fake = Fake([outer])
    fake.hook = lambda op, _: dict(result=0, msgList=[message(2)]) if op == 'forwards' else None
    h = task(tmp_path, fake)
    updates = []
    state = h.state

    def record_state(status, message='', *, phase='fetch', **extra):
        value = state(status, message, phase=phase, **extra)
        if status == 'verifying':
            updates.append((phase, value['captureProgress']))
        return value

    monkeypatch.setattr(h, 'state', record_state)
    try:
        result = h.run()
        assert result['status'] == 'complete'
        assert 'captureProgress' not in result
        phases, updates = zip(*updates)
        assert list(dict.fromkeys(phases)) == ['coverage', 'forwards', 'index', 'snapshot']
        fractions = [progress['overallFraction'] for progress in updates]
        assert 0 < fractions[0] < fractions[-1] < 1
        assert fractions == sorted(fractions)
        assert all(progress['remainingSeconds'] > 0 for progress in updates)
        assert updates[0]['remainingRange']['maxSeconds'] > updates[-1]['remainingRange']['maxSeconds']
    finally:
        h.close()


def test_capture_prefetches_avatars_and_reuses_them_after_reopen(tmp_path, monkeypatch):
    import base64
    import io

    from PIL import Image

    from app.declare.avatars import remote_avatar
    from app.deliver.raster_avatars import AvatarCache

    image = io.BytesIO()
    Image.new('RGB', (96, 96), 'blue').save(image, 'WEBP')
    uri = 'data:image/webp;base64,' + base64.b64encode(image.getvalue()).decode('ascii')
    received, clients, tail = [], [], []
    started, release = threading.Event(), threading.Event()

    def download(url, http):
        received.append(url)
        clients.append(http)
        started.set()
        assert release.wait(6)
        return uri

    monkeypatch.setattr('app.deliver.raster_avatars.fetch_avatar', download)
    messages = [dict(message(i), senderUin=str(10000 + i % 2)) for i in range(1, 5)]
    h = task(tmp_path / 'napcat', Fake(messages))
    state = h.state

    def record_state(status, text='', *, phase='fetch', **kwargs):
        result = state(status, text, phase=phase, **kwargs)
        if phase == 'index':
            assert started.wait(2)  # Download has started before message indexing ends.
        if phase == 'avatars':
            tail.append(result['captureProgress'])
            release.set()
        return result

    monkeypatch.setattr(h, 'state', record_state)
    try:
        completed = h.run()
        assert completed['status'] == 'complete'
        assert completed['messages'] == 4
        assert completed['avatars'] == {'total': 2, 'ready': 2, 'failed': 0, 'pending': 0}
        assert tail and .9 <= tail[0]['overallFraction'] < 1
        assert 1 <= tail[0]['remainingSeconds'] <= h.avatars.finish_budget
        assert set(received) == {remote_avatar(10000), remote_avatar(10001)}
        assert len(received) == 2 and clients[0] is clients[1]
    finally:
        release.set()
        h.close()

    cache = AvatarCache(tmp_path)
    assert cache.read(remote_avatar(10000)) == uri
    resumed = History(tmp_path / 'napcat', h.job_id, Fake(messages), wait=lambda _: None)
    try:
        assert resumed.run()['avatars']['ready'] == 2
        assert len(received) == 2
    finally:
        resumed.close()


def test_capture_releases_messages_when_avatar_tail_reaches_budget(tmp_path, monkeypatch):
    from app.napcat.avatars import CaptureAvatars

    release = threading.Event()
    monkeypatch.setattr('app.deliver.raster_avatars.fetch_avatar', lambda *_: release.wait(5) and None)
    monkeypatch.setattr(CaptureAvatars, 'finish_budget', .05)
    h = task(tmp_path / 'napcat', Fake([dict(message(1), senderUin='10100')]))
    try:
        completed = h.run()
        assert completed['status'] == 'complete'
        assert completed['dataset']
        assert completed['avatars'] == {'total': 1, 'ready': 0, 'failed': 0, 'pending': 1}
    finally:
        release.set()
        h.close()


def test_restart_marks_interrupted_tasks_resumable(tmp_path):
    from types import SimpleNamespace
    fake = Fake([message(1)])
    h = task(tmp_path, fake)
    h.state('running', '获取中')
    h.close()
    tasks = Tasks(SimpleNamespace(root=tmp_path))
    assert tasks.get(h.job_id)['status'] == 'paused'


def test_continuous_native_errors_pause_with_bounded_queries(tmp_path):
    fake = Fake()
    fake.hook = lambda op, p: dict(result=2004007, msgList=[])
    h = task(tmp_path, fake)
    try:
        assert h.run()['status'] == 'paused'
        assert len(fake.calls) == 10
        assert h.db.execute('SELECT COUNT(*) FROM segments').fetchone()[0] <= 3
    finally:
        h.close()


def test_disconnect_wait_preserves_segment_and_cursor(tmp_path):
    fake = Fake([message(n) for n in range(1, 80)], cap=10)
    h = task(tmp_path, fake)
    failed_cursor = []
    def disconnect(op, p):
        if len(fake.calls) == 3:
            failed_cursor.append(p['cursor'])
            raise ConnectionError('offline')
    fake.hook = disconnect
    try:
        result = h.run()
        assert result['status'] == 'complete' and result['messages'] == 79
        assert fake.calls[3][1]['cursor'] == failed_cursor[0]
        assert h.db.execute('SELECT COUNT(*) FROM segments').fetchone()[0] == 1
    finally:
        h.close()


def test_forwards_remain_user_messages_and_missing_forward_can_be_retried(tmp_path):
    outer = message(1)
    outer['msgType'] = 8
    outer['elements'] = [dict(multiForwardMsgElement=dict(resId='root', xmlContent=''))]
    fake = Fake([outer])
    fake.hook = lambda op, p: dict(result=0, msgList=[]) if op == 'forwards' else None
    h = task(tmp_path, fake)
    try:
        result = h.run()
        assert result['status'] == 'complete_with_warnings'
        export = open_export(tmp_path,result['dataset'])
        assert len(export.messages) == 1 and not export.messages[0].is_system
        assert export.meta.raw['diagnostics']['unexpandedForwards'] == 1
        fake.hook = lambda op, p: dict(result=0, msgList=[message(2), message(3)]) if op == 'forwards' else None
        result = h.run()
        assert result['status'] == 'complete'
        export = open_export(tmp_path,result['dataset'])
        assert export.messages[0].forward_message_count == 2
        assert len(export.messages) == 1
        assert all(p['root'] == outer['msgId'] for op, p in fake.calls if op == 'forwards')
    finally:
        h.close()


def test_cyclic_forwards_are_bounded_and_outer_card_is_preserved(tmp_path):
    outer = message(1)
    outer['elements'] = [dict(multiForwardMsgElement=dict(resId='root'))]
    fake = Fake([outer])
    fake.hook = lambda op, p: dict(result=0, msgList=[outer]) if op == 'forwards' else None
    h = task(tmp_path, fake)
    try:
        result = h.run()
        assert result['status'] == 'complete_with_warnings' and result['messages'] == 1
        assert sum(op == 'forwards' for op, _ in fake.calls) == 1
    finally:
        h.close()


def test_second_instance_does_not_relabel_or_start_running_history(tmp_path):
    from types import SimpleNamespace
    from app.napcat.locking import Lease
    h = task(tmp_path, Fake())
    h.state('running')
    h.close()
    lease = Lease(tmp_path / 'tasks.lock')
    assert lease.acquire()
    try:
        second = Tasks(SimpleNamespace(root=tmp_path))
        assert second.get(h.job_id)['status'] == 'running'
        with pytest.raises(ValueError, match='另一个'):
            second.start(h.job_id)
    finally:
        lease.release()
    recovered = Tasks(SimpleNamespace(root=tmp_path))
    assert recovered.get(h.job_id)['status'] == 'paused'


def test_runtime_is_clean_pinned_and_package_rejects_local_extension(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.napcat.runtime import Runtime, CORE_FILES
    from tools.package_napcat import package
    source = tmp_path / 'source'
    source.mkdir()
    for name in CORE_FILES:
        (source / name).write_bytes(b'const OFFICIAL_PLUGIN_IDS = /* @__PURE__ */ new Set([]);' if name == 'napcat.mjs' else b'synthetic')
    (source / 'config').mkdir()
    (source / 'config' / 'secret.json').write_text('private')
    (source / 'plugins').mkdir()
    (source / 'plugins' / 'qce.js').write_text('private')
    qq = tmp_path / 'QQ.exe'
    qq.write_bytes(b'synthetic')
    deployment = package(source, tmp_path / 'deployment')
    assert (deployment / 'distribution.json').is_file()
    assert not (deployment / 'config').exists() and not (deployment / 'plugins').exists()
    runtime = Runtime(SimpleNamespace(root=tmp_path / 'data'))
    runtime.home = tmp_path / 'managed'
    monkeypatch.setattr(runtime, 'status', lambda: {})
    try:
        runtime.prepare(deployment, str(qq))
        assert not (runtime.home / 'plugins' / 'qce.js').exists()
        assert not (runtime.home / 'config' / 'secret.json').exists()
        manifest = json.loads((runtime.root / 'runtime-manifest.json').read_text(encoding='utf-8'))
        assert 'localExtension' in manifest and manifest['originalFiles'] != manifest['files']
        with pytest.raises(ValueError, match='本机适配'):
            package(runtime.home, tmp_path / 'bad-deployment')
        (deployment / 'nativeLoader.cjs').write_bytes(b'corrupt')
        with pytest.raises(ValueError, match='校验失败'):
            runtime.prepare(deployment, str(qq))
        assert runtime.configured()
    finally:
        runtime.close()


def test_native_analysis_privacy_reanalysis_and_image_md5(tmp_path, monkeypatch):
    from io import BytesIO
    from hashlib import md5
    import time
    from PIL import Image
    from app.server import create_app
    from app.napcat import media
    from app.infra.jobs import Job
    from app.media import store
    from app.infra.paths import init
    stream = BytesIO()
    frames = [Image.new('RGB', (16, 16), c) for c in ('red', 'blue')]
    frames[0].save(stream, format='GIF', save_all=True, append_images=frames[1:], duration=[80,120], loop=0)
    original = stream.getvalue()
    key = md5(original).hexdigest()
    pic = tmp_path / 'original.gif'
    pic.write_bytes(original)
    raw = message(1)
    raw['elements'] = [dict(picElement=dict(md5HexStr=key, picSubType=1, sourcePath=str(pic)))]
    root = tmp_path / 'data'
    h = task(root / 'napcat', Fake([raw]))
    state = h.run()
    assert state['status'] == 'complete'
    source, ident = open_export(root / 'napcat',state['dataset']), h.job_id
    task_folder = h.root
    h.close()
    with TestClient(create_app(str(root))) as client:
        r = client.post(f'/api/napcat/tasks/{ident}/analyze',json={'privacy':{
            'mode':'share', 'hide':['uin', 'nickname', 'group_id']}})
        assert r.status_code == 200
        aid = r.json()['analysisId']
        deadline = time.monotonic()+30
        while time.monotonic()<deadline:
            status = client.get(f'/api/analysis/{aid}/status').json()
            if status.get('done'):
                break
            time.sleep(.02)
        assert status['done'] and not status.get('error')
        snapshot = client.get(f'/api/analysis/{aid}').json()
        from app.declare.registry import ITEMS_BY_ID
        assert len(snapshot['results']) == len(ITEMS_BY_ID) and snapshot['privacy']['mode']=='share'
        assert snapshot['roster'][0]['pid'] != '123'
        response = client.post(f'/api/analysis/{aid}/reanalyze',json={'changes':{}})
        assert response.status_code == 200 and response.json()['analysisId'] != aid
        assert client.post(f'/api/analysis/{aid}/media/manifest',json={}).status_code==200
        connection = {'prepared': True, 'running': False, 'connected': False}
        monkeypatch.setattr(client.app.state.napcat, 'status', lambda: connection)
        connection_path = f'/api/analysis/{aid}/media/connection'
        assert client.get(connection_path).json()['state'] == 'stopped'
        connection.update(running=True, connected=True, account={'uin': '456', 'online': True})
        assert client.get(connection_path).json()['state'] == 'wrongAccount'
        connection['account']['uin'] = '123'
        assert client.get(connection_path).json()['state'] == 'ready'
        saved = client.get(f'/api/napcat/tasks/{ident}').json()['analyses']
        assert saved[0]['analysisId'] == aid and saved[0]['stage'] == 'done'
        from tests._helpers import confirm_text_review
        confirm_text_review(client, aid)
    # The report link survives a process restart without QQ or a live SSE job.
    with TestClient(create_app(str(root))) as client:
        saved = client.get(f'/api/napcat/tasks/{ident}').json()['analyses']
        assert saved[0]['analysisId'] == aid and saved[0]['done']
        assert client.get(f'/api/analysis/{aid}/editor').status_code == 200
        # Upgrade a pre-link task: recover the existing analysis by its input
        # fingerprint instead of forcing another costly capture or calculation.
        (task_folder / 'analyses.json').unlink()
        recovered = client.get(f'/api/napcat/tasks/{ident}').json()['analyses']
        assert aid in [row['analysisId'] for row in recovered]
    paths = init(override=str(root))
    chosen = {'selected':[key], 'options':{}}
    snapshot = {'analysisId':'synthetic', 'provenance':{}}
    # Native download returns the wrong bytes: never publish an asset under
    # the requested MD5 merely because the RPC succeeded.
    class ImageClient:
        def __init__(self, root): pass
        def close(self): pass
        def status(self): return {'account':{'uin':'123'}}
        def query(self, *a, **kw): return {'url':'', 'path':str(pic)}
    monkeypatch.setattr(media, 'Client', ImageClient)
    monkeypatch.setattr(media.cdn.Client, 'acquire', missing_public_original)
    assert media.fetch(paths,snapshot,chosen,source,Job('image'))['ready']==1
    asset = store.state(paths,'synthetic')['assets'][key]
    assert asset['animated'] and asset['frames']==2
    (paths.cache/'napcat-media'/f'{key}.bin').unlink()
    pic.write_bytes(b'wrong image')
    snapshot['analysisId']='wrong-md5'
    assert media.fetch(paths,snapshot,chosen,source,Job('image'))['ready']==0
    assert store.state(paths,'wrong-md5')['assets'][key]['status']=='missing'


def missing_public_original(*args, **kwargs):
    raise ValueError('missing')


def test_media_skips_offline_napcat_and_continues_with_local_and_public_images(tmp_path, monkeypatch):
    from hashlib import md5
    from types import SimpleNamespace

    from PIL import Image
    from app.infra.jobs import Job
    from app.infra.paths import init
    from app.media import store
    from app.napcat import media

    source = tmp_path / 'local.png'
    Image.new('RGB', (8, 8), 'red').save(source)
    local_key = md5(source.read_bytes()).hexdigest()
    public = tmp_path / 'public.png'
    Image.new('RGB', (8, 8), 'blue').save(public)
    public_data = public.read_bytes()
    public_key = md5(public_data).hexdigest()
    missing_keys = ['a' * 32, 'b' * 32]
    wanted = [*missing_keys, local_key, public_key]
    refs = {key: [('1', {})] for key in missing_keys}
    refs[local_key] = [('2', {'sourcePath': str(source)})]
    refs[public_key] = [('3', {})]
    export = SimpleNamespace(meta=SimpleNamespace(raw={'account': '123'}),
                             chat_info=SimpleNamespace(group_id='456'),
                             messages=SimpleNamespace(media=lambda keys: refs, media_occurrences=lambda key: ()))
    status_calls = []

    class OfflineClient:
        def __init__(self, root): pass
        def close(self): pass

        def status(self):
            status_calls.append(True)
            raise media.ConnectionError('unreachable')

        def query(self, *args, **kwargs):
            pytest.fail('An offline bridge should receive no image queries')

    def wait(seconds):
        assert seconds == 0, 'An offline bridge should not trigger a retry delay'
        return False

    monkeypatch.setattr(media, 'Client', OfflineClient)
    def public_original(client, key, refs, cancel, **kwargs):
        if key != public_key:
            return missing_public_original()
        return public_data, 'qq-cdn-md5'

    monkeypatch.setattr(media.cdn.Client, 'acquire', public_original)
    paths = init(override=str(tmp_path / 'data'))
    job = Job('media')
    monkeypatch.setattr(job.cancel_flag, 'wait', wait)
    snapshot = {'analysisId': 'offline-report', 'provenance': {}}
    result = media.fetch(paths, snapshot, {'selected': wanted, 'options': {}}, export, job)
    assert result == {'ready': 2, 'total': 4, 'onlineSkipped': 2}
    assert len(status_calls) == 1
    saved = store.state(paths, snapshot['analysisId'])['assets']
    assert saved[local_key]['status'] == 'ready'
    assert saved[public_key]['evidence'] == 'qq-cdn-md5'
    assert all('已跳过在线获取' in saved[key]['reason'] for key in missing_keys)


def test_media_checks_unsampled_local_refs_and_recovers_after_one_native_timeout(tmp_path, monkeypatch):
    from hashlib import md5
    from types import SimpleNamespace

    from PIL import Image
    from app.infra.jobs import Job
    from app.infra.paths import init
    from app.media import store
    from app.napcat import media

    local_file, native_file = tmp_path / 'local.png', tmp_path / 'native.png'
    Image.new('RGB', (8, 8), 'red').save(local_file)
    Image.new('RGB', (8, 8), 'blue').save(native_file)
    local_key = md5(local_file.read_bytes()).hexdigest()
    native_key = md5(native_file.read_bytes()).hexdigest()
    timed_out_key = 'a' * 32
    wanted = [local_key, timed_out_key, native_key]
    refs = {key: [('1', {})] for key in wanted}
    full = {local_key: [{'sourcePath': str(local_file)}]}
    export = SimpleNamespace(meta=SimpleNamespace(raw={'account': '123'}),
                             chat_info=SimpleNamespace(group_id='456'),
                             messages=SimpleNamespace(media=lambda keys: refs,
                                                      media_occurrences=lambda key: iter(full.get(key, ()))))
    queried = []

    class ImageClient:
        busy = False

        def __init__(self, root): pass
        def close(self): pass

        def status(self):
            busy, self.busy = self.busy, False
            return {'account': {'uin': '123'}, 'busy': busy}

        def query(self, op, account, *, md5, **params):
            queried.append(md5)
            if md5 == timed_out_key:
                self.busy = True
                raise media.BridgeTimeout('timed out')
            assert params['downloadTimeoutMs'] == 7000
            return {'path': str(native_file)}

    monkeypatch.setattr(media, 'Client', ImageClient)
    monkeypatch.setattr(media.cdn.Client, 'acquire', missing_public_original)
    paths = init(override=str(tmp_path / 'data'))
    snapshot = {'analysisId': 'timeout-report', 'provenance': {}}
    result = media.fetch(paths, snapshot, {'selected': wanted, 'options': {}}, export, Job('media'))
    assert result == {'ready': 2, 'total': 3, 'onlineSkipped': 0}
    assert queried == [timed_out_key, native_key]
    saved = store.state(paths, snapshot['analysisId'])['assets']
    assert saved[local_key]['evidence'] == 'napcat-local-md5'
    assert saved[native_key]['evidence'] == 'napcat-download-md5'
    assert '超时' in saved[timed_out_key]['reason']


def test_parallel_media_lookup_keeps_advancing_when_first_request_is_blocked(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from hashlib import md5
    from io import BytesIO
    from threading import Event
    from types import SimpleNamespace

    from PIL import Image
    from app.infra.jobs import Job
    from app.infra.paths import init
    from app.media import store
    from app.napcat import media

    images = {}
    for red in range(5):
        stream = BytesIO()
        Image.new('RGB', (8, 8), (red, 20, 40)).save(stream, format='PNG')
        images[md5(stream.getvalue()).hexdigest()] = stream.getvalue()
    wanted = list(images)
    release, fifth_started = Event(), Event()

    def download(client, key, refs, cancel, **kwargs):
        if key == wanted[0]:
            assert release.wait(10)
            raise ValueError('腾讯图片地址未返回可校验的原图（HTTP 404）')
        if key == wanted[-1]:
            fifth_started.set()
        return images[key], 'qq-cdn-md5'

    monkeypatch.setattr(media.cdn.Client, 'acquire', download)
    paths = init(override=str(tmp_path / 'data'))
    export = SimpleNamespace(meta=SimpleNamespace(raw={'account': '123'}),
                             chat_info=SimpleNamespace(group_id='456'),
                             messages=SimpleNamespace(media=lambda keys: dict.fromkeys(keys, []),
                                                      media_occurrences=lambda key: ()))
    snapshot = {'analysisId': 'parallel-media', 'provenance': {}}
    job = Job('media')
    with ThreadPoolExecutor(max_workers=1) as runner:
        task = runner.submit(media.fetch, paths, snapshot, {'selected': wanted, 'options': {}}, export, job)
        try:
            assert fifth_started.wait(8)
            current = job.snapshot()['mediaProgress']
            assert 1 <= current['processed'] < current['total'] == 5
            assert current['phaseRemainingSeconds'] is not None
        finally:
            release.set()
        assert task.result(timeout=10) == {'ready': 4, 'total': 5, 'onlineSkipped': 0}
    assert job.snapshot()['mediaProgress']['failed'] == 1
    assert job.snapshot()['mediaProgress']['processed'] == 5
    assert 'HTTP 404' in store.state(paths, 'parallel-media')['assets'][wanted[0]]['reason']


def test_external_process_does_not_inherit_packaged_dll_search_path(tmp_path):
    import sys
    import os
    import ctypes
    if sys.platform != 'win32':
        pytest.skip('Windows QQ process ownership')
    from app.napcat.process import OwnedProcess
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.GetDllDirectoryW.argtypes = [ctypes.c_ulong, ctypes.c_wchar_p]
    k.SetDllDirectoryW.argtypes = [ctypes.c_wchar_p]
    before = ctypes.create_unicode_buffer(32768)
    k.GetDllDirectoryW(len(before),before)
    assert k.SetDllDirectoryW(str(tmp_path))
    target = tmp_path / 'child-dll-path.txt'
    code = ('import ctypes,pathlib; b=ctypes.create_unicode_buffer(32768); '
            'ctypes.windll.kernel32.GetDllDirectoryW(len(b),b); '
            f'pathlib.Path({str(target)!r}).write_text(b.value,encoding="utf-8")')
    owner = None
    try:
        owner = OwnedProcess([sys.executable,'-c',code], tmp_path, os.environ.copy())
        owner.process.wait(timeout=20)
        assert owner.process.returncode == 0 and target.read_text(encoding='utf-8') == ''
        restored = ctypes.create_unicode_buffer(32768)
        k.GetDllDirectoryW(len(restored),restored)
        assert restored.value == str(tmp_path)
    finally:
        if owner:
            owner.close()
        k.SetDllDirectoryW(before.value or None)


@pytest.mark.parametrize('failure', ['save', 'thread'])
def test_task_start_failure_releases_cross_instance_lease(tmp_path, monkeypatch, failure):
    from types import SimpleNamespace
    from app.napcat import history
    from app.napcat.locking import Lease
    h = task(tmp_path, Fake())
    h.close()
    manager = Tasks(SimpleNamespace(root=tmp_path))
    def fail(*args, **kwargs):
        raise OSError('synthetic startup failure')
    if failure == 'save':
        monkeypatch.setattr(history, 'atomic_json', fail)
    else:
        monkeypatch.setattr(history.threading.Thread, 'start', fail)
    with pytest.raises(OSError, match='synthetic'):
        manager.start(h.job_id)
    other = Lease(tmp_path / 'tasks.lock')
    try:
        assert other.acquire()
        assert manager.active is None and manager.thread is None
    finally:
        other.release()


@pytest.mark.parametrize('platform', ['win32', 'linux'])
def test_runtime_reports_exited_qq_and_closes_old_owner_before_retry(tmp_path, monkeypatch, platform):
    from types import SimpleNamespace
    from app.napcat import runtime as runtime_module
    monkeypatch.setattr(runtime_module, 'sys', SimpleNamespace(platform=platform))
    runtime = runtime_module.Runtime(SimpleNamespace(root=tmp_path))
    closed = []
    restarted = []
    runtime.owner = SimpleNamespace(running=lambda: False, close=lambda: closed.append(True))
    def offline():
        raise ConnectionError('offline')
    monkeypatch.setattr(runtime.client, 'status', offline)
    monkeypatch.setattr(runtime, 'configured', lambda: True)
    assert '已退出' in runtime.status()['message']
    def restart():
        assert runtime.owner is None
        assert closed == [True]
        restarted.append(True)
        return {'restarted': True}
    monkeypatch.setattr(runtime, '_start_owned', restart)
    try:
        if platform == 'win32':
            assert runtime.start() == {'restarted': True}
            assert restarted == [True]
        else:
            with pytest.raises(ValueError, match='支持 Windows Framework'):
                runtime.start()
            assert not restarted
        assert runtime.owner is None
        assert closed == [True]
    finally:
        runtime.close()


def synthetic_framework(tmp_path):
    from app.napcat.runtime import CORE_FILES
    source = tmp_path / 'Framework'
    source.mkdir()
    for name in CORE_FILES:
        (source / name).write_bytes(b'synthetic')
    qq = tmp_path / 'QQ install' / 'QQ.exe'
    qq.parent.mkdir()
    qq.write_bytes(b'synthetic')
    return source, qq


def test_fresh_runtime_uses_data_directory_and_portable_manifest(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.napcat.runtime import Runtime
    source, qq = synthetic_framework(tmp_path)
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'unwritable-user-area'))
    paths = SimpleNamespace(root=tmp_path / 'data')
    runtime = Runtime(paths)
    monkeypatch.setattr(runtime, 'status', lambda: {})
    assert runtime.home == paths.root / 'napcat/runtime'
    try:
        runtime.prepare(f'"{source}"', f'"{qq.parent}"')
        manifest = json.loads((runtime.root / 'runtime-manifest.json').read_text(encoding='utf-8'))
        assert manifest['runtimeHome'] == 'runtime' and manifest['qq'] == str(qq.resolve())
        moved = tmp_path / 'moved-data'
        paths.root.rename(moved)
        restored = Runtime(SimpleNamespace(root=moved))
        try:
            assert restored.home == moved / 'napcat/runtime'
            assert restored.configured()
        finally:
            restored.close()
        assert not (tmp_path / 'unwritable-user-area').exists()
    finally:
        runtime.close()


def test_repeat_preparation_releases_owned_stage_and_previous_runtime(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.napcat.runtime import Runtime
    source, qq = synthetic_framework(tmp_path)
    runtime = Runtime(SimpleNamespace(root=tmp_path / 'data'))
    monkeypatch.setattr(runtime, 'status', lambda: {})
    try:
        runtime.prepare(source, str(qq))
        runtime.prepare(source, str(qq))
        assert runtime.configured()
        assert not list(runtime.root.glob('previous-*'))
        assert not list(runtime.root.glob('prepare-*'))
    finally:
        runtime.close()


def test_environment_status_prefills_bundled_framework_and_saved_qq(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.napcat.runtime import Runtime, INTEGRATION_REVISION
    source, qq = synthetic_framework(tmp_path)
    runtime = Runtime(SimpleNamespace(root=tmp_path / 'data'))
    runtime.bundled = source
    runtime.root.mkdir(parents=True)
    (runtime.root / 'runtime-manifest.json').write_text(json.dumps({'qq': str(qq)}), encoding='utf-8')
    def offline():
        raise ConnectionError('offline')
    monkeypatch.setattr(runtime.client, 'status', offline)
    try:
        result = runtime.status()
        assert result['frameworkSource'] == str(source)
        assert result['qqPath'] == str(qq.resolve())
        assert result['integrationVersion'] == INTEGRATION_REVISION
        monkeypatch.setattr(runtime, 'status', lambda: {})
        # Empty UI fields use the bundled runtime and the previously valid QQ path.
        runtime.prepare('', '')
        assert runtime.configured()
    finally:
        runtime.close()


@pytest.mark.parametrize('failure, expected', [
    (ValueError('未找到有效的 QQ.exe'), '未找到有效的 QQ.exe'),
    (PermissionError(13, 'denied', 'synthetic-runtime'), 'synthetic-runtime'),
    (OSError(28, 'full'), '磁盘空间不足'),
])
def test_prepare_api_returns_specific_actionable_error(tmp_path, monkeypatch, failure, expected):
    from app.server import create_app
    app = create_app(data_dir=str(tmp_path / 'data'))
    def fail(*args, **kwargs):
        raise failure
    monkeypatch.setattr(app.state.napcat, 'prepare', fail)
    response = TestClient(app).post('/api/napcat/prepare', json={})
    assert response.status_code == 400 and expected in response.json()['message']


@pytest.mark.parametrize('levels', [(4096, None), (8192, 4096), (0, 8192)])
def test_low_integrity_parent_or_launcher_is_rejected_before_start(monkeypatch, levels):
    from app.napcat import process
    monkeypatch.setattr(process, 'integrity_levels', lambda _: levels)
    # Reject before creating a job or process; no token/ACL changes and no
    # repeated QQ crashes just to discover the launch environment is unusable.
    with pytest.raises(ValueError, match='低完整性.*完整 ZIP'):
        process.OwnedProcess(['synthetic.exe'], '.', {})


@pytest.mark.parametrize('levels', [(8192, None), (8192, 8192), (12288, 8192), (None, None)])
def test_ordinary_integrity_environment_has_no_false_startup_warning(monkeypatch, levels):
    from app.napcat import process
    monkeypatch.setattr(process, 'integrity_levels', lambda _: levels)
    assert process.startup_issue('synthetic.exe') == ''


def test_extend_keeps_history_and_fetches_only_new_intervals(tmp_path):
    from types import SimpleNamespace
    from app.napcat.runtime import atomic_json
    fake = Fake([message(1), message(8 * 86400)])
    h = task(tmp_path, fake)
    assert h.run()['messages'] == 1
    ident = h.job_id
    snapshot = json.loads((h.root / 'state.json').read_text(encoding='utf-8'))['dataset']
    atomic_json(h.root / 'analyses.json', [dict(analysisId='saved-editor', stage='done')])
    h.close()
    fake.calls.clear()
    manager = Tasks(SimpleNamespace(root=tmp_path, client=fake))
    result = manager.extend(ident, '2026-01-01', '2026-01-10')
    assert result['messages'] == 1 and result['status'] == 'paused'
    assert result['analyses'][0]['analysisId'] == 'saved-editor'
    h = History(tmp_path, ident, fake, wait=lambda _: None)
    try:
        assert len(open_export(tmp_path,snapshot).messages) == 1
        old = h.db.execute('SELECT status FROM segments WHERE id=1').fetchone()[0]
        assert old == 'complete'
        assert h.run()['messages'] == 2
        starts = [p['start'] for op, p in fake.calls if op == 'history']
        assert starts and min(starts) == BASE + 7 * 86400
        assert manager.get(ident)['analyses'][0]['analysisId'] == 'saved-editor'
    finally:
        h.close()
    fake.account = '999'
    with pytest.raises(AccountChanged):
        manager.extend(ident, '2026-01-01', '2026-01-11')
    assert manager.lease.handle is None


def test_duplicate_capture_reuses_saved_task_and_group_cache_is_account_bound(tmp_path, monkeypatch):
    from app.server import create_app
    root = tmp_path / 'data'
    h = task(root / 'napcat', Fake([message(1)]))
    assert h.run()['status'] == 'complete'
    ident = h.job_id
    h.close()
    app = create_app(str(root))
    fake = Fake()
    def query(*args, **kwargs):
        return [dict(groupCode='456', groupName='Synthetic group', memberCount=12)]
    monkeypatch.setattr(app.state.napcat.client, 'status', fake.status)
    monkeypatch.setattr(app.state.napcat.client, 'query', query)
    client = TestClient(app)
    response = client.post('/api/napcat/tasks', json=dict(group='456', start='2026-01-01', end='2026-01-07'))
    assert response.status_code == 200
    assert response.json()['id'] == ident and response.json()['reused']
    assert len(list((root / 'napcat/tasks').iterdir())) == 1
    groups = client.get('/api/napcat/groups').json()
    assert groups[0]['avatar'] == 'https://p.qlogo.cn/gh/456/456/100'
    def fail(*args, **kwargs):
        raise AssertionError('A cache read must not query the native group list')
    monkeypatch.setattr(app.state.napcat.client, 'query', fail)
    assert client.get('/api/napcat/groups?cached=true').json() == groups
    fake.account = '999'
    assert client.get('/api/napcat/groups?cached=true').json() == []


def test_sparse_ranges_coalesce_without_dropping_messages(tmp_path):
    from datetime import timedelta
    ident = History.create(tmp_path, '123', '456', '测试', '2026-01-01', '2026-06-30')
    messages = []
    for day in range(181):
        raw = message(day + 1)
        raw['msgTime'] = str(BASE + day * 86400 + 10)
        messages.append(raw)
    fake = Fake(messages)
    h = History(tmp_path, ident, fake, wait=lambda _: None)
    try:
        state = h.run()
        assert state['status'] == 'complete' and state['messages'] == len(messages)
        assert any(p['end']-p['start']+1 == 28*86400 for op,p in fake.calls if op == 'history')
        assert state['totalSegments'] < 10
        assert all(p['count'] <= 1000 for _,p in fake.calls)
        assert h.db.execute('SELECT COUNT(DISTINCT id) FROM messages').fetchone()[0] == len(messages)
    finally:
        h.close()


def test_sparse_coalesce_does_not_rewrite_started_or_failed_segments(tmp_path):
    ident = History.create(tmp_path, '123', '456', '测试', '2026-01-01', '2026-03-01')
    h = History(tmp_path, ident, Fake(), wait=lambda _: None)
    try:
        rows = h.db.execute('SELECT * FROM segments ORDER BY start').fetchall()
        with h.db:
            h.db.execute('UPDATE segments SET cursor=123,pages=1,status="running" WHERE id=?', (rows[2]['id'],))
        h.coalesce_pending(rows[0])
        assert h.db.execute('SELECT COUNT(*) FROM segments').fetchone()[0] == len(rows)
        assert h.db.execute('SELECT cursor FROM segments WHERE id=?', (rows[2]['id'],)).fetchone()[0] == 123
        with h.db:
            h.db.execute('UPDATE segments SET cursor=0,pages=0,status="failed",error="retry" WHERE id=?', (rows[2]['id'],))
        h.coalesce_pending(rows[0])
        assert h.db.execute('SELECT COUNT(*) FROM segments').fetchone()[0] == len(rows)
    finally:
        h.close()


@pytest.mark.parametrize('native_seconds, allowance, expected_weeks', [(30, True, 3), (80, True, 1), (30, False, 1)])
def test_dense_ranges_coalesce_only_within_measured_budget(tmp_path, native_seconds, allowance, expected_weeks):
    ident = History.create(tmp_path, '123', '456', '测试', '2026-01-01', '2026-03-31')
    h = History(tmp_path, ident, Fake(), wait=lambda _: None)
    try:
        with h.db:
            h.db.execute('UPDATE segments SET status="complete",pages=8 WHERE start=?', (BASE,))
        first = h.db.execute('SELECT * FROM segments WHERE start=?', (BASE,)).fetchone()
        h.allow_dense_merge = allowance
        h.coalesce_pending(first, history_seconds=native_seconds)
        next_range = h.db.execute('SELECT * FROM segments WHERE status="pending" ORDER BY start LIMIT 1').fetchone()
        assert next_range['start'] == first['end'] + 1
        assert next_range['end'] - next_range['start'] + 1 == expected_weeks * 7 * 86400
        assert h.metrics.get('denseSegmentsCombined', 0) == expected_weeks - 1
    finally:
        h.close()


def test_extension_committed_before_state_crash_is_recovered(tmp_path):
    from types import SimpleNamespace
    h = task(tmp_path, Fake([message(1)]))
    assert h.run()['status'] == 'complete'
    spec = dict(h.spec, end=h.spec['end']+7*86400)
    with h.db:
        h.db.execute('INSERT INTO segments(task_id,start,end) VALUES(?,?,?)', (h.job_id,h.spec['end']+1, spec['end']))
        h.db.execute('UPDATE capture_tasks SET spec=? WHERE id=?', (json.dumps(spec),h.job_id))
    h.close()  # Simulates a crash before history.state('paused').
    tasks = Tasks(SimpleNamespace(root=tmp_path))
    state = tasks.get(h.job_id)
    assert state['status'] == 'paused' and state['spec']['end'] == spec['end']
    assert state['totalSegments'] == 2 and state['completedSegments'] == 1


def test_native_static_transcode_evidence_cache_and_preview_rejection(tmp_path):
    from hashlib import md5
    from io import BytesIO
    from PIL import Image
    from app.napcat.media import accept_image, read_cache, save_cache
    key = 'a'*32
    stream = BytesIO()
    Image.new('RGB', (80, 60), 'red').save(stream, format='JPEG')
    data = stream.getvalue()
    source = tmp_path / 'Pic' / 'Ori' / (key+'.png')
    source.parent.mkdir(parents=True)
    pic = dict(picType=1000, picWidth=80, picHeight=60, thumbPath={'0':str(source)})
    assert md5(data).hexdigest() != key
    assert accept_image(data, key, pic, source=str(source)) == 'reencoded'
    for static_type in (1001, 1003):
        assert accept_image(data, key, {**pic,'picType':static_type}, source=str(source)) == 'reencoded'
    for bad_pic, path in [
        ({**pic,'picType':2000}, source),
        ({**pic,'picType':2001}, source),
        ({**pic,'picType':1002}, source),
        ({**pic,'picType':None}, source),
        ({**pic,'picWidth':40}, source),
        ({**pic,'thumbPath':{'1':str(source)}}, source),
        (pic, source.parent/'unknown.png'),
        (pic, source.parent.parent/'Thumb'/(key+'.png')),
    ]:
        with pytest.raises(ValueError):
            accept_image(data, key, bad_pic, source=str(path))
    with pytest.raises(ValueError):
        accept_image(data, key, pic)
    assert accept_image(data, key, pic, bound=True) == 'reencoded'
    cached = tmp_path/'cache'/(key+'.bin')
    save_cache(cached, data, '123', 'napcat-message-source-reencoded')
    assert read_cache(cached, key, '123', [('1',pic)])[0] == data
    with pytest.raises(ValueError):
        read_cache(cached, key, 'other-account', [('1',pic)])
    with pytest.raises(ValueError):
        read_cache(cached, key, '123', [('1',{**pic,'picType':2000})])
    cached.write_bytes(data+b'tamper')
    with pytest.raises(ValueError):
        read_cache(cached, key, '123', [('1',pic)])


def test_forward_record_budget_rolls_back_raw_version(tmp_path,monkeypatch):
    from app.napcat.client import NativeError
    raw = message(1)
    raw['elements'] = [dict(multiForwardMsgElement=dict(resId='forward'))]
    fake = Fake([raw])
    h = task(tmp_path, fake)
    row = h.db.execute('SELECT * FROM segments').fetchone()
    h.save(row, h.validate([raw], row), 1)
    from app.corpus import store
    raw_count = h.db.execute('SELECT COUNT(*) FROM raw_records').fetchone()[0]
    monkeypatch.setattr(store,'MAX_RECORD_BYTES',10)
    fake.hook = lambda op,p: dict(result=0,msgList=[message(2)]) if op == 'forwards' else None
    try:
        with pytest.raises(ValueError, match='单条'):
            h.enrich()
        assert h.db.execute('SELECT COUNT(*) FROM raw_records').fetchone()[0] == raw_count
        assert h.message_count == 1
    finally:
        h.close()


def test_native_source_cache_eviction_keeps_report_assets(tmp_path):
    import os
    from app.napcat.media import prune_cache
    folder = tmp_path/'cache'
    folder.mkdir()
    for i in range(3):
        path = folder/(str(i)*32+'.bin')
        path.write_bytes(b'image')
        path.with_suffix('.json').write_text('{}')
        os.utime(path, (100+i,100+i))
    unrelated=folder/'not-owned.bin'
    unrelated.write_bytes(b'keep')
    report=tmp_path/'assets'/'saved.webp'
    report.parent.mkdir();report.write_bytes(b'report')
    prune_cache(folder, max_bytes=10, max_files=2)
    assert not (folder/('0'*32+'.bin')).exists()
    assert not (folder/('0'*32+'.json')).exists()
    assert (folder/('2'*32+'.bin')).exists()
    assert unrelated.read_bytes() == b'keep' and report.read_bytes() == b'report'

@pytest.mark.parametrize('already_prepared', [False, True])
def test_napcat_launch_requires_explicit_start_request(tmp_path, monkeypatch, already_prepared):
    from app.server import create_app
    from app.infra import paths

    # Include a bundled Framework so first-run preparation is exercised too.
    program = tmp_path / 'program'
    (program / 'napcat-runtime').mkdir(parents=True)
    monkeypatch.setattr(paths, 'program_dir', lambda: program)
    app = create_app(str(tmp_path / 'data'))
    runtime = app.state.napcat
    prepared = already_prepared
    starts = []
    preparations = []

    def prepare(source, qq=''):
        nonlocal prepared
        preparations.append((source, qq))
        prepared = True

    def status():
        return dict(prepared=prepared, running=bool(starts), connected=False,
                    account=None, message='manual startup')

    def start():
        starts.append(True)
        return status()

    monkeypatch.setattr(runtime, 'configured', lambda: prepared)
    monkeypatch.setattr(runtime, 'prepare', prepare)
    monkeypatch.setattr(runtime, 'status', status)
    monkeypatch.setattr(runtime, 'start', start)
    with TestClient(app) as client:
        assert len(preparations) == (0 if already_prepared else 1)
        assert starts == []
        # Opening/reloading pages and polling status must never launch QQ.
        for _ in range(2):
            client.get('/')
            assert client.get('/api/napcat/status').json()['running'] is False
        response = client.post('/api/napcat/prepare', json={'source': 'framework', 'qq': 'QQ.exe'})
        assert response.status_code == 200
        assert response.json()['prepared'] is True
        assert starts == []
        response = client.post('/api/napcat/start')
        assert response.status_code == 200 and response.json()['running'] is True
        assert len(starts) == 1


def test_atomic_state_retries_transient_windows_sharing_and_cleans_failure(tmp_path,monkeypatch):
    from app.napcat import runtime
    target = tmp_path/'state.json'
    runtime.atomic_json(target,{'stage':'old'})
    replace = runtime.os.replace
    attempts = []
    def transient(source,destination):
        attempts.append(1)
        if len(attempts)<3: raise PermissionError('sharing violation')
        return replace(source,destination)
    monkeypatch.setattr(runtime.os,'replace',transient)
    monkeypatch.setattr(runtime.time,'sleep',lambda seconds:None)
    runtime.atomic_json(target,{'stage':'new'})
    assert len(attempts)==3 and json.loads(target.read_text())=={'stage':'new'}
    def blocked(source,destination): raise PermissionError('permanent')
    monkeypatch.setattr(runtime.os,'replace',blocked)
    with pytest.raises(PermissionError): runtime.atomic_json(target,{'stage':'failed'})
    assert json.loads(target.read_text())=={'stage':'new'}
    assert not list(tmp_path.glob('*.tmp'))


def test_validation_diagnostics_report_shape_deltas_counts_and_query_mode(tmp_path):
    zero_seq = dict(message(1), msgSeq='0', msgType=5, subMsgType=12, sendStatus=3)
    h = task(tmp_path / 'zero', Fake([zero_seq]))
    try:
        state = h.run()
        assert state['status'] == 'paused'
        ev = state['diagnostic']['evidence']
        assert state['diagnostic']['code'] == 'acquire.page.invalid_field'
        assert ev['field'] == 'msgSeq'
        assert ev['valueType'] == 'str'
        assert ev['valueShape'] == 'zero'
        assert ev['invalidCount'] == 1 and ev['validCount'] == 0
        assert ev['msgType'] == 5 and ev['subMsgType'] == 12 and ev['sendStatus'] == 3
        assert ev['queryMode'] == 'initial'
    finally:
        h.close()

    ms_time = dict(message(2), msgTime=str((BASE + 10) * 1000))
    fake2 = Fake()
    fake2.hook = lambda op, params: dict(result=0, msgList=[ms_time]) if op == 'history' else None
    h2 = task(tmp_path / 'ms', fake2)
    try:
        state = h2.run()
        assert state['status'] == 'paused'
        ev = state['diagnostic']['evidence']
        assert state['diagnostic']['code'] == 'acquire.page.time_out_of_range'
        assert ev['direction'] == 'after'
        assert ev['timeDigits'] == 13
        assert ev['timeDeltaSeconds'] > 0
        assert ev['invalidCount'] == 1 and ev['validCount'] == 0
    finally:
        h2.close()

    wrong_chat = dict(message(3), chatType=1)
    h3 = task(tmp_path / 'chat', Fake([wrong_chat]))
    try:
        state = h3.run()
        assert state['status'] == 'paused'
        ev = state['diagnostic']['evidence']
        assert state['diagnostic']['code'] == 'acquire.page.peer_mismatch'
        assert ev['field'] == 'chatType'
        assert ev['valueShape'] == 'mismatch'
        assert ev['chatType'] == 1
    finally:
        h3.close()


def test_mixed_unsequenced_local_message_is_skipped_with_warning(tmp_path):
    real = [message(i) for i in range(1, 6)]
    local_tip = dict(message(99), msgSeq='0', msgType=5, sendStatus=3)
    fake = Fake(real)

    def inject_local(op, params):
        if op == 'history' and not params.get('ascending') and params.get('cursor') == '0':
            return dict(result=0, msgList=[real[-1], local_tip, *reversed(real[:-1])])

    fake.hook = inject_local
    h = task(tmp_path, fake)
    try:
        state = h.run()
        assert state['status'] == 'complete_with_warnings'
        assert state['messages'] == 5
        assert '无序号本地消息' in state['message']
        verification = json.loads((h.root / 'verification.json').read_text(encoding='utf-8'))
        assert verification['anomalies']['skippedUnsequenced'] >= 1
    finally:
        h.close()


def test_boundary_ignores_stray_out_of_order_record_and_rejects_all_newer_page(tmp_path):
    m1, m2, stray = message(1), message(2), message(3)
    fake = Fake([m1, m2])

    def inject_boundary_stray(op, params):
        if op == 'history' and params.get('cursor') in ('0', '2') and params.get('count') != 10:
            return dict(result=0, msgList=[m2])
        if op == 'historyById':
            return dict(result=0, msgList=[stray, m2, m1])

    fake.hook = inject_boundary_stray
    h = task(tmp_path / 'stray', fake)
    try:
        state = h.run()
        assert state['status'] == 'complete_with_warnings'
        assert state['messages'] == 2
        assert state['anomalies']['skippedOutOfOrder'] >= 1
    finally:
        h.close()

    # If every record returned by historyById has seq > cursor, fail with diagnostics.
    h2 = task(tmp_path / 'all-newer', Fake([m1, m2]))
    try:
        with pytest.raises(DiagnosticError) as caught:
            h2.validate([message(5), message(6)], cursor=2, stage='boundary', query_mode='history_by_id')
        assert caught.value.code == 'acquire.page.cursor_out_of_range'
        assert caught.value.stage == 'boundary'
        assert caught.value.evidence['queryMode'] == 'history_by_id'
        assert caught.value.evidence['invalidCount'] == 2 and caught.value.evidence['validCount'] == 0
    finally:
        h2.close()


def test_boundary_falls_back_to_existing_older_seq_when_decremented_cursor_resets(tmp_path):
    older, newer = message(10), message(20)
    fake = Fake([older, newer])

    def missing_cursor_fallback(op, params):
        if op == 'history' and not params.get('ascending') and params.get('count') != 10:
            if params['cursor'] in ('0', '20'):
                return dict(result=0, msgList=[newer])
            if params['cursor'] == '19':
                # Simulate NTQQ ignoring missing msgSeq=19 and restarting from newest.
                return dict(result=0, msgList=[newer])

    fake.hook = missing_cursor_fallback
    h = task(tmp_path, fake)
    try:
        state = h.run()
        assert state['status'] == 'complete'
        assert state['messages'] == 2
        assert state['metrics']['boundaryCursorFallbacks'] == 1
        assert any(op == 'history' and p.get('cursor') == '10' for op, p in fake.calls)
    finally:
        h.close()


def test_mid_segment_before_start_page_closes_cleanly_while_initial_before_start_fails(tmp_path):
    before = dict(message(1), msgTime=str(BASE - 10))
    inside = message(2)
    fake = Fake([inside])

    def return_before_on_cursor(op, params):
        if op == 'history' and not params.get('ascending') and params.get('cursor') == '1':
            return dict(result=0, msgList=[before])

    fake.hook = return_before_on_cursor
    h = task(tmp_path / 'mid', fake)
    try:
        state = h.run()
        assert state['status'] == 'complete_with_warnings'
        assert state['messages'] == 1
    finally:
        h.close()

    # On cursor=0 (initial page), an all-before-start page must still fail.
    fake2 = Fake([inside])
    fake2.hook = lambda op, params: dict(result=0, msgList=[before]) if op == 'history' else None
    h2 = task(tmp_path / 'initial', fake2)
    try:
        state = h2.run()
        assert state['status'] == 'paused'
        assert state['diagnostic']['code'] == 'acquire.page.time_out_of_range'
        assert state['diagnostic']['evidence']['direction'] == 'before'
        assert state['diagnostic']['evidence']['timeDeltaSeconds'] == 10
    finally:
        h2.close()


def test_gap_probe_tolerates_small_time_skew_and_skips_non_peer_probe_anomaly(tmp_path):
    messages = [message(i) for i in range(1, 251)]
    # Shift one message inside the gap 2 seconds earlier than prev_ts (within GAP_WINDOW_SLACK).
    skewed = dict(messages[100], msgTime=str(int(messages[78]['msgTime']) - 2))
    gap_slice = list(reversed([*messages[78:100], skewed, *messages[101:146]]))
    fake = Fake(messages[:79] + messages[145:])
    fake.hook = lambda op, p: dict(result=0, msgList=gap_slice) if op == 'history' and p['count'] == 100 else None
    h = task(tmp_path / 'skew', fake)
    try:
        state = h.run()
        assert state['status'] == 'complete'
        assert state['messages'] == 250
    finally:
        h.close()

    # A gap probe returning only far-out-of-range same-group messages should skip the probe, not pause capture.
    bad_time = dict(messages[145], msgTime=str(BASE + 10 * 86400))
    fake2 = Fake(messages[:79] + messages[145:])
    fake2.hook = lambda op, p: dict(result=0, msgList=[bad_time]) if op == 'history' and p['count'] == 100 else None
    h2 = task(tmp_path / 'skip', fake2)
    try:
        state = h2.run()
        assert state['status'] == 'complete_with_warnings'
        assert state['messages'] == 184
        assert state['anomalies']['skippedGapProbes'] == 1
        assert '缺口补查' in state['message']
    finally:
        h2.close()


def test_runtime_distinguishes_waiting_login_from_injection_timeout(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.napcat import process as process_module
    from app.napcat import runtime as runtime_module

    source, qq = synthetic_framework(tmp_path)
    runtime = runtime_module.Runtime(SimpleNamespace(root=tmp_path / 'data'))
    monkeypatch.setattr(runtime, 'configured', lambda: True)
    monkeypatch.setattr(runtime.client, 'status', lambda: (_ for _ in ()).throw(ConnectionError('offline')))
    monkeypatch.setattr(process_module, 'file_version', lambda _path: '9.9.38.10000')
    monkeypatch.setattr(runtime, 'saved_qq', lambda: qq)

    now = [100.0]
    monkeypatch.setattr(runtime_module.time, 'monotonic', lambda: now[0])
    running_flag = [True]
    runtime.owner = SimpleNamespace(running=lambda: running_flag[0], close=lambda: None, pids=lambda: {101})
    runtime.started_at = 100.0

    try:
        now[0] = 105.0
        early = runtime.status()
        assert early['running'] is True
        assert early['connected'] is False
        assert early['injectionTimedOut'] is False
        assert early['message'] == '正在启动或等待 QQ 登录'

        now[0] = 125.0
        timed_out = runtime.status()
        assert timed_out['running'] is True
        assert timed_out['connected'] is False
        assert timed_out['injectionTimedOut'] is True
        assert '注入未生效' in timed_out['message']
        assert '火绒' in timed_out['message']
        assert '托盘' in timed_out['message']
        assert 'runtime/logs/napcat-launcher.log' in timed_out['message']
        assert timed_out['qqVersion'] == '9.9.38.10000'
        assert '高于' in timed_out['qqVersionWarning']
        assert '高于' in timed_out['message']

        running_flag[0] = False
        exited = runtime.status()
        assert exited['injectionTimedOut'] is False
        assert '已退出' in exited['message']
        assert runtime.started_at is None

        runtime.started_at = 100.0
        running_flag[0] = True
        monkeypatch.setattr(runtime.client, 'status', lambda: {'account': {'uin': '123', 'nick': 'Bot', 'online': True}})
        recovered = runtime.status()
        assert recovered['connected'] is True
        assert recovered['injectionTimedOut'] is False

        runtime.stop()
        assert runtime.started_at is None
    finally:
        runtime.close()


def test_start_rejects_lingering_qq_process_and_allows_clean_start(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.napcat import process as process_module
    from app.napcat import runtime as runtime_module

    source, qq = synthetic_framework(tmp_path)
    runtime = runtime_module.Runtime(SimpleNamespace(root=tmp_path / 'data'))
    monkeypatch.setattr(process_module, 'file_version', lambda _path: '9.9.30.12345')
    runtime.prepare(source, str(qq))
    endpoint = runtime.root / 'endpoint.json'
    endpoint.write_text('{"stale": true}', encoding='utf-8')

    spawned = []
    monkeypatch.setattr(runtime_module, 'sys', SimpleNamespace(platform='win32'))
    monkeypatch.setattr(process_module, 'find_running_processes', lambda name='QQ.exe', exclude_pids=(): [4242])
    monkeypatch.setattr(process_module, 'OwnedProcess', lambda *args, **kwargs: spawned.append((args, kwargs)))

    try:
        with pytest.raises(ValueError, match='已有运行中的 QQ 进程.*系统托盘完全退出 QQ'):
            runtime.start()
        assert not spawned
        assert endpoint.is_file()
        assert '已有运行中的 QQ 进程' in runtime.error
        assert runtime.lease.handle is None

        monkeypatch.setattr(process_module, 'find_running_processes', lambda name='QQ.exe', exclude_pids=(): [])
        class FakeOwner:
            def __init__(self, command, cwd, env, log_path=None):
                self.command = command
                self.cwd = cwd
                self.env = env
                self.log_path = log_path
                self.process = SimpleNamespace(pid=999)
                spawned.append((command, log_path))
            def running(self):
                return True
            def pids(self):
                return {999}
            def close(self):
                pass
        monkeypatch.setattr(process_module, 'OwnedProcess', FakeOwner)
        monkeypatch.setattr(runtime.client, 'status', lambda: (_ for _ in ()).throw(ConnectionError('offline')))

        status = runtime.start()
        assert len(spawned) == 1
        assert spawned[0][1] == runtime.launcher_log_path()
        assert not endpoint.exists()
        assert runtime.started_at is not None
        assert status['running'] is True
    finally:
        runtime.close()


def test_find_running_processes_filters_excluded_pids(tmp_path, monkeypatch):
    import sys
    import os
    if sys.platform != 'win32':
        pytest.skip('Windows process enumeration')
    from app.napcat import process as process_module

    exe_name = Path(sys.executable).name
    pid = os.getpid()
    found = process_module.find_running_processes(exe_name)
    assert pid in found
    filtered = process_module.find_running_processes(exe_name, exclude_pids={pid})
    assert pid not in filtered


def test_owned_process_writes_and_overwrites_launcher_log_without_leaking_handle(tmp_path):
    import sys
    import os
    if sys.platform != 'win32':
        pytest.skip('Windows QQ process ownership')
    from app.napcat.process import OwnedProcess

    log_path = tmp_path / 'logs' / 'napcat-launcher.log'
    first = OwnedProcess(
        [sys.executable, '-c', 'import sys; print("first-stdout"); print("first-stderr", file=sys.stderr)'],
        tmp_path, os.environ.copy(), log_path=log_path,
    )
    try:
        first.process.wait(timeout=20)
        assert first.process.returncode == 0
    finally:
        first.close()

    first_text = log_path.read_text(encoding='utf-8')
    assert 'first-stdout' in first_text and 'first-stderr' in first_text

    second = OwnedProcess(
        [sys.executable, '-c', 'print("second-run")'],
        tmp_path, os.environ.copy(), log_path=log_path,
    )
    try:
        second.process.wait(timeout=20)
        assert second.process.returncode == 0
    finally:
        second.close()

    second_text = log_path.read_text(encoding='utf-8')
    assert 'second-run' in second_text
    assert 'first-stdout' not in second_text
    log_path.unlink()
    assert not log_path.exists()


def test_owned_process_closes_log_handle_on_popen_failure(tmp_path, monkeypatch):
    import sys
    if sys.platform != 'win32':
        pytest.skip('Windows QQ process ownership')
    from app.napcat import process as process_module

    log_path = tmp_path / 'logs' / 'napcat-launcher.log'
    monkeypatch.setattr(process_module, 'startup_issue', lambda _: '')
    def fail_popen(*args, **kwargs):
        raise OSError('synthetic spawn error')
    monkeypatch.setattr(process_module.subprocess, 'Popen', fail_popen)

    with pytest.raises(OSError, match='synthetic spawn error'):
        process_module.OwnedProcess(['synthetic.exe'], tmp_path, {}, log_path=log_path)

    log_path.unlink()
    assert not log_path.exists()


def test_prepare_enables_info_file_log_level(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.napcat import process as process_module
    from app.napcat.runtime import Runtime

    source, qq = synthetic_framework(tmp_path)
    monkeypatch.setattr(process_module, 'file_version', lambda _path: '9.9.30.12345')
    runtime = Runtime(SimpleNamespace(root=tmp_path / 'data'))
    monkeypatch.setattr(runtime, 'status', lambda: {})
    try:
        runtime.prepare(source, str(qq))
        cfg = json.loads((runtime.home / 'config' / 'napcat.json').read_text(encoding='utf-8'))
        assert cfg['fileLog'] is True
        assert cfg['consoleLog'] is False
        assert cfg['fileLogLevel'] == 'info'
    finally:
        runtime.close()


@pytest.mark.parametrize('raw, expected_tuple, expected_kind', [
    ('9.9.21', (9, 9, 21), 'low'),
    ('9.9.21.99999', (9, 9, 21), 'low'),
    ('9.9.22', (9, 9, 22), 'ok'),
    ('9.9.22.39038', (9, 9, 22), 'ok'),
    ('9.9.30.12345', (9, 9, 30), 'ok'),
    ('9.9.37', (9, 9, 37), 'ok'),
    ('9.9.37.54276', (9, 9, 37), 'ok'),
    ('9.9.37-54276', (9, 9, 37), 'ok'),
    ('9.9.38', (9, 9, 38), 'high'),
    ('9.9.38.10000', (9, 9, 38), 'high'),
    ('10.0.0.1', (10, 0, 0), 'high'),
    ('', None, 'ok'),
    (None, None, 'ok'),
    ('invalid', None, 'ok'),
])
def test_qq_version_parsing_and_compatibility_warnings(raw, expected_tuple, expected_kind):
    from app.napcat.runtime import parse_qq_version, qq_version_warning

    assert parse_qq_version(raw) == expected_tuple
    warning = qq_version_warning(raw)
    if expected_kind == 'ok':
        assert warning == ''
    elif expected_kind == 'low':
        assert '低于' in warning and '9.9.22 ~ 9.9.37' in warning
    else:
        assert '高于' in warning and '9.9.22 ~ 9.9.37' in warning


def test_file_version_reads_executable_and_handles_synthetic_file(tmp_path):
    import sys
    if sys.platform != 'win32':
        pytest.skip('Windows PE version info')
    from app.napcat.process import file_version

    py_ver = file_version(sys.executable)
    assert py_ver is not None and len(py_ver.split('.')) >= 3

    fake_exe = tmp_path / 'QQ.exe'
    fake_exe.write_bytes(b'not-a-pe-file')
    assert file_version(fake_exe) is None
    assert file_version(tmp_path / 'missing.exe') is None


def test_prepare_and_status_expose_non_blocking_qq_version_warning(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.napcat import process as process_module
    from app.napcat.runtime import Runtime

    source, qq = synthetic_framework(tmp_path)
    monkeypatch.setattr(process_module, 'file_version', lambda _path: '9.9.40.60000')
    runtime = Runtime(SimpleNamespace(root=tmp_path / 'data'))
    monkeypatch.setattr(runtime.client, 'status', lambda: (_ for _ in ()).throw(ConnectionError('offline')))
    try:
        status = runtime.prepare(source, str(qq))
        assert runtime.configured()
        manifest = json.loads((runtime.root / 'runtime-manifest.json').read_text(encoding='utf-8'))
        assert manifest['qqVersion'] == '9.9.40.60000'
        assert status['qqVersion'] == '9.9.40.60000'
        assert '高于' in status['qqVersionWarning'] and '9.9.22 ~ 9.9.37' in status['qqVersionWarning']
    finally:
        runtime.close()


def test_paged_all_zero_sent_tail_resumes_from_checkpoint_and_ignores_seq_gaps(tmp_path):
    sequenced = [dict(message(i, seq=100000 + i), msgTime=str(BASE + 1000 + i), sendStatus=2) for i in range(1, 51)]
    tail_zero = [
        dict(message(1000 + i), msgSeq='0', msgTime=str(BASE + i), msgType=2, subMsgType=1, sendStatus=2)
        for i in range(1, 68)
    ]
    fake = Fake([*sequenced, *tail_zero], cap=100)
    h = task(tmp_path, fake)
    try:
        # Simulate resuming from an existing paused checkpoint where sequenced messages were saved
        # and the next paged query hits a 67-item all-zero msgSeq tail.
        row = h.db.execute('SELECT * FROM segments WHERE task_id=?', (h.job_id,)).fetchone()
        h.corpus.ingest(sequenced, checkpoint=(h.job_id, row['id'], 100001))
        h.message_count = h.count()

        state = h.run()
        assert state['status'] == 'complete_with_warnings'
        assert state['messages'] == 117
        assert '已收录 67 条无序号历史消息（不参与序号缺口核验）' in state['message']
        assert h.gaps() == []
        verification = json.loads((h.root / 'verification.json').read_text(encoding='utf-8'))
        assert verification['anomalies']['savedUnsequenced'] == 67
        assert verification['coverage']['suspectedGaps'] == 0
    finally:
        h.close()


def test_mixed_zero_seq_and_boundary_keep_cursor_positive(tmp_path):
    m1 = dict(message(1, seq=10), msgTime=str(BASE + 10), sendStatus=2)
    m2a = dict(message(2, seq=20), msgTime=str(BASE + 20), sendStatus=2)
    m2b = dict(message(3, seq=20), msgTime=str(BASE + 21), sendStatus=2)
    sent_zero = dict(message(4), msgSeq='0', msgTime=str(BASE + 5), msgType=2, subMsgType=1, sendStatus=2)
    local_zero = dict(message(5), msgSeq='0', msgTime=str(BASE + 6), msgType=5, sendStatus=3)
    fake = Fake([m1, m2a, m2b, sent_zero])

    def hook(op, params):
        if op == 'history' and not params.get('ascending') and params.get('count') != 10:
            if params['cursor'] == '0':
                return dict(result=0, msgList=[m2b, local_zero, sent_zero])
            if params['cursor'] == '20':
                return dict(result=0, msgList=[m2b])
            if params['cursor'] == '19':
                return dict(result=0, msgList=[m1])
        if op == 'historyById':
            return dict(result=0, msgList=[m2b, sent_zero, m2a, m1])

    fake.hook = hook
    h = task(tmp_path, fake)
    try:
        state = h.run()
        assert state['status'] == 'complete_with_warnings'
        assert state['messages'] == 4
        assert state['anomalies']['savedUnsequenced'] == 1
        assert state['anomalies']['skippedUnsequenced'] >= 1
        assert any(op == 'history' and p.get('cursor') == '19' for op, p in fake.calls)
    finally:
        h.close()


def test_full_page_all_zero_sent_messages_split_by_time(tmp_path):
    zero_msgs = [
        dict(message(i), msgSeq='0', msgTime=str(BASE + i * 3600), msgType=2, subMsgType=1, sendStatus=2)
        for i in range(1, 121)
    ]
    fake = Fake(zero_msgs, cap=50)
    h = task(tmp_path, fake)
    h.page_size = 50
    try:
        state = h.run()
        assert state['status'] == 'complete_with_warnings'
        assert state['messages'] == 120
        assert state['anomalies']['savedUnsequenced'] == 120
        assert state['totalSegments'] > 1
    finally:
        h.close()


def test_paged_all_zero_unsequenced_local_tail_closes_without_deadlock(tmp_path):
    real = [dict(message(i, seq=10 + i), msgTime=str(BASE + 10 + i), sendStatus=2) for i in range(1, 6)]
    local_only = [dict(message(90 + i), msgSeq='0', msgTime=str(BASE + i), msgType=5, sendStatus=3) for i in range(1, 4)]
    fake = Fake(real)

    def hook(op, params):
        if op == 'history' and not params.get('ascending') and params.get('count') != 10:
            if params['cursor'] == '11':
                return dict(result=0, msgList=local_only)
        if op == 'history' and params.get('ascending') and params.get('count') == 10:
            return dict(result=0, msgList=local_only)

    fake.hook = hook
    h = task(tmp_path, fake)
    try:
        row = h.db.execute('SELECT * FROM segments WHERE task_id=?', (h.job_id,)).fetchone()
        h.corpus.ingest(real, checkpoint=(h.job_id, row['id'], 11))
        h.message_count = h.count()

        state = h.run()
        assert state['status'] == 'complete_with_warnings'
        assert state['messages'] == 5
        assert state['anomalies']['skippedUnsequenced'] >= 3
        assert 'savedUnsequenced' not in state.get('anomalies', {})
    finally:
        h.close()


def _create_multiplatform_napcat_source(root: Path) -> tuple[Path, list[Path], list[Path]]:
    from app.napcat.runtime import CORE_FILES

    root.mkdir(parents=True, exist_ok=True)
    for name in CORE_FILES:
        (root / name).write_bytes(
            b'const OFFICIAL_PLUGIN_IDS = /* @__PURE__ */ new Set([]);' if name == 'napcat.mjs' else b'synthetic'
        )
    native = root / 'native'
    kept_rels = [
        Path('dpapi/win32-x64/@primno+dpapi.node'),
        Path('ffmpeg/ffmpegAddon.win32.x64.node'),
        Path('napi2native/ffmpeg.dll'),
        Path('napi2native/napi2native.win32.x64.node'),
        Path('packet/MoeHoo.win32.x64.node'),
        Path('pty/win32.x64/conpty.node'),
        Path('pty/win32.x64/winpty-agent.exe'),
        Path('pty/win32.x64/winpty.dll'),
    ]
    foreign_rels = [
        Path('dpapi/win32-arm64/@primno+dpapi.node'),
        Path('ffmpeg/ffmpegAddon.linux.x64.node'),
        Path('ffmpeg/ffmpegAddon.darwin.arm64.node'),
        Path('napi2native/napi2native.linux.x64.node'),
        Path('napi2native/napi2native.darwin.arm64.node'),
        Path('packet/MoeHoo.linux.arm64.node'),
        Path('packet/MoeHoo.darwin.x64.node'),
        Path('pty/linux.x64/pty.node'),
    ]
    for rel in kept_rels + foreign_rels:
        path = native / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'bin')
    return root, kept_rels, foreign_rels


def test_package_napcat_prunes_foreign_native_binaries_by_default_and_passes_prepare(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.napcat.runtime import Runtime
    from tools.package_napcat import package

    source, kept_rels, foreign_rels = _create_multiplatform_napcat_source(tmp_path / 'source')
    qq = tmp_path / 'QQ.exe'
    qq.write_bytes(b'synthetic')

    deployment = package(source, tmp_path / 'deployment')
    for rel in kept_rels:
        assert (deployment / 'native' / rel).is_file()
    for rel in foreign_rels:
        assert not (deployment / 'native' / rel).exists()
    assert not (deployment / 'native' / 'dpapi' / 'win32-arm64').exists()
    assert not (deployment / 'native' / 'pty' / 'linux.x64').exists()

    dist_manifest = json.loads((deployment / 'distribution.json').read_text(encoding='utf-8'))
    for rel in kept_rels:
        assert f'native/{rel.as_posix()}' in dist_manifest['files']
    for rel in foreign_rels:
        assert f'native/{rel.as_posix()}' not in dist_manifest['files']

    runtime = Runtime(SimpleNamespace(root=tmp_path / 'data'))
    runtime.home = tmp_path / 'managed'
    monkeypatch.setattr(runtime, 'status', lambda: {})
    try:
        runtime.prepare(deployment, str(qq))
        for rel in kept_rels:
            assert (runtime.home / 'native' / rel).is_file()
        for rel in foreign_rels:
            assert not (runtime.home / 'native' / rel).exists()
    finally:
        runtime.close()


def test_package_napcat_all_platforms_and_windows_runtime_prepare_pruning(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace
    from app.napcat.runtime import Runtime
    from tools.package_napcat import package

    source, kept_rels, foreign_rels = _create_multiplatform_napcat_source(tmp_path / 'source')
    qq = tmp_path / 'QQ.exe'
    qq.write_bytes(b'synthetic')

    full_deployment = package(source, tmp_path / 'full', target_platform=None, target_arch=None)
    for rel in kept_rels + foreign_rels:
        assert (full_deployment / 'native' / rel).is_file()

    monkeypatch.setattr(sys, 'platform', 'win32')
    runtime = Runtime(SimpleNamespace(root=tmp_path / 'data'))
    runtime.home = tmp_path / 'managed'
    monkeypatch.setattr(runtime, 'status', lambda: {})
    try:
        runtime.prepare(source, str(qq))
        for rel in kept_rels:
            assert (runtime.home / 'native' / rel).is_file()
        for rel in foreign_rels:
            assert not (runtime.home / 'native' / rel).exists()
        runtime_manifest = json.loads((runtime.root / 'runtime-manifest.json').read_text(encoding='utf-8'))
        for rel in kept_rels:
            assert f'native/{rel.as_posix()}' in runtime_manifest['files']
        for rel in foreign_rels:
            assert f'native/{rel.as_posix()}' not in runtime_manifest['files']
    finally:
        runtime.close()


def test_runtime_status_logs_terminal_transitions_once_without_account_leak(tmp_path, monkeypatch):
    import logging
    from types import SimpleNamespace
    from app.napcat import process as process_module
    from app.napcat import runtime as runtime_module

    _source, qq = synthetic_framework(tmp_path)
    runtime = runtime_module.Runtime(SimpleNamespace(root=tmp_path / 'data'))
    monkeypatch.setattr(runtime, 'configured', lambda: True)
    monkeypatch.setattr(process_module, 'file_version', lambda _path: '9.9.30.12345')
    monkeypatch.setattr(runtime, 'saved_qq', lambda: qq)

    now = [100.0]
    monkeypatch.setattr(runtime_module.time, 'monotonic', lambda: now[0])
    running_flag = [True]
    runtime.owner = SimpleNamespace(running=lambda: running_flag[0], close=lambda: None, pids=lambda: {101})
    runtime.started_at = 100.0

    bridge_state = {'mode': 'connected_waiting'}
    def fake_status():
        if bridge_state['mode'] == 'connected_waiting':
            return {'account': {'uin': '', 'nick': '', 'online': False}}
        if bridge_state['mode'] == 'online':
            return {'account': {'uin': '987654321', 'nick': 'PrivateNick', 'online': True}}
        raise ConnectionError('offline')

    monkeypatch.setattr(runtime.client, 'status', fake_status)

    records = []
    class _ListHandler(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())

    logger = logging.getLogger('groupreport.napcat')
    old_level = logger.level
    handler = _ListHandler()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        runtime.status()
        runtime.status()
        assert records.count('NapCat 已连接，请在 QQ 窗口完成登录或账号验证') == 1

        bridge_state['mode'] = 'online'
        runtime.status()
        runtime.status()
        assert records.count('QQ 已登录并连接 NapCat，可在网页工作台选择群聊') == 1
        joined = '\n'.join(records)
        assert '987654321' not in joined
        assert 'PrivateNick' not in joined

        bridge_state['mode'] = 'offline'
        now[0] = 125.0
        runtime.status()
        runtime.status()
        assert sum('注入超时未生效' in msg for msg in records) == 1

        running_flag[0] = False
        runtime.status()
        runtime.status()
        assert sum('进程已退出' in msg for msg in records) == 1
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old_level)
        runtime.close()


def test_legacy_non_nt_qq_is_detected_and_blocked_and_find_qq_prefers_nt(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.napcat import process as process_module
    from app.napcat import runtime as runtime_module

    warning = runtime_module.qq_version_warning('9.7.23.29329')
    assert '旧版非 NT 架构' in warning
    assert '低于' in warning and '9.9.22 ~ 9.9.37' in warning

    source, qq = synthetic_framework(tmp_path)
    runtime = runtime_module.Runtime(SimpleNamespace(root=tmp_path / 'data'))
    monkeypatch.setattr(process_module, 'file_version', lambda _path: '9.7.23.29329')
    runtime.prepare(source, str(qq))

    spawned = []
    monkeypatch.setattr(runtime_module, 'sys', SimpleNamespace(platform='win32'))
    monkeypatch.setattr(process_module, 'find_running_processes', lambda name='QQ.exe', exclude_pids=(): [])
    monkeypatch.setattr(process_module, 'OwnedProcess', lambda *args, **kwargs: spawned.append(args))
    try:
        status = runtime.status()
        assert '旧版非 NT 架构' in status['qqVersionWarning']
        with pytest.raises(ValueError, match='旧版非 NT 架构'):
            runtime.start()
        assert not spawned
    finally:
        runtime.close()

    # Legacy Bin\QQ.exe layout without readable PE version is also blocked.
    legacy_dir = tmp_path / 'Tencent' / 'QQ' / 'Bin'
    legacy_dir.mkdir(parents=True)
    legacy_qq = legacy_dir / 'QQ.exe'
    legacy_qq.write_bytes(b'legacy')
    (legacy_dir / 'KernelUtil.dll').write_bytes(b'dll')

    nt_dir = tmp_path / 'Tencent' / 'QQNT'
    nt_dir.mkdir(parents=True)
    (nt_dir / 'versions').mkdir()
    nt_qq = nt_dir / 'QQ.exe'
    nt_qq.write_bytes(b'nt')

    monkeypatch.setattr(process_module, 'file_version', lambda path: '9.7.23.29329' if Path(path) == legacy_qq else '9.9.30.12345')
    monkeypatch.setattr(runtime_module, '_collect_qq_candidates', lambda: [legacy_qq, nt_qq])
    assert runtime_module.find_qq() == nt_qq.resolve()

    monkeypatch.setattr(process_module, 'file_version', lambda _path: None)
    assert runtime_module.is_legacy_non_nt_qq(legacy_qq) is True
    assert runtime_module.is_legacy_non_nt_qq(nt_qq) is False
    assert runtime_module.find_qq() == nt_qq.resolve()

    runtime2 = runtime_module.Runtime(SimpleNamespace(root=tmp_path / 'data2'))
    runtime2.prepare(source, str(legacy_qq))
    try:
        with pytest.raises(ValueError, match='旧版非 NT 架构'):
            runtime2.start()
        assert not spawned
    finally:
        runtime2.close()
