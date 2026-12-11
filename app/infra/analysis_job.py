"""Windows ownership and total memory budget for one analysis process tree.

Only the supervisor holds the non-inheritable Job handle. Descendants inherit
Job membership through ordinary CreateProcess/spawn, without breakaway flags.
QQ, NapCat and the server are outside this Job.
"""
from __future__ import annotations

import ctypes
import os
import time


ANALYSIS_MEMORY_BYTES = 3 * 1024**3
JOB_OBJECT_LIMIT_JOB_MEMORY = 0x200
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JOB_OBJECT_ASSOCIATE_COMPLETION_PORT = 7
JOB_OBJECT_MSG_PROCESS_MEMORY_LIMIT = 9
JOB_OBJECT_MSG_JOB_MEMORY_LIMIT = 10


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ('process_time', ctypes.c_int64), ('job_time', ctypes.c_int64),
        ('flags', ctypes.c_uint32), ('min_working', ctypes.c_size_t),
        ('max_working', ctypes.c_size_t), ('active', ctypes.c_uint32),
        ('affinity', ctypes.c_size_t), ('priority', ctypes.c_uint32),
        ('scheduling', ctypes.c_uint32),
    ]


class _IOCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in (
        'read_ops', 'write_ops', 'other_ops', 'read_bytes', 'write_bytes', 'other_bytes',
    )]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ('basic', _BasicLimits), ('io', _IOCounters),
        ('process_memory', ctypes.c_size_t), ('job_memory', ctypes.c_size_t),
        ('peak_process', ctypes.c_size_t), ('peak_job', ctypes.c_size_t),
    ]


class _CompletionAssociation(ctypes.Structure):
    _fields_ = [('key', ctypes.c_void_p), ('port', ctypes.c_void_p)]


class _BasicAccounting(ctypes.Structure):
    _fields_ = [
        ('user_time', ctypes.c_int64), ('kernel_time', ctypes.c_int64),
        ('period_user_time', ctypes.c_int64), ('period_kernel_time', ctypes.c_int64),
        ('page_faults', ctypes.c_uint32), ('total_processes', ctypes.c_uint32),
        ('active_processes', ctypes.c_uint32), ('terminated_processes', ctypes.c_uint32),
    ]


def _kernel():
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    handle, boolean, dword = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint32
    for name, arguments, result in (
        ('CreateJobObjectW', [ctypes.c_void_p, ctypes.c_wchar_p], handle),
        ('SetInformationJobObject', [handle, ctypes.c_int, ctypes.c_void_p, dword], boolean),
        ('AssignProcessToJobObject', [handle, handle], boolean),
        ('TerminateJobObject', [handle, ctypes.c_uint32], boolean),
        ('QueryInformationJobObject', [handle, ctypes.c_int, ctypes.c_void_p, dword, ctypes.c_void_p], boolean),
        ('CloseHandle', [handle], boolean),
        ('CreateIoCompletionPort', [handle, handle, ctypes.c_size_t, dword], handle),
        ('GetQueuedCompletionStatus', [handle, ctypes.POINTER(dword), ctypes.POINTER(ctypes.c_size_t),
                                       ctypes.POINTER(ctypes.c_void_p), dword], boolean),
    ):
        function = getattr(kernel, name)
        function.argtypes, function.restype = arguments, result
    return kernel


def _checked(result):
    if not result:
        # Capture immediately; closing a failed setup can change last-error.
        raise ctypes.WinError(ctypes.get_last_error())
    return result


def _query(kernel, handle, kind, structure):
    value = structure()
    _checked(kernel.QueryInformationJobObject(
        handle, kind, ctypes.byref(value), ctypes.sizeof(value), None,
    ))
    return value


def _query_usage(kernel, handle):
    accounting = _query(kernel, handle, 1, _BasicAccounting)
    limits = _query(kernel, handle, 9, _ExtendedLimits)
    return dict(
        activeProcesses=accounting.active_processes,
        totalProcesses=accounting.total_processes,
        cpuSeconds=(accounting.user_time + accounting.kernel_time) / 10_000_000,
        peakCommitBytes=limits.peak_job,
        memoryLimitBytes=limits.job_memory,
    )


def current_job_usage():
    """Best-effort accounting for a supervised worker's immediate Windows Job.

    Callers must first verify their supervised execution scope: outside that
    scope, NULL can select an unrelated host Job. NULL selects the immediate
    Job for nested jobs, so a worker does not need to inherit its owner's handle.
    """
    if os.name != 'nt':
        return None
    try:
        return _query_usage(_kernel(), None)
    except OSError:
        return None


