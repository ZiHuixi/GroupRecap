"""Durable, bounded history tasks; recovery does not depend on browser lifetime.

Pagination/transaction design informed by qce_auto_export.py (GPL-3.0-only)
and QQ Chat Exporter batch_fetcher.rs. The transport and snapshot are native.
"""
from __future__ import annotations

from datetime import date, datetime, time as daytime, timedelta, timezone
import json
import logging
from pathlib import Path
import random
import shutil
import sqlite3
from statistics import median
import threading
import time
import uuid

from .client import AccountChanged, BridgeBusy, Client, ConnectionError, LoginRequired, NativeError, page
from .avatars import CaptureAvatars
from .runtime import atomic_json
from .locking import Lease
from ..corpus import Corpus
from ..corpus.schema import alias_field
from ..corpus.store import corpus_id, corpus_path
from ..infra.diagnostics import DiagnosticError, error_evidence, merge_evidence, operation_id, record, sanitize

TZ = timezone(timedelta(hours=8))
ACTIVE = ('queued', 'running', 'waiting', 'verifying')
BASE_PAGE = 1000
MAX_PAGE = 2000
BOUNDARY_PROBE_PAGE = 64
QUERY_INTERVAL = 0.5
PAGE_GROWTH_SAMPLES = 5
LARGE_PAGE_SAMPLES = 3
PAGE_PROBE_BASE_SECONDS = 12
PAGE_PROBE_MAX_SECONDS = 18
WEEK = 7 * 86400
MAX_SEGMENT_SPAN = 4 * WEEK
MERGED_PAGE_BUDGET = 24
MERGED_QUERY_BUDGET_SECONDS = 150
EDGE_CHECK_DIRECTIONS = (True, False)
REUSE_AGE = 2 * 86400
GAP_MIN = 32
GAP_LIMIT = 128
PROBE_LIMIT = 4
GAP_PROBE_PAGE = 100
GAP_MERGE_SECONDS = 15 * 60
GAP_WINDOW_SLACK = 5
ANOMALY_KEYS = frozenset((
    'skippedUnsequenced', 'savedUnsequenced', 'skippedOutOfRange', 'skippedOutOfOrder',
    'skippedGapProbes', 'boundaryCursorFallbacks',
))
FORWARD_QUERY_LIMIT = 120
FORWARD_TIME_LIMIT = 90
NATIVE_FAILURE_LIMIT = 10
GAP_QUERY_TIMEOUT = 20
CAPTURE_MILESTONES = dict(fetch=0.0, coverage=0.90, forwards=0.93, index=0.97, snapshot=0.995)


class HistoryNotFound(ValueError):
    pass


def date_range(start, end, now=None):
    try:
        start = datetime.combine(date.fromisoformat(start), daytime(), TZ)
        end = datetime.combine(date.fromisoformat(end) + timedelta(days=1), daytime(), TZ)
        if (end - start).days > 3660:
            raise ValueError
        first = int(start.timestamp())
        cutoff = min(int(end.timestamp()) - 1, int(time.time() if now is None else now))
    except (OSError, OverflowError, ValueError, TypeError):
        raise ValueError('请选择有效的起止日期，范围不能超过十年') from None
    if first > cutoff:
        raise ValueError('日期范围无效或超过十年，请缩小范围')
    return first, cutoff


