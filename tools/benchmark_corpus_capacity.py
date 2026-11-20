"""Synthetic member/vocabulary growth benchmark, never a real-data estimate."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from random import Random
import sys
import time
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.corpus.store import Corpus,corpus_id,corpus_path
from app.infra.analysis_worker import WindowsJob
from tools.benchmark_dataset import main as analyze_dataset
from tools.benchmark_corpus_analysis import peak_memory


PHRASES = ('今天这个功能终于可以使用了','测试完成之后一起讨论新的方案','这个问题下次一定能够解决','好耶又到了聊天的时间了',
           '刚才看到一个有意思的消息','大家周末准备去哪里玩啊','等一下我先去看一下文档','原来是这样我现在明白了')
TOPICS = ('拼车', '攻略', '截图', '课程', '直播', '版本', '值班', '作业', '食谱', '约球', '照片', '音乐')
CLAUSES = ('有点奇怪', '我也遇到了', '等一下再试试', '先发群里看看', '晚上一起讨论', '这个说明比较清楚',
           '别忘了那份文件', '还是用上次那个方法', '这个截图我看不清', '帮我确认一下时间', '记得提前说一声',
           '拿小样本试一次', '前面那条消息可以对照', '先看看大家怎么选', '有空的话再补一下')


def native_record(n, members, vocabulary, profile):
    person = 10000 + (n if profile == 'mixed' else n * 31) % members
    text = PHRASES[n % len(PHRASES)] + (' project' + str((n * 7919) % vocabulary) if n % 3 else '')
    if profile == 'mixed' and n % 4:
        # Seed each ordinal independently so interrupted generation is resumable.
        rng = Random(n)
        clauses = 22 if n % 13 == 0 else 3 + n % 4
        text = rng.choice(TOPICS) + '：' + '，'.join(rng.choices(CLAUSES, k=clauses)) + f'（记录 {n}）'
        if n % 7 == 0:
            text += ' 😀 详见 https://example.invalid/note'
    elements = [dict(textElement=dict(content=text))]
    if profile == 'mixed':
        if n and n % 3 == 0:
            target = max(0, n - (n % 11 + 1))
            elements.append(dict(replyElement=dict(replayMsgSeq=str(target + 1))))
        if n % 4 == 0:
            target = str(10000 + (n + 7) % members)
            elements.append(dict(textElement=dict(content='@合成成员' + str(int(target) - 10000), atType=2,
                                                  atNtUid='u_' + target, atUid=target)))
        if n % 5 == 0:
            elements.append(dict(picElement=dict(md5HexStr=f'{(n // 5) % 2048 + 1:032x}',
                                                 fileSize=2048 + n % 65536, picWidth=128, picHeight=128,
                                                 picSubType=1 if n % 10 == 0 else 0)))
        if n % 17 == 0:
            elements.append(dict(fileElement=dict(fileName='说明.txt', fileSize=8192 + n % 8192)))
        if n % 37 == 0:
            elements.append(dict(videoElement=dict(fileName='片段.mp4', fileSize=65536, duration=n % 60)))
    return dict(msgId=str(2**70 + n), msgSeq=n + 1, msgTime=1700000000 + n * 31,
                peerUid='456', chatType=2, senderUin=str(person),
                sendNickName='合成成员' + str(person - 10000), elements=elements)


def workload_shape(corpus, dataset_id):
    counts = corpus.db.execute("""
        SELECT count(*),count(DISTINCT v.body_id),count(DISTINCT v.sender_id),
            count(*) FILTER (WHERE json_type(v.detail,'$.reply_to')='object'),
            count(*) FILTER (WHERE json_array_length(v.detail,'$.mentions')>0),
            count(*) FILTER (WHERE json_array_length(v.detail,'$.resources')>0)
        FROM dataset_messages d CROSS JOIN message_versions v ON v.mvid=d.mvid
        WHERE d.snapshot_id=(SELECT snapshot_id FROM datasets WHERE dataset_id=?)
    """, (dataset_id,)).fetchone()
    return dict(zip(('messages', 'distinctBodies', 'senderVersions', 'replies', 'mentions', 'resourceMessages'), counts))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--messages',type=int,default=1000000)
    parser.add_argument('--members',type=int,default=5000)
    parser.add_argument('--vocabulary',type=int,default=20000)
    parser.add_argument('--profile', choices=('repeat', 'mixed'), default='repeat',
                        help='Original repetitive workload or diverse text with replies, mentions and media')
    parser.add_argument('--analyze',action='store_true')
    args = parser.parse_args()
    if min(args.messages, args.members, args.vocabulary) <= 0:
        parser.error('messages, members and vocabulary must all be positive')
    if sys.platform == 'win32':
        owner = WindowsJob(SimpleNamespace(sentinel=-1))
    args.root.mkdir(parents=True,exist_ok=True)
    account = 'synthetic-capacity' if args.profile == 'repeat' else 'synthetic-capacity-mixed-v1'
    path = corpus_path(args.root, corpus_id(account, '456'))
    if any(candidate.resolve() != path.resolve() for candidate in args.root.glob('corpora/*/corpus.sqlite3')):
        parser.error('use a separate root for each benchmark profile')
    began = time.perf_counter()
    with Corpus(path,account=account,group='456',name='合成容量测试群') as corpus:
        have = corpus.db.execute('SELECT count(*) FROM messages').fetchone()[0]
        if have > args.messages:
            parser.error('the destination already has more messages than requested')
        options = json.dumps(dict(profile=args.profile, members=args.members, vocabulary=args.vocabulary))
        saved = corpus.db.execute("SELECT value FROM corpus_meta WHERE key='benchmark_generator'").fetchone()
        if saved and saved[0] != options:
            parser.error('generator settings differ from the existing corpus; use a fresh root')
        with corpus.db:
            corpus.db.execute("INSERT OR IGNORE INTO corpus_meta VALUES('benchmark_generator',?)", (options,))
        for start in range(have,args.messages,256):
            records = [native_record(n, args.members, args.vocabulary, args.profile)
                       for n in range(start, min(start + 256, args.messages))]
            corpus.ingest(records,forward_failures=0)
            if start%65536 == 0:
                print(json.dumps(dict(stage='ingest',messages=start,seconds=time.perf_counter()-began,peakBytes=peak_memory())),flush=True)
        ingested = time.perf_counter()
        corpus.project(progress=lambda n: print(json.dumps(dict(stage='project',messages=n,peakBytes=peak_memory())),flush=True) if n%65536==0 else None)
        dataset = corpus.freeze(0,2**53,'合成容量测试群')
        corpus.pin('capacity-probe-'+str(args.messages),dataset)
        corpus.db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        result = dict(messages=args.messages,members=args.members,vocabulary=args.vocabulary,profile=args.profile,
            ingestSeconds=ingested-began,projectSeconds=time.perf_counter()-ingested,
            corpusBytes=path.stat().st_size,peakBytes=peak_memory(),
            workload=workload_shape(corpus, dataset.dataset_id),
            limitation='Synthetic workload; not a guarantee for arbitrary chat contents.')
    result['dataset'] = dataset.as_dict()
    label = str(args.messages) if args.profile == 'repeat' else f'{args.profile}-{args.messages}'
    (args.root/('storage-'+label+'.json')).write_text(json.dumps(result,indent=2),encoding='utf-8')
    if args.analyze:
        sys.argv = [sys.argv[0],'--root',str(args.root),'--dataset-id',dataset.dataset_id,'--output',str(args.root/'analysis.json'),'--evidence']
        analyze_dataset()


if __name__ == '__main__':
    main()
