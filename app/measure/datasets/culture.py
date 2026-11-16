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


def _overlapping_shared_groups(candidates, rows, usage, options=None):
    """Join overlapping windows only through repeated complete observations.

    Two windows need two distinct repeated whole-message spellings, covering
    at least 65% of each window's evidence. Every occurrence must overlap in
    those spellings. Complete-link groups prevent a chain of unrelated cores.
    Before joining, both whole-message histograms and the literal core scope
    must reproduce the miner's counts and sender attribution exactly.
    """
    from itertools import combinations
    from ..toolkit.matching import PhraseMatcher
    from ..toolkit.memes import clean_text, normalize_text

    shared = {row['text']: row for row in candidates if row.get('source') == 'shared'}
    # Candidate count is caller-controlled; decline expensive reconciliation
    # outside the bounded shortlist rather than silently truncating evidence.
    if len(shared) > 512:
        return candidates, {}
    variants = {name: {v['text']: int(v['count']) for v in row.get('variants', ())}
                for name, row in shared.items()}
    body_owners = defaultdict(list)
    for name, bodies in variants.items():
        if sum(bodies.values()) == shared[name]['count']:
            for body in bodies:
                body_owners[body].append(name)

    def overlapping(body, first, second):
        def positions(term):
            spans, start = [], 0
            while (start := body.find(term, start)) >= 0:
                spans.append((start, start + len(term)))
                start += 1
            return spans
        left, right = positions(first), positions(second)
        minimum = max(4, (min(len(first), len(second)) + 1) // 2)
        return bool(left and right) and all(
            any(min(end, high) - max(start, low) >= minimum for low, high in other)
            for own, other in ((left, right), (right, left)) for start, end in own)

    witnessed = defaultdict(set)
    for body, names in body_owners.items():
        # A body with many possible owners is weak, expensive evidence.
        if len(names) > 24:
            continue
        for first, second in combinations(sorted(names), 2):
            if (min(variants[first][body], variants[second][body]) >= 2
                    and overlapping(body, first, second)):
                witnessed[first, second].add(body)
    pairs = {pair for pair, bodies in witnessed.items() if len(bodies) >= 2
             and all(sum(variants[name][body] for body in bodies) / shared[name]['count'] >= .65
                     for name in pair)}
    if not pairs:
        return candidates, {}

    wanted = {name for pair in pairs for name in pair}
    matcher = PhraseMatcher(wanted)
    support, body_hits = defaultdict(set), defaultdict(set)
    normalized = {}
    min_len = getattr(options, 'min_len', 2)
    doc_cap = getattr(options, 'doc_cap', 300)
    for index, (pid, _ts, _length, text, images) in enumerate(rows):
        if not pid or not text or (getattr(options, 'pure_text_only', False) and images):
            continue
        body = normalize_text(clean_text(text))
        if not min_len <= len(body) <= doc_cap:
            continue
        hits = matcher.matches(body)
        if not hits:
            continue
        normalized[index] = body
        body_hits[body].add(index)
        for name in hits:
            support[name].add(index)
    valid = set()
    for name in wanted:
        indices = support[name]
        observed = set().union(*(body_hits[body] for body in variants[name]))
        sender_counts = dict(Counter(rows[index][0] for index in indices))
        literal_occurrences = sum(sum(body.startswith(name, start) for start in range(len(body)))
                                  for body in (normalized[index] for index in indices))
        if (len(indices) == shared[name]['count'] and indices == observed
                and all(len(body_hits[body]) == count for body, count in variants[name].items())
                and literal_occurrences == len(indices)
                and literal_occurrences == shared[name].get('occurrences', shared[name]['count'])
                and usage.get(name) is not None and sender_counts == dict(usage[name])):
            valid.add(name)
    pairs = {pair for pair in pairs if set(pair) <= valid}
    groups = []
    for name in sorted(valid, key=lambda name: (-shared[name]['count'], name)):
        for group in groups:
            if all(tuple(sorted((name, other))) in pairs for other in group):
                group.append(name)
                break
        else:
            groups.append([name])

    replacements, removed, grouped_usage = {}, set(), {}
    for group in groups:
        if len(group) < 2:
            continue
        if len({body for name in group for body in variants[name]}) > 24:
            continue
        indices = set().union(*(support[name] for name in group))
        bodies = Counter(normalized[index] for index in indices)
        representative = min(bodies, key=lambda body: (-bodies[body], body))
        # A separately admitted expression with this spelling owns its scope.
        if any(row['text'] == representative and row['text'] not in group for row in candidates):
            continue
        primary = max(group, key=lambda name: (shared[name]['count'], name))
        row = dict(shared[primary])
        people = Counter(rows[index][0] for index in indices)
        stamps = sorted(rows[index][1] for index in indices)
        gap = getattr(options, 'burst_gap_h', 6.) * 3_600_000
        bursts = [1]
        for first, second in zip(stamps, stamps[1:]):
            if second - first > gap:
                bursts.append(1)
            else:
                bursts[-1] += 1
        row.update(text=representative, count=len(indices), senders=len(people),
                   occurrences=len(indices), reuse_episodes=len(bursts), bursts=len(bursts),
                   first_ts=stamps[0], last_ts=stamps[-1],
                   span_hours=(stamps[-1] - stamps[0]) / 3_600_000,
                   days=len({(ts + 8 * 3_600_000) // 86_400_000 for ts in stamps}),
                   top_share=max(people.values()) / len(indices),
                   burst_share=max(bursts) / len(indices),
                   variants=[dict(text=body, count=count) for body, count in sorted(
                       bodies.items(), key=lambda item: (-item[1], item[0]))])
        # Old window-boundary diagnostics do not describe the new whole forms.
        for key in ('self_ratio', 'end_ratio', 'cohesion', 'fixedness', 'burst_duration_h'):
            row.pop(key, None)
        row['left_slots'], row['right_slots'] = [], []
        fragments = {fragment['text']: dict(fragment) for name in group
                     for fragment in shared[name].get('contains', ())}
        for name in group:
            fragments[name] = dict(text=name, n=shared[name]['count'],
                                   senders=shared[name]['senders'])
        row['contains'] = sorted(fragments.values(), key=lambda fragment: (-len(fragment['text']), fragment['text']))
        replacements[primary] = row
        removed.update(set(group) - {primary})
        grouped_usage[representative] = dict(people)
    return [replacements.get(row['text'], row) for row in candidates if row['text'] not in removed], grouped_usage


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
    _candidate_evidence: object = None
    _source_documents: object = None
    _source_options: object = None
    _excluded_texts: tuple = ()

    @classmethod
    def build(cls, mining, messages, mode, short=None):
        from .culture_groups import private_short_data, reconcile_expression_groups
        families = list(getattr(mining, 'family_records', ()))
        stats = dict(mining.stats or {})
        short_candidates = list(short.candidates) if short is not None else (list(mining.items) if mode == "short" else [])
        short_evidence = (getattr(short, "temporal_evidence", {}) or {}) if short is not None else \
                         (getattr(mining, "temporal_evidence", {}) or {})
        if mode == "meme":
            candidates = [candidate_data(c) for c in mining.candidates]
            candidates, grouped_usage = _overlapping_shared_groups(
                candidates, messages.rows, getattr(mining, 'candidate_usage', {}) or {},
                getattr(mining, 'family_options', None))
            suppressed = [candidate_data(c) for c in mining.suppressed]
            verdicts = dict(Counter(row['verdict'] for row in candidates))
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
            grouped_usage = {}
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
        usage = {**_candidate_usage(mining, candidates, short, mode, messages.rows), **grouped_usage}
        if mode == 'meme':
            candidates, usage, families, diagnostics = reconcile_expression_groups(
                candidates, mining, short, messages.rows, usage, families)
            stats.update(diagnostics)
            stats['families'] = [{key: value for key, value in family.items() if not key.startswith('_')}
                                 for family in families]
            verdicts = dict(Counter(row.get('verdict', '') for row in candidates))
        private = private_short_data(mining) if mode == 'short' else ({}, {}, None, ())
        return cls(
            mode,
            freeze(candidates),
            freeze(suppressed),
            freeze(stats),
            freeze(verdicts),
            messages.rows,
            freeze(usage),
            freeze([{k: v for k, v in row.items() if not k.startswith("_")}
                    for row in families]),
            freeze(short_evidence),
            *private,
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
