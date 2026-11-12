"""Concrete, closed fact schemas for calculators migrated to direct Emit.

Only the current declared output revision is accepted.
"""
from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True)
class Field:
    kind: str
    fields: tuple = ()
    item: "Field | None" = None
    length: int | None = None

    def validate(self, value, people):
        if self.kind == "object":
            if not isinstance(value, dict) or set(value) - set(dict(self.fields)):
                raise ValueError("Unknown or invalid structured fact field")
            for key, child in value.items():
                dict(self.fields)[key].validate(child, people)
        elif self.kind == "list":
            if not isinstance(value, list) or self.length is not None and len(value) != self.length:
                raise ValueError("Invalid fact vector length")
            for child in value:
                self.item.validate(child, people)
        elif self.kind == "person":
            if not isinstance(value, str) or value and value not in people:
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


TEXT, NUMBER, INTEGER, BOOLEAN, SCALAR, PERSON = (Field(key) for key in ("text", "number", "int", "bool", "scalar", "person"))
EMPTY = obj()
ANNOTATIONS = obj(note=TEXT, total=INTEGER)
CHECK = obj(label=TEXT, value=SCALAR, ok=BOOLEAN, hint=TEXT)
MEME_CANDIDATE = obj(text=TEXT, count=INTEGER, senders=INTEGER, verdict=TEXT, span_hours=NUMBER, days=INTEGER,
    top_share=NUMBER, self_ratio=NUMBER, end_ratio=NUMBER, cohesion=NUMBER, fixedness=NUMBER, bursts=INTEGER,
    burst_share=NUMBER, burst_duration_h=NUMBER, score=NUMBER, source=TEXT, first_ts=INTEGER, last_ts=INTEGER,
    persona=TEXT, contained_in=TEXT, copypasta=BOOLEAN, left_slots=seq(obj(word=TEXT, count=INTEGER)),
    right_slots=seq(obj(word=TEXT, count=INTEGER)), contains=seq(obj(text=TEXT, n=INTEGER, senders=INTEGER)))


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
_SCHEMAS.update({
    "cross.cardCrowd/main": OutputSchema(obj(**{"from": PERSON}, share=NUMBER), facts=obj(note=TEXT)),
    "cross.cardCrowd/personal": OutputSchema(obj(total=INTEGER), facts=EMPTY),
    "cross.replyBond/main": OutputSchema(obj(label=TEXT, people=INTEGER), facts=obj(note=TEXT,
        pairs=seq(obj(**{"from": PERSON, "to": PERSON}, medianSeconds=NUMBER, strength=INTEGER, count=INTEGER,
                      samplesSeconds=seq(NUMBER), eligible=BOOLEAN)))),
    "cross.replyBond/personal": OutputSchema(obj(total=INTEGER), facts=EMPTY),
    "cross.lengthCrowd/main": OutputSchema(obj(label=TEXT, people=INTEGER, messages=INTEGER, average=NUMBER,
        charsPerMessage=NUMBER, members=seq(PERSON)), facts=obj(note=TEXT, sampleFloor=INTEGER)),
    "cross.lengthCrowd/personal": OutputSchema(obj(messages=INTEGER), facts=EMPTY),
    "cross.titleBehavior/main": OutputSchema(obj(label=TEXT, people=INTEGER, messages=INTEGER, average=NUMBER,
        charsPerMessage=NUMBER, members=seq(PERSON)), facts=obj(note=TEXT, sampleFloor=INTEGER)),
    "cross.titleBehavior/personal": OutputSchema(obj(messages=INTEGER), facts=EMPTY),
    "cross.botHuman/main": OutputSchema(obj(label=TEXT, people=INTEGER, share=NUMBER), facts=obj(note=TEXT, totalMessages=INTEGER)),
    "cross.botHuman/personal": OutputSchema(obj(messages=INTEGER, humanMessages=INTEGER), facts=EMPTY),
    "cross.deadAirBond/main": OutputSchema(obj(label=TEXT, people=INTEGER, chances=INTEGER, cold=INTEGER, members=seq(PERSON)),
        facts=obj(note=TEXT, observations=seq(obj(pid=PERSON, chances=INTEGER, cold=INTEGER)))),
    "cross.deadAirBond/personal": OutputSchema(obj(chance=INTEGER), facts=EMPTY),
    "cross.timeCrowd/main": OutputSchema(obj(people=INTEGER, members=seq(PERSON)), facts=obj(note=TEXT)),
    "cross.timeCrowd/personal": OutputSchema(obj(bucket=TEXT, total=INTEGER), facts=EMPTY),
    "cross.emojiHour/main": OutputSchema(obj(messages=INTEGER, amount=INTEGER), facts=obj(note=TEXT)),
    "cross.emojiHour/personal": OutputSchema(obj(bucket=TEXT, messages=INTEGER), facts=EMPTY),
    "cross.imageHour/main": OutputSchema(obj(messages=INTEGER, amount=INTEGER), facts=obj(note=TEXT)),
    "cross.imageHour/personal": OutputSchema(obj(bucket=TEXT, messages=INTEGER), facts=EMPTY),
    "cross.repeatNet/main": OutputSchema(facts=obj(note=TEXT), person_nodes=True),
    "cross.typeHour/main": OutputSchema(obj(top=TEXT, messages=INTEGER, counts=seq(obj(kind=TEXT, count=INTEGER))), facts=obj(note=TEXT)),
    "cross.typeHour/personal": OutputSchema(obj(bucket=TEXT, top=TEXT, messages=INTEGER), facts=EMPTY),
})
_SCHEMAS.update({
    "topic.surge/main": OutputSchema(obj(text=TEXT, day=TEXT, z=NUMBER), facts=obj(note=TEXT,
        candidates=seq(obj(word=TEXT, day=TEXT, count=INTEGER, z=NUMBER, mean=NUMBER, deviation=NUMBER, total=INTEGER)))),
    "topic.surge/personal": OutputSchema(obj(word=TEXT, day=TEXT, z=NUMBER), facts=EMPTY),
    "topic.answerRate/main": OutputSchema(facts=obj(note=TEXT, delaysSeconds=seq(NUMBER)), detail=obj(label=TEXT)),
    "topic.proper/main": OutputSchema(facts=obj(note=TEXT)),
    "topic.cooccur/main": OutputSchema(obj(**{"from": TEXT, "to": TEXT}, count=INTEGER, leftCount=INTEGER, rightCount=INTEGER),
        facts=obj(note=TEXT, populationWords=seq(TEXT), eligibleMessages=INTEGER)),
    "topic.cooccur/personal": OutputSchema(obj(left=TEXT, right=TEXT, pairs=INTEGER), facts=EMPTY),
    "topic.migration/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT,
        transitions=seq(obj(**{"from": TEXT, "to": TEXT}, jaccard=NUMBER, shared=INTEGER, fresh=INTEGER, removed=INTEGER,
                            beforeWords=seq(TEXT), afterWords=seq(TEXT))))),
    "topic.migration/personal": OutputSchema(obj(months=INTEGER, shared=INTEGER, fresh=INTEGER, removed=INTEGER), facts=EMPTY),
    "topic.sentiment/main": OutputSchema(obj(positive=INTEGER, negative=INTEGER), facts=obj(note=TEXT)),
    "topic.sentiment/personal": OutputSchema(obj(positive=INTEGER, negative=INTEGER), facts=EMPTY),
    "topic.linkType/main": OutputSchema(facts=obj(note=TEXT)),
    "topic.linkType/personal": OutputSchema(obj(type=TEXT, total=INTEGER, kinds=INTEGER), facts=EMPTY),
    "topic.cluster/main": OutputSchema(facts=obj(note=TEXT, populationWords=seq(TEXT), eligibleMessages=INTEGER, minimumCooccurrences=INTEGER)),
})
_SCHEMAS.update({
    "cmp.monthOverMonth/main": OutputSchema(obj(**{"from": TEXT, "to": TEXT}, before=INTEGER, after=INTEGER),
        facts=obj(note=TEXT, months=seq(TEXT), excludedFirstMonth=TEXT, startDayLimit=INTEGER)),
    "cmp.monthOverMonth/personal": OutputSchema(obj(**{"from": TEXT, "to": TEXT}, before=INTEGER, after=INTEGER, months=INTEGER,
        transitions=seq(obj(**{"from": TEXT, "to": TEXT}, before=INTEGER, after=INTEGER, change=NUMBER, state=TEXT))), facts=EMPTY),
    "cmp.oneDayKing/main": OutputSchema(obj(pid=PERSON, ts=INTEGER, text=TEXT), facts=obj(note=TEXT)),
    "cmp.oneDayKing/personal": OutputSchema(obj(day=INTEGER, days=INTEGER), facts=EMPTY),
    "cmp.monthlyChampion/main": OutputSchema(obj(x=TEXT, pid=PERSON), facts=obj(note=TEXT)),
    "cmp.monthlyChampion/personal": OutputSchema(obj(wins=INTEGER, month=TEXT, value=INTEGER), facts=EMPTY),
    "cmp.halfYear/main": OutputSchema(obj(metric=TEXT, before=NUMBER, after=NUMBER, unit=TEXT),
        facts=obj(note=TEXT, firstDays=INTEGER, secondDays=INTEGER, middleDate=TEXT)),
    "cmp.halfYear/personal": OutputSchema(obj(before=INTEGER, after=INTEGER, middle=INTEGER), facts=EMPTY),
    "cmp.qaRole/main": OutputSchema(obj(**{"from": PERSON, "to": PERSON}, eligible=BOOLEAN),
        facts=obj(note=TEXT, minimumPairCount=INTEGER, fallbackToAll=BOOLEAN)),
    "cmp.qaRole/personal": OutputSchema(obj(asked=INTEGER, answered=INTEGER, partner=PERSON, partnerTimes=INTEGER), facts=EMPTY),
    "cmp.weekly/main": OutputSchema(obj(people=INTEGER, week=INTEGER), facts=obj(note=TEXT)),
    "cmp.weekly/personal": OutputSchema(obj(week=INTEGER, weeks=INTEGER, total=INTEGER), facts=EMPTY),
})
_SCHEMAS.update({
    "play.undercover/main": OutputSchema(obj(messages=INTEGER, words=INTEGER, distinct=INTEGER, minimumMessages=INTEGER, minimumWords=INTEGER)),
    "play.stickerCup/main": OutputSchema(obj(label=TEXT, topSender=PERSON, senders=seq(obj(pid=PERSON, count=INTEGER)))),
    "play.stickerCup/personal": OutputSchema(obj(token=TEXT, distinct=INTEGER, total=INTEGER), facts=EMPTY),
    "play.mbti/main": OutputSchema(obj(value=TEXT, type=TEXT, edge=BOOLEAN, messageCount=INTEGER,
        axes=obj(EI=NUMBER, SN=NUMBER, TF=NUMBER, JP=NUMBER)),
        facts=obj(note=TEXT, cohortPeople=INTEGER, cutoffs=obj(EI=NUMBER, SN=NUMBER, TF=NUMBER, JP=NUMBER))),
})
for _domain, _ids in {
    "group": ("profile", "span", "volume", "filter", "identity", "resources", "notices"),
    "qa": ("seqGap", "emptyRef", "cardParse", "missingField", "videoDuration", "systemShare"),
}.items():
    for _id in _ids:
        _SCHEMAS[f"{_domain}.{_id}/main"] = OutputSchema(facts=obj(note=TEXT), detail=CHECK)

