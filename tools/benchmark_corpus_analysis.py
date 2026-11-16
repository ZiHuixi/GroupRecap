"""Read-only legacy-history probe into an isolated corpus, with aggregate output.

This is a development benchmark, not a production migration/compatibility path.
The output directory is private: raw data is retained there only with --keep.
"""
from __future__ import annotations
import argparse
import ctypes
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import zlib

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.corpus import Corpus
from app.corpus.store import corpus_id,corpus_path
from app.corpus.snapshot import MessageSequence
from app.api.analysis import _corpus_session


def peak_memory():
    if sys.platform != 'win32':
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
    class Memory(ctypes.Structure):
        _fields_ = [('cb',ctypes.c_ulong),('faults',ctypes.c_ulong)]+[(name,ctypes.c_size_t) for name in (
            'peakWorkingSet','workingSet','peakPaged','paged','peakNonpaged','nonpaged','pagefile','peakPagefile')]
    value = Memory()
    value.cb = ctypes.sizeof(value)
    ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1),ctypes.byref(value),value.cb)
    return value.peakWorkingSet


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--history',type=Path,required=True)
    parser.add_argument('--sample-every',type=int,default=10)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--keep',action='store_true')
    parser.add_argument('--items',default='')
    parser.add_argument('--archive-only',action='store_true')
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix='private-corpus-',dir=args.output.parent))
    result = {}
    started = time.perf_counter()
    try:
        source = sqlite3.connect(args.history.resolve().as_uri()+'?mode=ro',uri=True)
        spec = json.loads(source.execute("SELECT value FROM metadata WHERE key='spec'").fetchone()[0])
        path = corpus_path(root,corpus_id(spec['account'],spec['group']))
        with Corpus(path,account=spec['account'],group=spec['group'],name=spec['name']) as store:
            batch,count = [],0
            for index,(payload,) in enumerate(source.execute('SELECT COALESCE(e.raw,m.raw) FROM messages m LEFT JOIN extras e ON e.id=m.id ORDER BY m.ts,m.seq,length(m.id),m.id')):
                if index%args.sample_every:
                    continue
                batch.append(json.loads(zlib.decompress(payload)))
                count += 1
                if len(batch)>=256:
                    store.ingest(batch,forward_failures=0)
                    batch.clear()
            if batch:
                store.ingest(batch,forward_failures=0)
            source.close()
            ingested = time.perf_counter()
            store.project()
            dataset = store.freeze(spec['start']*1000,spec['end']*1000+999,spec['name'])
            projected = time.perf_counter()
            messages = MessageSequence(path,dataset)
            timings = []
            for n in range(50):
                index = (n*7919)%len(messages)
                start = time.perf_counter()
                message = messages[index]
                timings.append((time.perf_counter()-start)*1000)
            result.update(messages=count,ingestSeconds=ingested-started,projectSeconds=projected-ingested,
                pointWarmP95Ms=sorted(timings)[47],pointSamples=len(timings),corpusBytes=path.stat().st_size,
                projectionPeakBytes=peak_memory(),dataset=dataset.as_dict(),
                keptPrivateDirectory=str(root) if args.keep else None)
            if args.archive_only:
                return
            session = _corpus_session(root,dataset.as_dict(),{})
            stages = []
            def progress(item,index,total):
                stages.append((item,time.perf_counter()-started,peak_memory()))
                print(json.dumps(dict(item=item,completed=index,total=total,peakBytes=peak_memory())),flush=True)
            snapshot = session.run('benchmark',item_ids=args.items.split(',') if args.items else None,progress=progress)
            result.update(analysisSeconds=time.perf_counter()-projected,peakBytes=peak_memory(),
                outputCount=len(snapshot['results']),failedItems={key:type(error).__name__ for key,error in session.engine.errors.items()},
                sourceBuilds=session.preprocessing.artifacts.builds,sourceHits=session.preprocessing.artifacts.hits,
                stages=stages,keptPrivateDirectory=str(root) if args.keep else None)
            if session.engine.errors:
                raise RuntimeError('Analysis contains failed items; see aggregate result')
    finally:
        args.output.write_text(json.dumps(result,ensure_ascii=True,indent=2),encoding='utf-8')
        if not args.keep:
            import shutil
            # This path was just created by mkdtemp under the requested output
            # directory. Never delete the user's history or an inferred parent.
            assert root.resolve().parent == args.output.parent.resolve() and root.name.startswith('private-corpus-')
            shutil.rmtree(root)


if __name__ == '__main__':
    main()
