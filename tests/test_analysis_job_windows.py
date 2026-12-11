"""Small, owned process trees: Windows Job inheritance, limits and cleanup."""
import ctypes
import multiprocessing
import os
import time
from types import SimpleNamespace

import pytest

from app.infra import analysis_job
from app.infra.analysis_job import WindowsJob


def _leaf(connection, ancestors):
    # Query NULL only inside the gated test Job, never the outsider's host Job.
    usage = analysis_job.current_job_usage() if ancestors else None
    connection.send(dict(pids=(*ancestors, os.getpid()), usage=usage))
    connection.close()
    time.sleep(30)


def _middle(connection, root_pid):
    process = multiprocessing.get_context('spawn').Process(
        target=_leaf, args=(connection, (root_pid, os.getpid())),
    )
    process.start()
    connection.close()
    process.join(30)


def _tree(connection, gate, exit_root):
    if not gate.wait(10):
        return
    process = multiprocessing.get_context('spawn').Process(
        target=_middle, args=(connection, os.getpid()),
    )
    process.start()
    connection.close()
    if exit_root.wait(25):
        os._exit(13)
    process.join(5)


def _allocate(connection, release, size):
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_uint32]
    kernel.VirtualAlloc.restype = ctypes.c_void_p
    kernel.VirtualFree.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32]
    kernel.VirtualFree.restype = ctypes.c_int
    allocation = kernel.VirtualAlloc(None, size, 0x3000, 0x04)
    try:
        connection.send(bool(allocation))
        connection.close()
        release.wait(15)
    finally:
        if allocation:
            kernel.VirtualFree(allocation, 0, 0x8000)


def _memory_tree(connection, gate, finish, size):
    if not gate.wait(10):
        return
    context = multiprocessing.get_context('spawn')
    release = context.Event()
    children, results = [], []
    try:
        for _ in range(2):
            incoming, outgoing = context.Pipe(duplex=False)
            process = context.Process(target=_allocate, args=(outgoing, release, size))
            process.start()
            children.append(process)
            outgoing.close()
            if not incoming.poll(10):
                raise RuntimeError('Synthetic allocation worker did not answer')
            results.append(incoming.recv())
            incoming.close()
        connection.send(results)
        connection.close()
        finish.wait(15)
    finally:
        release.set()
        for process in children:
            process.join(2)
            if process.is_alive():
                process.terminate()
                process.join(2)
            process.close()


def _process_api():
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.IsProcessInJob.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
    kernel.IsProcessInJob.restype = ctypes.c_int
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.WaitForSingleObject.restype = ctypes.c_uint32
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel.CloseHandle.restype = ctypes.c_int
    return kernel


def _stop(process):
    if process.pid is None:
        process.close()
        return
    if process.is_alive():
        process.terminate()
    process.join(3)
    if process.is_alive():
        process.kill()
        process.join(3)
    assert not process.is_alive()
    process.close()


@pytest.mark.parametrize('budget', [0, -1, True, 1.5, 1 << (8 * ctypes.sizeof(ctypes.c_size_t))])
def test_invalid_memory_budget_is_rejected_before_starting_any_job(budget):
    with pytest.raises(ValueError):
        WindowsJob(SimpleNamespace(sentinel=0), budget)


@pytest.mark.skipif(os.name != 'nt', reason='Real Windows Job Object required')
@pytest.mark.parametrize('action', ['terminate', 'close', 'root-exit'])
def test_spawn_descendants_share_job_and_whole_tree_stops_without_touching_outsiders(action):
    context = multiprocessing.get_context('spawn')
    incoming, outgoing = context.Pipe(duplex=False)
    control_in, control_out = context.Pipe(duplex=False)
    gate, exit_root = context.Event(), context.Event()
    root = context.Process(target=_tree, args=(outgoing, gate, exit_root))
    outsider = context.Process(target=_leaf, args=(control_out, ()))
    owner, handles = None, []
    kernel = _process_api()
    try:
        outsider.start()
        control_out.close()
        root.start()
        outgoing.close()
        assert control_in.poll(10)
        control_in.recv()
        owner = WindowsJob(root)
        limits = owner._query(9, analysis_job._ExtendedLimits)
        assert limits.job_memory == 3 * 1024**3
        assert limits.basic.flags & 0x200
        assert limits.basic.flags & 0x2000
        assert not limits.basic.flags & (0x800 | 0x1000)
        gate.set()
        assert incoming.poll(10)
        received = incoming.recv()
        pids = received['pids']
        assert len(pids) == 3
        assert received['usage']['memoryLimitBytes'] == 3 * 1024**3
        assert received['usage']['activeProcesses'] == 3
        for pid in pids:
            handle = kernel.OpenProcess(0x100000 | 0x1000, False, pid)
            assert handle
            handles.append(handle)
            belongs = ctypes.c_int()
            assert kernel.IsProcessInJob(handle, owner.handle, ctypes.byref(belongs))
            assert belongs.value
        usage = owner.usage()
        assert usage['activeProcesses'] == 3 and usage['totalProcesses'] == 3
        assert usage['peakCommitBytes'] > 0 and usage['cpuSeconds'] >= 0
        assert usage['memoryLimitBytes'] == 3 * 1024**3
        assert not owner.wait_empty(.01)
        if action == 'root-exit':
            exit_root.set()
            root.join(3)
            assert root.exitcode == 13
            deadline = time.monotonic() + 3
            while owner.usage()['activeProcesses'] != 2 and time.monotonic() < deadline:
                time.sleep(0.02)
            assert owner.usage()['activeProcesses'] == 2
        if action == 'close':
            owner.close()
        else:
            owner.terminate()
            assert owner.wait_empty(3)
            assert owner.usage()['activeProcesses'] == 0
        for handle in handles:
            assert kernel.WaitForSingleObject(handle, 3000) == 0
        assert outsider.is_alive()
        owner.close()
        owner.close()
    finally:
        if owner:
            owner.terminate()
            owner.wait_empty(3)
            owner.close()
        for handle in handles:
            kernel.CloseHandle(handle)
        incoming.close()
        control_in.close()
        _stop(root)
        _stop(outsider)


