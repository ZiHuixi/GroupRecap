"""Compare repeated compressed-row candidate scans with exact weighted scans.

Synthetic local microbenchmark only; not a full-analysis speed claim.
"""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.measure.artifacts import ArtifactStore, ColumnSequence, CURRENT_BUILD, close_readers
from app.measure.toolkit.memes import _Doc, _TokenDocs, _stage_a2, _weighted_a2, MemeOptions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--messages', type=int, default=30000)
    parser.add_argument('--unique', type=int, default=300)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=args.output.parent) as directory:
        store = ArtifactStore(directory)
        def records():
            for n in range(args.messages):
                tokens = ('今天', '大家', '一起', '讨论', '新的', '方案', '之后', '继续', '测试', '工作', str(n % args.unique))
                yield _Doc(''.join(tokens), str(n % 500), n, n), tokens
        rows = store.indexed_rows('benchmark', 'docs', records())
        docs, tokens = ColumnSequence(rows, 0), ColumnSequence(rows, 1)
        opt = MemeOptions()
        start = time.perf_counter()
        # Explicit independent cursors reproduce the previous disk traversal.
        expected = _weighted_a2(lambda: ((t, 1) for t, _d in zip(tokens, docs)), opt)
        old_seconds = time.perf_counter() - start
        token = CURRENT_BUILD.set((store, 'benchmark'))
        try:
            start = time.perf_counter()
            actual = _stage_a2(docs, [], None, opt, _TokenDocs(tokens, docs))
            new_seconds = time.perf_counter() - start
        finally:
            CURRENT_BUILD.reset(token)
            close_readers()
        assert actual == expected
        result = dict(messages=args.messages, uniqueTokenSequences=args.unique,
                      previousSeconds=old_seconds, optimizedSeconds=new_seconds,
                      speedup=old_seconds / new_seconds, candidates=len(actual), exact=True,
                      limitation='Candidate-stage microbenchmark with repeated synthetic token sequences; not a full-report estimate.')
    args.output.write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result), flush=True)


if __name__ == '__main__':
    main()
