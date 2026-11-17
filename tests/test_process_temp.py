import os
import sqlite3
import tempfile

from app.infra.process_temp import configure_temp_directory


def test_worker_temp_is_inside_data_root_and_sqlite_spills_without_os_temp(tmp_path,monkeypatch):
    for key in ('TMP','TEMP','SQLITE_TMPDIR'):
        monkeypatch.setenv(key,str(tmp_path/'missing'))
    monkeypatch.setattr(tempfile,'tempdir',None)
    directory=configure_temp_directory(tmp_path/'data','worker')
    assert directory==tmp_path/'data'/'cache'/'worker-temp'
    assert all(os.environ[key]==str(directory) for key in ('TMP','TEMP','SQLITE_TMPDIR'))
    assert tempfile.gettempdir()==str(directory)
    with tempfile.TemporaryFile() as temporary:
        temporary.write(b'synthetic')
    with sqlite3.connect(tmp_path/'data'/'probe.sqlite3') as db:
        db.executescript('PRAGMA cache_size=-256; PRAGMA temp_store=FILE; CREATE TABLE rows(value);')
        db.executemany('INSERT INTO rows VALUES(?)',((b'x'*2048,) for _ in range(2000)))
        db.execute('INSERT INTO rows SELECT value FROM rows')
        assert db.execute('SELECT count(*) FROM rows').fetchone()[0]==4000
