"""Group and edit expressions using admitted message positions."""
import re
import unicodedata
from collections import Counter, defaultdict
from itertools import groupby

from .culture_support import check_work, observation_db
from .frozen import freeze_positions
from ..toolkit.matching import PhraseMatcher
from ..toolkit.memes import cjk_ratio_ok, clean_text, normalization_map, normalize_text
from ..toolkit.text_clean import URL_RE


class ExpressionReviewError(ValueError):
    """A correction cannot be certified from the admitted expression evidence."""


def expression_rule_names(settings):
    merges = settings.get('mergedMemes', {})
    splits = settings.get('splitMemes', {})
    return {*merges, *merges.values(), *splits, *settings.get('addedMemes', ()),
            *(form for forms in splits.values() for form in forms)}


def _whole_forms(row):
    if row.get('supportScope') == 'validated_bodies':
        return {variant['text'] for variant in row['variants']}
    return set(row.get('_shared_body_group', ()))


def _admitted_spans(row, rows, mining, short, family, body_memberships):
    """Yield spelling and offsets in the URL-cleaned source body."""
    name = row['text']
    source = row.get('source')
    forms = _whole_forms(row)
    if forms:
        pure = getattr(getattr(mining, 'family_options', None), 'pure_text_only', False)
        for position, form in body_memberships(forms):
            sender, _, _, body, images = rows[position]
            if row.get('supportScope') != 'validated_bodies' and (not sender or (pure and images)):
                continue
            _, offsets = normalization_map(body)
            if offsets:
                yield position, form, offsets[0][0], offsets[-1][1]
        return
    if source == 'short':
        for position, hits in short._candidate_evidence.get(name, {}).items():
            for match in hits:
                yield position, match['text'], *match['span']
        return
    if source == 'family' and family is not None:
        records = ((mining._source_documents[hit['message']]['message'], form, hit['spans'])
                   for form, hits in family['_memberEvidence'].items() for hit in hits)
    else:
        records = ((position, name, spans)
                   for position, spans in mining._candidate_evidence.get(name, {}).items())
    for ordinal, (position, form, spans) in enumerate(records):
        check_work(ordinal)
        if not 0 <= position < len(rows):
            raise ExpressionReviewError('表达的命中位置与原文不一致，修改未应用。')
        body, offsets = normalization_map(rows[position][3])
        for start, end in spans:
            if not 0 <= start < end <= len(body) or body[start:end] != form:
                raise ExpressionReviewError('表达的命中位置与原文不一致，修改未应用。')
            yield position, form, offsets[start][0], offsets[end - 1][1]


def _outer(spans):
    """Keep distinct occurrences, preferring the complete spelling at a position."""
    right = -1
    for start, end, form in sorted(set(spans), key=lambda hit: (hit[0], -hit[1], hit[2])):
        if end > right:
            yield start, end, form
            right = end


def _custom_spans(body, matcher):
    """Match continuous text outside URLs, returning offsets in the cleaned body."""
    def ascii_word(char):
        return char.isascii() and (char.isalnum() or char == '_')

    def scan(start, end, removed):
        text = body[start:end]
        for form, left, right in matcher.spans(text):
            if ((left and ascii_word(form[0]) and ascii_word(text[left-1]))
                    or (right < len(text) and ascii_word(form[-1]) and ascii_word(text[right]))):
                continue
            yield form, left+start-removed, right+start-removed

    start = removed = 0
    if ':' in body or '.' in body:
        for url in URL_RE.finditer(body):
            yield from scan(start, url.start(), removed)
            start = url.end()
            removed += url.end()-url.start()-1
    yield from scan(start, len(body), removed)


_HIT_TABLES = """CREATE TABLE hits(owner TEXT, position INTEGER, start INTEGER, end INTEGER,
    form TEXT, PRIMARY KEY(owner,position,start,end,form)) WITHOUT ROWID;
    CREATE TABLE messages(position INTEGER PRIMARY KEY,sender TEXT,ts INTEGER);
    CREATE TEMP TABLE owner_seen(position INTEGER PRIMARY KEY);"""


def _record_hit(db, rows, owner, position, start, end, form):
    if db.execute('INSERT OR IGNORE INTO hits VALUES(?,?,?,?,?)',
                  (owner, position, start, end, form)).rowcount:
        if db.execute('SELECT 1 FROM messages WHERE position=?', (position,)).fetchone() is None:
            sender, ts, *_ = rows[position]
            db.execute('INSERT INTO messages VALUES(?,?,?)', (position, sender, ts))