class History:
    def __init__(self, root, job_id, client, cancel=None, wait=None):
        if len(job_id) != 32 or any(c not in '0123456789abcdef' for c in job_id):
            raise ValueError('无效的任务标识')
        self.root = Path(root) / 'tasks' / job_id
        self.job_id = job_id
        self.client = client
        self.cancel = cancel or threading.Event()
        self.wait = wait or self._wait
        manifest = json.loads((self.root / 'corpus.json').read_text(encoding='utf-8'))
        self.corpus = Corpus(corpus_path(root,manifest['corpusId']))
        self.db = self.corpus.db
        self.spec = json.loads(self.db.execute('SELECT spec FROM capture_tasks WHERE id=?',(job_id,)).fetchone()[0])
        self.message_count = self.count()
        self.avatars = None
        self.page_size = BASE_PAGE
        self.page_limit = MAX_PAGE
        self.full_page_seconds = []
        self.large_page_seconds = []
        self.base_page_seconds = None
        self.allow_dense_merge = True
        self.last_query = 0.0
        self.last_native_success = 0.0
        self.consecutive_failures = 0
        self.last_progress = float('-inf')
        self.metrics = dict(queries=0, nativeSeconds=0.0, saveSeconds=0.0)
        self.capture_started = None
        self.overall_fraction = 0.0
        self.active_range = None
        self.estimate_samples = []
        self.anomalies = {}
        try:
            prior_state = json.loads((self.root / 'state.json').read_text(encoding='utf-8'))
            self.estimate_samples = [
                (float(row[0]), int(row[1])) for row in prior_state.get('estimateSamples', [])
                if isinstance(row, list) and len(row) == 2 and row[0] > 0 and row[1] > 0
            ][-12:]
            self.capture_started = prior_state.get('captureStartedAt') or prior_state.get('captureProgress', {}).get('startedAt')
            saved_anomalies = prior_state.get('anomalies')
            if isinstance(saved_anomalies, dict):
                self.anomalies = {
                    key: int(val) for key, val in saved_anomalies.items()
                    if key in ANOMALY_KEYS and type(val) is int and val > 0
                }
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        self.page_time_bounds = None
        self.operation_id = operation_id()
        self.previous_diagnostic = None
        self.failure_stage = 'page'
        self._last_boundary_older = None

    @classmethod
    def create(cls, root, account, group, name, start, end, *, refresh=False, prefetch_media=False):
        if not str(group).isascii() or not str(group).isdigit() or int(group) <= 0:
            raise ValueError('无效的群号')
        start, end = date_range(start, end)
        job_id = uuid.uuid4().hex
        folder = Path(root) / 'tasks' / job_id
        folder.mkdir(parents=True)
        ident = corpus_id(account,group)
        atomic_json(folder / 'corpus.json',dict(corpusId=ident))
        with Corpus(corpus_path(root,ident),account=account,group=group,name=name) as corpus, corpus.db as db:
            spec = dict(account=str(account), group=str(group), name=str(name)[:200], start=start, end=end,
                        created=int(time.time()), corpusId=ident)
            if refresh:
                spec['refresh'] = True
            if prefetch_media:
                spec['prefetchMedia'] = True
            db.execute('INSERT INTO capture_tasks VALUES(?,?)', (job_id,json.dumps(spec, ensure_ascii=False)))
            for first in range(start, end + 1, WEEK):
                db.execute('INSERT INTO segments(task_id,start,end) VALUES(?,?,?)', (job_id,first, min(first + WEEK - 1, end)))
        atomic_json(folder / 'state.json', dict(id=job_id, status='paused', messages=0, spec=spec,
                                             message='任务已保存，可以开始获取'))
        return job_id

    def close(self):
        if self.avatars is not None:
            self.avatars.close()
            self.avatars = None
        self.corpus.close()

    def count(self):
        return self.db.execute('SELECT COUNT(*) FROM messages WHERE ts BETWEEN ? AND ?',
            (self.spec['start'],self.spec['end'])).fetchone()[0]

    def _wait(self, seconds):
        if self.cancel.wait(seconds):
            raise InterruptedError()

    def check(self, *, idle=False):
        if self.cancel.is_set():
            raise InterruptedError()
        status = self.client.status()
        account = status.get('account') or {}
        if account.get('online') is False:
            raise LoginRequired('QQ 已断线，请在 QQ 窗口登录或完成验证后续传')
        if str(account.get('uin') or '') != self.spec['account']:
            if account.get('uin') and account['uin'] != '0':
                raise AccountChanged('登录账号已更换，此任务只能由原账号续传')
            raise LoginRequired('QQ 尚未登录，请在 QQ 窗口登录后续传')
        if idle and status.get('busy'):
            raise BridgeBusy('上一条 NapCat 查询仍在执行，等待结束后续传')

    def state(self, status, message='', *, phase='fetch', phase_work=None, **extra):
        rows = [dict(r) for r in self.db.execute('SELECT * FROM segments WHERE task_id=? AND status!="split" ORDER BY start',(self.job_id,))]
        value = dict(id=self.job_id, spec=self.spec, status=status, message=message,
                     messages=self.message_count, operationId=self.operation_id,
                     completedSegments=sum(r['status'] == 'complete' for r in rows), totalSegments=len(rows),
                     segments=rows, updated=int(time.time()),
                     estimateSamples=[list(sample) for sample in self.estimate_samples],
                     captureStartedAt=self.capture_started,
                     metrics={name: round(value, 3) for name, value in self.metrics.items()}, **extra)
        if self.anomalies:
            value['anomalies'] = dict(self.anomalies)
        if self.capture_started is not None and status in ('running', 'waiting', 'verifying'):
            progress = self.capture_progress(rows, status, phase=phase, phase_work=phase_work)
            self.overall_fraction = max(self.overall_fraction, progress['overallFraction'])
            progress['overallFraction'] = self.overall_fraction
            value['captureProgress'] = progress
        if self.avatars is not None:
            if 'captureProgress' in value:
                value['avatars'] = value['captureProgress']['avatars']
            else:
                value['avatars'], _ = self.avatars.progress()
        atomic_json(self.root / 'state.json', value)
        now = time.monotonic()
        previous = getattr(self, '_logged_state', None)
        if previous != status or now - getattr(self, '_logged_at', 0) >= 10:
            from ..infra.log import get
            labels = {'running': '正在获取', 'waiting': '等待QQ连接或查询恢复', 'verifying': '补充并核验消息',
                      'complete': '获取完成', 'complete_with_warnings': '获取完成（存在采集提示）',
                      'incomplete': '部分区间未完成，可继续', 'paused': '已暂停并保存断点', 'error': '获取失败，断点已保留'}
            get('history').info('聊天获取 %s · %s · %d 条 · 区间 %d/%d', self.job_id[:8],
                labels.get(status, '处理中'), self.message_count, value['completedSegments'], len(rows))
            self._logged_state, self._logged_at = status, now
        return value

    @staticmethod
    def _estimate_range(remaining_units, samples):
        usable = sorted(seconds / units for seconds, units in samples if seconds > 0 and units > 0)
        if not usable or remaining_units <= 0:
            return None, None
        middle = (usable[(len(usable) - 1) // 2] + usable[len(usable) // 2]) / 2
        lower = usable[round((len(usable) - 1) * 0.25)]
        upper = usable[round((len(usable) - 1) * 0.75)]
        # A single observation needs a wider band because it cannot show variance.
        if len(usable) == 1:
            lower, upper = middle * 0.65, middle * 1.6
        else:
            lower, upper = min(lower, middle * 0.8), max(upper, middle * 1.25)
        return round(remaining_units * middle), (round(remaining_units * lower), round(remaining_units * upper))

    def capture_progress(self, rows, status, *, phase='fetch', phase_work=None):
        total = self.spec['end'] - self.spec['start'] + 1
        covered = sum(row['end'] - row['start'] + 1 for row in rows if row['status'] == 'complete')
        progress = dict(startedAt=self.capture_started, coveredSeconds=covered, totalSeconds=total,
                        activeRange=self.active_range if status == 'running' else None, remainingSeconds=None,
                        remainingRange=None, estimateAt=None)
        samples = list(self.estimate_samples)
        partial = 0
        observed = 0
        if phase == 'fetch' and self.page_time_bounds and self.active_range:
            newest, oldest, started = self.page_time_bounds
            elapsed = time.monotonic() - started
            observed = newest - oldest
            minimum_span = min(12 * 3600, (self.active_range['end'] - self.active_range['start'] + 1) / 8)
            if elapsed > 0 and observed >= minimum_span:
                partial = observed
                samples.append((elapsed, observed))
        stages = tuple(CAPTURE_MILESTONES)
        avatar_tail = phase == 'avatars'
        current = len(stages) if avatar_tail else stages.index(phase)
        fraction = 1.0 if avatar_tail else CAPTURE_MILESTONES[phase]
        if current + 1 < len(stages):
            if phase == 'fetch':
                work_fraction = (covered + observed) / total
            elif phase_work and phase_work[1]:
                work_fraction = phase_work[0] / phase_work[1]
            else:
                work_fraction = 0
            fraction += (CAPTURE_MILESTONES[stages[current + 1]] - fraction) * min(1, work_fraction)
        avatars, avatar_eta = self.avatars.progress() if self.avatars is not None else (
            dict(total=0, ready=0, failed=0, pending=0), 0
        )
        progress['avatars'] = avatars
        if avatars['total']:
            fraction = fraction * .92 + .08 * (1 - avatars['pending'] / avatars['total'])
        progress['overallFraction'] = min(.999, fraction)
        progress['estimateSamples'] = len(samples)
        if status == 'waiting':
            return progress
        remaining_dates = max(0, total - covered - partial) if phase == 'fetch' else 0
        fetch_seconds, fetch_spread = (0, (0, 0))
        if remaining_dates:
            fetch_seconds, fetch_spread = self._estimate_range(remaining_dates, samples)
            if fetch_spread is None:
                return progress
        messages = self.message_count
        if remaining_dates and covered + partial:
            messages = max(messages, round(messages * total / (covered + partial)))
        if avatar_tail:
            message_eta = (0, 0, 0)
            budget = phase_work[2]
        else:
            middle, lower, upper = self._finishing_estimate(phase, messages, phase_work)
            message_eta = (fetch_seconds + middle, fetch_spread[0] + lower, fetch_spread[1] + upper)
            budget = self.avatars.finish_budget if self.avatars is not None else 0
        # Both branches are running. Only work left after the message branch
        # adds to the overall estimate, up to the time reserved for its tail.
        middle, lower, upper = (max(1, round(max(messages_left, min(avatars_left, messages_left + budget))))
                                for messages_left, avatars_left in zip(
                                    message_eta, (avatar_eta, avatar_eta * .65, avatar_eta * 1.6)))
        progress.update(remainingSeconds=middle, estimateAt=int(time.time()),
                        remainingRange=dict(minSeconds=lower, maxSeconds=upper))
        return progress

    def _finishing_estimate(self, phase, messages, work):
        # Local costs are in seconds per message. Start with broad ranges
        # around the capacity replay and replace the index rate as batches finish.
        coverage = (messages * .000004, messages * .000002, messages * .000020)
        gap_budget = PROBE_LIMIT * GAP_QUERY_TIMEOUT
        if phase == 'coverage' and work:
            completed, total, _ = work
            gap_budget = max(0, total - completed) * GAP_QUERY_TIMEOUT
            coverage = (0, 0, 0)  # The initial scan is complete.
        coverage = (coverage[0] + gap_budget * .25, coverage[1], coverage[2] + gap_budget)

        forwards = (FORWARD_TIME_LIMIT * .5, 0, FORWARD_TIME_LIMIT)
        if phase == 'forwards' and work:
            completed, total, elapsed = work
            budget = max(0, FORWARD_TIME_LIMIT - elapsed)
            if completed >= total:
                forwards = (0, 0, 0)
            elif elapsed > 0 and (completed >= 3 or (completed and elapsed >= 10)):
                middle, (lower, upper) = self._estimate_range(total - completed, [(elapsed, completed)])
                forwards = min(middle, budget), min(lower, budget), min(upper, budget)
            else:
                forwards = (budget * .5, 0, budget)

        index = (messages * .00030, messages * .00015, messages * .00120)
        if phase == 'index' and work:
            completed, total, elapsed = work
            remaining = max(0, total - completed)
            if completed and remaining and elapsed > 0:
                middle, (lower, upper) = self._estimate_range(remaining, [(elapsed, completed)])
                index = middle, lower, upper
            else:
                index = (remaining * .00030, remaining * .00015, remaining * .00120)
        snapshot = (1 + messages * .000020, messages * .000010, 3 + messages * .000080)
        stages = dict(fetch=(0, 0, 0), coverage=coverage, forwards=forwards, index=index, snapshot=snapshot)
        remaining = list(stages.values())[list(stages).index(phase):]
        return tuple(sum(times) for times in zip(*remaining))

    def adapt_page_size(self, count, received, elapsed, exhausted):
        if count > BASE_PAGE:
            too_slow = elapsed > PAGE_PROBE_MAX_SECONDS
            capped = not exhausted and received == BASE_PAGE
            if too_slow or capped:
                self.page_size = self.page_limit = BASE_PAGE
                return
            if received >= count and self.base_page_seconds is not None:
                self.large_page_seconds.append(max(QUERY_INTERVAL, elapsed))
                self.large_page_seconds = self.large_page_seconds[-LARGE_PAGE_SAMPLES:]
                if (len(self.large_page_seconds) == LARGE_PAGE_SAMPLES
                        and median(self.large_page_seconds) / count > self.base_page_seconds / BASE_PAGE):
                    self.page_size = self.page_limit = BASE_PAGE
            return
        ceiling = PAGE_PROBE_BASE_SECONDS if count == BASE_PAGE else 2
        if received < count or elapsed > ceiling or count >= self.page_limit:
            self.full_page_seconds.clear()
            return
        self.full_page_seconds.append(max(QUERY_INTERVAL, elapsed))
        if len(self.full_page_seconds) < PAGE_GROWTH_SAMPLES:
            return
        if count == BASE_PAGE:
            typical = median(self.full_page_seconds)
            if max(self.full_page_seconds) > 2 * typical:
                self.full_page_seconds.pop(0)
                return
            self.base_page_seconds = typical
            self.large_page_seconds.clear()
            self.metrics['largePageProbes'] = self.metrics.get('largePageProbes', 0) + 1
        target = BASE_PAGE if count < BASE_PAGE else self.page_limit
        self.page_size = min(target, count * 2)
        self.full_page_seconds.clear()

    def request(self, op, *, attempts=5, phase=None, **params):
        fixed_count = params.pop('count', None)
        phase = phase or op
        queries_key, seconds_key = phase + 'Queries', phase + 'NativeSeconds'
        for attempt in range(attempts):
            self.check(idle=True)
            self.wait(max(0.0, QUERY_INTERVAL - (time.monotonic() - self.last_query)))
            try:
                self.last_query = time.monotonic()
                count = fixed_count or self.page_size
                self.metrics['queries'] += 1
                self.metrics[queries_key] = self.metrics.get(queries_key, 0) + 1
                try:
                    messages, exhausted = page(self.client.query(op, self.spec['account'], group=self.spec['group'],
                                                                 count=count, **params))
                finally:
                    elapsed = time.monotonic() - self.last_query
                    self.metrics['nativeSeconds'] += elapsed
                    self.metrics[seconds_key] = self.metrics.get(seconds_key, 0.0) + elapsed
                self.last_native_success = time.monotonic()
                self.consecutive_failures = 0
                if op == 'history' and fixed_count is None:
                    self.adapt_page_size(count, len(messages), elapsed, exhausted)
                return messages, exhausted
            except NativeError as error:
                self.metrics['nativeFailures'] = self.metrics.get('nativeFailures', 0) + 1
                self.consecutive_failures += 1
                if self.consecutive_failures >= NATIVE_FAILURE_LIMIT:
                    # Optional expansion can stop at its budget and still
                    # publish the outer messages. History failures must pause.
                    if op == 'forwards':
                        raise
                    raise DiagnosticError(
                        'acquire.transport.interrupted', 'acquire', self.failure_stage,
                        recovery='checkpoint_preserved',
                        evidence=merge_evidence(error_evidence(error),
                                                {'subReason': 'native_query_failed', 'failureStage': 'bridge_request',
                                                 'retryCount': self.consecutive_failures}),
                    ) from None
                self.full_page_seconds.clear()
                if fixed_count is None:
                    if self.page_size > BASE_PAGE:
                        self.page_limit = BASE_PAGE
                    self.page_size = max(100, self.page_size // 2)
                if attempt + 1 == attempts:
                    raise
                self.state('waiting', '查询未完成，缩小页面并冷却重试')
                self.wait(min(60, 3 * 2 ** attempt) * random.uniform(0.9, 1.1))
        raise NativeError('历史查询重试耗尽')

    def _note_anomaly(self, key, count=1):
        if not count or key not in ANOMALY_KEYS:
            return
        self.anomalies[key] = self.anomalies.get(key, 0) + count
        self.metrics[key] = self.metrics.get(key, 0) + count

    @staticmethod
    def _bounded_int(raw, key, low=-1000, high=100_000):
        if not isinstance(raw, dict) or key not in raw:
            return None
        value = raw[key]
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value if low <= value <= high else None
        if isinstance(value, str):
            text = value.strip()
            if text and ((text.isascii() and text.isdigit())
                         or (text[0] == '-' and len(text) > 1 and text[1:].isascii() and text[1:].isdigit())):
                num = int(text)
                return num if low <= num <= high else None
        return None

    @staticmethod
    def _parse_positive_int(raw_val, upper):
        if isinstance(raw_val, (bool, dict, list, float)):
            return None, 'wrong_type', None
        if raw_val is None:
            return None, 'empty', None
        text = str(raw_val)
        if not text:
            return None, 'empty', None
        if text[0] == '-' and len(text) > 1 and text[1:].isascii() and text[1:].isdigit():
            return None, 'negative', min(len(text) - 1, 32)
        if not text.isascii() or not text.isdigit():
            return None, 'non_numeric', None
        digits = min(len(text), 32)
        if len(text) > 20:
            return None, 'too_long', digits
        num = int(text)
        if num == 0:
            return None, 'zero', digits
        if num > upper:
            return None, 'overflow', digits
        return num, None, digits

    def _classify_record(self, raw, row=None, cursor=0):
        if not isinstance(raw, dict):
            return ('fatal', 'invalid_field', 'record',
                    dict(valueType=type(raw).__name__, valueShape='wrong_type'))
        meta = {}
        for key in ('msgType', 'subMsgType', 'sendStatus'):
            val = self._bounded_int(raw, key)
            if val is not None:
                meta[key] = val
        for field in ('peerUid', 'chatType', 'msgId', 'msgSeq', 'msgTime'):
            if field not in raw:
                return ('fatal', 'invalid_field', field,
                        dict(valueType='missing', valueShape='missing', **meta))
        peer = raw['peerUid']
        if str(peer) != self.spec['group']:
            shape = 'empty' if peer is None or str(peer) == '' else 'mismatch'
            return ('fatal', 'peer_mismatch', 'peerUid',
                    dict(valueType=type(peer).__name__, valueShape=shape, **meta))
        chat = raw['chatType']
        if chat != 2 or isinstance(chat, bool):
            shape = 'wrong_type' if type(chat) is not int else 'mismatch'
            extra = dict(meta)
            chat_num = self._bounded_int(raw, 'chatType')
            if chat_num is not None:
                extra['chatType'] = chat_num
            return ('fatal', 'peer_mismatch', 'chatType',
                    dict(valueType=type(chat).__name__, valueShape=shape, **extra))
        ident_val, ident_shape, _ = self._parse_positive_int(raw['msgId'], 2**64 - 1)
        if ident_val is None:
            return ('fatal', 'invalid_field', 'msgId',
                    dict(valueType=type(raw['msgId']).__name__, valueShape=ident_shape, **meta))
        seq, seq_shape, _ = self._parse_positive_int(raw['msgSeq'], 2**63 - 1)
        if seq is None:
            if seq_shape == 'zero' and meta.get('sendStatus') == 2:
                seq = 0
            else:
                category = 'unsequenced' if seq_shape == 'zero' else 'fatal'
                return (category, 'invalid_field', 'msgSeq',
                        dict(valueType=type(raw['msgSeq']).__name__, valueShape=seq_shape, **meta))
        stamp, time_shape, time_digits = self._parse_positive_int(raw['msgTime'], 2**63 - 1)
        if stamp is None:
            extra = dict(meta)
            if time_digits is not None:
                extra['timeDigits'] = time_digits
            return ('fatal', 'invalid_field', 'msgTime',
                    dict(valueType=type(raw['msgTime']).__name__, valueShape=time_shape, **extra))
        if row and not row['start'] <= stamp <= row['end']:
            direction = 'before' if stamp < row['start'] else 'after'
            delta = (row['start'] - stamp) if stamp < row['start'] else (stamp - row['end'])
            return ('out_of_range', 'time_out_of_range', 'msgTime',
                    dict(valueType=type(raw['msgTime']).__name__, direction=direction,
                         timeDeltaSeconds=min(delta, 10_000_000_000), timeDigits=time_digits, **meta))
        if cursor and seq > cursor:
            return ('out_of_order', 'cursor_out_of_range', 'msgSeq',
                    dict(valueType=type(raw['msgSeq']).__name__, direction='after',
                         sequenceDelta=min(seq - cursor, 1_000_000), **meta))
        return ('ok', (str(raw['msgId']), seq, stamp, raw))

    def validate(self, messages, row=None, cursor=0, *, stage='page', query_mode=None, allow_before_end=False):
        result = []
        issues = []
        for position, raw in enumerate(messages, 1):
            outcome = self._classify_record(raw, row, cursor)
            if outcome[0] == 'ok':
                result.append(outcome[1])
            else:
                issues.append((position, outcome[0], outcome[1], outcome[2], outcome[3]))
        if not issues:
            return result

        valid_count = len(result)
        invalid_count = len(issues)

        def fail_with(candidates):
            chosen = next((item for item in candidates if item[2] == 'peer_mismatch'), candidates[0])
            position, _, reason, field, info = chosen
            evidence = dict(pageSize=len(messages), entryIndex=position, field=field,
                            invalidCount=invalid_count, validCount=valid_count, **info)
            if query_mode:
                evidence['queryMode'] = query_mode
            raise DiagnosticError('acquire.page.' + reason, 'acquire', stage,
                                  recovery='checkpoint_preserved', evidence=evidence) from None

        fatal = [item for item in issues if item[1] == 'fatal']
        if fatal:
            fail_with(fatal)

        unsequenced = sum(1 for item in issues if item[1] == 'unsequenced')
        out_of_range = sum(1 for item in issues if item[1] == 'out_of_range')
        out_of_order = sum(1 for item in issues if item[1] == 'out_of_order')

        if valid_count > 0:
            self._note_anomaly('skippedUnsequenced', unsequenced)
            self._note_anomaly('skippedOutOfRange', out_of_range)
            self._note_anomaly('skippedOutOfOrder', out_of_order)
            from ..infra.log import get
            get('history').warning(
                '聊天获取 %s · %s 阶段已过滤异常条目 · page=%d valid=%d unseq=%d outOfRange=%d outOfOrder=%d mode=%s',
                self.job_id[:8], stage, len(messages), valid_count, unsequenced, out_of_range, out_of_order,
                query_mode or stage)
            return result

        if (allow_before_end and stage == 'page'
                and all(item[1] == 'unsequenced'
                        or (item[1] == 'out_of_range' and item[4].get('direction') == 'before')
                        for item in issues)):
            self._note_anomaly('skippedUnsequenced', unsequenced)
            self._note_anomaly('skippedOutOfRange', out_of_range)
            from ..infra.log import get
            get('history').warning(
                '聊天获取 %s · 分页返回记录均早于区间起点或无序号，按段尾收束 · page=%d unseq=%d outOfRange=%d mode=%s',
                self.job_id[:8], len(messages), unsequenced, out_of_range, query_mode or stage)
            return []

        if stage == 'edge' and unsequenced == invalid_count:
            self._note_anomaly('skippedUnsequenced', unsequenced)
            from ..infra.log import get
            get('history').warning(
                '聊天获取 %s · 首尾样本均为无序号本地消息，已跳过 · page=%d unseq=%d mode=%s',
                self.job_id[:8], len(messages), unsequenced, query_mode or stage)
            return []

        fail_with(issues)

    def save(self, row, records, cursor=None, *, accepted_probe=None):
        started = time.monotonic()
        unseq_ids = {r[0] for r in records if r[1] == 0}
        existing_unseq = 0
        if unseq_ids:
            ids = tuple(unseq_ids)
            for offset in range(0, len(ids), 500):
                batch = ids[offset:offset + 500]
                placeholders = ','.join('?' for _ in batch)
                existing_unseq += self.db.execute(
                    f'SELECT COUNT(*) FROM messages WHERE id IN ({placeholders})', batch).fetchone()[0]
        try:
            checkpoint = (self.job_id, row['id'], cursor) if cursor is not None else None
            self.message_count += self.corpus.ingest(
                (r[3] for r in records), checkpoint=checkpoint, count_inserted=True, accepted_probe=accepted_probe)
        except ValueError as error:
            raise DiagnosticError('archive.write.failed', 'archive', self.failure_stage,
                                  recovery='checkpoint_preserved',
                                  evidence=merge_evidence(error_evidence(error),
                                                          {'subReason': 'history_save_failed', 'failureStage': 'archive_write'})) from None
        finally:
            self.metrics['saveSeconds'] += time.monotonic() - started
        new_unseq = len(unseq_ids) - existing_unseq
        if new_unseq > 0:
            self._note_anomaly('savedUnsequenced', new_unseq)
        if self.avatars is not None:
            self.avatars.add(record[3].get('senderUin') for record in records)
        if cursor is not None and started - self.last_progress >= 2:
            self.state('running', '正在从 QQ 读取并保存聊天记录')
            self.last_progress = started

    def boundary(self, row, cursor):
        self._last_boundary_older = None
        seen = {r[0] for r in self.db.execute('SELECT id FROM messages WHERE seq=?', (cursor,))}
        for probe in range(100):
            oldest = self.db.execute('SELECT id FROM messages WHERE seq=? ORDER BY ts,LENGTH(id),id LIMIT 1', (cursor,)).fetchone()
            if not oldest:
                raise NativeError('分页边界缺少消息 ID')
            page_limit = {'count': BOUNDARY_PROBE_PAGE} if probe == 0 and self.page_size > BOUNDARY_PROBE_PAGE else {}
            messages, exhausted = self.request('historyById', message=oldest[0], **page_limit)
            records = self.validate(messages, cursor=cursor, stage='boundary', query_mode='history_by_id')
            same = [r for r in records if r[1] == cursor and row['start'] <= r[2] <= row['end']]
            unsequenced = [r for r in records if r[1] == 0 and row['start'] <= r[2] <= row['end']]
            older = [r for r in records if 0 < r[1] < cursor]
            added = {r[0] for r in same} - seen
            if same or unsequenced:
                self.save(row, [*same, *unsequenced], cursor)
            seen.update(added)
            if older:
                in_range_older = [r[1] for r in older if row['start'] <= r[2] <= row['end']]
                if in_range_older:
                    self._last_boundary_older = max(in_range_older)
                # The unfiltered ID lookup can establish that the next older
                # records are already outside the requested dates. An ascending
                # filtered check still needs to corroborate the boundary.
                return any(r[0] == oldest[0] for r in same) and all(r[2] < row['start'] for r in older)
            if exhausted or not messages:
                return False
            if not added:
                if page_limit and len(messages) >= BOUNDARY_PROBE_PAGE:
                    continue
                sequenced_records = [r for r in records if r[1] > 0]
                if len(sequenced_records) == 1 and sequenced_records[0][0] == oldest[0]:
                    return False
                raise NativeError('同序号消息游标没有前进，保留断点而不跳过边界')
        raise NativeError('同序号消息超过补读页数预算')

    def read_edge(self, row, ascending):
        messages, _ = self.request('history', phase='edgeCheck', start=row['start'], end=row['end'],
                                   cursor='0', ascending=ascending, count=10)
        return self.validate(messages, row, stage='edge',
                             query_mode='edge_asc' if ascending else 'edge_desc')

    def edge_matches(self, records):
        for ident, seq, stamp, _ in records:
            saved = self.db.execute('SELECT seq,ts FROM messages WHERE id=?', (ident,)).fetchone()
            if not saved or tuple(saved) != (seq, stamp):
                return False
        return True

    def confirm_oldest_edge(self, row, boundary):
        records = self.read_edge(row, ascending=True)
        sequenced = [record[1] for record in records if record[1] > 0]
        if records and sequenced and min(sequenced) == boundary and self.edge_matches(records):
            return records
        return None

    def verify_edges(self, row, *, oldest_edge=None):
        matched = 0
        for ascending in EDGE_CHECK_DIRECTIONS:
            records = oldest_edge if ascending and oldest_edge is not None else self.read_edge(row, ascending)
            if not self.edge_matches(records):
                raise NativeError('分段首尾回查发现缺失，将保留已取消息并重试')
            matched += bool(records)
        return matched

    def fetch_segment(self, row):
        started = time.monotonic()
        cursor = row['cursor']
        empty = 0
        checked_boundary = None
        boundary_fallback = None
        tried_oldest_edge = False
        checked_short_page = False
        saw_full_page = False
        oldest_edge = None
        for _ in range(100000):
            page_capacity = self.page_size
            query_mode = ('initial' if not cursor
                          else 'after_boundary' if checked_boundary is not None
                          else 'paged')
            messages, exhausted = self.request('history', start=row['start'], end=row['end'], cursor=str(cursor))
            try:
                records = self.validate(messages, row, cursor, stage='page',
                                        query_mode=query_mode, allow_before_end=bool(cursor))
            except DiagnosticError as error:
                if (error.code == 'acquire.page.cursor_out_of_range'
                        and boundary_fallback is not None
                        and 0 < boundary_fallback < cursor):
                    self._note_anomaly('boundaryCursorFallbacks')
                    from ..infra.log import get
                    get('history').warning(
                        '聊天获取 %s · 边界后游标回退到实存消息序号继续获取 · mode=%s',
                        self.job_id[:8], query_mode)
                    cursor = boundary_fallback
                    boundary_fallback = None
                    with self.db:
                        self.db.execute('UPDATE segments SET cursor=? WHERE id=?', (cursor, row['id']))
                    continue
                raise
            if not records:
                if exhausted and cursor:
                    # A terminal result can close a range after a saved page.
                    # A range with no saved page still needs the empty retry.
                    break
                empty += 1
                if empty < 2:
                    if checked_boundary is not None and not tried_oldest_edge:
                        # After walking the inclusive cursor by ID, an independent
                        # ascending sample can confirm the empty older page.
                        oldest_edge = self.confirm_oldest_edge(row, checked_boundary)
                        if oldest_edge is not None:
                            break
                    self.wait(2)
                    continue
                break
            empty = 0
            checked_boundary = None
            boundary_fallback = None
            tried_oldest_edge = False
            page_capacity = min(page_capacity, self.page_size)
            sequenced = [r for r in records if r[1] > 0]
            if not sequenced:
                self.save(row, records, cursor)
                if exhausted or len(messages) < page_capacity:
                    break
                if row['end'] - row['start'] + 1 > WEEK:
                    self.allow_dense_merge = False
                if self.split(row, min_span=60):
                    return False
                raise NativeError('单页无序号历史消息达到上限，保留断点')
            next_cursor = min(r[1] for r in sequenced)
            oldest = min(r[2] for r in records)
            newest = max(r[2] for r in records)
            if not exhausted and not row['pages'] and self.active_range is not None:
                if self.page_time_bounds is None:
                    self.page_time_bounds = newest, oldest, started
                else:
                    previous_newest, previous_oldest, started = self.page_time_bounds
                    self.page_time_bounds = previous_newest, min(oldest, previous_oldest), started
            self.save(row, records, next_cursor)
            if exhausted:
                break
            window = row['end'] - row['start'] + 1
            short_first = not cursor and len(records) * 2 < page_capacity and newest - oldest >= window // 2
            short_tail = saw_full_page and 0 < next_cursor < cursor and len(records) < page_capacity
            saw_full_page = saw_full_page or len(records) >= page_capacity
            if (not checked_short_page and next_cursor > 1 and (short_first or short_tail)
                    and oldest - row['start'] <= min(3600, window // 8)):
                # Verify a likely final page before querying its inclusive cursor again.
                checked_short_page = True
                edge = self.confirm_oldest_edge(row, next_cursor)
                if edge is not None and self.boundary(row, next_cursor):
                    oldest_edge = edge
                    break
            if cursor and next_cursor == cursor:
                older_before_start = self.boundary(row, cursor)
                checked_boundary = cursor
                boundary_fallback = self._last_boundary_older
                next_cursor = cursor - 1
                with self.db:
                    self.db.execute('UPDATE segments SET cursor=? WHERE id=?', (next_cursor, row['id']))
                if next_cursor <= 0:
                    break
                if older_before_start:
                    tried_oldest_edge = True
                    oldest_edge = self.confirm_oldest_edge(row, checked_boundary)
                    if oldest_edge is not None:
                        break
            cursor = next_cursor
        else:
            raise NativeError('分页达到预算，保留断点')
        edges = self.verify_edges(row, oldest_edge=oldest_edge)
        with self.db:
            self.db.execute('UPDATE segments SET status="complete",error="" WHERE id=?', (row['id'],))
            self.db.execute('INSERT INTO capture_checks(segment_id,edges) VALUES(?,?)', (row['id'], edges))
        return True

    def split(self, row, *, min_span=7200):
        if row['end'] - row['start'] + 1 < max(2, min_span) or self.db.execute('SELECT COUNT(*) FROM segments WHERE task_id=?',(self.job_id,)).fetchone()[0] >= 8191:
            return False
        middle = (row['start'] + row['end']) // 2
        with self.db:
            self.db.execute('UPDATE segments SET status="split" WHERE id=?', (row['id'],))
            self.db.executemany('INSERT INTO segments(task_id,start,end) VALUES(?,?,?)', [(self.job_id,row['start'], middle), (self.job_id,middle + 1, row['end'])])
        return True

    def coalesce_pending(self, completed, *, history_seconds=None):
        """Share edge checks across adjoining, untouched ranges.

        Dense ranges use a page and time budget learned from an uninterrupted
        capture; sparse ranges keep the existing 28-day limit. A failed merged
        range still follows the normal split/retry path.
        """
        if self.page_size < BASE_PAGE:
            return
        sparse = completed['pages'] <= 4 and not self.db.execute(
            'SELECT 1 FROM messages WHERE ts BETWEEN ? AND ? LIMIT 1 OFFSET 250',
            (completed['start'], completed['end'])).fetchone()
        max_span = MAX_SEGMENT_SPAN
        if not sparse:
            span = completed['end'] - completed['start'] + 1
            if not self.allow_dense_merge or history_seconds is None or span < WEEK or not completed['pages']:
                return
            page_cost = max(completed['pages'] * QUERY_INTERVAL, history_seconds)
            max_span = min(max_span, span * min(MERGED_PAGE_BUDGET / completed['pages'],
                                                 MERGED_QUERY_BUDGET_SECONDS / page_cost))
        rows = self.db.execute('SELECT * FROM segments WHERE task_id=? AND status!="split" AND start>? ORDER BY start LIMIT 4',
                               (self.job_id,completed['end'])).fetchall()
        if len(rows) < 2 or rows[0]['start'] != completed['end'] + 1:
            return
        selected = []
        for row in rows:
            if (row['status'] != 'pending' or row['cursor'] or row['pages'] or row['error']
                    or row['end'] - rows[0]['start'] + 1 > max_span
                    or selected and selected[-1]['end'] + 1 != row['start']):
                break
            selected.append(row)
        if len(selected) < 2:
            return
        with self.db:
            self.db.executemany('UPDATE segments SET status="split" WHERE id=?', [(r['id'],) for r in selected])
            self.db.execute('INSERT INTO segments(task_id,start,end) VALUES(?,?,?)', (self.job_id,selected[0]['start'], selected[-1]['end']))
        if not sparse:
            self.metrics['denseSegmentsCombined'] = self.metrics.get('denseSegmentsCombined', 0) + len(selected) - 1

    def reuse_coverage(self):
        """Reuse archived intervals from another task for this account and group."""
        oldest_fresh_second = int(time.time()) - REUSE_AGE
        coverage = []
        for start, end in self.db.execute('''SELECT s.start,s.end FROM segments s
            JOIN capture_checks c ON c.segment_id=s.id WHERE c.reusable=1 AND s.task_id!=?
            AND s.start<=? AND s.end>=? ORDER BY s.start,s.end''',
            (self.job_id, min(self.spec['end'], oldest_fresh_second-1), self.spec['start'])):
            end = min(end, oldest_fresh_second-1)
            if coverage and start <= coverage[-1][1]+1:
                coverage[-1] = coverage[-1][0], max(end, coverage[-1][1])
            else:
                coverage.append((start,end))
        if not coverage:
            return
        pending = self.db.execute('''SELECT id,start,end FROM segments WHERE task_id=? AND
            status='pending' AND cursor=0 AND pages=0 AND error='' ORDER BY start''', (self.job_id,)).fetchall()
        index = 0
        with self.db:
            for segment_id, start, end in pending:
                while index < len(coverage) and coverage[index][1] < start:
                    index += 1
                if index == len(coverage):
                    break
                if coverage[index][0] > end:
                    continue
                reused = False
                for left, right in coverage[index:]:
                    if left > end:
                        break
                    covered_start, covered_end = max(left,start), min(right,end)
                    if not self.db.execute('SELECT 1 FROM messages WHERE ts BETWEEN ? AND ? LIMIT 1',
                                           (covered_start,covered_end)).fetchone():
                        continue
                    if not reused:
                        self.db.execute('UPDATE segments SET status="split" WHERE id=?', (segment_id,))
                        reused = True
                    if start < covered_start:
                        self.db.execute('INSERT INTO segments(task_id,start,end) VALUES(?,?,?)',
                                        (self.job_id,start,covered_start-1))
                    covered = self.db.execute('INSERT INTO segments(task_id,start,end,status) VALUES(?,?,?,"complete")',
                                              (self.job_id,covered_start,covered_end)).lastrowid
                    self.db.execute('INSERT INTO capture_checks(segment_id,reused) VALUES(?,1)', (covered,))
                    start = covered_end+1
                    if start > end:
                        break
                if reused and start <= end:
                    self.db.execute('INSERT INTO segments(task_id,start,end) VALUES(?,?,?)', (self.job_id,start,end))

    def gaps(self, *, sequence_bounds=None):
        source = 'messages'
        scope = ''
        parameters = [self.spec['start'], self.spec['end']]
        if sequence_bounds is not None:
            source = 'messages INDEXED BY seqs'
            scope = 'AND seq BETWEEN ? AND ?'
            parameters.extend(sequence_bounds)
        return self.db.execute(f'''WITH ordered AS (
            SELECT seq,ts,LAG(seq) OVER sequence AS prev_seq,LAG(ts) OVER sequence AS prev_ts
            FROM {source} WHERE ts BETWEEN ? AND ? AND seq > 0 {scope}
            WINDOW sequence AS (ORDER BY seq,ts))
            SELECT prev_seq,seq,MIN(prev_ts,ts) AS start,MAX(prev_ts,ts) AS end
            FROM ordered WHERE seq-prev_seq>? OR (seq-prev_seq>1 AND EXISTS(
                SELECT 1 FROM capture_probes p WHERE p.task_id=? AND p.before_seq<=ordered.prev_seq
                AND p.after_seq>=ordered.seq)) LIMIT ?''',
            (*parameters,GAP_MIN,self.job_id,GAP_LIMIT+1)).fetchall()

    def refresh_repaired_gaps(self, gaps, checked):
        if len(gaps) > GAP_LIMIT:
            return self.gaps()
        low, high = min(left for left, _ in checked), max(right for _, right in checked)
        unchanged = [g for g in gaps if g['prev_seq'] < low or g['seq'] > high]
        repaired = self.gaps(sequence_bounds=(low, high))
        return sorted([*unchanged, *repaired], key=lambda g: g['prev_seq'])[:GAP_LIMIT+1]

    @staticmethod
    def gap_probe_batch(gaps, attempted):
        candidates = [g for g in gaps if (g['prev_seq'], g['seq']) not in attempted
                      and g['end'] - g['start'] <= 86400]
        if not candidates:
            return [], None
        candidates.sort(key=lambda g: g['prev_seq'])
        first = candidates[0]
        selected = [first]
        window = dict(start=first['start'], end=first['end'])
        max_span = max(GAP_MERGE_SECONDS, window['end'] - window['start'])
        for gap in candidates[1:]:
            if gap['seq'] - first['prev_seq'] + 1 > GAP_PROBE_PAGE:
                break
            start, end = min(window['start'], gap['start']), max(window['end'], gap['end'])
            if end - start <= max_span:
                selected.append(gap)
                window.update(start=start, end=end)
        return selected, window

    def check_coverage(self):
        self.state('verifying', '正在核验采集覆盖范围', phase='coverage')
        gaps = self.gaps()
        probes = self.db.execute('SELECT before_seq,after_seq FROM capture_probes WHERE task_id=?',
                                 (self.job_id,)).fetchall()
        attempted = {(row['before_seq'], row['after_seq']) for row in probes}
        spent = self.db.execute('''SELECT
            (SELECT COUNT(*) FROM capture_probe_attempts WHERE task_id=?) +
            (SELECT COUNT(*) FROM capture_probes p
             WHERE task_id=? AND NOT EXISTS(SELECT 1 FROM capture_shared_probes s
               WHERE (s.task_id,s.before_seq,s.after_seq)=(p.task_id,p.before_seq,p.after_seq))
             AND NOT EXISTS(SELECT 1 FROM capture_probe_attempts a
               WHERE (a.task_id,a.before_seq,a.after_seq)=(p.task_id,p.before_seq,p.after_seq)))''',
            (self.job_id, self.job_id)).fetchone()[0]
        # Probe only short time windows and keep the budget across restarts.
        while spent < PROBE_LIMIT:
            batch, window = self.gap_probe_batch(gaps, attempted)
            if not batch:
                break
            self.state('verifying', '正在补查疑似消息缺口', phase='coverage', phase_work=(spent, PROBE_LIMIT, 0))
            before, after, _, _ = batch[-1]
            try:
                self.check(idle=True)
            except LoginRequired:
                raise
            except ConnectionError:
                break
            with self.db:
                self.db.execute('INSERT INTO capture_probe_attempts(task_id,before_seq,after_seq) VALUES(?,?,?)',
                                (self.job_id, before, after))
            attempted.add((before,after))
            spent += 1
            probe_window = dict(
                start=max(self.spec['start'], window['start'] - GAP_WINDOW_SLACK),
                end=min(self.spec['end'], window['end'] + GAP_WINDOW_SLACK),
            )
            gap_mode = 'gap_same_sec' if window['start'] == window['end'] else 'gap_window'
            try:
                messages, _ = self.request('history', attempts=1, phase='gapCheck', **probe_window,
                                           cursor=str(after), count=GAP_PROBE_PAGE, request_timeout=GAP_QUERY_TIMEOUT)
            except LoginRequired:
                raise
            except ConnectionError:
                break
            except NativeError:
                continue
            try:
                facts = self.validate(messages, probe_window, after, stage='coverage', query_mode=gap_mode)
            except DiagnosticError as error:
                if (error.code == 'acquire.page.peer_mismatch'
                        or (error.evidence or {}).get('field') in ('record', 'peerUid', 'chatType', 'msgId')):
                    raise
                self._note_anomaly('skippedGapProbes')
                from ..infra.log import get
                get('history').warning('聊天获取 %s · 缺口补查响应异常已跳过 · code=%s evidence=%s',
                                       self.job_id[:8], error.code,
                                       json.dumps(error.evidence or {}, ensure_ascii=False, sort_keys=True))
                continue
            sequences = {r[1] for r in facts}
            # A short or capped page may not reach the older gaps. Leave those
            # eligible for a separate query unless both anchors were returned.
            shared = [(g['prev_seq'], g['seq']) for g in batch[:-1]
                      if g['prev_seq'] in sequences and g['seq'] in sequences]
            checked = [*shared, (before, after)]
            records = [r for r in facts if any(left < r[1] < right for left, right in checked)]
            self.save(window, records, accepted_probe=(self.job_id, (before, after), shared))
            attempted.update(shared)
            if records:
                gaps = self.refresh_repaired_gaps(gaps, checked)
        with self.db:
            self.db.execute('''UPDATE capture_checks SET reusable=1 WHERE edges=2 AND segment_id IN
                (SELECT id FROM segments WHERE task_id=? AND status='complete' AND pages>0)''', (self.job_id,))
            # A gap between two segments can invalidate both. If the diagnostic
            # limit is exceeded, keep the whole requested interval out of reuse.
            windows = [(g['start'], g['end']) for g in gaps]
            if len(gaps) > GAP_LIMIT:
                windows = [(self.spec['start'],self.spec['end'])]
            self.db.executemany('''UPDATE capture_checks SET reusable=0 WHERE reusable=1 AND segment_id IN
                (SELECT id FROM segments WHERE end>=? AND start<=?)''', windows)
        counts = self.db.execute('''SELECT COALESCE(SUM(c.reused),0),
            COALESCE(SUM(c.edges<2 AND c.reused=0),0) FROM segments s
            JOIN capture_checks c ON c.segment_id=s.id WHERE s.task_id=? AND s.status='complete' ''',
            (self.job_id,)).fetchone()
        return dict(reusedSegments=counts[0], unconfirmedEdges=counts[1], suspectedGaps=len(gaps),
                    gapCountCapped=len(gaps)>GAP_LIMIT,
                    samples=[dict(start=g['start'],end=g['end'],span=g['seq']-g['prev_seq']-1) for g in gaps[:10]])

    def run(self):
        try:
            started = time.monotonic()
            self.overall_fraction = 0.0
            self.avatars = CaptureAvatars(self.root.parents[2], self.cancel)
            if self.message_count:
                self.check()
                sender = alias_field('senderUin')
                rows = self.db.execute(f'''SELECT DISTINCT {sender} FROM messages
                    WHERE {sender} IS NOT NULL AND ts BETWEEN ? AND ?''', (self.spec['start'], self.spec['end']))
                self.avatars.add(row[0] for row in rows)
            if self.capture_started is None:
                self.capture_started = int(time.time())
            self.state('running', '正在核对本机保存的聊天记录')
            if not self.spec.get('refresh'):
                self.reuse_coverage()
            for pass_index in range(3):
                attempted = set()
                while True:
                    rows = self.db.execute('SELECT * FROM segments WHERE task_id=? AND status NOT IN ("complete","split") ORDER BY start',(self.job_id,)).fetchall()
                    row = next((r for r in rows if r['id'] not in attempted), None)
                    if row is None:
                        break
                    attempted.add(row['id'])
                    recovery_started = None
                    segment_started = time.monotonic()
                    prior_history = self.metrics.get('historyNativeSeconds', 0)
                    prior_failures = self.metrics.get('nativeFailures', 0)
                    while True:
                        try:
                            self.active_range = dict(start=row['start'], end=row['end'])
                            self.page_time_bounds = None
                            self.state('running', '正在从 QQ 读取并保存聊天记录')
                            if not self.fetch_segment(row):
                                self.page_time_bounds = None
                                break
                            self.page_time_bounds = None
                            history_seconds = None
                            failures = self.metrics.get('nativeFailures', 0) - prior_failures
                            if failures and row['end'] - row['start'] + 1 > WEEK:
                                self.allow_dense_merge = False
                            if not row['cursor'] and not row['pages'] and recovery_started is None:
                                sample = (time.monotonic() - segment_started, row['end'] - row['start'] + 1)
                                if sample[0] > 0:
                                    self.estimate_samples = (self.estimate_samples + [sample])[-12:]
                                    self.state('running', '已更新采集速度估算')
                                if not failures:
                                    history_seconds = self.metrics.get('historyNativeSeconds', 0) - prior_history
                            completed = self.db.execute('SELECT * FROM segments WHERE id=?', (row['id'],)).fetchone()
                            self.coalesce_pending(completed, history_seconds=history_seconds)
                            break
                        except LoginRequired:
                            raise
                        except ConnectionError as error:
                            self.full_page_seconds.clear()
                            if self.page_size > BASE_PAGE:
                                self.page_size = self.page_limit = BASE_PAGE
                            if row['end'] - row['start'] + 1 > WEEK:
                                self.allow_dense_merge = False
                            now = time.monotonic()
                            if recovery_started is None or self.last_native_success > recovery_started:
                                recovery_started = now
                            if now >= recovery_started + 600:
                                raise
                            self.state('waiting', str(error))
                            self.wait(2 if isinstance(error, BridgeBusy) else 5)
                            # Read the most recently committed cursor, not the initial row.
                            row = self.db.execute('SELECT * FROM segments WHERE id=?', (row['id'],)).fetchone()
                        except NativeError as error:
                            if row['end'] - row['start'] + 1 > WEEK:
                                self.allow_dense_merge = False
                            with self.db:
                                self.db.execute('UPDATE segments SET status="failed",error=? WHERE id=?', (str(error), row['id']))
                            self.split(row)
                            break
                remaining = self.db.execute('SELECT COUNT(*) FROM segments WHERE task_id=? AND status NOT IN ("complete","split")',(self.job_id,)).fetchone()[0]
                if not remaining:
                    self.failure_stage = 'coverage'
                    self.metrics['fetchSeconds'] = time.monotonic() - started
                    started = time.monotonic()
                    coverage = self.check_coverage()
                    self.metrics['checksSeconds'] = time.monotonic() - started
                    started = time.monotonic()
                    self.enrich()
                    self.metrics['enrichSeconds'] = time.monotonic() - started
                    self.failure_stage = 'freeze'
                    return self.publish(coverage)
                if pass_index < 2:
                    self.state('waiting', '部分区间未完成，冷却后继续')
                    self.wait(30)
            return self.record_failure('incomplete', 'acquire.capture.incomplete', 'acquire', 'page')
        except InterruptedError:
            return self.state('paused', '已暂停，已保存的消息和断点可以续传')
        except LoginRequired as error:
            return self.state('paused', str(error))
        except DiagnosticError as error:
            return self.record_failure('paused', error.code, error.component, error.stage, evidence=error.evidence)
        except (ConnectionError, AccountChanged) as error:
            code = 'acquire.account.changed' if isinstance(error, AccountChanged) else 'acquire.transport.interrupted'
            return self.record_failure('paused', code, 'acquire', self.failure_stage,
                                       evidence=error_evidence(error))
        except Exception as error:
            self.record_failure('error', 'archive.write.failed', 'archive', self.failure_stage,
                                evidence=merge_evidence(error_evidence(error), {'subReason': 'history_run_failed'}))
            raise

    def record_failure(self, status, code, component, stage, *, evidence=None):
        value = record(self.root.parents[2], code, component, stage, recovery='checkpoint_preserved',
                       provider='napcat', operation=self.operation_id, previous=self.previous_diagnostic,
                       evidence=dict(evidence or {}, completedCount=self.message_count))
        from ..infra.log import get
        get('history').warning('聊天获取 %s · 诊断 %s · %s/%s · %s', self.job_id[:8], value['id'],
                               value['code'], value['stage'],
                               json.dumps(value['evidence'], ensure_ascii=False, sort_keys=True))
        return self.state(status, value['message'], diagnostic=value)

    def enrich(self):
        """Expand forwards without flattening them into the group's message count."""
        queries = 0
        deadline = time.monotonic() + FORWARD_TIME_LIMIT
        cache = {}
        def has_budget():
            return (queries < FORWARD_QUERY_LIMIT and time.monotonic() < deadline
                    and self.consecutive_failures < NATIVE_FAILURE_LIMIT)

        def expand(raw, depth, seen, budget, outer):
            nonlocal queries
            additions = {}
            failures = 0
            for element in raw.get('elements') or []:
                root = (element.get('multiForwardMsgElement') or {}).get('resId')
                if not root and element.get('arkElement'):
                    try:
                        ark = json.loads(element['arkElement'].get('bytesData') or '{}')
                        if ark.get('app') == 'com.tencent.multimsg':
                            for v in (ark.get('meta') or {}).values():
                                if isinstance(v, dict):
                                    root = v.get('resid') or v.get('m_resid') or root
                    except (ValueError, TypeError):
                        pass
                if not root:
                    continue
                if depth >= 5 or root in seen or budget[0] <= 0:
                    failures += 1
                    continue
                key = (outer, str(raw.get('msgId')))
                try:
                    if key not in cache:
                        inner = raw.get('records')
                        if not isinstance(inner, list) or not inner:
                            if not has_budget():
                                failures += 1
                                continue
                            # Native API addresses the outermost *message ID*,
                            # not the card's resId; nested cards retain this root.
                            queries += 1
                            inner, _ = self.request('forwards', attempts=1, root=outer, message=str(raw['msgId']),
                                                    request_timeout=min(20, max(1, deadline-time.monotonic())))
                        if not inner or len(inner) > budget[0]:
                            raise NativeError('合并转发为空或超过展开预算')
                        cache[key] = inner
                    enriched = []
                    budget[0] -= len(cache[key])
                    for child in cache[key]:
                        updated, count = expand(child, depth + 1, seen | {root}, budget, outer)
                        enriched.append(updated)
                        failures += count
                    additions[str(root)] = enriched
                except NativeError:
                    failures += 1
            if additions:
                raw = dict(raw, _groupreportForwards=additions)
            return raw, failures
        # Read untouched forwards before retrying previously failed ones.
        # Each pass has a separate cursor so an unavailable early card cannot
        # block later messages across multiple resumptions.
        bounds = self.spec['start'], self.spec['end']
        candidates = """FROM message_versions v CROSS JOIN messages m ON m.mid=v.mid
            WHERE v.valid_to IS NULL AND v.forward_failures<>0 AND m.ts BETWEEN ? AND ?"""
        unopened, retryable = self.db.execute(f"""SELECT COUNT(CASE WHEN v.forward_failures<0 THEN 1 END),
            COUNT(CASE WHEN v.forward_failures>0 THEN 1 END) {candidates}""", bounds).fetchone()
        pending = unopened > 0
        total = unopened if pending else retryable
        completed = 0
        last_update = 0.0
        started = time.monotonic()

        def report():
            elapsed = time.monotonic() - started
            self.state('verifying', f'正在补充合并转发 · {completed:,} / {total:,}',
                       phase='forwards', phase_work=(completed, total, elapsed))

        if total:
            report()
            last_update = time.monotonic()
        after = 0
        while has_budget():
            rows = self.db.execute(f"""SELECT v.mid,m.id,v.raw_id {candidates}
                AND v.mid>? AND (v.forward_failures<0)=? ORDER BY v.mid LIMIT 128""",
                (*bounds, after, pending)).fetchall()
            if not rows:
                break
            for entry in rows:
                if not has_budget():
                    break
                after = entry['mid']
                try:
                    self.enrich_one(entry,cache,expand)
                except LoginRequired:
                    raise
                except ConnectionError:
                    self.metrics['forwardQueries'] = queries
                    return
                completed += 1
                self.metrics['forwardQueries'] = queries
                if time.monotonic() - last_update >= 2 or completed == total:
                    report()
                    last_update = time.monotonic()
        self.metrics['forwardQueries'] = queries

    def enrich_one(self, entry, cache, expand):
        if self.cancel.is_set():
            raise InterruptedError()
        # Native expansion keys include the outer message ID. Retain at most
        # this outer message's bounded expansion tree.
        cache.clear()
        raw = self.corpus.raw(entry['raw_id'])
        if not any(e.get('multiForwardMsgElement') or e.get('arkElement') for e in raw.get('elements') or []):
            with self.db:
                self.db.execute('UPDATE message_versions SET forward_failures=0 WHERE mvid=(SELECT current_mvid FROM messages WHERE mid=?)',(entry['mid'],))
            return
        enriched, failures = expand(raw, 0, set(), [10000], str(raw['msgId']))
        self.corpus.ingest([enriched],forward_failures=failures)

    def publish(self, coverage):
        self.check()
        started = time.monotonic()
        last_progress = started
        initialized = self.db.execute("SELECT 1 FROM corpus_meta WHERE key='projection_initialized'").fetchone()
        total_projection = (self.db.execute('SELECT COUNT(*) FROM projection_pending').fetchone()[0]
                            if initialized else self.db.execute('SELECT COUNT(*) FROM messages').fetchone()[0])
        self.state('verifying', '正在建立消息索引', phase='index', phase_work=(0, total_projection, 0))

        def projection_progress(completed):
            nonlocal last_progress
            now = time.monotonic()
            if now - last_progress >= 3 or completed >= total_projection:
                elapsed = now - started
                self.metrics['projectionSeconds'] = elapsed
                self.state('verifying', f'正在建立消息索引 · {completed:,} / {total_projection:,}',
                           phase='index', phase_work=(completed, total_projection, elapsed))
                last_progress = now

        _, diagnostics = self.corpus.project(should_stop=self.cancel.is_set, progress=projection_progress,
                                              batch_size=2048)
        self.metrics['projectionSeconds'] = time.monotonic() - started
        self.check()
        self.state('verifying', '正在保存聊天记录快照', phase='snapshot')
        started = time.monotonic()
        dataset = self.corpus.freeze(self.spec['start']*1000,self.spec['end']*1000+999,
            self.spec['name'],diagnostics=diagnostics)
        with self.corpus.db:
            self.corpus.db.execute('INSERT OR REPLACE INTO dataset_pins VALUES(?,?)',
                ('capture:'+self.job_id,dataset.dataset_id))
        failures = self.db.execute('''SELECT COALESCE(SUM(CASE WHEN v.forward_failures<0 THEN 1 ELSE v.forward_failures END),0)
            FROM messages m
            JOIN message_versions v ON v.mvid=m.current_mvid WHERE m.ts BETWEEN ? AND ?''',
            (self.spec['start'],self.spec['end'])).fetchone()[0]
        self.metrics['snapshotSeconds'] = time.monotonic() - started
        atomic_json(self.root / 'diagnostics.json',diagnostics)
        self.message_count = self.count()
        anomalies = {key: value for key, value in self.anomalies.items() if value}
        verification = dict(messages=self.message_count, dataset=dataset.as_dict(),
                            forwardFailures=failures, coverage=coverage,
                            scope='已保存消息、分段首尾样本及序号异常。QQ 可返回的历史范围会影响覆盖情况。')
        if anomalies:
            verification['anomalies'] = anomalies
        atomic_json(self.root / 'verification.json', verification)
        warnings = []
        if coverage['suspectedGaps']:
            number = f"至少 {GAP_LIMIT+1}" if coverage['gapCountCapped'] else str(coverage['suspectedGaps'])
            warnings.append(f'发现 {number} 处疑似序号缺口')
        if coverage['unconfirmedEdges']:
            warnings.append(f"{coverage['unconfirmedEdges']} 个区间缺少首尾样本")
        if failures:
            warnings.append(f'{failures} 处合并转发未展开')
        if anomalies.get('savedUnsequenced'):
            warnings.append(f"已收录 {anomalies['savedUnsequenced']} 条无序号历史消息（不参与序号缺口核验）")
        if anomalies.get('skippedUnsequenced'):
            warnings.append(f"已跳过 {anomalies['skippedUnsequenced']} 条无序号本地消息")
        filtered = anomalies.get('skippedOutOfRange', 0) + anomalies.get('skippedOutOfOrder', 0)
        if filtered:
            warnings.append(f'已忽略 {filtered} 条越界或乱序响应记录')
        if anomalies.get('skippedGapProbes'):
            warnings.append(f"{anomalies['skippedGapProbes']} 次缺口补查因响应异常已跳过")
        media = None
        if self.spec.get('prefetchMedia') and not self.cancel.is_set():
            from ..corpus.snapshot import open_export
            from .bridge import media_mappings
            from .media import prefetch_originals
            from ..infra.log import get
            logger = get('history')
            self.state('verifying', '聊天记录已保存，正在预取报告素材', phase='snapshot')
            logger.info('素材预取 %s · 开始', self.job_id[:8])
            try:
                export = open_export(self.root.parents[1], dataset.as_dict())
                cache = self.root.parents[2] / 'cache' / 'napcat-media'
                mappings = media_mappings(self.root.parents[1])
                media = prefetch_originals(export, cache, self.cancel, limit=100, seconds=30, mappings=mappings)
                logger.info('素材预取 %s · 缓存就绪 %d 张 · 尝试 %d 张',
                            self.job_id[:8], media['ready'], media['attempted'])
            except (OSError, ValueError, sqlite3.Error):
                logger.warning('素材预取 %s · 未完成，可在报告编辑器补取', self.job_id[:8], exc_info=True)
        if self.avatars is not None and not self.cancel.is_set():
            self.avatars.finish(lambda remaining: self.state(
                'verifying', '聊天记录已保存，正在收尾头像下载',
                phase='avatars', phase_work=(0, 0, remaining)))
        message = '已保存可用消息。' + '，'.join(warnings) if warnings else '消息已获取并通过采集核验，可以开始分析'
        return self.state('complete_with_warnings' if warnings else 'complete', message,
                          dataset=dataset.as_dict(), forwardFailures=failures, coverage=coverage,
                          **({'mediaPrefetch': media} if media is not None else {}))


class Tasks:
    def __init__(self, runtime, *, recover=True):
        self.runtime = runtime
        self.root = runtime.root
        self.lock = threading.RLock()
        self.thread = None
        self.cancel = threading.Event()
        self.active = None
        self.lease = Lease(self.root / 'tasks.lock')
        if recover:
            self.recover()

    def recover(self):
        if self.lease.acquire():
            try:
                for path in (self.root / 'tasks').glob('*/state.json'):
                    if not (path.parent / 'corpus.json').is_file():
                        continue
                    value = json.loads(path.read_text(encoding='utf-8'))
                    if value['status'] in ACTIVE:
                        value.update(status='paused', message='程序已重启，可以从已保存断点续传')
                        atomic_json(path, value)
            finally:
                self.lease.release()

    def list(self):
        result = []
        for path in (self.root / 'tasks').glob('*/state.json'):
            if not (path.parent / 'corpus.json').is_file():
                continue
            try:
                result.append(self.get(path.parent.name))
            except HistoryNotFound:
                continue
            except OSError:
                logging.getLogger(__name__).warning('Skipping unreadable capture task %s', path.parent.name, exc_info=True)
                continue
        return sorted(result, key=lambda v: v['spec']['created'], reverse=True)

    def get(self, job_id):
        if len(job_id) != 32 or any(c not in '0123456789abcdef' for c in job_id):
            raise ValueError('无效的任务标识')
        try:
            folder = self.root / 'tasks' / job_id
            value = json.loads((folder / 'state.json').read_text(encoding='utf-8'))
            # The SQLite extension commits before state.json. Recover a crash
            # in that gap instead of treating the old completed snapshot as
            # the newly extended range.
            manifest = json.loads((folder / 'corpus.json').read_text(encoding='utf-8'))
            with Corpus(corpus_path(self.root,manifest['corpusId']),readonly=True) as corpus:
                db = corpus.db
                row = db.execute('SELECT spec FROM capture_tasks WHERE id=?', (job_id,)).fetchone()
                if row is None:
                    raise HistoryNotFound('找不到该获取任务')
                spec = json.loads(row[0])
                if value['spec'] != spec:
                    rows = [dict(r) for r in db.execute('SELECT * FROM segments WHERE task_id=? AND status!="split" ORDER BY start',(job_id,))]
                    value.update(spec=spec, status='paused', completedSegments=sum(r['status'] == 'complete' for r in rows),
                                 totalSegments=len(rows), segments=rows,
                                 message='日期范围已保存，可以继续获取新增区间；旧报告仍可打开')
                    value.pop('dataset',None)
                    value.pop('coverage',None)
                    atomic_json(folder / 'state.json', value)
            if (folder / 'diagnostics.json').is_file():
                value['diagnostics'] = json.loads((folder / 'diagnostics.json').read_text(encoding='utf-8'))
            if (folder / 'analyses.json').is_file():
                value['analyses'] = json.loads((folder / 'analyses.json').read_text(encoding='utf-8'))
            return value
        except FileNotFoundError:
            raise HistoryNotFound('找不到该获取任务') from None

    def delete(self, job_id):
        with self.lock:
            if self.thread and self.thread.is_alive():
                raise ValueError('请先暂停正在运行的获取任务，等任务停稳后再删除')
            if not self.lease.acquire():
                raise ValueError('另一个项目实例正在获取聊天记录，请在原窗口暂停后再删除')
            try:
                state = self.get(job_id)
                folder = self.root / 'tasks' / job_id
                if folder.resolve() != (self.root / 'tasks').resolve() / job_id or folder.is_symlink():
                    raise ValueError('获取任务目录无效')
                with Corpus(corpus_path(self.root, state['spec']['corpusId'])) as corpus, corpus.db as db:
                    db.execute('DELETE FROM dataset_pins WHERE owner=?', ('capture:' + job_id,))
                    db.execute('DELETE FROM segments WHERE task_id=?', (job_id,))
                    db.execute('DELETE FROM capture_tasks WHERE id=?', (job_id,))
                try:
                    shutil.rmtree(folder)
                except OSError:
                    # The database is authoritative; list() excludes the removed record.
                    logging.getLogger(__name__).warning('Could not clean up deleted history task %s', job_id)
                from ..corpus.archive_cleanup import delete_unreferenced
                archive = None
                try:
                    archive = delete_unreferenced(self.root.parent, state['spec']['corpusId'],
                                                  capture_lease=self.lease)
                except (RuntimeError, OSError):
                    # Keep the orphan visible for manual cleanup if it is still in use.
                    pass
                return dict(id=job_id, removed=True, archiveRemoved=bool(archive),
                            reclaimedBytes=archive['reclaimedBytes'] if archive else 0)
            finally:
                self.lease.release()

    def extend(self, job_id, start, end):
        """Keep saved history and append only the newly requested time ranges."""
        with self.lock:
            if self.thread and self.thread.is_alive():
                raise ValueError('请先暂停当前获取任务，再更新范围')
            self.get(job_id)
            first, last = date_range(start, end)
            if not self.lease.acquire():
                raise ValueError('另一个项目实例正在获取聊天记录，请先暂停')
            history = None
            try:
                history = History(self.root, job_id, self.runtime.client)
                history.check()
                spec = dict(history.spec)
                if max(last, spec['end']) - min(first, spec['start']) > 3660 * 86400:
                    raise ValueError('累计日期范围超过十年，请另建任务')
                additions = []
                if first < spec['start']:
                    additions.append((first, spec['start'] - 1))
                if last > spec['end']:
                    additions.append((spec['end'] + 1, last))
                if additions:
                    spec.update(start=min(first, spec['start']), end=max(last, spec['end']))
                    with history.db:
                        for left, right in additions:
                            for segment in range(left, right + 1, WEEK):
                                history.db.execute('INSERT INTO segments(task_id,start,end) VALUES(?,?,?)',
                                                   (job_id,segment, min(segment + WEEK - 1, right)))
                        history.db.execute('UPDATE capture_tasks SET spec=? WHERE id=?',
                                           (json.dumps(spec, ensure_ascii=False),job_id))
                    history.spec = spec
                    history.state('paused', '范围已扩展，已有消息保留；继续时只获取新增区间')
                return self.get(job_id)
            finally:
                if history:
                    history.close()
                self.lease.release()

    def start(self, job_id):
        with self.lock:
            if self.thread and self.thread.is_alive():
                raise ValueError('当前已有获取任务，请先等待或暂停，避免并行查询给 QQ 增加压力')
            state = self.get(job_id)
            if state['status'] == 'complete':
                return state
            if not self.lease.acquire():
                raise ValueError('另一个项目实例正在获取聊天记录，请在原窗口暂停后再继续')
            self.cancel = threading.Event()
            self.active = job_id
            operation = operation_id()
            last_failure = sanitize(state.pop('diagnostic', None))
            def work():
                client, task = None, None
                try:
                    client = Client(self.root)
                    task = History(self.root, job_id, client, self.cancel)
                    task.operation_id = operation
                    task.previous_diagnostic = last_failure and last_failure['id']
                    task.run()
                except Exception as error:
                    logging.getLogger(__name__).exception('NapCat history worker failed')
                    path = self.root / 'tasks' / job_id / 'state.json'
                    try:
                        value = json.loads(path.read_text(encoding='utf-8'))
                    except (OSError, ValueError):
                        value = dict(state)
                    if not value.get('diagnostic'):
                        value['diagnostic'] = record(self.root.parent, 'operation.failed', 'acquire', 'start',
                            recovery='checkpoint_preserved', provider='napcat', operation=operation,
                            previous=last_failure and last_failure['id'], evidence=error_evidence(error))
                    value.update(status='paused', message=value['diagnostic']['message'])
                    atomic_json(path, value)
                finally:
                    try:
                        if task:
                            task.close()
                    finally:
                        try:
                            if client:
                                client.close()
                        finally:
                            self.active = None
                            self.lease.release()
            try:
                state.pop('captureProgress', None)
                state.update(status='queued', message='准备继续获取', operationId=operation)
                atomic_json(self.root / 'tasks' / job_id / 'state.json', state)
                self.thread = threading.Thread(target=work, daemon=True, name='napcat-history')
                self.thread.start()
            except Exception:
                self.active = None
                self.thread = None
                self.lease.release()
                raise
            return state

    def pause(self, job_id):
        if self.active == job_id:
            self.cancel.set()
        return self.get(job_id)

    def close(self):
        self.cancel.set()
        if self.thread:
            self.thread.join(timeout=1)
