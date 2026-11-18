"""Bounded discovery of literal, ordered phrase-template families."""

from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from hashlib import sha1
from difflib import SequenceMatcher
import re
from .matching import PhraseMatcher

SHANGHAI = timezone(timedelta(hours=8))
MAX_DOCS = 5000
MAX_INDEX_DOCS = 20_000
MAX_SIGNATURES = 250_000
MAX_VARIANTS = 24
MAX_FAMILIES = 300
MIN_SUPPORT = 6
MIN_INVARIANT = 8
MIN_GAP = 1
MAX_GAP = 8
MAX_PAIR_BUCKET = 80
MAX_PAIR_CHECKS = 60_000
MAX_SLOTS = 3
MAX_EDGE_GAP = 16
MAX_MERGE_CHECKS = 12_000
MAX_MERGE_STRUCTURES = 3000
MAX_BODY_LEN = 300
LONG_MIN_INVARIANT = 48
LONG_MIN_ANCHOR = 24
LONG_MAX_SLOTS = 5
LONG_PREFIX_GAP = 32
LONG_SUFFIX_GAP = 96


def _long_literals(literals):
    return (sum(map(len, literals)) >= LONG_MIN_INVARIANT
            and max(map(len, literals)) >= LONG_MIN_ANCHOR)


def _signature_pattern(literals, *, long_body=False):
    """Match the whole observation, including optional variable edge text."""
    parts = [re.escape(literals[0])]
    for index, literal in enumerate(literals[1:], 1):
        cap = MAX_EDGE_GAP if (index == 1 and not literals[0]) or not literal else MAX_GAP
        if long_body and index == 1 and not literals[0]:
            cap = LONG_PREFIX_GAP
        elif long_body and not literal:
            cap = LONG_SUFFIX_GAP
        parts.extend((f'.{{0,{cap}}}', re.escape(literal)))
    return re.compile(''.join(parts))


def _common_signature(members):
    """Infer literal anchors shared by *every* member, never a similarity chain.

    Intersect matching positions on a fixed reference. Trying three stable
    references limits repeated-text alignment ambiguity without unbounded LCS
    search. Short templates retain at least half of every message literally.
    Longer complete copies use their separate substantial-body validator.
    """
    if min(map(len, members)) > 60:
        return _long_common_signature(members)
    if max(map(len, members)) > 60:
        return None
    choices = []
    for reference in sorted(members, key=lambda text: (-len(text), text))[:3]:
        shared = set(range(len(reference)))
        for text in members:
            if text == reference:
                continue
            positions = {index for block in SequenceMatcher(None, reference, text, autojunk=False).get_matching_blocks()
                         for index in range(block.a, block.a + block.size)}
            shared.intersection_update(positions)
        runs = []
        for position in sorted(shared):
            if runs and position == runs[-1][1]:
                runs[-1] = (runs[-1][0], position + 1)
            else:
                runs.append((position, position + 1))
        runs = [(start, end) for start, end in runs if end - start >= 2]
        if len(runs) < 2:
            continue
        literals = tuple(reference[start:end] for start, end in runs)
        if runs[0][0]:
            literals = ('',) + literals
        if runs[-1][1] < len(reference):
            literals += ('',)
        invariant = sum(map(len, literals))
        ratio = invariant / max(map(len, members))
        if not 1 <= len(literals) - 1 <= MAX_SLOTS or invariant < MIN_INVARIANT:
            continue
        if ratio < .65 and not (ratio >= .5 and max(map(len, literals)) >= 8 and invariant >= 10):
            continue
        pattern = _signature_pattern(literals)
        if all(pattern.fullmatch(text) for text in members):
            choices.append((invariant, literals))
    return max(choices, default=(0, None))[1]


