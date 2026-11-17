"""Local computation policy, independent of report facts and cache identity."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import os

from .analysis_job import ANALYSIS_MEMORY_BYTES


MEMORY_BYTES = ANALYSIS_MEMORY_BYTES
SETTING_KEY = 'analysis_execution'
WORKER_CHOICES = (1, 2, 4, 8)
DEFAULT_WORKERS = 2


def normalize_execution(value=None):
    value = {} if value is None else value
    if not isinstance(value, dict) or set(value) - {'maxWorkers'}:
        raise ValueError('分析执行设置只接受 maxWorkers')
    workers = value.get('maxWorkers', DEFAULT_WORKERS)
    if type(workers) is not int or workers not in WORKER_CHOICES:
        raise ValueError('分析计算进程数必须为 1、2、4 或 8')
    return {'maxWorkers': workers}


@dataclass(frozen=True, slots=True)
class ExecutionPolicy:
    max_workers: int = 1
    supervised: bool = False


_POLICY = ContextVar('analysis_execution_policy', default=ExecutionPolicy())


@contextmanager
def execution_scope(value, *, supervised=False):
    """Only the gated, resource-limited worker may enable descendant processes."""
    config = normalize_execution(value)
    token = _POLICY.set(ExecutionPolicy(config['maxWorkers'], supervised))
    try:
        yield
    finally:
        _POLICY.reset(token)


def counting_workers():
    policy = _POLICY.get()
    if not policy.supervised or os.name != 'nt':
        return 1
    return min(policy.max_workers, max(1, os.cpu_count() or 1))


def supervised():
    return _POLICY.get().supervised
