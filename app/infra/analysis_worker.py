"""Durable descriptors, one heavy worker, bounded IPC and process cancellation."""
from __future__ import annotations

import json
import logging
import multiprocessing
from pathlib import Path
import queue
import threading
import time
import uuid
from types import SimpleNamespace

from .. import __version__
from . import analysis_store
from .report_versions import ANALYSIS_FORMAT
from .jobs import Job
from .log import get
from .input_lock import InputLock
from .analysis_job import WindowsJob
from .analysis_execution import SETTING_KEY, execution_scope, normalize_execution, memory_limit_bytes
from .diagnostics import DiagnosticError, allocation_failed, error_evidence, merge_evidence, record, sanitize
from ..napcat.locking import Lease
from ..napcat.runtime import atomic_json

_LOG = get('analysis')
_OPERATIONS = {'native': '聊天记录分析', 'reanalyze': '重新分析', 'recover': '重新分析并创建副本'}


def _worker(descriptor,events,cancel,gate):
    """Spawn entry point. Never initialize a server, NapCat or QQ runtime."""
    if not gate.wait(15):
        return
    try:
        from .process_temp import configure_temp_directory
        configure_temp_directory(descriptor['dataRoot'],'worker')
        from .performance import recording
        with execution_scope(descriptor.get('execution'), supervised=True), recording(
            Path(descriptor['dataRoot'])/'logs'/('analysis-'+descriptor['analysisId']+'.performance.jsonl')
        ) as recorder:
            outcome = _execute_worker(descriptor,events,cancel)
            recorder.write(dict(event='outcome', status=outcome))
    except BaseException as error:
        if not _send_error(events, error, 'bootstrap', extra={'subReason': 'worker_bootstrap_failed'}):
            raise SystemExit(2) from None


def _send_error(events, error, stage, item=None, extra=None):
    evidence = merge_evidence(extra, error_evidence(error), {'itemId': item})
    memory_failure = allocation_failed(error)
    try:
        events.put(dict(kind='error', stage=stage, memoryAllocation=memory_failure,
                        evidence=evidence), timeout=.2)
        return True
    except (queue.Full, OSError, MemoryError):
        return False


