"""Synthetic member/vocabulary growth benchmark, never a real-data estimate."""
from __future__ import annotations
import argparse
import ctypes
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.corpus.store import Corpus,corpus_id,corpus_path
from app.infra.analysis_worker import WindowsJob
from tools.benchmark_dataset import main as analyze_dataset
from tools.benchmark_corpus_analysis import peak_memory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--messages',type=int,default=1000000)
    parser.add_argument('--members',type=int,default=5000)
    parser.add_argument('--vocabulary',type=int,default=20000)
    parser.add_argument('--analyze',action='store_true')
    args = parser.parse_args()
    if sys.platform == 'win32':
        owner = WindowsJob(SimpleNamespace(sentinel=-1))
    args.root.mkdir(parents=True,exist_ok=True)
    path = corpus_path(args.root,corpus_id('synthetic-capacity','456'))
    began = time.perf_counter()
    with Corpus(path,account='synthetic-capacity',group='456',name='合成容量测试群') as corpus:
        have = corpus.db.execute('SELECT count(*) FROM messages').fetchone()[0]
        phrases = ('今天这个功能终于可以使用了','测试完成之后一起讨论新的方案','这个问题下次一定能够解决','好耶又到了聊天的时间了',
            '刚才看到一个有意思的消息','大家周末准备去哪里玩啊','等一下我先去看一下文档','原来是这样我现在明白了')
        for start in range(have,args.messages,256):
            records = []
            for n in range(start,min(start+256,args.messages)):
                text = phrases[n%len(phrases)]+(' project'+str((n*7919)%args.vocabulary) if n%3 else '')
                records.append(dict(msgId=str(2**70+n),msgSeq=n+1,msgTime=1700000000+n*31,
                    peerUid='456',chatType=2,senderUin=str(10000+(n*31)%args.members),
                    sendNickName='合成成员'+str((n*31)%args.members),elements=[dict(textElement=dict(content=text))]))
            corpus.ingest(records,forward_failures=0)
            if start%65536 == 0:
                print(json.dumps(dict(stage='ingest',messages=start,seconds=time.perf_counter()-began,peakBytes=peak_memory())),flush=True)
        ingested = time.perf_counter()
        corpus.project(progress=lambda n: print(json.dumps(dict(stage='project',messages=n,peakBytes=peak_memory())),flush=True) if n%65536==0 else None)
        dataset = corpus.freeze(0,2**53,'合成容量测试群')
        corpus.pin('capacity-probe-'+str(args.messages),dataset)
        corpus.db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        result = dict(messages=args.messages,members=args.members,vocabulary=args.vocabulary,
            ingestSeconds=ingested-began,projectSeconds=time.perf_counter()-ingested,
            corpusBytes=path.stat().st_size,peakBytes=peak_memory(),
            limitation='Synthetic short-text workload with growing members and ASCII vocabulary; not a guarantee for arbitrary chat contents.')
    result['dataset'] = dataset.as_dict()
    (args.root/('storage-'+str(args.messages)+'.json')).write_text(json.dumps(result,indent=2),encoding='utf-8')
    if args.analyze:
        sys.argv = [sys.argv[0],'--root',str(args.root),'--output',str(args.root/'analysis.json'),'--evidence']
        analyze_dataset()


if __name__ == '__main__':
    main()
