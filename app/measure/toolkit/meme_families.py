"""Bounded, review-only discovery of single-slot phrase families."""

from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from hashlib import sha1

SHANGHAI = timezone(timedelta(hours=8))
MAX_DOCS = 5000
MAX_SIGNATURES = 250_000
MAX_VARIANTS = 24
MAX_FAMILIES = 300
MIN_SUPPORT = 6
MIN_INVARIANT = 8
MIN_GAP = 1
MAX_GAP = 8


class FamilyBuild(list):
    def __init__(self, rows=(), **diagnostics):
        super().__init__(rows)
        self.diagnostics = diagnostics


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


def build_families(docs):
    """Find exact-prefix/suffix templates with one bounded variable span.

    Variants are grouped by a literal invariant signature. This intentionally
    avoids transitive similarity chaining: every member shares the same exact
    prefix and suffix. The work and output both have hard limits.
    """
    observed = defaultdict(list)
    for doc in docs:
        observed[doc.norm].append(doc)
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
        if len(members) >= 2 and sum(len(observed[text]) for text in members) >= MIN_SUPPORT:
            viable.update(members)
    truncated = len(viable) > MAX_DOCS
    selected = sorted(viable, key=lambda text: (-len(observed[text]), sha1(text.encode("utf-8")).hexdigest()))[:MAX_DOCS]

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
        support = sum(len(observed[text]) for text in members)
        if support < MIN_SUPPORT:
            continue
        cluster_key = tuple(members)
        prior = candidates.get(cluster_key)
        invariant = len(prefix) + len(suffix)
        if prior is not None and prior >= invariant:
            continue
        selected_by_signature[cluster_key] = (prefix, suffix, invariant)
        candidates[cluster_key] = invariant

    completed = {}
    for members, (prefix, suffix, invariant) in selected_by_signature.items():
        member_docs = [doc for text in members for doc in observed[text]]
        stamps = sorted(doc.ts for doc in member_docs)
        sender_counts = Counter(doc.sender for doc in member_docs)
        unique_days = {_day(ts) for ts in stamps}
        completed[members] = {
            "prefix": prefix, "suffix": suffix, "invariant": invariant,
                "member_docs": member_docs, "stamps": stamps,
                "sender_counts": sender_counts, "days": unique_days,
        }

    families = []
    for members, data in completed.items():
        member_rows = [{"text": text, "count": len(observed[text])} for text in members]
        count = len(data["member_docs"])
        burst_sizes = _burst_sizes(data["stamps"])
        bursts = len(burst_sizes)
        top_share = max(data["sender_counts"].values()) / count
        burst_share = max(burst_sizes) / count
        private = defaultdict(list)
        for text in members:
            private[text] = [{"ts": doc.ts, "sender": doc.sender} for doc in observed[text]]
        families.append({
            "id": sha1((data["prefix"] + "【槽位】" + data["suffix"]).encode("utf-8")).hexdigest()[:12],
            "template": data["prefix"] + "【槽位】" + data["suffix"],
            "members": member_rows,
            "count": count,
            "senders": len(data["sender_counts"]),
            "days": len(data["days"]),
            "bursts": bursts,
            "first_ts": data["stamps"][0],
            "last_ts": data["stamps"][-1],
            "reviewStatus": "needs_review",
            "evidence": {
                "relation": "single_slot",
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
        families[:MAX_FAMILIES], candidateTermsTotal=len(viable),
        candidateTermsScanned=scanned_terms,
        candidateTermsTruncated=truncated, workTruncated=work_truncated,
        familyCandidateCount=total_families, familiesTruncated=total_families > MAX_FAMILIES,
    )


def prune_families(mining, excluded):
    """Remove explicitly excluded variants and recompute family aggregates."""
    excluded = set(excluded)
    if not hasattr(mining, "family_records"):
        return
    diagnostics = getattr(mining.family_records, "diagnostics", {})
    rows = []
    for family in mining.family_records:
        members = [m for m in family["members"] if m["text"] not in excluded]
        if len(members) < 2:
            continue
        # Family support is recomputed from retained member observations when
        # they were stored; otherwise conservatively omit the family.
        evidence = family.get("_memberEvidence", {})
        records = [record for member in members for record in evidence.get(member["text"], ())]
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
    mining.stats["familyCount"] = len(rows)
    mining.stats.update(diagnostics)
    mining.stats["families"] = [
        {key: value for key, value in row.items() if not key.startswith("_")}
        for row in rows
    ]
