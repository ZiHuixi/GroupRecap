"""Durable descriptors, one heavy worker, bounded IPC and process cancellation."""
from __future__ import annotations

import ctypes
import json
import logging
import multiprocessing
import os
from pathlib import Path
import queue
import threading
import time
import uuid
from types import SimpleNamespace

from . import analysis_store
from .jobs import Job
from .input_lock import InputLock
from ..napcat.locking import Lease
from ..napcat.runtime import atomic_json


def _worker(descriptor,events,cancel,gate):
    """Spawn entry point. Never initialize a server, NapCat or QQ runtime."""
    if not gate.wait(15):
        return
    from .performance import recording
    with recording(Path(descriptor['dataRoot'])/'logs'/('analysis-'+descriptor['analysisId']+'.performance.jsonl')) as recorder:
        outcome = _execute_worker(descriptor,events,cancel)
        recorder.write(dict(event='outcome', status=outcome))


def _execute_worker(descriptor,events,cancel):
    try:
        from .paths import init
        from .db import Database
        from .log import setup
        from ..api.analysis import (_corpus_session,_session,_compute_publish,
            _operational_snapshot,_policy)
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
        notify('progress',stage='load',message='正在打开已保存的数据集',progress=.01)
        def trim(reference):
            from ..corpus.store import corpus_path
            from ..measure.artifacts import trim_cache
            trim_cache(corpus_path(paths.root/'napcat',reference['corpusId']).parent/'derived')
        if descriptor.get('dataset'):
            trim(descriptor['dataset'])
        previous = None
        if descriptor['operation'] == 'native':
            session = _corpus_session(paths.root / 'napcat',descriptor['dataset'],descriptor['settings'])
        elif descriptor['operation'] == 'import':
            from ..corpus.import_qce import import_qce
            export = import_qce(paths.root/'napcat',paths.uploads/(descriptor['analysisId']+'.json'),
                descriptor['inputFingerprint'],should_stop=cancel.is_set)
            descriptor['dataset'] = export.meta.raw['dataset']
            # Persist the location before pinning. If either step is interrupted,
            # recovery can release this owner; GC holds the worker lease.
            atomic_json(paths.root/'jobs'/(descriptor['analysisId']+'.request.json'),descriptor)
            from ..corpus.store import Corpus
            with Corpus(export.messages.path) as corpus:
                corpus.pin(descriptor['analysisId'],export.messages.dataset)
            trim(descriptor['dataset'])
            (paths.uploads/(descriptor['analysisId']+'.json')).unlink(missing_ok=True)
            session = _corpus_session(paths.root/'napcat',descriptor['dataset'],descriptor['settings'])
        else:
            previous = analysis_store.read(paths.analyses,descriptor['previousId'])
            previous = _operational_snapshot(request,previous)
            session = _session(request,previous,descriptor.get('settingsChanges'))
        if cancel.is_set():
            raise InterruptedError()
        def progress(item,index,total):
            if cancel.is_set():
                raise InterruptedError()
            from ..declare.registry import ITEMS_BY_ID
            notify('progress',stage='measure' if item else 'publish',
                message='正在分析：'+ITEMS_BY_ID[item].name if item else '正在保存分析',
                progress=.05+.9*index/max(total,1))
        def detail(item,index,total,message):
            notify('progress',stage='measure',message=message,
                progress=.05+.9*index/max(total,1))
        progress.detail = detail
        result = _compute_publish(request,session,descriptor['analysisId'],previous=previous,
            changes=descriptor.get('changes'),upload_id=descriptor.get('uploadId'),
            policy=_policy(descriptor['privacy']),progress=progress,should_stop=cancel.is_set,
            avatar_source=descriptor.get('avatarSource','api' if previous is None else 'none'))
        if descriptor['operation']=='import':
            (paths.uploads/(descriptor['analysisId']+'-avatars.zip')).unlink(missing_ok=True)
        notify('done',analysisId=result['analysisId'])
        return 'done'
    except InterruptedError:
        try: events.put(dict(kind='cancelled'),timeout=.2)
        except queue.Full: pass
        return 'cancelled'
    except BaseException:
        logging.getLogger(__name__).exception('Isolated analysis worker failed')
        try: events.put(dict(kind='error',message='分析未完成，请检查本地日志、磁盘空间和参数后重试'),timeout=.2)
        except queue.Full: pass
        return 'error'


