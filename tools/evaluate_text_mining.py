"""Profile one real export locally; candidate output is private, never a gold label.

Examples (run each domain in a fresh Python process for comparable cold timings)::

    python tools/evaluate_text_mining.py <export-or-bundle-directory> --output runtime_outputs/all.json
    python tools/evaluate_text_mining.py <export> --domain word --output runtime_outputs/word.json
    python tools/evaluate_text_mining.py <export> --domain meme --output runtime_outputs/meme.json

The output includes candidate texts and must stay outside version control. A run
measures process-cold analysis, not cold filesystem caches. Peak RSS covers the
whole process (including import/ingest), not only the selected mining stage.
"""
from __future__ import annotations

import argparse
from collections import Counter, OrderedDict
from datetime import datetime, timezone
from difflib import SequenceMatcher
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.ingest.bundle import export_source
from app.ingest.identity import build_identity_index
from app.ingest.qce import load_export
from app.measure.analysis import AnalysisSession

ITEMS = ('word.cloud', 'word.pairs', 'word.abbrev', 'word.kaomoji',
         'meme.hot', 'meme.stats', 'meme.shortStats', 'meme.numeric')


def file_digest(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return 'sha256:' + digest.hexdigest()


def peak_rss_bytes():
    """OS process high-water mark; None when the platform cannot provide it."""
    if sys.platform == 'win32':
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in (
                    'PeakWorkingSetSize', 'WorkingSetSize', 'QuotaPeakPagedPoolUsage',
                    'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage',
                    'QuotaNonPagedPoolUsage', 'PagefileUsage', 'PeakPagefileUsage')]

        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        get_memory = ctypes.WinDLL('psapi', use_last_error=True).GetProcessMemoryInfo
        get_memory.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if get_memory(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return counters.PeakWorkingSetSize
        return None
    try:
        import resource
        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(value if sys.platform == 'darwin' else value * 1024)
    except (ImportError, AttributeError):
        return None


def environment():
    def git(*args):
        try:
            return subprocess.check_output(['git', *args], cwd=ROOT, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.CalledProcessError):
            return b''

    versions = {}
    for name in ('groupreport', 'jieba-fast', 'jieba', 'orjson', 'ijson'):
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    # Include uncommitted algorithm edits, which git HEAD alone cannot identify.
    sources = hashlib.sha256()
    for path in sorted((ROOT / 'app').rglob('*')):
        if path.is_file() and path.suffix in ('.py', '.txt', '.json'):
            sources.update(path.relative_to(ROOT).as_posix().encode())
            sources.update(path.read_bytes())
    return {'python': platform.python_version(), 'platform': platform.platform(),
            'processor': platform.processor(), 'logicalCpuCount': os.cpu_count(),
            'dependencies': versions, 'gitRevision': git('rev-parse', 'HEAD').decode().strip() or None,
            'appSourceFingerprint': 'sha256:' + sources.hexdigest(),
            'trackedDiffFingerprint': 'sha256:' + hashlib.sha256(git('diff', 'HEAD', '--', 'app')).hexdigest()}


class CacheProbe(OrderedDict):
    """Observe actual memoization lookups without changing materialization."""
    def __init__(self):
        super().__init__()
        self.hits = self.misses = 0

    def __contains__(self, key):
        present = super().__contains__(key)
        if present:
            self.hits += 1
        else:
            self.misses += 1
        return present


def compare_measures(before, after):
    old, new = before.get('measures', {}), after.get('measures', {})
    comparison = {}
    for item in sorted(old.keys() | new.keys()):
        left = old.get(item, {}).get('main', {}).get('rows', {})
        right = new.get(item, {}).get('main', {}).get('rows', {})
        overlap = left.keys() & right.keys()
        union = left.keys() | right.keys()
        comparison[item] = {'unchanged': old.get(item) == new.get(item),
                            'beforeRows': len(left), 'afterRows': len(right),
                            'sharedRows': len(overlap),
                            'jaccard': len(overlap) / len(union) if union else 1.0,
                            'added': sorted(right.keys() - left.keys()),
                            'removed': sorted(left.keys() - right.keys())}
    return comparison


def review_diagnostics(measures):
    """Keep pipeline evidence visible without treating review pools as labels."""
    word = measures.get('word.cloud', {}).get('main', {}).get('facts', {})
    meme = measures.get('meme.stats', {}).get('main', {}).get('facts', {})
    families = meme.get('families', ())
    candidates = meme.get('allCandidates', ())
    return {'discoverySummary': word.get('discoverySummary', {}),
            'discoveryEvidenceRows': len(word.get('discoveryEvidence', ())),
            'memeReviewCandidates': len(candidates),
            'memeSuppressedCandidates': len(meme.get('suppressedCandidates', ())),
            'memeVerdictCounts': dict(Counter(row.get('verdict', 'unknown') for row in candidates)),
            'memeFamilies': len(families),
            'memeFamilyJudgments': dict(Counter(row.get('evidence', {}).get('judgment', 'unknown') for row in families)),
            'memeFamilyMemberCounts': [len(row.get('members', ())) for row in families]}


def _sample_row(row, *, reasons):
    """Project only the candidate and aggregate evidence needed for triage."""
    fields = ('text', 'count', 'senders', 'verdict', 'days', 'reuse_episodes',
              'top_share', 'burst_share', 'score', 'source')
    return {'text': row.get('text'), **{key: row[key] for key in fields[1:] if key in row},
            'selectionReasons': reasons}


def review_selection(measures, *, limit=8):
    """Build a bounded, evidence-diverse queue for human review.

    This is a presentation aid, not a quality score. The original local result
    retains complete candidates; this projection highlights distinct signals.
    """
    word_facts = measures.get('word.cloud', {}).get('main', {}).get('facts', {})
    meme_facts = measures.get('meme.stats', {}).get('main', {}).get('facts', {})
    discoveries = word_facts.get('discoveryEvidence', ())
    words = sorted(discoveries, key=lambda row: (
        -int(row.get('appliedCount', 0) == 0), -row.get('documentFreq', 0),
        -row.get('freq', 0), row.get('text', '')))
    selected_words = []
    for row in words:
        if len(selected_words) >= limit:
            break
        selected_words.append({
            'text': row.get('text'), 'frequency': row.get('freq'),
            'messageSupport': row.get('documentFreq'), 'appliedCount': row.get('appliedCount'),
            'minPMI': row.get('minPMI'),
            'leftEntropy': row.get('leftEntropy'), 'rightEntropy': row.get('rightEntropy'),
            'selectionReasons': ['新词发现候选',
                '尚未应用到最终分词' if row.get('appliedCount', 0) == 0 else '已进入最终分词',
                '按消息覆盖优先展示；证据不等同于人工确认'],
        })

    candidates = meme_facts.get('allCandidates', ())
    # Keep these lanes separate: a one-day burst can be recap-worthy even when
    # it is not a persistent expression. Filter very short fragments from the
    # sample projection only; mining output and thresholds remain untouched.
    eligible = [row for row in candidates
                if isinstance(row.get('text'), str) and len(row['text']) >= 6
                and row.get('senders', 0) >= 3]
    reused = sorted((row for row in eligible if row.get('days', 0) >= 3
                     and row.get('reuse_episodes', 0) >= 3
                     and row.get('burst_share', 0) < 0.6),
                    key=lambda row: (-row.get('senders', 0), -row.get('days', 0),
                                     -row.get('count', 0), row['text']))
    bursts = sorted((row for row in eligible if row.get('burst_share', 0) >= 0.6),
                    key=lambda row: (-row.get('count', 0), -row.get('senders', 0), row['text']))

    def dedupe_nested(rows):
        kept = []
        ranked = sorted(rows, key=lambda item: (-item.get('count', 0),
                                                 -item.get('senders', 0), item['text']))[:200]
        for row in ranked:
            duplicate = any((row['text'] in prior['text']
                             or SequenceMatcher(None, row['text'], prior['text']).ratio() >= 0.74)
                            and row.get('count', 0) >= prior.get('count', 0) * 0.65
                            for prior in kept)
            if not duplicate:
                kept.append(row)
        return kept

    def lane(rows, label, *, nested=False):
        rows = dedupe_nested(rows) if nested else rows
        if nested:
            rows.sort(key=lambda row: (-row.get('count', 0), -row.get('senders', 0), row['text']))
        return [_sample_row(row, reasons=[label,
            '%s 条消息，%s 人使用' % (row.get('count', 0), row.get('senders', 0)),
            '%s 天、%s 个复用事件' % (row.get('days', 0), row.get('reuse_episodes', 0)),
            '候选类别为启发式，需结合语境判断']) for row in rows[:limit]]

    families = meme_facts.get('families', ())
    family_rows = []
    seen_member_sets = []
    for row in families:
        if len(family_rows) >= limit:
            break
        member_set = frozenset(member.get('text') for member in row.get('members', ()))
        if any(member_set <= prior for prior in seen_member_sets):
            continue
        seen_member_sets.append(member_set)
        family_rows.append({key: row[key] for key in
                            ('template', 'members', 'count', 'senders', 'days', 'bursts', 'evidence')
                            if key in row})
        family_rows[-1]['selectionReasons'] = [
            '%s 个成员，共 %s 条命中消息' % (row.get('evidence', {}).get('variantCount', 0), row.get('count', 0)),
            '形式关系待审核，不代表语义相同或已确认为梗',
        ]
    return {'note': '按不同证据信号分栏抽样，排序仅用于人工复查，不代表准确率或最终排名',
            'limitsPerLane': limit, 'wordDiscoveries': selected_words,
            'reusedExpressions': lane(reused, '跨日多人复用'),
            'burstMoments': lane(bursts, '单次传播集中度较高，作为 recap 瞬间候选', nested=True),
            'expressionFamilies': family_rows}


def evaluate(path, domain='all', settings=None):
    started = perf_counter()
    env = environment()
    # Hash the canonical conversation for files AND bundles. Cache/log sidecars
    # are excluded by the same production reader used to load the export.
    ingest_started = perf_counter()
    with export_source(path) as source:
        fingerprint = file_digest(source)
        export = load_export(str(source))
    identity = build_identity_index(export.messages)
    load_seconds = perf_counter() - ingest_started
    items = [item for item in ITEMS if domain == 'all' or item.startswith(domain + '.')]
    session = AnalysisSession(export, identity, fingerprint, input_settings=settings)
    cache = CacheProbe()
    session.preprocessing.graph.cache = cache
    calls, seconds, diagnostics = Counter(), Counter(), {}
    for name, builder in list(session.preprocessing.graph.builders.items()):
        def measured(parents, values, name=name, builder=builder):
            begin = perf_counter()
            try:
                result = builder(parents, values)
            finally:
                seconds[name] += perf_counter() - begin
                calls[name] += 1
            if name == 'word_freq':
                raw = result.raw
                diagnostics[name] = {'vocabulary': len(raw.word_freq),
                                     'discoveredCount': len(raw.discovered),
                                     'mergedCount': len(raw.merged),
                                     'scannedMessages': raw.scanned_messages,
                                     'regexHits': raw.regex_hits,
                                     'discovered': sorted(raw.discovered),
                                     'merged': sorted(raw.merged)}
            elif name in ('memes', 'short_memes', 'numerics'):
                diagnostics[name] = {'stats': dict(result.stats),
                                     'candidateCount': len(getattr(result, 'candidates', getattr(result, 'items', ()))),
                                     'suppressedCount': len(getattr(result, 'suppressed', ()))}
            return result
        session.preprocessing.graph.builders[name] = measured
    analysis_started = perf_counter()
    result = session.run('local-mining-evaluation', item_ids=items)
    analysis_seconds = perf_counter() - analysis_started
    if session.engine.errors:
        raise RuntimeError({key: type(error).__name__ for key, error in session.engine.errors.items()})
    ids = [message.message_id for message in export.messages if message.message_id]
    summary = {'schemaVersion': 1, 'createdAt': datetime.now(timezone.utc).isoformat(),
               'environment': env, 'domain': domain, 'items': items,
               'fingerprint': fingerprint, 'sourceBytes': export.source_bytes,
               'messages': len(export.messages), 'kept': result['group']['analyzedMessages'],
               'textMessages': sum(bool(message.text) for message in export.messages),
               'uniqueSenders': len(identity.senders), 'range': result['group']['range'],
               'days': result['group']['days'], 'duplicateMessageIds': len(ids) - len(set(ids)),
               'loadSeconds': round(load_seconds, 4), 'analysisSeconds': round(analysis_seconds, 4),
               'totalSeconds': round(perf_counter() - started, 4), 'peakRssBytes': peak_rss_bytes(),
               'sourceCalls': dict(calls), 'sourceSeconds': {key: round(value, 4) for key, value in seconds.items()},
               'sourceCacheHits': cache.hits, 'sourceCacheMisses': cache.misses,
               'candidateCounts': {key: len(value.get('main', {}).get('rows', {})) for key, value in result['measures'].items()},
               'reviewDiagnostics': review_diagnostics(result['measures'])}
    return dict(summary, reviewSelection=review_selection(result['measures']),
                inputSettings=session.preprocessing.input_settings, params=result['params'],
                diagnostics=diagnostics, measures=result['measures'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('export', type=Path)
    parser.add_argument('--domain', choices=('all', 'word', 'meme'), default='all')
    parser.add_argument('--settings', type=Path, help='Local input-settings JSON file')
    parser.add_argument('--before', type=Path, help='Compare candidate drift, not accuracy')
    parser.add_argument('--show-review', action='store_true',
                        help='Print the bounded candidate review selection, including chat text')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    settings = json.loads(args.settings.read_text(encoding='utf8')) if args.settings else None
    result = evaluate(args.export, args.domain, settings)
    if args.before:
        result['comparison'] = compare_measures(json.loads(args.before.read_text(encoding='utf8')), result)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf8')
    # No candidates, names, sender IDs, or local input paths on stdout.
    public_summary = {key: value for key, value in result.items()
                      if key not in ('measures', 'diagnostics', 'comparison', 'inputSettings', 'params')}
    if not args.show_review:
        public_summary.pop('reviewSelection', None)
    print(json.dumps(public_summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
