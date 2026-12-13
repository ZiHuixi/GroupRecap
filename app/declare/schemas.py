"""Concrete, closed fact schemas for calculators migrated to direct Emit.

Historical formats require an explicit read schema.
"""

from dataclasses import dataclass
from functools import cached_property
from types import MappingProxyType


@dataclass(frozen=True)
class Field:
    kind: str
    fields: tuple = ()
    item: "Field | None" = None
    length: int | None = None

    @cached_property
    def field_map(self):
        return MappingProxyType(dict(self.fields))

    def validate(self, value, people):
        if self.kind == "object":
            field_map = self.field_map
            if not isinstance(value, dict) or not value.keys() <= field_map.keys():
                raise ValueError("Unknown or invalid structured fact field")
            for key, child in value.items():
                field_map[key].validate(child, people)
        elif self.kind == "list":
            if not isinstance(value, list) or (
                self.length is not None and len(value) != self.length
            ):
                raise ValueError("Invalid fact vector length")
            for child in value:
                self.item.validate(child, people)
        elif self.kind == "person":
            if not isinstance(value, str) or (value and value not in people):
                raise ValueError("Unknown person reference in facts")
        elif self.kind == "int":
            if type(value) is not int:
                raise ValueError("Fact must be an integer")
        elif self.kind == "number":
            if type(value) not in (int, float):
                raise ValueError("Fact must be numeric")
        elif self.kind == "text":
            if not isinstance(value, str):
                raise ValueError("Fact must be text")
        elif self.kind == "bool":
            if type(value) is not bool:
                raise ValueError("Fact must be boolean")
        elif self.kind == "scalar":
            if value is not None and type(value) not in (str, int, float, bool):
                raise ValueError("Fact must be scalar")
        else:
            raise ValueError("Unknown declared field type")


def obj(**fields):
    return Field("object", fields=tuple(fields.items()))


def seq(item, length=None):
    return Field("list", item=item, length=length)


TEXT, NUMBER, INTEGER, BOOLEAN, SCALAR, PERSON = (
    Field(key) for key in ("text", "number", "int", "bool", "scalar", "person")
)
EMPTY = obj()
ANNOTATIONS = obj(note=TEXT, total=INTEGER)
CHECK = obj(label=TEXT, value=SCALAR, ok=BOOLEAN, hint=TEXT)
MEME_CANDIDATE = obj(
    text=TEXT,
    count=INTEGER,
    senders=INTEGER,
    span_hours=NUMBER,
    days=INTEGER,
    top_share=NUMBER,
    self_ratio=NUMBER,
    end_ratio=NUMBER,
    cohesion=NUMBER,
    fixedness=NUMBER,
    bursts=INTEGER,
    burst_share=NUMBER,
    burst_duration_h=NUMBER,
    score=NUMBER,
    source=TEXT,
    supportScope=TEXT,
    first_ts=INTEGER,
    last_ts=INTEGER,
    persona=TEXT,
    contained_in=TEXT,
    copypasta=BOOLEAN,
    left_slots=seq(obj(word=TEXT, count=INTEGER)),
    right_slots=seq(obj(word=TEXT, count=INTEGER)),
    contains=seq(obj(text=TEXT, n=INTEGER, senders=INTEGER, occurrences=INTEGER,
                     first_ts=INTEGER, last_ts=INTEGER)),
    occurrences=INTEGER,
    totalMessages=INTEGER,
    embeddedMessages=INTEGER,
    reuse_episodes=INTEGER,
    frame_share=NUMBER,
    frame=TEXT,
    in_dict=BOOLEAN,
    link_ratio=NUMBER,
    variants=seq(obj(text=TEXT, count=INTEGER)),
    template=TEXT,
    boundary_completion=obj(source=TEXT, left=TEXT, right=TEXT, share=NUMBER),
)
MEME_FAMILY = obj(
    id=TEXT, template=TEXT, candidateText=TEXT, groupId=TEXT, members=seq(obj(text=TEXT, count=INTEGER)),
    count=INTEGER, senders=INTEGER, days=INTEGER, bursts=INTEGER,
    first_ts=INTEGER, last_ts=INTEGER, reviewStatus=TEXT,
    evidence=obj(relation=TEXT, invariantChars=INTEGER, variantCount=INTEGER,
                 topSenderShare=NUMBER, burstShare=NUMBER, reuseEpisodes=INTEGER,
                 judgment=TEXT, candidateTermsTotal=INTEGER, candidateTermsScanned=INTEGER,
                 candidateTermsTruncated=BOOLEAN, workTruncated=BOOLEAN, signatureCount=INTEGER,
                 familyCandidatesTotal=INTEGER, familiesTruncated=BOOLEAN),
)
WORD_DISCOVERY = obj(
    text=TEXT, freq=INTEGER, documentFreq=INTEGER, minPMI=NUMBER,
    leftEntropy=NUMBER, rightEntropy=NUMBER,
    leftAccessorVariety=INTEGER, rightAccessorVariety=INTEGER, appliedCount=INTEGER,
    finalFrequency=INTEGER, displayText=TEXT,
)
WORD_DISCOVERY_SUMMARY = obj(discovered=INTEGER, applied=INTEGER, unapplied=INTEGER)


