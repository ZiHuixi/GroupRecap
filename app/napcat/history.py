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
import threading
import time
import uuid

from .client import AccountChanged, Client, ConnectionError, NativeError, page
from .runtime import atomic_json
from .locking import Lease
from ..corpus import Corpus
from ..corpus.store import corpus_id, corpus_path

TZ = timezone(timedelta(hours=8))
ACTIVE = ('queued', 'running', 'waiting', 'verifying')


def date_range(start, end, now=None):
    try:
        start = datetime.combine(date.fromisoformat(start), daytime(), TZ)
        end = datetime.combine(date.fromisoformat(end) + timedelta(days=1), daytime(), TZ)
    except (ValueError, TypeError):
        raise ValueError('请选择有效的起止日期') from None
    cutoff = min(int(end.timestamp()) - 1, int(time.time() if now is None else now))
    if start.timestamp() > cutoff or (end - start).days > 3660:
        raise ValueError('日期范围无效或超过十年，请缩小范围')
    return int(start.timestamp()), cutoff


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
        self.page_size = 1000
        self.successes = 0
        self.last_query = 0.0
        self.consecutive_failures = 0

    @classmethod
    def create(cls, root, account, group, name, start, end):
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
            db.execute('INSERT INTO capture_tasks VALUES(?,?)', (job_id,json.dumps(spec, ensure_ascii=False)))
            for first in range(start, end + 1, 7 * 86400):
                db.execute('INSERT INTO segments(task_id,start,end) VALUES(?,?,?)', (job_id,first, min(first + 7 * 86400 - 1, end)))
        atomic_json(folder / 'state.json', dict(id=job_id, status='paused', messages=0, spec=spec,
                                             message='任务已保存，可以开始获取'))
        return job_id

    def close(self):
        self.corpus.close()

    def count(self):
        return self.db.execute('SELECT COUNT(*) FROM messages WHERE ts BETWEEN ? AND ?',
            (self.spec['start'],self.spec['end'])).fetchone()[0]

    def _wait(self, seconds):
        if self.cancel.wait(seconds):
            raise InterruptedError()

    def check(self):
        if self.cancel.is_set():
            raise InterruptedError()
        account = self.client.status().get('account') or {}
        if account.get('online') is False:
            raise ConnectionError('QQ 已断线，等待重新登录后续传')
        if str(account.get('uin') or '') != self.spec['account']:
            if account.get('uin') and account['uin'] != '0':
                raise AccountChanged('登录账号已更换，此任务只能由原账号续传')
            raise ConnectionError('QQ 已断线，等待重新登录后续传')

    def state(self, status, message='', **extra):
        rows = [dict(r) for r in self.db.execute('SELECT * FROM segments WHERE task_id=? AND status!="split" ORDER BY start',(self.job_id,))]
        value = dict(id=self.job_id, spec=self.spec, status=status, message=message,
                     messages=self.message_count,
                     completedSegments=sum(r['status'] == 'complete' for r in rows), totalSegments=len(rows),
                     segments=rows, updated=int(time.time()), **extra)
        atomic_json(self.root / 'state.json', value)
        now = time.monotonic()
        previous = getattr(self, '_logged_state', None)
        if previous != status or now - getattr(self, '_logged_at', 0) >= 10:
            from ..infra.log import get
            labels = {'running': '正在获取', 'waiting': '等待QQ连接或查询恢复', 'verifying': '补充并核验消息',
                      'complete': '获取完成', 'complete_with_warnings': '获取完成（存在未展开内容）',
                      'incomplete': '部分区间未完成，可继续', 'paused': '已暂停并保存断点', 'error': '获取失败，断点已保留'}
            get('history').info('聊天获取 %s · %s · %d 条 · 区间 %d/%d', self.job_id[:8],
                labels.get(status, '处理中'), self.message_count, value['completedSegments'], len(rows))
            self._logged_state, self._logged_at = status, now
        return value

    def request(self, op, **params):
        fixed_count = params.pop('count', None)
        for attempt in range(5):
            self.check()
            self.wait(max(0.0, 0.5 - (time.monotonic() - self.last_query)))
            try:
                self.last_query = time.monotonic()
                messages, exhausted = page(self.client.query(op, self.spec['account'], group=self.spec['group'],
                                                           count=fixed_count or self.page_size, **params))
                self.consecutive_failures = 0
                self.successes += 1
                if self.successes >= 5:
                    self.page_size = min(1000, self.page_size * 2)
                    self.successes = 0
                return messages, exhausted
            except NativeError:
                self.consecutive_failures += 1
                if self.consecutive_failures >= 10:
                    raise AccountChanged('QQ 持续查询失败，已暂停并保留断点；请等待服务恢复后续传') from None
                self.successes = 0
                self.page_size = max(100, self.page_size // 2)
                if attempt == 4:
                    raise
                self.state('waiting', '查询未完成，缩小页面并冷却重试')
                self.wait(min(60, 3 * 2 ** attempt) * random.uniform(0.9, 1.1))
        raise NativeError('历史查询重试耗尽')

    def validate(self, messages, row=None, cursor=0):
        result = []
        for raw in messages:
            try:
                ident, seq, stamp = str(raw['msgId']), int(raw['msgSeq']), int(raw['msgTime'])
                correct_peer = str(raw['peerUid']) == self.spec['group'] and raw['chatType'] == 2
                if not correct_peer or not ident.isascii() or not ident.isdigit() or int(ident) <= 0 or seq <= 0:
                    raise ValueError()
                if row and not row['start'] <= stamp <= row['end']:
                    raise ValueError()
                if cursor and seq > cursor:
                    raise ValueError()
                result.append((ident, seq, stamp, raw))
            except (KeyError, ValueError, TypeError):
                # Non-retryable: don't split wrong-account/wrong-peer/invalid-cursor responses.
                raise AccountChanged('消息会话、标识、时间或游标不符合任务，已停止且保留原断点') from None
        return result

    def save(self, row, records, cursor):
        try:
            self.corpus.ingest((r[3] for r in records), checkpoint=(self.job_id,row['id'],cursor))
        except ValueError as error:
            raise AccountChanged(str(error)) from None
        self.message_count = self.count()
        self.state('running', '已保存本批消息与断点')

    def boundary(self, row, cursor):
        seen = {r[0] for r in self.db.execute('SELECT id FROM messages WHERE seq=?', (cursor,))}
        for _ in range(100):
            oldest = self.db.execute('SELECT id FROM messages WHERE seq=? ORDER BY ts,LENGTH(id),id LIMIT 1', (cursor,)).fetchone()
            if not oldest:
                raise NativeError('分页边界缺少消息 ID')
            messages, exhausted = self.request('historyById', message=oldest[0])
            records = self.validate(messages, cursor=cursor)
            same = [r for r in records if r[1] == cursor and row['start'] <= r[2] <= row['end']]
            added = {r[0] for r in same} - seen
            self.save(row, same, cursor)
            seen.update(added)
            if exhausted or not messages or any(r[1] < cursor for r in records):
                return
            if not added:
                if len(messages) == 1 and str(messages[0]['msgId']) == oldest[0]:
                    return
                raise NativeError('同序号消息游标没有前进，保留断点而不跳过边界')
        raise NativeError('同序号消息超过补读页数预算')

    def verify_edges(self, row):
        for ascending in (True, False):
            messages, _ = self.request('history', start=row['start'], end=row['end'], cursor='0', ascending=ascending, count=10)
            for ident, seq, stamp, _ in self.validate(messages, row):
                saved = self.db.execute('SELECT seq,ts FROM messages WHERE id=?', (ident,)).fetchone()
                if not saved or tuple(saved) != (seq, stamp):
                    raise NativeError('分段首尾回查发现缺失，将保留已取消息并重试')

    def fetch_segment(self, row):
        cursor = row['cursor']
        empty = 0
        for _ in range(100000):
            messages, exhausted = self.request('history', start=row['start'], end=row['end'], cursor=str(cursor))
            records = self.validate(messages, row, cursor)
            if not records:
                empty += 1
                if empty < 2:
                    self.wait(2)
                    continue
                break
            empty = 0
            next_cursor = min(r[1] for r in records)
            self.save(row, records, next_cursor)
            if exhausted:
                break
            if cursor and next_cursor == cursor:
                self.boundary(row, cursor)
                next_cursor = cursor - 1
                with self.db:
                    self.db.execute('UPDATE segments SET cursor=? WHERE id=?', (next_cursor, row['id']))
                if next_cursor <= 0:
                    break
            cursor = next_cursor
        else:
            raise NativeError('分页达到预算，保留断点')
        self.verify_edges(row)
        with self.db:
            self.db.execute('UPDATE segments SET status="complete",error="" WHERE id=?', (row['id'],))

    def split(self, row):
        if row['end'] - row['start'] + 1 < 7200 or self.db.execute('SELECT COUNT(*) FROM segments WHERE task_id=?',(self.job_id,)).fetchone()[0] >= 8191:
            return False
        middle = (row['start'] + row['end']) // 2
        with self.db:
            self.db.execute('UPDATE segments SET status="split" WHERE id=?', (row['id'],))
            self.db.executemany('INSERT INTO segments(task_id,start,end) VALUES(?,?,?)', [(self.job_id,row['start'], middle), (self.job_id,middle + 1, row['end'])])
        return True

    def coalesce_sparse(self, completed):
        """Amortize empty-range verification, without changing page limits/rate.

        Only untouched adjacent future segments qualify. A failed combined
        segment follows the existing split/retry path; committed cursors and
        completed segments are never rewritten.
        """
        if completed['pages'] > 4 or self.page_size < 1000:
            return
        count = self.db.execute('SELECT COUNT(*) FROM messages WHERE ts BETWEEN ? AND ?',
                                (completed['start'], completed['end'])).fetchone()[0]
        if count > 250:
            return
        rows = self.db.execute('SELECT * FROM segments WHERE task_id=? AND status!="split" AND start>? ORDER BY start LIMIT 4',
                               (self.job_id,completed['end'])).fetchall()
        if len(rows) < 2 or rows[0]['start'] != completed['end'] + 1:
            return
        selected = []
        for row in rows:
            if (row['status'] != 'pending' or row['cursor'] or row['pages'] or row['error']
                    or row['end'] - rows[0]['start'] + 1 > 28 * 86400
                    or selected and selected[-1]['end'] + 1 != row['start']):
                break
            selected.append(row)
        if len(selected) < 2:
            return
        with self.db:
            self.db.executemany('UPDATE segments SET status="split" WHERE id=?', [(r['id'],) for r in selected])
            self.db.execute('INSERT INTO segments(task_id,start,end) VALUES(?,?,?)', (self.job_id,selected[0]['start'], selected[-1]['end']))

    def run(self):
        self.state('running', '正在读取历史记录')
        try:
            for pass_index in range(3):
                attempted = set()
                while True:
                    rows = self.db.execute('SELECT * FROM segments WHERE task_id=? AND status NOT IN ("complete","split") ORDER BY start',(self.job_id,)).fetchall()
                    row = next((r for r in rows if r['id'] not in attempted), None)
                    if row is None:
                        break
                    attempted.add(row['id'])
                    recovery_deadline = time.monotonic() + 600
                    while True:
                        try:
                            self.fetch_segment(row)
                            completed = self.db.execute('SELECT * FROM segments WHERE id=?', (row['id'],)).fetchone()
                            self.coalesce_sparse(completed)
                            break
                        except ConnectionError:
                            if time.monotonic() >= recovery_deadline:
                                raise
                            self.state('waiting', 'QQ 断线或旧查询未结束，等待恢复；可随时暂停')
                            self.wait(5)
                            # Read the most recently committed cursor, not the initial row.
                            row = self.db.execute('SELECT * FROM segments WHERE id=?', (row['id'],)).fetchone()
                        except NativeError as error:
                            with self.db:
                                self.db.execute('UPDATE segments SET status="failed",error=? WHERE id=?', (str(error), row['id']))
                            self.split(row)
                            break
                remaining = self.db.execute('SELECT COUNT(*) FROM segments WHERE task_id=? AND status NOT IN ("complete","split")',(self.job_id,)).fetchone()[0]
                if not remaining:
                    self.enrich()
                    return self.publish()
                if pass_index < 2:
                    self.state('waiting', '部分区间未完成，冷却后继续')
                    self.wait(30)
            return self.state('incomplete', '仍有失败区间，已保留成功数据；可以续传')
        except InterruptedError:
            return self.state('paused', '已暂停，已保存的消息和断点可以续传')
        except (ConnectionError, AccountChanged) as error:
            return self.state('paused', str(error))
        except Exception:
            self.state('error', '任务未完成，已保留数据；请检查磁盘空间与运行环境后续传')
            raise

    def enrich(self):
        """Expand forwards without flattening them into the group's message count."""
        self.state('verifying', '正在补充合并转发；原消息和抓取断点已保存')
        cache = {}
        def expand(raw, depth, seen, budget, outer):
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
                            # Native API addresses the outermost *message ID*,
                            # not the card's resId; nested cards retain this root.
                            inner, _ = self.request('forwards', root=outer, message=str(raw['msgId']))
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
        after = 0
        while True:
            rows = self.db.execute('''SELECT v.mid,m.id,v.raw_id FROM message_versions v
                CROSS JOIN messages m ON m.mid=v.mid
                WHERE v.mid>? AND v.valid_to IS NULL AND v.forward_failures<>0
                AND m.ts BETWEEN ? AND ? ORDER BY v.mid LIMIT 128''',
                (after,self.spec['start'],self.spec['end'])).fetchall()
            if not rows:
                break
            for entry in rows:
                after = entry['mid']
                self.enrich_one(entry,cache,expand)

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

    def publish(self):
        self.check()
        self.state('verifying','正在建立可查询的消息版本与引用索引')
        _, diagnostics = self.corpus.project(should_stop=self.cancel.is_set)
        self.check()
        dataset = self.corpus.freeze(self.spec['start']*1000,self.spec['end']*1000+999,
            self.spec['name'],diagnostics=diagnostics)
        with self.corpus.db:
            self.corpus.db.execute('INSERT OR REPLACE INTO dataset_pins VALUES(?,?)',
                ('capture:'+self.job_id,dataset.dataset_id))
        failures = self.db.execute('''SELECT COALESCE(SUM(v.forward_failures),0) FROM messages m
            JOIN message_versions v ON v.mvid=m.current_mvid WHERE m.ts BETWEEN ? AND ?''',
            (self.spec['start'],self.spec['end'])).fetchone()[0]
        atomic_json(self.root / 'diagnostics.json',diagnostics)
        atomic_json(self.root / 'verification.json',dict(messages=self.count(),dataset=dataset.as_dict(),forwardFailures=failures,
            scope='已保存消息、归一化版本及分段首尾样本；不保证 QQ 服务端历史完整'))
        return self.state('complete_with_warnings' if failures else 'complete',
            f'消息已核验；{failures} 处合并转发未展开，保留外层卡片，可重试或分析' if failures else '消息已获取并通过核验，可以开始分析',
            dataset=dataset.as_dict(),forwardFailures=failures)


class Tasks:
    def __init__(self, runtime):
        self.runtime = runtime
        self.root = runtime.root
        self.lock = threading.RLock()
        self.thread = None
        self.cancel = threading.Event()
        self.active = None
        self.lease = Lease(self.root / 'tasks.lock')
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
            value = self.get(path.parent.name)
            result.append(value)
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
                db = corpus.db
                spec = json.loads(db.execute('SELECT spec FROM capture_tasks WHERE id=?',(job_id,)).fetchone()[0])
                if value['spec'] != spec:
                    rows = [dict(r) for r in db.execute('SELECT * FROM segments WHERE task_id=? AND status!="split" ORDER BY start',(job_id,))]
                    value.update(spec=spec, status='paused', completedSegments=sum(r['status'] == 'complete' for r in rows),
                                 totalSegments=len(rows), segments=rows,
                                 message='日期范围已保存，可以继续获取新增区间；旧报告仍可打开')
                    value.pop('dataset',None)
                    atomic_json(folder / 'state.json', value)
            if (folder / 'diagnostics.json').is_file():
                value['diagnostics'] = json.loads((folder / 'diagnostics.json').read_text(encoding='utf-8'))
            if (folder / 'analyses.json').is_file():
                value['analyses'] = json.loads((folder / 'analyses.json').read_text(encoding='utf-8'))
            return value
        except OSError:
            raise ValueError('找不到该获取任务') from None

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
                            for segment in range(left, right + 1, 7 * 86400):
                                history.db.execute('INSERT INTO segments(task_id,start,end) VALUES(?,?,?)',
                                                   (job_id,segment, min(segment + 7 * 86400 - 1, right)))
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
            def work():
                client, task = None, None
                try:
                    client = Client(self.root)
                    task = History(self.root, job_id, client, self.cancel)
                    task.run()
                except Exception:
                    logging.getLogger(__name__).exception('NapCat history worker failed')
                    value = self.get(job_id)
                    value.update(status='paused', message='任务启动或保存失败，已保留断点；检查磁盘空间及本项目日志后继续')
                    atomic_json(self.root / 'tasks' / job_id / 'state.json', value)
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
                state.update(status='queued', message='准备继续获取')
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