def _long_common_signature(members):
    """Validate a bounded copy-body skeleton against every complete variant.

    Long copies may add a closing paragraph. The shared body must still have
    48 literal characters, a 24-character anchor, and cover 65% of the shortest
    and 35% of the longest variant. Only the closing edge gets a larger gap;
    internal replacements retain the ordinary eight-character cap. Matching
    block boundaries also split runs at insertions in the other variant.
    """
    if max(map(len, members)) > MAX_BODY_LEN:
        return None
    choices = []
    for reference in sorted(members, key=lambda text: (-len(text), text))[:3]:
        shared, boundaries = set(range(len(reference))), set()
        for text in members:
            if text == reference:
                continue
            blocks = SequenceMatcher(None, reference, text, autojunk=False).get_matching_blocks()
            shared.intersection_update(index for block in blocks
                                       for index in range(block.a, block.a + block.size))
            boundaries.update(block.a for block in blocks)
            boundaries.update(block.a + block.size for block in blocks)
        runs = []
        for position in sorted(shared):
            if runs and position == runs[-1][1] and position not in boundaries:
                runs[-1] = (runs[-1][0], position + 1)
            else:
                runs.append((position, position + 1))
        runs = [(start, end) for start, end in runs if end - start >= 4]
        if not runs:
            continue
        literals = tuple(reference[start:end] for start, end in runs)
        if runs[0][0]:
            literals = ('',) + literals
        if runs[-1][1] < len(reference):
            literals += ('',)
        invariant = sum(map(len, literals))
        if not _long_literals(literals) or not 1 <= len(literals) - 1 <= LONG_MAX_SLOTS:
            continue
        if invariant < .65 * min(map(len, members)) or invariant < .35 * max(map(len, members)):
            continue
        pattern = _signature_pattern(literals, long_body=True)
        if all(pattern.fullmatch(text) for text in members):
            choices.append((invariant, literals))
    return max(choices, default=(0, None))[1]


def _consolidate_structures(structures, observed):
    """Unify overlapping/subtype templates under a validated common skeleton.

    Anchor postings only propose neighbors. Every accepted merge re-infers and
    validates one whole-message signature against the complete member union.
    Retrieval then admits rare/optional-edge variants using that same signature.
    Candidate, pair, posting and variant caps bound both time and memory.
    """
    ranked = sorted(structures.items(), key=lambda item: (
        -sum(observed[t] for t in item[0]), -len(item[0]), -item[1][1], item[0]))
    groups, postings = [], defaultdict(set)
    checks = 0
    truncated = len(ranked) > MAX_MERGE_STRUCTURES

    def grams(literals):
        return {literal[i:i + 4] for literal in literals for i in range(len(literal) - 3)}

    for members, (literals, invariant) in ranked[:MAX_MERGE_STRUCTURES]:
        if checks >= MAX_MERGE_CHECKS:
            truncated = True
            groups.append((members, (literals, invariant)))
            continue
        neighbors = Counter(group for gram in grams(literals)
                            if len(postings[gram]) <= MAX_PAIR_BUCKET for group in postings[gram])
        merged = False
        for group in sorted(neighbors, key=lambda index: (-neighbors[index], index))[:64]:
            if checks >= MAX_MERGE_CHECKS:
                truncated = True
                break
            checks += 1
            union = tuple(sorted(set(members).union(groups[group][0])))
            if len(union) > MAX_VARIANTS:
                continue
            if union == groups[group][0]:
                merged = True
                break
            common = _common_signature(union)
            if common is None:
                continue
            groups[group] = (union, (common, sum(map(len, common))))
            for gram in grams(common):
                postings[gram].add(group)
            merged = True
            break
        if not merged:
            group = len(groups)
            groups.append((members, (literals, invariant)))
            for gram in grams(literals):
                postings[gram].add(group)
    eligible = sorted((text for text in observed if MIN_INVARIANT + MIN_GAP <= len(text) <= MAX_BODY_LEN),
                      key=lambda text: (-observed[text], sha1(text.encode()).hexdigest()))
    index = defaultdict(list)
    for text in eligible[:MAX_INDEX_DOCS]:
        for gram in {text[i:i + 4] for i in range(len(text) - 3)}:
            index[gram].append(text)
    expanded = {}
    for members, (literals, invariant) in groups:
        if checks >= MAX_MERGE_CHECKS:
            truncated = True
            expanded.setdefault(members, (literals, invariant))
            continue
        # Generalization also removes subtype-specific matching islands when
        # this group did not need an explicit merge.
        checks += 1
        common = _common_signature(members) or literals
        neighbors = Counter(text for gram in grams(common)
                            if len(index[gram]) <= MAX_PAIR_BUCKET for text in index[gram])
        found = set(members)
        for text in sorted(neighbors, key=lambda text: (-neighbors[text], text))[:64]:
            if text in found or len(found) >= MAX_VARIANTS:
                continue
            if checks >= MAX_MERGE_CHECKS:
                truncated = True
                break
            checks += 1
            expanded_members = tuple(sorted(found | {text}))
            verified = _common_signature(expanded_members)
            if verified is not None:
                found.add(text)
                common = verified
                literals, invariant = verified, sum(map(len, verified))
        members = tuple(sorted(found))
        prior = expanded.get(members)
        if prior is None or invariant > prior[1]:
            expanded[members] = (literals, invariant)
    # Unprocessed originals remain eligible without spending more LCS work.
    for members, structure in ranked[MAX_MERGE_STRUCTURES:]:
        expanded.setdefault(members, structure)
    return expanded, checks, truncated