@dataclass(frozen=True)
class OutputSchema:
    extra: Field = EMPTY
    facts: Field = ANNOTATIONS
    detail: Field = EMPTY
    edge: Field = EMPTY
    person_nodes: bool = False

    def validate(self, measure, people):
        if self.person_nodes and set(measure.get("rows", {})) - set(people):
            raise ValueError("Unknown person graph node")
        for cell in measure.get("rows", {}).values():
            self.extra.validate(cell.get("x", {}), people)
        self.facts.validate(measure.get("facts", {}), people)
        for row in measure.get("detail", []):
            self.detail.validate(row["cell"].get("x", {}), people)
        for row in measure.get("edges", []):
            self.edge.validate(row.get("x", {}), people)


_SCHEMAS = {}
_SCHEMAS.update(
    {
        "cross.cardCrowd/main": OutputSchema(
            obj(**{"from": PERSON}, share=NUMBER), facts=obj(note=TEXT)
        ),
        "cross.cardCrowd/personal": OutputSchema(obj(total=INTEGER), facts=EMPTY),
        "cross.lengthCrowd/main": OutputSchema(
            obj(
                label=TEXT,
                people=INTEGER,
                messages=INTEGER,
                average=NUMBER,
                charsPerMessage=NUMBER,
                members=seq(PERSON),
            ),
            facts=obj(note=TEXT, sampleFloor=INTEGER),
        ),
        "cross.lengthCrowd/personal": OutputSchema(obj(messages=INTEGER), facts=EMPTY),
        "cross.botHuman/main": OutputSchema(
            obj(label=TEXT, people=INTEGER, share=NUMBER),
            facts=obj(note=TEXT, totalMessages=INTEGER),
        ),
        "cross.botHuman/personal": OutputSchema(
            obj(messages=INTEGER, humanMessages=INTEGER), facts=EMPTY
        ),
        "cross.repeatNet/main": OutputSchema(facts=obj(note=TEXT), person_nodes=True),
    }
)
_SCHEMAS.update(
    {
        "topic.surge/main": OutputSchema(
            obj(text=TEXT, day=TEXT, z=NUMBER),
            facts=obj(
                note=TEXT,
                candidates=seq(
                    obj(
                        word=TEXT,
                        day=TEXT,
                        count=INTEGER,
                        z=NUMBER,
                        mean=NUMBER,
                        deviation=NUMBER,
                        total=INTEGER,
                        samples=seq(TEXT),
                    )
                ),
            ),
        ),
        "topic.surge/personal": OutputSchema(obj(word=TEXT, day=TEXT, z=NUMBER), facts=EMPTY),
        "topic.answerRate/main": OutputSchema(
            facts=obj(note=TEXT, delaysSeconds=seq(NUMBER)), detail=obj(label=TEXT)
        ),
        "topic.proper/main": OutputSchema(facts=obj(note=TEXT)),
        "topic.cooccur/main": OutputSchema(
            obj(**{"from": TEXT, "to": TEXT}, count=INTEGER, leftCount=INTEGER, rightCount=INTEGER),
            facts=obj(note=TEXT, populationWords=seq(TEXT), eligibleMessages=INTEGER),
        ),
        "topic.cooccur/personal": OutputSchema(
            obj(left=TEXT, right=TEXT, pairs=INTEGER), facts=EMPTY
        ),
        "topic.migration/main": OutputSchema(
            obj(label=TEXT),
            facts=obj(
                note=TEXT,
                transitions=seq(
                    obj(
                        **{"from": TEXT, "to": TEXT},
                        jaccard=NUMBER,
                        shared=INTEGER,
                        fresh=INTEGER,
                        removed=INTEGER,
                        beforeWords=seq(TEXT),
                        afterWords=seq(TEXT),
                    )
                ),
            ),
        ),
        "topic.migration/personal": OutputSchema(
            obj(months=INTEGER, shared=INTEGER, fresh=INTEGER, removed=INTEGER), facts=EMPTY
        ),
        "topic.linkType/main": OutputSchema(facts=obj(note=TEXT)),
        "topic.linkType/personal": OutputSchema(
            obj(type=TEXT, total=INTEGER, kinds=INTEGER), facts=EMPTY
        ),
    }
)
_SCHEMAS.update(
    {
        "cmp.oneDayKing/main": OutputSchema(
            obj(pid=PERSON, ts=INTEGER, text=TEXT), facts=obj(note=TEXT)
        ),
        "cmp.oneDayKing/personal": OutputSchema(obj(day=INTEGER, days=INTEGER), facts=EMPTY),
        "cmp.monthlyChampion/main": OutputSchema(obj(x=TEXT, pid=PERSON), facts=obj(note=TEXT)),
        "cmp.monthlyChampion/personal": OutputSchema(
            obj(wins=INTEGER, month=TEXT, value=INTEGER), facts=EMPTY
        ),
        "cmp.halfYear/main": OutputSchema(
            obj(metric=TEXT, before=NUMBER, after=NUMBER, unit=TEXT),
            facts=obj(note=TEXT, firstDays=INTEGER, secondDays=INTEGER, middleDate=TEXT),
        ),
        "cmp.halfYear/personal": OutputSchema(
            obj(before=INTEGER, after=INTEGER, middle=INTEGER), facts=EMPTY
        ),
    }
)
_SCHEMAS.update(
    {
        "play.undercover/main": OutputSchema(
            obj(
                messages=INTEGER,
                words=INTEGER,
                distinct=INTEGER,
                minimumMessages=INTEGER,
                minimumWords=INTEGER,
            )
        ),
        "play.mbti/main": OutputSchema(
            obj(
                value=TEXT,
                type=TEXT,
                edge=BOOLEAN,
                messageCount=INTEGER,
                axes=obj(EI=NUMBER, SN=NUMBER, TF=NUMBER, JP=NUMBER),
            ),
            facts=obj(
                note=TEXT,
                cohortPeople=INTEGER,
                longMessageChars=INTEGER,
                cutoffs=obj(EI=NUMBER, SN=NUMBER, TF=NUMBER, JP=NUMBER),
            ),
        ),
    }
)
for _domain, _ids in {
    "group": ("profile", "span", "volume", "filter", "identity", "resources", "notices"),
    "qa": ("seqGap", "emptyRef", "cardParse", "missingField", "videoDuration", "systemShare"),
}.items():
    for _id in _ids:
        _SCHEMAS[f"{_domain}.{_id}/main"] = OutputSchema(facts=obj(note=TEXT), detail=CHECK)
