"""Explicit local corpus backup/GC. Never removes the current chat archive."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from pathlib import Path
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.corpus.store import Corpus,corpus_path
from app.napcat.locking import Lease


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data',type=Path,required=True)
    parser.add_argument('--corpus',required=True)
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument('--backup',type=Path)
    command.add_argument('--prune',action='store_true')
    parser.add_argument('--cache-max-mib',type=int,default=8192)
    args = parser.parse_args()
    if args.cache_max_mib < 0:
        parser.error('--cache-max-mib must be nonnegative')
    with ExitStack() as stack:
        for path in (args.data/'jobs/worker.lock',args.data/'napcat/tasks.lock'):
            lease = Lease(path)
            if not lease.acquire():
                raise SystemExit('仍有分析或获取任务；请完成任务后重试')
            stack.callback(lease.release)
        path = corpus_path(args.data/'napcat',args.corpus)
        if not path.is_file():
            raise SystemExit('指定消息库不存在')
        with Corpus(path) as corpus:
            if args.backup:
                if args.backup.exists():
                    raise SystemExit('备份目标已存在；请选择新的文件名')
                args.backup.parent.mkdir(parents=True,exist_ok=True)
                corpus.backup(args.backup)
                print(json.dumps(dict(backedUp=True,bytes=args.backup.stat().st_size)))
            else:
                from app.corpus.maintenance import prune_evidence
                from app.measure.artifacts import trim_cache
                result = corpus.prune()
                result['evidenceReports'] = prune_evidence(path.parent/'evidence.sqlite3',args.data)
                result['cacheBytes'] = trim_cache(path.parent/'derived',args.cache_max_mib*1024**2)
                print(json.dumps(result))


if __name__ == '__main__':
    main()