def _execute_worker(descriptor,events,cancel):
    failure_stage = 'bootstrap'
    current_item = None
    try:
        from .paths import init
        from .db import Database
        from .log import setup
        from ..api.analysis import (_corpus_session,_session,_compute_publish,
            _operational_snapshot,_policy,_copy_recovered_plan)
        from ..measure.progress import AnalysisEstimate, StepEstimate, partial_work
        from .analysis_execution import counting_workers
        paths = init(override=descriptor['dataRoot'])
        setup(paths.logs)
        database = Database(paths.db)
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
            paths=paths,db=database,analysis_input_lock=InputLock(paths.root/'jobs/inputs.lock'))))
        def notify(kind,**details):
            try:
                events.put(dict(kind=kind,**details),timeout=.2)
            except queue.Full:
                pass
        failure_stage = 'load'
        notify('progress',stage='load',diagnosticStage=failure_stage,message='正在读取已获取的聊天记录',progress=.01)
        def trim(reference):
            from ..corpus.store import corpus_path
            from ..measure.artifacts import trim_cache
            trim_cache(corpus_path(paths.root/'napcat',reference['corpusId']).parent/'derived')
        if descriptor.get('dataset'):
            trim(descriptor['dataset'])
        previous = None
        if descriptor['operation'] in ('native', 'recover'):
            session = _corpus_session(paths.root / 'napcat',descriptor['dataset'],descriptor['settings'])
        else:
            previous = analysis_store.read(paths.analyses,descriptor['previousId'])
            previous = _operational_snapshot(request,previous)
            session = _session(request,previous,descriptor.get('settingsChanges'))
        if cancel.is_set():
            raise InterruptedError()
        estimate = AnalysisEstimate(len(session.preprocessing.scoped),
            workers=counting_workers() if len(session.export.messages) >= 20000 else 1,
            reanalyzing=previous is not None)
        parallel = False

        def report(phase, message, fraction=0., *, measurement=None, **details):
            position, forecast = estimate.observe(phase, fraction, measurement)
            if measurement:
                details.update({key: measurement[key] for key in
                    ('completedUnits', 'totalUnits', 'stepLabel', 'unitLabel') if key in measurement})
            notify('progress', stage='measure' if phase == 'measure' else 'publish',
                   diagnosticStage=failure_stage, itemId=current_item,
                   message=message, progress=position, detail=dict(details, **forecast))

        def item_fraction(index, total):
            start = .9 if parallel else 0.
            return start + (1 - start) * index / max(total, 1)

        def progress(item,index,total):
            nonlocal current_item
            current_item = item
            if cancel.is_set():
                raise InterruptedError()
            from ..declare.registry import ITEMS_BY_ID
            if item:
                report('measure', '正在分析：'+ITEMS_BY_ID[item].name, item_fraction(index, total))

        def detail(item,index,total,message,measurement=None):
            report('measure', message, item_fraction(index + partial_work(measurement), total), measurement=measurement)

        def preparing(completed,total,steps,measurement):
            nonlocal parallel
            parallel = True
            report('measure', '正在并行统计' if steps else '正在整理统计结果',
                   .9 * completed / max(total, 1), measurement=measurement, activeSteps=steps)

        scan = StepEstimate()

        def publish(stage, **counts):
            nonlocal failure_stage, current_item
            current_item = None
            failure_stage = stage
            if stage == 'review':
                report('review', '正在准备文字审核材料')
                return
            if stage != 'evidence':
                message, fraction = {'privacy': ('正在处理头像和隐私设置', 0.),
                    'review_index': ('正在保存文字审核索引', .35),
                    'save': ('正在保存报告', .8)}[stage]
                report('save', message, fraction)
                return
            scanned, total = counts['scanned'], counts['total']
            if scanned >= total:
                report('review', '正在整理原文例句', .9)
                return
            measurement = scan.observe(scanned, total, '原文扫描', '条消息')
            if measurement:
                report('review', '正在扫描原文以备审核', .1 + .8 * scanned / total, measurement=measurement)
        progress.detail = detail
        progress.preparing = preparing
        progress.publish = publish
        failure_stage = 'measure'
        report('measure', '正在准备分词与统计任务')
        result = _compute_publish(request,session,descriptor['analysisId'],previous=previous,
            changes=descriptor.get('changes'),upload_id=descriptor.get('uploadId'),
            policy=_policy(descriptor['privacy']),progress=progress,should_stop=cancel.is_set)
        if descriptor['operation'] == 'recover':
            _copy_recovered_plan(request, descriptor['previousId'], result['analysisId'])
        notify('done',analysisId=result['analysisId'])
        return 'done'
    except InterruptedError:
        try: events.put(dict(kind='cancelled'),timeout=.2)
        except queue.Full: pass
        return 'cancelled'
    except BaseException as error:
        _send_error(events, error, failure_stage, current_item)
        logging.getLogger(__name__).exception('Isolated analysis worker failed')
        return 'error'


