"""Bounded, local source evidence and previews for per-report lexical review."""
from functools import lru_cache
import hashlib
import json
import re
from datetime import datetime, timezone, timedelta

from ..ingest.qce import load_export
from ..ingest.identity import build_identity_index
from ..ingest.privacy import build_alias_map
from ..measure.preprocess import Preprocessing
from ..measure.toolkit.text_clean import URL_RE, strip_urls


class ReviewSource:
    def __init__(self, export, settings, *, identity=None):
        self.identity = identity if identity is not None else build_identity_index(export.messages)
        self.preprocessing = Preprocessing(export, self.identity, input_settings=settings)
        self.messages = self.preprocessing.messages({}, {}).kept
        self._segmenters = {}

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


@lru_cache(maxsize=2)
def _parsed_source(path, stamp, expected_fingerprint):
    # Check the same immutable input as reanalysis. A replacement file must not
    # silently supply unrelated quotations, even when its filename is unchanged.
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    if 'sha256:' + digest.hexdigest() != expected_fingerprint:
        raise ValueError('原始聊天文件已变化，请重新导入后审核')
    export = load_export(path)
    return export, build_identity_index(export.messages)


@lru_cache(maxsize=2)
def source(path, stamp, expected_fingerprint, settings_json):
    export, identity = _parsed_source(path, stamp, expected_fingerprint)
    return ReviewSource(export, json.loads(settings_json), identity=identity)


def settings_json(settings):
    return json.dumps(settings, sort_keys=True, ensure_ascii=False)


def _terms_pattern(word, settings):
    terms = {word, *(alias for alias, target in settings.get('mergedWords', {}).items() if target == word)}
    patterns = []
    for term in sorted(terms, key=lambda x: (-len(x), x)):
        left = r'(?<![A-Za-z0-9_])' if term[0].isascii() and (term[0].isalnum() or term[0] == '_') else ''
        right = r'(?![A-Za-z0-9_])' if term[-1].isascii() and (term[-1].isalnum() or term[-1] == '_') else ''
        patterns.append(left + re.escape(term) + right)
    return re.compile('|'.join(patterns))


def _hits(text, pattern):
    urls = [(match.start(), match.end()) for match in URL_RE.finditer(text)]
    return [match for match in pattern.finditer(text)
            if not any(match.start() < end and match.end() > start for start, end in urls)]


def _redaction(snapshot, evidence_source):
    hide = set(snapshot.get('privacy', {}).get('hide', ()))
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
    visible = {member['pid']: member for member in snapshot['roster']}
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


def context(snapshot, evidence_source, word, *, limit=5, offset=0, domain='word'):
    if domain not in ('word', 'meme'):
        raise ValueError('未知文字审核领域')
    hide = set(snapshot.get('privacy', {}).get('hide', ()))
    result = {'analysisId': snapshot['analysisId'], 'word': word, 'domain': domain, 'available': True,
              'reason': None, 'totalMatches': 0, 'matchedMessages': 0, 'examples': [], 'hasMore': False}
    if 'excerpts' in hide:
        return dict(result, available=False, reason='本报告在分析时已隐藏聊天原文，无法展示原文例句。请使用保留原文的本地分析进行审核。')
    prep = evidence_source.preprocessing
    pattern = _terms_pattern(word, prep.input_settings if domain == 'word' else {})
    redact, member_name = _redaction(snapshot, evidence_source)
    values = snapshot.get('params', {}).get('meme.hot' if domain == 'meme' else 'word.cloud', {})
    segmenter = evidence_source.segmenter(settings_json(values), domain=domain)
    seen = set()
    distinct = 0
    for index, message in enumerate(evidence_source.messages):
        text = message.text or ''
        matches = _hits(text, pattern)
        if not matches:
            continue
        result['matchedMessages'] += 1
        result['totalMatches'] += len(matches)
        # Repeated identical chat lines are a poor evidence sample. Count all
        # occurrences but show distinct quotations with real surrounding text.
        if text in seen:
            continue
        seen.add(text)
        distinct += 1
        if distinct <= offset or len(result['examples']) >= limit:
            continue
        start = max(0, matches[0].start() - 240)
        end = min(len(text), max(start + 1000, matches[0].end() + 240))
        excerpt = ('…' if start else '') + text[start:end] + ('…' if end < len(text) else '')
        excerpt = redact(excerpt)
        highlights = [{'start': match.start(), 'end': match.end()} for match in _hits(excerpt, pattern)]
        analysis_text = prep.lexical_text(excerpt) if domain == 'word' else strip_urls(excerpt)
        instant = datetime.fromtimestamp(message.timestamp_ms / 1000, timezone(timedelta(hours=8)))
        result['examples'].append({'id': 'message-' + str(index), 'name': member_name(message),
            'time': instant.strftime('%Y-%m-%d' if 'precise_time' in hide else '%Y-%m-%d %H:%M:%S'),
            'text': excerpt, 'highlights': highlights, 'tokens': segmenter.cut(analysis_text),
            'analysisText': analysis_text, 'truncated': bool(start or end < len(text))})
    result['hasMore'] = distinct > offset + len(result['examples'])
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