class WindowsJob:
    """Own only this computation process; QQ/NapCat never join this Job Object."""
    def __init__(self,process,memory_bytes=3*1024**3):
        self.handle = None
        if os.name != 'nt':
            return
        from ctypes import wintypes
        class Basic(ctypes.Structure):
            _fields_ = [('processTime',ctypes.c_int64),('jobTime',ctypes.c_int64),('flags',wintypes.DWORD),
                ('minWorking',ctypes.c_size_t),('maxWorking',ctypes.c_size_t),('active',wintypes.DWORD),
                ('affinity',ctypes.c_size_t),('priority',wintypes.DWORD),('scheduling',wintypes.DWORD)]
        class IO(ctypes.Structure):
            _fields_ = [(name,ctypes.c_uint64) for name in ('readOps','writeOps','otherOps','readBytes','writeBytes','otherBytes')]
        class Extended(ctypes.Structure):
            _fields_ = [('basic',Basic),('io',IO),('processMemory',ctypes.c_size_t),('jobMemory',ctypes.c_size_t),
                ('peakProcess',ctypes.c_size_t),('peakJob',ctypes.c_size_t)]
        kernel = ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p,wintypes.LPCWSTR]
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD]
        kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE,wintypes.HANDLE]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel = kernel
        handle = kernel.CreateJobObjectW(None,None)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self.handle = handle
        limits = Extended()
        limits.basic.flags = 0x2000 | 0x100  # KILL_ON_JOB_CLOSE | PROCESS_MEMORY
        limits.processMemory = memory_bytes
        if not kernel.SetInformationJobObject(handle,9,ctypes.byref(limits),ctypes.sizeof(limits)):
            self.close()
            raise ctypes.WinError(ctypes.get_last_error())
        if not kernel.AssignProcessToJobObject(handle,wintypes.HANDLE(process.sentinel)):
            self.close()
            raise ctypes.WinError(ctypes.get_last_error())

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


