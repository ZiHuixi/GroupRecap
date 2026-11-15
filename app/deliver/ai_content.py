"""Bounded semantic evidence from published outputs, never the message archive.

Evidence is untrusted quoted data, not an instruction. Media keys stay local;
only verified cached descriptions reach the copy-writing request.
"""
import re


def image_usage(payload, ref):
    """Keep picture/count alignment locally, including gaps for unavailable art."""
    if not isinstance(payload, dict) or not ref.startswith(('pack.top::', 'media.hotImage::')):
        return {}
    rows = payload.get('top') or payload.get('rows') or [payload]
    if not isinstance(rows, list):
        return {}
    result = {}
    for index, row in enumerate(rows[:6], 1):
        if not isinstance(row, dict):
            continue
        key = row.get('md5') or row.get('key')
        count = row.get('count', row.get('value'))
        if isinstance(key, str) and re.fullmatch(r'[a-fA-F0-9]{32}', key):
            result[key.lower()] = {'position': index, 'count': count if type(count) in (int, float) else None}
    return result


def cleaner(roster):
    identities = sorted({str(r.get(k, '')) for r in roster for k in ('pid', 'name') if len(str(r.get(k, ''))) >= 2}, key=len, reverse=True)
    def clean(value, limit=120):
        if not isinstance(value, str):
            return ''
        text = re.sub(r'https?://\S+|[\w.+-]+@[\w.-]+\.[A-Za-z]+', '[链接]', value)
        for identity in identities:
            text = text.replace(identity, '[成员]')
        text = re.sub(r'\d{5,}', '[号码]', text)
        text = re.sub(r'@[\S]+', '[提及]', text)
        text = ' '.join(re.sub(r'[\x00-\x1f\x7f]', ' ', text).split())
        return text[:limit]
    return clean


def evidence(payload, ref, clean):
    """Explicit fields only; no generic traversal of arbitrary user strings."""
    result, images = {}, []
    if not isinstance(payload, dict):
        return result, images
    if ref.startswith('word.habit::'):
        rows = payload.get('wordDetails', [])
        result['words'] = [{'word': clean(r.get('word'), 24), 'count': r.get('count')}
                           for r in rows[:8] if isinstance(r, dict) and clean(r.get('word'), 24)]
    if ref.startswith('word.cloud::'):
        result['words'] = [{'word': clean(r.get('word'), 24), 'count': r.get('value'),
                            'sample': clean(r.get('sample'), 80)}
                           for r in payload.get('words', [])[:8] if isinstance(r, dict) and clean(r.get('word'), 24)]
    if ref.startswith(('meme.hot::', 'meme.numeric::')):
        rows = payload.get('top', []) or [{'text': payload.get('text'), 'count': payload.get('value')}]
        result['memes'] = [{'text': clean(r.get('text')), 'count': r.get('count')}
                           for r in rows[:4] if isinstance(r, dict) and clean(r.get('text'))]
    if ref.startswith(('meme.repeat::', 'rec.topText::', 'word.repeatInMsg::')):
        for field in ('startedExamples', 'followedExamples'):
            rows = payload.get(field, [])
            if rows:
                result[field] = [{'text': clean(r.get('text')), 'count': r.get('count')}
                                 for r in rows[:3] if isinstance(r, dict) and clean(r.get('text'))]
        if not result and clean(payload.get('text')):
            result['excerpt'] = clean(payload['text'])
        if not result and ref == 'meme.repeat::main' and clean(payload.get('label')):
            result['excerpt'] = clean(payload['label'])
    if ref.startswith(('pack.top::', 'media.hotImage::')):
        rows = payload.get('top', []) or [payload]
        for row in rows[:3]:
            key = row.get('md5') or row.get('key') if isinstance(row, dict) else None
            if isinstance(key, str) and re.fullmatch(r'[a-fA-F0-9]{32}', key):
                images.append(key.lower())
    # Group outputs can wrap their published rows in a ranked list. Do not walk
    # person-indexed dictionaries: that would leak other members into this slot.
    rows = payload.get('rows', [])
    if isinstance(rows, list):
        samples = []
        limit = 4 if ref.startswith('meme.hot::') else 3 if ref.startswith('meme.repeat::') else 6
        for row in rows[:limit]:
            item, keys = evidence(row, ref, clean)
            if item:
                samples.append(item)
            images.extend(keys)
        if samples:
            result['samples'] = samples
    return {k: v for k, v in result.items() if v}, list(dict.fromkeys(images))[:6]
