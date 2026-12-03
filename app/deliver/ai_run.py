"""Recorded provider execution shared by foreground and queued generation."""
import time
import uuid

from . import ai, ai_cost as cost
from ..infra.log import get

_LOG = get('ai')


def execute(db, tasks, config, key, progress=None):
    transport = ai.copy_transport(config)
    model = config.get('model') or ai.DEFAULT_MODEL
    cfg = cost.resolved_options(db, config.get('cost_options'))
    prediction = cost.estimate_batches([tasks], cfg, model, cost.matching_history(db, model, config.get('base_url', '')))
    batch = prediction['batches'][0]
    record = {'id': uuid.uuid4().hex, 'analysisId': config.get('report_id', ''), 'model': model,
              'serviceId': cost.service_id(config.get('base_url', '')), 'scope': config.get('scope', 'batch'),
              'slots': len(tasks), 'createdAt': cost.now(), 'status': 'pending', 'pricing': cfg, 'estimate': batch,
              'rawInputTokens': batch['rawInputTokens'], 'outputMaxChars': batch['outputMaxChars']}
    record['calibration'] = {k: batch[k] for k in ('profile', 'slots', 'outputOverhead', 'outputTargetChars')}
    record['template'] = config.get('template', '')
    if config.get('run_id'):
        record['runId'] = config['run_id']
    record['results'] = [
        {'id': task['id'], 'label': task.get('label', ''), 'member': task.get('member', ''), 'status': 'pending'}
        for task in tasks
    ]
    if config.get('job_id'):
        record.update(jobId=config['job_id'], unitId=config['unit_id'])
    db.save_ai_request(record)
    if not config.get('job_id'):
        _LOG.info('AI 文案 %s · 请求 %d 处', record['id'][-8:], len(tasks))
    start = time.monotonic()
    def capture(response):
        record.update(usage=cost.normalize_usage(response), status='received')
        record['cost'] = cost.charge(record['usage'], cfg)
        db.save_ai_request(record)
    try:
        transport_options = {'stream': True, 'progress': progress} if transport['stream'] else {}
        result = ai.compose_module_copies(tasks, api_key=key, model=model, base_url=config.get('base_url', ''),
                                          timeout=transport['read_timeout'], usage_callback=capture, **transport_options)
        notices = getattr(result, 'notices', [])
        issues = {notice['id']: notice for notice in notices}
        for row in record['results']:
            notice = issues.get(row['id'], {})
            row.update(text=result[row['id']], status=notice.get('kind', 'success'))
            if notice:
                row['message'] = notice['message']
        fallback_count = sum(n['kind'] == 'fallback' for n in notices)
        record['status'] = 'partial_output' if fallback_count else 'success'
        if fallback_count:
            record['error'] = f'{fallback_count} 处文案未通过校验，沿用已有或主题默认文案；其余结果已保留。'
        return {'copies': [{**{k: t[k] for k in ('id', 'nodeId', 'slotId', 'member', 'fingerprint')}, 'text': result[t['id']]}
                           for t in tasks], 'notices': notices, 'request': record}
    except ValueError as error:
        record['status'] = 'invalid_output' if 'usage' in record else 'failed'
        record['error'] = getattr(error, 'summary', str(error))
        for row in record['results']:
            row['status'] = record['status']
        raise
    finally:
        record.update(finishedAt=cost.now(), durationSeconds=round(time.monotonic()-start, 3))
        db.save_ai_request(record)
        if not config.get('job_id'):
            _LOG.info('AI 文案 %s · %s · %.1f 秒', record['id'][-8:],
                      {'success': '完成', 'partial_output': '部分保底', 'invalid_output': '回复校验失败',
                       'failed': '请求失败'}.get(record['status'], '中断'), record['durationSeconds'])