_SCHEMAS.update(
    {
        "rel.closest/main": OutputSchema(obj(a=PERSON, b=PERSON), facts=obj(note=TEXT)),
        "rel.closest/personal": OutputSchema(obj(partner=PERSON, total=INTEGER), facts=EMPTY),
        "rel.interact/main": OutputSchema(obj(a=PERSON, b=PERSON), facts=obj(note=TEXT)),
        "rel.interact/personal": OutputSchema(obj(partner=PERSON, total=INTEGER), facts=EMPTY),
        "rel.oneArrow/main": OutputSchema(
            obj(**{"from": PERSON, "to": PERSON}, back=INTEGER), facts=obj(note=TEXT)
        ),
        "rel.oneArrow/personal": OutputSchema(obj(to=PERSON, back=INTEGER), facts=EMPTY),
        "person.twin/main": OutputSchema(
            obj(**{"from": PERSON, "to": PERSON}),
            facts=obj(
                note=TEXT,
                referencePeople=seq(PERSON),
                means=seq(NUMBER, 9),
                deviations=seq(NUMBER, 9),
            ),
        ),
        "person.twin/personal": OutputSchema(obj(like=PERSON, vector=seq(NUMBER, 9)), facts=EMPTY),
        "person.rename/main": OutputSchema(
            obj(names=seq(TEXT), eligible=BOOLEAN, messageCount=INTEGER), facts=obj(note=TEXT)
        ),
        "person.roster/main": OutputSchema(
            obj(
                chars=INTEGER,
                days=INTEGER,
                first=TEXT,
                first_ts=INTEGER,
                aliases=seq(TEXT),
                title=TEXT,
            ),
            facts=obj(note=TEXT),
        ),
        "person.avatar/main": OutputSchema(obj(uin=TEXT, hasAddress=BOOLEAN), facts=obj(note=TEXT)),
        "pack.inventory/main": OutputSchema(
            facts=obj(note=TEXT), detail=obj(label=TEXT, ok=BOOLEAN, share=NUMBER)
        ),
        "pack.top/main": OutputSchema(
            obj(
                label=TEXT,
                users=INTEGER,
                members=seq(PERSON),
                bytes=INTEGER,
                first_ts=INTEGER,
                last_ts=INTEGER,
                first_pid=PERSON,
                imageUrl=TEXT,
            )
        ),
        "pack.top/personal": OutputSchema(
            obj(md5=TEXT, distinct=INTEGER, total=INTEGER, imageUrl=TEXT), facts=EMPTY
        ),
        "pack.spread/main": OutputSchema(
            obj(a=PERSON, b=PERSON, hours=NUMBER, samplesHours=seq(NUMBER), stickerIds=seq(TEXT)), facts=obj(note=TEXT)
        ),
        "pack.spread/personal": OutputSchema(
            obj(spread=INTEGER, median=NUMBER, partner=PERSON, partnerTimes=INTEGER), facts=EMPTY
        ),
        "pack.favorite/main": OutputSchema(
            obj(md5=TEXT, total=INTEGER, eligible=BOOLEAN), facts=obj(note=TEXT)
        ),
        "pack.timeline/main": OutputSchema(obj(new=INTEGER), facts=obj(note=TEXT)),
        "pack.timeline/personal": OutputSchema(
            obj(month=INTEGER, months=INTEGER, total=INTEGER, groupNew=INTEGER), facts=EMPTY
        ),
        "pack.space/main": OutputSchema(facts=obj(note=TEXT), detail=obj(label=TEXT, ok=BOOLEAN)),
        "meme.hot/main": OutputSchema(
            obj(label=TEXT, senderSamples=seq(obj(pid=PERSON, count=INTEGER)), **dict(MEME_CANDIDATE.fields)),
            facts=obj(note=TEXT, total=INTEGER),
        ),
        "meme.hot/personal": OutputSchema(obj(text=TEXT, candidates=INTEGER), facts=EMPTY),
        "meme.repeat/main": OutputSchema(
            obj(
                label=TEXT,
                members=seq(PERSON),
                senders=INTEGER,
                initiator=PERSON,
                ts=INTEGER,
                durationSeconds=NUMBER,
            )
        ),
        "meme.repeat/personal": OutputSchema(obj(segments=INTEGER, followed=INTEGER), facts=EMPTY),
        "meme.verdicts/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT, total=INTEGER)),
        "meme.verdicts/personal": OutputSchema(
            obj(total=INTEGER), facts=EMPTY
        ),
        "meme.stats/main": OutputSchema(
            facts=obj(
                note=TEXT,
                allCandidates=seq(MEME_CANDIDATE),
                suppressedCandidates=seq(MEME_CANDIDATE),
                allCandidatesCount=INTEGER,
                suppressedCandidatesCount=INTEGER,
                families=seq(MEME_FAMILY),
            ),
            detail=obj(label=TEXT, ok=BOOLEAN),
        ),
        "meme.shortStats/main": OutputSchema(
            facts=obj(note=TEXT), detail=obj(label=TEXT, ok=BOOLEAN)
        ),
        "meme.numericStats/main": OutputSchema(
            facts=obj(note=TEXT), detail=obj(label=TEXT, ok=BOOLEAN)
        ),
        "word.abbrev/main": OutputSchema(obj(word=TEXT, label=TEXT), facts=obj(note=TEXT)),
        "word.kaomoji/main": OutputSchema(obj(word=TEXT, label=TEXT), facts=obj(note=TEXT)),
        "word.habit/main": OutputSchema(
            obj(preferences=seq(obj(word=TEXT, score=NUMBER, count=INTEGER))), facts=obj(note=TEXT)
        ),
        "word.punctPersona/main": OutputSchema(
            obj(label=TEXT, vector=seq(NUMBER, 17)), facts=obj(note=TEXT)
        ),
        "word.pairs/main": OutputSchema(
            obj(a=TEXT, b=TEXT, ab=TEXT, pmi=NUMBER, score=NUMBER, h_left=NUMBER, h_right=NUMBER,
                left_positions=INTEGER, right_positions=INTEGER, func_risk=BOOLEAN), facts=obj(note=TEXT)
        ),
        "word.pairs/personal": OutputSchema(obj(pairs=INTEGER, best=TEXT), facts=EMPTY),
        "emote.overview/main": OutputSchema(
            facts=obj(note=TEXT), detail=obj(label=TEXT, people=INTEGER, share=NUMBER)
        ),
        "emote.byHour/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT)),
        "emote.byHour/personal": OutputSchema(
            obj(hour=INTEGER, total=INTEGER, buckets=INTEGER), facts=EMPTY
        ),
        "emote.byMonth/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT)),
        "emote.byMonth/personal": OutputSchema(
            obj(month=TEXT, total=INTEGER, buckets=INTEGER), facts=EMPTY
        ),
        "emote.byWeek/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT)),
        "emote.byWeek/personal": OutputSchema(
            obj(weekday=INTEGER, total=INTEGER, buckets=INTEGER), facts=EMPTY
        ),
        "emote.heat/main": OutputSchema(obj(x=TEXT, y=TEXT), facts=obj(note=TEXT)),
        "emote.heat/personal": OutputSchema(obj(weekday=INTEGER, hour=INTEGER), facts=EMPTY),
        "emote.ribbon/main": OutputSchema(facts=obj(note=TEXT)),
        "emote.ribbon/personal": OutputSchema(obj(day=INTEGER, days=INTEGER), facts=EMPTY),
        "hist.necro/main": OutputSchema(
            obj(pid=PERSON, replyPid=PERSON, ts=INTEGER, sample=TEXT, days=NUMBER),
            facts=obj(note=TEXT),
        ),
        "hist.necro/personal": OutputSchema(
            obj(ref=INTEGER, times=INTEGER, replyPid=PERSON), facts=EMPTY
        ),
        "hist.types/main": OutputSchema(
            obj(
                **{
                    key: NUMBER
                    for key in (
                        "text",
                        "image",
                        "sticker",
                        "face",
                        "card",
                        "forward",
                        "video",
                        "audio",
                        "file",
                        "system",
                        "wallet",
                        "empty",
                    )
                },
                counts=obj(
                    **{
                        key: INTEGER
                        for key in (
                            "text",
                            "image",
                            "sticker",
                            "face",
                            "card",
                            "forward",
                            "video",
                            "audio",
                            "file",
                            "system",
                            "wallet",
                            "empty",
                        )
                    }
                ),
            ),
            facts=obj(note=TEXT),
        ),
        "hist.types/personal": OutputSchema(
            obj(kind=TEXT, kinds=INTEGER, total=INTEGER), facts=EMPTY
        ),
        "hist.system/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT)),
        "hist.system/personal": OutputSchema(obj(event=TEXT, total=INTEGER), facts=EMPTY),
        "media.hotImage/main": OutputSchema(obj(label=TEXT, topSender=PERSON)),
        "media.hotImage/personal": OutputSchema(obj(md5=TEXT, distinct=INTEGER), facts=EMPTY),
        "media.dedup/main": OutputSchema(
            obj(ratio=NUMBER), facts=obj(note=TEXT), detail=obj(label=TEXT)
        ),
        "media.spaceTrend/main": OutputSchema(obj(bytes=INTEGER), facts=obj(note=TEXT)),
        "media.spaceTrend/personal": OutputSchema(obj(month=TEXT, months=INTEGER), facts=EMPTY),
        "media.fileTypes/main": OutputSchema(
            obj(label=TEXT), facts=obj(note=TEXT, extensions=seq(obj(ext=TEXT, count=INTEGER)))
        ),
        "media.fileTypes/personal": OutputSchema(
            obj(group=TEXT, exts=INTEGER, total=INTEGER), facts=EMPTY
        ),
        "media.fileSize/main": OutputSchema(obj(filename=TEXT)),
        "media.voice/main": OutputSchema(
            obj(seconds=INTEGER, average=NUMBER), facts=obj(note=TEXT, total=INTEGER)
        ),
        "media.voiceLength/main": OutputSchema(
            obj(count=INTEGER, average=NUMBER),
            facts=obj(note=TEXT, total=INTEGER, longest=INTEGER, longestPid=PERSON),
        ),
        "media.call/main": OutputSchema(
            obj(voice=INTEGER, video=INTEGER),
            facts=obj(note=TEXT, total=INTEGER, voice=INTEGER, video=INTEGER),
        ),
        "share.miniApp/main": OutputSchema(
            obj(label=TEXT, people=INTEGER, samples=seq(TEXT)),
            facts=obj(note=TEXT, total=INTEGER, shares=INTEGER),
        ),
        "share.miniApp/personal": OutputSchema(obj(top=TEXT, topCount=INTEGER, distinct=INTEGER), facts=EMPTY),
        "share.videoFeed/main": OutputSchema(
            obj(label=TEXT, people=INTEGER, live=INTEGER, samples=seq(TEXT)),
            facts=obj(note=TEXT, total=INTEGER, shares=INTEGER, live=INTEGER),
        ),
        "share.videoFeed/personal": OutputSchema(obj(top=TEXT, topCount=INTEGER, distinct=INTEGER, live=INTEGER), facts=EMPTY),
        "share.article/main": OutputSchema(
            obj(label=TEXT, people=INTEGER, samples=seq(TEXT)),
            facts=obj(note=TEXT, total=INTEGER, shares=INTEGER),
        ),
        "share.article/personal": OutputSchema(obj(top=TEXT, topCount=INTEGER, distinct=INTEGER), facts=EMPTY),
        "play.solitaire/main": OutputSchema(
            obj(count=INTEGER),
            facts=obj(note=TEXT, total=INTEGER, solitaireTotal=INTEGER, samples=seq(TEXT)),
        ),
        "play.wallet/main": OutputSchema(
            obj(redPackets=INTEGER, transfers=INTEGER),
            facts=obj(note=TEXT, total=INTEGER, redPackets=INTEGER, transfers=INTEGER),
        ),
        "rec.longest/main": OutputSchema(
            obj(pid=PERSON, ts=INTEGER, text=TEXT), facts=obj(note=TEXT)
        ),
        "rec.longest/personal": OutputSchema(obj(chars=INTEGER, ts=INTEGER), facts=EMPTY),
        "rec.busiestMinute/main": OutputSchema(
            obj(people=INTEGER, ts=INTEGER, text=TEXT), facts=obj(note=TEXT)
        ),
        "rec.busiestMinute/personal": OutputSchema(obj(minute=INTEGER, total=INTEGER), facts=EMPTY),
        "rec.sameSecond/main": OutputSchema(
            obj(members=seq(PERSON), ts=INTEGER, text=TEXT), facts=obj(note=TEXT)
        ),
        "rec.sameSecond/personal": OutputSchema(obj(second=INTEGER, people=INTEGER), facts=EMPTY),
        "rec.topText/main": OutputSchema(obj(label=TEXT)),
        "rec.topText/personal": OutputSchema(
            obj(text=TEXT, matching=INTEGER, group=INTEGER), facts=EMPTY
        ),
        "emoji.top/main": OutputSchema(obj(label=TEXT, users=INTEGER)),
        "emoji.top/personal": OutputSchema(
            obj(glyph=TEXT, distinct=INTEGER, total=INTEGER), facts=EMPTY
        ),
        "emoji.mood/main": OutputSchema(obj(x=TEXT), facts=obj(note=TEXT)),
        "emoji.mood/personal": OutputSchema(obj(cat=TEXT, total=INTEGER), facts=EMPTY),
        "face.top/main": OutputSchema(obj(label=TEXT, users=INTEGER, faceId=TEXT)),
        "face.top/personal": OutputSchema(obj(label=TEXT, distinct=INTEGER, faceId=TEXT), facts=EMPTY),
        "media.cards/main": OutputSchema(obj(label=TEXT)),
        "media.cards/personal": OutputSchema(obj(app=TEXT, total=INTEGER), facts=EMPTY),
        "media.links/main": OutputSchema(obj(label=TEXT)),
        "media.links/personal": OutputSchema(
            obj(domain=TEXT, hosts=INTEGER, total=INTEGER), facts=EMPTY
        ),
        "meme.numeric/main": OutputSchema(obj(label=TEXT, senders=INTEGER, bareRatio=NUMBER)),
        "meme.numeric/personal": OutputSchema(obj(text=TEXT, candidates=INTEGER), facts=EMPTY),
        "time.rhythm/main": OutputSchema(obj(label=TEXT, score=NUMBER, messages=INTEGER)),
        "time.night/main": OutputSchema(
            obj(numerator=INTEGER, denominator=INTEGER),
            facts=obj(note=TEXT, total=INTEGER, numerator=INTEGER, denominator=INTEGER),
        ),
        "time.weekend/main": OutputSchema(obj(label=TEXT)),
        "time.golden/main": OutputSchema(
            obj(ts=INTEGER, time=TEXT, text=TEXT), facts=obj(note=TEXT)
        ),
        "time.golden/personal": OutputSchema(obj(start=INTEGER, count=INTEGER), facts=EMPTY),
        "time.lunch/main": OutputSchema(facts=obj(note=TEXT)),
        "time.hour/main": OutputSchema(obj(x=TEXT), facts=obj(note=TEXT)),
        "time.hour/personal": OutputSchema(
            obj(hour=INTEGER, total=INTEGER, bins=seq(INTEGER, 24)), facts=EMPTY
        ),
        "time.weekday/main": OutputSchema(obj(x=TEXT), facts=obj(note=TEXT)),
        "time.weekday/personal": OutputSchema(
            obj(weekday=INTEGER, total=INTEGER, bins=seq(INTEGER, 7)), facts=EMPTY
        ),
        "time.month/main": OutputSchema(obj(x=TEXT), facts=obj(note=TEXT)),
        "time.month/personal": OutputSchema(
            obj(month=TEXT, total=INTEGER, bins=seq(INTEGER), labels=seq(TEXT)), facts=EMPTY
        ),
        "time.early/main": OutputSchema(
            obj(numerator=INTEGER, denominator=INTEGER),
            facts=obj(note=TEXT, total=INTEGER, numerator=INTEGER, denominator=INTEGER),
        ),
        "msg.latency/main": OutputSchema(),
        "msg.deadAir/main": OutputSchema(),
        "msg.flood/main": OutputSchema(
            obj(
                longest=INTEGER,
                segments=INTEGER,
                messages=INTEGER,
                ts=INTEGER,
                end_ts=INTEGER,
                text=TEXT,
            )
        ),
        "msg.longPost/main": OutputSchema(
            facts=obj(
                note=TEXT, total=INTEGER, record=obj(who=TEXT, chars=INTEGER, time=TEXT, text=TEXT)
            )
        ),
        "msg.short/main": OutputSchema(),
        "msg.punct/main": OutputSchema(),
        "msg.typing/main": OutputSchema(),
        "msg.particle/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT)),
        "msg.count/main": OutputSchema(),
        "msg.chars/main": OutputSchema(),
        "msg.avgChars/main": OutputSchema(),
        "msg.recall/main": OutputSchema(),
        "msg.lengthHour/main": OutputSchema(obj(x=TEXT), facts=obj(note=TEXT)),
        "msg.lengthHour/personal": OutputSchema(obj(bucket=TEXT, total=INTEGER), facts=EMPTY),
        "word.cloud/main": OutputSchema(
            obj(
                sample=TEXT,
                topSenderPid=PERSON,
                samples=seq(TEXT),
                senders=seq(obj(pid=PERSON, count=INTEGER)),
            ),
            facts=obj(truncated=BOOLEAN, totalOccurrences=INTEGER,
                      discoveryEvidence=seq(WORD_DISCOVERY), discoveryEvidenceCount=INTEGER, discoverySummary=WORD_DISCOVERY_SUMMARY),
        ),
        "word.cloud/dedup": OutputSchema(
            obj(
                sample=TEXT,
                topSenderPid=PERSON,
                samples=seq(TEXT),
                senders=seq(obj(pid=PERSON, count=INTEGER)),
            ),
            facts=obj(truncated=BOOLEAN, totalOccurrences=INTEGER,
                      discoveryEvidence=seq(WORD_DISCOVERY), discoveryEvidenceCount=INTEGER, discoverySummary=WORD_DISCOVERY_SUMMARY),
        ),
        "social.focus/main": OutputSchema(obj(target=PERSON)),
        "social.triad/main": OutputSchema(facts=obj(note=TEXT)),
        "social.at/main": OutputSchema(facts=obj(note=TEXT), person_nodes=True),
        "social.reply/main": OutputSchema(facts=obj(note=TEXT), person_nodes=True),
        "social.isolated/main": OutputSchema(obj(messages=INTEGER)),
        "social.balance/main": OutputSchema(
            obj(a=PERSON, b=PERSON, balance=NUMBER, forward=INTEGER, backward=INTEGER),
            facts=obj(note=TEXT),
        ),
        "social.balance/personal": OutputSchema(
            obj(partner=PERSON, partnerName=TEXT, total=INTEGER), facts=EMPTY
        ),
        "social.repeatFaction/main": OutputSchema(obj(a=PERSON, b=PERSON), facts=obj(note=TEXT)),
        "social.repeatFaction/personal": OutputSchema(obj(events=INTEGER), facts=EMPTY),
        "social.interactVerbs/main": OutputSchema(
            obj(x=TEXT),
            facts=obj(note=TEXT, tailExamples=seq(obj(text=TEXT, count=INTEGER))),
        ),
        "social.interactVerbs/personal": OutputSchema(
            obj(verb=TEXT, verbs=INTEGER, total=INTEGER), facts=EMPTY
        ),
    }
)
for _domain, _ids in {
    "cmp": ("stability", "imageTextRatio"),
    "emoji": ("count",),
    "emote": ("count",),
    "face": ("count",),
    "market": ("count",),
    "media": ("space", "imageCount"),
    "meme": ("repeatFollowers", "repeatInitiators"),
    "pack": ("count", "people", "solo", "density"),
    "person": ("ghost",),
    "rec": ("copyPaste", "repetitive", "imageBurst", "floodKing", "sameMillisecond"),
    "rel": ("ignored", "chain", "selfReply", "pet", "replyTendency"),
    "social": (
        "pagerank",
        "cited",
        "bridge",
        "forward",
        "replySent",
        "replyRecv",
        "atSent",
        "atRecv",
        "linkCount",
        "interactSent",
        "interactRecv",
    ),
    "topic": ("question",),
    "word": ("density", "repeatInMsg", "punctOnly"),
}.items():
    for _id in _ids:
        _SCHEMAS[f"{_domain}.{_id}/main"] = OutputSchema()
