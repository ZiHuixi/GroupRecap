"""Keep application OS/SQLite spill files inside the process's data directory."""
import os
from pathlib import Path
import tempfile


def configure_temp_directory(data_root,role):
    """Run at process entry, before any database, request thread or pool opens.

    SQLite's Windows temporary-file path follows TMP, independently of Python's
    tempfile fallback. A writable Python fallback therefore cannot fix SQLite
    when the user's OS temp directory is unavailable. Child processes inherit
    these process-local variables and use bounded file-backed spill as before.
    """
    if role not in ('server','worker'):
        raise ValueError('Unknown temporary directory owner')
    directory = Path(data_root).resolve()/'cache'/(role+'-temp')
    directory.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryFile(dir=directory):
        pass
    value = str(directory)
    for key in ('TMP','TEMP','SQLITE_TMPDIR'):
        os.environ[key] = value
    tempfile.tempdir = value
    return directory
