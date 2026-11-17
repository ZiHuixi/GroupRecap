"""Analyze a frozen private corpus; emit aggregate capacity/timing data only."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sqlite3
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.api.analysis import _corpus_session
from app.corpus.store import Corpus
from tools.benchmark_corpus_analysis import peak_memory


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--items')
    parser.add_argument('--dataset-id')
    parser.add_argument('--evidence',action='store_true')
    parser.add_argument('--profile',action='store_true')
    parser.add_argument('--trace-interval',type=float,default=0,
                        help='Print Python frame locations only; never message values')
    args = parser.parse_args()
    if args.trace_interval>0:
        import threading
        main_thread = threading.get_ident()
        def trace_locations():
            while True:
                time.sleep(args.trace_interval)
                frame = sys._current_frames().get(main_thread)
                frames = []
                while frame is not None:
                    frames.append([frame.f_code.co_filename,frame.f_lineno,frame.f_code.co_name])
                    frame = frame.f_back
                print(json.dumps(dict(pythonFrames=frames[:12])),flush=True)
        threading.Thread(target=trace_locations,daemon=True).start()
    path = next(args.root.glob('corpora/*/corpus.sqlite3'))
    with Corpus(path,readonly=True) as corpus:
        reference = corpus.dataset(args.dataset_id or corpus.db.execute('SELECT dataset_id FROM datasets ORDER BY created DESC LIMIT 1').fetchone()[0]).as_dict()
    start = time.perf_counter()
    stages = []
    session = _corpus_session(args.root,reference,{})
    def progress(item,index,total):
        value = dict(item=item,completed=index,total=total,seconds=time.perf_counter()-start,peakBytes=peak_memory())
        stages.append(value)
        print(json.dumps(value),flush=True)
    if args.profile:
        import cProfile
        profile = cProfile.Profile()
        profile.enable()
    snapshot = session.run('benchmark-'+reference['datasetId'],item_ids=args.items.split(',') if args.items else None,progress=progress)
    if args.evidence:
        from app.corpus.review_build import build_review
        build_review(snapshot,session.export,session.identity)
    if args.profile:
        profile.disable()
        profile.dump_stats(str(args.output.with_suffix('.profile')))
    result = dict(dataset=reference,messages=len(session.export.messages),seconds=time.perf_counter()-start,peakBytes=peak_memory(),
        sourceBuilds=session.preprocessing.artifacts.builds,sourceHits=session.preprocessing.artifacts.hits,
        failedItems={key:type(error).__name__ for key,error in session.engine.errors.items()},stages=stages)
    args.output.write_text(json.dumps(result,indent=2),encoding='utf-8')
    if session.engine.errors:
        raise RuntimeError(result['failedItems'])


if __name__ == '__main__':
    if sys.platform == 'win32':
        from types import SimpleNamespace
        from app.infra.analysis_worker import WindowsJob
        owner = WindowsJob(SimpleNamespace(sentinel=-1))
    main()
