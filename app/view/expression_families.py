"""Shared identities for family-only rows in older report snapshots."""
from collections import Counter


def legacy_family_owners(snapshot):
    """Group only otherwise unrepresented members; never absorb independent uses.

    This projects saved family support, without discovering new equivalences or
    adding member counts. The same real spelling must identify context queries.
    """
    observed, families = set(), []
    for item, outputs in snapshot.get('measures', {}).items():
        if not item.startswith('meme.'):
            continue
        for output, measure in outputs.items():
            if measure.get('subject') != 'group':
                continue
            for key, cell in measure.get('rows', {}).items():
                extra = cell.get('x') or {}
                observed.add(extra.get('text') or extra.get('word') or key)
                observed.update(v.get('text') for v in extra.get('variants', ()) if isinstance(v, dict))
            facts = measure.get('facts', {})
            for pool in ('allCandidates', 'suppressedCandidates'):
                for row in facts.get(pool, ()):
                    observed.add(row.get('text'))
                    observed.update(v.get('text') for v in row.get('variants', ()) if isinstance(v, dict))
            for family in facts.get('families', ()):
                members = [m for m in family.get('members', ())
                           if isinstance(m.get('text'), str) and m['text'].strip()]
                families.append(((item, output, family.get('id', '')), family, members))
    membership = Counter(m['text'] for _, _, members in families for m in members)
    result = {}
    for key, family, members in families:
        if family.get('candidateText') or len(members) < 2 or not family.get('count', 0):
            continue
        if any(m['text'].isdecimal() or m['text'] in observed or membership[m['text']] != 1 for m in members):
            continue
        result[key] = min(members, key=lambda m: (-m.get('count', 0), m['text']))['text']
    return result
