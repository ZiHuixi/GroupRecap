"""Bounded external aggregation of calendar facts for corpus-backed inputs."""
from collections import Counter
from itertools import groupby
from functools import lru_cache
import json

from ..artifacts import CURRENT_BUILD
from .frozen import freeze_pairs
from ..context import SHANGHAI_OFFSET_SECONDS,local_day,date_label,weekday_of
from ..toolkit.meme_storage import working_database


def _native_facts(db, messages, key_of):
    from ...corpus.projections import TIMESTAMP_SQL
    from ...ingest.models import SenderRef

    table, column = ('scoped_messages', 'scope_id') if messages.scope_column == 'scope_id' else (
        'dataset_messages', 'snapshot_id')
    db.execute('ATTACH DATABASE ? AS corpus', (messages.path.resolve().as_uri() + '?mode=ro',))
    db.execute('CREATE TEMP TABLE calendar_senders(id INTEGER PRIMARY KEY,person TEXT)')
    db.executemany('INSERT INTO calendar_senders VALUES(?,?)', (
        (ident, key_of(SenderRef(**json.loads(value))) or None)
        for ident, value in db.execute('SELECT sender_id,value FROM corpus.senders')
    ))
    db.create_function('python_length', 1, len, deterministic=True)
    # SQLite truncates integer division toward zero and stops text length at
    # embedded NUL. Match Python's floor division and full Unicode length.
    offset = SHANGHAI_OFFSET_SECONDS * 1000
    stamp = f"({TIMESTAMP_SQL})"
    db.execute(f'''INSERT INTO raw_calendar
        SELECT k.person,{stamp}/60000-({stamp}%60000<0),v.hour,
            ({stamp}+?2)/86400000-(({stamp}+?2)%86400000<0),
            CASE WHEN instr(b.original_text,char(0))>0 THEN python_length(b.original_text)
                 ELSE length(b.original_text) END,v.image_count,v.kind
        FROM corpus.{table} d CROSS JOIN corpus.message_versions v ON v.mvid=d.mvid
        CROSS JOIN corpus.messages m ON m.mid=v.mid
        CROSS JOIN corpus.message_bodies b ON b.body_id=v.body_id
        CROSS JOIN calendar_senders k ON k.id=v.sender_id WHERE d.{column}=?1''',
        (messages.scope_id, offset))
    db.commit()
    db.execute('DETACH DATABASE corpus')


def _python_facts(db, messages, key_of, store):
    batch = []
    for message in messages:
        batch.append((key_of(message.sender) or None, message.timestamp_ms//60000, int(message.hour),
                      local_day(message.timestamp_ms), message.char_count, message.image_count,
                      str(getattr(message.kind, 'value', message.kind))))
        if len(batch) >= 4096:
            db.executemany('INSERT INTO raw_calendar VALUES(?,?,?,?,?,?,?)', batch)
            batch.clear()
            db.commit()
            store.check_space()
    db.executemany('INSERT INTO raw_calendar VALUES(?,?,?,?,?,?,?)', batch)
    db.commit()


