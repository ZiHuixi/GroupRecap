"""Persistent local AI queue. Credentials live only in worker memory.

Every unit is checkpointed separately. A restarted process pauses unfinished
jobs and marks interrupted calls uncertain; retries always require user action.
"""
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from copy import deepcopy
from math import ceil, isfinite
import re
from statistics import median
import threading
import uuid

from . import ai_images, ai_run, ai_cost, ai_budget
from .ai_cost import now
from .ai import DEFAULT_BASE_URL, DEFAULT_MODEL, validate_config
from ..infra.log import get

_LOG = get('ai')


def remaining_time(units, durations, concurrency):
    """Estimate each outstanding phase independently since images finish before copy starts."""
    estimates = {}
    for kind in ('image', 'copy'):
        phase_units = [unit for unit in units if unit['kind'] == kind]
        pending = sum(unit['status'] in ('queued', 'running') for unit in phase_units)
        if not pending:
            continue
        samples = [durations.get(unit['id']) for unit in phase_units if unit['status'] == 'success']
        samples = [seconds for seconds in samples if type(seconds) in (int, float) and isfinite(seconds) and seconds > 0]
        estimates[kind] = ceil(ceil(pending / concurrency) * median(samples)) if samples else None
    if not estimates:
        return None
    phase = next(iter(estimates))
    seconds = list(estimates.values())
    return {'phase': phase, 'phaseRemainingSeconds': estimates[phase],
            'remainingSeconds': None if None in seconds else sum(seconds)}


