"""Export-wide quality observations and report-scoped metadata, collected once."""

from collections import Counter
from ...corpus.projections import fact_rows
from dataclasses import dataclass
from .frozen import freeze
from ..artifacts import spooled, CURRENT_BUILD, close_after_build
from contextlib import ExitStack
from ..context import local_day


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
        seqs = set()
        valid_seq = 0
        external = CURRENT_BUILD.get() and hasattr(export.messages, 'id_positions')
        if external:
            from ..toolkit.meme_storage import working_database
            stack = close_after_build(ExitStack())
            sequence_db = stack.enter_context(working_database())
            sequence_db.execute('CREATE TABLE sequences(value TEXT PRIMARY KEY) WITHOUT ROWID')
            ids = close_after_build(export.messages.id_positions())
        else:
            ids = {m.message_id for m in export.messages if m.message_id}
        seq_low, seq_high = None, None
        raw = Counter(total=len(export.messages))
        fields = Counter({k: 0 for k in ("无 QQ 号", "无群名片", "无昵称", "无消息 ID", "无文本")})
        for position, m in enumerate(fact_rows(export.messages, ('seq', 'sender', 'message_id', 'text', 'is_system', 'is_recalled', 'kind', 'reply_to', 'card_title', 'card_url', 'resources'))):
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
            if m.reply_to is not None:
                raw["replies"] += 1
                raw["dangling"] += not m.reply_to.message_id or (ids.get(m.reply_to.message_id) is None if external else m.reply_to.message_id not in ids)
            if str(getattr(m.kind, "value", m.kind)) == "card":
                raw["cards"] += 1
                raw["parsed_cards"] += bool(m.card_title or m.card_url)
            for r in m.resources:
                if r.kind in ("audio", "video"):
                    raw["durations"] += 1
                    raw["zero_duration"] += not getattr(r, "duration", None)
                if r.kind == "video":
                    raw["videos"] += 1
                    raw["zero_video"] += not getattr(r, "duration", None)
        raw["no_seq"] = len(export.messages) - valid_seq
        observations = dict(
            raw,
            fields=fields,
            seq_low=seq_low,
            seq_high=seq_high,
            distinct_seqs=sequence_db.execute('SELECT count(*) FROM sequences').fetchone()[0] if external else len(seqs),
            valid_seqs=valid_seq,
        )
        day, people, chars = Counter(), set(), 0
        for message in fact_rows(messages, ('timestamp_ms', 'sender', 'char_count')):
            day[local_day(message.timestamp_ms)] += 1
            people.add(identity.key_of(message.sender))
            chars += message.char_count
        people.discard("")
        selected = dict(
            total=len(messages),
            chars=chars,
            people=len(people),
            days=day,
        )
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