def build(messages,key_of):
    from .temporal import TemporalDataset
    store,_ = CURRENT_BUILD.get()
    with working_database() as db:
        db.set_progress_handler(lambda: 1 if store.should_stop() else 0,1000)
        from ...corpus.snapshot import MessageSequence
        from ...infra.performance import span
        db.execute('CREATE TABLE raw_calendar(person TEXT,minute INTEGER,hour INTEGER,day INTEGER,chars INTEGER,images INTEGER,kind TEXT)')
        with span('calendar', 'projection'):
            if isinstance(messages, MessageSequence):
                _native_facts(db, messages, key_of)
            else:
                _python_facts(db, messages, key_of, store)
        store.check_space()
        with span('calendar', 'rollups'):
            db.execute('''CREATE TABLE minute_facts AS
                SELECT person,minute,count(*) AS n FROM raw_calendar GROUP BY person,minute''')
            db.create_function('month_label', 1, lru_cache(maxsize=4096)(lambda day: date_label(day)[:7]),
                               deterministic=True)
            db.create_function('weekday_number', 1, weekday_of, deterministic=True)
            db.execute('''CREATE TABLE day_facts AS
                SELECT person,day,count(*) AS n,sum(chars) AS chars,
                       month_label(day) AS month,weekday_number(day) AS weekday
                FROM raw_calendar GROUP BY person,day''')
            db.execute('''CREATE TABLE hour_facts AS
                SELECT person,hour,kind,count(*) AS n,sum(images) AS images
                FROM raw_calendar GROUP BY person,hour,kind''')
            db.execute('DROP TABLE raw_calendar')
            db.commit()
            store.check_space()

        def aggregate(dimension,value='sum(n)',*,personal=False,convert=lambda x:x,source='day_facts'):
            columns = ('person,' if personal else '')+dimension
            where = ' WHERE person IS NOT NULL' if personal else ''
            rows = db.execute(f'SELECT {columns},{value} FROM {source}{where} GROUP BY {columns} ORDER BY {columns}')
            if not personal:
                return freeze_pairs((key,convert(item)) for key,item in rows)
            return freeze_pairs((key,{row[1]:convert(row[2]) for row in group})
                                for key,group in groupby(rows,lambda row:row[0]))

        def vector(dimension,size,*,personal=False):
            mapping = aggregate(dimension, personal=personal,
                                source='hour_facts' if dimension == 'hour' else 'day_facts')
            if personal:
                return freeze_pairs((key,tuple(counts.get(index,0) for index in range(size)))
                                    for key,counts in mapping.items())
            return tuple(mapping.get(index,0) for index in range(size))

        def details(personal=False):
            dims = ('person,' if personal else '')+'hour,kind'
            where = ' WHERE person IS NOT NULL' if personal else ''
            rows = db.execute(f'SELECT {dims},sum(n),sum(images),json_group_array(DISTINCT person) FROM hour_facts{where} GROUP BY {dims} ORDER BY {dims}')
            def hours(items):
                result = {}
                for hour,group in groupby(items,lambda row:row[-5]):
                    kinds,images,members = Counter(),0,set()
                    for row in group:
                        kinds[row[-4]] = row[-3]
                        images += row[-2]
                        members.update(key for key in json.loads(row[-1]) if key is not None)
                    result[hour] = dict(images=images,kinds=kinds,members=members)
                return result
            if personal:
                return freeze_pairs((key,hours(group)) for key,group in groupby(rows,lambda row:row[0]))
            return freeze_pairs(hours(rows).items())

        group_hour,person_hour = vector('hour',24),vector('hour',24,personal=True)
        group_day,person_day = aggregate('day'),aggregate('day',personal=True)
        people = freeze_pairs((day,frozenset(json.loads(value))) for day,value in db.execute(
            'SELECT day,json_group_array(DISTINCT person) FROM day_facts WHERE person IS NOT NULL GROUP BY day ORDER BY day'))
        group_month,person_month = aggregate('month'),aggregate('month',personal=True)
        group_weekday,person_weekday = vector('weekday',7),vector('weekday',7,personal=True)
        from .minute_counts import seal_minutes
        minute = seal_minutes(db, store, CURRENT_BUILD.get()[1])
        # The GROUP BY that created minute_facts already established uniqueness.
        person_minutes = db.execute('''SELECT person,minute,n FROM minute_facts
            WHERE person IS NOT NULL ORDER BY person,minute''')
        person_minute = freeze_pairs((person, {minute: n for _, minute, n in rows})
                                     for person, rows in groupby(person_minutes, lambda row: row[0]))
        day_chars = aggregate('day','sum(chars)')
        hour_details,person_hour_details = details(),details(True)
        return TemporalDataset(group_hour,person_hour,group_day,person_day,people,group_month,person_month,
            group_weekday,person_weekday,len(messages),minute,person_minute,
            day_chars,hour_details,person_hour_details)