for _id in ("gini", "pareto", "entropy", "hhi", "density", "lengthEntropy", "textEntropy"):
    _SCHEMAS[f"struct.{_id}/main"] = OutputSchema(facts=obj(note=TEXT), detail=obj(label=TEXT))
_SCHEMAS.update(
    {
        "life.curve/main": OutputSchema(obj(label=NUMBER), facts=obj(note=TEXT)),
        "life.curve/personal": OutputSchema(obj(day=INTEGER, days=INTEGER), facts=EMPTY),
        "life.activePeople/main": OutputSchema(facts=obj(note=TEXT)),
        "life.activePeople/personal": OutputSchema(obj(days=INTEGER, span=INTEGER), facts=EMPTY),
        "life.concentration/main": OutputSchema(obj(label=INTEGER), facts=obj(note=TEXT)),
        "life.concentration/personal": OutputSchema(obj(days=INTEGER), facts=EMPTY),
        "life.silence/main": OutputSchema(
            obj(pid=PERSON, sourcePid=PERSON, ts=INTEGER, end_ts=INTEGER), facts=obj(note=TEXT)
        ),
        "life.silence/personal": OutputSchema(obj(gaps=INTEGER, hours=NUMBER), facts=EMPTY),
        "life.revival/main": OutputSchema(
            obj(**{"from": PERSON}, longestHours=NUMBER, hours=NUMBER), facts=obj(note=TEXT)
        ),
        "life.revival/personal": OutputSchema(obj(times=INTEGER, hours=NUMBER), facts=EMPTY),
        "life.monthlyPeople/main": OutputSchema(facts=obj(note=TEXT)),
        "life.monthlyPeople/personal": OutputSchema(obj(months=INTEGER), facts=EMPTY),
        "life.span/main": OutputSchema(
            obj(label=TEXT, minDays=INTEGER, maxDays=INTEGER),
            facts=obj(note=TEXT, people=INTEGER, medianDays=NUMBER),
        ),
        "life.span/personal": OutputSchema(obj(first=INTEGER, last=INTEGER), facts=EMPTY),
        "life.halfLife/main": OutputSchema(
            obj(label=TEXT, minDays=INTEGER, maxDays=INTEGER),
            facts=obj(
                note=TEXT,
                people=INTEGER,
                medianDays=NUMBER,
                quietPeople=INTEGER,
                thresholdDays=INTEGER,
            ),
        ),
        "life.halfLife/personal": OutputSchema(obj(last=INTEGER, end=INTEGER), facts=EMPTY),
    }
)
STORY_RECORD = obj(
    pid=PERSON,
    sourcePid=PERSON,
    members=seq(PERSON),
    value=NUMBER,
    ts=INTEGER,
    end_ts=INTEGER,
    text=TEXT,
    truncated=BOOLEAN,
    people=INTEGER,
)
for _schema in (
    "rec.longest/main",
    "rec.busiestMinute/main",
    "rec.sameSecond/main",
    "time.golden/main",
    "life.silence/main",
    "hist.necro/main",
    "cmp.oneDayKing/main",
    "msg.longPost/main",
):
    from dataclasses import replace

    _old = _SCHEMAS[_schema]
    _SCHEMAS[_schema] = replace(
        _old, facts=obj(**dict(_old.facts.fields), records=seq(STORY_RECORD))
    )


