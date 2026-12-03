"""Private rebuildable source artifacts and bounded page sequences.

Only artifacts produced by this application are unpickled. Raw imports and
downloaded files never enter this codec. Authoritative messages/evidence use
the corpus's explicit schema; derived files may always be rebuilt.
"""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Sequence, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import io
import json
from operator import itemgetter
import os
from pathlib import Path
import pickle
import shutil
import sqlite3
import threading
import time
import tempfile
from types import MappingProxyType
from functools import wraps
import uuid

import zstandard

FORMAT = 1
PAGE_BYTES = 512 * 1024
CURRENT_BUILD = ContextVar('derived_source_build',default=None)
_values = OrderedDict()
_values_bytes = 0
_values_lock = threading.Lock()
VALUE_CACHE_BYTES = 32*1024*1024
DISK_CACHE_BYTES = 8*1024**3
DISK_WORK_BYTES = 32*1024**3
DISK_RESERVE_BYTES = 256*1024**2
_ROW_BUFFERS = ContextVar('analysis_row_buffers', default=None)


def _row_charge(value, depth=0):
    """Bound a page without serializing every observation twice.

    Common rows contain only scalar columns and small nested token tuples.
    Unicode uses its maximum four-byte representation and container charges
    deliberately overestimate pickle framing. Exotic rows retain the codec
    fallback, including its persistent references to other artifacts.
    """
    kind = type(value)
    if kind is str:
        return 64 + len(value)*4
    if kind is bytes:
        return 64 + len(value)
    if kind in (int, float, bool, type(None)):
        return 32 if kind is not int else 32 + (value.bit_length()+7)//8
    if depth < 8 and kind in (tuple, list):
        charge = 64
        for item in value:
            size = _row_charge(item, depth+1)
            if size is None:
                return None
            charge += size
        return charge
    if depth < 8 and kind is dict:
        charge = 64
        for key, item in value.items():
            left, right = _row_charge(key, depth+1), _row_charge(item, depth+1)
            if left is None or right is None:
                return None
            charge += left + right
        return charge
    return None


def spooled(function):
    """Close every intermediate row spool on success, cancellation or failure."""
    @wraps(function)
    def run(*args, **kwargs):
        buffers = []
        token = _ROW_BUFFERS.set(buffers)
        try:
            return function(*args, **kwargs)
        finally:
            _ROW_BUFFERS.reset(token)
            for buffer in buffers:
                buffer.close()
    return run


class _MemoryRows(list):
    def finish(self):
        return tuple(self)


def row_buffer(label):
    build = CURRENT_BUILD.get()
    return RowBuffer(*build, label) if build else _MemoryRows()


def close_after_build(resource):
    buffers = _ROW_BUFFERS.get()
    if buffers is None:
        raise RuntimeError('Resources require a spooled build scope')
    buffers.append(resource)
    return resource


class RowBuffer:
    """Append observations with at most one MiB of temporary rows in memory."""
    def __init__(self, store, signature, label):
        buffers = _ROW_BUFFERS.get()
        if buffers is None:
            raise RuntimeError('Row buffers require a spooled build scope')
        self.store, self.signature, self.label = store, signature, label
        store.check_space()
        self.file = tempfile.SpooledTemporaryFile(max_size=PAGE_BYTES, dir=store.root)
        self.length = 0
        buffers.append(self)

    def __len__(self):
        return self.length

    def append(self, value):
        if self.length % 256 == 0:
            if self.store.should_stop():
                raise InterruptedError()
            self.store.check_space()
        ArtifactPickler(self.file, self.store.root).dump(value)
        self.length += 1

    def finish(self, *, indexed=False):
        self.file.seek(0)
        def values():
            # Each append is an independent pickle; do not retain memoized rows.
            for _ in range(self.length):
                yield ArtifactUnpickler(self.file, self.store.root).load()
        writer = self.store.indexed_rows if indexed else self.store.rows
        result = writer(self.signature, self.label, values())
        self.close()
        return result

    def close(self):
        self.file.close()