class AnalysisSupervisor:
    def __init__(self,paths,database,registry,input_lock=None, *, recover=True):
        self.paths,self.database,self.registry = paths,database,registry
        self.root = paths.root / 'jobs'
        self.root.mkdir(parents=True,exist_ok=True)
        self.input_lock = input_lock or InputLock(self.root/'inputs.lock')
        self.semaphore = threading.Semaphore(1)
        self.closing = threading.Event()
        self.threads = []
        self.quarantined = []
        self.owner_token = uuid.uuid4().hex
        self.owner_lease = Lease(self.root/'owners'/(self.owner_token+'.lock'))
        if not self.owner_lease.acquire():
            raise RuntimeError('Cannot acquire analysis supervisor ownership')
        if recover:
            self.recover()

    def recover(self):
        lease = Lease(self.root / 'worker.lock')
        acquired = lease.acquire()
        try:
            for request_path in self.root.glob('*.request.json'):
                ident = request_path.name.removesuffix('.request.json')
                state_path = self.root/(ident+'.state.json')
                if not state_path.exists() and not self.owner_alive(ident):
                    job = Job(ident)
                    try:
                        descriptor = json.loads(request_path.read_text(encoding='utf-8'))
                        job.operation_id = descriptor.get('operationId') or job.operation_id
                    except (OSError, ValueError, AttributeError):
                        _LOG.exception('Cannot read interrupted analysis descriptor')
                    atomic_json(state_path,job.snapshot())
            for path in self.root.glob('*.state.json'):
                try:
                    value = json.loads(path.read_text(encoding='utf-8'))
                    job = Job(value['analysisId'])
                    for field in ('stage','message','progress','done','error','seconds','cancelled','json_bytes'):
                        if field in value:
                            setattr(job,field,value[field])
                    job.cleanup_pending = bool(value.get('cleanupPending'))
                    self.restore_progress(job,value)
                    dead = not self.owner_alive(job.analysis_id)
                    if not job.done and dead:
                        if analysis_store.analysis_path(self.paths.analyses,job.analysis_id).exists():
                            job.stage,job.message,job.done,job.progress = 'done','分析已完成',True,1.0
                        else:
                            self.mark_interrupted(job)
                    job.persist = self.persist
                    self.registry.put(job)
                    if dead:
                        if job.done:
                            self.release_failed(job.analysis_id)
                        self.persist(job)
                except (OSError,ValueError,KeyError,TypeError):
                    logging.getLogger(__name__).exception('Cannot recover an analysis job')
        finally:
            if acquired:
                lease.release()

    def persist(self,job):
        try:
            atomic_json(self.root / (job.analysis_id+'.state.json'),job.snapshot())
        except OSError:
            if not job.done:
                raise
            _LOG.exception('Cannot save terminal analysis state')

    def mark_interrupted(self, job):
        descriptor, execution = {}, {}
        try:
            value = json.loads((self.root / (job.analysis_id+'.request.json')).read_text(encoding='utf-8'))
            if isinstance(value, dict):
                descriptor = value
                execution = normalize_execution(descriptor.get('execution'))
        except (OSError, ValueError):
            _LOG.warning('Cannot read execution facts for interrupted analysis %s', job.analysis_id[-8:], exc_info=True)
        job.diagnostic = record(self.paths.root, 'analysis.worker.exit_unconfirmed', 'analysis',
            job.progress_detail.get('diagnosticStage', job.stage), operation=job.operation_id,
            provider=descriptor.get('providerId'), recovery='archive_available' if descriptor.get('dataset') else 'retained',
            evidence=dict(execution, itemId=job.progress_detail.get('itemId')))
        job.stage, job.message, job.done = 'interrupted', '上次分析被中断，可重新分析', True

    @staticmethod
    def restore_progress(job,value):
        job.operation_id = value.get('operationId', job.operation_id)
        job.diagnostic = sanitize(value.get('diagnostic'))
        job.started_at = value.get('startedAt',job.started_at)
        job.revision = value.get('revision',0)
        job.progress_detail = {key:value[key] for key in
            ('activeSteps','completedUnits','totalUnits','remainingSeconds','remainingRange','estimateAt',
             'stepLabel','unitLabel','diagnosticStage','itemId') if key in value}

    def owner_alive(self,ident):
        try:
            value = json.loads((self.root/(ident+'.request.json')).read_text(encoding='utf-8'))
            token = value.get('ownerToken','')
            if len(token)!=32 or any(c not in '0123456789abcdef' for c in token):
                return False
            lease = Lease(self.root/'owners'/(token+'.lock'))
            if lease.acquire():
                lease.release()
                return False
            return True
        except FileNotFoundError:
            return False

    def refresh(self,ident):
        analysis_store.analysis_path(self.root,ident)
        job = self.registry.get(ident)
        if job and job.done:
            return job
        if job is None or not any(thread.name == 'supervisor-'+ident and thread.is_alive() for thread in self.threads):
            try:
                value = json.loads((self.root/(ident+'.state.json')).read_text(encoding='utf-8'))
                job = job or Job(ident)
                for field in ('stage','message','progress','done','error','seconds','cancelled','json_bytes'):
                    if field in value:
                        setattr(job,field,value[field])
                job.cleanup_pending = bool(value.get('cleanupPending'))
                self.restore_progress(job,value)
                self.registry.put(job)
                if not job.done and not self.owner_alive(ident):
                    if analysis_store.analysis_path(self.paths.analyses,ident).exists():
                        job.stage,job.message,job.done,job.progress = 'done','分析已完成',True,1.0
                    else:
                        self.mark_interrupted(job)
                        self.release_failed(ident)
                    self.persist(job)
            except FileNotFoundError:
                pass
        return job

    def active_jobs(self):
        active = []
        for path in self.root.glob('*.request.json'):
            try:
                ident = path.name.removesuffix('.request.json')
                # Completed jobs are immutable. Skip their descriptors and snapshots.
                job = self.registry.get(ident)
                if job and job.done:
                    continue
                job = self.refresh(ident)
                if job is None or job.done:
                    continue
                descriptor = json.loads(path.read_text(encoding='utf-8'))
                source = {'native':'history','reanalyze':'reanalyze','recover':'reanalyze'}[descriptor['operation']]
                provider = descriptor.get('providerId') or descriptor.get('historySource')
                if source == 'history' and not descriptor.get('historyTaskId'):
                    source = 'archive'
                active.append(dict(job.snapshot(), source=source, providerId=provider,
                                   task=descriptor.get('historyTaskId'),parent=descriptor.get('previousId')))
            except FileNotFoundError:
                continue
        return sorted(active,key=lambda row:row['analysisId'],reverse=True)

    def cancel(self,ident):
        analysis_store.analysis_path(self.root,ident)
        (self.root/(ident+'.cancel')).touch()

    def references_parent(self,ident):
        for path in self.root.glob('*.request.json'):
            value = json.loads(path.read_text(encoding='utf-8'))
            if (ident in (value.get('analysisId'),value.get('previousId'))
                and self.cleanup_pending(value['analysisId'])):
                return True
            if value.get('previousId') == ident:
                job = self.refresh(value['analysisId'])
                if job and not job.done:
                    return True
        return False

    def forget(self,ident):
        if self.cleanup_pending(ident):
            raise ValueError('分析计算进程仍在退出，请关闭程序后重试')
        for suffix in ('.request.json','.state.json','.cancel'):
            (self.root/(ident+suffix)).unlink(missing_ok=True)

    def release_failed(self,ident):
        with self.input_lock:
            if self.cleanup_pending(ident):
                return
            self._release_failed(ident)

    def cleanup_pending(self,ident):
        path = self.root/(ident+'.request.json')
        try:
            value = json.loads(path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return False
        state_path = self.root/(ident+'.state.json')
        state = json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else {}
        if not (value.get('cleanupPending') or state.get('cleanupPending')):
            return False
        if self.owner_alive(ident):
            return True
        value.pop('cleanupPending',None)
        atomic_json(path,value)
        state.pop('cleanupPending',None)
        if state:
            atomic_json(state_path,state)
        if job := self.registry.get(ident):
            job.cleanup_pending = False
        return False

    def _release_failed(self,ident):
        if analysis_store.analysis_path(self.paths.analyses,ident).exists():
            return
        self.database.delete_analysis_summary(ident)
        try:
            descriptor = json.loads((self.root/(ident+'.request.json')).read_text(encoding='utf-8'))
        except FileNotFoundError:
            return
        reference = descriptor.get('dataset')
        if reference:
            from ..corpus.store import Corpus,corpus_path
            with Corpus(corpus_path(self.paths.corpora_root,reference['corpusId'])) as corpus:
                corpus.unpin(ident)
        self.database.release_analysis_input(ident)
        self.database.delete_analysis_config(ident)
        upload_id = descriptor.get('uploadId') or ident
        if not self.database.analysis_input_references(upload_id):
            from . import asset_store
            asset_store.delete_input(self.paths.assets,upload_id)

    def submit(self,descriptor):
        with self.input_lock:
            return self._submit(descriptor)

    def _submit(self,descriptor):
        if self.closing.is_set():
            raise ValueError('程序正在退出，请重新打开后分析')
        active = {job.analysis_id for job in self.registry.all() if not job.done}
        # All app instances share this directory and the input lock. A registry
        # loaded before another instance queues work is not the global queue.
        for path in self.root.glob('*.request.json'):
            ident = path.name.removesuffix('.request.json')
            job = self.refresh(ident)
            if job and not job.done:
                active.add(ident)
            else:
                active.discard(ident)
        if len(active)>=8:
            raise ValueError('分析队列已满，请先完成或取消已有任务')
        job = Job(descriptor['analysisId'])
        descriptor = dict(descriptor,operationId=job.operation_id,dataRoot=str(self.paths.root),ownerToken=self.owner_token,
            appVersion=__version__,analysisFormat=ANALYSIS_FORMAT,
            execution=normalize_execution(self.database.get_setting(SETTING_KEY)))
        ident = descriptor['analysisId']
        # Validate the filename and persist the full request before starting.
        analysis_store.analysis_path(self.root,ident)
        if (self.root/(ident+'.request.json')).exists() or analysis_store.analysis_path(self.paths.analyses,ident).exists():
            raise ValueError('分析任务标识已存在')
        request_path = self.root / (ident+'.request.json')
        reference = descriptor.get('dataset')
        label = _OPERATIONS[descriptor['operation']]
        thread = threading.Thread(target=self.run,args=(descriptor,job),daemon=True,name='supervisor-'+ident)
        try:
            if reference:
                from ..corpus.store import Corpus,corpus_path
                from ..providers import provider_id_of_corpus
                with Corpus(corpus_path(self.paths.corpora_root,reference['corpusId'])) as corpus:
                    descriptor['providerId'] = provider_id_of_corpus(corpus)
                    atomic_json(request_path,descriptor)
                    corpus.pin(ident,corpus.dataset(reference['datasetId']))
            else:
                atomic_json(request_path,descriptor)
            self.database.reserve_analysis_input(ident,descriptor.get('uploadId') or ident)
            self.registry.put(job)
            job.persist = self.persist
            self.persist(job)
            _LOG.info('%s %s · 已排队', label, ident[-8:])
            self.threads = [old for old in self.threads if old.is_alive()]
            self.threads.append(thread)
            thread.start()
        except Exception:
            self.registry.discard(ident)
            try:
                if request_path.is_file():
                    self._release_failed(ident)
                    (self.root / (ident+'.state.json')).unlink(missing_ok=True)
                    request_path.unlink()
            except Exception:
                _LOG.exception('Cannot roll back analysis submission')
                job.stage, job.done = 'error', True
                job.message = '未能完成分析入队，退出后将重新清理'
                descriptor.pop('ownerToken', None)
                try:
                    atomic_json(request_path, descriptor)
                    self.persist(job)
                except OSError:
                    _LOG.exception('Cannot save interrupted submission state')
            raise
        return job

    def run(self,descriptor,job):
        process,owner,events,cancel = None,None,None,None
        lease = Lease(self.root / 'worker.lock')
        acquired = False
        label = _OPERATIONS[descriptor['operation']]
        last_logged = time.monotonic()
        last_stage = None
        evidence_stage = 'start'
        evidence_item = None
        terminal = None
        fallback_from = None
        provider = descriptor.get('providerId') or descriptor.get('historySource')
        if not provider and descriptor.get('historyTaskId'):
            provider = 'napcat'

        def failure(code, stage, error=None, *, recovery=None):
            execution = normalize_execution(descriptor.get('execution'))
            evidence = dict(execution, **error_evidence(error), itemId=evidence_item)
            if terminal and terminal.get('kind') == 'error':
                evidence.update(terminal.get('evidence', {}))
            if process is not None:
                evidence['exitCode'] = process.exitcode
            if owner is not None:
                try:
                    usage = owner.usage() or {}
                    evidence.update(peakJobCommitBytes=usage.get('peakCommitBytes'),
                                    jobMemoryLimitBytes=usage.get('memoryLimitBytes'),
                                    totalProcesses=usage.get('totalProcesses'))
                    peak = getattr(owner, 'peak_process_commit_bytes', None)
                    if peak is not None:
                        evidence['peakProcessCommitBytes'] = peak()
                    evidence['memoryLimitHit'] = limit_hit()
                except OSError:
                    pass
            if fallback_from:
                evidence.update(initialMaxWorkers=fallback_from, fallbackAttempted='serial')
            job.diagnostic = record(self.paths.root, code, 'analysis', stage, provider=provider,
                recovery=recovery or ('archive_available' if descriptor.get('dataset') else 'retained'),
                evidence=evidence, operation=job.operation_id)
            job.stage = 'error'
            job.error = job.message = job.diagnostic['message']
            _LOG.warning('%s %s · 诊断 %s · %s/%s · %s', label, job.analysis_id[-8:],
                         job.diagnostic['id'], job.diagnostic['code'], job.diagnostic['stage'],
                         json.dumps(job.diagnostic['evidence'], ensure_ascii=False, sort_keys=True))

        def limit_hit():
            """Kernel notice that the Job's memory limit refused an allocation."""
            probe = getattr(owner, 'memory_limit_hit', None)
            try:
                return probe() if probe is not None else 'none'
            except OSError:
                return 'none'

        def cancelled():
            return job.cancel_flag.is_set() or self.closing.is_set() or (self.root/(job.analysis_id+'.cancel')).exists()
        try:
            while not self.semaphore.acquire(timeout=.1):
                if cancelled():
                    raise InterruptedError()
            acquired = True
            while not lease.acquire():
                job.cancel_flag.wait(.1)
                if cancelled():
                    raise InterruptedError()
            if cancelled():
                raise InterruptedError()
            context = multiprocessing.get_context('spawn')
            retried = False
            while True:
                terminal = None
                events,cancel,gate = context.Queue(maxsize=32),context.Event(),context.Event()
                process = context.Process(target=_worker,args=(descriptor,events,cancel,gate),name='groupreport-analysis')
                process.start()
                evidence_stage = 'limit'
                owner = WindowsJob(process, memory_bytes=memory_limit_bytes(descriptor.get('execution')))
                gate.set()
                evidence_stage = 'bootstrap'
                job.stage,job.message = 'load','正在打开已保存的数据集'
                job.started_at = time.time()
                job.push('progress',job.snapshot())
                _LOG.info('%s %s · 开始', label, job.analysis_id[-8:])
                cancel_at = None
                while process.is_alive() or not events.empty():
                    if cancelled():
                        cancel.set()
                        cancel_at = cancel_at or time.monotonic()
                        if time.monotonic()-cancel_at>3:
                            owner.terminate()
                            if owner.handle is None and process.is_alive():
                                process.terminate()
                    try:
                        value = events.get(timeout=.1)
                    except queue.Empty:
                        continue
                    if value['kind'] == 'progress':
                        evidence_stage = value.get('diagnosticStage', value['stage'])
                        evidence_item = value.get('itemId')
                        job.stage,job.message,job.progress = value['stage'],value['message'],value['progress']
                        job.progress_detail = dict(value.get('detail', {}), diagnosticStage=evidence_stage, itemId=evidence_item)
                        job.push('progress',job.snapshot())
                        now = time.monotonic()
                        if now - last_logged >= (3 if job.stage != last_stage else 15):
                            _LOG.info('%s %s · %d%% · %s', label, job.analysis_id[-8:],
                                      round(job.progress * 100), job.message)
                            last_logged, last_stage = now, job.stage
                    else:
                        terminal = value
                process.join(timeout=1)
                target = analysis_store.analysis_path(self.paths.analyses,job.analysis_id)
                if target.is_file():
                    job.stage,job.message,job.progress = 'done','分析已完成',1.0
                    job.json_path,job.json_bytes = str(target),target.stat().st_size
                    job.result = dict(analysisId=job.analysis_id)
                elif cancelled() or (terminal and terminal['kind'] == 'cancelled'):
                    raise InterruptedError()
                else:
                    reported = bool(terminal and terminal['kind'] == 'error' and terminal.get('memoryAllocation'))
                    exit_code = (process.exitcode or 0) & 0xffffffff
                    # Windows may supply an explicit allocation-failure NTSTATUS, or the Job
                    # may report that its memory limit refused an allocation.
                    memory_failed = (reported or limit_hit() != 'none'
                                     or (not (terminal and terminal['kind'] == 'error')
                                         and exit_code in (0xc0000017, 0xc000012d, 0xc0000044)))
                    workers = normalize_execution(descriptor.get('execution'))['maxWorkers']
                    if memory_failed and not retried and workers > 1 and not cancelled():
                        # One bounded fallback: same memory budget, one process. The first tree
                        # must be confirmed gone before anything is started again.
                        stop_computation(process,owner)
                        for resource in (process,owner,events):
                            try:
                                resource.close()
                            except (OSError,ValueError):
                                logging.getLogger(__name__).exception('Cannot close stopped analysis handle')
                        process = owner = events = cancel = None
                        retried, fallback_from = True, workers
                        descriptor = dict(descriptor,execution=dict(normalize_execution(descriptor.get('execution')),maxWorkers=1))
                        job.stage,job.message,job.progress = 'load','工作内存不足，已自动降为单进程重试',0.
                        job.push('progress',job.snapshot())
                        _LOG.warning('%s %s · 内存分配失败，降为单进程重试（原 %d 个进程）', label, job.analysis_id[-8:], workers)
                        continue
                    if terminal and terminal['kind'] == 'error':
                        code = 'memory_allocation' if reported or limit_hit() != 'none' else 'failed'
                        failure('analysis.worker.' + code, terminal.get('stage', evidence_stage))
                    else:
                        code = 'memory_allocation' if memory_failed else 'exit_unconfirmed'
                        failure('analysis.worker.' + code, evidence_stage)
                break
        except InterruptedError:
            job.stage,job.message,job.cancelled = 'cancelled','已取消，已完成的源产物可复用',True
        except BaseException as error:
            logging.getLogger(__name__).exception('Analysis supervisor failed')
            code = 'start_failed' if evidence_stage in ('start', 'limit') else 'failed'
            failure('analysis.worker.' + code, evidence_stage, error)
        finally:
            tree_stopped = False
            try:
                if cancel is not None:
                    cancel.set()
                stop_computation(process,owner)
                tree_stopped = True
            except BaseException as cleanup_error:
                logging.getLogger(__name__).exception('Cannot confirm analysis process-tree exit')
                self.closing.set()
                self.quarantined.append((process,owner,events,lease))
                job.cleanup_pending = True
                try:
                    with self.input_lock:
                        request_path = self.root/(job.analysis_id+'.request.json')
                        current = json.loads(request_path.read_text(encoding='utf-8'))
                        atomic_json(request_path,dict(current,cleanupPending=True))
                except (OSError, ValueError):
                    logging.getLogger(__name__).exception('Cannot persist retained analysis resources')
                failure('analysis.worker.cleanup_pending', 'cleanup', cleanup_error, recovery='cleanup_pending')
            if tree_stopped:
                for resource in (process,owner,events):
                    if resource is not None:
                        try:
                            resource.close()
                        except (OSError,ValueError):
                            logging.getLogger(__name__).exception('Cannot close stopped analysis handle')
                lease.release()
                if acquired:
                    self.semaphore.release()
            job.finished_at = time.time()
            job.seconds = job.finished_at-job.started_at
            if tree_stopped:
                try:
                    self.release_failed(job.analysis_id)
                except Exception:
                    logging.getLogger(__name__).exception('Cannot release failed analysis resources')
            job.done = True
            job.push(job.stage,job.snapshot())
            _LOG.info('%s %s · %s · %.1f 秒', label, job.analysis_id[-8:], job.message, job.seconds)

    def close(self):
        self.closing.set()
        deadline = time.monotonic()+6
        for thread in self.threads:
            thread.join(timeout=max(0,deadline-time.monotonic()))
        if not self.quarantined and not any(thread.is_alive() for thread in self.threads):
            self.owner_lease.release()


def stop_computation(process,owner):
    """Confirm all owned computation exited before releasing any input lease."""
    if owner is not None:
        owner.terminate()
        if not owner.wait_empty(3):
            raise RuntimeError('Analysis descendants did not exit')
    if process is not None and process.pid is not None:
        if process.is_alive():
            process.terminate()
        process.join(timeout=2)
        if process.is_alive():
            process.kill()
            process.join(timeout=2)
        if process.is_alive():
            raise RuntimeError('Analysis root did not exit')
