"""Mining candidates and message evidence without named report outputs."""

from dataclasses import dataclass
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from .frozen import freeze


def candidate_data(candidate):
    data = {
        "text": candidate.text,
        "count": candidate.count,
        "senders": candidate.senders,
        "verdict": candidate.verdict,
        "occurrences": int(getattr(candidate, "occurrences", candidate.count)),
        "reuse_episodes": int(getattr(candidate, "reuse_episodes", 0)),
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
    if getattr(candidate, "variants", None):
        data["variants"] = list(candidate.variants)
    if getattr(candidate, "template", None):
        data["template"] = candidate.template
    return data


def _shared_short_aliases(candidates, short, rows):
    """Absorb only short forms explained by the same observed shared core.

    Both miners have different eligibility rules. A complete raw-message pass
    must reproduce each support count and every variant position must overlap
    its core by containment before we join the records. Any scope mismatch or
    separate occurrence keeps the short candidate independent.
    """
    import re
    from ..toolkit.matching import PhraseMatcher

    shared = [row for row in candidates if row.get('source') == 'shared']
    proposals = {}
    for row in short.candidates if short else ():
        variants = {v['text'] for v in row.get('variants', ())} or {row['text']}
        hosts = [host for host in shared if row['text'] != host['text'] and all(
            (term in host['text'] or host['text'] in term)
            and min(len(term), len(host['text'])) / max(len(term), len(host['text'])) >= .65
            for term in variants)]
        if hosts:
            proposals[row['text']] = (row, variants, min(hosts, key=lambda host: (-host['count'], host['text'])))
    if not proposals:
        return set()
    terms = {term for _row, variants, host in proposals.values() for term in (*variants, host['text'])}
    matcher = PhraseMatcher(terms)
    hits, occurrences = defaultdict(set), defaultdict(dict)
    for index, (_pid, _ts, _length, text, _images) in enumerate(rows):
        for term in matcher.matches(text):
            spans = [(match.start(), match.start() + len(term))
                     for match in re.finditer('(?=' + re.escape(term) + ')', text)]
            hits[term].add(index)
            occurrences[term][index] = spans
    absorbed = set()
    for name, (row, variants, host) in proposals.items():
        support = set().union(*(hits[term] for term in variants))
        core = host['text']
        if len(support) != row['count'] or len(hits[core]) != host['count']:
            continue
        if not all(any((left <= start and end <= right) or (start <= left and right <= end)
                       for left, right in occurrences[core].get(index, ()))
                   for term in variants for index, spans in occurrences[term].items() for start, end in spans):
            continue
        absorbed.add(name)
    return absorbed


@dataclass(frozen=True, slots=True)
class CultureDataset:
    mode: str
    candidates: tuple
    suppressed: tuple
    stats: object
    verdicts: object
    rows: tuple
    usage: object = None
    families: tuple = ()
    temporal_evidence: object = None

    @classmethod
    def build(cls, mining, messages, mode, short=None):
        short_candidates = list(short.candidates) if short is not None else (list(mining.items) if mode == "short" else [])
        short_evidence = (getattr(short, "temporal_evidence", {}) or {}) if short is not None else \
                         (getattr(mining, "temporal_evidence", {}) or {})
        if mode == "meme":
            candidates = [candidate_data(c) for c in mining.candidates]
            suppressed = [candidate_data(c) for c in mining.suppressed]
            verdicts = dict(mining.verdict_counts)
            # Both miners apply their own quality gates. Merge exact text once;
            # overlapping miners do not add two counts for the same message.
            known = {row["text"] for row in candidates + suppressed}
            known.update(fragment["text"] for row in candidates if row.get("source") == "family"
                         for fragment in row.get("contains", ()))
            known.update(_shared_short_aliases(candidates, short, messages.rows))
            for row in short.candidates if short else ():
                if row["text"] not in known:
                    temporal = short_evidence.get(row["text"], _empty_short_evidence())
                    extra = dict(text=row["text"], count=row["count"], senders=row["senders"],
                                 verdict=temporal["verdict"], source="short", copypasta=False,
                                 left_slots=[], right_slots=[], contains=[],
                                 occurrences=row.get("occurrences", row["count"]),
                                 reuse_episodes=temporal["reuse_episodes"],
                                 days=temporal["days"], top_share=temporal["top_share"],
                                 burst_share=temporal["burst_share"])
                    if row.get("variants"):
                        extra["variants"] = list(row["variants"])
                    completion = row.get("boundary_completion", row.get("boundaryCompletion"))
                    if completion:
                        extra["boundary_completion"] = dict(completion)
                    for target, source in (("frame_share", "frameShare"), ("frame", "frame"),
                                           ("in_dict", "inDict"), ("link_ratio", "linkRatio")):
                        value = row.get(target, row.get(source))
                        if value is not None:
                            extra[target] = value
                    candidates.append(extra)
                    known.add(row["text"])
                    verdict = temporal["verdict"]
                    verdicts[verdict] = verdicts.get(verdict, 0) + 1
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
                    **(short_evidence.get(c.text, _empty_short_evidence()) if mode == "short" else {}),
                    **({"frame_share": c.frame_share, "frame": c.frame, "link_ratio": c.link_ratio,
                        "in_dict": c.in_dict, "variants": list(getattr(c, "variants", ())) }
                       if mode == "short" else {}),
                    **({"boundary_completion": dict(c.boundary_completion)}
                       if getattr(c, "boundary_completion", None) else {}),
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
            freeze(_candidate_usage(mining, candidates, short, mode, messages.rows)),
            freeze([{k: v for k, v in row.items() if not k.startswith("_")}
                    for row in getattr(mining, "family_records", ())]),
            freeze(short_evidence),
        )


def _usage_from_rows(candidates, rows):
    """Fallback attribution for non-long-meme candidate sets."""
    from ..toolkit.matching import PhraseMatcher

    matcher = PhraseMatcher(row["text"] for row in candidates)
    usage = {}
    for pid, _ts, _length, text, _images in rows:
        if not pid or not text:
            continue
        for phrase in matcher.matches(text):
            senders = usage.setdefault(phrase, {})
            senders[pid] = senders.get(pid, 0) + 1
    return usage


def _candidate_usage(mining, candidates, short, mode, rows):
    """Use miner-scoped support when available, with legacy fallback for mocks."""
    accepted = {row["text"] for row in candidates}
    usage = {text: dict(counts) for text, counts in
             (getattr(mining, "candidate_usage", {}) or {}).items() if text in accepted}
    if short is not None and mode == "meme":
        for text, counts in (getattr(short, "usage", {}) or {}).items():
            if text in accepted and text not in usage:
                usage[text] = dict(counts)
    if not usage and mode != "numeric":
        return _usage_from_rows(candidates, rows)
    return usage


def _empty_short_evidence():
    return {"verdict": "通用短语", "days": 0, "top_share": 1.0,
            "burst_share": 1.0, "reuse_episodes": 0}