_SCHEMAS.update({
    "rel.closest/main": OutputSchema(obj(a=PERSON, b=PERSON), facts=obj(note=TEXT)),
    "rel.closest/personal": OutputSchema(obj(partner=PERSON, total=INTEGER), facts=EMPTY),
    "rel.intimate/main": OutputSchema(obj(a=PERSON, b=PERSON), facts=obj(note=TEXT)),
    "rel.intimate/personal": OutputSchema(obj(partner=PERSON, total=INTEGER), facts=EMPTY),
    "rel.interact/main": OutputSchema(obj(a=PERSON, b=PERSON), facts=obj(note=TEXT)),
    "rel.interact/personal": OutputSchema(obj(partner=PERSON, total=INTEGER), facts=EMPTY),
    "rel.oneArrow/main": OutputSchema(obj(**{"from": PERSON, "to": PERSON}, back=INTEGER), facts=obj(note=TEXT)),
    "rel.oneArrow/personal": OutputSchema(obj(to=PERSON, back=INTEGER), facts=EMPTY),
    "rel.hobby/main": OutputSchema(obj(**{"from": PERSON, "to": PERSON}, sharedPids=seq(PERSON), sharedCount=INTEGER), facts=obj(note=TEXT, referencePeople=seq(PERSON))),
    "rel.hobby/personal": OutputSchema(obj(**{"with": PERSON}), facts=EMPTY),
    "rel.cold/main": OutputSchema(obj(count=INTEGER)),
    "person.twin/main": OutputSchema(obj(**{"from": PERSON, "to": PERSON}), facts=obj(note=TEXT, referencePeople=seq(PERSON), means=seq(NUMBER, 9), deviations=seq(NUMBER, 9))),
    "person.twin/personal": OutputSchema(obj(like=PERSON, vector=seq(NUMBER, 9)), facts=EMPTY),
    "person.rename/main": OutputSchema(obj(names=seq(TEXT), eligible=BOOLEAN, messageCount=INTEGER), facts=obj(note=TEXT)),
    "person.air/main": OutputSchema(obj(count=INTEGER, days=INTEGER), facts=obj(note=TEXT)),
    "person.roster/main": OutputSchema(obj(chars=INTEGER, days=INTEGER, first=TEXT, first_ts=INTEGER, aliases=seq(TEXT), title=TEXT), facts=obj(note=TEXT)),
    "person.avatar/main": OutputSchema(obj(uin=TEXT, hasAddress=BOOLEAN), facts=obj(note=TEXT)),
    "pack.inventory/main": OutputSchema(facts=obj(note=TEXT), detail=obj(label=TEXT, ok=BOOLEAN, share=NUMBER)),
    "pack.top/main": OutputSchema(obj(label=TEXT, users=INTEGER, members=seq(PERSON), bytes=INTEGER, first_ts=INTEGER, imageUrl=TEXT)),
    "pack.top/personal": OutputSchema(obj(md5=TEXT, distinct=INTEGER, total=INTEGER, imageUrl=TEXT), facts=EMPTY),
    "pack.spread/main": OutputSchema(obj(a=PERSON, b=PERSON, hours=NUMBER, samplesHours=seq(NUMBER)), facts=obj(note=TEXT)),
    "pack.spread/personal": OutputSchema(obj(spread=INTEGER, median=NUMBER, partner=PERSON, partnerTimes=INTEGER), facts=EMPTY),
    "pack.favorite/main": OutputSchema(obj(md5=TEXT, total=INTEGER, eligible=BOOLEAN), facts=obj(note=TEXT)),
    "pack.timeline/main": OutputSchema(obj(new=INTEGER), facts=obj(note=TEXT)),
    "pack.timeline/personal": OutputSchema(obj(month=INTEGER, months=INTEGER, total=INTEGER, groupNew=INTEGER), facts=EMPTY),
    "pack.space/main": OutputSchema(facts=obj(note=TEXT), detail=obj(label=TEXT, ok=BOOLEAN)),
    "meme.hot/main": OutputSchema(obj(label=TEXT, **dict(MEME_CANDIDATE.fields)),
        facts=obj(note=TEXT, total=INTEGER, verdicts=seq(obj(label=TEXT, count=INTEGER)))),
    "meme.hot/personal": OutputSchema(obj(text=TEXT, candidates=INTEGER), facts=EMPTY),
    "meme.repeat/main": OutputSchema(obj(label=TEXT, members=seq(PERSON), senders=INTEGER, initiator=PERSON, ts=INTEGER, durationSeconds=NUMBER)),
    "meme.repeat/personal": OutputSchema(obj(segments=INTEGER, followed=INTEGER), facts=EMPTY),
    "meme.verdicts/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT)),
    "meme.verdicts/personal": OutputSchema(obj(verdict=TEXT, verdicts=INTEGER, total=INTEGER), facts=EMPTY),
    "meme.stats/main": OutputSchema(facts=obj(note=TEXT, allCandidates=seq(MEME_CANDIDATE), suppressedCandidates=seq(MEME_CANDIDATE)), detail=obj(label=TEXT, ok=BOOLEAN)),
    "meme.shortStats/main": OutputSchema(facts=obj(note=TEXT), detail=obj(label=TEXT, ok=BOOLEAN)),
    "meme.numericStats/main": OutputSchema(facts=obj(note=TEXT), detail=obj(label=TEXT, ok=BOOLEAN)),
    "word.abbrev/main": OutputSchema(obj(word=TEXT, label=TEXT), facts=obj(note=TEXT)),
    "word.kaomoji/main": OutputSchema(obj(word=TEXT, label=TEXT), facts=obj(note=TEXT)),
    "word.emojiPos/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT)),
    "word.emojiPos/personal": OutputSchema(obj(pos=TEXT, total=INTEGER, kinds=INTEGER), facts=EMPTY),
    "word.habit/main": OutputSchema(obj(preferences=seq(obj(word=TEXT, score=NUMBER, count=INTEGER))), facts=obj(note=TEXT)),
    "word.punctPersona/main": OutputSchema(obj(label=TEXT, vector=seq(NUMBER, 17)), facts=obj(note=TEXT)),
    "word.pairs/main": OutputSchema(obj(a=TEXT, b=TEXT, ab=TEXT, pmi=NUMBER, score=NUMBER), facts=obj(note=TEXT)),
    "word.pairs/personal": OutputSchema(obj(pairs=INTEGER, best=TEXT), facts=EMPTY),
    "emote.overview/main": OutputSchema(facts=obj(note=TEXT), detail=obj(label=TEXT, people=INTEGER, share=NUMBER)),
    "emote.mix/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT)),
    "emote.mix/personal": OutputSchema(obj(kind=TEXT, total=INTEGER, kinds=INTEGER), facts=EMPTY),
    "emote.people/main": OutputSchema(obj(label=TEXT, share=NUMBER), facts=obj(note=TEXT, people=INTEGER)),
    "emote.people/personal": OutputSchema(obj(kinds=INTEGER), facts=EMPTY),
    "emote.bare/main": OutputSchema(obj(people=INTEGER, share=NUMBER), facts=obj(note=TEXT, byPerson=seq(obj(pid=PERSON, count=INTEGER)))),
    "emote.multi/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT)),
    "emote.multi/personal": OutputSchema(obj(messages=INTEGER, emoji=INTEGER), facts=EMPTY),
    "emote.byHour/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT)),
    "emote.byHour/personal": OutputSchema(obj(hour=INTEGER, total=INTEGER, buckets=INTEGER), facts=EMPTY),
    "emote.byMonth/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT)),
    "emote.byMonth/personal": OutputSchema(obj(month=TEXT, total=INTEGER, buckets=INTEGER), facts=EMPTY),
    "emote.byWeek/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT)),
    "emote.byWeek/personal": OutputSchema(obj(weekday=INTEGER, total=INTEGER, buckets=INTEGER), facts=EMPTY),
    "emote.heat/main": OutputSchema(obj(x=TEXT, y=TEXT), facts=obj(note=TEXT)),
    "emote.heat/personal": OutputSchema(obj(weekday=INTEGER, hour=INTEGER), facts=EMPTY),
    "emote.ribbon/main": OutputSchema(facts=obj(note=TEXT)),
    "emote.ribbon/personal": OutputSchema(obj(day=INTEGER, days=INTEGER), facts=EMPTY),
    "hist.necro/main": OutputSchema(obj(pid=PERSON, replyPid=PERSON, ts=INTEGER, sample=TEXT, days=NUMBER), facts=obj(note=TEXT)),
    "hist.necro/personal": OutputSchema(obj(ref=INTEGER, times=INTEGER, replyPid=PERSON), facts=EMPTY),
    "hist.types/main": OutputSchema(obj(**{key: NUMBER for key in ("text", "image", "sticker", "face", "card", "forward", "video", "audio", "file", "system", "wallet", "empty")},
        counts=obj(**{key: INTEGER for key in ("text", "image", "sticker", "face", "card", "forward", "video", "audio", "file", "system", "wallet", "empty")})), facts=obj(note=TEXT)),
    "hist.types/personal": OutputSchema(obj(kind=TEXT, kinds=INTEGER, total=INTEGER), facts=EMPTY),
    "hist.system/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT)),
    "hist.system/personal": OutputSchema(obj(event=TEXT, total=INTEGER), facts=EMPTY),
    "media.hotImage/main": OutputSchema(obj(label=TEXT, topSender=PERSON)),
    "media.hotImage/personal": OutputSchema(obj(md5=TEXT, distinct=INTEGER), facts=EMPTY),
    "media.biggest/main": OutputSchema(obj(pid=PERSON, ts=INTEGER, filename=TEXT), facts=obj(note=TEXT)),
    "media.biggest/personal": OutputSchema(obj(size=INTEGER), facts=EMPTY),
    "media.dedup/main": OutputSchema(obj(ratio=NUMBER), facts=obj(note=TEXT), detail=obj(label=TEXT)),
    "media.shareTitles/main": OutputSchema(obj(word=TEXT, label=TEXT), facts=obj(note=TEXT)),
    "media.spaceTrend/main": OutputSchema(obj(bytes=INTEGER), facts=obj(note=TEXT)),
    "media.spaceTrend/personal": OutputSchema(obj(month=TEXT, months=INTEGER), facts=EMPTY),
    "media.fileTypes/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT, extensions=seq(obj(ext=TEXT, count=INTEGER)))),
    "media.fileTypes/personal": OutputSchema(obj(group=TEXT, exts=INTEGER, total=INTEGER), facts=EMPTY),
    "media.fileSize/main": OutputSchema(obj(filename=TEXT)),
    "rec.longest/main": OutputSchema(obj(pid=PERSON, ts=INTEGER, text=TEXT), facts=obj(note=TEXT)),
    "rec.longest/personal": OutputSchema(obj(chars=INTEGER, ts=INTEGER), facts=EMPTY),
    "rec.busiestMinute/main": OutputSchema(obj(people=INTEGER, ts=INTEGER, text=TEXT), facts=obj(note=TEXT)),
    "rec.busiestMinute/personal": OutputSchema(obj(minute=INTEGER, total=INTEGER), facts=EMPTY),
    "rec.sameSecond/main": OutputSchema(obj(members=seq(PERSON), ts=INTEGER, text=TEXT), facts=obj(note=TEXT)),
    "rec.sameSecond/personal": OutputSchema(obj(second=INTEGER, people=INTEGER), facts=EMPTY),
    "rec.topText/main": OutputSchema(obj(label=TEXT)),
    "rec.topText/personal": OutputSchema(obj(text=TEXT, matching=INTEGER, group=INTEGER), facts=EMPTY),
    "rec.emojiBomb/main": OutputSchema(facts=obj(note=TEXT, total=INTEGER,
        best=obj(pid=PERSON, count=INTEGER, text=TEXT, ts=INTEGER))),
    "emoji.top/main": OutputSchema(obj(label=TEXT, users=INTEGER)),
    "emoji.top/personal": OutputSchema(obj(glyph=TEXT, distinct=INTEGER, total=INTEGER), facts=EMPTY),
    "emoji.mood/main": OutputSchema(obj(x=TEXT), facts=obj(note=TEXT)),
    "emoji.mood/personal": OutputSchema(obj(cat=TEXT, total=INTEGER), facts=EMPTY),
    "emoji.diversity/main": OutputSchema(obj(x=TEXT), facts=obj(note=TEXT, occurrences=INTEGER,
        distinct=INTEGER, top30Share=NUMBER, gini=NUMBER, entropy=NUMBER)),
    "emoji.diversity/personal": OutputSchema(obj(distinct=INTEGER, total=INTEGER), facts=EMPTY),
    "market.top/main": OutputSchema(obj(label=TEXT, users=INTEGER)),
    "market.top/personal": OutputSchema(obj(label=TEXT, distinct=INTEGER), facts=EMPTY),
    "market.package/main": OutputSchema(obj(x=TEXT, package=INTEGER, distinct=INTEGER), facts=obj(note=TEXT)),
    "market.package/personal": OutputSchema(obj(package=INTEGER, packages=INTEGER, total=INTEGER), facts=EMPTY),
    "face.top/main": OutputSchema(obj(label=TEXT, users=INTEGER)),
    "face.top/personal": OutputSchema(obj(label=TEXT, distinct=INTEGER), facts=EMPTY),
    "face.mood/main": OutputSchema(obj(x=TEXT), facts=obj(note=TEXT)),
    "face.mood/personal": OutputSchema(obj(mood=TEXT, total=INTEGER), facts=EMPTY),
    "face.diversity/main": OutputSchema(obj(x=TEXT), facts=obj(note=TEXT, occurrences=INTEGER,
        distinct=INTEGER, perPerson=NUMBER, gini=NUMBER)),
    "face.diversity/personal": OutputSchema(obj(distinct=INTEGER, total=INTEGER), facts=EMPTY),
    "media.cards/main": OutputSchema(obj(label=TEXT)),
    "media.cards/personal": OutputSchema(obj(app=TEXT, total=INTEGER), facts=EMPTY),
    "media.links/main": OutputSchema(obj(label=TEXT)),
    "media.links/personal": OutputSchema(obj(domain=TEXT, hosts=INTEGER, total=INTEGER), facts=EMPTY),
    "meme.short/main": OutputSchema(obj(label=TEXT, senders=INTEGER, inDict=BOOLEAN)),
    "meme.short/personal": OutputSchema(obj(text=TEXT, candidates=INTEGER), facts=EMPTY),
    "meme.numeric/main": OutputSchema(obj(label=TEXT, senders=INTEGER, bareRatio=NUMBER)),
    "meme.numeric/personal": OutputSchema(obj(text=TEXT, candidates=INTEGER), facts=EMPTY),
    "meme.chain/main": OutputSchema(obj(label=TEXT, text=TEXT, senders=INTEGER,
        durationSeconds=NUMBER, ts=INTEGER, initiator=PERSON)),
    "meme.chain/personal": OutputSchema(obj(segments=INTEGER, best=INTEGER), facts=EMPTY),
    "time.rhythm/main": OutputSchema(obj(label=TEXT, score=NUMBER, messages=INTEGER)),
    "time.night/main": OutputSchema(obj(numerator=INTEGER, denominator=INTEGER), facts=obj(note=TEXT, total=INTEGER, numerator=INTEGER, denominator=INTEGER)),
    "time.weekend/main": OutputSchema(obj(label=TEXT)),
    "time.golden/main": OutputSchema(obj(ts=INTEGER, time=TEXT, text=TEXT), facts=obj(note=TEXT)),
    "time.golden/personal": OutputSchema(obj(start=INTEGER, count=INTEGER), facts=EMPTY),
    "time.lunch/main": OutputSchema(facts=obj(note=TEXT)),
    "time.allNight/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT, delta=TEXT)),
    "time.allNight/personal": OutputSchema(obj(nights=INTEGER, after=NUMBER, before=NUMBER), facts=EMPTY),
    "time.drift/main": OutputSchema(obj(x=TEXT), facts=obj(note=TEXT, axis=TEXT)),
    "time.drift/personal": OutputSchema(obj(months=INTEGER, worst=NUMBER), facts=EMPTY),
    "time.hour/main": OutputSchema(obj(x=TEXT), facts=obj(note=TEXT)),
    "time.hour/personal": OutputSchema(obj(hour=INTEGER, total=INTEGER, bins=seq(INTEGER, 24)), facts=EMPTY),
    "time.weekday/main": OutputSchema(obj(x=TEXT), facts=obj(note=TEXT)),
    "time.weekday/personal": OutputSchema(obj(weekday=INTEGER, total=INTEGER, bins=seq(INTEGER, 7)), facts=EMPTY),
    "time.month/main": OutputSchema(obj(x=TEXT), facts=obj(note=TEXT)),
    "time.month/personal": OutputSchema(obj(month=TEXT, total=INTEGER, bins=seq(INTEGER), labels=seq(TEXT)), facts=EMPTY),
    "time.early/main": OutputSchema(obj(numerator=INTEGER, denominator=INTEGER), facts=obj(note=TEXT, total=INTEGER, numerator=INTEGER, denominator=INTEGER)),
    "msg.latency/main": OutputSchema(),
    "msg.deadAir/main": OutputSchema(),
    "msg.flood/main": OutputSchema(obj(longest=INTEGER, segments=INTEGER, messages=INTEGER,
                                       ts=INTEGER, end_ts=INTEGER, text=TEXT)),
    "msg.longPost/main": OutputSchema(facts=obj(note=TEXT, total=INTEGER,
        record=obj(who=TEXT, chars=INTEGER, time=TEXT, text=TEXT))),
    "msg.short/main": OutputSchema(),
    "msg.punct/main": OutputSchema(),
    "msg.typing/main": OutputSchema(),
    "msg.particle/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT)),
    "msg.count/main": OutputSchema(),
    "msg.chars/main": OutputSchema(),
    "msg.avgChars/main": OutputSchema(),
    "msg.recall/main": OutputSchema(),
    "msg.lengthDist/main": OutputSchema(facts=obj(note=TEXT, total=INTEGER,
        groupBins=seq(obj(label=TEXT, value=INTEGER, display=TEXT)))),
    "msg.lengthHour/main": OutputSchema(obj(x=TEXT), facts=obj(note=TEXT)),
    "msg.lengthHour/personal": OutputSchema(obj(bucket=TEXT, total=INTEGER), facts=EMPTY),
    "word.cloud/main": OutputSchema(obj(sample=TEXT, topSenderPid=PERSON, samples=seq(TEXT), senders=seq(obj(pid=PERSON,count=INTEGER))), facts=obj(truncated=BOOLEAN, totalOccurrences=INTEGER)),
    "word.cloud/dedup": OutputSchema(obj(sample=TEXT, topSenderPid=PERSON, samples=seq(TEXT), senders=seq(obj(pid=PERSON,count=INTEGER))), facts=obj(truncated=BOOLEAN, totalOccurrences=INTEGER)),
    "social.focus/main": OutputSchema(obj(target=PERSON)),
    "social.triad/main": OutputSchema(facts=obj(note=TEXT)),
    "social.at/main": OutputSchema(facts=obj(note=TEXT), person_nodes=True),
    "social.reply/main": OutputSchema(facts=obj(note=TEXT), person_nodes=True),
    "social.isolated/main": OutputSchema(obj(messages=INTEGER)),
    "social.community/main": OutputSchema(obj(members=seq(PERSON)), facts=obj(note=TEXT), person_nodes=True),
    "social.balance/main": OutputSchema(obj(a=PERSON, b=PERSON, balance=NUMBER, forward=INTEGER, backward=INTEGER), facts=obj(note=TEXT)),
    "social.balance/personal": OutputSchema(obj(partner=PERSON, partnerName=TEXT, total=INTEGER), facts=EMPTY),
    "social.arrow/main": OutputSchema(obj(a=PERSON, b=PERSON), facts=obj(note=TEXT)),
    "social.arrow/personal": OutputSchema(obj(target=PERSON, targetName=TEXT), facts=EMPTY),
    "social.repeatFaction/main": OutputSchema(obj(a=PERSON, b=PERSON), facts=obj(note=TEXT)),
    "social.repeatFaction/personal": OutputSchema(obj(events=INTEGER), facts=EMPTY),
    "social.interactVerbs/main": OutputSchema(obj(x=TEXT), facts=obj(note=TEXT)),
    "social.interactVerbs/personal": OutputSchema(obj(verb=TEXT, verbs=INTEGER, total=INTEGER), facts=EMPTY),
})
for _domain, _ids in {
    "cmp": ("stability", "imageTextRatio"),
    "emoji": ("count",), "emote": ("count",), "face": ("count",), "market": ("count",),
    "media": ("space", "imageCount"),
    "meme": ("repeatFollowers", "repeatInitiators"),
    "pack": ("count", "people", "solo", "density"),
    "person": ("ghost",),
    "rec": ("copyPaste", "repetitive", "imageBurst", "floodKing", "sameMillisecond"),
    "rel": ("ignored", "chain", "selfReply", "pet", "replyTendency"),
    "social": ("pagerank", "cited", "bridge", "forward", "replySent", "replyRecv", "atSent", "atRecv", "linkCount", "interactSent", "interactRecv"),
    "topic": ("question",),
    "word": ("density", "repeatInMsg", "punctOnly"),
}.items():
    for _id in _ids:
        _SCHEMAS[f"{_domain}.{_id}/main"] = OutputSchema()

