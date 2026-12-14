"""External message aggregates; sequences keep the original observation order."""
from ...corpus.projections import HOUR_SQL, TIMESTAMP_SQL, fact_rows, reply_facts
from ...corpus.snapshot import MessageSequence
from ...ingest.models import SenderRef
import json
from ...infra.performance import span
from contextlib import closing
from itertools import groupby,islice,chain

from ..artifacts import CURRENT_BUILD
from ..context import punct_count,_PARTICLES
from ..toolkit.meme_storage import working_database
from .frozen import freeze_pairs,freeze
from .message_buckets import seal_people
from .message_rows import seal_rows


def _native_projection(db, messages, key_of, store):
    """Read narrow frozen columns and calculate body features once per body."""
    table = 'scoped_messages' if messages.scope_column == 'scope_id' else 'dataset_messages'
    db.execute('ATTACH DATABASE ? AS corpus', (messages.path.resolve().as_uri() + '?mode=ro',))
    db.executescript("""CREATE TEMP TABLE message_senders(id INTEGER PRIMARY KEY,person TEXT);
        CREATE TABLE observed_bodies(id INTEGER PRIMARY KEY,original TEXT,trimmed TEXT,n INTEGER,
                                     punctuation INTEGER,particle TEXT);""")
    db.executemany('INSERT INTO message_senders VALUES(?,?)', (
        (ident, key_of(SenderRef(**json.loads(value))))
        for ident, value in db.execute('SELECT sender_id,value FROM corpus.senders')))

    def body_rows():
        source = db.execute(f"""SELECT b.body_id,b.original_text FROM (
                SELECT DISTINCT v.body_id FROM corpus.{table} d
                CROSS JOIN corpus.message_versions v ON v.mvid=d.mvid WHERE d.{messages.scope_column}=?
            ) ids CROSS JOIN corpus.message_bodies b ON b.body_id=ids.body_id""", (messages.scope_id,))
        for ident, text in source:
            body = text.strip()
            yield ident, text, body, len(text), punct_count(text), body[-1:] if body[-1:] in _PARTICLES else None

    db.executemany('INSERT INTO observed_bodies VALUES(?,?,?,?,?,?)', body_rows())
    store.check_space()
    db.execute(f"""INSERT INTO facts
        SELECT d.ordinal,nullif(s.person,''),{TIMESTAMP_SQL},{HOUR_SQL},b.n,b.n,b.punctuation,b.particle,
            v.image_count+v.sticker_count+v.face_count+v.market_face_count,
            v.forward_count,v.forward_count>0,v.forward_message_count,v.forward_unknown_count,
            v.has_link,NULL,NULL,NULL,b.id,v.image_count,s.person
        FROM corpus.{table} d CROSS JOIN corpus.message_versions v ON v.mvid=d.mvid
        CROSS JOIN corpus.messages m ON m.mid=v.mid
        CROSS JOIN observed_bodies b ON b.id=v.body_id
        CROSS JOIN message_senders s ON s.id=v.sender_id
        WHERE d.{messages.scope_column}=? ORDER BY d.ordinal""", (messages.scope_id,))
    db.commit()
    db.execute('DETACH DATABASE corpus')
    store.check_space()
    with closing(messages.id_positions()) as ids:
        def replies():
            for ordinal, message in reply_facts(messages, mentions=False):
                ref = ids.get(message.reply_to.message_id) if message.reply_to and message.reply_to.message_id else None
                if ref is not None and ref < ordinal:
                    yield ref, ordinal
        db.executemany('UPDATE facts SET reply_ref=? WHERE ordinal=?', replies())
    db.execute("""CREATE VIEW message_texts AS SELECT f.person,b.trimmed AS body FROM facts f
        CROSS JOIN observed_bodies b ON b.id=f.body_id""")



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
            links INTEGER,reply_person TEXT,reply_seconds REAL,reply_ref INTEGER,
            body_id INTEGER,images INTEGER,ord_person TEXT)''')
        longest, longest_by_person, end_ts, last_person, cached_bytes = None, {}, 0, None, 0
        native = isinstance(messages, MessageSequence)

        def track(rows):
            nonlocal longest, end_ts, last_person, cached_bytes
            for index, row in enumerate(rows):
                pid, ts, n, text, _ = row
                if longest is None or n > longest[2]:
                    longest = row
                last_person = pid
                end_ts = ts
                previous = longest_by_person.get(pid) if pid else None
                if pid and (previous is None or n > previous[0]):
                    if previous is not None:
                        cached_bytes -= previous[3]
                    size = 256 + 4 * len(text)
                    if cached_bytes + size <= 16 * 1024**2:
                        longest_by_person[pid] = n, index, row, size
                        cached_bytes += size
                    else:
                        longest_by_person[pid] = n, index, None, 0
                yield row

        def python_observations(ids):
            batch, bodies = [], []
            db.execute('CREATE TABLE message_texts(person TEXT, body TEXT NOT NULL)')
            insert_facts = 'INSERT INTO facts VALUES(' + ','.join('?' * 17) + ',NULL,NULL,NULL)'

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
            for index, message in enumerate(source):
                pid, ts, n, text, images = key_of(message.sender), message.timestamp_ms, message.char_count, message.text, message.image_count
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
                yield pid, ts, n, text, images
            if batch:
                flush()

        with span('message', 'observations'):
            if native:
                with span('message', 'native_projection'):
                    _native_projection(db, messages, key_of, store)
                best_ordinal, best_length, chronological = 0, -1, True
                with span('message', 'longest_rows'):
                    for ordinal, person, length, ts in db.execute('SELECT ordinal,ord_person,n,ts FROM facts ORDER BY ordinal'):
                        if ordinal % 4096 == 0 and store.should_stop():
                            raise InterruptedError()
                        if ordinal and ts < end_ts:
                            chronological = False
                        last_person, end_ts = person, ts
                        if length > best_length:
                            best_ordinal, best_length = ordinal, length
                        previous = longest_by_person.get(person) if person else None
                        if person and (previous is None or length > previous[0]):
                            longest_by_person[person] = length, ordinal, None, 0
                with span('message', 'seal_native_rows'):
                    rows = seal_rows(db, store, signature, len(messages), chronological)
                if rows:
                    longest = rows[best_ordinal]
            else:
                ids = messages.id_positions()
                try:
                    rows = rows_factory(track(python_observations(ids)))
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

        def vectors(sql):
            records = db.execute(sql)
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
        with span('message', 'hour_length_totals'):
            by_hour = {}
            def personal_hour_rows():
                records = db.execute('''SELECT person,hour,sum(n),count(*)
                    FROM facts GROUP BY person,hour ORDER BY person,hour''')
                for pid, group in groupby(records, lambda row: row[0]):
                    hours = {}
                    for _, hour, chars_in_hour, messages_in_hour in group:
                        chars_so_far, messages_so_far = by_hour.get(hour, (0, 0))
                        by_hour[hour] = (chars_so_far + chars_in_hour, messages_so_far + messages_in_hour)
                        if pid is not None:
                            hours[hour] = (chars_in_hour, messages_in_hour)
                    if pid is not None:
                        yield pid, hours
            personal_hour_length_totals = freeze_pairs(personal_hour_rows())
            hour_length_totals = freeze(by_hour)
        particles = {}
        def particle_rows():
            records = db.execute("""SELECT particle,person,count(*) FROM facts
                WHERE particle IS NOT NULL GROUP BY particle,person ORDER BY particle,person""")
            for particle, group in groupby(records, lambda row: row[0]):
                people = {}
                total = 0
                for _, person, count in group:
                    total += count
                    if person is not None:
                        people[person] = count
                particles[particle] = total
                if people:
                    yield particle, people
        with span('message', 'particles'):
            particle_people = freeze_pairs(particle_rows())
            particles = freeze(particles)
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
        return MessageDataset(rows,count,chars,length_counts,personal_lengths,hour_length_totals,personal_hour_length_totals,
            text_lengths,punctuation,particles,typing_gaps,reply_latency,other_gaps,chances,texts,personal_texts,
            longest,personal_longest,visual,second_people,minute_people,flags,particle_people)
