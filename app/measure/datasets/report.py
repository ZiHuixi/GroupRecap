"""Export-wide quality observations and report-scoped metadata, collected once."""

from collections import Counter
from contextlib import ExitStack, closing
from dataclasses import dataclass
import json
import sqlite3

from ...corpus.projections import TIMESTAMP_SQL, fact_rows, projected_facts
from ...corpus.snapshot import MessageSequence
from ...ingest.models import SenderRef
from ..artifacts import CURRENT_BUILD, close_after_build, spooled
from ..context import SHANGHAI_OFFSET_SECONDS, local_day
from .frozen import freeze


@dataclass(frozen=True, slots=True)
class ReportDataset:
    raw: object
    selected: object
    chat: object
    meta: object
    identity: object
    filters: object
    resources: object
    source_bytes: int

    @classmethod
    @spooled
    def build(cls, export, identity, messages, stats, resources):
        source = export.messages
        build = CURRENT_BUILD.get()
        if build and isinstance(source, MessageSequence):
            observations = _native_observations(source, build[0])
        else:
            observations = _raw_observations(source)
        if build and isinstance(messages, MessageSequence):
            selected = _native_selected(messages, identity, build[0])
        else:
            selected = _selected(messages, identity)
        chat = getattr(export, "chat_info", None)
        meta = getattr(export, "meta", None)
        chat_data = (
            None
            if chat is None
            else dict(
                name=chat.name or "-",
                group_id=str(
                    getattr(chat, "group_id", "")
                    or (getattr(chat, "raw", None) or {}).get("peerUid")
                    or "-"
                ),
                members=int(getattr(chat, "member_count", 0) or 0),
            )
        )
        meta_data = (
            {}
            if meta is None
            else {k: getattr(meta, k, "") for k in ("exporter", "qce_version", "exported_at")}
        )
        identity_data = dict(
            senders=len(identity.senders),
            multi_card=len(identity.raw_multi_card_uins),
            merged=len(identity.merged_keys),
            renamed=len(identity.renamed_nicknames),
            null_uin=int(identity.null_uin_messages or 0),
            backfilled=int(identity.name_backfilled or 0),
            no_identity=int(identity.no_identity_messages or 0),
        )
        return cls(
            freeze(observations),
            freeze(selected),
            freeze(chat_data),
            freeze(meta_data),
            freeze(identity_data),
            freeze(stats.as_dict()),
            freeze(
                {
                    kind: dict(count=n, bytes=resources.kind_bytes.get(kind, 0))
                    for kind, n in resources.kind_counts.items()
                }
            ),
            int(getattr(export, "source_bytes", 0) or 0),
        )


_MISSING_FIELDS = ("无 QQ 号", "无群名片", "无昵称", "无消息 ID", "无文本")


def _scope_table(messages):
    return 'scoped_messages' if messages.scope_column == 'scope_id' else 'dataset_messages'


def _corpus_reader(messages, store):
    db = sqlite3.connect(messages.path.resolve().as_uri() + '?mode=ro', uri=True)
    db.execute('PRAGMA temp_store=FILE')
    db.set_progress_handler(store.should_stop, 1000)
    return closing(db)


def _native_observations(messages, store):
    with _corpus_reader(messages, store) as db:
        if db.execute("SELECT 1 FROM corpus_meta WHERE key='qce_header'").fetchone():
            # Imported sequence numbers and message IDs retain their original strings.
            return _raw_observations(messages)
        db.create_function('is_blank', 1, lambda text: not text.strip(), deterministic=True)
        table = _scope_table(messages)
        sums = db.execute(f"""SELECT
            count(CASE WHEN m.seq>=0 THEN 1 END),
            count(DISTINCT CASE WHEN m.seq>=0 THEN m.seq END),
            min(CASE WHEN m.seq>=0 THEN m.seq END),max(CASE WHEN m.seq>=0 THEN m.seq END),
            count(CASE WHEN coalesce(json_extract(s.value,'$.uin'),'')='' THEN 1 END),
            count(CASE WHEN coalesce(json_extract(s.value,'$.group_card'),'')='' THEN 1 END),
            count(CASE WHEN coalesce(json_extract(s.value,'$.nickname'),'')='' THEN 1 END),
            count(CASE WHEN m.id='' THEN 1 END),count(CASE WHEN b.original_text='' THEN 1 END),
            count(CASE WHEN v.is_system THEN 1 END),
            count(CASE WHEN NOT v.is_system AND NOT v.is_recalled AND v.kind='text'
                AND is_blank(b.original_text) THEN 1 END),
            count(CASE WHEN v.kind='card' THEN 1 END),
            count(CASE WHEN v.kind='card' AND (v.card_title<>'' OR v.card_url<>'') THEN 1 END)
            FROM {table} d CROSS JOIN message_versions v ON v.mvid=d.mvid
            CROSS JOIN messages m ON m.mid=v.mid CROSS JOIN senders s ON s.sender_id=v.sender_id
            CROSS JOIN message_bodies b ON b.body_id=v.body_id WHERE d.{messages.scope_column}=?""",
            (messages.scope_id,)).fetchone()
        store.check_space()
    valid, distinct, low, high, *counts = sums
    total = len(messages)
    missing, (systems, blank, cards, parsed) = counts[:5], counts[5:]
    raw = Counter(total=total, no_seq=total - valid)
    if total:
        raw['systems'] = systems
    if blank:
        raw['empty_text'] = blank
    if cards:
        raw.update(cards=cards, parsed_cards=parsed)
    with closing(messages.id_positions()) as ids:
        def has_id(message_id):
            return ids.get(message_id) is not None

        for row in projected_facts(messages, ('reply_to', 'resources'), predicate=(
            "json_type(v.detail,'$.reply_to')='object' OR json_array_length(v.detail,'$.resources')>0")):
            _quality_details(raw, row, has_id)
    return dict(raw, fields=dict(zip(_MISSING_FIELDS, missing)), seq_low=low, seq_high=high,
                distinct_seqs=distinct, valid_seqs=valid)