def _aligned_signature(left, right):
    """Align complete messages; a shared bag of fragments is insufficient.

    Every nonempty literal is an ordered exact anchor. Short matching islands
    inside a replacement are folded into that replacement, avoiding accidental
    one-character anchors. Both messages must fit the same bounded slots.
    """
    if min(len(left), len(right)) > 60:
        return _long_common_signature((left, right))
    if max(len(left), len(right)) > 60:
        return None
    blocks = [block for block in SequenceMatcher(None, left, right, autojunk=False).get_matching_blocks()
              if block.size >= 3]
    if len(blocks) < 2:
        return None
    literals, a, b, slots = [], 0, 0, 0
    for block in blocks:
        gap_a, gap_b = block.a - a, block.b - b
        if gap_a or gap_b:
            if not (MIN_GAP <= gap_a <= MAX_GAP and MIN_GAP <= gap_b <= MAX_GAP):
                return None
            slots += 1
        elif literals:
            return None
        literals.append(left[block.a:block.a + block.size])
        a, b = block.a + block.size, block.b + block.size
    tail_a, tail_b = len(left) - a, len(right) - b
    if tail_a or tail_b:
        if not (MIN_GAP <= tail_a <= MAX_GAP and MIN_GAP <= tail_b <= MAX_GAP):
            return None
        slots += 1
    # Include empty edge literals so edge slots have explicit boundaries.
    if blocks[0].a:
        literals.insert(0, "")
    if tail_a:
        literals.append("")
    invariant = sum(map(len, literals))
    if not 1 <= slots <= MAX_SLOTS or invariant < MIN_INVARIANT:
        return None
    if invariant / max(len(left), len(right)) < .65:
        return None
    return tuple(literals)


def _multi_signatures(observed):
    """Use rare internal 4-grams as a retrieval index, with fixed work caps."""
    eligible = sorted((text for text in observed if MIN_INVARIANT + MIN_GAP <= len(text) <= MAX_BODY_LEN),
                      key=lambda text: (-observed[text], sha1(text.encode()).hexdigest()))
    total = len(eligible)
    index_truncated = total > MAX_INDEX_DOCS
    index = defaultdict(list)
    # Bound memory before building postings, not just later pair/output work.
    for text in eligible[:MAX_INDEX_DOCS]:
        for gram in sorted({text[i:i + 4] for i in range(len(text) - 3)}):
            index[gram].append(text)
    viable = set()
    for members in index.values():
        if 2 <= len(members) <= MAX_PAIR_BUCKET and sum(observed[t] for t in members) >= MIN_SUPPORT:
            viable.update(members)
    selected = sorted(viable, key=lambda t: (-observed[t], sha1(t.encode()).hexdigest()))[:MAX_DOCS]
    chosen = set(selected)
    signatures = defaultdict(set)
    checked = set()
    for text in selected:
        neighbors = Counter()
        for gram in {text[i:i + 4] for i in range(len(text) - 3)}:
            bucket = index[gram]
            if len(bucket) <= MAX_PAIR_BUCKET:
                neighbors.update(other for other in bucket if other in chosen and other != text)
        for other, _weight in sorted(neighbors.items(), key=lambda item: (-item[1], item[0]))[:64]:
            pair = tuple(sorted((text, other)))
            if pair in checked:
                continue
            if len(checked) >= MAX_PAIR_CHECKS:
                return signatures, total, len(selected), index_truncated or len(viable) > MAX_DOCS, True
            checked.add(pair)
            signature = _aligned_signature(*pair)
            if signature is not None:
                signatures[signature].update(pair)
    return signatures, total, len(selected), index_truncated or len(viable) > MAX_DOCS, False


class FamilyBuild(list):
    def __init__(self, rows=(), **diagnostics):
        super().__init__(rows)
        self.diagnostics = diagnostics