def _extend_schema(key, *, extra=None, facts=None):
    from dataclasses import replace

    old = _SCHEMAS[key]
    _SCHEMAS[key] = replace(
        old,
        extra=obj(**{**dict(old.extra.fields), **(extra or {})}),
        facts=obj(**{**dict(old.facts.fields), **(facts or {})}),
    )


SENDER_COUNTS = seq(obj(pid=PERSON, count=INTEGER))
_extend_schema("social.replySent/main", extra=dict(share=NUMBER))
_extend_schema("rel.replyTendency/main", extra=dict(count=INTEGER))
for _key in ("msg.particle/main", "word.kaomoji/main"):
    _extend_schema(_key, extra=dict(senders=SENDER_COUNTS, samples=seq(TEXT)))
_extend_schema("meme.numeric/main", extra=dict(contributors=SENDER_COUNTS, samples=seq(TEXT)))
for _key in ("word.repeatInMsg/main", "topic.question/main", "meme.repeatInitiators/main"):
    _extend_schema(_key, extra=dict(text=TEXT))
_extend_schema(
    "msg.deadAir/main",
    extra=dict(quietHours=NUMBER, quietSegments=INTEGER),
    facts=dict(quietHours=NUMBER),
)
_extend_schema("rec.imageBurst/main", extra=dict(windows=INTEGER))
_extend_schema("rel.chain/main", extra=dict(target=PERSON, targetTimes=INTEGER))
_extend_schema("rel.oneArrow/main", extra=dict(forward=INTEGER, share=NUMBER))
_extend_schema("rel.oneArrow/personal", extra=dict(forward=INTEGER))
_extend_schema(
    "cmp.monthlyChampion/main", facts=dict(podium=seq(obj(month=TEXT, members=SENDER_COUNTS)))
)
_extend_schema("time.lunch/main", facts=dict(lunch=NUMBER, around=NUMBER))
_extend_schema("pack.favorite/main", extra=dict(imageUrl=TEXT))
_extend_schema("media.hotImage/main", extra=dict(imageUrl=TEXT))
_extend_schema("emoji.top/main", extra=dict(members=seq(PERSON)))
_extend_schema(
    "social.triad/main",
    facts=dict(examples=seq(seq(PERSON, 3)), triangles=INTEGER, nodes=INTEGER, edges=INTEGER),
)
_extend_schema(
    "social.isolated/main",
    facts=dict(minimumDegree=INTEGER, minimumPeople=INTEGER, examples=seq(PERSON)),
)
for _key in ("time.rhythm/main", "time.weekend/main", "word.punctPersona/main", "play.mbti/main"):
    _extend_schema(
        _key, facts=dict(typeGroups=seq(obj(label=TEXT, people=INTEGER, examples=seq(PERSON))))
    )
