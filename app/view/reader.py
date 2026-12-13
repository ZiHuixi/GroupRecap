"""Batch personal reader projection; rank each output once for the whole roster."""
from copy import deepcopy

from ..declare.registry import ITEMS, DOMAIN_NAMES
from ..declare.rules import default_rule
from .personal import _rank_values
from .present.common import row_payload
from .names import extra_names
from .present.person import behavior_maps


def _related_people(analysis, outputs, members):
    """Bounded reading lists from published relation facts, without message scans."""
    def measure(item_id):
        state = analysis.get('results', {}).get(item_id, {})
        if state.get('status') != 'ok' or state.get('outputStates', {}).get('main', {}).get('status', 'ok') != 'ok':
            return {}
        return analysis.get('measures', {}).get(item_id, {}).get('main', {})

    for item_id in ('rel.closest', 'rel.interact'):
        neighbors = {pid: [] for pid in members}
        for cell in measure(item_id).get('rows', {}).values():
            a, b = cell.get('x', {}).get('a'), cell.get('x', {}).get('b')
            if a not in members or b not in members or a == b or cell.get('state') or not cell.get('v', 0) > 0:
                continue
            extra = cell['x']
            for owner, other, side in ((a, b, 'forward'), (b, a, 'backward')):
                entry = {'pid': other, 'name': members[other]['name'],
                         'value': cell['v'], 'display': f"{cell['v']:,} 次"}
                if item_id == 'rel.closest' and side in extra:
                    sent = extra[side]
                    received = cell['v'] - sent
                    entry.update(sent=sent, received=received,
                                 display=f"{cell['v']:,} 次（发出 {sent:,} · 收到 {received:,}）")
                neighbors[owner].append(entry)
        for pid, row in outputs[item_id + '::personal']['rows'].items():
            if not row.get('state'):
                row['partners'] = sorted(neighbors[pid], key=lambda r: (-r['value'], r['pid']))[:12]

    for item_id, sent, received in (('social.reply', 'social.replySent', 'social.replyRecv'),
                                    ('social.at', 'social.atSent', 'social.atRecv')):
        neighbors = {side: {pid: [] for pid in members} for side in ('sent', 'received')}
        for edge in measure(item_id).get('edges', []):
            a, b = edge.get('source'), edge.get('target')
            if a not in members or b not in members or a == b or edge.get('state') or not edge.get('v', 0) > 0:
                continue
            for side, owner, other in (('sent', a, b), ('received', b, a)):
                neighbors[side][owner].append({'pid': other, 'name': members[other]['name'],
                                               'value': edge['v'], 'display': f"{edge['v']:,} 次"})
        for side, source in (('sent', sent), ('received', received)):
            for pid, row in outputs[source + '::main']['rows'].items():
                if not row.get('state'):
                    row['partners'] = sorted(neighbors[side][pid], key=lambda r: (-r['value'], r['pid']))[:12]


def _behavior_context(analysis, outputs, members):
    spec = outputs['play.mbti::main']
    if spec['status'] != 'ok':
        return
    measure = analysis.get('measures', {}).get('play.mbti', {}).get('main', {})
    cohort = [{'key': pid, **cell.get('x', {})} for pid, cell in measure.get('rows', {}).items()
              if pid in members and not cell.get('state') and cell.get('x', {}).get('axes')]
    cutoffs = measure.get('facts', {}).get('cutoffs')
    if not cutoffs:
        return
    spec['context'] = {
        'behaviorMaps': behavior_maps(cohort, cutoffs),
        'people': [{'key': row['key'], 'name': members[row['key']]['name'], 'type': row.get('type', '')}
                   for row in cohort],
    }
    if 'longMessageChars' in measure['facts']:
        spec['context']['longMessageChars'] = measure['facts']['longMessageChars']


def _repeat_examples(analysis, outputs, members):
    if "excerpts" in analysis.get('privacy', {}).get('hide', []):
        return
    spec = outputs['meme.repeat::personal']
    result = analysis.get('results', {}).get('meme.repeat', {})
    if spec['status'] != 'ok' or result.get('outputStates', {}).get('main', {}).get('status', 'ok') != 'ok':
        return
    events = analysis.get('measures', {}).get('meme.repeat', {}).get('main', {}).get('rows', {})
    fields = ('examples', 'startedExamples', 'followedExamples')
    examples = {field: {pid: [] for pid in spec['rows']} for field in fields}
    seen = {field: {pid: set() for pid in spec['rows']} for field in fields}
    for _, cell in sorted(events.items(), key=lambda entry: (-entry[1].get('v', 0), entry[0])):
        if cell.get('state') or cell.get('v', 0) <= 0:
            continue
        extra = cell.get('x', {})
        text = extra.get('label', '')
        if not text:
            continue
        participants = [pid for pid in extra.get('members', []) if pid in members]
        initiator = extra.get('initiator', '') if extra.get('initiator') in members else ''
        for pid in participants:
            if pid not in spec['rows']:
                continue
            item = {'text': text, 'count': cell['v'], 'members': participants,
                    'initiator': initiator}
            for field in ('ts', 'durationSeconds'):
                if field in extra:
                    item[field] = extra[field]
            kinds = ['examples']
            if initiator:
                kinds.append('startedExamples' if initiator == pid else 'followedExamples')
            for field in kinds:
                if len(examples[field][pid]) < 8 and text not in seen[field][pid]:
                    seen[field][pid].add(text)
                    examples[field][pid].append(deepcopy(item))
    for pid, row in spec['rows'].items():
        if not row.get('state'):
            for field in fields:
                row[field] = examples[field][pid]


def reader(analysis, *, member=None, personal_image_limit=10):
    members = {row['pid']: row for row in analysis.get('roster', [])}
    owners = list(members)
    outputs = {}
    for item in ITEMS:
        state = analysis.get('results', {}).get(item.id, {})
        for output_id, declaration in item.outputs.items():
            if declaration.subject != 'person':
                continue
            source = item.id + '::' + output_id
            status = state.get('outputStates', {}).get(output_id, {}).get('status') or state.get('status', 'not_computed')
            spec = {'name': item.name, 'description': item.desc, 'domain': DOMAIN_NAMES[item.domain],
                    'itemId': item.id, 'outputId': output_id, 'prim': declaration.prim, 'status': status, 'rows': {}}
            outputs[source] = spec
            if status != 'ok':
                continue
            rows = analysis.get('measures', {}).get(item.id, {}).get(output_id, {}).get('rows', {})
            ranks = _rank_values([None if rows.get(owner, {}).get('state') else rows.get(owner, {}).get('v')
                                  for owner in owners], default_rule(declaration)['rank'])
            for index, owner in enumerate(owners):
                if member is not None and owner != member:
                    continue
                cell = rows.get(owner, {'state': 'no_result'})
                if source == 'pack.top::personal' and 'top' in cell.get('x', {}):
                    cell = {**cell, 'x': {**cell['x'], 'top': cell['x']['top'][:personal_image_limit]}}
                if cell.get('x'):
                    # row_payload detaches the entire result, including these borrowed extras.
                    cell = {**cell, 'x': extra_names(cell['x'], declaration, members)}
                row = row_payload({'key': owner, 'name': members[owner]['name'], **cell}, declaration)
                if ranks is not None and ranks['ranks'][index] is not None:
                    row.update(rank=ranks['ranks'][index], of=ranks['of'])
                spec['rows'][owner] = row
    _related_people(analysis, outputs, members)
    _behavior_context(analysis, outputs, members)
    _repeat_examples(analysis, outputs, members)
    return {'outputs': outputs}