class AnalysisSupervisor:
    def __init__(self,paths,database,registry,input_lock=None):
        self.paths,self.database,self.registry = paths,database,registry
        self.root = paths.root / 'jobs'
        self.root.mkdir(parents=True,exist_ok=True)
        self.input_lock = input_lock or InputLock(self.root/'inputs.lock')
        self.semaphore = threading.Semaphore(1)
        self.closing = threading.Event()
        self.threads = []
        self.owner_token = uuid.uuid4().hex
        self.owner_lease = Lease(self.root/'owners'/(self.owner_token+'.lock'))
        if not self.owner_lease.acquire():
            raise RuntimeError('Cannot acquire analysis supervisor ownership')
        lease = Lease(self.root / 'worker.lock')
        recover = lease.acquire()
        try:
            for request_path in self.root.glob('*.request.json'):
                ident = request_path.name.removesuffix('.request.json')
                state_path = self.root/(ident+'.state.json')
                if not state_path.exists() and not self.owner_alive(ident):
                    atomic_json(state_path,Job(ident).snapshot())
            for path in self.root.glob('*.state.json'):
                try:
                    value = json.loads(path.read_text(encoding='utf-8'))
                    job = Job(value['analysisId'])
                    for field in ('stage','message','progress','done','error','seconds','cancelled','json_bytes'):
                        if field in value:
                            setattr(job,field,value[field])
                    dead = not self.owner_alive(job.analysis_id)
                    if not job.done and dead:
                        if analysis_store.analysis_path(paths.analyses,job.analysis_id).exists():
                            job.stage,job.message,job.done,job.progress = 'done','分析已完成',True,1.0
                        else:
                            job.stage,job.message,job.done = 'interrupted','上次分析被中断；数据集和已完成源保留，可重新分析',True
                    job.persist = self.persist
                    self.registry.put(job)
                    if dead:
                        if job.done:
                            self.release_failed(job.analysis_id)
                        self.persist(job)
                except (OSError,ValueError,KeyError,TypeError):
                    logging.getLogger(__name__).exception('Cannot recover an analysis job')
        finally:
            if recover:
                lease.release()

    def persist(self,job):
        atomic_json(self.root / (job.analysis_id+'.state.json'),job.snapshot())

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
        if job is None or not any(thread.name == 'supervisor-'+ident and thread.is_alive() for thread in self.threads):
            try:
                value = json.loads((self.root/(ident+'.state.json')).read_text(encoding='utf-8'))
                job = job or Job(ident)
                for field in ('stage','message','progress','done','error','seconds','cancelled','json_bytes'):
                    if field in value:
                        setattr(job,field,value[field])
                self.registry.put(job)
                if not job.done and not self.owner_alive(ident):
                    if analysis_store.analysis_path(self.paths.analyses,ident).exists():
                        job.stage,job.message,job.done,job.progress = 'done','分析已完成',True,1.0
                    else:
                        job.stage,job.message,job.done = 'interrupted','上次分析被中断，可重新分析',True
                        self.release_failed(ident)
                    self.persist(job)
            except FileNotFoundError:
                pass
        return job

    def cancel(self,ident):
        analysis_store.analysis_path(self.root,ident)
        (self.root/(ident+'.cancel')).touch()

    def references_parent(self,ident):
        for path in self.root.glob('*.request.json'):
            value = json.loads(path.read_text(encoding='utf-8'))
            if value.get('previousId') == ident:
                job = self.refresh(value['analysisId'])
                if job and not job.done:
                    return True
        return False

    def forget(self,ident):
        for suffix in ('.request.json','.state.json','.cancel'):
            (self.root/(ident+suffix)).unlink(missing_ok=True)

    def release_failed(self,ident):
        with self.input_lock:
            self._release_failed(ident)

    def _release_failed(self,ident):
        if analysis_store.analysis_path(self.paths.analyses,ident).exists():
            return
        try:
            descriptor = json.loads((self.root/(ident+'.request.json')).read_text(encoding='utf-8'))
        except FileNotFoundError:
            return
        reference = descriptor.get('dataset')
        if reference:
            from ..corpus.store import Corpus,corpus_path
            with Corpus(corpus_path(self.paths.root/'napcat',reference['corpusId'])) as corpus:
                corpus.unpin(ident)
        self.database.release_analysis_input(ident)
        self.database.delete_analysis_config(ident)
        upload_id = descriptor.get('uploadId') or ident
        if not self.database.analysis_input_references(upload_id):
            from . import asset_store
            asset_store.delete_input(self.paths.assets,upload_id)
            (self.paths.uploads/(upload_id+'.json')).unlink(missing_ok=True)
            (self.paths.uploads/(upload_id+'-avatars.zip')).unlink(missing_ok=True)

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
        descriptor = dict(descriptor,dataRoot=str(self.paths.root),ownerToken=self.owner_token)
        ident = descriptor['analysisId']
        # Validate the filename and persist the full request before starting.
        analysis_store.analysis_path(self.root,ident)
        if (self.root/(ident+'.request.json')).exists() or analysis_store.analysis_path(self.paths.analyses,ident).exists():
            raise ValueError('分析任务标识已存在')
        atomic_json(self.root / (ident+'.request.json'),descriptor)
        reference = descriptor.get('dataset')
        if reference:
            from ..corpus.store import Corpus,corpus_path
            with Corpus(corpus_path(self.paths.root/'napcat',reference['corpusId'])) as corpus:
                corpus.pin(ident,corpus.dataset(reference['datasetId']))
        self.database.reserve_analysis_input(ident,descriptor.get('uploadId') or ident)
        job = self.registry.create(ident)
        job.persist = self.persist
        self.persist(job)
        thread = threading.Thread(target=self.run,args=(descriptor,job),daemon=True,name='supervisor-'+ident)
        self.threads = [old for old in self.threads if old.is_alive()]
        self.threads.append(thread)
        thread.start()
        return job

    def run(self,descriptor,job):
        process,owner,events = None,None,None
        lease = Lease(self.root / 'worker.lock')
        acquired = False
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
            events,cancel,gate = context.Queue(maxsize=32),context.Event(),context.Event()
            process = context.Process(target=_worker,args=(descriptor,events,cancel,gate),name='groupreport-analysis')
            process.start()
            owner = WindowsJob(process)
            gate.set()
            job.stage,job.message = 'load','正在打开已保存的数据集'
            job.started_at = time.time()
            job.push('progress',job.snapshot())
            cancel_at = None
            terminal = None
            while process.is_alive() or not events.empty():
                if cancelled():
                    cancel.set()
                    cancel_at = cancel_at or time.monotonic()
                    if process.is_alive() and time.monotonic()-cancel_at>3:
                        process.terminate()
                try:
                    value = events.get(timeout=.1)
                except queue.Empty:
                    continue
                if value['kind'] == 'progress':
                    job.stage,job.message,job.progress = value['stage'],value['message'],value['progress']
                    job.push('progress',job.snapshot())
                else:
                    terminal = value['kind']
            process.join(timeout=1)
            target = analysis_store.analysis_path(self.paths.analyses,job.analysis_id)
            if target.is_file():
                job.stage,job.message,job.progress = 'done','分析已完成',1.0
                job.json_path,job.json_bytes = str(target),target.stat().st_size
                job.result = dict(analysisId=job.analysis_id)
            elif cancelled() or terminal == 'cancelled':
                raise InterruptedError()
            else:
                raise RuntimeError('Computation did not publish a complete analysis')
        except InterruptedError:
            job.stage,job.message,job.cancelled = 'cancelled','已取消，已完成的源产物可复用',True
        except BaseException:
            logging.getLogger(__name__).exception('Analysis supervisor failed')
            job.stage = 'error'
            job.error = job.message = '分析未完成或超出工作内存预算，请检查本地日志后重试'
        finally:
            if process is not None:
                if process.is_alive():
                    process.terminate()
                process.join(timeout=2)
            if owner:
                owner.close()
            if events is not None:
                events.close()
            lease.release()
            if acquired:
                self.semaphore.release()
            job.finished_at = time.time()
            job.seconds = job.finished_at-job.started_at
            try:
                self.release_failed(job.analysis_id)
            except Exception:
                logging.getLogger(__name__).exception('Cannot release failed analysis resources')
            job.done = True
            job.push(job.stage,job.snapshot())

    def close(self):
        self.closing.set()
        deadline = time.monotonic()+6
        for thread in self.threads:
            thread.join(timeout=max(0,deadline-time.monotonic()))
        if not any(thread.is_alive() for thread in self.threads):
            self.owner_lease.release()
