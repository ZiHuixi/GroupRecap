"""Optional spawn counting for exact weighted personal word sets.

This module only fills DiskCounts' working tables. Label projection, collision
semantics, summaries and persistent publication remain in DiskCounts.freeze.
"""
from dataclasses import dataclass
from itertools import combinations
import multiprocessing
import os
from pathlib import Path
import pickle
import sqlite3
import tempfile
import time

from ..artifacts import CURRENT_BUILD, DISK_WORK_BYTES
from .pair_counts import _validate_weight


@dataclass(frozen=True, slots=True)
class ParallelStats:
    workers: int
    groups: int
    estimated_pairs: int
    prepare_seconds: float
    count_seconds: float
    merge_seconds: float


def _count_shard(source, target, shard, cancel):
    """Top-level spawn entry: no corpus objects, application services or labels."""
    incoming = outgoing = None
    temporary = target + '.tmp'
    try:
        incoming = sqlite3.connect(Path(source).as_uri()+'?mode=ro&immutable=1', uri=True)
        outgoing = sqlite3.connect(temporary)
        outgoing.executescript('''PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
            PRAGMA cache_size=-2048; PRAGMA temp_store=FILE;
            CREATE TABLE counts(pid INTEGER,a INTEGER,b INTEGER,n INTEGER,seq INTEGER,
                PRIMARY KEY(pid,a,b)) WITHOUT ROWID;''')
        pending, serial = {}, 0
        def flush():
            if cancel.is_set(): raise InterruptedError()
            outgoing.executemany('''INSERT INTO counts VALUES(?,?,?,?,?) ON CONFLICT(pid,a,b)
                DO UPDATE SET n=counts.n+excluded.n''',
                ((pid,a,b,n,seq) for (pid,a,b),(n,seq) in pending.items()))
            outgoing.commit()
            pending.clear()
        for pid,weight,payload in incoming.execute('''SELECT s.person,s.weight,s.words FROM sets s
            JOIN assignment a ON a.person=s.person WHERE a.shard=? ORDER BY s.first''',(shard,)):
            if cancel.is_set(): raise InterruptedError()
            for a,b in combinations(pickle.loads(payload),2):
                key = pid,a,b
                if key in pending:
                    n,seq = pending[key]
                    pending[key] = n+weight,seq
                else:
                    pending[key] = weight,serial
                serial += 1
                if len(pending)>=4096: flush()
        flush()
        outgoing.close()
        outgoing = None
        incoming.close()
        incoming = None
        os.replace(temporary,target)
    except InterruptedError:
        raise SystemExit(2) from None
    except MemoryError:
        raise SystemExit(137) from None
    except Exception:
        import logging
        # Never expose private input values in a multiprocessing traceback.
        logging.getLogger(__name__).exception('Cooccurrence shard worker failed')
        raise SystemExit(3) from None
    finally:
        if incoming is not None: incoming.close()
        if outgoing is not None: outgoing.close()
        Path(temporary).unlink(missing_ok=True)