class Jobs:
    def __init__(self, db, paths):
        self.db, self.paths = db, paths
        self.lock = threading.RLock()
        self.active = {}
        self.closed = False
        for job in db.list_ai_jobs():
            if job['status'] in ('running', 'pausing'):
                units = db.ai_units(job['id'])
                interrupted = {u['id'] for u in units if u['status'] == 'running'}
                for unit in units:
                    if unit['status'] == 'running':
                        unit.update(status='uncertain', error='程序在等待响应时退出。该请求可能已计费；继续将重试这批，建议先核对服务商账单。')
                        db.save_ai_unit(job['id'], unit)
                for record in db.list_ai_job_requests(job['id']):
                    if record.get('unitId') in interrupted and record.get('status') == 'pending':
                        record.update(status='interrupted', finishedAt=now(), error='程序在等待响应时退出，费用未知；重试可能再次计费。')
                        db.save_ai_request(record)
                job.update(status='paused', error='程序重新启动，任务已暂停。密钥未落盘，点击继续后恢复；中断请求可能已计费。')
                ai_budget.update(db, job, units)
                db.save_ai_job(job)

    def create(self, body, batches, owners, resources, image_summary, roster, key):
        profile_id = body.get('profile_id')
        if profile_id is not None and (not isinstance(profile_id, str) or not re.fullmatch(r'[A-Za-z0-9-]{1,64}', profile_id)):
            raise ValueError('模型配置标识无效')
        snapshot, bases = ai_budget.initial(self.db, batches, body, image_summary['new'])
        with self.lock:
            if any(j['report_id'] == body['report_id'] and j['template'] == body['template'] and j['status'] in ('running', 'pausing') for j in self.db.list_ai_jobs()):
                raise ValueError('这份 Recap 已有进行中的任务，请先暂停或等待完成')
            job = {'id': uuid.uuid4().hex, 'report_id': body['report_id'], 'template': body['template'], 'status': 'paused',
                   'createdAt': now(), 'config': {k: body[k] for k in ('report_id', 'template', 'base_url', 'model', 'cost_options', 'concurrency', 'batch_members', 'content_mode', 'analyze_images', 'image_limit') if k in body},
                   'members': body.get('members', []), 'include_group': body.get('include_group', False),
                   'only_missing': body.get('only_missing', True), 'owners': owners, 'images': image_summary,
                   'resources': resources, 'error': '', 'warnings': [], 'revision': 0,
                   'initialBudget': snapshot}
            if profile_id is not None:
                job['config']['profile_id'] = profile_id
            units = []
            for resource in {r['cacheId']: r for r in resources}.values():
                if not self.db.get_ai_image(resource['cacheId']):
                    units.append({'kind': 'image', 'resource': resource, 'roster': roster})
            units.extend({'kind': 'copy', 'tasks': batch, 'budgetBasis': basis} for batch, basis in zip(batches, bases))
            for i, unit in enumerate(units):
                unit.update(id=i, status='queued')
            self.db.create_ai_job(job, units)
            self.resume(job['id'], key, connection=job['config'])
            return job['id']

    def resume(self, job_id, key, *, skip_images=False, concurrency=None, cost_options=None, connection=None):
        with self.lock:
            job = self.db.get_ai_job(job_id)
            if not job:
                raise ValueError('任务不存在')
            if self.closed:
                raise ValueError('程序正在退出，请重新启动后继续')
            if job_id in self.active:
                return
            if any(self.db.get_ai_job(k)['report_id'] == job['report_id'] and self.db.get_ai_job(k)['template'] == job['template'] for k in self.active):
                raise ValueError('这份 Recap 已有进行中的任务')
            if not key:
                raise ValueError('请填写 API Key 后继续，任务不会保存密钥')
            config = job['config']
            connection = connection or {}
            mismatch = '请使用创建任务时的模型配置继续生成'
            if config.get('profile_id') and config['profile_id'] != connection.get('profile_id'):
                raise ValueError(mismatch)
            if config.get('profile_id') or 'base_url' in connection or 'model' in connection:
                base_url, model = connection.get('base_url'), connection.get('model')
                validate_config(base_url, model)
                expected_url = (config.get('base_url') or DEFAULT_BASE_URL).rstrip('/')
                expected_model = config.get('model') or DEFAULT_MODEL
                if (base_url or DEFAULT_BASE_URL).rstrip('/') != expected_url or (model or DEFAULT_MODEL) != expected_model:
                    raise ValueError(mismatch)
            if concurrency is not None:
                if type(concurrency) is not int or not 1 <= concurrency <= 6:
                    raise ValueError('并发数须为 1–6')
                job['config']['concurrency'] = concurrency
            if cost_options is not None:
                job['config']['cost_options'] = cost_options
            skipped_images = 0
            for unit in self.db.ai_units(job_id):
                if skip_images and unit['kind'] == 'image' and unit['status'] in ('queued', 'failed', 'uncertain'):
                    unit['status'] = 'skipped'
                    skipped_images += 1
                    self.db.save_ai_unit(job_id, unit)
                elif unit['status'] in ('failed', 'uncertain'):
                    unit.update(status='queued', error='')
                    self.db.save_ai_unit(job_id, unit)
            if skipped_images:
                job.setdefault('warnings', []).append(f'{skipped_images} 张尚未识别完成的图片已由用户跳过；评价不使用这些图片的画面语义，已成功识别的描述仍可使用。')
            job.update(status='running', error='')
            ai_budget.update(self.db, job, self.db.ai_units(job_id))
            self.db.save_ai_job(job)
            event = threading.Event()
            thread = threading.Thread(target=self._run, args=(job_id, key, event), daemon=True)
            self.active[job_id] = (event, thread)
            thread.start()

    def pause(self, job_id):
        with self.lock:
            job = self.db.get_ai_job(job_id)
            if not job:
                raise ValueError('任务不存在')
            if job_id in self.active:
                self.active[job_id][0].set()
                job['status'] = 'pausing'
                self.db.save_ai_job(job)

    def _execute(self, job, unit, key):
        config = {**job['config'], 'job_id': job['id'], 'unit_id': unit['id']}
        if unit['kind'] == 'image':
            ai_images.describe(self.paths, self.db, unit['resource'], config, key, unit['roster'])
            return {}
        tasks = deepcopy(unit['tasks'])
        ai_images.hydrate(tasks, job['resources'], self.db)
        return ai_run.execute(self.db, tasks, config, key)

    def _run(self, job_id, key, event):
        job = self.db.get_ai_job(job_id)
        units = self.db.ai_units(job_id)
        limit = job['config'].get('concurrency', 3)
        remaining = sum(u['status'] == 'queued' for u in units)
        _LOG.info('AI 批量文案 %s · 开始 · 待处理 %d 批 · 并发 %d', job_id[-8:], remaining, limit)
        try:
            with ThreadPoolExecutor(max_workers=limit, thread_name_prefix='ai-copy') as pool:
                for kind in ('image', 'copy'):
                    pending = [u for u in units if u['kind'] == kind and u['status'] == 'queued']
                    if pending:
                        _LOG.info('AI 批量文案 %s · %s %d 批', job_id[-8:], '识图' if kind == 'image' else '生成文案', len(pending))
                    if kind == 'copy' and job.get('initialBudget') and job['images']['new']:
                        # Captions are now available. Recount once per phase,
                        # then reuse bases for all later progress predictions.
                        cfg = ai_cost.resolved_options(self.db, job['config'].get('cost_options'))
                        for unit in pending:
                            tasks = deepcopy(unit['tasks'])
                            ai_images.hydrate(tasks, job['resources'], self.db)
                            unit['budgetBasis'] = ai_cost.estimate_basis(tasks, job['config'].get('model') or DEFAULT_MODEL, cfg)
                            self.db.save_ai_unit(job_id, unit)
                        ai_budget.update(self.db, job, units)
                        self.db.save_ai_job(job)
                    running = {}
                    while pending or running:
                        with self.lock:
                            while pending and len(running) < limit and not event.is_set():
                                unit = pending.pop(0)
                                unit['status'] = 'running'
                                self.db.save_ai_unit(job_id, unit)
                                running[pool.submit(self._execute, job, unit, key)] = unit
                        if not running:
                            break
                        finished, _ = wait(running, timeout=.5, return_when=FIRST_COMPLETED)
                        for future in finished:
                            unit = running.pop(future)
                            try:
                                result = future.result()
                                unit.update(status='success', result=result)
                            except Exception as error:
                                # Expected provider errors are credential-sanitized upstream.
                                detail = str(error) if isinstance(error, ValueError) else '本地任务异常（'+type(error).__name__+'），已暂停；请查看程序日志。'
                                unit.update(status='failed', error=detail)
                                event.set()
                                job['error'] = detail
                                if '429' in detail:
                                    limit = max(1, limit//2)
                                    job['config']['concurrency'] = limit
                                    job['error'] += '\n已降低并发；不会自动重试，点击继续后才重试失败批次。'
                            with self.lock:
                                job['revision'] += 1
                                unit['revision'] = job['revision']
                                self.db.save_ai_unit(job_id, unit)
                                job['status'] = 'pausing' if event.is_set() else 'running'
                                ai_budget.update(self.db, job, units)
                                self.db.save_ai_job(job)
                        if event.is_set() and not running:
                            break
                    if event.is_set():
                        break
        finally:
            key = ''
            with self.lock:
                job['status'] = 'completed' if all(u['status'] in ('success', 'skipped') for u in units) else 'paused'
                ai_budget.update(self.db, job, units)
                self.db.save_ai_job(job)
                self.active.pop(job_id, None)
                counts = {status: sum(u['status'] == status for u in units)
                          for status in ('success', 'failed', 'skipped')}
                _LOG.info('AI 批量文案 %s · %s · 成功 %d，失败 %d，跳过 %d 批', job_id[-8:],
                          '已完成' if job['status'] == 'completed' else '已暂停，可继续',
                          counts['success'], counts['failed'], counts['skipped'])

    def image_results(self, job_id):
        with self.lock:
            job = self.db.get_ai_job(job_id)
            if not job:
                raise ValueError('任务不存在')
            resources = {}
            for index, resource in enumerate(job.get('resources', [])):
                resources.setdefault(resource['cacheId'], index)
            units = {u['resource']['cacheId']: u for u in self.db.ai_units(job_id, kind='image')}
            cached = self.db.get_ai_images(resources)
            rows = []
            for cache_id, index in resources.items():
                unit = units.get(cache_id)
                description = cached.get(cache_id, {}).get('description', '')
                status = unit['status'] if unit else 'cached'
                if status in ('success', 'cached') and not description:
                    status = 'unavailable'
                row = {'index': index, 'status': status}
                if status in ('success', 'cached'):
                    row['description'] = description
                elif status in ('failed', 'uncertain'):
                    row['error'] = unit.get('error', '').partition('\n')[0]
                rows.append(row)
            return rows

    def view(self, job_id, after=0):
        with self.lock:
            job = self.db.get_ai_job(job_id)
            if not job:
                raise ValueError('任务不存在')
            units = self.db.ai_unit_summaries(job_id)
            eta = None
            if job['status'] == 'running':
                eta = remaining_time(units, self.db.ai_job_request_durations(job_id), job['config'].get('concurrency', 3))
            copy_units = [u for u in units if u['kind'] == 'copy']
            completed = [u for u in copy_units if u['status'] == 'success']
            rows = []
            for unit in self.db.ai_finished_units(job_id, after):
                tasks = {t['id']: t for t in unit['tasks']}
                notices = {n['id']: n['message'] for n in unit['result'].get('notices', [])}
                for row in unit['result']['copies']:
                    task = tasks[row['id']]
                    rows.append({**row, 'label': task['label'], 'minChars': task['slot'].get('minChars', 1),
                                 'maxChars': task['slot']['maxChars'], 'targetChars': task['slot'].get('targetChars'), 'notice': notices.get(row['id'], '')})
            return {k: job[k] for k in ('id', 'status', 'createdAt', 'revision', 'members', 'include_group', 'only_missing', 'error', 'images', 'config')} | {
                'totalRequests': len(copy_units), 'completedRequests': len(completed),
                'totalSlots': sum(u['slots'] for u in copy_units), 'completedSlots': sum(u['slots'] for u in completed),
                'activeRequests': sum(u['status'] == 'running' for u in units),
                'failedRequests': sum(u['status'] in ('failed', 'uncertain') for u in units),
                'imageCompleted': sum(u['kind'] == 'image' and u['status'] == 'success' for u in units),
                'warnings': job.get('warnings', []), 'failedImages': sum(u['kind'] == 'image' and u['status'] in ('failed', 'uncertain') for u in units),
                'copies': rows, 'uncertain': any(u['status'] == 'uncertain' for u in units),
                'initialBudget': job.get('initialBudget'), 'budget': job.get('budget'), 'eta': eta}

    def close(self):
        with self.lock:
            self.closed = True
            threads = list(self.active.values())
            for event, _ in threads:
                event.set()
        # Let in-flight provider calls finish and checkpoint. No new requests.
        for _, thread in threads:
            thread.join(timeout=100)
