"""Synthetic long-meme pipeline benchmark; prints aggregate measurements only.

Includes document/token indexing, discovery, ownership, scoring and sealing.
Excludes corpus ingestion, other report items and final report publication.
Each invocation uses a fresh derived directory. Never use its timing as a
prediction for an arbitrary real chat with different vocabulary/evidence.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from functools import wraps
from hashlib import sha256
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.measure import artifacts
from app.measure.progress import DETAIL
from app.measure.toolkit import memes
from app.measure.toolkit.segment import Segmenter
from tools.benchmark_corpus_analysis import peak_memory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--messages', type=int, default=10000)
    parser.add_argument('--unique', type=int, default=300,
                        help='ASCII variation period, not the number of distinct complete bodies')
    parser.add_argument('--timeout', type=float, default=600)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.messages < 1 or args.unique < 1 or args.timeout <= 0:
        parser.error('messages, unique and timeout must be positive')
    started = time.perf_counter()
    store = artifacts.ArtifactStore(args.output.parent / ('meme-chain-'+uuid.uuid4().hex),
                                    should_stop=lambda: time.perf_counter()-started > args.timeout)
    phases = defaultdict(lambda: dict(calls=0, seconds=0))
    counts = Counter()
    originals = {}
    for name in ('build_stage1', '_stage_a1', 'build_families', '_stage_a2', '_collect',
                 '_expression_ownership', '_shared_expression_groups', '_support_from_positions'):
        old = originals[name] = getattr(memes, name)
        def wrap(old, name):
            @wraps(old)
            def run(*a, **kw):
                start = time.perf_counter()
                try:
                    return old(*a, **kw)
                finally:
                    phases[name]['calls'] += 1
                    phases[name]['seconds'] += time.perf_counter()-start
            return run
        setattr(memes, name, wrap(old, name))
    old_get = artifacts.IndexedSequence.__getitem__
    def get(self, key):
        counts['documentIndexRequests'] += 1
        return old_get(self, key)
    artifacts.IndexedSequence.__getitem__ = get
    def detail(message):
        print(json.dumps(dict(elapsed=round(time.perf_counter()-started, 3), phase=message)), flush=True)
    token = artifacts.CURRENT_BUILD.set((store, 'benchmark'))
    dt = DETAIL.set(detail)
    phrases = ('今天这个功能终于可以使用了', '测试完成之后一起讨论新的方案', '这个问题下次一定能够解决',
               '好耶又到了聊天的时间了', '刚才看到一个有意思的消息', '大家周末准备去哪里玩啊',
               '等一下我先去看一下文档', '原来是这样我现在明白了')
    def messages():
        for n in range(args.messages):
            text = phrases[n % 8] + (' project'+str(n % args.unique) if n % 3 else '')
            yield SimpleNamespace(text=text, sender=str(n % 500), timestamp_ms=1700000000000+n*31000)
    def pairs(label, values):
        rows = store.indexed_rows('benchmark', label, values)
        return artifacts.ColumnSequence(rows, 0), artifacts.ColumnSequence(rows, 1)
    try:
        segmenter = Segmenter()
        stage = memes.build_stage1(messages(), key_of=str, cut=segmenter.cut, pair_factory=pairs)
        result = memes.mine_memes_cached(stage, cut=segmenter.cut, retain_all=True)
        save_started = time.perf_counter()
        store.save('benchmark-result', result)
        phases['save']['seconds'] = time.perf_counter()-save_started
        seconds = time.perf_counter()-started
        public_digest = sha256(json.dumps([row.as_detail_dict() for row in result.candidates],
                                          ensure_ascii=True, sort_keys=True).encode()).hexdigest()
        output = dict(messages=args.messages, uniqueParameter=args.unique, seconds=seconds,
                      publicDigest=public_digest, peakWorkingSetBytes=peak_memory(), phases=dict(phases),
                      counts=dict(counts), candidates=len(result.candidates),
                      stats={key: value for key, value in result.stats.items() if type(value) in (int, float, bool)},
                      derivedBytes=sum(p.stat().st_size for p in store.root.iterdir() if p.is_file()))
        args.output.write_text(json.dumps(output, indent=2), encoding='utf-8')
        print(json.dumps(output), flush=True)
    finally:
        DETAIL.reset(dt)
        artifacts.CURRENT_BUILD.reset(token)
        artifacts.IndexedSequence.__getitem__ = old_get
        for name, function in originals.items():
            setattr(memes, name, function)
        artifacts.close_readers()


if __name__ == '__main__':
    main()
