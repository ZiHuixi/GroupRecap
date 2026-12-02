"""Plan resource; reads preserve saved configuration and named outputs."""
from fastapi import APIRouter, Body, HTTPException, Request

from .analysis import _load, _revision, _saved_plan
from ..compose.expand import plan_entries
from ..compose.normalize import normalize_plan
from ..compose.manifest import LayoutError
from ..deliver import html as templates
from ..infra import plan_store, report_versions

router = APIRouter(prefix="/api/plans")


def _plan_theme(value):
    if not isinstance(value, dict):
        raise HTTPException(400, "版面必须是对象")
    template = value.get("theme")
    if not isinstance(template, str) or not templates.TEMPLATE_ID_RE.fullmatch(template):
        raise HTTPException(400, "版面必须指定有效的模板标识")
    return template


def _normalize(value):
    template = _plan_theme(value)
    try:
        return normalize_plan(value, template)
    except LayoutError as error:
        raise HTTPException(400, str(error)) from None


@router.get("/{analysis_id}/template")
def get_plan_template(request: Request, analysis_id: str):
    # Route selection only needs the snapshot to exist and the saved theme to be installed.
    try:
        _revision(request, analysis_id)
    except FileNotFoundError:
        raise HTTPException(404, "没有这份分析") from None
    except ValueError:
        raise HTTPException(400, "无效的分析标识或文件") from None
    saved = _saved_plan(request, analysis_id)
    theme = _plan_theme(saved) if saved is not None else None
    available = False
    if theme is not None:
        try:
            templates.template_summary(theme)
        except (templates.TemplateError, OSError):
            pass
        else:
            available = True
    return {"analysisId": analysis_id, "theme": theme, "templateAvailable": available}


@router.get("/{analysis_id}")
def get_plan(request: Request, analysis_id: str):
    _load(request, analysis_id)
    saved = _saved_plan(request, analysis_id)
    plan = _normalize(saved) if saved is not None else None
    available = False
    if plan is not None:
        try:
            templates.installed_manifest(templates.template_dir(plan["theme"]))
        except templates.TemplateError:
            pass
        else:
            available = True
    return {"analysisId": analysis_id, "plan": plan, "templateAvailable": available}


@router.put("/{analysis_id}")
def save_plan(request: Request, analysis_id: str, body: dict = Body(...)):
    _load(request, analysis_id)
    if set(body) != {"plan"}:
        raise HTTPException(400, "请求必须只包含 plan")
    _saved_plan(request, analysis_id)  # Protect files saved in a newer format.
    database = request.app.state.db
    if body["plan"] is None:
        plan_store.remove(request.app.state.paths.plans, analysis_id)
        database.save_plan_versions(analysis_id, None)
        return {"analysisId": analysis_id, "plan": None}
    plan = _normalize(body["plan"])
    try:
        manifest = templates.installed_manifest(templates.template_dir(plan["theme"]))
        plan_entries(manifest, plan, "group")
        plan_entries(manifest, normalize_plan(plan.get("personal"), plan["theme"]), "person")
        plan_store.write(request.app.state.paths.plans, analysis_id, plan)
        database.save_plan_versions(analysis_id, report_versions.plan_versions(manifest))
    except (LayoutError, templates.TemplateError) as error:
        raise HTTPException(400, str(error)) from None
    except ValueError:
        raise HTTPException(400, "版面包含无效数据") from None
    return {"analysisId": analysis_id, "plan": plan}
