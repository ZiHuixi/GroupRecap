"""Bounded, local source evidence and previews for per-report lexical review."""
from functools import lru_cache
from collections import OrderedDict
import hashlib
import json
import re
import threading
from datetime import datetime, timezone, timedelta

from ..ingest.qce import load_export
from ..ingest.identity import build_identity_index
from ..ingest.privacy import build_alias_map
from ..measure.preprocess import Preprocessing
from ..measure.toolkit.text_clean import URL_RE, strip_urls


class ContextCancelled(Exception):
    """The browser left or selected another candidate."""


def _notify(progress, should_stop, stage, **details):
    if should_stop and should_stop():
        raise ContextCancelled()
    if progress:
        progress(dict(stage=stage, **details))


class ReviewSource:
    def __init__(self, export, settings, *, identity=None, progress=None, should_stop=None):
        self.identity = identity if identity is not None else build_identity_index(export.messages)
        _notify(progress, should_stop, 'scope')
        self.preprocessing = Preprocessing(export, self.identity, input_settings=settings)
        self.messages = self.preprocessing.messages({}, {}).kept
        self._segmenters = {}
        self._searches = OrderedDict()
        self._redactions = OrderedDict()
        self._lock = threading.RLock()

    def segmenter(self, values_json, *, domain='word'):
        if domain not in ('word', 'meme'):
            raise ValueError('未知文字审核领域')
        key = domain, values_json
        if key not in self._segmenters:
            if len(self._segmenters) >= 4:
                self._segmenters.clear()
            build = self.preprocessing.baseline_segmenter if domain == 'meme' else self.preprocessing.segmenter
            self._segmenters[key] = build({}, json.loads(values_json))
        return self._segmenters[key]


def _load_parsed_source(path, expected_fingerprint, progress=None, should_stop=None):
    # Check the same immutable input as reanalysis. A replacement file must not
    # silently supply unrelated quotations, even when its filename is unchanged.
    digest = hashlib.sha256()
    _notify(progress, should_stop, 'verify')
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            _notify(None, should_stop, 'verify')
            digest.update(chunk)
    if 'sha256:' + digest.hexdigest() != expected_fingerprint:
        raise ValueError('原始聊天文件已变化，请重新导入后审核')
    _notify(progress, should_stop, 'parse')
    export = load_export(path)
    # Parsing cannot be interrupted inside the import layer. Finish its small
    # identity index and retain this verified source even if the first browser
    # has switched words, so the next request does not parse the same file twice.
    _notify(progress, None, 'identity')
    return export, build_identity_index(export.messages)


@lru_cache(maxsize=2)
def _parsed_source(path, stamp, expected_fingerprint):
    return _load_parsed_source(path, expected_fingerprint)


@lru_cache(maxsize=2)
def source(path, stamp, expected_fingerprint, settings_json):
    export, identity = _parsed_source(path, stamp, expected_fingerprint)
    return ReviewSource(export, json.loads(settings_json), identity=identity)


class ReviewSourceCache:
    """App-owned sources: at most two parsed inputs and two filtered scopes.

    Serial construction prevents duplicate cold parses when users switch words.
    A cancelled waiter exits without creating another copy of the source.
    """
    def __init__(self):
        self.parsed = OrderedDict()
        self.sources = OrderedDict()
        self.lock = threading.Lock()

    def get(self, path, stamp, expected_fingerprint, settings, *, progress=None, should_stop=None):
        if not self.lock.acquire(blocking=False):
            _notify(progress, should_stop, 'waiting')
            while not self.lock.acquire(timeout=.1):
                _notify(None, should_stop, 'waiting')
        try:
            _notify(progress, should_stop, 'source')
            parsed_key = path, stamp, expected_fingerprint
            key = parsed_key + (settings,)
            if key not in self.sources:
                if parsed_key not in self.parsed:
                    self.parsed[parsed_key] = _load_parsed_source(path, expected_fingerprint, progress, should_stop)
                    while len(self.parsed) > 2:
                        expired, _ = self.parsed.popitem(last=False)
                        for scoped_key in list(self.sources):
                            if scoped_key[:3] == expired:
                                del self.sources[scoped_key]
                self.parsed.move_to_end(parsed_key)
                export, identity = self.parsed[parsed_key]
                self.sources[key] = ReviewSource(export, json.loads(settings), identity=identity,
                                                 progress=progress, should_stop=should_stop)
                while len(self.sources) > 2:
                    self.sources.popitem(last=False)
            self.sources.move_to_end(key)
            return self.sources[key]
        finally:
            self.lock.release()


def settings_json(settings):
    return json.dumps(settings, sort_keys=True, ensure_ascii=False)