def trim_cache(root,max_bytes=DISK_CACHE_BYTES):
    """Evict a disposable cache generation only while holding the worker lease.

    Corpus facts, frozen identity and published review evidence live elsewhere.
    Evicting the whole generation preserves dependency consistency between heads
    and nested page/mapping files. An active computation may use up to 32 GiB.
    """
    root = Path(root).resolve()
    files = [path for path in root.glob('*') if path.is_file()]
    removed = 0
    for path in list(files):
        if '.tmp' in path.name:
            removed += path.stat().st_size
            close_readers(path)
            path.unlink()
            files.remove(path)
    total = sum(path.stat().st_size for path in files)
    if total <= max_bytes:
        return removed
    for path in files:
        close_readers(path)
        path.unlink()
    return total+removed



_readers = OrderedDict()
_readers_lock = threading.RLock()
_namespace_files = OrderedDict()
_reference_paths = OrderedDict()
_NAMESPACE_LIMIT = 65536


def close_readers(path=None):
    """A fixed eight SQLite handles, shared only by immutable artifact reads."""
    with _readers_lock:
        _namespace_files.clear()
        _reference_paths.clear()
        for token in list(_readers):
            if path is None or token[0] == str(Path(path).resolve()):
                _readers.pop(token).close()


def _reference_path(root, relative):
    """Validate a shared reference once per bounded reader lifetime."""
    token = str(root), str(relative)
    with _readers_lock:
        if token not in _reference_paths:
            path = (root / relative).resolve()
            if not path.is_relative_to(root.parent.resolve()):
                raise ValueError('派生产物引用越界')
            _reference_paths[token] = path
            while len(_reference_paths) > 256:
                _reference_paths.popitem(last=False)
        _reference_paths.move_to_end(token)
        return _reference_paths[token]


def _namespace_length(path, revision, namespace):
    """Validate every requested namespace against shared file metadata."""
    file_revision = revision[:3]
    with _readers_lock:
        if file_revision not in _namespace_files:
            with _artifact_db(path, immutable=False) as db:
                rows = db.execute('SELECT namespace,length FROM namespaces LIMIT ?',
                                  (_NAMESPACE_LIMIT + 1,)).fetchall()
            _namespace_files[file_revision] = dict(rows) if len(rows) <= _NAMESPACE_LIMIT else None
            while len(_namespace_files) > 8:
                _namespace_files.popitem(last=False)
        _namespace_files.move_to_end(file_revision)
        lengths = _namespace_files[file_revision]
        if lengths is None:
            row = _query_one(file_revision, 'SELECT length FROM namespaces WHERE namespace=?',
                             (namespace,), immutable=False)
            length = row[0] if row else None
        else:
            length = lengths.get(namespace)
        if length is None:
            close_readers(path)
            path.unlink(missing_ok=True)
            raise ArtifactCorruption('缺少完整证据命名空间')
        return length


def _query_one(revision,sql,args=(),*,immutable=True):
    revision = (*revision,immutable)
    with _readers_lock:
        if revision not in _readers:
            db = sqlite3.connect(Path(revision[0]).as_uri()+'?mode=ro'+('&immutable=1' if immutable else ''),uri=True,check_same_thread=False)
            db.execute('PRAGMA cache_size=-1024')
            _readers[revision] = db
            while len(_readers)>8:
                _readers.popitem(last=False)[1].close()
        _readers.move_to_end(revision)
        try:
            return _readers[revision].execute(sql,args).fetchone()
        except sqlite3.DatabaseError as error:
            close_readers(revision[0])
            Path(revision[0]).unlink(missing_ok=True)
            raise ArtifactCorruption('派生索引损坏，重试将重建缓存') from error


class ArtifactCorruption(ValueError):
    """Disposable data failed validation; remove it so a retry rebuilds it."""


@contextmanager
def _artifact_db(path,*,immutable=True):
    db = None
    try:
        db = sqlite3.connect(path.resolve().as_uri()+'?mode=ro'+('&immutable=1' if immutable else ''),uri=True)
        yield db
    except (sqlite3.DatabaseError,ArtifactCorruption) as error:
        if db is not None:
            db.close()
            db = None
        close_readers(path)
        path.unlink(missing_ok=True)
        raise ArtifactCorruption(str(path.name)) from error
    finally:
        if db is not None:
            db.close()