def _project_hits(db, mining, excluded=(), *, source='review'):
    projected, evidence = {}, {}
    projected_usage = {}
    gap = getattr(getattr(mining, 'family_options', None), 'burst_gap_h', 6) * 3_600_000
    for name, in db.execute('SELECT DISTINCT owner FROM hits ORDER BY owner'):
        if name in excluded:
            continue
        variants = Counter()
        for form, count in db.execute('SELECT form,count(DISTINCT position) FROM hits WHERE owner=? GROUP BY form', (name,)):
            variants[form] = count
        people, days, last, first = Counter(), set(), None, None
        bursts = size = max_burst = count = 0
        for sender, ts in db.execute('''SELECT sender,ts FROM messages WHERE position IN
                (SELECT position FROM hits WHERE owner=?) ORDER BY ts,position''', (name,)):
            check_work(count)
            if first is None:
                first = ts
            if last is None or ts - last > gap:
                size = 0
                bursts += 1
            last = ts
            size += 1
            max_burst = max(max_burst, size)
            count += 1
            people[sender] += 1
            days.add((ts + 8 * 3_600_000) // 86_400_000)

        def positions():
            query = db.execute('SELECT position,start,end,form FROM hits WHERE owner=? ORDER BY position', (name,))
            for position, matches in groupby(query, key=lambda row: row[0]):
                yield position, tuple((start, end, form) for _, start, end, form in matches)

        evidence[name] = freeze_positions(positions())
        occurrences = sum(sum(1 for _ in _outer(spans)) for _, spans in evidence[name].items())
        projected[name] = dict(text=name, count=count, occurrences=occurrences,
            source=source, supportScope='review_positions', senders=len(people),
            first_ts=first, last_ts=last, span_hours=(last-first)/3_600_000,
            days=len(days), reuse_episodes=bursts, bursts=bursts, top_share=max(people.values())/count,
            burst_share=max_burst/count, variants=[dict(text=form,count=n) for form,n in
                sorted(variants.items(), key=lambda pair: (-pair[1], pair[0]))],
            left_slots=[], right_slots=[], contains=[])
        projected_usage[name] = dict(people)
    return projected, projected_usage, evidence


_ARRIVAL_FORM = re.compile(r'([㐀-鿿]+的)(要)?来([了啦])?')


def _arrival_forms(row):
    name = row['text']
    forms = {name, *(variant['text'] for variant in row.get('variants', ()))}
    match = _ARRIVAL_FORM.fullmatch(name)
    if match is None:
        return None, {}
    stem = match[1]
    matches = {form: _ARRIVAL_FORM.fullmatch(form) for form in forms}
    if any(match is None or match[1] != stem for match in matches.values()):
        return None, {}
    return stem, matches


def _parallel_arrival_forms(matches):
    return any({(None, ending), ('要', ending)} <= matches for ending in ('了', '啦'))


def _import_template_hits(db, stem, sources, rows, mining, short):
    for row, forms in sources:
        db.execute('DELETE FROM owner_seen')
        try:
            spans = _admitted_spans(row, rows, mining, short, None, None)
            for index, (position, form, start, end) in enumerate(spans):
                check_work(index)
                if form not in forms or not 0 <= position < len(rows):
                    return False
                body = rows[position][3]
                if not 0 <= start < end <= len(body) or (row['source'] == 'short' and body[start:end] != form):
                    return False
                _record_hit(db, rows, stem, position, start, end, form)
                db.execute('INSERT OR IGNORE INTO owner_seen VALUES(?)', (position,))
        except ExpressionReviewError:
            return False
        if db.execute('SELECT count(*) FROM owner_seen').fetchone()[0] != row['count']:
            return False
    return True


def restore_whole_spellings(candidates, usage, rows, mining, short, settings, evidence):
    """Use an exact observed message when every hit has that single full form."""
    admitted = getattr(short, '_candidate_evidence', None)
    if not admitted:
        return candidates, usage
    occupied = {row['text']: row for row in candidates}
    literals = getattr(mining, '_candidate_evidence', {}) or {}
    protected = expression_rule_names(settings)
    result, people = [], dict(usage)
    for row in candidates:
        name = row['text']
        result.append(row)
        if (row.get('source') != 'short' or row.get('supportScope') or name in protected
                or name not in usage):
            continue
        forms = [v['text'] for v in row.get('variants', ()) if v['count'] == row['count']
                 and v['text'] != name]
        if not forms:
            continue
        whole = max(forms, key=lambda text: (len(text), text))
        hits = admitted.get(name, {})
        existing = occupied.get(whole)
        if existing and (whole in protected or existing.get('source') not in ('A1', 'A2')
                         or usage.get(whole) != usage[name] or existing['count'] != row['count']):
            continue
        support = literals.get(whole, {}) if existing else {}
        if existing and len(support) != len(hits):
            continue
        if not hits or len(hits) != row['count']:
            continue
        counts = Counter()
        for ordinal, (index, matches) in enumerate(hits.items()):
            check_work(ordinal)
            if not 0 <= index < len(rows) or rows[index][3] != whole or not any(
                    hit['text'] == whole and tuple(hit['span']) == (0, len(whole)) for hit in matches):
                break
            if existing and tuple(support.get(index, ())) != ((0, len(whole)),):
                break
            counts[rows[index][0]] += 1
        else:
            if counts != usage[name]:
                continue
            if existing:
                result.pop()
                people.pop(name)
                continue
            people[whole] = people.pop(name)
            evidence[whole] = freeze_positions((index, ((0, len(whole), whole),)) for index in hits)
            updated = dict(row, text=whole, variants=[dict(text=whole, count=len(hits))],
                           occurrences=len(hits), supportScope='review_positions')
            for key in ('boundary_completion', 'in_dict'):
                updated.pop(key, None)
            occupied[whole] = updated
            result[-1] = updated
    return result, people


def group_short_templates(candidates, usage, rows, mining, short, settings):
    """Reconcile short spellings of the same arrival construction across miners."""
    if short is None:
        return candidates, usage, {}
    # A correction to the representative can use the grouped evidence. Keep
    # input rows if a rule explicitly addresses a would-be absorbed candidate.
    merges = settings.get('mergedMemes', {})
    corrected = {*merges, *merges.values(), *settings.get('splitMemes', {})}
    excluded = {*getattr(mining, '_excluded_texts', ()), *getattr(short, '_excluded_texts', ()),
                *settings.get('addedMemes', ()), *settings.get('excludedMemes', ())}
    by_name = {row['text']: row for row in candidates}
    groups = defaultdict(list)
    for row in candidates:
        if (row.get('source') not in {'short', 'A1', 'A2', 'shared'}
                or row.get('supportScope') or _whole_forms(row)):
            continue
        stem, forms = _arrival_forms(row)
        if forms:
            groups[stem].append((row, forms))
    # Exact text duplicates are normally shown once. The short miner's own
    # spans can still contribute distinct messages to that visible candidate.
    for row in short.candidates:
        visible = by_name.get(row['text'])
        if visible is None or visible.get('source') == 'short':
            continue
        stem, forms = _arrival_forms(row)
        if forms and any(parent is visible for parent, _ in groups.get(stem, ())):
            groups[stem].append((dict(row, source='short'), forms))

    replacements, removed, grouped_usage, evidence = {}, set(), {}, {}
    for stem, sources in groups.items():
        names = {row['text'] for row, _ in sources}
        forms = {form: match for _, spellings in sources for form, match in spellings.items()}
        if (not any(row['source'] == 'short' for row, _ in sources)
                or not _parallel_arrival_forms({match.groups()[1:] for match in forms.values()})
                or excluded.intersection(forms)
                or any(form in by_name and form not in names for form in forms)):
            continue
        with observation_db() as db:
            db.executescript(_HIT_TABLES)
            if not _import_template_hits(db, stem, sources, rows, mining, short):
                continue
            # All forms share the same beginning. Only hits starting at the
            # same character compete, even when a message contains both forms.
            db.execute('''DELETE FROM hits AS shorter WHERE EXISTS (
                SELECT 1 FROM hits AS longer WHERE longer.owner=shorter.owner
                AND longer.position=shorter.position AND longer.start=shorter.start
                AND longer.end>shorter.end)''')
            observed = db.execute('''SELECT form, count(DISTINCT position) AS n FROM hits
                GROUP BY form ORDER BY n DESC, form''').fetchall()
            slots = {forms[form].groups()[1:] for form, _ in observed}
            if not _parallel_arrival_forms(slots):
                continue
            representative = observed[0][0]
            if (names - {representative}).intersection(corrected):
                continue
            db.execute('UPDATE hits SET owner=?', (representative,))
            projected, people, positions = _project_hits(db, mining, source='short_template')
        endings = '／'.join(ending for ending in ('了', '啦') if any(slot[1] == ending for slot in slots))
        projected[representative]['template'] = f'{stem}［要］来［{endings}］'
        replacements.update(projected)
        grouped_usage.update(people)
        evidence.update(positions)
        removed.update(names)

    if not replacements:
        return candidates, usage, {}
    result = [replacements.get(row['text'], row) for row in candidates
              if row['text'] not in removed or row['text'] in replacements]
    result.extend(row for name, row in replacements.items() if name not in by_name)
    return result, {**{name: people for name, people in usage.items() if name not in removed},
                    **grouped_usage}, evidence


def _partition_owned_hits(db, residual, row, rows, mining, short, usage, prior, allowed):
    from .culture_groups import _literal_spans

    name = row['text']
    is_short = row['source'] == 'short'
    raw_hits = (short if is_short else mining)._candidate_evidence.get(name, {})
    evidence = prior if prior is not None else raw_hits
    if not evidence or len(evidence) != row['count']:
        return None
    residual.execute('DELETE FROM hits')
    db.execute('DELETE FROM parts')
    senders, frames = Counter(), Counter()
    independent = embedded = links = 0
    previous_overlap = row.get('embeddedMessages', 0) + row['count'] - row.get('totalMessages', row['count'])
    for ordinal, (pos, hits) in enumerate(evidence.items()):
        check_work(ordinal)
        if not hits or not 0 <= pos < len(rows):
            return None
        sender, _, _, body, _ = rows[pos]
        senders[sender] += 1
        if is_short:
            source_hits = raw_hits.get(pos, ()) if prior is not None else hits
            matches = {tuple(hit['span']): hit for hit in source_hits}
        if prior is not None:
            spans = hits
        elif is_short:
            spans = [(left, right, hit['text']) for (left, right), hit in matches.items()]
        else:
            bounds = _literal_spans(body, name, hits)
            if not bounds:
                return None
            spans = [(left, right, body[left:right]) for left, right in bounds]
        if any(not 0 <= left < right <= len(body) or body[left:right] != form for left, right, form in spans):
            return None

        # Raw variants at the same location can be nested. Test the maximal
        # spellings, preserving a second use elsewhere in the same message.
        owners = db.execute('SELECT owner,start,end FROM hits WHERE position=?', (pos,)).fetchall()
        covered, rest = set(), []
        for left, right, form in _outer(spans):
            hosts = {owner for owner, start, end in owners
                     if (allowed is None or owner in allowed) and start <= left and right <= end
                     and end-start > right-left}
            if hosts:
                covered.update(hosts)
            else:
                rest.append((left, right, form))
        if covered:
            db.executemany('INSERT INTO parts VALUES(?,?)', ((owner, pos) for owner in covered))
            # Literal reconciliation may already have counted this message
            # as embedded while retaining an independent position.
            already = False
            if previous_overlap:
                original = getattr(short, '_candidate_evidence', {}).get(name, {}).get(pos, ())
                if not original:
                    return None
                remaining = {(left, right) for left, right, _ in spans}
                already = any((left, right) not in remaining for left, right, _ in
                              _outer((*hit['span'], hit['text']) for hit in original))
            embedded += not already
        if rest:
            independent += 1
            if is_short:
                doc = getattr(short, '_source_documents', {}).get(pos)
                if not doc or doc['body'] != body:
                    return None
                links += bool(doc.get('link'))
                chosen = max((matches[left, right] for left, right, _ in rest),
                             key=lambda h: (len(h['text']), h['text']))
                frames[chosen['left'], chosen['right']] += 1
            for left, right, form in rest:
                _record_hit(residual, rows, name, pos, left, right, form)
    if senders != usage.get(name) or not db.execute('SELECT 1 FROM parts LIMIT 1').fetchone():
        return None
    return independent, row.get('embeddedMessages', 0) + embedded, frames, links


def _independent_use(db, row, mining, short, independent, frames, links):
    if not independent:
        return None
    if row['source'] == 'short':
        from .culture_groups import _independent_candidate
        return _independent_candidate(db, row, mining, short, independent, frames, links)
    if independent < mining.family_options.min_count:
        return None
    projected, people, evidence = _project_hits(db, mining, source=row['source'])
    name = row['text']
    updated = dict(row, **projected[name])
    for key in ('score', 'cohesion', 'fixedness', 'burst_duration_h', 'self_ratio', 'end_ratio'):
        updated.pop(key, None)
    return updated, people[name], evidence[name]


def absorb_family_fragments(candidates, usage, rows, mining, short, settings, review_evidence=None):
    """Reconcile templates, then examine long windows with multiple remaining owners."""
    protected = expression_rule_names(settings)
    eligible = {r['text']: r for r in candidates if r['text'] not in protected}
    families = {f['candidateText']: f for f in getattr(mining, 'family_records', ())
                if eligible.get(f.get('candidateText'), {}).get('source') == 'family' and f.get('_memberEvidence')}
    if families and getattr(mining, '_source_documents', None):
        candidates, usage = _absorb_fragments(candidates, usage, rows, mining, short, protected, review_evidence,
                                              {name: eligible[name] for name in families}, families)

    # The long miner keeps common trunks until it has grouped their expansions.
    # Only reconsider ungrouped windows with several surviving literal owners.
    windows = {r['text'] for r in candidates if r.get('source') == 'A2'
               and r['text'] not in protected and not r.get('supportScope')}
    links, literals = defaultdict(set), {}
    for row in candidates:
        name = row['text']
        if name in protected or row.get('source') not in ('A1', 'A2') or row.get('supportScope'):
            continue
        for part in row.get('contains', ()):
            term = part['text']
            if term in windows and term != name and term in name:
                links[term].add(name)
                literals[name] = row
    targets = {term: names for term, names in links.items() if len(names) > 1}
    if not targets or not getattr(mining, '_candidate_evidence', None):
        return candidates, usage
    owners = {name: literals[name] for names in targets.values() for name in names}
    return _absorb_fragments(candidates, usage, rows, mining, short, protected, review_evidence,
                             owners, {}, targets)


def _absorb_fragments(candidates, usage, rows, mining, short, protected, review_evidence,
                      owners, families, targets=None):
    removed, additions, replacements = set(), defaultdict(list), {}
    people = dict(usage)
    with observation_db() as db:
        db.executescript(_HIT_TABLES + """
            CREATE INDEX coverage ON hits(position,start,end);
            CREATE TEMP TABLE parts(owner TEXT,position INTEGER,PRIMARY KEY(owner,position)) WITHOUT ROWID;""")

        def complete(row):
            counts = dict(db.execute('''SELECT sender,count(*) FROM messages WHERE position IN
                (SELECT position FROM owner_seen) GROUP BY sender'''))
            return bool(counts) and sum(counts.values()) == row['count'] and counts == usage.get(row['text'])

        valid = set()
        for name in owners:
            family = families.get(name)
            db.execute('DELETE FROM owner_seen')
            try:
                for pos, form, left, right in _admitted_spans(owners[name], rows, mining, short, family, None):
                    if owners[name]['source'] == 'short' and (
                            not 0 <= pos < len(rows) or not 0 <= left < right <= len(rows[pos][3])
                            or rows[pos][3][left:right] != form or _spelling(form) != _spelling(name)):
                        raise ExpressionReviewError('短语变体与命中位置不一致')
                    _record_hit(db, rows, name, pos, left, right, form)
                    db.execute('INSERT OR IGNORE INTO owner_seen VALUES(?)', (pos,))
                if complete(owners[name]):
                    valid.add(name)
                    continue
            except (ExpressionReviewError, KeyError, IndexError):
                pass
            db.execute('DELETE FROM hits WHERE owner=?', (name,))
        if not valid:
            return candidates, usage

        with observation_db() as residual:
            residual.executescript(_HIT_TABLES)
            for row in candidates:
                name, source = row['text'], row.get('source')
                if (source not in ('A1', 'A2', 'shared', 'short') or name in protected
                        or _whole_forms(row)
                        or not getattr(short if source == 'short' else mining, '_candidate_evidence', None)):
                    continue
                allowed = targets.get(name) if targets is not None else None
                if targets is not None and (not allowed or not allowed <= valid):
                    continue
                prior = (review_evidence or {}).get(name)
                if row.get('supportScope') and (not prior or 'embeddedMessages' not in row):
                    continue
                try:
                    result = _partition_owned_hits(db, residual, row, rows, mining, short, usage, prior, allowed)
                except (KeyError, IndexError):
                    continue
                if not result:
                    continue
                independent, embedded, frames, links = result
                options = (getattr(short, '_source_options', None) if source == 'short'
                           else getattr(mining, 'family_options', None))
                if independent and (review_evidence is None or not options):
                    continue
                retained = _independent_use(residual, row, mining, short, independent, frames, links)
                if retained:
                    updated, people[name], review_evidence[name] = retained
                    updated.update(totalMessages=row.get('totalMessages', row['count']), embeddedMessages=embedded)
                    replacements[name] = updated
                else:
                    removed.add(name)
                    if review_evidence is not None:
                        review_evidence.pop(name, None)
                for owner, n in db.execute('SELECT owner,count(*) FROM parts GROUP BY owner'):
                    additions[owner].append(dict(text=name, n=n))
    kept = []
    for row in candidates:
        name = row['text']
        row = replacements.get(name, row)
        if name in additions:
            existing = {part['text']: part for part in row.get('contains', ())}
            for part in additions[name]:
                existing.setdefault(part['text'], part)
            row = dict(row, contains=list(existing.values()))
        if name not in removed:
            kept.append(row)
    return kept, {name: counts for name, counts in people.items() if name not in removed}


def _spelling(text):
    return unicodedata.normalize('NFKC', text).lower()


def _same_spelling_union(db, pair, usage, rows, mining, short):
    """Both miners must point at the same raw interval at least once."""
    key, alias = (row['text'] for row in pair)
    for row in pair:
        name = row['text']
        spans = _admitted_spans(row, rows, mining, short, None, None)
        for index, (pos, form, left, right) in enumerate(spans):
            check_work(index)
            if not 0 <= pos < len(rows) or not 0 <= left < right <= len(rows[pos][3]):
                return None
            raw = rows[pos][3][left:right]
            if _spelling(raw) != key or (row['source'] == 'short' and form != raw):
                return None
            _record_hit(db, rows, name, pos, left, right, raw)
        counts = dict(db.execute("""SELECT sender,count(*) FROM messages WHERE position IN
            (SELECT position FROM hits WHERE owner=?) GROUP BY sender""", (name,)))
        if sum(counts.values()) != row['count'] or counts != usage.get(name):
            return None
    if not db.execute("""SELECT 1 FROM hits a JOIN hits b USING(position,start,end)
                         WHERE a.owner=? AND b.owner=? LIMIT 1""", (key, alias)).fetchone():
        return None
    db.execute('UPDATE OR IGNORE hits SET owner=? WHERE owner=?', (key, alias))
    db.execute('DELETE FROM hits WHERE owner=?', (alias,))
    return _project_hits(db, mining, source=pair[0]['source'])


def reconcile_spellings(candidates, usage, rows, mining, short, settings, evidence):
    """Resolve literal spelling differences without assuming a miner's length order."""
    if not getattr(short, '_candidate_evidence', None) or not getattr(mining, '_candidate_evidence', None):
        return candidates, usage
    protected = expression_rule_names(settings)
    literals = {r['text']: r for r in candidates if r.get('source') in ('A1', 'A2', 'shared')
                and r['text'] not in protected and not _whole_forms(r)}
    if not literals:
        return candidates, usage
    matcher = PhraseMatcher(literals)
    owners, targets, aliases = {}, defaultdict(set), defaultdict(list)
    for row in candidates:
        name = row['text']
        if row.get('source') != 'short' or name in protected or row.get('supportScope'):
            continue
        key = _spelling(name)
        if any(_spelling(v['text']) != key for v in row.get('variants', ())):
            continue
        if key in literals and key != name and not literals[key].get('supportScope'):
            aliases[key].append(row)
        for term in matcher.matches(key) - {key}:
            targets[term].add(name)
            owners[name] = row
    if targets:
        candidates, usage = _absorb_fragments(candidates, usage, rows, mining, short, protected,
                                              evidence, owners, {}, targets)
    removed, replacements, combined = set(), {}, {}
    for key, forms in aliases.items():
        if key in targets or len(forms) != 1:
            continue
        with observation_db() as db:
            db.executescript(_HIT_TABLES)
            try:
                result = _same_spelling_union(db, (literals[key], forms[0]), usage, rows, mining, short)
            except (ExpressionReviewError, KeyError, IndexError):
                continue
            if not result:
                continue
            projected, people, positions = result
            replacements[key] = dict(projected[key], verdict=literals[key].get('verdict', '长尾'))
            removed.add(forms[0]['text'])
            combined.update(people)
            evidence.update(positions)
    if not removed:
        return candidates, usage
    return ([replacements.get(row['text'], row) for row in candidates if row['text'] not in removed],
            {name: combined.get(name, counts) for name, counts in usage.items() if name not in removed})


def _aligned_windows(candidates, mining, protected):
    """Group one-hit A2 windows with identical messages and rigid relative offsets."""
    admitted = getattr(mining, '_candidate_evidence', {}) or {}
    buckets = defaultdict(list)
    for row in candidates:
        # Larger evidence tables may be disk-backed. Never materialize them for
        # this optional reconciliation, or infer positions from equal totals.
        if (row.get('source') == 'A2' and not row.get('supportScope')
                and row['text'] not in protected and 1 < row['count'] <= 4096
                and row.get('occurrences') == row['count']):
            buckets[row['count']].append(row['text'])
    for count, names in buckets.items():
        if len(names) < 2:
            continue
        groups = defaultdict(list)
        for index, name in enumerate(names):
            check_work(index)
            hits = admitted.get(name, {})
            if len(hits) != count:
                continue
            spans = sorted(hits.items())
            if any(len(parts) != 1 or parts[0][1] - parts[0][0] != len(name)
                   for _, parts in spans):
                continue
            anchor = spans[0][1][0][0]
            signature = tuple((pos, parts[0][0] - anchor) for pos, parts in spans)
            groups[signature].append((anchor, anchor + len(name), name))
        for signature, windows in groups.items():
            group = []
            end = 0
            for window in sorted(windows):
                if window[0] >= end:
                    if len(group) > 1:
                        yield signature, group
                    group = []
                group.append(window)
                end = max(end, window[1])
            if len(group) > 1:
                yield signature, group


def join_literal_windows(candidates, usage, rows, mining, settings, evidence):
    """Undo token-window cuts only where every position proves the same union."""
    options = getattr(mining, 'family_options', None)
    excluded = set(settings.get('excludedMemes', ())) | set(getattr(mining, '_excluded_texts', ()))
    reserved = {row['text'] for row in candidates} | set(settings.get('addedMemes', ()))
    removed, replacements, people = set(), {}, {}
    groups = _aligned_windows(candidates, mining, expression_rule_names(settings))
    for signature, windows in groups:
        left = windows[0][0]
        right = max(end for _, end, _ in windows)
        if right - left > getattr(options, 'max_len', 60):
            continue
        names = {name for _, _, name in windows}
        owners, matches = Counter(), []
        combined = None
        for index, (pos, delta) in enumerate(signature):
            check_work(index)
            if not 0 <= pos < len(rows):
                break
            sender, _, _, raw, _ = rows[pos]
            body, offsets = normalization_map(raw)
            start, end = left + delta, right + delta
            if (not 0 <= start < end <= len(body)
                    or any(body[a + delta:b + delta] != name for a, b, name in windows)):
                break
            text = body[start:end]
            if combined is not None and text != combined:
                break
            combined = text
            low, high = offsets[start][0], offsets[end - 1][1]
            matches.append((pos, low, high, raw[low:high]))
            owners[sender] += 1
        else:
            if (combined in reserved or not cjk_ratio_ok(combined, getattr(options, 'min_cjk_ratio', .5))
                    or any(usage.get(name) != owners for name in names)):
                continue
            reserved.add(combined)
            removed.update(names)
            if combined in excluded:
                continue
            with observation_db() as db:
                db.executescript(_HIT_TABLES)
                for match in matches:
                    _record_hit(db, rows, combined, *match)
                projected, attribution, positions = _project_hits(db, mining, source='A2')
            replacements[windows[0][2]] = projected[combined]
            people.update(attribution)
            evidence.update(positions)
    if not removed:
        return candidates, usage
    return ([replacements.get(row['text'], row) for row in candidates
             if row['text'] not in removed or row['text'] in replacements],
            {**{k: v for k, v in usage.items() if k not in removed}, **people})


def apply_expression_rules(candidates, usage, families, rows, mining, short, settings, *, original_texts=None, admitted_evidence=None):
    admitted_evidence = admitted_evidence or {}
    merges = settings.get('mergedMemes', {})
    splits = settings.get('splitMemes', {})
    excluded = set(settings.get('excludedMemes', ()))
    added = set(settings.get('addedMemes', ())) - excluded
    names = expression_rule_names(settings)
    by_name = {row['text']: row for row in candidates}
    source_families = {family.get('candidateText'): family for family in getattr(mining, 'family_records', ())}
    affected = [row for row in candidates if row['text'] in names]
    if not affected and not added:
        return candidates, usage, families, admitted_evidence

    with observation_db() as db:
        db.executescript(_HIT_TABLES + """CREATE TABLE bodies(position INTEGER PRIMARY KEY,body TEXT);
            CREATE INDEX bodies_form ON bodies(body);""")
        whole_bodies = set().union(*map(_whole_forms, affected))
        if whole_bodies:
            for position, (_, _, _, body, _) in enumerate(rows):
                check_work(position)
                form = normalize_text(clean_text(body))
                if form in whole_bodies:
                    db.execute('INSERT INTO bodies VALUES(?,?)', (position, form))

        def body_memberships(forms):
            for form in forms:
                yield from db.execute('SELECT position,body FROM bodies WHERE body=?', (form,))

        changed = set()
        for row in affected:
            name = row['text']
            if name in excluded and name in merges:
                changed.add(name)
                continue
            if name in admitted_evidence:
                matches = ((position, form, start, end) for position, spans in admitted_evidence[name].items()
                           for start, end, form in spans)
            else:
                matches = _admitted_spans(row, rows, mining, short, source_families.get(name), body_memberships)
            destination = merges.get(name, name)
            detached = set(splits.get(destination, ())) | set(splits.get(name, ()))
            # A per-owner import prevents a missing or stale evidence mapping
            # from silently replacing an existing row with a partial count.
            db.execute('DELETE FROM owner_seen')
            for index, (position, form, start, end) in enumerate(matches):
                check_work(index)
                owner = form if form in detached else destination
                _record_hit(db, rows, owner, position, start, end, form)
                db.execute('INSERT OR IGNORE INTO owner_seen VALUES(?)', (position,))
            if db.execute('SELECT count(*) FROM owner_seen').fetchone()[0] != row['count']:
                raise ExpressionReviewError('这项表达的命中证据不完整，修改未应用。')
            changed.add(name)

        if added:
            matcher = PhraseMatcher(added)
            texts = original_texts() if original_texts is not None else (row[3] for row in rows)
            for position, body in enumerate(texts):
                check_work(position)
                for form, start, end in _custom_spans(body or '', matcher):
                    destination = merges.get(form, form)
                    owner = form if form in splits.get(destination, ()) else destination
                    _record_hit(db, rows, owner, position, start, end, form)

        # Nested short spellings may refer to the same occurrence. When the
        # full spelling is detached, do not leave its shorter token behind.
        for owner, forms in splits.items():
            for form in forms:
                db.execute('''DELETE FROM hits AS residual WHERE residual.owner=?
                    AND EXISTS (SELECT 1 FROM hits moved WHERE moved.owner=? AND moved.form=?
                    AND moved.position=residual.position AND moved.start<=residual.start
                    AND moved.end>=residual.end)''', (merges.get(owner, owner), form, form))

        projected, projected_usage, evidence = _project_hits(db, mining, excluded)
        projected_usage = {**{name: counts for name, counts in usage.items() if name not in changed},
                           **projected_usage}
        result = [projected[row['text']] if row['text'] in projected else row for row in candidates
                  if row['text'] in projected or row['text'] not in changed]
        result.extend(row for name, row in projected.items() if name not in by_name)
        families = [family for family in families if family.get('candidateText') not in changed]
        evidence = {**{name: hits for name, hits in admitted_evidence.items() if name not in changed}, **evidence}
        return result, projected_usage, families, evidence