def _terms_pattern(word, settings, variants=()):
    terms = {word, *(alias for alias, target in settings.get('mergedWords', {}).items() if target == word)}
    terms.update(term for term in variants if isinstance(term, str) and term)
    patterns = []
    for term in sorted(terms, key=lambda x: (-len(x), x)):
        left = r'(?<![A-Za-z0-9_])' if term[0].isascii() and (term[0].isalnum() or term[0] == '_') else ''
        right = r'(?![A-Za-z0-9_])' if term[-1].isascii() and (term[-1].isalnum() or term[-1] == '_') else ''
        patterns.append(left + re.escape(term) + right)
    return re.compile('|'.join(patterns))


def _hits(text, pattern):
    # Most messages do not contain the candidate. URL matching is significantly
    # more expensive and only needed after a possible candidate was found.
    matches = list(pattern.finditer(text))
    if not matches:
        return []
    urls = [(match.start(), match.end()) for match in URL_RE.finditer(text)]
    return [match for match in matches
            if not any(match.start() < end and match.end() > start for start, end in urls)]


def _redaction(snapshot, evidence_source):
    hide = set(snapshot.get('privacy', {}).get('hide', ()))
    visible = {member['pid']: member for member in snapshot['roster']}
    if not hide.intersection({'uin', 'nickname', 'group_name', 'group_id'}):
        def member_name(message):
            key = evidence_source.identity.key_of(message.sender)
            return visible.get(key, {}).get('name', evidence_source.identity.name_of(key))
        return lambda text: text, member_name
    counts = {}
    for message in evidence_source.messages:
        key = evidence_source.identity.key_of(message.sender)
        counts[key] = counts.get(key, 0) + 1
    # Include non-speaking, evidenced members in the same alias ordering used
    # by AnalysisSession.roster so pseudonyms agree with the current report.
    scoped_identity, _, _ = evidence_source.preprocessing.member_scope()
    senders = [{'key': key, 'uin': member.uin or key, 'message_count': counts.get(key, 0)}
               for key, member in scoped_identity.senders.items()]
    aliases = build_alias_map(senders)
    replacements = {}
    for member in senders:
        key = member['key']
        person = evidence_source.identity.senders.get(key) or scoped_identity.senders[key]
        pseudo = aliases[key]
        if 'uin' in hide:
            for raw in (key, person.uin):
                if raw:
                    replacements.setdefault(raw, pseudo)
        if 'nickname' in hide:
            for raw in (person.display_name, *person.aliases):
                if raw:
                    replacements.setdefault(raw, pseudo)
    for field, key in (('group_name', 'name'), ('group_id', 'group_id')):
        if field in hide:
            original = getattr(evidence_source.preprocessing.export.chat_info, key, '')
            if original:
                replacements[str(original)] = '本群' if key == 'name' else ''
    pattern = re.compile('|'.join(re.escape(key) for key in sorted(replacements, key=len, reverse=True))) if replacements else None
    def redact(text):
        return pattern.sub(lambda match: replacements[match.group()], text) if pattern else text
    def member_name(message):
        key = evidence_source.identity.key_of(message.sender)
        row = visible.get(aliases.get(key, key) if 'uin' in hide else key)
        return row['name'] if row else ('群友' if 'nickname' in hide else evidence_source.identity.name_of(key))
    return redact, member_name


def _variants(snapshot, word):
    """Only union spellings saved in this report; never rerun candidate mining."""
    terms = set()
    for item_id, outputs in snapshot.get('measures', {}).items():
        if not item_id.startswith('meme.'):
            continue
        for measure in outputs.values():
            for key, row in measure.get('rows', {}).items():
                extra = row.get('x') or {}
                if (extra.get('text') or extra.get('word') or key) == word:
                    terms.update(v['text'] for v in extra.get('variants', ()) if isinstance(v, dict) and isinstance(v.get('text'), str))
            facts = measure.get('facts', {})
            for pool in ('allCandidates', 'suppressedCandidates'):
                for candidate in facts.get(pool, ()):
                    if candidate.get('text') == word:
                        terms.update(v['text'] for v in candidate.get('variants', ()) if isinstance(v, dict) and isinstance(v.get('text'), str))
            for family in facts.get('families', ()):
                if family.get('candidateText') == word:
                    terms.update(v['text'] for v in family.get('members', ()) if isinstance(v.get('text'), str))
    return terms


def _search(evidence_source, pattern, *, progress=None, should_stop=None):
    key = pattern.pattern
    total = len(evidence_source.messages)
    if key in evidence_source._searches:
        evidence_source._searches.move_to_end(key)
        _notify(progress, should_stop, 'scan', scanned=total, total=total, cached=True)
        return evidence_source._searches[key]
    seen, indices = set(), []
    total_matches = matched_messages = 0
    _notify(progress, should_stop, 'scan', scanned=0, total=total)
    for index, message in enumerate(evidence_source.messages):
        if index and index % 512 == 0:
            _notify(progress, should_stop, 'scan', scanned=index, total=total)
        text = message.text or ''
        matches = _hits(text, pattern)
        if not matches:
            continue
        matched_messages += 1
        total_matches += len(matches)
        if text not in seen:
            seen.add(text)
            # API pagination is bounded to offset 10000 + limit 20. Keep exact
            # corpus counts without retaining an unbounded per-candidate index.
            if len(indices) < 10020:
                indices.append(index)
    _notify(progress, should_stop, 'scan', scanned=total, total=total)
    result = total_matches, matched_messages, len(seen), indices
    evidence_source._searches[key] = result
    while len(evidence_source._searches) > 12:
        evidence_source._searches.popitem(last=False)
    return result


