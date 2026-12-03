"""Plan resource; reads preserve saved configuration and named outputs."""
from stat import S_ISREG

from fastapi import APIRouter, Body, HTTPException, Request

from .analysis import _load, _revision, _saved_plan
from .system import _require_local_origin
from ..compose.expand import plan_entries
from ..compose.normalize import normalize_plan
from ..compose.manifest import LayoutError
from ..deliver import html as templates
from ..infra import analysis_store, plan_store, report_versions
from ..infra.storage import storage_path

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
    database = request.app.state.db
    if body["plan"] is None:
        if report_versions.newer_plan(database.get_report_versions(analysis_id)):
            raise HTTPException(409, "保存的版面需要更新版本的 GroupRecap，原文件已保留")
        plan_store.remove(request.app.state.paths.plans, analysis_id)
        database.save_plan_versions(analysis_id, None)
        return {"analysisId": analysis_id, "plan": None}
    _saved_plan(request, analysis_id)  # Protect unreadable or newer saved plans from replacement.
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


@router.delete('/{analysis_id}')
def delete_plan(request: Request, analysis_id: str):
    """Explicit storage deletion also works for legacy and unreadable plans."""
    _require_local_origin(request)
    state = request.app.state
    with state.analysis_input_lock:
        try:
            file = analysis_store.analysis_path(state.paths.plans, analysis_id)
            _, info = storage_path(state.paths.root, 'plans/' + file.name, missing_ok=True)
            if info is not None and not S_ISREG(info.st_mode):
                raise ValueError('版式路径无效')
            removed = plan_store.remove(state.paths.plans, analysis_id)
            state.db.save_plan_versions(analysis_id, None)
        except ValueError as error:
            raise HTTPException(400, '版式路径无效') from error
        except OSError as error:
            raise HTTPException(409, '无法删除版式，请关闭占用此文件的程序后重试') from error
    return {'removed': removed}