for _id in ("gini", "pareto", "entropy", "hhi", "density", "lengthEntropy", "textEntropy"):
    _SCHEMAS[f"struct.{_id}/main"] = OutputSchema(facts=obj(note=TEXT), detail=obj(label=TEXT))
_SCHEMAS.update({
    "struct.zipf/main": OutputSchema(obj(label=TEXT, word=TEXT), facts=obj(note=TEXT, slope=NUMBER, intercept=NUMBER)),
    "struct.zipf/personal": OutputSchema(obj(words=INTEGER, distinct=INTEGER), facts=EMPTY),
    "struct.repeatPower/main": OutputSchema(obj(label=TEXT), facts=obj(note=TEXT)),
    "struct.repeatPower/personal": OutputSchema(obj(segments=INTEGER, longest=INTEGER), facts=EMPTY),
    "life.curve/main": OutputSchema(obj(label=NUMBER), facts=obj(note=TEXT)),
    "life.curve/personal": OutputSchema(obj(day=INTEGER, days=INTEGER), facts=EMPTY),
    "life.activePeople/main": OutputSchema(facts=obj(note=TEXT)),
    "life.activePeople/personal": OutputSchema(obj(days=INTEGER, span=INTEGER), facts=EMPTY),
    "life.concentration/main": OutputSchema(obj(label=INTEGER), facts=obj(note=TEXT)),
    "life.concentration/personal": OutputSchema(obj(days=INTEGER), facts=EMPTY),
    "life.silence/main": OutputSchema(obj(pid=PERSON, sourcePid=PERSON, ts=INTEGER, end_ts=INTEGER), facts=obj(note=TEXT)),
    "life.silence/personal": OutputSchema(obj(gaps=INTEGER, hours=NUMBER), facts=EMPTY),
    "life.revival/main": OutputSchema(obj(**{"from": PERSON}, longestHours=NUMBER, hours=NUMBER), facts=obj(note=TEXT)),
    "life.revival/personal": OutputSchema(obj(times=INTEGER, hours=NUMBER), facts=EMPTY),
    "life.monthlyPeople/main": OutputSchema(facts=obj(note=TEXT)),
    "life.monthlyPeople/personal": OutputSchema(obj(months=INTEGER), facts=EMPTY),
    "life.cohort/main": OutputSchema(obj(label=TEXT, people=INTEGER, average=NUMBER, averageChars=NUMBER, nightShare=NUMBER), facts=obj(note=TEXT, delta=TEXT)),
    "life.cohort/personal": OutputSchema(obj(mine=INTEGER, cohort=NUMBER, people=INTEGER), facts=EMPTY),
    "life.phase/main": OutputSchema(obj(label=TEXT, change=NUMBER, turning=BOOLEAN), facts=obj(note=TEXT, threshold=NUMBER)),
    "life.phase/personal": OutputSchema(obj(**{"from": TEXT, "to": TEXT}, months=INTEGER), facts=EMPTY),
    "life.span/main": OutputSchema(obj(label=TEXT, minDays=INTEGER, maxDays=INTEGER),
        facts=obj(note=TEXT, people=INTEGER, medianDays=NUMBER)),
    "life.span/personal": OutputSchema(obj(first=INTEGER, last=INTEGER), facts=EMPTY),
    "life.halfLife/main": OutputSchema(obj(label=TEXT, minDays=INTEGER, maxDays=INTEGER),
        facts=obj(note=TEXT, people=INTEGER, medianDays=NUMBER, quietPeople=INTEGER, thresholdDays=INTEGER)),
    "life.halfLife/personal": OutputSchema(obj(last=INTEGER, end=INTEGER), facts=EMPTY),
})

