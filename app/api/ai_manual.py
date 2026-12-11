"""Copy/export prompt packages, and import external results into editor drafts."""
from collections import Counter
import json
import uuid
import re

from fastapi import APIRouter, HTTPException, Request, Query
from fastapi.responses import Response

from .ai_batch import contexts, selection
from .ai_jobs import prepared
from .analysis import _load, _scene
from .diagnostics import DiagnosticHTTPError
from ..deliver import ai_manual
from ..deliver.ai import copy_tasks
from ..deliver.ai_cost import now
from ..deliver.ai_output import validated_copies
from ..deliver.ai_packing import prepare
from ..infra.diagnostics import error_evidence, merge_evidence
from ..view.reader import reader
from ..infra.log import get

router = APIRouter(prefix='/api/ai/manual')
_LOG = get('ai')


def load(request, package_id):
    if not isinstance(package_id, str) or not re.fullmatch(r'[a-f0-9]{32}', package_id):
        raise ValueError('提示词包 ID 无效，请从结果或 manifest.json 复制 packageId')
    package = request.app.state.db.get_ai_manual(package_id)
    if not package:
        raise ValueError('提示词包不存在或不在本机，请回到导出它的工作台，或重新导出')
    return package


@router.post('/packages')
def create(request: Request, body: dict):
    try:
        snapshot, manifest, _ = contexts(request, body)
        body['report_id'], body['template'] = snapshot['analysisId'], manifest['id']
        # API settings are optional here. A stale/invalid endpoint must not block
        # users who explicitly choose the manual workflow.
        from ..deliver.ai import validate_config
        try:
            validate_config(body.get('base_url', ''), body.get('model', ''))
        except ValueError:
            body['base_url'], body['model'] = '', ''
        if 'members' in body:
            _, batches, _, resources, _ = prepared(request, body)
        else:
            from .system import _copy_context
            tasks = _copy_context(request, body)
            ids = body.get('tasks')
            if not isinstance(ids, list) or any(not isinstance(i, str) for i in ids) or len(ids) != len(set(ids)) or set(ids)-{t['id'] for t in tasks}:
                raise ValueError('请先选择需要导出提示词的槽位')
            tasks = [t for t in tasks if t['id'] in ids]
            batches, _ = prepare([(body.get('member') or '', tasks)], {**body, 'only_missing': False})
            resources = []
            if body.get('content_mode') and body.get('analyze_images'):
                from ..deliver import ai_images
                snapshot, _, _ = contexts(request, body)
                resources, _ = ai_images.plan(request.app.state.paths, snapshot, batches, body, request.app.state.db)
        if not batches:
            raise ValueError('当前选择没有待生成槽位；可关闭“只补齐”，或先清空本次草稿')
        # Local resource identities are never written to the external manifest.
        files = {}
        for resource in resources:
            files.setdefault(resource['resourceId'], f'images/{len(files)+1:03}.webp')
            resource['attachment'] = files[resource['resourceId']]
        package = {'id': uuid.uuid4().hex, 'report_id': body['report_id'], 'template': body['template'],
                   'createdAt': now(), 'batches': batches, 'resources': resources,
                   'mode': 'batch' if 'members' in body else 'single', 'scope': body.get('scope', 'group'),
                   'member': (body.get('member') or '') if body.get('scope') == 'person' else ''}
        with request.app.state.analysis_input_lock:
            _load(request, package['report_id'])
            request.app.state.db.save_ai_manual(package)
        _LOG.info('外部 AI %s · 已创建提示词包 · %d 批', package['id'][-8:], len(batches))
        return ai_manual.package_view(package)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


@router.get('/packages/latest')
def latest(request: Request, report_id: str, template: str, mode: str = 'batch', scope: str = 'group', member: str = ''):
    package = request.app.state.db.latest_ai_manual(report_id, template, mode, scope, member)
    return {'package': ai_manual.package_view(package) if package else None}


@router.get('/packages/{package_id}')
def get(request: Request, package_id: str, batch: int = Query(0, ge=0)):
    try:
        return ai_manual.package_view(load(request, package_id), batch)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


