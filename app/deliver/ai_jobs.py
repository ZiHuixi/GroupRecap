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
import time
import uuid

from . import ai_images, ai_run, ai_cost, ai_budget
from .ai_cost import now
from .ai import DEFAULT_BASE_URL, DEFAULT_MODEL, copy_transport, validate_config
from .ai_content import cleaner
from ..infra.log import get
from ..infra.diagnostics import error_evidence, format_summary, merge_evidence, operation_id, record, sanitize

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


def needs_image_review(job, units):
    if not job.get('config', {}).get('review_images') or job.get('imagesReviewed'):
        return False
    images = [unit['status'] for unit in units if unit['kind'] == 'image']
    return (all(status in ('success', 'skipped') for status in images)
            and (bool(job['images'].get('cached')) or 'success' in images)
            and any(unit['kind'] == 'copy' and unit['status'] == 'queued' for unit in units))


class Jobs:
    def __init__(self, db, paths):
        self.db, self.paths = db, paths
        self.lock = threading.RLock()
        self.active = {}
        self.copy_progress = {}
        self.closed = False
        for job in db.list_ai_jobs():
            if job['status'] in ('running', 'pausing'):
                units = db.ai_units(job['id'])
                interrupted = {u['id'] for u in units if u['status'] == 'running'}
                for unit in units:
                    if unit['status'] == 'running':
                        unit.update(status='uncertain', error='程序在等待响应时退出。该请求可能已计费；继续将重试这批，建议先核对服务商账单。')
                        db.save_ai_unit(job['id'], unit)
                for request in db.list_ai_job_requests(job['id']):
                    if request.get('unitId') in interrupted and request.get('status') == 'pending':
                        request.update(status='interrupted', finishedAt=now(), error='程序在等待响应时退出，费用未知；重试可能再次计费。')
                        db.save_ai_request(request)
                job.update(status='paused', error='程序重新启动，任务已暂停。密钥未落盘，点击继续后恢复；中断请求可能已计费。')
                job['diagnostic'] = record(paths.root, 'ai.request.interrupted', 'ai', 'recovery',
                    recovery='retained', operation=job.get('operationId'), evidence={'failedCount': len(interrupted)})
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
                   'createdAt': now(), 'config': {k: body[k] for k in ('report_id', 'template', 'base_url', 'model', 'cost_options', 'concurrency', 'batch_members', 'content_mode', 'analyze_images', 'image_limit', 'review_images') if k in body},
                   'members': body.get('members', []), 'include_group': body.get('include_group', False),
                   'only_missing': body.get('only_missing', True), 'owners': owners, 'images': image_summary,
                   'resources': resources, 'error': '', 'warnings': [], 'revision': 0,
                   'initialBudget': snapshot}
            job['config'].update(copy_transport(body))
            if 'image_tier' in body:
                job['config']['image_tier'] = body['image_tier']
            if profile_id is not None:
                job['config']['profile_id'] = profile_id
            units = []
            for resource in {r['cacheId']: r for r in resources}.values():
                if not self.db.get_ai_image(resource['cacheId']):
                    units.append({'kind': 'image', 'resource': resource, 'roster': roster})
            units.extend({'kind': 'copy', 'tasks': batch, 'budgetBasis': basis} for batch, basis in zip(batches, bases))
            for i, unit in enumerate(units):
                unit.update(id=i, status='queued')
            reviewing = needs_image_review(job, units)
            if reviewing:
                ai_budget.update(self.db, job, units)
            self.db.create_ai_job(job, units)
            if not reviewing:
                self.resume(job['id'], key, connection=job['config'])
            return job['id']

    def resume(self, job_id, key, *, skip_images=False, approve_images=False, redo=None, roster=(),
               concurrency=None, cost_options=None, connection=None):
        with self.lock:
            job = self.db.get_ai_job(job_id)
            if not job:
                raise ValueError('任务不存在')
            if self.closed:
                raise ValueError('程序正在退出，请重新启动后继续')
            if job_id in self.active:
                if redo is not None:
                    raise ValueError('已有识图请求正在处理')
                return
            if any(self.db.get_ai_job(k)['report_id'] == job['report_id'] and self.db.get_ai_job(k)['template'] == job['template'] for k in self.active):
                raise ValueError('这份 Recap 已有进行中的任务')
            if not key:
                raise ValueError('请填写 API Key 后继续，任务不会保存密钥')
            units = self.db.ai_units(job_id)
            reviewing = job['status'] == 'paused' and needs_image_review(job, units)
            if reviewing and redo is None:
                if not approve_images:
                    raise ValueError('请确认识图结果后再生成文案')
                job['imagesReviewed'] = True
            elif approve_images and not job.get('imagesReviewed'):
                raise ValueError('识图尚未完成，暂不能确认')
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
            for field in ('stream', 'read_timeout'):
                if field in connection:
                    job['config'].update(copy_transport({**job['config'], **connection}))
                    break
            changed_units = []
            if redo is not None:
                if not reviewing or approve_images or skip_images:
                    raise ValueError('请在确认识图结果前打回重做')
                changed_units.append(self._queue_image_redo(job, units, redo, roster))
            skipped_images = 0
            for unit in units:
                if skip_images and unit['kind'] == 'image' and unit['status'] in ('queued', 'failed', 'uncertain'):
                    unit['status'] = 'skipped'
                    skipped_images += 1
                    changed_units.append(unit)
                elif unit['status'] in ('failed', 'uncertain'):
                    unit.update(status='queued', error='')
                    changed_units.append(unit)
            if skipped_images:
                job.setdefault('warnings', []).append(f'{skipped_images} 张尚未识别完成的图片已由用户跳过；评价不使用这些图片的画面语义，已成功识别的描述仍可使用。')
            job.update(status='running', error='')
            last_failure = sanitize(job.pop('diagnostic', None))
            job.update(operationId=operation_id(), previousDiagnosticId=last_failure and last_failure['id'])
            ai_budget.update(self.db, job, units)
            self.db.save_ai_job(job, units=changed_units)
            event = threading.Event()
            thread = threading.Thread(target=self._run, args=(job_id, key, event), daemon=True)
            self.active[job_id] = (event, thread)
            thread.start()

    def _queue_image_redo(self, job, units, redo, roster):
        index, feedback = redo.get('index'), redo.get('feedback', '')
        if type(index) is not int or not 0 <= index < len(job['resources']):
            raise ValueError('本次任务没有这张图片')
        if not isinstance(feedback, str) or len(feedback) > 500:
            raise ValueError('修改意见最多 500 个字符')
        resource = job['resources'][index]
        cache_id = resource['cacheId']
        original = self.db.get_ai_image(cache_id)
        if not original:
            raise ValueError('这张图没有可重做的描述')
        unit = next((u for u in units if u['kind'] == 'image' and u['resource']['cacheId'] == cache_id), None)
        if unit is None:
            unit = {'id': max(u['id'] for u in units) + 1, 'kind': 'image', 'resource': resource}
            units.append(unit)
            job['images']['new'] += 1
        unit.update(status='queued', roster=roster, error='', redoError='',
                    redo={'original': original['description'], 'feedback': cleaner(roster)(feedback, 500)})
        return unit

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
            if 'redo' in unit:
                return ai_images.describe(self.paths, self.db, unit['resource'], config, key, unit['roster'], redo=unit['redo'])
            ai_images.describe(self.paths, self.db, unit['resource'], config, key, unit['roster'])
            return {}
        tasks = deepcopy(unit['tasks'])
        ai_images.hydrate(tasks, job['resources'], self.db, job.get('imageReviews'))
        def progress(stage, text):
            with self.lock:
                current = self.copy_progress[(job['id'], unit['id'])]
                if current['signal'] != 'output' or stage == 'output':
                    current['signal'] = stage
                current['last'] = time.monotonic()
                current['tail'] = (current['tail'] + text)[-240:]
        return ai_run.execute(self.db, tasks, config, key, progress=progress)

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
                    pause_for_review = kind == 'copy' and needs_image_review(job, units)
                    if pending and not pause_for_review:
                        _LOG.info('AI 批量文案 %s · %s %d 批', job_id[-8:], '识图' if kind == 'image' else '生成文案', len(pending))
                    if kind == 'copy' and job.get('initialBudget') and (job['images']['new'] or job.get('imageReviews')):
                        # Captions are now available. Recount once per phase,
                        # then reuse bases for all later progress predictions.
                        cfg = ai_cost.resolved_options(self.db, job['config'].get('cost_options'))
                        for unit in pending:
                            tasks = deepcopy(unit['tasks'])
                            ai_images.hydrate(tasks, job['resources'], self.db, job.get('imageReviews'))
                            unit['budgetBasis'] = ai_cost.estimate_basis(tasks, job['config'].get('model') or DEFAULT_MODEL, cfg)
                            self.db.save_ai_unit(job_id, unit)
                        ai_budget.update(self.db, job, units)
                        self.db.save_ai_job(job)
                    if pause_for_review:
                        break
                    running = {}
                    while pending or running:
                        with self.lock:
                            while pending and len(running) < limit and not event.is_set():
                                unit = pending.pop(0)
                                unit['status'] = 'running'
                                self.db.save_ai_unit(job_id, unit)
                                if kind == 'copy':
                                    self.copy_progress[job_id, unit['id']] = {
                                        'start': time.monotonic(), 'last': None, 'signal': 'waiting', 'tail': ''}
                                running[pool.submit(self._execute, job, unit, key)] = unit
                        if not running:
                            break
                        finished, _ = wait(running, timeout=.5, return_when=FIRST_COMPLETED)
                        for future in finished:
                            unit = running.pop(future)
                            try:
                                result = future.result()
                                unit.update(status='success', result=result)
                                if 'redo' in unit:
                                    job.setdefault('imageReviews', {})[unit['resource']['cacheId']] = {
                                        'description': result['description'], 'source': 'redone'}
                            except Exception as error:
                                # Expected provider errors are credential-sanitized upstream.
                                detail = str(error) if isinstance(error, ValueError) else '本地任务异常（'+type(error).__name__+'），已暂停；请查看程序日志。'
                                status_code = getattr(error, 'provider_status', None)
                                job['diagnostic'] = record(self.paths.root, 'ai.request.failed', 'ai', 'fetch',
                                    recovery='partial_results', operation=job.get('operationId'),
                                    previous=job.get('previousDiagnosticId'),
                                    evidence=merge_evidence(
                                        error_evidence(error),
                                        {'requestKind': unit['kind'], 'entryIndex': unit['id'] + 1,
                                         'providerHttpStatus': status_code}))
                                if isinstance(error, ValueError):
                                    _LOG.warning('AI 批量文案 %s · 诊断 · %s', job_id[-8:], format_summary(job['diagnostic']))
                                else:
                                    _LOG.exception('AI 批量文案 %s · 异常 · %s', job_id[-8:], format_summary(job['diagnostic']))
                                if 'redo' in unit:
                                    unit.update(status='success', redoError=detail)
                                else:
                                    unit.update(status='failed', error=detail)
                                    event.set()
                                    job['error'] = detail
                                    if status_code == 429 or '429' in detail:
                                        limit = max(1, limit//2)
                                        job['config']['concurrency'] = limit
                                        job['error'] += '\n已降低并发；不会自动重试，点击继续后才重试失败批次。'
                            with self.lock:
                                self.copy_progress.pop((job_id, unit['id']), None)
                                job['revision'] += 1
                                unit['revision'] = job['revision']
                                job['status'] = 'pausing' if event.is_set() else 'running'
                                ai_budget.update(self.db, job, units)
                                self.db.save_ai_job(job, units=[unit])
                        if event.is_set() and not running:
                            break
                    if event.is_set():
                        break
        except Exception as error:
            job['diagnostic'] = record(
                self.paths.root, 'ai.request.failed', 'ai', 'fetch',
                recovery='partial_results', operation=job.get('operationId'),
                previous=job.get('previousDiagnosticId'),
                evidence=merge_evidence(error_evidence(error),
                                        {'subReason': 'ai_unexpected_error', 'failureStage': 'ai_request'}),
            )
            job['error'] = '本地任务异常（' + type(error).__name__ + '），已暂停；请查看程序日志。'
            _LOG.exception('AI 批量文案 %s · 调度异常 · %s', job_id[-8:], format_summary(job['diagnostic']))
        finally:
            key = ''
            with self.lock:
                job['status'] = 'completed' if all(u['status'] in ('success', 'skipped') for u in units) else 'paused'
                ai_budget.update(self.db, job, units)
                self.db.save_ai_job(job)
                self.active.pop(job_id, None)
                counts = {status: sum(u['status'] == status for u in units)
                          for status in ('success', 'failed', 'skipped')}
                status = '待确认识图' if needs_image_review(job, units) else '已完成' if job['status'] == 'completed' else '已暂停，可继续'
                _LOG.info('AI 批量文案 %s · %s · 成功 %d，失败 %d，跳过 %d 批', job_id[-8:], status,
                          counts['success'], counts['failed'], counts['skipped'])

    def review_image(self, job_id, index, action, description, roster):
        with self.lock:
            job = self.db.get_ai_job(job_id)
            if not job or not 0 <= index < len(job.get('resources', [])):
                raise ValueError('本次任务没有这张图片')
            if job['status'] != 'paused' or not needs_image_review(job, self.db.ai_unit_summaries(job_id)):
                raise ValueError('请在确认识图结果前修改')
            cache_id = job['resources'][index]['cacheId']
            if not self.db.get_ai_image(cache_id):
                raise ValueError('这张图没有可审查的描述')
            reviews = job.setdefault('imageReviews', {})
            if action == 'restore':
                reviews.pop(cache_id, None)
            elif action == 'edit':
                if not isinstance(description, str) or len(description) > 180:
                    raise ValueError('描述最多 180 个字符')
                cleaned = cleaner(roster)(description, 180)
                if not cleaned:
                    raise ValueError('请输入识图描述')
                reviews[cache_id] = {'description': cleaned, 'source': 'edited'}
            else:
                raise ValueError('无效的识图审查操作')
            self.db.save_ai_job(job)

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
            reviews = job.get('imageReviews', {})
            rows = []
            for cache_id, index in resources.items():
                unit = units.get(cache_id)
                description = cached.get(cache_id, {}).get('description', '')
                status = unit['status'] if unit else 'cached'
                if status in ('success', 'cached') and not description:
                    status = 'unavailable'
                row = {'index': index, 'status': status}
                if description and (status in ('success', 'cached') or (unit and 'redo' in unit)):
                    review = reviews.get(cache_id, {})
                    row['description'] = review.get('description', description)
                    if review:
                        row['review'] = review['source']
                        row['originalDescription'] = description
                    if unit and unit.get('redoError'):
                        row['redoError'] = unit['redoError'].partition('\n')[0]
                if status in ('failed', 'uncertain'):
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
            reviewing = job['status'] == 'paused' and needs_image_review(job, units)
            image_phase = reviewing or any(u['kind'] == 'image' and u['status'] not in ('success', 'skipped') for u in units)
            now_mono = time.monotonic()
            batches = []
            for number, unit in enumerate(copy_units, 1):
                row = {'number': number, 'status': unit['status'], 'slots': unit['slots']}
                progress = self.copy_progress.get((job_id, unit['id']))
                if progress:
                    row.update(signal=progress['signal'], elapsedSeconds=int(now_mono-progress['start']),
                               idleSeconds=int(now_mono-progress['last']) if progress['last'] is not None else None,
                               preview=progress['tail'])
                batches.append(row)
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
                'needsImageReview': reviewing, 'phase': 'image' if image_phase else 'copy', 'copyBatches': batches,
                'warnings': job.get('warnings', []), 'failedImages': sum(u['kind'] == 'image' and u['status'] in ('failed', 'uncertain') for u in units),
                'copies': rows, 'uncertain': any(u['status'] == 'uncertain' for u in units),
                'initialBudget': job.get('initialBudget'), 'budget': job.get('budget'), 'eta': eta,
                'diagnostic': sanitize(job.get('diagnostic')), 'operationId': job.get('operationId')}

    def close(self):
        with self.lock:
            self.closed = True
            threads = list(self.active.values())
            for event, _ in threads:
                event.set()
        # Let in-flight provider calls finish and checkpoint. No new requests.
        for _, thread in threads:
            thread.join(timeout=100)
