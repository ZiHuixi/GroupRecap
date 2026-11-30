"""Optional streaming QCE ingestion adapter; every analysis uses a corpus."""
from __future__ import annotations

from .store import Corpus,corpus_id,corpus_path
from .snapshot import open_export
from .codec import dumps
from ..ingest.qce import _read_header,iter_raw_messages,normalize_message
from decimal import Decimal


def validate_standard_export(path):
    import ijson

    required = {('chatInfo', 'start_map'), ('messages', 'start_array')}
    try:
        with path.open('rb') as stream:
            for prefix, event, _ in ijson.parse(stream):
                required.discard((prefix, event))
                if not required:
                    return
    except (ijson.JSONError, UnicodeError) as error:
        raise ValueError("所选文件不是有效的 JSON") from error
    raise ValueError("文件格式不兼容。请选择 QQ Chat Exporter 导出的群聊标准 JSON，文件须包含有效的 chatInfo 和 messages")


def _numbers(value):
    if isinstance(value,Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value,dict):
        return {key:_numbers(child) for key,child in value.items()}
    if isinstance(value,list):
        return [_numbers(child) for child in value]
    return value


def import_qce(root,path,input_fingerprint,*,should_stop=lambda:False):
    header = _numbers(_read_header(str(path)))
    chat = header.get('chatInfo') or {}
    group = str(chat.get('peerUid') or chat.get('groupId') or chat.get('uin') or chat.get('groupCode') or '')
    account = 'qce-import:'+input_fingerprint
    target = corpus_path(root,corpus_id(account,group))
    with Corpus(target,account=account,group=group,name=str(chat.get('name') or '')) as corpus:
        batch = []
        for index,raw in enumerate(iter_raw_messages(str(path),force_stream=True)):
            if should_stop():
                raise InterruptedError()
            raw = _numbers(raw)
            message = normalize_message(raw,index)
            batch.append(dict(msgId='import-'+str(index),msgSeq=index,
                msgTime=message.timestamp_ms//1000,_qce=raw))
            if len(batch)>=256:
                corpus.ingest(batch,forward_failures=0)
                batch.clear()
        if batch:
            corpus.ingest(batch,forward_failures=0)
        with corpus.db:
            corpus.db.execute('INSERT OR REPLACE INTO corpus_meta VALUES(?,?)',('qce_header',dumps(header)))
        corpus.meta['qce_header'] = dumps(header)
        corpus.project(should_stop=should_stop)
        bounds = corpus.db.execute('SELECT min(ts),max(ts) FROM messages').fetchone()
        dataset = corpus.freeze((bounds[0] or 0)*1000,(bounds[1] or 0)*1000+999,str(chat.get('name') or ''))
    return open_export(root,dataset.as_dict())