def union_records(family, members=None):
    """Retain different messages even when their author and timestamp match."""
    found = {}
    for member in family["members"] if members is None else members:
        for index, record in enumerate(family.get("_memberEvidence", {}).get(member["text"], ())):
            key = record.get("message", (member["text"], index))
            found.setdefault(key, record)
    return list(found.values())


def family_occurrences(family):
    spans = {(record["message"], start, end)
             for member in family["members"]
             for record in family["_memberEvidence"][member["text"]]
             for start, end in record.get("spans", ())}
    return len(spans) if spans else len(union_records(family))


def _day(ts):
    return datetime.fromtimestamp(ts / 1000, SHANGHAI).date().isoformat()


def _bursts(stamps, gap_hours=6):
    if not stamps:
        return 0
    return 1 + sum(b - a > gap_hours * 3_600_000 for a, b in zip(stamps, stamps[1:]))


def _burst_sizes(stamps, gap_hours=6):
    if not stamps:
        return []
    sizes = [1]
    for a, b in zip(stamps, stamps[1:]):
        if b - a > gap_hours * 3_600_000:
            sizes.append(1)
        else:
            sizes[-1] += 1
    return sizes


def build_families(docs, *, counts=None):
    """Find complete literal templates with bounded variable spans.

    Pair-specific subtypes are consolidated only when the complete union fits
    one ordered literal signature. At least 65% remains literal, or at least
    50% with an 8-character anchor and 10 total invariant characters. Internal
    short-template slots span at most 8 characters; optional edge text spans
    at most 16. The long-body pass accepts messages up to 300 characters with a
    separately validated, substantial shared body and bounded closing text.
    The work and output both have hard limits, without similarity chaining.
    """
    # Only cluster sizes participate in signature selection. Holding every Doc
    # here duplicated the paged message store; exact evidence is retrieved below.
    observed = counts if counts is not None else Counter(doc.norm for doc in docs)
    # Cheap exact 4+4 anchors find variant-bearing text before the expensive
    # bounded signature pass. Support still uses all documents for each kept
    # text, including rare variants whose combined family support is strong.
    anchors = defaultdict(set)
    for text in observed:
        if not MIN_INVARIANT + MIN_GAP <= len(text) <= 40 + MAX_GAP:
            continue
        anchors[(text[:4], text[-4:])].add(text)
    viable = set()
    for members in anchors.values():
        if len(members) >= 2 and sum(observed[text] for text in members) >= MIN_SUPPORT:
            viable.update(members)
    truncated = len(viable) > MAX_DOCS
    selected = sorted(viable, key=lambda text: (-observed[text], sha1(text.encode("utf-8")).hexdigest()))[:MAX_DOCS]

    signatures = defaultdict(set)
    work = 0
    work_truncated = False
    scanned_terms = 0
    for text in selected:
        scanned_terms += 1
        size = len(text)
        text_signatures = set()
        for prefix_len in range(4, min(20, size - 4 - MIN_GAP) + 1):
            for suffix_len in range(4, min(20, size - prefix_len - MIN_GAP) + 1):
                gap = size - prefix_len - suffix_len
                if not MIN_GAP <= gap <= MAX_GAP or prefix_len + suffix_len < MIN_INVARIANT:
                    continue
                signature = (text[:prefix_len], text[-suffix_len:])
                text_signatures.add(signature)
        for signature in sorted(text_signatures):
            signatures[signature].add(text)
            work += 1
            if work >= MAX_SIGNATURES:
                work_truncated = True
                break
        if work >= MAX_SIGNATURES:
            break

    candidates = {}
    selected_by_signature = {}
    for (prefix, suffix), members_set in signatures.items():
        if len(members_set) < 2 or len(members_set) > MAX_VARIANTS:
            continue
        members = sorted(members_set)
        # Ensure every member has exactly this one unresolved span.
        if any(not (len(text) > len(prefix) + len(suffix)
                    and text.startswith(prefix) and text.endswith(suffix)) for text in members):
            continue
        support = sum(observed[text] for text in members)
        if support < MIN_SUPPORT:
            continue
        cluster_key = tuple(members)
        prior = candidates.get(cluster_key)
        invariant = len(prefix) + len(suffix)
        if prior is not None and prior >= invariant:
            continue
        selected_by_signature[cluster_key] = (prefix, suffix, invariant)
        candidates[cluster_key] = invariant

    multi, multi_total, multi_scanned, multi_truncated, multi_work_truncated = _multi_signatures(observed)
    structures = {members: ((prefix, suffix), invariant)
                  for members, (prefix, suffix, invariant) in selected_by_signature.items()}
    for literals, member_set in multi.items():
        if not 2 <= len(member_set) <= MAX_VARIANTS:
            continue
        members = tuple(sorted(member_set))
        if sum(observed[text] for text in members) < MIN_SUPPORT:
            continue
        invariant = sum(map(len, literals))
        if members not in structures or invariant > structures[members][1]:
            structures[members] = (literals, invariant)
    structures, merge_checks, merge_truncated = _consolidate_structures(structures, observed)
    completed = {}
    # A concrete variant belongs to one strongest family, never a transitive
    # similarity component or several overlapping pair-specific templates.
    assigned = set()
    for members, (literals, invariant) in sorted(structures.items(), key=lambda item: (
            -sum(observed[t] for t in item[0]), -len(item[0]), -item[1][1], item[0])):
        if assigned.intersection(members):
            continue
        assigned.update(members)
        completed[members] = {
            "literals": literals, "invariant": invariant,
        }

    # Retrieve concrete variants in one exact multi-pattern pass. Multiple
    # variants or repeated occurrences in a message still contribute one hit.
    matched = defaultdict(list)
    owners = {text: members for members in completed for text in members}
    matcher = PhraseMatcher(text for members in completed for text in members)
    def observations_of(body):
        observations = {}
        for text in matcher.matches(body):
            spans, start = [], 0
            while (start := body.find(text, start)) >= 0:
                spans.append((start, start + len(text)))
                start += 1
            observations[text] = spans
        accepted = {}
        for text, spans in observations.items():
            # An optional edge can make one observed variant a substring of
            # another. Own its enclosing occurrence once; a separate shorter
            # occurrence elsewhere in the same message still survives.
            enclosing = [span for other, other_spans in observations.items()
                         if len(other) > len(text) and owners[other] == owners[text]
                         for span in other_spans]
            spans = [(start, end) for start, end in spans
                     if not any(left <= start and end <= right for left, right in enclosing)]
            if spans:
                accepted[text] = spans
        return accepted

    if completed:
        from .long_stage import LongDocuments
        from ..artifacts import CURRENT_BUILD
        if isinstance(docs, LongDocuments):
            # The common case has few distinct matching bodies. Keep bounded
            # shared spans and fall back to a streamed exact pass on diversity.
            observations_by_id = {}
            charge = 0
            store, _ = CURRENT_BUILD.get()
            for index, (ident, body) in enumerate(docs.bodies()):
                if index % 256 == 0 and store.should_stop():
                    raise InterruptedError()
                observations = observations_of(body)
                if observations:
                    observations_by_id[ident] = observations
                    charge += 384 + sum(192 + len(spans) * 128 for spans in observations.values())
                    if charge > 24 * 1024**2:
                        observations_by_id = None
                        break
        else:
            observations_by_id = None
        if observations_by_id is None:
            rows = ((index, doc, observations_of(doc.norm)) for index, doc in enumerate(docs))
        else:
            rows = ((index, doc, observations_by_id[ident])
                    for index, ident, doc in docs.matching_bodies(observations_by_id))
        for index, doc, observations in rows:
            for text, spans in observations.items():
                matched[text].append(dict(message=index, ts=doc.ts, sender=doc.sender,
                                          spans=list(spans), length=len(doc.norm)))
    families = []
    for members, data in completed.items():
        member_rows = [{"text": text, "count": len(matched[text])} for text in members]
        private = {text: matched[text] for text in members}
        records = union_records(dict(members=member_rows, _memberEvidence=private))
        data["stamps"] = sorted(record["ts"] for record in records)
        data["sender_counts"] = Counter(record["sender"] for record in records)
        data["days"] = {_day(ts) for ts in data["stamps"]}
        count = len(records)
        burst_sizes = _burst_sizes(data["stamps"])
        bursts = len(burst_sizes)
        top_share = max(data["sender_counts"].values()) / count
        burst_share = max(burst_sizes) / count
        families.append({
            "id": sha1("【槽位】".join(data["literals"]).encode("utf-8")).hexdigest()[:12],
            "template": "【槽位】".join(data["literals"]),
            "members": member_rows,
            "count": count,
            "senders": len(data["sender_counts"]),
            "days": len(data["days"]),
            "bursts": bursts,
            "first_ts": data["stamps"][0],
            "last_ts": data["stamps"][-1],
            "reviewStatus": "needs_review",
            "evidence": {
                "relation": "single_slot" if len(data["literals"]) == 2 else "multi_slot",
                "invariantChars": data["invariant"],
                "variantCount": len(members),
                "topSenderShare": round(top_share, 3),
                "burstShare": round(burst_share, 3),
                "reuseEpisodes": bursts,
                "judgment": "concentrated" if top_share >= 0.6 else
                            "burst" if burst_share >= 0.6 else
                            "reused" if len(data["days"]) >= 3 and bursts >= 3 else "limited",
            },
            "_memberEvidence": dict(private),
        })
    families.sort(key=lambda row: (-row["count"], -row["senders"], row["template"], row["id"]))
    total_families = len(families)
    return FamilyBuild(
        families[:MAX_FAMILIES], candidateTermsTotal=max(len(viable), multi_total),
        candidateTermsScanned=max(scanned_terms, multi_scanned),
        candidateTermsTruncated=truncated or multi_truncated,
        workTruncated=work_truncated or multi_work_truncated or merge_truncated,
        familyMergeChecks=merge_checks, familyMergeTruncated=merge_truncated,
        familyCandidateCount=total_families, familiesTruncated=total_families > MAX_FAMILIES,
    )


