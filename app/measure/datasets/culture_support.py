"""Bounded, disposable SQL observations for exact expression reconciliation."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3
import tempfile

from ..artifacts import CURRENT_BUILD


def check_work(index=0):
    if index % 256:
        return
    build = CURRENT_BUILD.get()
    if build:
        if build[0].should_stop():
            raise InterruptedError()
        build[0].check_space()


@contextmanager
def observation_db():
    """Keep full observations on disk; remove them on any exit path."""
    build = CURRENT_BUILD.get()
    check_work()
    directory = build[0].root if build else None
    # Keep the file directly in the artifact root so check_space accounts for
    # its growth. Close this handle before SQLite opens it on Windows.
    with tempfile.NamedTemporaryFile(prefix='culture-', suffix='.tmp.sqlite3',
            dir=directory, delete=False) as file:
        path = Path(file.name)
    db = None
    try:
        db = sqlite3.connect(path)
        db.executescript('''PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
            PRAGMA cache_size=-4096; PRAGMA temp_store=FILE;''')
        if build:
            db.set_progress_handler(lambda: int(build[0].should_stop()), 4096)
        yield db
        check_work()
    except sqlite3.OperationalError:
        if build and build[0].should_stop():
            raise InterruptedError() from None
        raise
    finally:
        try:
            if db is not None:
                db.close()
        finally:
            path.unlink(missing_ok=True)
