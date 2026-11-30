"""Cost previews and a local usage ledger, separate from report content."""
from fastapi import APIRouter, HTTPException, Request, Query

from ..deliver import ai_cost as cost
from ..deliver.ai import BATCH_SIZE, DEFAULT_MODEL, validate_config, copy_tasks, generation_tasks

router = APIRouter(prefix="/api/ai")


@router.post("/estimate")
def estimate(request: Request, body: dict):
    from .system import _copy_context
    from .analysis import _scene
    from ..view.reader import reader
    db = request.app.state.db
    try:
        validate_config(body.get("base_url", ""), body.get("model", ""))
        cfg = cost.resolved_options(db, body.get("cost_options"))
        model = body.get("model") or DEFAULT_MODEL
        history = cost.matching_history(db, model, body.get("base_url", ""))
        batches, skipped, members = [], 0, 0
        member_rows = []
        batch_mode = 'members' in body
        from .ai_batch import task_groups, excluded
        completed = excluded(body)
        ids = body.get("tasks")
        if ids is not None and (not isinstance(ids, list) or any(not isinstance(x, str) for x in ids) or len(set(ids)) != len(ids)):
            raise ValueError("文案槽位选择无效")
        if batch_mode:
            groups = task_groups(request, body)
        elif body.get("all_members"):
            if body.get("scope") != "person" or not isinstance(body.get("plan"), dict):
                raise ValueError("全员预估需要个人报告版式")
            snapshot, manifest, layout = _scene(request, body.get("report_id", ""), body.get("template"), body["plan"], scope="person")
            projection = reader(snapshot)["outputs"]
            # Slot definitions/layout are shared; rank all members once, not N times.
            groups = ((m['pid'], copy_tasks(snapshot, manifest, layout, member=m["pid"], projection=projection)) for m in snapshot["roster"])
            members = len(snapshot["roster"])
        else:
            groups = [(body.get('member', '') if body.get('scope') == 'person' else '', _copy_context(request, body))]
            members = 1 if body.get("scope") == "person" else 0
        if batch_mode and 'batch_members' in body:
            from .ai_jobs import prepared
            _, batches, member_rows, _, images = prepared(request, body)
            skipped = sum(r['total']-r['slots'] for r in member_rows)
            members = sum(bool(r['member']) for r in member_rows)
            from ..deliver.ai_budget import with_images
            prediction = with_images(cost.estimate_batches(batches, cfg, model, history), images['new'], cfg,
                                     cost.provider_history(db, model, body.get('base_url', '')))
            return {**prediction, 'members': members, 'skipped': skipped,
                    'owners': member_rows, 'pricing': cfg, 'images': images,
                    'notesExtra': [('整体区间已包含基于近期识图用量的图片费用；画面描述生成后会重新计算剩余文案输入。'
                                    if prediction['imageRange']['low'] is not None else
                                    '尚无可用识图价格或用量样本，当前仅显示文案区间；识图费用待校准，描述生成后文案输入也会更新。')] if images['new'] else []}
        for owner, tasks in groups:
            available = {t["id"] for t in tasks}
            if ids is not None and not body.get("all_members") and not batch_mode and set(ids) - available:
                raise ValueError("部分槽位已变化，请重新读取")
            chosen = [t for t in tasks if (ids is None or t["id"] in ids or body.get("all_members") or batch_mode)
                      and t.get('eligible', True)
                      and completed.get(t['id']) != t['fingerprint']
                      and not (body.get("only_missing", ids is None) and t["fresh"])]
            skipped += len(tasks) - len(chosen)
            for i in range(0, len(chosen), BATCH_SIZE):
                covered = [t['id'] for t in tasks if completed.get(t['id']) == t['fingerprint']]
                batches.append(generation_tasks(tasks, [t['id'] for t in chosen[i:i+BATCH_SIZE]], covered+[t['id'] for t in chosen[:i]]))
            member_rows.append({'member': owner, 'slots': len(chosen), 'requests': (len(chosen)+BATCH_SIZE-1)//BATCH_SIZE})
        if batch_mode:
            members = sum(bool(r['member']) for r in member_rows)
        return {**cost.estimate_batches(batches, cfg, model, history), "members": members, "skipped": skipped,
                'owners': member_rows,
                "pricing": cfg}
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


@router.get("/usage")
def usage(request: Request, report_id: str | None = None, limit: int = Query(100, ge=1, le=500),
          offset: int = Query(0, ge=0)):
    records, summary = request.app.state.db.ai_usage_page(report_id, limit, offset)
    totals = {row.pop("currency"): row for row in summary}
    return {"records": records, "totals": totals, "totalRequests": sum(row["requests"] for row in summary)}
