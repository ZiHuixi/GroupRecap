"""Planning ranges and job accounting, without provider calls or prompt storage."""
from copy import deepcopy

from . import ai_cost as cost
from .ai import DEFAULT_MODEL


def add_ranges(*ranges):
    if any(r.get('low') is None or r.get('high') is None for r in ranges):
        return {'low': None, 'high': None}
    return {key: sum(r[key] for r in ranges) for key in ('low', 'high')}


def image_range(count, cfg, history):
    samples = [r['usage'] for r in history if r.get('scope') == 'image' and (r.get('usage') or {}).get('reported')][:40]
    if not count:
        return {'low': 0, 'high': 0, 'requests': 0, 'samples': len(samples)}
    if not samples:
        return {'low': None, 'high': None, 'requests': count, 'samples': 0}
    bills = []
    for p in (.1, .5, .9):
        usage = {k: int(cost.quantile([s[k] for s in samples], p)) for k in ('input', 'output')}
        usage.update(cacheRead=0, cacheWrite=0)
        bills.append(cost.charge(usage, cfg)['total'])
    if any(b is None for b in bills):
        return {'low': None, 'high': None, 'requests': count, 'samples': len(samples)}
    high = max(bills)
    if len(samples)<5:
        high += max(bills)-min(bills) or high
    return {'low': count*min(bills), 'high': count*high, 'requests': count, 'samples': len(samples)}


def with_images(prediction, count, cfg, history):
    images = image_range(count, cfg, history)
    return {**prediction, 'textRange': prediction['range'], 'imageRange': images,
            'range': add_ranges(prediction['range'], images)}


def initial(db, batches, config, image_count):
    model = config.get('model') or DEFAULT_MODEL
    cfg = cost.resolved_options(db, config.get('cost_options'))
    history = cost.provider_history(db, model, config.get('base_url', ''))
    prediction = cost.estimate_batches(batches, cfg, model, history)
    bases = [{k: r[k] for k in ('slots', 'rawInputTokens', 'outputMaxChars', 'outputTargetChars',
                               'outputOverhead', 'method', 'encoding', 'profile')} for r in prediction['batches']]
    snapshot = with_images(prediction, image_count, cfg, history)
    snapshot.pop('batches')
    snapshot.update(createdAt=cost.now(), pricing=deepcopy(cfg), version=2)
    return snapshot, bases


def update(db, job, units):
    """Re-estimate cheap cached bases at checkpoints, never in polling handlers."""
    if not job.get('initialBudget'):
        return  # Older jobs have no original snapshot; don't invent one.
    cfg = cost.resolved_options(db, job['config'].get('cost_options'))
    model = job['config'].get('model') or DEFAULT_MODEL
    history = cost.provider_history(db, model, job['config'].get('base_url', ''))
    records = db.list_ai_job_requests(job['id'])
    totals, attempts, received = {}, {}, set()
    for row in records:
        currency = row['pricing']['currency']
        total = totals.setdefault(currency, {'reference': 0, 'reportedRequests': 0, 'pricedRequests': 0, 'unknownUsage': 0,
                                            'incompleteCache': 0, 'image': 0, 'copy': 0, 'retry': 0})
        unit = row.get('unitId')
        attempts[unit] = attempts.get(unit, 0)+1
        retry = attempts[unit]>1
        usage, bill = row.get('usage') or {}, row.get('cost') or {}
        if usage.get('reported'):
            received.add(unit)
            total['reportedRequests'] += 1
            total['incompleteCache'] += not bill.get('complete', False)
            reference = bill.get('baseline')
            if reference is None:
                total['unknownUsage'] += 1  # Prices are missing, even if tokens exist.
                continue
            total['pricedRequests'] += 1
            total['reference'] += reference
            total['image' if row.get('scope') == 'image' else 'copy'] += reference
            if retry:
                total['retry'] += reference
        elif row.get('status') not in ('pending',):
            received.discard(unit)
            total['unknownUsage'] += 1
        else:
            received.discard(unit)
    # Pending records left by a process interruption have unknown paid status.
    uncertain = {u['id'] for u in units if u['status'] == 'uncertain'}
    for row in records:
        if row.get('status') == 'pending' and row.get('unitId') in uncertain:
            totals[row['pricing']['currency']]['unknownUsage'] += 1
    remaining = [u for u in units if u['status'] not in ('success', 'skipped')
                 and not (u['status'] == 'running' and u['id'] in received)]
    bases = [u['budgetBasis'] for u in remaining if u['kind'] == 'copy']
    prediction = cost.estimate_bases(bases, cfg, model, history)
    forecast = with_images(prediction, sum(u['kind'] == 'image' for u in remaining), cfg, history)
    forecast.pop('batches')
    spent = totals.get(cfg['currency'], {'reference': 0, 'reportedRequests': 0, 'pricedRequests': 0, 'unknownUsage': 0,
                                        'incompleteCache': 0, 'image': 0, 'copy': 0, 'retry': 0})
    other = {k: v for k, v in totals.items() if k != cfg['currency']}
    reference = {'low': spent['reference'], 'high': spent['reference']}
    projected = add_ranges(reference, forecast['range'])
    text_projected = add_ranges(reference, forecast['textRange'])
    job['budget'] = {'currency': cfg['currency'], 'spent': spent, 'otherCurrencies': other,
                     'remaining': forecast, 'projected': projected, 'projectedText': text_projected,
                     'attempts': len(records), 'retries': sum(max(0,n-1) for n in attempts.values()),
                     'updatedAt': cost.now(), 'comparison': None}
    original = job['initialBudget']
    if job['status'] == 'completed' and not other and not spent['unknownUsage'] and original['currency'] == cfg['currency']:
        interval = original['range'] if original['range']['low'] is not None else original.get('textRange', original['range'])
        text_only = original['range']['low'] is None
        reference_cost = spent['copy'] if text_only else spent['reference']
        if interval['low'] is not None and interval['high'] is not None:
            job['budget']['comparison'] = {'referenceWithinRange': interval['low'] <= reference_cost <= interval['high'],
                                           'referenceOnly': bool(spent['incompleteCache']), 'scope': 'text' if text_only else 'all'}
