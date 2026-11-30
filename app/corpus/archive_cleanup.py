"""Delete message archives only after their last capture and report reference."""

from pathlib import Path
import re
import shutil

from ..napcat.locking import Lease
from .store import Corpus, corpus_path


CORPUS_ID = re.compile(r'[0-9a-f]{32}\Z')


def unreferenced(root):
    data_root = Path(root).resolve()
    corpora = data_root / 'napcat' / 'corpora'
    result = []
    if not corpora.is_dir():
        return result
    for folder in corpora.iterdir():
        if not CORPUS_ID.fullmatch(folder.name) or folder.is_symlink():
            continue
        database = folder / 'corpus.sqlite3'
        if not database.is_file() or database.is_symlink():
            continue
        try:
            with Corpus(database, readonly=True) as corpus:
                if corpus.db.execute('SELECT 1 FROM capture_tasks LIMIT 1').fetchone():
                    continue
                if corpus.db.execute('SELECT 1 FROM dataset_pins LIMIT 1').fetchone():
                    continue
                messages = corpus.db.execute('SELECT count(*) FROM messages').fetchone()[0]
                name = corpus.meta.get('name', '')
                group = corpus.meta.get('group', '')
                account = corpus.meta.get('account', '')
            size = 0
            for path in folder.rglob('*'):
                if path.is_symlink():
                    size = -1
                    break
                if path.is_file():
                    size += path.stat().st_size
            if size < 0:
                continue
            result.append(dict(corpusId=folder.name, name=name, group=group,
                               messages=messages, bytes=size))
        except (OSError, ValueError):
            continue
    return sorted(result, key=lambda row: row['bytes'], reverse=True)


def delete_unreferenced(root, corpus_id, *, capture_lease=None):
    if not isinstance(corpus_id, str) or not CORPUS_ID.fullmatch(corpus_id):
        raise ValueError('无效的群消息归档标识')
    data_root = Path(root).resolve()
    tasks_lease = capture_lease or Lease(data_root / 'napcat' / 'tasks.lock')
    owns_tasks_lease = tasks_lease.handle is None
    worker_lease = Lease(data_root / 'jobs' / 'worker.lock')
    if not tasks_lease.acquire():
        raise RuntimeError('聊天记录正在更新，请暂停获取后重试')
    try:
        if not worker_lease.acquire():
            raise RuntimeError('分析任务正在读取消息，请等任务完成后重试')
        try:
            folder = corpus_path(data_root / 'napcat', corpus_id).parent
            if folder.resolve() != folder or folder.is_symlink():
                raise ValueError('群消息归档路径无效')
            with Corpus(folder / 'corpus.sqlite3', readonly=True) as corpus:
                if corpus.db.execute('SELECT 1 FROM capture_tasks LIMIT 1').fetchone():
                    raise RuntimeError('此归档仍被聊天记录使用')
                if corpus.db.execute('SELECT 1 FROM dataset_pins LIMIT 1').fetchone():
                    raise RuntimeError('此归档仍被分析报告使用')
                messages = corpus.db.execute('SELECT count(*) FROM messages').fetchone()[0]
            size = sum(path.stat().st_size for path in folder.rglob('*')
                       if path.is_file() and not path.is_symlink())
            shutil.rmtree(folder)
            return dict(corpusId=corpus_id, messages=messages, reclaimedBytes=size)
        finally:
            worker_lease.release()
    finally:
        if owns_tasks_lease:
            tasks_lease.release()
