"""Batch personal reader projection; rank each output once for the whole roster."""
from copy import deepcopy

from ..declare.registry import ITEMS, DOMAIN_NAMES
from ..declare.rules import default_rule
from .personal import _rank_values
from .present.common import row_payload
from .names import extra_names


def reader(analysis, *, member=None):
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
                cell = deepcopy(rows.get(owner, {'state': 'no_result'}))
                if cell.get('x'):
                    cell['x'] = extra_names(cell['x'], declaration, members)
                row = row_payload({'key': owner, 'name': members[owner]['name'], **cell}, declaration)
                if ranks is not None and ranks['ranks'][index] is not None:
                    row.update(rank=ranks['ranks'][index], of=ranks['of'])
                spec['rows'][owner] = row
    return {'outputs': outputs}