LENGTH_BINS = seq(obj(min=INTEGER, max=INTEGER, count=INTEGER))
_extend_schema("pack.top/personal", extra=dict(top=seq(obj(md5=TEXT, count=INTEGER))))
_extend_schema("msg.avgChars/main", extra=dict(lengthBins=LENGTH_BINS), facts=dict(lengthBins=LENGTH_BINS))
_SCHEMAS["emote.count/main"] = OutputSchema(obj(
    kinds=obj(face=INTEGER, market=INTEGER, sticker=INTEGER, emoji=INTEGER), total=INTEGER,
    distinctFace=INTEGER, distinctEmoji=INTEGER))
from dataclasses import replace as _replace
_old = _SCHEMAS["emote.overview/main"]
_SCHEMAS["emote.overview/main"] = _replace(_old, detail=obj(**dict(_old.detail.fields), participants=INTEGER, penetration=NUMBER))
_extend_schema("face.top/main", facts=dict(collection=TEXT, faceLabel=TEXT))
_extend_schema("face.count/main", facts=dict(collection=TEXT, faceLabel=TEXT))
_extend_schema("life.activePeople/personal", extra=dict(streakDays=INTEGER, streakStart=INTEGER, streakEnd=INTEGER))
_extend_schema("life.revival/personal", extra=dict(personalReturnCount=INTEGER, returnDays=INTEGER))
MONTH_CHANGE = obj(previous=TEXT, current=TEXT, before=INTEGER, after=INTEGER, percent=NUMBER,
                   state=TEXT, reason=TEXT, n=INTEGER, minN=INTEGER)