STORY_RECORD = obj(pid=PERSON, sourcePid=PERSON, members=seq(PERSON), value=NUMBER,
                   ts=INTEGER, end_ts=INTEGER, text=TEXT, truncated=BOOLEAN, people=INTEGER)
for _schema in ("rec.longest/main", "rec.busiestMinute/main", "rec.sameSecond/main", "time.golden/main",
                "life.silence/main", "hist.necro/main", "cmp.oneDayKing/main", "msg.longPost/main"):
    from dataclasses import replace
    _old = _SCHEMAS[_schema]
    _SCHEMAS[_schema] = replace(_old, facts=obj(**dict(_old.facts.fields), records=seq(STORY_RECORD)))

def _extend_schema(key, *, extra=None, facts=None):
    from dataclasses import replace
    old = _SCHEMAS[key]
    _SCHEMAS[key] = replace(old,
        extra=obj(**{**dict(old.extra.fields), **(extra or {})}),
        facts=obj(**{**dict(old.facts.fields), **(facts or {})}))


SENDER_COUNTS = seq(obj(pid=PERSON, count=INTEGER))
_extend_schema("social.replySent/main", extra=dict(share=NUMBER))
_extend_schema("rel.replyTendency/main", extra=dict(count=INTEGER))
for _key in ("msg.particle/main", "word.kaomoji/main"):
    _extend_schema(_key, extra=dict(senders=SENDER_COUNTS, samples=seq(TEXT)))
