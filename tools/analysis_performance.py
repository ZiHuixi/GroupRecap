"""Read/watch a bounded performance log without loading private analysis facts."""
from collections import defaultdict
import argparse
import ctypes
from datetime import datetime
import json
import os
from pathlib import Path
import time


def live_process(pid, started=None):
    if os.name != 'nt' or not pid:
        return {}
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenProcess(0x1000 | 0x100000, False, pid)
    if not handle:
        return dict(processAlive=None if ctypes.get_last_error() == 5 else False)
    try:
        # A diagnostic query handle; never signal or terminate a process.
        from ctypes import wintypes
        kernel.GetProcessTimes.argtypes = [ctypes.c_void_p]+[ctypes.POINTER(wintypes.FILETIME)]*4
        creation, exit_time, cpu_kernel, cpu_user = (wintypes.FILETIME() for _ in range(4))
        cpu = {}
        if kernel.GetProcessTimes(handle, ctypes.byref(creation), ctypes.byref(exit_time),
                                  ctypes.byref(cpu_kernel), ctypes.byref(cpu_user)):
            ticks = lambda value: (value.dwHighDateTime<<32)|value.dwLowDateTime
            created = ticks(creation)/10**7-11644473600
            if started is not None and created > started+1:
                return dict(processAlive=False)  # PID now belongs to a newer process.
            cpu['liveCpuSeconds'] = (ticks(cpu_kernel)+ticks(cpu_user))/10**7
        class Counters(ctypes.Structure):
            _fields_ = [('cb', ctypes.c_ulong), ('faults', ctypes.c_ulong)] + [
                (name, ctypes.c_size_t) for name in ('peakWorkingSet', 'workingSet', 'peakPaged',
                    'paged', 'peakNonpaged', 'nonpaged', 'commit', 'peakCommit', 'private')]
        value = Counters()
        value.cb = ctypes.sizeof(value)
        current = {}
        if ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(handle), ctypes.byref(value), value.cb):
            current = {key+'Bytes': getattr(value, key) for key in ('workingSet', 'peakWorkingSet', 'commit', 'peakCommit')}
        return dict(processAlive=kernel.WaitForSingleObject(handle, 0) != 0, liveMemory=current, **cpu)
    finally:
        kernel.CloseHandle(handle)


class Timings:
    def __init__(self):
        self.offset = 0
        self.active, self.groups, self.peak = {}, defaultdict(lambda: dict(calls=0, seconds=0., selfSeconds=0., cpuSeconds=0., selfCpuSeconds=0.)), {}
        self.stopped, self.outcome, self.truncated, self.elapsed = False, None, False, 0.
        self.started, self.pid = None, None
        self.tree_cpu_offset = 0.

    def read(self, path):
        if not path.exists():
            return
        with path.open('rb') as source:
            if path.stat().st_size < self.offset:
                self.__init__()
            source.seek(self.offset)
            while line := source.readline():
                if not line.endswith(b'\n'):
                    break
                self.offset = source.tell()
                value = json.loads(line)
                if value['event'] == 'start':
                    offset = self.offset
                    self.__init__()
                    self.offset = offset
                self.elapsed = value.get('elapsed', self.elapsed)
                self.pid = value.get('pid', self.pid)
                if value['event'] == 'start':
                    self.started = datetime.fromisoformat(value['utc']).timestamp()
                if value['event'] == 'begin':
                    self.active[value['id']] = value
                elif value['event'] == 'end':
                    self.active.pop(value['id'], None)
                    row = self.groups[(value['kind'], value['name'], value.get('attributes', {}).get('cache'))]
                    row['calls'] += 1
                    for key in ('seconds', 'selfSeconds', 'cpuSeconds', 'selfCpuSeconds'):
                        row[key] += value[key]
                elif value['event'] == 'outcome':
                    self.outcome = value['status']
                elif value['event'] == 'stop':
                    self.stopped = True
                elif value['event'] == 'truncated':
                    self.truncated = True
                for key, amount in value.get('memory', {}).items():
                    self.peak[key] = max(self.peak.get(key, 0), amount)
                snapshot = value.get('memory', {})
                if 'treeCpuSeconds' in snapshot and 'rootCpuSeconds' in snapshot:
                    self.tree_cpu_offset = max(self.tree_cpu_offset,
                        snapshot['treeCpuSeconds'] - snapshot['rootCpuSeconds'])

    def summary(self):
        process = live_process(self.pid, self.started)
        live = self.started and not self.stopped and process.get('processAlive') is not False
        elapsed = max(self.elapsed, time.time()-self.started) if live else self.elapsed
        if 'treeCpuSeconds' in self.peak:
            process['treeCpuSeconds'] = max(self.peak['treeCpuSeconds'],
                process.get('liveCpuSeconds', 0.)+self.tree_cpu_offset) if live else self.peak['treeCpuSeconds']
        return dict(elapsed=elapsed, lastEventElapsed=self.elapsed, stopped=self.stopped, outcome=self.outcome,
                    truncated=self.truncated, memory=self.peak,
                    **process,
                    active=[dict(kind=v['kind'], name=v['name'], since=v['elapsed']) for v in self.active.values()],
                    timings=[dict(kind=kind, name=name, cache=cache, **values)
                             for (kind, name, cache), values in sorted(self.groups.items(), key=lambda row: -row[1]['selfSeconds'])])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', type=Path)
    parser.add_argument('--watch', action='store_true')
    args = parser.parse_args()
    timings = Timings()
    while True:
        timings.read(args.log)
        value = timings.summary()
        if args.watch:
            active = value['active'][-1] if value['active'] else {}
            peak = max(value['memory'].get('treePeakCommitBytes', 0), value['memory'].get('peakCommitBytes', 0), value.get('liveMemory', {}).get('peakCommitBytes', 0))
            status = value['outcome'] or ('进程已退出，缺少完成标记' if value.get('processAlive') is False else '运行中')
            cpu_seconds = value.get('treeCpuSeconds', value.get('liveCpuSeconds'))
            cpu = f" | 累计 CPU {cpu_seconds:.1f} 秒" if cpu_seconds is not None else ''
            print(time.strftime('[%H:%M:%S]')+f" {status} | {active.get('kind','')}.{active.get('name','等待阶段')}"
                  +f" | 已运行 {value['elapsed']/60:.1f} 分钟 | 峰值提交 {peak/1024**3:.2f} GiB"+cpu, flush=True)
        else:
            print(json.dumps(value, ensure_ascii=False), flush=True)
        if not args.watch or timings.stopped or timings.truncated or value.get('processAlive') is False:
            break
        time.sleep(2)


if __name__ == '__main__':
    main()