def prune_families(mining, excluded):
    """Remove explicitly excluded variants and recompute family aggregates."""
    excluded = set(excluded)
    if not hasattr(mining, "family_records"):
        return
    diagnostics = getattr(mining.family_records, "diagnostics", {})
    old_candidates = {row.get("candidateText") for row in mining.family_records}
    rows = []
    for family in mining.family_records:
        members = [m for m in family["members"] if m["text"] not in excluded]
        if len(members) < 2:
            continue
        # Family support is recomputed from retained member observations when
        # they were stored; otherwise conservatively omit the family.
        evidence = family.get("_memberEvidence", {})
        records = union_records(family, members)
        if not records:
            continue
        stamps = sorted(row["ts"] for row in records)
        sender_counts = Counter(row["sender"] for row in records)
        burst_sizes = _burst_sizes(stamps)
        count = len(records)
        top_share = max(sender_counts.values()) / count
        burst_share = max(burst_sizes) / count
        days = len({_day(ts) for ts in stamps})
        judgment = "concentrated" if top_share >= 0.6 else \
                   "burst" if burst_share >= 0.6 else \
                   "reused" if days >= 3 and len(burst_sizes) >= 3 else "limited"
        if count < MIN_SUPPORT:
            continue
        if len(members) < 2:
            continue
        family = dict(family)
        family["members"] = members
        family["count"] = len(records)
        family["senders"] = len(sender_counts)
        family["days"] = days
        family["bursts"] = len(burst_sizes)
        family["first_ts"], family["last_ts"] = stamps[0], stamps[-1]
        family["evidence"] = dict(family["evidence"],
            topSenderShare=round(top_share, 3),
            burstShare=round(burst_share, 3),
            reuseEpisodes=len(burst_sizes),
            variantCount=len(members),
            judgment=judgment)
        rows.append(family)
    mining.family_records = FamilyBuild(rows, **diagnostics)
    if hasattr(mining, "candidates") and getattr(mining, "family_options", None) is not None:
        from .memes import _family_candidate
        for field in ("candidates", "suppressed"):
            setattr(mining, field, [candidate for candidate in getattr(mining, field)
                                  if candidate.source != "family"])
        for text in old_candidates:
            mining.candidate_usage.pop(text, None)
        for family in rows:
            candidate = _family_candidate(family, mining.family_options)
            if candidate is not None:
                family["candidateText"] = candidate.text
                for fragment in family.get("_absorbedTexts", ()):
                    hits = union_records(family, [member for member in family["members"] if fragment in member["text"]])
                    if hits:
                        candidate.contains.append(dict(text=fragment, n=len(hits),
                                                       senders=len({record["sender"] for record in hits})))
                mining.candidates.append(candidate)
                mining.candidate_usage[candidate.text] = dict(Counter(record["sender"] for record in union_records(family)))
            else:
                family.pop("candidateText", None)
        mining.candidates.sort(key=lambda candidate: (-candidate.score, -len(candidate.text), candidate.text))
    mining.stats["familyCount"] = len(rows)
    mining.stats.update(diagnostics)
    mining.stats["families"] = [
        {key: value for key, value in row.items() if not key.startswith("_")}
        for row in rows
    ]
