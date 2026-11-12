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
    def build(cls, mining, messages, mode):
        if mode == "meme":
            candidates = [candidate_data(c) for c in mining.candidates]
            suppressed = [candidate_data(c) for c in mining.suppressed]
            verdicts = mining.verdict_counts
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
