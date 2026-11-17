"""Bounded external aggregation of calendar facts for corpus-backed inputs."""
from collections import Counter
from itertools import groupby
import json

from ..artifacts import CURRENT_BUILD
from .frozen import freeze_pairs
from ..context import local_day,date_label,weekday_of
from ..toolkit.meme_storage import working_database


def build(messages,key_of):
    from .temporal import TemporalDataset
    store,_ = CURRENT_BUILD.get()
    with working_database() as db:
        db.set_progress_handler(lambda: 1 if store.should_stop() else 0,1000)
        db.execute('CREATE TABLE facts(person TEXT,minute INTEGER,hour INTEGER,day INTEGER,month TEXT,weekday INTEGER,chars INTEGER,images INTEGER,kind TEXT)')
        batch = []
        observations = (messages.calendar_rows() if hasattr(messages, 'calendar_rows') else
            ((m.sender,m.timestamp_ms,m.hour,m.char_count,m.image_count,
              str(getattr(m.kind,'value',m.kind))) for m in messages))
        for sender,stamp,hour,chars,images,kind in observations:
            day = local_day(stamp)
            batch.append((key_of(sender) or None,stamp//60000,int(hour),
                day,date_label(day)[:7],weekday_of(day),chars,images,kind))
            if len(batch)>=1024:
                db.executemany('INSERT INTO facts VALUES(?,?,?,?,?,?,?,?,?)',batch)
                batch.clear()
                db.commit()
                store.check_space()
        db.executemany('INSERT INTO facts VALUES(?,?,?,?,?,?,?,?,?)',batch)
        db.commit()

        def aggregate(dimension,value='count(*)',*,personal=False,convert=lambda x:x):
            columns = ('person,' if personal else '')+dimension
            where = ' WHERE person IS NOT NULL' if personal else ''
            rows = db.execute(f'SELECT {columns},{value} FROM facts{where} GROUP BY {columns} ORDER BY {columns}')
            if not personal:
                return freeze_pairs((key,convert(item)) for key,item in rows)
            return freeze_pairs((key,{row[1]:convert(row[2]) for row in group})
                                for key,group in groupby(rows,lambda row:row[0]))

        def vector(dimension,size,*,personal=False):
            mapping = aggregate(dimension,personal=personal)
            if personal:
                return freeze_pairs((key,tuple(counts.get(index,0) for index in range(size)))
                                    for key,counts in mapping.items())
            return tuple(mapping.get(index,0) for index in range(size))

        def hour_vectors(personal=False):
            dims = ('person,' if personal else '')+'month,hour'
            where = ' WHERE person IS NOT NULL' if personal else ''
            rows = db.execute(f'SELECT {dims},count(*) FROM facts{where} GROUP BY {dims} ORDER BY {dims}')
            def months(items):
                result = {}
                for month,group in groupby(items,lambda row:row[-3]):
                    counts = {row[-2]:row[-1] for row in group}
                    result[month] = tuple(counts.get(index,0) for index in range(24))
                return result
            if personal:
                return freeze_pairs((key,months(group)) for key,group in groupby(rows,lambda row:row[0]))
            return freeze_pairs(months(rows).items())

        def details(personal=False):
            dims = ('person,' if personal else '')+'hour,kind'
            where = ' WHERE person IS NOT NULL' if personal else ''
            rows = db.execute(f'SELECT {dims},count(*),sum(images),json_group_array(DISTINCT person) FROM facts{where} GROUP BY {dims} ORDER BY {dims}')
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
            'SELECT day,json_group_array(DISTINCT person) FROM facts WHERE person IS NOT NULL GROUP BY day ORDER BY day'))
        group_month,person_month = aggregate('month'),aggregate('month',personal=True)
        group_weekday,person_weekday = vector('weekday',7),vector('weekday',7,personal=True)
        minute,person_minute = aggregate('minute'),aggregate('minute',personal=True)
        month_hour,person_month_hour = hour_vectors(),hour_vectors(True)
        hours = lambda value:frozenset(map(int,value.split(',')))
        day_hour = aggregate('day','group_concat(DISTINCT hour)',convert=hours)
        person_day_hour = aggregate('day','group_concat(DISTINCT hour)',personal=True,convert=hours)
        day_chars = aggregate('day','sum(chars)')
        person_chars = freeze_pairs(db.execute('SELECT person,sum(chars) FROM facts WHERE person IS NOT NULL GROUP BY person ORDER BY person'))
        hour_details,person_hour_details = details(),details(True)
        return TemporalDataset(group_hour,person_hour,group_day,person_day,people,group_month,person_month,
            group_weekday,person_weekday,len(messages),minute,person_minute,month_hour,person_month_hour,
            day_hour,person_day_hour,day_chars,person_chars,hour_details,person_hour_details)
