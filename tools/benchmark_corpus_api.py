"""Exercise the actual spawned worker/publication and indexed review endpoints.

Use only an isolated --data directory. Its napcat directory may be a junction
to a private capacity corpus; never run alongside another analysis of that corpus.
No raw messages, candidate words or identities are written to benchmark output.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
import time
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def _traced_worker(interval,*args):
    """Diagnostic frames only, with no local values or original chat content."""
    import threading
    from app.infra.analysis_worker import _worker
    ident = threading.get_ident()
    def trace():
        while True:
            time.sleep(interval)
            frame = sys._current_frames().get(ident)
            stack = []
            while frame is not None:
                stack.append([frame.f_code.co_filename,frame.f_lineno,frame.f_code.co_name])
                frame = frame.f_back
            print(json.dumps(dict(pythonFrames=stack[:12])),flush=True)
    threading.Thread(target=trace,daemon=True).start()
    return _worker(*args)


def validate_results(snapshot):
    """A full run must account for every registered item, including unsupported ones."""
    from app.declare.registry import ITEMS_BY_ID

    results = snapshot['results']
    if results.keys() != ITEMS_BY_ID.keys():
        missing = sorted(ITEMS_BY_ID.keys() - results.keys())
        extra = sorted(results.keys() - ITEMS_BY_ID.keys())
        raise ValueError(f'Analysis catalog mismatch: missing={missing}, extra={extra}')
    capabilities = set(snapshot['provenance']['capabilities'])
    skipped = []
    for key, item in ITEMS_BY_ID.items():
        row = results[key]
        if set(item.requires) <= capabilities:
            if row.get('status') == 'ok':
                continue
        elif row.get('status') == 'skipped' and row.get('reasonCode') == 'unsupported_capability':
            skipped.append(key)
            continue
        raise ValueError(f'Unexpected analysis result for {key}: {row.get("status")} ({row.get("reasonCode")})')
    return dict(items=len(results), completedItems=len(results) - len(skipped), unsupportedItems=skipped)


def main():
    from fastapi.testclient import TestClient
    from app.server import create_app
    from app.corpus.store import Corpus
    from app.corpus.snapshot import MessageSequence
    parser = argparse.ArgumentParser()
    parser.add_argument('--data',type=Path,required=True)
    parser.add_argument('--dataset-id',required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--analysis-id')
    parser.add_argument('--trace-interval',type=float,default=0)
    from app.infra.analysis_execution import WORKER_CHOICES, MEMORY_GIB_CHOICES
    parser.add_argument('--workers', type=int, choices=WORKER_CHOICES)
    parser.add_argument('--memory-gib', type=int, choices=MEMORY_GIB_CHOICES)
    args = parser.parse_args()
    if args.trace_interval>0:
        from functools import partial
        from app.infra import analysis_worker
        analysis_worker._worker = partial(_traced_worker,args.trace_interval)
    path = next((args.data/'napcat').glob('corpora/*/corpus.sqlite3'))
    with Corpus(path,readonly=True) as corpus:
        reference = corpus.dataset(args.dataset_id).as_dict()
    ident = args.analysis_id or 'capacity-'+uuid.uuid4().hex
    result = dict(dataset=reference,analysisId=ident,transport='ASGI TestClient; actual spawned production worker')
    started = time.perf_counter()
    app = create_app(str(args.data.resolve()))
    with TestClient(app) as client:
        if args.workers is not None or args.memory_gib is not None:
            settings = client.get('/api/settings/analysis-execution')
            settings.raise_for_status()
            execution = {key: settings.json()[key] for key in ('maxWorkers', 'maxMemoryGiB')}
            if args.workers is not None:
                execution['maxWorkers'] = args.workers
            if args.memory_gib is not None:
                execution['maxMemoryGiB'] = args.memory_gib
            configured = client.put('/api/settings/analysis-execution',
                                    json=execution)
            configured.raise_for_status()
            result['execution'] = configured.json()
        if not args.analysis_id:
            job = app.state.analysis_supervisor.submit(dict(operation='native',analysisId=ident,
                dataset=reference,settings={},privacy={'mode':'private','hide':[]}))
            previous = None
            while not job.done:
                state = (job.stage,job.message)
                if state!=previous:
                    print(json.dumps(dict(stage=job.stage,message=job.message,progress=job.progress,seconds=time.perf_counter()-started)),flush=True)
                    previous = state
                time.sleep(.5)
            if job.stage!='done':
                raise RuntimeError('Production analysis failed; inspect isolated logs')
        result['publishSeconds'] = time.perf_counter()-started
        response = client.get('/api/analysis/'+ident)
        response.raise_for_status()
        snapshot = response.json()
        result.update(validate_results(snapshot))
        result['reportBytes'] = (app.state.paths.analyses/(ident+'.json')).stat().st_size
    from tools.analysis_performance import Timings
    timings = Timings()
    timings.read(args.data/'logs'/('analysis-'+ident+'.performance.jsonl'))
    result['performance'] = timings.summary()
    # A fresh app/context cache models a restart. Count iterations to prove an
    # existing candidate uses persisted evidence rather than scanning messages.
    app = create_app(str(args.data.resolve()))
    with TestClient(app) as client:
        start = time.perf_counter()
        catalog = client.get('/api/analysis/'+ident+'/text-review',params=dict(limit=100))
        catalog.raise_for_status()
        candidates = catalog.json()['candidates']
        result['restartCatalogMs'] = (time.perf_counter()-start)*1000
        assert candidates
        original = MessageSequence.__iter__
        def forbidden(self):
            raise AssertionError('Known-candidate context attempted a corpus scan')
        MessageSequence.__iter__ = forbidden
        timings = []
        try:
            for index in range(100):
                row = candidates[index%len(candidates)]
                start = time.perf_counter()
                response = client.get('/api/analysis/'+ident+'/text-review/context',
                    params=dict(word=row['word'],domain=row['domain'],limit=5))
                response.raise_for_status()
                assert response.json()['available']
                timings.append((time.perf_counter()-start)*1000)
        finally:
            MessageSequence.__iter__ = original
        result.update(contextSamples=100,contextP95Ms=sorted(timings)[94],contextMaxMs=max(timings),knownCandidateFullScans=0)
    args.output.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result),flush=True)


if __name__=='__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    main()
