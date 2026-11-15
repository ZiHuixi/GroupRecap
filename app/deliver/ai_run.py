"""Recorded provider execution shared by foreground and queued generation."""
import time
import uuid

from . import ai, ai_cost as cost


def execute(db, tasks, config, key):
    model = config.get('model') or ai.DEFAULT_MODEL
    cfg = cost.resolved_options(db, config.get('cost_options'))
    prediction = cost.estimate_batches([tasks], cfg, model, cost.matching_history(db, model, config.get('base_url', '')))
    batch = prediction['batches'][0]
    record = {'id': uuid.uuid4().hex, 'analysisId': config.get('report_id', ''), 'model': model,
              'serviceId': cost.service_id(config.get('base_url', '')), 'scope': config.get('scope', 'batch'),
              'slots': len(tasks), 'createdAt': cost.now(), 'status': 'pending', 'pricing': cfg, 'estimate': batch,
              'rawInputTokens': batch['rawInputTokens'], 'outputMaxChars': batch['outputMaxChars']}
    record['calibration'] = {k: batch[k] for k in ('profile', 'slots', 'outputOverhead', 'outputTargetChars')}
    if config.get('job_id'):
        record.update(jobId=config['job_id'], unitId=config['unit_id'])
    db.save_ai_request(record)
    start = time.monotonic()
    def capture(response):
        record.update(usage=cost.normalize_usage(response), status='received')
        record['cost'] = cost.charge(record['usage'], cfg)
        db.save_ai_request(record)
    try:
        result = ai.compose_module_copies(tasks, api_key=key, model=model, base_url=config.get('base_url', ''), usage_callback=capture)
        notices = getattr(result, 'notices', [])
        fallback_count = sum(n['kind'] == 'fallback' for n in notices)
        record['status'] = 'partial_output' if fallback_count else 'success'
        if fallback_count:
            record['error'] = f'{fallback_count} 处文案未通过校验，沿用已有或主题默认文案；其余结果已保留。'
        return {'copies': [{**{k: t[k] for k in ('id', 'nodeId', 'slotId', 'member', 'fingerprint')}, 'text': result[t['id']]}
                           for t in tasks], 'notices': notices, 'request': record}
    except ValueError as error:
        record['status'] = 'invalid_output' if 'usage' in record else 'failed'
        record['error'] = getattr(error, 'summary', str(error))
        raise
    finally:
        record.update(finishedAt=cost.now(), durationSeconds=round(time.monotonic()-start, 3))
        db.save_ai_request(record)
