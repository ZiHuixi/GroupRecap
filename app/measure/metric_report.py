"""Quality and report denominator metrics. No Emit or theme dependencies."""

from .datasets.frozen import freeze


def report_readings(dataset):
    raw = dataset.raw
    s = dataset.selected
    days = sorted(s["days"])
    span = days[-1] - days[0] + 1 if days else 0
    gaps = [(b - a - 1, a) for a, b in zip(days, days[1:])]
    longest = max(gaps, key=lambda row: row[0], default=(0, 0))
    low, high = raw["seq_low"], raw["seq_high"]
    expected = high - low + 1 if low is not None else 0

    def share(a, b):
        return a / b if b else 0.0

    return freeze(
        dict(
            raw=raw,
            selected=s,
            chat=dataset.chat,
            meta=dataset.meta,
            identity=dataset.identity,
            filters=dataset.filters,
            resources=dataset.resources,
            source_bytes=dataset.source_bytes,
            span=span,
            first=days[0] if days else None,
            last=days[-1] if days else None,
            active=len(days),
            quiet=span - len(days),
            longest=longest,
            perDay=share(s["total"], len(days)),
            perPerson=share(s["total"], s["people"]),
            perMessage=share(s["chars"], s["total"]),
            expectedSeq=expected,
            missingSeq=expected - raw["distinct_seqs"],
            seqShare=share(expected - raw["distinct_seqs"], expected),
            referenceShare=share(raw.get("dangling", 0), raw.get("replies", 0)),
            cardShare=share(raw.get("parsed_cards", 0), raw.get("cards", 0)),
            systemShare=share(raw.get("systems", 0), raw["total"]),
            durationShare=share(raw.get("zero_duration", 0), raw.get("durations", 0)),
            videoShare=share(raw.get("zero_video", 0), raw.get("videos", 0)),
        )
    )
