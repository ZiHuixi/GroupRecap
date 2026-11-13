"""Mining candidates and message evidence without named report outputs."""

from dataclasses import dataclass
from .frozen import freeze


def candidate_data(candidate):
    data = {
        "text": candidate.text,
        "count": candidate.count,
        "senders": candidate.senders,
        "verdict": candidate.verdict,
    }
    for field in (
        "span_hours",
        "days",
        "top_share",
        "self_ratio",
        "end_ratio",
        "cohesion",
        "fixedness",
        "bursts",
        "burst_share",
        "burst_duration_h",
        "score",
        "source",
        "first_ts",
        "last_ts",
        "persona",
        "contained_in",
    ):
        value = getattr(candidate, field, None)
        if value is not None:
            data[field] = value
    data["copypasta"] = bool(getattr(candidate, "is_copypasta", False))
    for field in ("left_slots", "right_slots"):
        data[field] = [{"word": word, "count": n} for word, n in getattr(candidate, field, ())]
    data["contains"] = list(getattr(candidate, "contains", ()))
    return data


@dataclass(frozen=True, slots=True)
class CultureDataset:
    mode: str
    candidates: tuple
    suppressed: tuple
    stats: object
    verdicts: object
    rows: tuple

    @classmethod
    def build(cls, mining, messages, mode, short=None):
        if mode == "meme":
            candidates = [candidate_data(c) for c in mining.candidates]
            suppressed = [candidate_data(c) for c in mining.suppressed]
            verdicts = dict(mining.verdict_counts)
            # Both miners apply their own quality gates. Merge exact text once;
            # overlapping miners do not add two counts for the same message.
            known = {row["text"] for row in candidates + suppressed}
            for row in short.candidates if short else ():
                if row["text"] not in known:
                    candidates.append(dict(text=row["text"], count=row["count"], senders=row["senders"],
                                           verdict="梗", source="short", copypasta=False,
                                           left_slots=[], right_slots=[], contains=[]))
                    known.add(row["text"])
                    verdicts["梗"] = verdicts.get("梗", 0) + 1
        else:
            candidates = [
                dict(
                    text=c.text,
                    count=c.occ,
                    senders=c.senders,
                    **(
                        {"inDict": c.in_dict}
                        if mode == "short"
                        else {"bareRatio": round(c.bare_ratio, 3)}
                    ),
                )
                for c in mining.items
            ]
            suppressed = []
            verdicts = {}
        return cls(
            mode,
            freeze(candidates),
            freeze(suppressed),
            freeze(mining.stats or {}),
            freeze(verdicts),
            messages.rows,
        )
