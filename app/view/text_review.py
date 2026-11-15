"""Per-report lexical review, separate from immutable measurements."""
from ..declare.analysis import fingerprint

SOURCES = {'word.cloud', 'word.abbrev', 'word.kaomoji', 'meme.hot', 'meme.numeric', 'word.pairs'}


def review_token(snapshot):
    return fingerprint({'analysis': snapshot['analysisId'], 'results': snapshot['results'], 'measures': snapshot['measures'], 'group':snapshot['group'],
                        'settings': snapshot['provenance']['inputSettings']})


def candidates(snapshot):
    """Unify identical spellings without adding overlapping algorithm counts.

    `count` is the maximum observed frequency; `counts` retains each source's
    own denominator (tokens versus messages). Statistic/check row keys and
    opaque pair ids must never become vocabulary candidates.
    """
    found = {}

    def add(word, count, source):
        if not isinstance(word, str) or not word.strip() or word == '.' or len(word) > 120:
            return
        if type(count) not in (int, float) or count <= 0:
            return
        row = found.setdefault(word, {'word': word, 'count': 0, 'sources': [], 'counts': {}})
        row['count'] = max(row['count'], count)
        row['counts'][source] = max(row['counts'].get(source, 0), count)
        if source not in row['sources']:
            row['sources'].append(source)

    for item_id, outputs in snapshot.get('measures', {}).items():
        for output_id, measure in outputs.items():
            source = item_id + '::' + output_id
            if item_id in SOURCES and measure.get('subject') == 'group':
                for key, cell in measure.get('rows', {}).items():
                    extra = cell.get('x', {})
                    word = extra.get('ab') if item_id == 'word.pairs' else extra.get('word') or extra.get('text') or key
                    add(word, cell.get('v', 0), source)
            if item_id == 'meme.stats':
                for pool in ('allCandidates', 'suppressedCandidates'):
                    for candidate in measure.get('facts', {}).get(pool, []):
                        add(candidate.get('text'), candidate.get('count', 0), source + '::' + pool)
    return sorted(found.values(), key=lambda row: (-row['count'], row['word']))
