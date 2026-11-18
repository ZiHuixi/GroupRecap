"""External message aggregates; sequences keep the original observation order."""
from ...corpus.projections import fact_rows
from ...infra.performance import span
from itertools import groupby,islice,chain

from ..artifacts import CURRENT_BUILD
from ..context import punct_count,_PARTICLES
from ..toolkit.meme_storage import working_database
from .frozen import freeze_pairs,freeze
from .message_buckets import seal_people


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
            n INTEGER,text_size INTEGER,punct INTEGER,particle TEXT,visual INTEGER,
            forwards INTEGER,forward_messages INTEGER,forward_contained INTEGER,forward_unknown INTEGER,
            links INTEGER,reply_person TEXT,reply_seconds REAL,reply_ref INTEGER)''')
        # Most passes only read scalar metadata. Store bodies separately so
        # every numeric sort and full scan can use the narrower facts table.
        db.execute('CREATE TABLE message_texts(person TEXT, body TEXT NOT NULL)')
        insert_facts = 'INSERT INTO facts VALUES(' + ','.join('?' * 17) + ')'
        ids = messages.id_positions()
        longest, longest_by_person, end_ts, last_person, cached_bytes = None, {}, 0, None, 0
        def observations():
            nonlocal longest, end_ts, last_person, cached_bytes
            batch, bodies = [], []

            def flush():
                db.executemany(insert_facts, batch)
                db.executemany('INSERT INTO message_texts VALUES(?,?)', bodies)
                batch.clear()
                bodies.clear()
                db.commit()
                store.check_space()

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
                last_person = pid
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
                bodies.append((pid or None, body))
                batch.append((index,pid or None,ts,message.hour,n,len(text),punct_count(text),
                    body[-1] if body and body[-1] in _PARTICLES else None,
                    images+message.sticker_count+message.face_count+message.market_face_count,
                    message.forward_count,int(message.forward_count>0),message.forward_message_count,
                    message.forward_unknown_count,int(bool(message.has_link)),None,None,
                    ref if ref is not None and ref<index else None))
                if len(batch)>=1024:
                    flush()
                yield row
            if batch:
                flush()
        try:
            with span('message', 'observations'):
                rows = rows_factory(observations())
        finally:
            ids.close()
        # Resolve targets in the compact integer-indexed table. Reading every
        # target from a paged observation artifact repeatedly decoded pages.
        db.execute('''UPDATE facts AS reply SET reply_person=target.person,
            reply_seconds=(reply.ts-target.ts)/1000.0 FROM facts AS target
            WHERE target.ordinal=reply.reply_ref AND target.person IS NOT NULL
            AND reply.ts-target.ts BETWEEN 0 AND 86400000''')

        def mapping(dims,value='count(*)',where='',*,nested=False,table='facts'):
            sql = f'SELECT {dims},{value} FROM {table}'+(' WHERE '+where if where else '')+f' GROUP BY {dims} ORDER BY {dims}'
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
        flag_names = ('forwards','forward_messages','forward_contained','forward_unknown','links')
        columns = ('n','text_size','punct','visual',*flag_names)
        aliases = ','.join(f'sum({column}) AS {column}' for column in columns)
        with span('message', 'personal_totals'):
            db.execute(f'''CREATE TEMP TABLE personal_totals AS
                SELECT person,count(*) AS messages,{aliases} FROM facts
                WHERE {personal} GROUP BY person ORDER BY person''')
        count, chars, text_lengths, punctuation, visual, *flag_values = (
            freeze_pairs(db.execute(f'SELECT person,{column} FROM personal_totals ORDER BY person'))
            for column in ('messages',*columns))
        flags = freeze(dict(zip(flag_names,flag_values)))
        db.execute('DROP TABLE personal_totals')
        length_counts = {}
        def personal_length_rows():
            records = db.execute('SELECT person,n,count(*) FROM facts GROUP BY person,n ORDER BY person,n')
            for pid, group in groupby(records, lambda row: row[0]):
                lengths = {}
                for _, length, total in group:
                    length_counts[length] = length_counts.get(length, 0) + total
                    if pid is not None:
                        lengths[length] = total
                if pid is not None:
                    yield pid, lengths
        personal_lengths = freeze_pairs(personal_length_rows())
        length_counts = freeze_pairs(sorted(length_counts.items()))
        hour_lengths = vectors('SELECT hour,n FROM facts ORDER BY hour,ordinal')
        personal_hour_lengths = vectors('SELECT person,hour,n FROM facts WHERE '+personal+' ORDER BY person,hour,ordinal',True)
        particles = mapping('particle',where='particle IS NOT NULL')
        typing_gaps = vectors('''SELECT person,(ts-prev)/1000.0 FROM
            (SELECT person,ordinal,ts,lag(ts) OVER(PARTITION BY person ORDER BY ordinal) prev
             FROM facts WHERE person IS NOT NULL)
            WHERE prev IS NOT NULL AND ts-prev BETWEEN 0 AND 3600000 ORDER BY person,ordinal''')
        reply_latency = vectors('SELECT reply_person,reply_seconds FROM facts WHERE reply_person IS NOT NULL ORDER BY reply_person,ordinal')
        # The latest two distinct senders suffice to identify the nearest later
        # different sender, including unknown senders. Keep only the result on disk.
        with span('message', 'other_gaps'):
            db.execute('CREATE TABLE gaps(person TEXT,ordinal INTEGER,seconds REAL)')
            def gaps():
                first, second = None, None
                last_ordinal = len(rows)-1
                for ordinal, person, ts in db.execute('SELECT ordinal,person,ts FROM facts ORDER BY ordinal DESC'):
                    target = first if first is not None and first[0] != person else second
                    if ordinal < last_ordinal and person is not None:
                        yield person, ordinal, (target[1]-ts)/1000 if target else -(end_ts-ts)/1000-1
                    if first is None or first[0] != person:
                        second = first
                    first = person, ts
            pending = iter(gaps())
            while batch := list(islice(pending, 4096)):
                if store.should_stop():
                    raise InterruptedError()
                db.executemany('INSERT INTO gaps VALUES(?,?,?)', batch)
                db.commit()
                store.check_space()
            other_gaps = vectors('SELECT person,seconds FROM gaps ORDER BY person,ordinal DESC')
        # Chances count personal messages except the final observation. Reuse
        # the already aggregated total instead of grouping the full table again.
        final_person = last_person if len(rows) else None
        chances = freeze_pairs((pid, total - int(pid == final_person))
            for pid, total in count.items() if total > int(pid == final_person))
        with span('message', 'text_totals'):
            texts = mapping('body',where="body<>''",table='message_texts')
            personal_texts = mapping('person,body',where=personal,nested=True,table='message_texts')
        personal_longest = freeze_pairs((pid, row if row is not None else rows[index])
            for pid, (_, index, row, _) in sorted(longest_by_person.items()))
        with span('message', 'participant_buckets'):
            second_people, minute_people = seal_people(db, store, signature)
        return MessageDataset(rows,count,chars,length_counts,personal_lengths,hour_lengths,personal_hour_lengths,
            text_lengths,punctuation,particles,typing_gaps,reply_latency,other_gaps,chances,texts,personal_texts,
            longest,personal_longest,visual,second_people,minute_people,flags)
