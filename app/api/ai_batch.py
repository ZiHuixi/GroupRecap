"""Member selection and validated multi-owner copy adoption, without model calls."""
from copy import deepcopy

from fastapi import APIRouter, HTTPException, Request

from .analysis import _scene
from ..compose.normalize import normalize_plan
from ..deliver.ai import copy_tasks
from ..view.reader import reader

router = APIRouter(prefix='/api/ai')


def contexts(request, body):
    if not isinstance(body.get('plan'), dict):
        raise ValueError('需要当前报告版式')
    snapshot, manifest, personal = _scene(request, body.get('report_id', ''), body.get('template'), body['plan'], scope='person')
    return snapshot, manifest, personal


def selection(snapshot, members):
    people = {r['pid'] for r in snapshot['roster']}
    if not isinstance(members, list) or any(not isinstance(p, str) for p in members) or len(members) != len(set(members)) or set(members) - people:
        raise ValueError('成员选择无效，请重新读取名单')
    return members


def excluded(body):
    value = body.get('completed', {})
    if not isinstance(value, dict) or len(value) > 100_000 or any(not isinstance(k, str) or not isinstance(v, str) or len(v) != 64 for k, v in value.items()):
        raise ValueError('已完成文案状态无效')
    return value


def task_groups(request, body):
    snapshot, manifest, personal = contexts(request, body)
    members = selection(snapshot, body.get('members', []))
    if type(body.get('include_group', False)) is not bool or type(body.get('only_missing', True)) is not bool:
        raise ValueError('生成范围无效')
    projection = reader(snapshot)['outputs'] if members else {}
    if body.get('include_group'):
        _, _, layout = _scene(request, snapshot['analysisId'], manifest['id'], body['plan'])
        yield '', copy_tasks(snapshot, manifest, layout, content=body.get("content_mode", False))
    for pid in members:
        yield pid, copy_tasks(snapshot, manifest, personal, member=pid, projection=projection, content=body.get("content_mode", False))


@router.post('/members')
def members(request: Request, body: dict):
    try:
        snapshot, _, _ = contexts(request, body)
        rows = sorted(snapshot['roster'], key=lambda r: (-r.get('messages', 0), r['pid']))
        return {'members': [{'pid': r['pid'], 'name': r['name'], 'messages': r.get('messages', 0), 'activityRank': i+1}
                            for i, r in enumerate(rows)]}
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


@router.post('/apply-copies')
def apply_copies(request: Request, body: dict):
    """Return a merged Plan for the editor's ordinary save/undo path."""
    rows = body.get('copies')
    if not isinstance(rows, list) or len(rows) > 100_000:
        raise HTTPException(400, '文案列表无效')
    fields = {'id', 'nodeId', 'slotId', 'member', 'fingerprint', 'text'}
    if any(not isinstance(r, dict) or set(r) != fields or any(not isinstance(v, str) for v in r.values()) or len(r['text']) > 600 for r in rows):
        raise HTTPException(400, '文案记录无效')
    if len({r['id'] for r in rows}) != len(rows):
        raise HTTPException(400, '文案记录重复')
    try:
        snapshot, manifest, personal = contexts(request, body)
        members = list(dict.fromkeys(r['member'] for r in rows if r['member']))
        selection(snapshot, members)
        plan = normalize_plan(body['plan'], manifest['id'])
        projection = reader(snapshot)['outputs'] if members else {}
        available, instances = {}, {}
        scopes = [('', None)] if any(not r['member'] for r in rows) else []
        scopes += [(pid, personal) for pid in members]
        for owner, layout in scopes:
            if layout is None:
                _, _, layout = _scene(request, snapshot['analysisId'], manifest['id'], plan)
            available.update({t['id']: t for t in copy_tasks(snapshot, manifest, layout, member=owner or None, projection=projection)})
            if owner not in instances:
                instances[owner] = {sc['id'] + ('.'+str(i) if sc.get('background') else ''): inst
                                    for sc in layout['scenes'] for i, inst in enumerate(sc['modules'])}
        applied, skipped = 0, 0
        for row in rows:
            task = available.get(row['id'])
            if not task or any(row[k] != task[k] for k in ('nodeId', 'slotId', 'member', 'fingerprint')):
                skipped += 1
                continue
            text = row['text'].strip()
            if text and not task['slot'].get('minChars', 1) <= len(text) <= task['slot']['maxChars']:
                raise ValueError('文案字数不符合模板要求，请修改后采用')
            branch = plan.setdefault('personal', normalize_plan(None, manifest['id'], personal=True)) if row['member'] else plan
            override = branch.setdefault('overrides', {}).setdefault(row['nodeId'], {})
            options = override.setdefault('options', {})
            if '_aiCopy' not in options:
                options['_aiCopy'] = deepcopy(instances[row['member']][row['nodeId']].get('options', {}).get('_aiCopy', {}))
            options['_aiCopy'].setdefault(row['member'], {})[row['slotId']] = {'text': text, 'fingerprint': task['fingerprint']}
            applied += 1
        return {'plan': normalize_plan(plan, manifest['id']), 'applied': applied, 'skipped': skipped}
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