def _unpack(payload,root,*,size=0,digest=None):
    try:
        raw = zstandard.ZstdDecompressor().decompress(payload,max_output_size=size)
        if digest is not None and (len(raw)!=size or sha256(raw).digest()!=digest):
            raise ValueError('page checksum mismatch')
        return ArtifactUnpickler(io.BytesIO(raw),root).load()
    except (ValueError,EOFError,pickle.UnpicklingError,zstandard.ZstdError) as error:
        raise ArtifactCorruption('派生数据校验失败，重试将重建缓存') from error


def _restore_proxy(value):
    return MappingProxyType(value)


def _restore_segmenter(options,stopwords,excluded,joined,split,preferred):
    from .toolkit.segment import Segmenter
    return Segmenter(options,set(stopwords),excluded_words=excluded,joined_words=joined,
        split_words=split,preferred_words=preferred)


class ArtifactPickler(pickle.Pickler):
    def __init__(self,file,root):
        super().__init__(file,protocol=5)
        self.root = root if isinstance(root, Path) else Path(root)

    def reducer_override(self,value):
        from .toolkit.segment import Segmenter
        if isinstance(value,MappingProxyType):
            return _restore_proxy,(dict(value),)
        if isinstance(value,Segmenter):
            return _restore_segmenter,(value._options,value._stopwords,value._excluded,
                value._forced_words,value._forced_split,value._preferred_words)
        return NotImplemented

    def persistent_id(self,value):
        if type(value) in (str, int, float, bool, bytes, tuple, list, dict, set, frozenset, type(None)):
            return None
        from ..corpus.snapshot import MessageSequence,ScopedMessageSequence
        from .datasets.lexical_rows import LexicalRows
        from .datasets.message_buckets import BucketPeople
        from .datasets.message_rows import MessageFactRows
        from .datasets.minute_counts import MinuteCounts, PersonalMinutes
        from .datasets.pair_storage import PairPeople
        from .datasets.source_documents import SourceDocuments
        if isinstance(value, LexicalRows):
            return ('lexical', os.path.relpath(value.path, self.root),
                    os.path.relpath(value.token_path, self.root) if value.token_path else None)
        if isinstance(value, MessageFactRows):
            return ('message_fact_rows', os.path.relpath(value.path, self.root))
        if isinstance(value, PersonalMinutes):
            return ('personal_minutes', os.path.relpath(value.path, self.root))
        if isinstance(value, MinuteCounts):
            return ('minute_counts', os.path.relpath(value.path, self.root))
        if isinstance(value,BucketPeople):
            return ('bucket_people',os.path.relpath(value.path,self.root),value.seconds)
        if isinstance(value,SourceDocuments):
            return ('source_documents',os.path.relpath(value.path,self.root))
        if isinstance(value,PairPeople):
            return ('personal_pairs',os.path.relpath(value.path,self.root))
        if isinstance(value,IndexedSequence):
            return ('indexed_rows',os.path.relpath(value.mapping.path,self.root),value.mapping.namespace)
        if isinstance(value,(PagedSequence,PagedMapping,IndexedMapping)):
            if isinstance(value,IndexedMapping):
                kind = 'body_positions' if isinstance(value, BodyPositions) else 'positions'
                return (kind,os.path.relpath(value.path,self.root),value.namespace)
            if isinstance(value,PagedMapping):
                return ('mapping',os.path.relpath(value.path,self.root))
            return ('rows',os.path.relpath(value.path,self.root))
        if isinstance(value,MessageSequence):
            return ('messages',os.path.relpath(value.path,self.root),value.dataset,
                value.scope_id if isinstance(value,ScopedMessageSequence) else None)
        return None


