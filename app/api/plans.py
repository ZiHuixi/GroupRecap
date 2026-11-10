"""Native plan resource; reads preserve saved configuration and named outputs."""
from fastapi import APIRouter, Body, HTTPException, Request

from .analysis import _load, _saved_plan
from ..compose.normalize import normalize_plan
from ..compose.manifest import LayoutError
from ..deliver import html as templates
from ..infra import plan_store

router = APIRouter(prefix="/api/plans")


def _normalize(value):
    if not isinstance(value, dict):
        raise HTTPException(400, "版面必须是对象")
    template = value.get("template", value.get("theme"))
    if not isinstance(template, str) or not template:
        raise HTTPException(400, "版面必须指定模板")
    try:
        templates.template_dir(template)
        return normalize_plan(value, template)
    except (LayoutError, templates.TemplateError) as error:
        raise HTTPException(400, str(error)) from None


@router.get("/{analysis_id}")
def get_plan(request: Request, analysis_id: str):
    _load(request, analysis_id)
    saved = _saved_plan(request, analysis_id)
    return {"analysisId": analysis_id, "plan": _normalize(saved) if saved is not None else None}


@router.put("/{analysis_id}")
def save_plan(request: Request, analysis_id: str, body: dict = Body(...)):
    _load(request, analysis_id)
    if set(body) != {"plan"}:
        raise HTTPException(400, "请求必须只包含 plan")
    if body["plan"] is None:
        plan_store.remove(request.app.state.paths.plans, analysis_id)
        return {"analysisId": analysis_id, "plan": None}
    plan = _normalize(body["plan"])
    try:
        plan_store.write(request.app.state.paths.plans, analysis_id, plan)
    except ValueError:
        raise HTTPException(400, "版面包含无效数据") from None
    return {"analysisId": analysis_id, "plan": plan}