class WindowsJob:
    """Supervise an entire analysis tree, with a job-wide commit limit.

    Start the root behind a gate, attach it here, then open the gate. Before
    releasing task leases or files, call terminate() and wait_empty(). close()
    is the last-handle crash safety net, and is safe to call more than once.
    The existing non-Windows execution path has no Windows Job and is a no-op.
    """
    def __init__(self, process, memory_bytes=ANALYSIS_MEMORY_BYTES):
        maximum = (1 << (8 * ctypes.sizeof(ctypes.c_size_t))) - 1
        if type(memory_bytes) is not int or not 1 <= memory_bytes <= maximum:
            raise ValueError('Analysis memory budget must be a positive integer')
        self.handle = None
        self.port = None
        self._limit_hit = None
        if os.name != 'nt':
            return
        self.kernel = _kernel()
        # NULL security attributes deliberately make the handle non-inheritable.
        self.handle = _checked(self.kernel.CreateJobObjectW(None, None))
        try:
            limits = _ExtendedLimits()
            # No BREAKAWAY_OK or SILENT_BREAKAWAY_OK: all spawn descendants stay.
            limits.basic.flags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_JOB_MEMORY
            limits.job_memory = memory_bytes
            _checked(self.kernel.SetInformationJobObject(
                self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits),
            ))
            self._watch_limits()
            _checked(self.kernel.AssignProcessToJobObject(self.handle, process.sentinel))
        except BaseException:
            try:
                self.close()
            except OSError:
                pass
            raise

    def _watch_limits(self):
        """Best effort: receive the kernel's memory-limit notifications.

        Failure leaves the limit enforced; it only removes this diagnostic.
        """
        from .log import get
        try:
            ctypes.set_last_error(0)
            port = self.kernel.CreateIoCompletionPort(ctypes.c_void_p(-1), None, 0, 1)
            if not port:
                get('analysis').warning('Job limit CreateIoCompletionPort failed · osError=%s',
                                        ctypes.get_last_error() or None)
                return
            association = _CompletionAssociation(None, port)
            ctypes.set_last_error(0)
            if not self.kernel.SetInformationJobObject(
                    self.handle, JOB_OBJECT_ASSOCIATE_COMPLETION_PORT,
                    ctypes.byref(association), ctypes.sizeof(association)):
                err = ctypes.get_last_error() or None
                self.kernel.CloseHandle(port)
                get('analysis').warning('Job limit SetInformationJobObject failed · osError=%s', err)
                return
            self.port = port
        except (AttributeError, OSError, TypeError, ctypes.ArgumentError) as error:
            get('analysis').warning('Job limit watcher disabled · %s', type(error).__name__)
            self.port = None

    def memory_limit_hit(self):
        """'job', 'process' or 'none' for the memory-limit notices seen so far."""
        if self.port is not None:
            try:
                size, key, overlapped = ctypes.c_uint32(), ctypes.c_size_t(), ctypes.c_void_p()
                while self.kernel.GetQueuedCompletionStatus(
                        self.port, ctypes.byref(size), ctypes.byref(key), ctypes.byref(overlapped), 0):
                    if size.value == JOB_OBJECT_MSG_JOB_MEMORY_LIMIT:
                        self._limit_hit = 'job'
                    elif size.value == JOB_OBJECT_MSG_PROCESS_MEMORY_LIMIT and self._limit_hit is None:
                        self._limit_hit = 'process'
            except (OSError, ctypes.ArgumentError):
                pass
        return self._limit_hit or 'none'

    def peak_process_commit_bytes(self):
        if self.handle is None:
            return None
        return self._query(9, _ExtendedLimits).peak_process

    def _query(self, kind, structure):
        return _query(self.kernel, self.handle, kind, structure)

    def usage(self):
        """Whole-tree accounting, including CPU used by exited descendants."""
        if self.handle is None:
            return None
        return _query_usage(self.kernel, self.handle)

    def terminate(self, exit_code=1):
        """Force every member, including grandchildren, to stop."""
        if self.handle is not None:
            _checked(self.kernel.TerminateJobObject(self.handle, exit_code))

    def wait_empty(self, timeout=2.):
        """Return whether all members exited, without releasing the Job handle."""
        deadline = time.monotonic() + max(0., timeout)
        while self.handle is not None:
            if not self._query(1, _BasicAccounting).active_processes:
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            time.sleep(min(.01, remaining))
        return True

    def close(self):
        port, self.port = getattr(self, 'port', None), None
        if port is not None:
            self.kernel.CloseHandle(port)
        if self.handle is not None:
            _checked(self.kernel.CloseHandle(self.handle))
            self.handle = None