def _native_selected(messages, identity, store):
    with _corpus_reader(messages, store) as db:
        db.create_function('python_length', 1, len, deterministic=True)
        sender_keys = {sender: identity.key_of(SenderRef(**json.loads(value)))
                       for sender, value in db.execute('SELECT sender_id,value FROM senders')}
        table = _scope_table(messages)
        offset = SHANGHAI_OFFSET_SECONDS * 1000
        stamp = f'({TIMESTAMP_SQL}+?2)'
        days, participants, chars = Counter(), set(), 0
        for day, sender, count, characters in db.execute(f"""SELECT
            {stamp}/86400000-({stamp}%86400000<0) AS day,v.sender_id,count(*),
            sum(CASE WHEN instr(b.original_text,char(0))>0 THEN python_length(b.original_text)
                ELSE length(b.original_text) END)
            FROM {table} d CROSS JOIN message_versions v ON v.mvid=d.mvid
            CROSS JOIN messages m ON m.mid=v.mid CROSS JOIN message_bodies b ON b.body_id=v.body_id
            WHERE d.{messages.scope_column}=?1 GROUP BY day,v.sender_id""", (messages.scope_id, offset)):
            days[day] += count
            participants.add(sender_keys[sender])
            chars += characters
    participants.discard('')
    return dict(total=len(messages), chars=chars, people=len(participants), days=days)


def _quality_details(raw, message, has_id):
    if message.reply_to is not None:
        raw['replies'] += 1
        message_id = message.reply_to.message_id
        raw['dangling'] += not message_id or not has_id(message_id)
    for resource in message.resources:
        if resource.kind in ('audio', 'video'):
            raw['durations'] += 1
            raw['zero_duration'] += not getattr(resource, 'duration', None)
        if resource.kind == 'video':
            raw['videos'] += 1
            raw['zero_video'] += not getattr(resource, 'duration', None)


def _raw_observations(messages):
    seqs = set()
    valid_seq = 0
    external = CURRENT_BUILD.get() and hasattr(messages, 'id_positions')
    if external:
        from ..toolkit.meme_storage import working_database
        stack = close_after_build(ExitStack())
        sequence_db = stack.enter_context(working_database())
        sequence_db.execute('CREATE TABLE sequences(value TEXT PRIMARY KEY) WITHOUT ROWID')
        ids = close_after_build(messages.id_positions())
        has_id = lambda message_id: ids.get(message_id) is not None
    else:
        has_id = {m.message_id for m in messages if m.message_id}.__contains__
    seq_low, seq_high = None, None
    raw = Counter(total=len(messages))
    fields = Counter({k: 0 for k in _MISSING_FIELDS})
    for position, m in enumerate(fact_rows(messages, ('seq', 'sender', 'message_id', 'text', 'is_system', 'is_recalled', 'kind', 'reply_to', 'card_title', 'card_url', 'resources'))):
        if external and position % 256 == 0:
            CURRENT_BUILD.get()[0].check_space()
        if m.seq and str(m.seq).isdigit():
            sequence = int(m.seq)
            if external:
                sequence_db.execute('INSERT OR IGNORE INTO sequences VALUES(?)', (str(sequence),))
            else:
                seqs.add(sequence)
            seq_low = sequence if seq_low is None else min(seq_low, sequence)
            seq_high = sequence if seq_high is None else max(seq_high, sequence)
            valid_seq += 1
        for label, missing in zip(
            fields,
            (
                not m.sender.uin,
                not m.sender.group_card,
                not m.sender.nickname,
                not m.message_id,
                not m.text,
            ),
        ):
            fields[label] += missing
        raw["systems"] += m.is_system
        if (
            not m.is_system
            and not m.is_recalled
            and str(getattr(m.kind, "value", m.kind)) == "text"
            and not m.text.strip()
        ):
            raw["empty_text"] += 1
        if str(getattr(m.kind, "value", m.kind)) == "card":
            raw["cards"] += 1
            raw["parsed_cards"] += bool(m.card_title or m.card_url)
        _quality_details(raw, m, has_id)
    raw["no_seq"] = len(messages) - valid_seq
    return dict(
        raw,
        fields=fields,
        seq_low=seq_low,
        seq_high=seq_high,
        distinct_seqs=sequence_db.execute('SELECT count(*) FROM sequences').fetchone()[0] if external else len(seqs),
        valid_seqs=valid_seq,
    )


def _selected(messages, identity):
    day, people, chars = Counter(), set(), 0
    for message in fact_rows(messages, ('timestamp_ms', 'sender', 'char_count')):
        day[local_day(message.timestamp_ms)] += 1
        people.add(identity.key_of(message.sender))
        chars += message.char_count
    people.discard("")
    return dict(
        total=len(messages),
        chars=chars,
        people=len(people),
        days=day,
    )