_extend_schema("time.month/main", extra=dict(change=MONTH_CHANGE), facts=dict(comparisonMonths=seq(TEXT), excludedFirstMonth=TEXT))
_extend_schema("time.month/personal", extra=dict(changes=seq(MONTH_CHANGE)))
HOUR_DETAILS = dict(images=INTEGER, expressions=INTEGER, people=INTEGER, members=seq(PERSON),
                    types=seq(obj(kind=TEXT, count=INTEGER)))
_extend_schema("time.hour/main", extra=HOUR_DETAILS)
_HOUR_CELL = obj(**HOUR_DETAILS)
_HOUR_BASE = _SCHEMAS["time.hour/personal"]
_READ_SCHEMAS = {
    ("rec.topText/personal", 2): _SCHEMAS["rec.topText/personal"],
    ("rel.closest/main", 2): _SCHEMAS["rel.closest/main"],
    ("rel.closest/personal", 2): _SCHEMAS["rel.closest/personal"],
    ("social.focus/main", 2): _SCHEMAS["social.focus/main"],
    ("time.hour/personal", 3): _replace(
        _HOUR_BASE, extra=obj(**dict(_HOUR_BASE.extra.fields), hours=seq(_HOUR_CELL, 24))),
}
_extend_schema("rec.topText/personal", extra=dict(groupCount=INTEGER, truncated=BOOLEAN))
_extend_schema("rel.closest/main", extra=dict(forward=INTEGER, backward=INTEGER))
_extend_schema("rel.closest/personal", extra=dict(sent=INTEGER, received=INTEGER))
_extend_schema("social.focus/main", extra=dict(contacts=INTEGER))
_extend_schema("time.hour/personal", extra=dict(
    hoursByIndex=obj(**{str(hour): _HOUR_CELL for hour in range(24)})))