@pytest.mark.skipif(os.name != 'nt', reason='Real Windows commit accounting required')
def test_small_job_budget_rejects_sum_of_allocations_below_individual_limits():
    context = multiprocessing.get_context('spawn')
    incoming, outgoing = context.Pipe(duplex=False)
    gate, finish = context.Event(), context.Event()
    budget = 256 * 1024**2
    allocation = budget * 45 // 100
    root = context.Process(target=_memory_tree, args=(outgoing, gate, finish, allocation))
    owner = None
    try:
        root.start()
        outgoing.close()
        owner = WindowsJob(root, budget)
        gate.set()
        assert incoming.poll(15)
        results = incoming.recv()
        assert any(results) and not all(results)
        assert allocation < budget
        usage = owner.usage()
        assert usage['memoryLimitBytes'] == budget
        assert usage['peakCommitBytes'] > 0
        # The refused allocation must leave kernel evidence for diagnostics.
        assert owner.memory_limit_hit() in ('job', 'process')
        assert owner.peak_process_commit_bytes() > 0
        # Check allocation refusal and the configured aggregate limit directly.
        # Historical peak accounting is diagnostic, not an enforcement oracle.
        finish.set()
        root.join(5)
        assert root.exitcode == 0
        assert owner.wait_empty(3)
    finally:
        if owner:
            owner.terminate()
            owner.wait_empty(3)
            owner.close()
        incoming.close()
        _stop(root)


@pytest.mark.skipif(os.name != 'nt', reason='Windows error capture required')
@pytest.mark.parametrize('fail', ['SetInformationJobObject', 'AssignProcessToJobObject'])
def test_failed_setup_closes_job_and_preserves_original_error(monkeypatch, fail):
    closed = []
    def failure(*_args):
        ctypes.set_last_error(5)
        return 0
    def close(handle):
        closed.append(handle)
        ctypes.set_last_error(6)
        return 1
    kernel = SimpleNamespace(CreateJobObjectW=lambda *_args: 123,
        SetInformationJobObject=lambda *_args: 1, AssignProcessToJobObject=lambda *_args: 1,
        CloseHandle=close)
    setattr(kernel, fail, failure)
    monkeypatch.setattr(analysis_job, '_kernel', lambda: kernel)
    with pytest.raises(OSError) as caught:
        WindowsJob(SimpleNamespace(sentinel=1))
    assert caught.value.winerror == 5
    assert closed == [123]


def test_owner_and_null_queries_share_the_same_accounting_codec(monkeypatch):
    handles = []
    def query(handle, kind, output, _size, _written):
        handles.append(handle)
        if kind == 1:
            value = ctypes.cast(output, ctypes.POINTER(analysis_job._BasicAccounting)).contents
            value.user_time, value.kernel_time = 10_000_000, 5_000_000
            value.active_processes, value.total_processes = 2, 3
        else:
            value = ctypes.cast(output, ctypes.POINTER(analysis_job._ExtendedLimits)).contents
            value.peak_job, value.job_memory = 100, 200
        return 1
    kernel = SimpleNamespace(QueryInformationJobObject=query)
    owner = object.__new__(WindowsJob)
    owner.handle, owner.kernel = 7, kernel
    monkeypatch.setattr(analysis_job, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(analysis_job, '_kernel', lambda: kernel)
    expected = dict(activeProcesses=2, totalProcesses=3, cpuSeconds=1.5,
        peakCommitBytes=100, memoryLimitBytes=200)
    assert owner.usage() == expected
    assert analysis_job.current_job_usage() == expected
    assert handles == [7, 7, None, None]


def test_current_job_diagnostics_return_none_when_unavailable(monkeypatch):
    monkeypatch.setattr(analysis_job, 'os', SimpleNamespace(name='posix'))
    assert analysis_job.current_job_usage() is None
    monkeypatch.setattr(analysis_job, 'os', SimpleNamespace(name='nt'))
    def unavailable():
        raise OSError('Synthetic unavailable Job')
    monkeypatch.setattr(analysis_job, '_kernel', unavailable)
    assert analysis_job.current_job_usage() is None