def populate_parallel(counts, grouped_rows, requested_workers, *, should_stop=None):
    """Fill a fresh DiskCounts from (person, canonical tuple, positive weight).

    Enable only inside the supervised analysis Job with a total process-tree
    memory budget; this helper does not create or own that Job.

    On failure the caller must discard its working counts scope. No partial
    persistent result is produced. Every person's rows stay in one shard.
    """
    if type(requested_workers) is not int or not 1<=requested_workers<=8:
        raise ValueError('共现并行进程数必须为 1 到 8 的整数')
    if counts.people or counts.buffer or counts.serial or counts.db.execute('SELECT 1 FROM counts LIMIT 1').fetchone() or counts.db.execute('SELECT 1 FROM words LIMIT 1').fetchone():
        raise ValueError('并行计数需要空的工作计数器')
    build = CURRENT_BUILD.get()
    if build is None:
        raise RuntimeError('并行计数需要派生产物工作作用域')
    store,_ = build
    directory = None
    space_checked = 0.
    def stopped(): return bool(store.should_stop() or (should_stop and should_stop()))
    def check():
        nonlocal space_checked
        if stopped(): raise InterruptedError()
        from ...infra.performance import sample_resources
        sample_resources()
        store.check_space()
        now = time.monotonic()
        if directory is not None and now-space_checked>=1:
            work = sum(p.stat().st_size for p in Path(directory).iterdir() if p.is_file())
            work += sum(p.stat().st_size for p in store.root.iterdir() if p.is_file())
            if work>DISK_WORK_BYTES:
                import errno
                raise OSError(errno.ENOSPC, '共现并行工作文件超过磁盘预算')
            space_checked = now
    started = time.perf_counter()
    if requested_workers == 1:
        groups = estimated = 0
        for pid,words,weight in grouped_rows:
            if groups % 256 == 0: check()
            words = tuple(words)
            counts.update_tokens(pid,words,weight)
            groups += 1
            estimated += len(words)*(len(words)-1)//2
        check()
        return ParallelStats(1,groups,estimated,0.,time.perf_counter()-started,0.)
    processes = []
    context = multiprocessing.get_context('spawn')
    cancel = context.Event()
    with tempfile.TemporaryDirectory(dir=store.root,prefix='pair-parallel-') as directory:
        source = Path(directory)/'input.sqlite3'
        db = sqlite3.connect(source)
        groups = estimated = 0
        costs = {}
        try:
            db.executescript('''PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
                PRAGMA cache_size=-2048;
                CREATE TABLE sets(person INTEGER,first INTEGER,weight INTEGER,words BLOB);
                CREATE TABLE assignment(person INTEGER PRIMARY KEY,shard INTEGER);''')
            batch = []
            for pid,words,weight in grouped_rows:
                if groups % 256 == 0: check()
                _validate_weight(weight)
                person = counts.people.setdefault(pid,len(counts.people))
                words = tuple(words)
                cost = len(words)*(len(words)-1)//2
                groups += 1
                estimated += cost
                if not cost: continue
                integer_words = tuple(counts.word_id(word) for word in words)
                batch.append((person,groups,weight,pickle.dumps(integer_words,protocol=5)))
                costs[person] = costs.get(person,0)+cost
                if len(batch)>=4096:
                    db.executemany('INSERT INTO sets VALUES(?,?,?,?)',batch)
                    db.commit()
                    batch.clear()
            db.executemany('INSERT INTO sets VALUES(?,?,?,?)',batch)
            workers = min(requested_workers,len(costs))
            loads = [0]*workers
            for person,cost in sorted(costs.items(),key=lambda row:(-row[1],row[0])):
                shard = min(range(workers),key=lambda n:(loads[n],n))
                loads[shard] += cost
                db.execute('INSERT INTO assignment VALUES(?,?)',(person,shard))
            db.executescript('CREATE INDEX sets_person ON sets(person,first); CREATE INDEX assignment_shard ON assignment(shard);')
            db.commit()
            counts.db.commit()
        finally:
            db.close()
        prepared = time.perf_counter()
        try:
            for shard in range(workers):
                check()
                process = context.Process(target=_count_shard,args=(str(source),str(Path(directory)/str(shard)),shard,cancel),name='groupreport-pairs-'+str(shard))
                processes.append(process)
                process.start()
            while any(process.is_alive() for process in processes):
                check()
                failed = [p.exitcode for p in processes if p.exitcode not in (None, 0)]
                if failed:
                    if 137 in failed:
                        raise MemoryError('共现计算子进程内存不足')
                    err = RuntimeError('共现计算子进程未完成')
                    err.evidence = {'subReason': 'worker_pair_shard_failed', 'failureStage': 'worker_measure',
                                    'exitCode': failed[0]}
                    raise err
                cancel.wait(.02)
            failed = [p.exitcode for p in processes if p.exitcode != 0]
            if failed:
                if 137 in failed:
                    raise MemoryError('共现计算子进程内存不足')
                err = RuntimeError('共现计算子进程未完成')
                err.evidence = {'subReason': 'worker_pair_shard_failed', 'failureStage': 'worker_measure',
                                'exitCode': failed[0]}
                raise err
            counted = time.perf_counter()
            counts.db.set_progress_handler(lambda:1 if stopped() else 0,1000)
            try:
                for shard in range(workers):
                    path = Path(directory)/str(shard)
                    if not path.is_file(): raise RuntimeError('共现计算子进程未生成完整分片')
                    counts.db.execute('ATTACH DATABASE ? AS shard',(str(path),))
                    try:
                        counts.db.execute('INSERT INTO counts SELECT * FROM shard.counts')
                        counts.db.commit()
                    finally:
                        counts.db.rollback()
                        counts.db.set_progress_handler(None,0)
                        counts.db.execute('DETACH DATABASE shard')
                        counts.db.set_progress_handler(lambda:1 if stopped() else 0,1000)
                counts.serial = estimated
                check()
            except sqlite3.OperationalError as error:
                if stopped(): raise InterruptedError() from error
                raise
            finally:
                counts.db.set_progress_handler(lambda:1 if store.should_stop() else 0,1000)
            return ParallelStats(workers,groups,estimated,prepared-started,counted-prepared,time.perf_counter()-counted)
        finally:
            _close_children(processes,cancel)


def _close_children(processes,cancel):
    cancel.set()
    deadline = time.monotonic()+1.
    failed = False
    for process in processes:
        if process.pid is None:
            process.close()
            continue
        process.join(max(0.,deadline-time.monotonic()))
        if process.is_alive():
            process.terminate()
            process.join(2.)
        if process.is_alive():
            process.kill()
            process.join(2.)
        if process.is_alive():
            # The owning analysis Job is the final process-tree safety net.
            # Never close a live process handle or silently orphan it.
            failed = True
        else:
            process.close()
    if failed: raise RuntimeError('共现计算子进程无法退出')