class ArtifactUnpickler(pickle.Unpickler):
    def __init__(self,file,root):
        super().__init__(file)
        self.root = root if isinstance(root, Path) else Path(root)
        self._lexical_rows = {}

    def persistent_load(self,reference):
        from ..corpus.snapshot import MessageSequence,ScopedMessageSequence
        kind,path,*args = reference
        path = _reference_path(self.root, path)
        # Derived message handles may refer to the adjacent corpus, never to
        # another account/group or an arbitrary filesystem location.
        if kind == 'source_documents':
            from .datasets.source_documents import SourceDocuments
            return SourceDocuments(path)
        if kind == 'bucket_people':
            from .datasets.message_buckets import BucketPeople
            return BucketPeople(path,args[0])
        if kind == 'message_fact_rows':
            from .datasets.message_rows import MessageFactRows
            return MessageFactRows(path)
        if kind == 'personal_minutes':
            from .datasets.minute_counts import PersonalMinutes
            return PersonalMinutes(path)
        if kind == 'minute_counts':
            from .datasets.minute_counts import MinuteCounts
            return MinuteCounts(path)
        if kind == 'lexical':
            from .datasets.lexical_rows import LexicalRows
            token_path = _reference_path(self.root, args[0]) if args[0] else None
            key = path, token_path
            rows = self._lexical_rows.get(key)
            if rows is None:
                # Persistent IDs bypass pickle's own object memo. Keep aligned
                # columns aligned when a worker reloads the parent artifact.
                rows = self._lexical_rows[key] = LexicalRows(*key)
            return rows
        if kind == 'rows':
            return PagedSequence(path)
        if kind == 'personal_pairs':
            from .datasets.pair_storage import PairPeople
            return PairPeople(path)
        if kind == 'mapping':
            return PagedMapping(path)
        if kind == 'positions':
            return IndexedMapping(path,args[0])
        if kind == 'body_positions':
            return BodyPositions(path, args[0])
        if kind == 'indexed_rows':
            return IndexedSequence(IndexedMapping(path,args[0]))
        if kind == 'messages':
            dataset,scope = args
            return MessageSequence(path,dataset) if scope is None else ScopedMessageSequence(path,dataset,scope)
        raise ValueError('未知派生产物引用')


class PagedSequence(Sequence):
    def __init__(self,path):
        self.path = Path(path)
        stat = self.path.stat()
        self.revision = (str(self.path.resolve()),stat.st_mtime_ns,stat.st_size)
        with self.connect() as db:
            self.length = int(db.execute("SELECT value FROM info WHERE key='length'").fetchone()[0])
        self._page = None

    @contextmanager
    def connect(self):
        with _artifact_db(self.path) as db:
            yield db

    def __getstate__(self):
        return {'path':self.path,'length':self.length,'revision':self.revision,'_page':None}

    def __len__(self):
        return self.length

    def _decode(self,row):
        first,count,payload,raw_bytes,digest = row
        try:
            return first,_unpack(payload,self.path.parent,size=raw_bytes,digest=digest)
        except ArtifactCorruption:
            # Iteration also closes its live read connection before unlinking.
            close_readers(self.path)
            try: self.path.unlink(missing_ok=True)
            except PermissionError: pass
            raise

    def __iter__(self):
        after = -1
        with self.connect() as db:
            while True:
                build = CURRENT_BUILD.get()
                if build and build[0].should_stop():
                    raise InterruptedError()
                row = db.execute('SELECT * FROM pages WHERE first>? ORDER BY first LIMIT 1',(after,)).fetchone()
                if row is None:
                    break
                first,items = self._decode(row)
                after = first
                yield from items

    def __getitem__(self,key):
        if isinstance(key,slice):
            start,end,step = key.indices(len(self))
            return [self[index] for index in range(start,end,step)]
        if key < 0:
            key += len(self)
        if not 0 <= key < len(self):
            raise IndexError(key)
        if self._page and self._page[0] <= key < self._page[0]+len(self._page[1]):
            return self._page[1][key-self._page[0]]
        row = _query_one(self.revision,'SELECT * FROM pages WHERE first<=? ORDER BY first DESC LIMIT 1',(key,))
        page = self._decode(row)
        if row[3] <= PAGE_BYTES*2:
            self._page = page
        return page[1][key-page[0]]


class SelectedRows(Sequence):
    """A compact, ordered selection of immutable rows, without copying payloads."""
    def __init__(self, rows, positions):
        self.rows, self.positions = rows, positions

    def __len__(self):
        return len(self.positions)

    def __getitem__(self, key):
        if isinstance(key, slice):
            return SelectedRows(self.rows, self.positions[key])
        return self.rows[self.positions[key]]

    def __iter__(self):
        wanted = iter(self.positions)
        target = next(wanted, None)
        if target is None:
            return
        for index, row in enumerate(self.rows):
            if index == target:
                yield row
                target = next(wanted, None)
                if target is None:
                    return


