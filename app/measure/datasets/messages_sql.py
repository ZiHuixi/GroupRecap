"""External message aggregates; sequences keep the original observation order."""
from ...corpus.projections import fact_rows
from itertools import groupby,islice,chain
import json

from ..artifacts import CURRENT_BUILD
from ..context import punct_count,_PARTICLES
from ..toolkit.meme_storage import working_database
from .frozen import freeze_pairs,freeze


def build(messages,key_of,*,rows_factory=tuple):
    from .messages import MessageDataset
    store,signature = CURRENT_BUILD.get()
    def sequence(items):
        items = iter(items)
        head = list(islice(items,4097))
        if len(head)<=4096:
            return tuple(head)
        store.freeze_counter += 1
        return store.rows(signature,'message-vector-'+str(store.freeze_counter),chain(head,items),force=True)
    with working_database() as db:
        db.set_progress_handler(lambda: 1 if store.should_stop() else 0,1000)
        db.execute('''CREATE TABLE facts(ordinal INTEGER PRIMARY KEY,person TEXT,ts INTEGER,hour INTEGER,
            n INTEGER,body TEXT,text_size INTEGER,punct INTEGER,particle TEXT,visual INTEGER,
            forwards INTEGER,forward_messages INTEGER,forward_contained INTEGER,forward_unknown INTEGER,
            links INTEGER,reply_person TEXT,reply_seconds REAL,reply_ref INTEGER)''')
        ids = messages.id_positions()
        longest, longest_by_person, end_ts, cached_bytes = None, {}, 0, 0
        def observations():
            nonlocal longest, end_ts, cached_bytes
            batch = []
            source = fact_rows(messages, ('sender', 'timestamp_ms', 'char_count', 'text',
                'image_count', 'reply_to', 'hour', 'sticker_count', 'face_count',
                'market_face_count', 'forward_count', 'forward_message_count',
                'forward_unknown_count', 'has_link'))
            for index,message in enumerate(source):
                row = (key_of(message.sender),message.timestamp_ms,message.char_count,
                       message.text,message.image_count)
                pid,ts,n,text,images = row
                if longest is None or n > longest[2]:
                    longest = row
                previous = longest_by_person.get(pid) if pid else None
                if pid and (previous is None or n > previous[0]):
                    if previous is not None:
                        cached_bytes -= previous[3]
                    size = 256 + 4 * len(text)
                    # A group can contain many long posts. Keep only the
                    # position for a winner whose payload exceeds the budget.
                    if cached_bytes + size <= 16 * 1024**2:
                        longest_by_person[pid] = n, index, row, size
                        cached_bytes += size
                    else:
                        longest_by_person[pid] = n, index, None, 0
                end_ts = ts
                body = text.strip()
                reply = message.reply_to
                ref = ids.get(reply.message_id) if reply and reply.message_id else None
                batch.append((index,pid or None,ts,message.hour,n,body,len(text),punct_count(text),
                    body[-1] if body and body[-1] in _PARTICLES else None,
                    images+message.sticker_count+message.face_count+message.market_face_count,
                    message.forward_count,int(message.forward_count>0),message.forward_message_count,
                    message.forward_unknown_count,int(bool(message.has_link)),None,None,
                    ref if ref is not None and ref<index else None))
                if len(batch)>=1024:
                    db.executemany('INSERT INTO facts VALUES('+','.join('?'*18)+')',batch)
                    batch.clear()
                    db.commit()
                    store.check_space()
                yield row
            db.executemany('INSERT INTO facts VALUES('+','.join('?'*18)+')',batch)
            db.commit()
        try:
            rows = rows_factory(observations())
        finally:
            ids.close()
        # Resolve targets in the compact integer-indexed table. Reading every
        # target from a paged observation artifact repeatedly decoded pages.
        db.execute('''UPDATE facts AS reply SET reply_person=target.person,
            reply_seconds=(reply.ts-target.ts)/1000.0 FROM facts AS target
            WHERE target.ordinal=reply.reply_ref AND target.person IS NOT NULL
            AND reply.ts-target.ts BETWEEN 0 AND 86400000''')

        def mapping(dims,value='count(*)',where='',*,nested=False):
            sql = f'SELECT {dims},{value} FROM facts'+(' WHERE '+where if where else '')+f' GROUP BY {dims} ORDER BY {dims}'
            records = db.execute(sql)
            if nested:
                return freeze_pairs((key,{row[1]:row[2] for row in group})
                                    for key,group in groupby(records,lambda row:row[0]))
            return freeze_pairs(records)

        def vectors(sql,nested=False):
            records = db.execute(sql)
            if nested:
                return freeze_pairs((key,{hour:sequence(row[2] for row in values)
                    for hour,values in groupby(group,lambda row:row[1])})
                    for key,group in groupby(records,lambda row:row[0]))
            return freeze_pairs((key,sequence(row[1] for row in group))
                                for key,group in groupby(records,lambda row:row[0]))

        personal = 'person IS NOT NULL'
        count,chars = mapping('person',where=personal),mapping('person','sum(n)',personal)
        length_counts = mapping('n')
        personal_lengths = mapping('person,n',where=personal,nested=True)
        hour_lengths = vectors('SELECT hour,n FROM facts ORDER BY hour,ordinal')
        personal_hour_lengths = vectors('SELECT person,hour,n FROM facts WHERE '+personal+' ORDER BY person,hour,ordinal',True)
        text_lengths = mapping('person','sum(text_size)',personal)
        punctuation = mapping('person','sum(punct)',personal)
        particles = mapping('particle',where='particle IS NOT NULL')
        typing_gaps = vectors('''SELECT person,(ts-prev)/1000.0 FROM
            (SELECT person,ordinal,ts,lag(ts) OVER(PARTITION BY person ORDER BY ordinal) prev
             FROM facts WHERE person IS NOT NULL)
            WHERE prev IS NOT NULL AND ts-prev BETWEEN 0 AND 3600000 ORDER BY person,ordinal''')
        reply_latency = vectors('SELECT reply_person,reply_seconds FROM facts WHERE reply_person IS NOT NULL ORDER BY reply_person,ordinal')
        # A consecutive sender run ends immediately before the nearest later
        # different sender, including unknown senders. Reproduce the old reverse
        # observation order and its negative encoding for a run reaching the tail.
        db.execute('''CREATE TABLE runs AS SELECT ordinal,person,ts,
            sum(changed) OVER(ORDER BY ordinal) run FROM
            (SELECT ordinal,person,ts,CASE WHEN person IS lag(person) OVER(ORDER BY ordinal)
             THEN 0 ELSE 1 END changed FROM facts)''')
        db.execute('CREATE INDEX run_number ON runs(run,ordinal)')
        db.execute('''CREATE TABLE boundaries AS SELECT run,lead(start_ts) OVER(ORDER BY run) next_ts FROM
            (SELECT run,ts start_ts FROM runs GROUP BY run HAVING ordinal=min(ordinal))''')
        db.execute('CREATE UNIQUE INDEX boundary_number ON boundaries(run)')
        other_gaps = vectors(f'''SELECT r.person,CASE WHEN b.next_ts IS NULL
            THEN -({int(end_ts)}-r.ts)/1000.0-1 ELSE (b.next_ts-r.ts)/1000.0 END
            FROM runs r JOIN boundaries b ON b.run=r.run WHERE r.person IS NOT NULL
            AND r.ordinal<{len(rows)-1} ORDER BY r.person,r.ordinal DESC''')
        chances = mapping('person',where=personal+f' AND ordinal<{len(rows)-1}')
        texts = mapping('body',where="body<>''")
        personal_texts = mapping('person,body',where=personal,nested=True)
        personal_longest = freeze_pairs((pid, row if row is not None else rows[index])
            for pid, (_, index, row, _) in sorted(longest_by_person.items()))
        visual = mapping('person','sum(visual)',personal)
        second_people = freeze_pairs((second,frozenset(json.loads(people))) for second,people in
            db.execute('SELECT ts/1000,json_group_array(DISTINCT person) FROM facts WHERE person IS NOT NULL GROUP BY ts/1000 ORDER BY ts/1000'))
        minute_people = freeze_pairs((minute,frozenset(json.loads(people))) for minute,people in
            db.execute('SELECT ts/60000,json_group_array(DISTINCT person) FROM facts WHERE person IS NOT NULL GROUP BY ts/60000 ORDER BY ts/60000'))
        flags = freeze({name:mapping('person','sum('+name+')',personal) for name in
            ('forwards','forward_messages','forward_contained','forward_unknown','links')})
        return MessageDataset(rows,count,chars,length_counts,personal_lengths,hour_lengths,personal_hour_lengths,
            text_lengths,punctuation,particles,typing_gaps,reply_latency,other_gaps,chances,texts,personal_texts,
            longest,personal_longest,visual,second_people,minute_people,flags)
