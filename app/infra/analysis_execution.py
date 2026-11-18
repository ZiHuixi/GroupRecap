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
MEMORY_GIB_CHOICES = (3, 4, 6)
DEFAULT_MEMORY_GIB = MEMORY_BYTES // 1024**3


def normalize_execution(value=None):
    value = {} if value is None else value
    if not isinstance(value, dict) or set(value) - {'maxWorkers', 'maxMemoryGiB'}:
        raise ValueError('分析执行设置只接受 maxWorkers 和 maxMemoryGiB')
    workers = value.get('maxWorkers', DEFAULT_WORKERS)
    if type(workers) is not int or workers not in WORKER_CHOICES:
        raise ValueError('分析计算进程数必须为 1、2、4 或 8')
    memory_gib = value.get('maxMemoryGiB', DEFAULT_MEMORY_GIB)
    if type(memory_gib) is not int or memory_gib not in MEMORY_GIB_CHOICES:
        raise ValueError('分析工作内存上限必须为 3、4 或 6 GiB')
    return {'maxWorkers': workers, 'maxMemoryGiB': memory_gib}


def memory_limit_bytes(value=None):
    return normalize_execution(value)['maxMemoryGiB'] * 1024**3


@dataclass(frozen=True, slots=True)
class ExecutionPolicy:
    max_workers: int = 1
    memory_bytes: int = MEMORY_BYTES
    supervised: bool = False


_POLICY = ContextVar('analysis_execution_policy', default=ExecutionPolicy())


@contextmanager
def execution_scope(value, *, supervised=False):
    """Only the gated, resource-limited worker may enable descendant processes."""
    config = normalize_execution(value)
    token = _POLICY.set(ExecutionPolicy(config['maxWorkers'], memory_limit_bytes(config), supervised))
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


def memory_budget_bytes():
    """The same frozen task budget used by the supervisor's Windows Job."""
    return _POLICY.get().memory_bytes