def aligned_columns(*columns):
    if len(columns) > 1 and all(isinstance(col, ColumnSequence) for col in columns):
        rows = columns[0].rows
        if all(col.rows is rows for col in columns):
            indices = tuple(col.column for col in columns)
            projection = getattr(rows, 'project', None)
            return projection(indices) if projection else map(itemgetter(*indices), rows)
    return zip(*columns)


class ColumnSequence(Sequence):
    def __init__(self,rows,column):
        self.rows,self.column = rows,column
    def __len__(self):
        return len(self.rows)
    def __iter__(self):
        projection = getattr(self.rows, 'project', None)
        if projection:
            return map(itemgetter(0), projection((self.column,)))
        return map(itemgetter(self.column), self.rows)
    def __getitem__(self,key):
        if isinstance(key,slice):
            return [row[self.column] for row in self.rows[key]]
        return self.rows[key][self.column]
    def __eq__(self,other):
        if not isinstance(other,Sequence):
            return NotImplemented
        if isinstance(other,ColumnSequence) and isinstance(self.rows,PagedSequence) and isinstance(other.rows,PagedSequence):
            if self.rows.path == other.rows.path and self.column == other.column:
                return True
        return len(self) == len(other) and all(left == right for left,right in zip(self,other))


class PagedMapping(Mapping):
    """Immutable aggregate table with streaming items(), no all-keys cache."""
    def __init__(self,path):
        self.path = Path(path)
        stat = self.path.stat()
        self.revision = (str(self.path.resolve()),stat.st_mtime_ns,stat.st_size)
        with self.connect() as db:
            self.length = db.execute('SELECT count(*) FROM entries').fetchone()[0]
    @contextmanager
    def connect(self):
        with _artifact_db(self.path) as db:
            yield db
    def __len__(self):
        return self.length
    def __iter__(self):
        return (key for key,value in self.items())
    def __getitem__(self,key):
        global _values_bytes
        encoded = pickle.dumps(key,protocol=5)
        token = (self.revision,encoded)
        with _values_lock:
            if token in _values:
                _values.move_to_end(token)
                return _values[token][0]
        row = _query_one(self.revision,'SELECT value FROM entries WHERE key=?',(encoded,))
        if row is None:
            raise KeyError(key)
        try:
            value = _unpack(row[0],self.path.parent)
        except ArtifactCorruption:
            close_readers(self.path)
            self.path.unlink(missing_ok=True)
            raise
        charge = max(len(row[0]),zstandard.frame_content_size(row[0]))*4+len(encoded)+512
        if charge <= VALUE_CACHE_BYTES//8:
            with _values_lock:
                if token not in _values:
                    while _values and _values_bytes+charge > VALUE_CACHE_BYTES:
                        _,(_,removed) = _values.popitem(last=False)
                        _values_bytes -= removed
                    _values[token] = (value,charge)
                    _values_bytes += charge
        return value
    def items(self):
        after = 0
        with self.connect() as db:
            while True:
                rows = db.execute('SELECT rowid,key,value FROM entries WHERE rowid>? ORDER BY rowid LIMIT 256',(after,)).fetchall()
                if not rows:
                    return
                for position,key,value in rows:
                    after = position
                    yield pickle.loads(key),_unpack(value,self.path.parent)
    def values(self):
        return (value for key,value in self.items())


