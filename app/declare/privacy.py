"""Privacy roles for named measurement outputs, independent of calculation code.

Content fields are deliberate: a word which happens to equal a member's nickname
is still a word, not an identity reference.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class PrivacySchema:
    person_keys: bool
    graph_person_keys: bool
    label_is_person: bool
    non_person_names: bool
    metadata_roles: tuple[tuple[str, str], ...] = ()
    field_roles: tuple[tuple[str, str], ...] = ()

    def role(self, field):
        override = dict(self.field_roles).get(field)
        if override:
            return override
        if field in ("text", "sample", "word", "glyph", "token", "left", "right"):
            return "content"
        if field == "label":
            return "person_name" if self.label_is_person else "content"
        if field == "filename":
            return "filename"
        if field in ("ts", "timestamp", "start_ms", "end_ms", "start_ts", "end_ts", "first_ts", "last_ts", "time"):
            return "precise_time"
        if field in ("uin",):
            return "account"
        if field == "imageUrl":
            return "remote_media"
        if field in ("pid", "topSenderPid", "sourcePid", "targetPid", "partnerPid", "sender_key",
                     "like", "partner", "target", "to", "from", "a", "b", "topSender", "with", "key", "examples", "members"):
            return "person_ref"
        if field == "id" and self.graph_person_keys:
            return "person_ref"
        if field in ("name", "who", "topSenderName", "partnerName", "targetName", "fromName", "toName",
                     "a_name", "b_name", "source_name", "target_name", "likeName", "withName", "asker", "answerer", "names", "shared"):
            return "content" if self.non_person_names and field in ("fromName", "toName", "name") else "person_name"
        return "ordinary"


def schema_for(item_id, output):
    overrides = {
        "word.pairs": (("a", "content"), ("b", "content")),
        "social.community": (("members", "person_ref"),),
        "meme.chain": (("initiator", "person_ref"), ("initiatorName", "person_name")),
        "meme.repeat": (("initiator", "person_ref"), ("initiatorName", "person_name"), ("members", "person_ref")),
        "pack.top": (("members", "person_ref"),),
        "emoji.top": (("members", "person_ref"),),
        "person.twin": (("referencePeople", "person_ref"),),
        "person.roster": (("aliases", "person_name"),),
        "cross.lengthCrowd": (("members", "person_ref"),),
        "cross.titleBehavior": (("members", "person_ref"),),
        "cross.deadAirBond": (("members", "person_ref"),),
        "cross.timeCrowd": (("members", "person_ref"),),
        "rel.hobby": (("sharedPids", "person_ref"), ("referencePeople", "person_ref")),
        "life.revival": (("to", "content"), ("toName", "content")),
        "life.phase": (("from", "content"), ("to", "content")),
        "time.golden": (("text", "precise_time"), ("start", "time_minutes")),
        "rec.busiestMinute": (("text", "precise_time"), ("minute", "time_minutes")),
        "rec.sameSecond": (("text", "precise_time"), ("second", "time_seconds"), ("members", "person_ref")),
        "life.silence": (("text", "content"),),
        "hist.necro": (("text", "content"), ("replyPid", "person_ref")),
        "topic.cluster": (("source", "content"), ("target", "content"), ("id", "content")),
        "topic.cooccur": (("from", "content"), ("to", "content"), ("fromName", "content"), ("toName", "content")),
        "topic.migration": (("from", "content"), ("to", "content")),
        "cmp.halfYear": (("from", "content"), ("to", "content")),
        "cmp.monthOverMonth": (("from", "content"), ("to", "content"), ("fromName", "content"), ("toName", "content")),
    }
    return PrivacySchema(
        person_keys=output.subject == "person",
        graph_person_keys=output.prim == "graph" and item_id != "topic.cluster",
        label_is_person=item_id in ("cmp.monthlyChampion", "cross.repeatNet"),
        non_person_names=item_id in ("cmp.halfYear", "topic.migration", "topic.cluster"),
        metadata_roles=(("群名", "group_name"), ("群号", "group_id"), ("导出时间", "precise_time")) if item_id == "group.profile" else (),
        field_roles=overrides.get(item_id, ()),
    )


def schemas_for_analysis(analysis):
    """Privacy schemas follow the current output declarations."""
    from .registry import ITEMS_BY_ID
    return {(item_id, output_id): schema_for(item_id, output)
            for item_id, result in analysis.get("results", {}).items()
            for output_id, output in ITEMS_BY_ID[item_id].outputs.items()}