def context(snapshot, evidence_source, word, *, limit=5, offset=0, domain='word', progress=None, should_stop=None):
    if not evidence_source._lock.acquire(blocking=False):
        _notify(progress, should_stop, 'waiting')
        while not evidence_source._lock.acquire(timeout=.1):
            _notify(None, should_stop, 'waiting')
    try:
        return _context(snapshot, evidence_source, word, limit=limit, offset=offset, domain=domain,
                        progress=progress, should_stop=should_stop)
    finally:
        evidence_source._lock.release()


def _context(snapshot, evidence_source, word, *, limit, offset, domain, progress, should_stop):
    if domain not in ('word', 'meme'):
        raise ValueError('未知文字审核领域')
    hide = set(snapshot.get('privacy', {}).get('hide', ()))
    result = {'analysisId': snapshot['analysisId'], 'word': word, 'domain': domain, 'available': True,
              'reason': None, 'totalMatches': 0, 'matchedMessages': 0, 'examples': [], 'hasMore': False}
    if 'excerpts' in hide:
        return dict(result, available=False, reason='本报告在分析时已隐藏聊天原文，无法展示原文例句。请使用保留原文的本地分析进行审核。')
    prep = evidence_source.preprocessing
    pattern = _terms_pattern(word, prep.input_settings if domain == 'word' else {},
                             _variants(snapshot, word) if domain == 'meme' else ())
    total_matches, matched_messages, distinct, indices = _search(evidence_source, pattern, progress=progress, should_stop=should_stop)
    result.update(totalMatches=total_matches, matchedMessages=matched_messages,
                  hasMore=distinct > offset + limit)
    page = indices[offset:offset + limit]
    if not page:
        return result
    _notify(progress, should_stop, 'examples')
    redaction_key = (tuple(sorted(hide)), tuple((member['pid'], member['name']) for member in snapshot['roster']))
    if redaction_key not in evidence_source._redactions:
        evidence_source._redactions[redaction_key] = _redaction(snapshot, evidence_source)
        while len(evidence_source._redactions) > 4:
            evidence_source._redactions.popitem(last=False)
    evidence_source._redactions.move_to_end(redaction_key)
    redact, member_name = evidence_source._redactions[redaction_key]
    values = snapshot.get('params', {}).get('meme.hot' if domain == 'meme' else 'word.cloud', {})
    segmenter = None
    if domain == 'word':
        _notify(progress, should_stop, 'segment')
        segmenter = evidence_source.segmenter(settings_json(values), domain=domain)
    for index in page:
        _notify(None, should_stop, 'examples')
        message = evidence_source.messages[index]
        text = message.text or ''
        matches = _hits(text, pattern)
        start = max(0, matches[0].start() - 240)
        end = min(len(text), max(start + 1000, matches[0].end() + 240))
        excerpt = ('…' if start else '') + text[start:end] + ('…' if end < len(text) else '')
        excerpt = redact(excerpt)
        highlights = [{'start': match.start(), 'end': match.end()} for match in _hits(excerpt, pattern)]
        analysis_text = prep.lexical_text(excerpt) if domain == 'word' else strip_urls(excerpt)
        instant = datetime.fromtimestamp(message.timestamp_ms / 1000, timezone(timedelta(hours=8)))
        result['examples'].append({'id': 'message-' + str(index), 'name': member_name(message),
            'time': instant.strftime('%Y-%m-%d' if 'precise_time' in hide else '%Y-%m-%d %H:%M:%S'),
            'text': excerpt, 'highlights': highlights, 'tokens': segmenter.cut(analysis_text) if segmenter else [],
            'analysisText': analysis_text, 'truncated': bool(start or end < len(text))})
    return result


def preview(snapshot, text, settings):
    # No source corpus or publication is needed: this is a private draft test.
    # An empty export supplies the same correction pipeline and options as a
    # real analysis, without modifying the source or the saved report settings.
    class EmptyExport:
        messages = ()
    identity = build_identity_index(())
    before = Preprocessing(EmptyExport(), identity, input_settings=snapshot['provenance']['inputSettings'])
    after = Preprocessing(EmptyExport(), identity, input_settings=settings)
    values = snapshot.get('params', {}).get('word.cloud', {})
    def evaluate(prep):
        analysis_text = prep.lexical_text(text)
        return {'text': analysis_text, 'tokens': prep.segmenter({}, values).cut(analysis_text)}
    old, new = evaluate(before), evaluate(after)
    return {'original': text, 'before': old, 'after': new, 'changed': old != new}
