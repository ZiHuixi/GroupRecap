"""Synthetic raw-storage probe; output contains no user's messages.

Run with --messages 2000 --padding-bytes 1048576 to cross the former 2 GB
logical snapshot limit. Padding models verbose repeated native metadata, not
vocabulary growth; this is deliberately not a full-analysis capacity claim.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.corpus import Corpus
from app.corpus.codec import dumps
from app.corpus.store import corpus_id,corpus_path
from app.corpus.snapshot import MessageSequence


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--messages',type=int,default=2000)
    parser.add_argument('--padding-bytes',type=int,default=1048576)
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix='corpus-probe-',dir=args.output.parent) as folder:
        with Corpus(corpus_path(folder,corpus_id('synthetic','456')),account='synthetic',group='456') as store:
            logical = 0
            padding = 'x'*args.padding_bytes
            for n in range(args.messages):
                raw = dict(msgId=str(2**70+n),msgSeq=str(n+1),msgTime=str(1700000000+n),
                    peerUid='456',chatType=2,senderUin='123',sendNickName='合成成员',
                    elements=[dict(textElement=dict(content='合成文本'+str(n%100)))],syntheticPadding=padding)
                logical += len(dumps(raw).encode())
                store.ingest([raw])
            ingested = time.perf_counter()
            store.project()
            dataset = store.freeze(0,2**53,'合成群')
            published = time.perf_counter()
            sequence = MessageSequence(store.path,dataset)
            assert len(sequence) == args.messages
            assert sequence[-1].message_id == str(2**70+args.messages-1)
            raw_records = store.db.execute('SELECT COUNT(*) FROM raw_records').fetchone()[0]
            assert store.ingest([raw]) == 0
            assert store.db.execute('SELECT COUNT(*) FROM raw_records').fetchone()[0] == raw_records
            compressed = store.db.execute('SELECT SUM(length(payload)) FROM raw_blocks').fetchone()[0]
            result = dict(messages=len(sequence),logicalRawBytes=logical,compressedRawBytes=compressed,
                crossedFormer2GB=logical>2_000_000_000,ingestSeconds=ingested-started,projectSeconds=published-ingested,
                duplicatePageAddsRecords=False,giantJsonCreated=any(Path(folder).rglob('messages.json')),
                databaseBytes=store.path.stat().st_size,
                limitation='Repeated synthetic metadata; does not benchmark growing vocabulary or full analysis.')
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True))


if __name__ == '__main__':
    main()
