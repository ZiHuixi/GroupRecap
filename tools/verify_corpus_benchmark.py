"""Compare two isolated corpus API runs without printing chat content."""
from argparse import ArgumentParser
from contextlib import closing
from itertools import zip_longest
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.corpus.evidence import match_rows
from app.measure.artifacts import ArtifactStore, ArtifactUnpickler, close_readers
from app.measure.toolkit.memes import MemeResult
from app.measure.toolkit.shortmeme import ShortMemeResult
import zstandard


def compare(label, left, right):
    missing = object()
    count = 0
    for count, (a, b) in enumerate(zip_longest(left, right, fillvalue=missing), 1):
        if a != b:
            raise ValueError(f'{label}: mismatch at row {count}')
    return count


class Run:
    def __init__(self, data, result):
        metadata = json.loads(result.read_text(encoding='utf-8'))
        self.analysis_id = metadata['analysisId']
        self.snapshot = data / 'analyses' / (self.analysis_id + '.json')
        self.corpus = data / 'napcat' / 'corpora' / metadata['dataset']['corpusId']

    def report(self):
        snapshot = json.loads(self.snapshot.read_text(encoding='utf-8'))
        del snapshot['analysisId'], snapshot['createdAt'], snapshot['provenance']['uploadId']
        # A source-version bump changes cache signatures even when all outputs agree.
        for result in snapshot['results'].values():
            result.pop('signature', None)
        return snapshot

    def evidence(self):
        uri = (self.corpus / 'evidence.sqlite3').resolve().as_uri()
        return closing(sqlite3.connect(uri + '?mode=ro', uri=True))

    def expressions(self):
        root = self.corpus / 'derived'
        store = ArtifactStore(root)
        result = {}
        for path in root.glob('*.source.zst'):
            with path.open('rb') as file, zstandard.ZstdDecompressor().stream_reader(file) as stream:
                unpickler = ArtifactUnpickler(stream, root)
                signature = unpickler.load()['signature']
            value, _ = store.load(signature)
            if isinstance(value, (MemeResult, ShortMemeResult)):
                name = type(value).__name__
                if name in result:
                    raise ValueError(f'Multiple {name} artifacts; use an isolated cold run')
                result[name] = value
        if result.keys() != {'MemeResult', 'ShortMemeResult'}:
            raise ValueError('Both expression artifacts must be present')
        return result


def compare_evidence(left, right):
    counts = {}
    with left.evidence() as a, right.evidence() as b:
        queries = '''SELECT q.signature, q.summary, q.query_id FROM review_queries q
            JOIN review_query_pins p ON p.signature=q.signature
            WHERE p.analysis_id=? ORDER BY q.signature'''
        qa = list(a.execute(queries, (left.analysis_id,)))
        qb = list(b.execute(queries, (right.analysis_id,)))
        counts['queries'] = compare('review summaries',
            (row[:2] for row in qa), (row[:2] for row in qb))
        if not qa or any(summary is None for _, summary, _ in qa):
            raise ValueError('Incomplete review query index')
        counts['matches'] = sum(compare('matches', match_rows(a, x[2]), match_rows(b, y[2]))
                                for x, y in zip(qa, qb))
        sql = 'SELECT ordinal,position,body_id FROM review_examples WHERE query_id=? ORDER BY ordinal'
        counts['examples'] = sum(compare('examples', a.execute(sql, (x[2],)), b.execute(sql, (y[2],)))
                                 for x, y in zip(qa, qb))
    return counts


def compare_expressions(left, right):
    counts = {}
    for name, a in left.expressions().items():
        b = right[name]
        documents = compare(name + ' documents', a._source_documents.items(), b._source_documents.items())
        compare(name + ' candidate order', a._candidate_evidence, b._candidate_evidence)
        positions = sum(compare(name + ' positions', a._candidate_evidence[key].items(),
                                b._candidate_evidence[key].items()) for key in a._candidate_evidence)
        counts[name] = dict(documents=documents, positions=positions)
    return counts


def main():
    parser = ArgumentParser(description=__doc__)
    for side in ('baseline', 'candidate'):
        parser.add_argument(f'--{side}-data', type=Path, required=True)
        parser.add_argument(f'--{side}-result', type=Path, required=True)
    args = parser.parse_args()
    baseline = Run(args.baseline_data, args.baseline_result)
    candidate = Run(args.candidate_data, args.candidate_result)
    try:
        a, b = baseline.report(), candidate.report()
        compare('report fields', ((key, a[key]) for key in sorted(a)), ((key, b[key]) for key in sorted(b)))
        print(json.dumps(dict(reportItems=len(a['results']))), flush=True)
        del a, b
        print(json.dumps(compare_evidence(baseline, candidate)), flush=True)
        print(json.dumps(compare_expressions(baseline, candidate.expressions())), flush=True)
    finally:
        close_readers()


if __name__ == '__main__':
    main()
