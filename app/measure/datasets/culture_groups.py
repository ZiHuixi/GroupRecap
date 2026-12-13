"""Bounded reconciliation of independently admitted expression evidence.

No new candidates are mined here. A shared expression and a literal family
need repeated complete spellings and directly overlapping admitted positions.
Short evidence can extend their scope only by an already validated whole body.
"""
from collections import ChainMap, Counter, defaultdict
from .culture_support import check_work
from .frozen import freeze
from ..toolkit.memes import clean_text, normalize_text
from ..artifacts import spooled
from ...infra.performance import timed

MAX_GROUP_CANDIDATES = 512
MAX_GROUP_CHECKS = 4096
MAX_GROUP_VARIANTS = 24
MAX_GROUP_BODY = 300


def _norm(text):
    return normalize_text(clean_text(text))


def _project(body, span, normalized):
    """Project an admitted raw span conservatively, never reuse raw offsets."""
    low, high = span
    # The sentinel prevents the normalizer trimming particles from a prefix.
    prefix = _norm(body[:low] + '中')[:-1]
    term = _norm(body[low:high] + '中')[:-1]
    suffix = _norm(body[high:] + '中')[:-1]
    if not term or _norm(prefix + term + suffix) != normalized:
        return None
    start, end = len(prefix), len(prefix) + len(term)
    return (start, end) if normalized[start:end] == term else None


