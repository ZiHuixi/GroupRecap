"""Quality and report denominator metrics. No Emit or theme dependencies."""

from .datasets.frozen import freeze


def _share(numerator, denominator):
    return numerator / denominator if denominator else 0.0


def report_readings(dataset):
    s = dataset.selected
    days = sorted(s["days"])
    span = days[-1] - days[0] + 1 if days else 0
    gaps = [(b - a - 1, a) for a, b in zip(days, days[1:])]
    longest = max(gaps, key=lambda row: row[0], default=(0, 0))
    return freeze(
        dict(
            selected=s,
            chat=dataset.chat,
            meta=dataset.meta,
            identity=dataset.identity,
            filters=dataset.filters,
            source_bytes=dataset.source_bytes,
            span=span,
            first=days[0] if days else None,
            last=days[-1] if days else None,
            active=len(days),
            quiet=span - len(days),
            longest=longest,
            perDay=_share(s["total"], len(days)),
            perPerson=_share(s["total"], s["people"]),
            perMessage=_share(s["chars"], s["total"]),
        )
    )


def quality_readings(raw):
    low, high = raw["seq_low"], raw["seq_high"]
    expected = high - low + 1 if low is not None else 0
    return freeze(dict(
        raw=raw,
        expectedSeq=expected,
        missingSeq=expected - raw["distinct_seqs"],
        seqShare=_share(expected - raw["distinct_seqs"], expected),
        referenceShare=_share(raw.get("dangling", 0), raw.get("replies", 0)),
        cardShare=_share(raw.get("parsed_cards", 0), raw.get("cards", 0)),
        systemShare=_share(raw.get("systems", 0), raw["total"]),
        durationShare=_share(raw.get("zero_duration", 0), raw.get("durations", 0)),
        videoShare=_share(raw.get("zero_video", 0), raw.get("videos", 0)),
    ))