class IndexedMapping(Mapping):
    """Integer evidence namespaces share one file instead of thousands of DBs."""
    def __init__(self,path,namespace,*,_known=None):
        self.path,self.namespace = Path(path),namespace
        self.immutable = False
        if _known is not None:
            self.revision, self.length = _known
        else:
            stat = self.path.stat()
            # Persistent references have already passed root validation.
            self.path = _reference_path(self.path.parent, self.path.name)
            self.revision = str(self.path),stat.st_mtime_ns,stat.st_size,namespace
            self.length = _namespace_length(self.path,self.revision,namespace)
    def __len__(self): return self.length
    def __iter__(self): return (key for key,value in self.items())
    def __getitem__(self,key):
        row = _query_one(self.revision,'SELECT value FROM positions WHERE namespace=? AND position=?',(self.namespace,key),immutable=self.immutable)
        if row is None: raise KeyError(key)
        try:
            return _unpack(row[0],self.path.parent)
        except ArtifactCorruption:
            close_readers(self.path)
            self.path.unlink(missing_ok=True)
            raise
    def items(self):
        after = -1
        with _artifact_db(self.path,immutable=self.immutable) as db:
            while True:
                rows = db.execute('SELECT position,value FROM positions WHERE namespace=? AND position>? ORDER BY position LIMIT 256',
                    (self.namespace,after)).fetchall()
                if not rows: return
                for key,value in rows:
                    after = key
                    yield key,_unpack(value,self.path.parent)


class BodyPositions(IndexedMapping):
    """An immutable hit list backed by one span payload per exact body."""

    def __init__(self, path, namespace, *, _known=None):
        super().__init__(path, namespace, _known=_known)
        self.immutable = True

    def __iter__(self):
        with _artifact_db(self.path) as db:
            yield from (position for position, in db.execute("""SELECT d.position FROM evidence_docs d
                CROSS JOIN body_hits h ON h.body=d.body AND h.namespace=? ORDER BY d.position""",
                (self.namespace,)))

    def __getitem__(self, key):
        if type(key) is not int:
            raise KeyError(key)
        row = _query_one(self.revision, """SELECT h.value FROM evidence_docs d
            CROSS JOIN body_hits h ON h.body=d.body AND h.namespace=? WHERE d.position=?""",
            (self.namespace, key))
        if row is None:
            raise KeyError(key)
        return _unpack(row[0], self.path.parent)

    def items(self):
        decode = _unpack
        from functools import lru_cache
        cached = lru_cache(maxsize=2048)(decode)
        build = CURRENT_BUILD.get()
        with _artifact_db(self.path) as db:
            rows = db.execute("""SELECT d.position,h.value FROM evidence_docs d
                CROSS JOIN body_hits h ON h.body=d.body AND h.namespace=? ORDER BY d.position""",
                (self.namespace,))
            for index, (position, payload) in enumerate(rows):
                if build and index % 4096 == 0 and build[0].should_stop():
                    raise InterruptedError()
                value = cached(payload, self.path.parent) if len(payload) <= 1024 else decode(payload, self.path.parent)
                yield position, value


class IndexedSequence(Sequence):
    """Compressed individual rows for frequently random-accessed documents."""
    def __init__(self,mapping):
        self.mapping = mapping
        self._last = None
        # indexed_rows has a dedicated file per label; it is complete before
        # any reader receives this handle. Shared evidence namespaces remain
        # mutable until their source completes and must retain normal locks.
        self.mapping.immutable = True
    def __len__(self): return len(self.mapping)
    def __iter__(self): return (value for key,value in self.mapping.items())
    def __getitem__(self,key):
        if isinstance(key,slice): return [self[n] for n in range(*key.indices(len(self)))]
        if key<0: key += len(self)
        if not 0<=key<len(self): raise IndexError(key)
        if self._last is None or self._last[0]!=key:
            self._last = key,self.mapping[key]
        return self._last[1]


