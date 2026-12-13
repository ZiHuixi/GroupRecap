"""Mining candidates and message evidence without named report outputs."""

from dataclasses import dataclass
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from .frozen import freeze
from .culture_support import check_work, observation_db
from ...infra.performance import timed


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


def expression_variants(row, *, text=None):
    variants = [variant for variant in row.get('variants', ())
                if isinstance(variant, dict) and isinstance(variant.get('text'), str)]
    text = text or row.get('text')
    # The shared-literal miner passes whole-message samples to the reconcilers
    # as variants. They are only context when the literal covers every body.
    # Reconciled unions may have members outside the representative's scope.
    if (row.get('source') == 'shared' and row.get('supportScope') != 'validated_bodies'
            and text and all(text in variant['text'] for variant in variants)):
        return []
    return variants


@timed('culture', 'shared_short_aliases')
def _shared_short_aliases(candidates, short, rows, body_weights=None):
    """Absorb only short forms explained by the same observed shared core.

    Both miners have different eligibility rules. A complete raw-message pass
    must reproduce each support count and every variant position must overlap
    its core by containment before we join the records. Any scope mismatch or
    separate occurrence keeps the short candidate independent.
    """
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
    # Counts and containment can be certified independently for each message.
    # Retaining millions of message IDs/spans supplies no additional evidence.
    counts, supports, invalid = Counter(), Counter(), set()
    variant_owners = defaultdict(set)
    for name, (_row, variants, _host) in proposals.items():
        for term in variants:
            variant_owners[term].add(name)
    observations = (body_weights() if body_weights is not None else
                    ((text, 1) for _, _, _, text, _ in rows))
    for index, (text, weight) in enumerate(observations):
        check_work(index)
        occurrences = defaultdict(list)
        for term, start, end in matcher.spans(text):
            occurrences[term].append((start, end))
        for term in occurrences:
            counts[term] += weight
        owners = set().union(*(variant_owners[term] for term in occurrences))
        for name in owners:
            supports[name] += weight
        for name in owners - invalid:
            _row, variants, host = proposals[name]
            core_spans = occurrences.get(host['text'], ())
            if not all(any((left <= start and end <= right) or (start <= left and right <= end)
                           for left, right in core_spans)
                       for term in variants for start, end in occurrences.get(term, ())):
                invalid.add(name)
    absorbed = set()
    for name, (row, variants, host) in proposals.items():
        core = host['text']
        if supports[name] == row['count'] and counts[core] == host['count'] and name not in invalid:
            absorbed.add(name)
    return absorbed


@timed('culture', 'overlapping_shared_groups')
def _overlapping_shared_groups(candidates, rows, usage, options=None):
    """Join overlapping windows only through repeated complete observations.

    Two windows need two distinct repeated whole-message spellings, covering
    at least 65% of each window's evidence. Every occurrence must overlap in
    those spellings. Complete-link groups prevent a chain of unrelated cores.
    Before joining, both whole-message histograms and the literal core scope
    must reproduce the miner's counts and sender attribution exactly.
    """
    from itertools import combinations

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

    return _observed_shared_groups(candidates, rows, usage, options, shared, variants, pairs)