_extend_schema("meme.hot/personal", extra=dict(top=seq(obj(text=TEXT, count=INTEGER))))
_extend_schema("emoji.top/personal", extra=dict(top=seq(obj(label=TEXT, count=INTEGER))))
_extend_schema("face.top/personal", extra=dict(top=seq(obj(label=TEXT, count=INTEGER, faceId=TEXT))))
_extend_schema("rec.longest/personal", extra=dict(text=TEXT, truncated=BOOLEAN))
_SCHEMAS["life.newcomers/main"] = OutputSchema(obj(events=INTEGER, activePeople=INTEGER,
    silentPeople=INTEGER, messages=INTEGER, activeShare=NUMBER, knownPeople=INTEGER,
    unresolvedPeople=INTEGER), facts=obj(note=TEXT))
_SCHEMAS["life.newcomers/people"] = OutputSchema(obj(joined=BOOLEAN, joinTs=INTEGER,
    days=INTEGER, events=INTEGER), facts=obj(note=TEXT))
_SCHEMAS["social.forward/main"] = OutputSchema(obj(messages=INTEGER, share=NUMBER,
    containedMessages=INTEGER, unexpanded=INTEGER))
_SCHEMAS["social.forward/summary"] = OutputSchema(obj(people=INTEGER, messages=INTEGER,
    containedMessages=INTEGER, unexpanded=INTEGER), facts=obj(note=TEXT), detail=obj(label=TEXT))
SCHEMAS = MappingProxyType(_SCHEMAS)


def supports(output, revision):
    return type(revision) is int and (
        revision == output.schemaRevision or (output.schema, revision) in _READ_SCHEMAS)


def validate_measure(output, measure, people, *, revision=None):
    if output.schema not in SCHEMAS:
        return
    schema = SCHEMAS[output.schema]
    if revision is not None and revision != output.schemaRevision:
        schema = _READ_SCHEMAS.get((output.schema, revision))
        if schema is None:
            raise ValueError("Unsupported output schema revision")
    schema.validate(measure, people)