@router.get('/packages/{package_id}/download')
def download(request: Request, package_id: str):
    try:
        package = load(request, package_id)
        data = ai_manual.archive(package, request.app.state.paths)
        _LOG.info('外部 AI %s · 提示词 ZIP 已生成', package_id[-8:])
        return Response(data, media_type='application/zip', headers={'Content-Disposition': f'attachment; filename="recap-prompts-{package_id[:8]}.zip"'})
    except (ValueError, OSError) as error:
        raise DiagnosticHTTPError(
            400, '无法导出提示词包，可能有素材已删除或损坏，请重新获取素材并创建提示词包',
            'request.rejected', 'ai', 'fetch',
            evidence=merge_evidence(error_evidence(error), {'subReason': 'manual_package_failed'}),
        ) from None


@router.post('/import')
def import_answers(request: Request, body: dict):
    try:
        package = load(request, body.get('package_id', ''))
        snapshot, manifest, personal = contexts(request, body)
        if package['report_id'] != snapshot['analysisId'] or package['template'] != manifest['id']:
            raise ValueError('提示词包不属于当前分析或主题，请回到对应 Recap 导入')
        rows = ai_manual.answers(body.get('contents', [body.get('content', '')]), package['id'])
        exported = {t['id']: t for batch in package['batches'] for t in batch}
        counts = Counter(r.get('id') for r in rows if isinstance(r, dict) and isinstance(r.get('id'), str))
        owners = {exported[i]['member'] for i in counts if i in exported}
        selection(snapshot, [o for o in owners if o])
        projection = reader(snapshot)['outputs'] if any(owners) else {}
        current = {}
        for owner in owners:
            layout = personal if owner else _scene(request, snapshot['analysisId'], manifest['id'], body['plan'])[2]
            current.update({t['id']: t for t in copy_tasks(snapshot, manifest, layout, member=owner or None, projection=projection)})
        copies, notices, valid_rows = [], [], {}
        skipped, unknown, noticed = 0, 0, set()
        for row in rows:
            key = row.get('id') if isinstance(row, dict) else None
            if not isinstance(key, str) or key not in exported:
                skipped += 1
                unknown += 1
                continue
            task = current.get(key)
            reason = ('槽位 ID 重复，请仅保留一份结果' if counts[key] != 1 else
                      '数据、版式或主题要求已变化，请重新导出后生成' if not task or task['fingerprint'] != exported[key]['fingerprint'] else '')
            if reason:
                skipped += 1
                if key not in noticed:
                    noticed.add(key)
                    notices.append({'id': key, 'message': reason+'；未导入，原有草稿保留。'})
            else:
                valid_rows[key] = row
        if not valid_rows and not notices:
            raise ValueError('结果中没有当前提示词包的槽位 ID，请让 AI 原样返回 id，不能按姓名或顺序自动匹配')
        if unknown:
            notices.append({'id': '', 'message': f'{unknown} 条结果缺少原始 id 或不属于本包，已跳过，未按顺序或姓名猜测归属。'})
        keys = list(valid_rows)
        for start in range(0, len(keys), 500):
            chosen = keys[start:start+500]
            tasks = [current[k] for k in chosen]
            result = validated_copies(tasks, json.dumps({'items': [valid_rows[k] for k in chosen]}, ensure_ascii=False))
            rejected = {n['id'] for n in result.notices if n['kind'] == 'fallback'}
            skipped += len(rejected)
            for task in tasks:
                key = task['id']
                notice = next((n['message'] for n in result.notices if n['id'] == key), '')
                if key in rejected:
                    notices.append({'id': key, 'message': notice.partition('，已沿用')[0]+'；未导入，原有草稿保留。'})
                    continue
                copies.append({**{k: task[k] for k in ('id', 'nodeId', 'slotId', 'member', 'fingerprint')},
                               'text': result[key], 'label': task['label'], 'minChars': task['slot'].get('minChars', 1),
                               'maxChars': task['slot']['maxChars'], 'targetChars': task['slot'].get('targetChars'), 'notice': notice})
        _LOG.info('外部 AI %s · 已导入 %d 处文案 · 跳过 %d 处', package['id'][-8:], len(copies), skipped)
        return {'copies': copies, 'imported': len(copies), 'skipped': skipped, 'notices': notices[:100],
                'missing': len(set(exported)-set(counts))}
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
