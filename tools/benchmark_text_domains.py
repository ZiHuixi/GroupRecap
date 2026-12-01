"""Benchmark word/meme isolation against a local real export without publishing it.

python tools/benchmark_text_domains.py data/uploads/<id>.json --output <private.json>
Optional --before accepts an earlier benchmark with a `measures` object.
The output contains local analysis results; keep it outside version control.
"""
from pathlib import Path
import argparse
from collections import Counter
import hashlib
import json
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.native_dataset import load_capture
from app.ingest.identity import build_identity_index
from app.measure.analysis import AnalysisSession


ITEMS = ['word.cloud', 'word.pairs', 'word.abbrev', 'word.kaomoji',
         'meme.hot', 'meme.stats', 'meme.shortStats', 'meme.numeric']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture', type=Path, help='Completed NapCat task state.json')
    parser.add_argument('--before', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    started = perf_counter()
    digest = hashlib.sha256()
    with args.capture.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    fingerprint = 'sha256:' + digest.hexdigest()
    export = load_capture(str(args.capture))
    identity = build_identity_index(export.messages)
    load_seconds = perf_counter() - started

    def run(settings=None, previous=None, items=ITEMS):
        started = perf_counter()
        session = AnalysisSession(export, identity, fingerprint, input_settings=settings)
        calls = Counter()
        for name, builder in list(session.preprocessing.graph.builders.items()):
            def counted(parents, values, name=name, builder=builder):
                calls[name] += 1
                return builder(parents, values)
            session.preprocessing.graph.builders[name] = counted
        result = session.run('offline-domain-benchmark', item_ids=items, previous=previous)
        assert not session.engine.errors, {key: type(error).__name__ for key, error in session.engine.errors.items()}
        return result, round(perf_counter() - started, 4), dict(calls)

    first, cold_seconds, first_calls = run()
    warm, warm_seconds, _ = run()
    assert first['measures'] == warm['measures']
    # Choose an actually observed word, rather than inventing a test phrase.
    word = next(iter(first['measures']['word.cloud']['main']['rows']))
    word_change = {'excludedWords': [word]}
    edited, word_seconds, word_calls = run(word_change, first)
    cold_edited, _, _ = run(word_change)
    assert edited['measures'] == cold_edited['measures']
    assert all(edited['measures'][key] == first['measures'][key] for key in ITEMS if key.startswith('meme.'))
    assert not any(word_calls.get(key) for key in ('memes', 'short_memes', 'numerics'))
    meme = next(iter(first['measures']['meme.hot']['main']['rows']))
    meme_change = {'excludedMemes': [meme]}
    edited_meme, meme_seconds, meme_calls = run(meme_change, first)
    cold_meme, _, _ = run(meme_change)
    assert edited_meme['measures'] == cold_meme['measures']
    assert all(edited_meme['measures'][key] == first['measures'][key] for key in ITEMS if key.startswith('word.'))
    assert not any(meme_calls.get(key) for key in ('known_words', 'word_freq', 'word_pairs'))
    _, meme_only_seconds, meme_only_calls = run(items=[key for key in ITEMS if key.startswith('meme.')])
    assert not any(meme_only_calls.get(key) for key in ('known_words', 'word_freq', 'word_pairs'))
    summary = dict(messages=len(export.messages), kept=first['group']['analyzedMessages'],
                   fingerprint=fingerprint, loadSeconds=round(load_seconds, 4),
                   analysisSeconds=cold_seconds, warmAnalysisSeconds=warm_seconds,
                   wordCorrectionSeconds=word_seconds, memeCorrectionSeconds=meme_seconds,
                   memeOnlySeconds=meme_only_seconds, baselineCalls=first_calls,
                   wordCorrectionCalls=word_calls, memeCorrectionCalls=meme_calls)
    if args.before:
        old = json.loads(args.before.read_text(encoding='utf8'))
        summary['previousAnalysisSeconds'] = old['analysisSeconds']
        summary['unchangedMeasures'] = [key for key in ITEMS if old['measures'].get(key) == first['measures'].get(key)]
        summary['changedMeasures'] = [key for key in ITEMS if old['measures'].get(key) != first['measures'].get(key)]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(dict(summary, measures=first['measures']), ensure_ascii=False), encoding='utf8')
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
