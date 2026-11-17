"""Bounded operational timings. Never record arguments, identities or user text."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from functools import wraps
import ctypes
import json
import os
from pathlib import Path
import time

CURRENT = ContextVar('analysis_performance', default=None)


def process_memory(handle=-1):
    """Read current commit for an owned process handle; never open another PID."""
    if os.name != 'nt':
        return {}
    class Counters(ctypes.Structure):
        _fields_ = [('cb', ctypes.c_ulong), ('faults', ctypes.c_ulong)] + [
            (name, ctypes.c_size_t) for name in ('peakWorkingSet', 'workingSet',
                'peakPaged', 'paged', 'peakNonpaged', 'nonpaged', 'commit', 'peakCommit', 'private')]
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    if not ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(handle), ctypes.byref(counters), counters.cb):
        return {}
    return {key+'Bytes': getattr(counters, key) for key in
              ('workingSet', 'peakWorkingSet', 'commit', 'peakCommit', 'private')}


def memory():
    result = process_memory()
    if not result:
        return result
    from .analysis_execution import supervised
    if supervised():
        from .analysis_job import current_job_usage
        if usage := current_job_usage():
            result.update(treePeakCommitBytes=usage['peakCommitBytes'],
                treeCpuSeconds=usage['cpuSeconds'], rootCpuSeconds=time.process_time(),
                treeActiveProcesses=usage['activeProcesses'],
                treeTotalProcesses=usage['totalProcesses'],
                treeMemoryLimitBytes=usage['memoryLimitBytes'])
    return result


class Recorder:
    def __init__(self, path, *, limit=30000):
        self.path, self.limit, self.count = Path(path), limit, 0
        self.started, self.stack = time.perf_counter(), []
        self.disabled = False
        self.next_sample = 0.

    def write(self, event):
        if self.disabled:
            return
        if self.count >= self.limit:
            event = dict(event='truncated')
            self.disabled = True
        self.count += 1
        event.update(elapsed=time.perf_counter()-self.started, pid=os.getpid())
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open('a', encoding='utf-8') as output:
                output.write(json.dumps(event, ensure_ascii=True, separators=(',', ':'))+'\n')
        except OSError:
            # Diagnostics must never turn a successful analysis into a failure.
            self.disabled = True


@contextmanager
def recording(path):
    recorder = Recorder(path)
    token = CURRENT.set(recorder)
    recorder.write(dict(event='start', utc=datetime.now(timezone.utc).isoformat()))
    try:
        with span('pipeline', 'worker'):
            yield recorder
    finally:
        recorder.write(dict(event='stop', memory=memory()))
        CURRENT.reset(token)


def sample_resources():
    """At most one operational sample per two seconds during long count loops."""
    recorder = CURRENT.get()
    if recorder is not None and time.perf_counter() >= recorder.next_sample:
        recorder.next_sample = time.perf_counter() + 2.
        recorder.write(dict(event='resources', memory=memory()))


@contextmanager
def span(kind, name):
    recorder = CURRENT.get()
    if recorder is None:
        yield {}
        return
    state = dict(id=recorder.count, kind=kind, name=name, children=0., childCpu=0.)
    parent = recorder.stack[-1] if recorder.stack else None
    attributes = {}
    recorder.write(dict(event='begin', id=state['id'], parent=parent['id'] if parent else None,
                        kind=kind, name=name))
    recorder.stack.append(state)
    started, cpu, status = time.perf_counter(), time.process_time(), 'ok'
    try:
        yield attributes
    except BaseException as error:
        status = 'cancelled' if isinstance(error, InterruptedError) else 'error'
        raise
    finally:
        seconds, cpu_seconds = time.perf_counter()-started, time.process_time()-cpu
        recorder.stack.pop()
        if parent:
            parent['children'] += seconds
            parent['childCpu'] += cpu_seconds
        recorder.write(dict(event='end', id=state['id'], kind=kind, name=name, status=status,
            seconds=seconds, selfSeconds=max(0., seconds-state['children']), cpuSeconds=cpu_seconds,
            selfCpuSeconds=max(0., cpu_seconds-state['childCpu']), attributes=attributes, memory=memory()))


def timed(kind, name):
    def decorate(function):
        @wraps(function)
        def run(*args, **kwargs):
            with span(kind, name):
                return function(*args, **kwargs)
        return run
    return decorate