def _observed_shared_groups(candidates, rows, usage, options, shared, variants, pairs):
    """Compare exact row scopes and aggregate unions without Python ID sets."""
    from ..toolkit.matching import PhraseMatcher
    from ..toolkit.memes import clean_text, normalize_text

    wanted = {name for pair in pairs for name in pair}
    matcher = PhraseMatcher(wanted)
    min_len = getattr(options, 'min_len', 2)
    doc_cap = getattr(options, 'doc_cap', 300)
    with observation_db() as db:
        db.executescript('''CREATE TABLE observations(
                idx INTEGER PRIMARY KEY,body TEXT,pid TEXT,ts INTEGER);
            CREATE TABLE hits(name TEXT,idx INTEGER,occ INTEGER,
                PRIMARY KEY(name,idx)) WITHOUT ROWID;
            CREATE TABLE variants(name TEXT,body TEXT,expected INTEGER,
                PRIMARY KEY(name,body)) WITHOUT ROWID;''')
        db.executemany('INSERT INTO variants VALUES(?,?,?)',
            ((name, body, count) for name in wanted for body, count in variants[name].items()))
        for index, (pid, ts, _length, text, images) in enumerate(rows):
            check_work(index)
            if not pid or not text or (getattr(options, 'pure_text_only', False) and images):
                continue
            body = normalize_text(clean_text(text))
            if not min_len <= len(body) <= doc_cap:
                continue
            occurrences = Counter(term for term, _start, _end in matcher.spans(body))
            if not occurrences:
                continue
            db.execute('INSERT INTO observations VALUES(?,?,?,?)', (index, body, pid, ts))
            db.executemany('INSERT INTO hits VALUES(?,?,?)',
                ((name, index, count) for name, count in occurrences.items()))
        db.execute('CREATE INDEX observed_body ON observations(body)')
        db.execute('CREATE INDEX observed_time ON observations(ts)')
        db.commit()
        valid = set()
        for position, name in enumerate(wanted):
            check_work(position)
            count, occurrences = db.execute(
                'SELECT count(*),coalesce(sum(occ),0) FROM hits WHERE name=?', (name,)).fetchone()
            if (count != shared[name]['count'] or occurrences != count
                    or occurrences != shared[name].get('occurrences', shared[name]['count'])):
                continue
            # Symmetric difference of matching rows and declared whole bodies.
            outside = db.execute('''SELECT 1 FROM hits h JOIN observations o ON o.idx=h.idx
                WHERE h.name=? AND NOT EXISTS(SELECT 1 FROM variants v
                    WHERE v.name=? AND v.body=o.body) LIMIT 1''', (name, name)).fetchone()
            missing = db.execute('''SELECT 1 FROM variants v JOIN observations o ON o.body=v.body
                WHERE v.name=? AND NOT EXISTS(SELECT 1 FROM hits h
                    WHERE h.name=? AND h.idx=o.idx) LIMIT 1''', (name, name)).fetchone()
            if outside or missing:
                continue
            wrong_body_count = db.execute('''SELECT 1 FROM variants v WHERE v.name=?
                AND v.expected != (SELECT count(*) FROM observations o WHERE o.body=v.body)
                LIMIT 1''', (name,)).fetchone()
            if wrong_body_count:
                continue
            sender_counts = dict(db.execute('''SELECT o.pid,count(*) FROM hits h
                JOIN observations o ON o.idx=h.idx WHERE h.name=? GROUP BY o.pid''', (name,)))
            if usage.get(name) is not None and sender_counts == dict(usage[name]):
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
        db.execute('CREATE TABLE group_rows(idx INTEGER PRIMARY KEY) WITHOUT ROWID')
        db.create_function('local_day', 1, lambda ts: (ts + 8 * 3_600_000) // 86_400_000)
        for group in groups:
            if len(group) < 2 or len({body for name in group for body in variants[name]}) > 24:
                continue
            db.execute('DELETE FROM group_rows')
            for name in group:
                db.execute('INSERT OR IGNORE INTO group_rows SELECT idx FROM hits WHERE name=?', (name,))
            bodies = dict(db.execute('''SELECT o.body,count(*) FROM group_rows g
                JOIN observations o ON o.idx=g.idx GROUP BY o.body'''))
            representative = min(bodies, key=lambda body: (-bodies[body], body))
            if any(row['text'] == representative and row['text'] not in group for row in candidates):
                continue
            primary = max(group, key=lambda name: (shared[name]['count'], name))
            row = dict(shared[primary])
            people = dict(db.execute('''SELECT o.pid,count(*) FROM group_rows g
                JOIN observations o ON o.idx=g.idx GROUP BY o.pid'''))
            count = sum(bodies.values())
            first_ts = last_ts = previous = None
            bursts = 1
            current_burst = max_burst = 0
            gap = getattr(options, 'burst_gap_h', 6.) * 3_600_000
            for (stamp,) in db.execute('''SELECT o.ts FROM group_rows g
                    JOIN observations o ON o.idx=g.idx ORDER BY o.ts'''):
                if first_ts is None:
                    first_ts = stamp
                if previous is not None and stamp - previous > gap:
                    max_burst = max(max_burst, current_burst)
                    current_burst = 0
                    bursts += 1
                current_burst += 1
                previous = last_ts = stamp
            max_burst = max(max_burst, current_burst)
            days = db.execute('''SELECT count(DISTINCT local_day(o.ts)) FROM group_rows g
                JOIN observations o ON o.idx=g.idx''').fetchone()[0]
            row.update(text=representative, count=count, senders=len(people),
                       occurrences=count, reuse_episodes=bursts, bursts=bursts,
                       first_ts=first_ts, last_ts=last_ts,
                       span_hours=(last_ts - first_ts) / 3_600_000, days=days,
                       top_share=max(people.values()) / count,
                       burst_share=max_burst / count,
                       _shared_body_group=tuple(bodies),
                       variants=[dict(text=body, count=n) for body, n in sorted(
                           bodies.items(), key=lambda item: (-item[1], item[0]))])
            for key in ('self_ratio', 'end_ratio', 'cohesion', 'fixedness', 'burst_duration_h'):
                row.pop(key, None)
            row['left_slots'], row['right_slots'] = [], []
            fragments = {fragment['text']: dict(fragment) for name in group
                         for fragment in shared[name].get('contains', ())}
            for name in group:
                fragments[name] = dict(text=name, n=shared[name]['count'], senders=shared[name]['senders'])
            row['contains'] = sorted(fragments.values(), key=lambda fragment: (-len(fragment['text']), fragment['text']))
            replacements[primary] = row
            removed.update(set(group) - {primary})
            grouped_usage[representative] = people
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
    review_evidence: object = None

    @classmethod
    def build(cls, mining, rows, mode, short=None, *, body_weights=None, review_settings=None, original_texts=None):
        from .culture_groups import absorb_literal_fragments, private_short_data, reconcile_expression_groups
        families = list(getattr(mining, 'family_records', ()))
        stats = dict(mining.stats or {})
        short_candidates = list(short.candidates) if short is not None else (list(mining.items) if mode == "short" else [])
        short_evidence = (getattr(short, "temporal_evidence", {}) or {}) if short is not None else \
                         (getattr(mining, "temporal_evidence", {}) or {})
        review_evidence = {}
        if mode == "meme":
            candidates = [candidate_data(c) for c in mining.candidates]
            candidates, grouped_usage = _overlapping_shared_groups(
                candidates, rows, getattr(mining, 'candidate_usage', {}) or {},
                getattr(mining, 'family_options', None))
            suppressed = [candidate_data(c) for c in mining.suppressed]
            verdicts = dict(Counter(row['verdict'] for row in candidates))
            # Both miners apply their own quality gates. Merge exact text once;
            # overlapping miners do not add two counts for the same message.
            known = {row["text"] for row in candidates + suppressed}
            known.update(fragment["text"] for row in candidates if row.get("source") == "family"
                         for fragment in row.get("contains", ()))
            known.update(_shared_short_aliases(candidates, short, rows, body_weights))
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
        usage = {**_candidate_usage(mining, candidates, short, mode), **grouped_usage}
        if mode == 'meme':
            candidates, usage, families, diagnostics = reconcile_expression_groups(
                candidates, mining, short, rows, usage, families)
            stats.update(diagnostics)
            # Reconciliation has already consumed whole-message samples.
            for row in (*candidates, *suppressed):
                if row.get('source') == 'shared' and not expression_variants(row):
                    row.pop('variants', None)
            from .culture_review import (
                absorb_family_fragments, apply_expression_rules, group_short_templates, join_literal_windows, reconcile_spellings,
                restore_whole_spellings,
            )
            settings = review_settings or {}
            candidates, usage, review_evidence = group_short_templates(
                candidates, usage, rows, mining, short, settings)
            before = len(candidates)
            candidates, usage = absorb_literal_fragments(
                candidates, usage, rows, mining, short, settings, review_evidence)
            candidates, usage = restore_whole_spellings(
                candidates, usage, rows, mining, short, settings, review_evidence)
            candidates, usage = absorb_family_fragments(
                candidates, usage, rows, mining, short, settings, review_evidence)
            candidates, usage = reconcile_spellings(
                candidates, usage, rows, mining, short, settings, review_evidence)
            candidates, usage = join_literal_windows(
                candidates, usage, rows, mining, settings, review_evidence)
            manual = any(settings.get(key) for key in ('mergedMemes', 'splitMemes', 'addedMemes'))
            if manual:
                candidates, usage, families, review_evidence = apply_expression_rules(
                    candidates, usage, families, rows, mining, short, settings,
                    original_texts=original_texts, admitted_evidence=review_evidence)
            if manual or review_evidence or len(candidates) != before:
                stats['kept'] = len(candidates)
            stats['families'] = [{key: value for key, value in family.items() if not key.startswith('_')}
                                 for family in families]
            verdicts = dict(Counter(row.get('verdict', '') for row in candidates))
            for row in candidates:
                row.pop('_shared_body_group', None)
        private = private_short_data(mining) if mode == 'short' else ({}, {}, None, ())
        return cls(
            mode,
            freeze(candidates),
            freeze(suppressed),
            freeze(stats),
            freeze(verdicts),
            rows,
            freeze(usage),
            freeze([{k: v for k, v in row.items() if not k.startswith("_")}
                    for row in families]),
            freeze(short_evidence),
            *private,
            freeze(review_evidence),
        )


def _candidate_usage(mining, candidates, short, mode):
    """Use only the messages attributed by each miner."""
    accepted = {row["text"] for row in candidates}
    usage = {text: dict(counts) for text, counts in
             (getattr(mining, "candidate_usage", {}) or {}).items() if text in accepted}
    if short is not None and mode == "meme":
        for text, counts in (getattr(short, "usage", {}) or {}).items():
            if text in accepted and text not in usage:
                usage[text] = dict(counts)
    return usage


def _empty_short_evidence():
    return {"verdict": "通用短语", "days": 0, "top_share": 1.0,
            "burst_share": 1.0, "reuse_episodes": 0}