class ArtifactStore:
    def __init__(self,root,*,should_stop=lambda:False):
        self.root = Path(root)
        self.root.mkdir(parents=True,exist_ok=True)
        self.should_stop = should_stop
        self.builds = self.hits = 0
        self.freeze_counter = 0
        self._space_checked = -1.0

    def check_space(self):
        now = time.monotonic()
        if now-self._space_checked<1:
            return
        self._space_checked = now
        if shutil.disk_usage(self.root).free < DISK_RESERVE_BYTES:
            raise OSError('磁盘可用空间不足 256 MiB，请释放空间后重试')
        # Windows directory metadata can lag while SQLite has the file open.
        # Refresh growing scratch files and SQLite sidecars; published artifacts
        # are immutable and can still use the fast directory-entry metadata.
        work_bytes = 0
        with os.scandir(self.root) as entries:
            for entry in entries:
                try:
                    if not entry.is_file():
                        continue
                    live_size = os.name == 'nt' and (
                        '.tmp' in entry.name or entry.name.endswith(('-wal', '-journal', '-shm'))
                    )
                    info = os.stat(entry.path) if live_size else entry.stat()
                    work_bytes += info.st_size
                except FileNotFoundError:
                    # Another worker may have removed or published this scratch file.
                    continue
        if work_bytes > DISK_WORK_BYTES:
            raise OSError('单群分析缓存超过 32 GiB 工作预算，请清理缓存或缩小分析范围')

    def key(self,*parts):
        return sha256(json.dumps([FORMAT,*parts],sort_keys=True,ensure_ascii=True).encode()).hexdigest()

    def rows(self,signature,label,values,*,force=False,row_charge=_row_charge,plain=False):
        target = self.root / (self.key(signature,label)+'.rows.sqlite3')
        if target.exists() and not force:
            return PagedSequence(target)
        self.check_space()
        temporary = target.with_suffix('.'+uuid.uuid4().hex+'.tmp')
        try:
            db = sqlite3.connect(temporary)
            try:
                # Readers only open the sealed file. An interrupted build is
                # disposable and does not need a journal or fsync on every page.
                db.executescript('PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;')
                db.executescript('CREATE TABLE info(key TEXT PRIMARY KEY,value TEXT); CREATE TABLE pages(first INTEGER PRIMARY KEY,count INTEGER,payload BLOB,raw_bytes INTEGER,digest BLOB);')
                compressor = zstandard.ZstdCompressor(level=3)
                batch,size,count = [],0,0
                def flush():
                    nonlocal count,batch,size
                    if not batch:
                        return
                    if plain:
                        # Self-contained rows have no artifact references or custom reducers.
                        raw = pickle.dumps(batch, protocol=5)
                    else:
                        buffer = io.BytesIO()
                        ArtifactPickler(buffer,self.root).dump(batch)
                        raw = buffer.getvalue()
                    db.execute('INSERT INTO pages VALUES(?,?,?,?,?)',(count,len(batch),compressor.compress(raw),len(raw),sha256(raw).digest()))
                    count += len(batch)
                    batch,size = [],0
                    db.commit()
                    self.check_space()
                for index, value in enumerate(values):
                    if index % 256 == 0 and self.should_stop():
                        raise InterruptedError()
                    batch.append(value)
                    charge = row_charge(value)
                    if charge is None:
                        buffer = io.BytesIO()
                        ArtifactPickler(buffer,self.root).dump(value)
                        charge = buffer.tell()
                    size += charge
                    if size >= PAGE_BYTES:
                        flush()
                flush()
                if self.should_stop():
                    raise InterruptedError()
                db.execute('INSERT INTO info VALUES(?,?)',('length',str(count)))
                db.commit()
            finally:
                db.close()
            close_readers(target)
            os.replace(temporary,target)
            return PagedSequence(target)
        finally:
            temporary.unlink(missing_ok=True)

    def load(self,signature):
        target = self.root / (self.key(signature)+'.source.zst')
        if not target.exists():
            return None
        try:
            with target.open('rb') as file, zstandard.ZstdDecompressor().stream_reader(file) as reader:
                unpickler = ArtifactUnpickler(reader,self.root)
                metadata = unpickler.load()
                if metadata['format'] != FORMAT or metadata['signature'] != signature:
                    raise ValueError('源产物签名不匹配')
                value = unpickler.load()
                charge = unpickler.load()['memoryBytes']
                if reader.read(1):
                    raise ValueError('源产物存在多余内容')
            self.hits += 1
            return value,charge
        except (OSError,EOFError,ValueError,KeyError,TypeError,pickle.UnpicklingError,zstandard.ZstdError):
            # A partial/corrupt disposable artifact can be regenerated.
            target.unlink(missing_ok=True)
            return None

    def save(self,signature,value):
        target = self.root / (self.key(signature)+'.source.zst')
        self.check_space()
        temporary = target.with_suffix('.'+uuid.uuid4().hex+'.tmp')
        memory = 0
        class Counter:
            def __init__(self,file): self.file = file
            def write(self,data):
                nonlocal memory
                memory += len(data)
                return self.file.write(data)
        try:
            with temporary.open('wb') as file, zstandard.ZstdCompressor(level=3,write_checksum=True).stream_writer(file,closefd=False) as writer:
                pickler = ArtifactPickler(Counter(writer),self.root)
                pickler.dump(dict(format=FORMAT,signature=signature))
                pickler.dump(value)
                charge = max(memory*3,1024)
                if hasattr(value,'segmenter') or type(value).__name__ == 'Segmenter':
                    charge += 64*1024*1024
                pickler.dump(dict(memoryBytes=charge))
            close_readers(target)
            os.replace(temporary,target)
            self.builds += 1
            return charge
        finally:
            temporary.unlink(missing_ok=True)

    def mapping(self,signature,values):
        self.freeze_counter += 1
        target = self.root / (self.key(signature,'mapping',self.freeze_counter)+'.mapping.sqlite3')
        self.check_space()
        temporary = target.with_suffix('.'+uuid.uuid4().hex+'.tmp')
        from .datasets.frozen import freeze
        try:
            db = sqlite3.connect(temporary)
            try:
                db.execute('CREATE TABLE entries(key BLOB UNIQUE NOT NULL,value BLOB NOT NULL)')
                db.executescript('PRAGMA cache_size=-16384; PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;')
                compressor = zstandard.ZstdCompressor(level=3,write_checksum=True)
                for index,(key,value) in enumerate(values.items() if isinstance(values,Mapping) else values):
                    if index%256 == 0 and self.should_stop():
                        raise InterruptedError()
                    buffer = io.BytesIO()
                    ArtifactPickler(buffer,self.root).dump(freeze(value))
                    db.execute('INSERT INTO entries VALUES(?,?)',(pickle.dumps(key,protocol=5),compressor.compress(buffer.getvalue())))
                    if index%256 == 0:
                        db.commit()
                        self.check_space()
                db.commit()
            finally:
                db.close()
            close_readers(target)
            os.replace(temporary,target)
            return PagedMapping(target)
        finally:
            temporary.unlink(missing_ok=True)

    def positions(self,signature,values):
        self.freeze_counter += 1
        namespace = self.freeze_counter
        target = self.root/(self.key(signature,'integer-evidence')+'.positions.sqlite3')
        self.check_space()
        db = sqlite3.connect(target)
        try:
            db.executescript('''PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA cache_size=-16384;
                CREATE TABLE IF NOT EXISTS positions(namespace INTEGER,position INTEGER,value BLOB,
                    PRIMARY KEY(namespace,position)) WITHOUT ROWID;
                CREATE TABLE IF NOT EXISTS namespaces(namespace INTEGER PRIMARY KEY,length INTEGER);''')
            db.execute('DELETE FROM positions WHERE namespace=?',(namespace,))
            db.execute('DELETE FROM namespaces WHERE namespace=?',(namespace,))
            compressor = zstandard.ZstdCompressor(level=3,write_checksum=True)
            count = 0
            from .datasets.frozen import freeze
            for key,value in values:
                if type(key) is not int or key<0:
                    raise ValueError('证据索引必须使用非负整数消息位置')
                buffer = io.BytesIO()
                ArtifactPickler(buffer,self.root).dump(freeze(value))
                db.execute('INSERT INTO positions VALUES(?,?,?)',(namespace,key,compressor.compress(buffer.getvalue())))
                count += 1
                if count%256==0:
                    db.commit()
                    self.check_space()
                    if self.should_stop(): raise InterruptedError()
            db.execute('INSERT INTO namespaces VALUES(?,?)',(namespace,count))
            db.commit()
        finally:
            db.close()
        stat = target.stat()
        canonical = _reference_path(self.root, target.name)
        revision = str(canonical),stat.st_mtime_ns,stat.st_size,namespace
        return IndexedMapping(canonical,namespace,_known=(revision,count))

    def indexed_rows(self,signature,label,values):
        # A failed source may be rebuilt while a previous handle is still
        # alive. Give each sealed document file its own identity; immutable
        # SQLite readers must never observe a subsequently modified file.
        return IndexedSequence(self.positions([signature,label,uuid.uuid4().hex],enumerate(values)))
