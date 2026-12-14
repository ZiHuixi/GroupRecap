"""Clock parity across providers and persisted pre-1.1.3 WeChat snapshots."""
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import sqlite3

from app.corpus.identity import identity_index
from app.corpus.projections import HOUR_SQL
from app.corpus.snapshot import open_export
from app.declare.analysis import fingerprint
from app.ingest.models import hour_from_ms
from app.ingest.napcat import NativeParser
from app.measure.analysis import AnalysisSession
from app.measure.artifacts import close_readers
from app.wechat import archive, projection
from app.wechat.source import load
from tests.test_wechat_client import GROUP_ID, TABLE, _plaintext_database


BEIJING = timezone(timedelta(hours=8))


def test_qq_and_sql_hours_match_local_clock():
    parser = NativeParser([])
    with closing(sqlite3.connect(':memory:')) as db:
        for seconds in [-86401, -28801, -28800, -1, 0, 57599, 57600, 1767196799, 1767196800]:
            epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
            expected = (epoch + timedelta(seconds=seconds)).astimezone(BEIJING).hour
            assert db.execute(f'SELECT {HOUR_SQL} FROM (SELECT ? AS ts) m', (seconds,)).fetchone()[0] == expected
            if seconds > 0:
                raw = dict(msgTime=str(seconds), msgId='1', msgSeq='1', elements=[])
                message = parser.normalize(raw, 0)
                assert message.timestamp_ms == seconds * 1000
                assert message.hour == expected


def test_wechat_hours_recover_from_frozen_snapshot_and_reimport(tmp_path, monkeypatch):
    # Every hour plus extra messages around midnight and the old 1000-hour boundary.
    start = datetime(2025, 12, 31, 23, 59, 59, tzinfo=BEIJING)
    times = [start] + [start + timedelta(seconds=1, hours=h) for h in range(24)]
    times += [datetime(2026, 11, 1, h, 30, tzinfo=BEIJING) for h in (9, 14, 20, 20)]
    times += [datetime(2026, 12, 4, 23, 59, 59, tzinfo=BEIJING), datetime(2026, 12, 5, tzinfo=BEIJING)]
    seconds = [int(dt.timestamp()) for dt in times]
    expected = [dt.hour for dt in times]
    counts = Counter(expected)
    bins = [counts[h] for h in range(24)]

    shard = tmp_path / 'message_0.db'
    _plaintext_database(shard, rows=len(times))
    with closing(sqlite3.connect(shard)) as db, db:
        db.executemany(f'UPDATE "{TABLE}" SET create_time=? WHERE local_id=?',
                       ((ts, i) for i, ts in enumerate(seconds, 1)))
    manifest = tmp_path / 'manifest.json'
    manifest.write_text(json.dumps(dict(
        format='grouprecap-wechat-sqlite-v1', archiveKey='clock-test', wechatVersion='4.2.0.53',
        observedAt='2026-12-10T12:00:00+08:00', groups=[dict(id=GROUP_ID, name='clock')],
        shards=[dict(id='message-0', path=shard.name)])), encoding='utf-8')
    snapshot = load(manifest)
    args = snapshot, snapshot.group(GROUP_ID), seconds[0], seconds[-1]
    preview = archive.preview(*args)
    root = tmp_path / 'archive'

    def ingest():
        dataset = archive.acquire(root, *args, preview)['dataset']
        return open_export(root, dataset)

    def stored_hours(export):
        with closing(sqlite3.connect(export.messages.path)) as db:
            return [row[0] for row in db.execute(
                'SELECT v.hour FROM dataset_messages d JOIN message_versions v USING(mvid) '
                'WHERE d.snapshot_id=? ORDER BY d.ordinal', (export.messages.scope_id,))]

    with monkeypatch.context() as legacy:
        legacy.setattr(archive, 'PROJECTION_REVISION', 5)
        legacy.setattr(projection, 'hour_from_ms', lambda ms: hour_from_ms(ms // 1000))
        old = ingest()
    wrong = [hour_from_ms(ts) for ts in seconds]
    assert stored_hours(old) == wrong != expected
    assert [(m.timestamp_ms, m.hour) for m in old.messages] == list(zip([ts * 1000 for ts in seconds], expected))
    assert [row.hour for row in old.messages.fact_rows(('hour',))] == expected

    try:
        session = AnalysisSession(old, identity_index(old), fingerprint(old.meta.raw['dataset']))
        result = session.run('clock', item_ids=['time.hour'])
        assert not session.engine.errors
        output = result['measures']['time.hour']
        assert [row['v'] for row in output['main']['rows'].values()] == bins
        assert next(iter(output['personal']['rows'].values()))['x']['bins'] == bins
        facts, _ = session.preprocessing.graph.resolve(
            ('message_facts', 'member_facts'), result['params']['time.hour'], session._calculation_input())
        assert list(next(iter(facts['member_facts'].people.values()))['hours']) == bins
        lengths = facts['message_facts'].hour_length_totals
        assert [lengths[h][1] for h in range(24)] == bins
    finally:
        close_readers()

    current = ingest()
    assert stored_hours(current) == expected
    assert stored_hours(old) == wrong