_extend_schema("meme.numeric/main", extra=dict(contributors=SENDER_COUNTS, samples=seq(TEXT)))
for _key in ("word.repeatInMsg/main", "topic.question/main", "meme.repeatInitiators/main"):
    _extend_schema(_key, extra=dict(text=TEXT))
_extend_schema("msg.deadAir/main", extra=dict(quietHours=NUMBER, quietSegments=INTEGER), facts=dict(quietHours=NUMBER))
_extend_schema("rec.imageBurst/main", extra=dict(windows=INTEGER))
_extend_schema("rel.chain/main", extra=dict(target=PERSON, targetTimes=INTEGER))
_extend_schema("rel.oneArrow/main", extra=dict(forward=INTEGER, share=NUMBER))
_extend_schema("rel.oneArrow/personal", extra=dict(forward=INTEGER))
_extend_schema("cmp.monthlyChampion/main", facts=dict(podium=seq(obj(month=TEXT, members=SENDER_COUNTS))))
_extend_schema("time.lunch/main", facts=dict(lunch=NUMBER, around=NUMBER))
_extend_schema("pack.favorite/main", extra=dict(imageUrl=TEXT))
_extend_schema("media.hotImage/main", extra=dict(imageUrl=TEXT))
_extend_schema("emoji.top/main", extra=dict(members=seq(PERSON)))
_extend_schema("social.triad/main", facts=dict(examples=seq(seq(PERSON, 3)), triangles=INTEGER, nodes=INTEGER, edges=INTEGER))
_extend_schema("social.isolated/main", facts=dict(minimumDegree=INTEGER, minimumPeople=INTEGER, examples=seq(PERSON)))
for _key in ("time.rhythm/main", "time.weekend/main", "word.punctPersona/main", "play.mbti/main"):
    _extend_schema(_key, facts=dict(typeGroups=seq(obj(label=TEXT, people=INTEGER, examples=seq(PERSON)))))

SCHEMAS = MappingProxyType(_SCHEMAS)


def supports(output, revision):
    return type(revision) is int and revision == output.schemaRevision


def validate_measure(output, measure, people, *, revision=None):
    if output.schema in SCHEMAS and (revision is None or revision == output.schemaRevision):
        SCHEMAS[output.schema].validate(measure, people)
