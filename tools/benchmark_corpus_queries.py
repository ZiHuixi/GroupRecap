"""Measure frozen indexed queries and cancellation; print aggregates only."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.corpus.store import Corpus
from app.corpus.snapshot import MessageSequence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--dataset-id',required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--samples',type=int,default=100)
    args = parser.parse_args()
    if args.samples<20: parser.error('At least 20 samples required')
    path = next(args.root.glob('corpora/*/corpus.sqlite3'))
    with Corpus(path,readonly=True) as corpus:
        dataset = corpus.dataset(args.dataset_id)
    source = MessageSequence(path,dataset)
    def measure(call):
        timings = []
        for n in range(args.samples):
            start = time.perf_counter()
            call(n)
            timings.append((time.perf_counter()-start)*1000)
        return dict(samples=len(timings),p95Ms=sorted(timings)[int(len(timings)*.95)-1],maxMs=max(timings))
    result = dict(messages=len(source),dataset=dataset.as_dict())
    result['point'] = measure(lambda n:source[(n*104729)%len(source)])
    result['context20'] = measure(lambda n:source[max(0,(n*104729)%len(source)-10):min(len(source),(n*104729)%len(source)+10)])
    result['selectiveLongSearch'] = measure(lambda n:source.search('unlikely-benchmark-needle-'+str(n),limit=5))
    start = time.perf_counter()
    try:
        source.search('䶿䶿',limit=5,should_stop=lambda:time.perf_counter()-start>.05)
    except InterruptedError:
        result['shortMissingQueryCancelMs'] = (time.perf_counter()-start)*1000
    else:
        result['shortMissingQueryCancelMs'] = None
    args.output.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result),flush=True)


if __name__=='__main__': main()