def _summarize(row, positions, documents, gap=6):
    """Recount message unions and distinct, non-nested occurrence positions."""
    positions = {index: sorted(set(spans)) for index, spans in positions.items() if spans}
    people = Counter(documents[index]['sender'] for index in positions)
    stamps = sorted(documents[index]['ts'] for index in positions)
    if not stamps:
        return dict(row, count=0, occurrences=0, senders=0), {}
    sizes = [1]
    for first, second in zip(stamps, stamps[1:]):
        if second - first > gap * 3_600_000:
            sizes.append(1)
        else:
            sizes[-1] += 1
    result = dict(row, count=len(positions), occurrences=sum(map(len, positions.values())),
                  senders=len(people), first_ts=stamps[0], last_ts=stamps[-1],
                  days=len({(ts + 8 * 3_600_000) // 86_400_000 for ts in stamps}),
                  span_hours=(stamps[-1] - stamps[0]) / 3_600_000,
                  reuse_episodes=len(sizes), bursts=len(sizes),
                  burst_share=max(sizes) / len(stamps), top_share=max(people.values()) / len(stamps))
    # Token cohesion and scores were computed before partitioning the scope.
    # Keep actual usage evidence, not a stale diagnostic from the old owner.
    for key in ('score', 'cohesion', 'fixedness', 'burst_duration_h'):
        result.pop(key, None)
    if 'self_ratio' in result:
        result['self_ratio'] = sum((spans[0][1] - spans[0][0]) / len(documents[index]['body'])
                                   for index, spans in positions.items()) / len(positions)
    if 'end_ratio' in result:
        result['end_ratio'] = sum(any(end == len(documents[index]['body']) for _start, end in spans)
                                  for index, spans in positions.items()) / len(positions)
    for key in ('left_slots', 'right_slots'):
        if key in result:
            result[key] = []
    return result, dict(people)


def _outer(spans):
    values = set(spans)
    return [span for span in sorted(values) if not any(
        other != span and other[0] <= span[0] and span[1] <= other[1] for other in values)]


@spooled
@timed('culture', 'expression_groups')
def reconcile_expression_groups(candidates, mining, short, rows, usage, families):
    """Return an immutable projection without mutating cached mining sources."""
    diagnostics = dict(expressionGroupChecks=0, expressionGroups=0,
                       expressionGroupTruncated=False, expressionGroupResiduals=[],
                       expressionGroupDeclined=0)
    unchanged = (candidates, usage, families, diagnostics)
    source_docs = getattr(mining, '_source_documents', {}) or {}
    admitted = getattr(mining, '_candidate_evidence', {}) or {}
    if not source_docs or not admitted:
        return unchanged
    excluded = {_norm(text) for text in getattr(mining, '_excluded_texts', ())}
    excluded.update(_norm(text) for text in getattr(short, '_excluded_texts', ()) if short is not None)
    by_name = {row['text']: row for row in candidates}
    seeds = [row for row in candidates if row.get('source') == 'shared' and row['text'] not in excluded]
    family_rows = {family.get('candidateText'): family for family in families
                   if family.get('candidateText') in by_name
                   and by_name[family['candidateText']].get('source') == 'family'}
    if len(seeds) + len(family_rows) > MAX_GROUP_CANDIDATES:
        diagnostics['expressionGroupTruncated'] = True
        return unchanged
    if not seeds or not family_rows:
        return unchanged

    from .culture_documents import MessageDocuments, NormalizedDocuments, BodyIndex
    docs = MessageDocuments(source_docs)

    def document_valid(index, record):
        return (isinstance(index, int) and 0 <= index < len(rows)
                and record['sender'] == rows[index][0] and record['ts'] == rows[index][1]
                and record['body'] == _norm(rows[index][3]))

    def positions_valid(row, evidence):
        return (len(evidence) == row['count'] and evidence
                and sum(map(len, evidence.values())) == row.get('occurrences', row['count'])
                and all(index in docs for index in evidence)
                and dict(Counter(docs[index]['sender'] for index in evidence)) == dict(usage.get(row['text'], {}))
                and all(index in docs and document_valid(index, docs[index])
                        and all(0 <= start < end <= len(docs[index]['body'])
                                and docs[index]['body'][start:end] == row['text'] for start, end in spans)
                        for index, spans in evidence.items()))

    valid_families = {}
    for name, family in family_rows.items():
        members = family.get('members', ())
        if not 2 <= len(members) <= MAX_GROUP_VARIANTS or any(
                len(member['text']) > MAX_GROUP_BODY or member['text'] in excluded for member in members):
            continue
        evidence, forms = defaultdict(list), defaultdict(set)
        valid = True
        # Private family indices refer to the long miner's filtered docs.
        for member in members:
            observations = family.get('_memberEvidence', {}).get(member['text'], ())
            if len(observations) != member['count']:
                valid = False
                break
            for observation in observations:
                record = source_docs.get(observation['message'])
                if not record or not document_valid(record['message'], record):
                    valid = False
                    break
                index = record['message']
                for start, end in observation['spans']:
                    if record['body'][start:end] != member['text']:
                        valid = False
                        break
                    evidence[index].append((start, end))
                    forms[member['text']].add(index)
        if (valid and len(evidence) == family['count'] == by_name[name]['count']
                and dict(Counter(docs[index]['sender'] for index in evidence)) == dict(usage.get(name, {}))):
            valid_families[name] = (family, evidence, forms)
    if not valid_families:
        return unchanged

    replacements, removed, changed_usage = {}, set(), dict(usage)
    projected_families = [dict(family) for family in families]
    short_evidence = getattr(short, '_candidate_evidence', {}) or {}
    short_docs = getattr(short, '_source_documents', {}) or {}
    residual_docs = NormalizedDocuments(short_docs, _norm)
    short_options = getattr(short, '_source_options', None)
    body_index = None

    for seed in sorted(seeds, key=lambda row: (-row['count'], row['text'])):
        if seed['text'] in removed:
            continue
        core = seed['text']
        evidence = admitted.get(core, {})
        variants = {variant['text']: variant['count'] for variant in seed.get('variants', ())}
        if (not 2 <= len(variants) <= MAX_GROUP_VARIANTS or any(
                len(body) > MAX_GROUP_BODY or body in excluded for body in variants)
                or not positions_valid(seed, evidence)
                or Counter(docs[index]['body'] for index in evidence) != Counter(variants)):
            continue
        # Each seed body is a complete observation with one admitted anchor.
        # More complex repeated positions keep their original candidates.
        if any(len(spans) != 1 for spans in evidence.values()):
            continue
        linked = []
        for name, (family, support, forms) in sorted(valid_families.items()):
            if name in removed:
                continue
            if diagnostics['expressionGroupChecks'] >= MAX_GROUP_CHECKS:
                diagnostics['expressionGroupTruncated'] = True
                break
            diagnostics['expressionGroupChecks'] += 1
            repeated = {body for body, indices in forms.items()
                        if variants.get(body, 0) >= 2 and len(indices) >= 2}
            explained = {index for index, spans in support.items()
                         if any(low <= start and end <= high for low, high in spans
                                for start, end in evidence.get(index, ()))}
            if len(repeated) >= 2 and len(explained) / len(support) >= .65:
                linked.append((name, family, support, forms))
        if not linked:
            continue
        positions = {index: list(spans) for index, spans in evidence.items()}
        bodies = set(variants)
        # Owner contexts use both a complete form and its admitted core anchor;
        # another short use elsewhere in the same message is not covered.
        contexts = defaultdict(list)
        for index, spans in evidence.items():
            for start, end in spans:
                contexts[index].append((0, len(docs[index]['body']), start, end))
        for _name, _family, support, forms in linked:
            bodies.update(forms)
            for index, spans in support.items():
                positions.setdefault(index, []).extend(spans)
                contexts[index].extend((low, high, low, high) for low, high in spans)
        if len(bodies) > MAX_GROUP_VARIANTS:
            continue
        literal_rows = [row for row in candidates
                        if row.get('source') not in {'short', 'family', 'group'}
                        and any(row['text'] in body for body in bodies)]
        if len(literal_rows) > MAX_GROUP_CANDIDATES:
            diagnostics['expressionGroupTruncated'] = True
            continue

        def covered(index, span):
            start, end = span
            return any(low <= start and end <= high and min(end, right) > max(start, left)
                       for low, high, left, right in contexts.get(index, ()))

        body_contexts = defaultdict(set)
        for index, observations in contexts.items():
            body_contexts[docs[index]['body']].update(observations)

        short_partitions = {}
        group_docs = ChainMap({}, docs)
        # Only a short literal contained in the original seed can contribute.
        # Its independent continuations never become new complete variants.
        for row in candidates:
            if row.get('source') != 'short' or _norm(row['text']) not in core:
                continue
            records = short_evidence.get(row['text'], {})
            if len(records) != row['count'] or not short_options:
                continue
            moved, residual = defaultdict(list), defaultdict(list)
            additions = {}
            valid = True
            for index, matches in records.items():
                record = short_docs.get(index)
                if not record or not 0 <= index < len(rows):
                    valid = False
                    break
                body = _norm(record['body'])
                if record['sender'] != rows[index][0] or record['ts'] != rows[index][1] or body != _norm(rows[index][3]):
                    valid = False
                    break
                for match in matches:
                    span = _project(record['body'], match['span'], body)
                    if span is None:
                        valid = False
                        break
                    new_scope = (index not in positions and body in bodies and body not in excluded
                                 and any(low <= span[0] and span[1] <= high
                                         and min(span[1], right) > max(span[0], left)
                                         for low, high, left, right in body_contexts[body]))
                    if covered(index, span) or new_scope:
                        moved[index].append(match)
                        if index not in positions:
                            # An extra source may approve a multimedia message
                            # only when its entire body is already validated.
                            additions[index] = (dict(record, body=body), span)
                    else:
                        residual[index].append(match)
            if valid and moved and dict(Counter(short_docs[index]['sender'] for index in records)) == dict(usage.get(row['text'], {})):
                for index, (record, span) in additions.items():
                    positions[index] = [(0, len(record['body']))]
                    contexts[index].extend(body_contexts[record['body']])
                    group_docs[index] = record
                short_partitions[row['text']] = (row, moved, residual)

        # Public full-body scope must reconstruct the exact approved union,
        # including media and exclusions. A missing source certificate cannot
        # silently admit every other message with the same spelling.
        if body_index is None:
            body_index = BodyIndex(rows, _norm, MAX_GROUP_BODY)
        # Each message has one normalized body. Membership sets for distinct
        # bodies are disjoint, so counts plus streamed membership prove the
        # same union equality without another all-message Python set.
        expected = [body_index[body] for body in bodies]
        if (len(positions) != sum(map(len, expected))
                or any(index not in positions for matches in expected for index in matches)
                or any(group_docs[index]['body'] not in bodies for index in positions)):
            continue
        # All public variants remain exact complete bodies. Reject an embedded
        # family use that this scope could not represent without extra hits.
        if any(index not in group_docs for index in positions):
            continue
        final_positions = {index: _outer(spans) for index, spans in positions.items()}
        # Partitioning a surviving independent candidate needs a public scope
        # richer than a whole-body group can express. Stage all edits locally
        # and roll back this component if either original gate still passes.
        before_component = (set(removed), dict(replacements), dict(changed_usage),
                            [dict(family) for family in projected_families])
        residual_start = len(diagnostics['expressionGroupResiduals'])
        independent_qualified = False
        group, people = _summarize(seed, final_positions, group_docs,
                                  getattr(getattr(mining, 'family_options', None), 'burst_gap_h', 6))
        group.update(source='group', supportScope='validated_bodies',
                     variants=[dict(text=body, count=len(body_index[body])) for body in sorted(
                         bodies, key=lambda body: (-len(body_index[body]), body))])
        for field in ('template', 'self_ratio', 'end_ratio', 'cohesion', 'fixedness', 'burst_duration_h'):
            group.pop(field, None)
        group['left_slots'], group['right_slots'] = [], []
        fragments = {}

        def transfer(text, positions_to_move, source):
            row, _people = _summarize({}, positions_to_move, group_docs)
            if row['count']:
                fragments[text] = dict(text=text, n=row['count'], senders=row['senders'],
                                       occurrences=row['occurrences'], first_ts=row['first_ts'],
                                       last_ts=row['last_ts'])

        for name, family, support, _forms in linked:
            removed.add(name)
            transfer(name, support, 'family')
            for projected in projected_families:
                if projected['id'] == family['id']:
                    projected['candidateText'] = core
                    projected['groupId'] = 'expression:' + core
        # Partial literal windows move only their covered occurrences. Original
        # gates apply again to any independent positions left over.
        for row in literal_rows:
            name = row['text']
            if name == core or name in removed or row.get('source') in {'short', 'family', 'group'}:
                continue
            original = admitted.get(name, {})
            if not original or not positions_valid(row, original):
                continue
            moved = {index: [span for span in spans if covered(index, span)]
                     for index, spans in original.items()}
            rest = {index: [span for span in spans if not covered(index, span)]
                    for index, spans in original.items()}
            moved = {index: spans for index, spans in moved.items() if spans}
            rest = {index: spans for index, spans in rest.items() if spans}
            if not moved:
                continue
            # A mere shared short word is insufficient: each moved window must
            # overlap a concrete core/family anchor by at least four characters.
            if any(not any(low <= start and end <= high
                           and min(end, right) - max(start, left) >= min(4, len(core), len(name))
                           for low, high, left, right in contexts[index])
                   for index, spans in moved.items() for start, end in spans):
                continue
            transfer(name, moved, row.get('source', ''))
            residual, residual_usage = _summarize(row, rest, group_docs,
                getattr(getattr(mining, 'family_options', None), 'burst_gap_h', 6))
            keep = residual['count'] >= getattr(getattr(mining, 'family_options', None), 'min_count', 6)
            diagnostics['expressionGroupResiduals'].append(dict(text=name, source=row.get('source'),
                count=residual['count'], occurrences=residual['occurrences'], retained=keep))
            if keep:
                independent_qualified = True
                replacements[name], changed_usage[name] = residual, residual_usage
            else:
                removed.add(name)

        for name, (row, moved, rest) in short_partitions.items():
            # Raw match positions are normalized only for union/coverage;
            # retain raw frames when reapplying the original short gates.
            normalized_rest = {index: [_project(short_docs[index]['body'], match['span'], _norm(short_docs[index]['body']))
                                       for match in matches] for index, matches in rest.items()}
            residual, residual_usage = _summarize(row, normalized_rest, residual_docs)
            frames = Counter()
            for matches in rest.values():
                chosen = max(matches, key=lambda match: (len(match['text']), match['text']))
                frames[chosen['left'], chosen['right']] += 1
            share = max(frames.values(), default=0) / max(1, len(rest))
            links = sum(bool(short_docs[index].get('link')) for index in rest) / max(1, len(rest))
            keep = (residual['count'] >= short_options.min_occ and residual['senders'] >= short_options.min_senders
                    and (share >= short_options.min_frame_share or row.get('boundary_completion'))
                    and links < short_options.max_link_ratio)
            diagnostics['expressionGroupResiduals'].append(dict(text=name, source='short',
                count=residual['count'], occurrences=residual['occurrences'], retained=bool(keep),
                forms=[dict(text=body, count=count) for body, count in sorted(Counter(
                    _norm(short_docs[index]['body']) for index in rest).items())]))
            transfer(name, {index: [_project(short_docs[index]['body'], match['span'], _norm(short_docs[index]['body']))
                                   for match in matches] for index, matches in moved.items()}, 'short')
            if keep:
                independent_qualified = True
                variant_counts = Counter()
                for matches in rest.values():
                    variant_counts.update({match['text'] for match in matches})
                residual.update(frame_share=share, link_ratio=links,
                                variants=[dict(text=text, count=count) for text, count in sorted(variant_counts.items())])
                replacements[name], changed_usage[name] = residual, residual_usage
            else:
                removed.add(name)
        if independent_qualified:
            removed, replacements, changed_usage, projected_families = before_component
            diagnostics['expressionGroupDeclined'] += 1
            for diagnostic in diagnostics['expressionGroupResiduals'][residual_start:]:
                diagnostic.update(groupApplied=False, reason='qualified_independent_residual')
            continue
        # Preserve covered nested diagnostics using actual scope; never use the
        # existing contains list as a certificate to remove candidate rows.
        for row in (seed, *(by_name[name] for name, *_ in linked)):
            for fragment in row.get('contains', ()):
                fragments.setdefault(fragment['text'], dict(fragment))
        group['contains'] = sorted((fragment for name, fragment in fragments.items() if name != core),
                                   key=lambda row: (-len(row['text']), row['text']))
        replacements[core], changed_usage[core] = group, people
        diagnostics['expressionGroups'] += 1
    projected = [replacements.get(row['text'], row) for row in candidates if row['text'] not in removed]
    allowed = {row['text'] for row in projected}
    return projected, {name: counts for name, counts in changed_usage.items() if name in allowed}, projected_families, diagnostics


def _covered_by_literal(row, host, hits, positions, rows, usage):
    """Certify the short miner's raw spans against one admitted long literal."""
    from ..toolkit.memes import normalization_map

    if not hits or len(hits) != row['count'] or len(positions) != host['count']:
        return None
    senders, spellings = Counter(), Counter()
    occurrences = 0
    first = last = None
    for ordinal, (index, matches) in enumerate(hits.items()):
        check_work(ordinal)
        owners = positions.get(index)
        if not owners or not matches or not 0 <= index < len(rows):
            return None
        sender, ts, _, raw, _ = rows[index]
        body, offsets = normalization_map(raw)
        spans = [(offsets[start][0], offsets[end - 1][1]) for start, end in owners
                 if 0 <= start < end <= len(body) and body[start:end] == host['text']]
        if not spans:
            return None
        distinct = set()
        for match in matches:
            left, right = match['span']
            if (not 0 <= left < right <= len(raw) or raw[left:right] != match['text']
                    or not any(start <= left and right <= end for start, end in spans)):
                return None
            distinct.add((left, right))
        # Several boundary completions can point at one raw occurrence.
        spellings.update({match['text'] for match in matches})
        occurrences += len(_outer(distinct))
        senders[sender] += 1
        first = ts if first is None else min(first, ts)
        last = ts if last is None else max(last, ts)
    expected = {entry['text']: entry['count'] for entry in row.get('variants', ())}
    if ((expected and spellings != expected) or len(senders) != row['senders']
            or senders != usage.get(row['text'])):
        return None
    return dict(text=row['text'], n=len(hits), senders=len(senders),
                occurrences=occurrences, first_ts=first, last_ts=last)


def absorb_literal_fragments(candidates, usage, rows, mining, short, settings):
    """A short form with even one independent occurrence keeps its own evidence."""
    from .culture_review import expression_rule_names
    from ..toolkit.matching import PhraseMatcher

    admitted = getattr(mining, '_candidate_evidence', None)
    raw_hits = getattr(short, '_candidate_evidence', None)
    if not admitted or not raw_hits:
        return candidates, usage
    protected = expression_rule_names(settings)
    fragments = {row['text']: row for row in candidates
                 if row.get('source') == 'short' and row['text'] not in protected}
    if not fragments:
        return candidates, usage
    matcher = PhraseMatcher(fragments)
    absorbed, additions = set(), defaultdict(list)
    for ordinal, host in enumerate(candidates):
        check_work(ordinal)
        name = host['text']
        if host.get('source') not in ('A1', 'A2') or name in protected:
            continue
        for term in sorted(matcher.matches(name) - absorbed):
            row = fragments[term]
            if row['count'] > host['count']:
                continue
            fragment = _covered_by_literal(row, host, raw_hits.get(term, {}), admitted.get(name, {}), rows, usage)
            if fragment:
                absorbed.add(term)
                if not any(part['text'] == term for part in host['contains']):
                    additions[name].append(fragment)
    if not absorbed:
        return candidates, usage
    kept = []
    for row in candidates:
        name = row['text']
        if name in additions:
            row = dict(row, contains=[*row['contains'], *additions[name]])
        if name not in absorbed:
            kept.append(row)
    return kept, {name: counts for name, counts in usage.items() if name not in absorbed}


def private_short_data(mining):
    """Expose admitted evidence to the next source, never to public candidates."""
    return (freeze(getattr(mining, '_candidate_evidence', {}) or {}),
            freeze(getattr(mining, '_source_documents', {}) or {}),
            getattr(mining, '_options', None), tuple(getattr(mining, '_excluded_texts', ())))
