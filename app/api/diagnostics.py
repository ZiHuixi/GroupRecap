"""Local diagnostic access and classification at the HTTP boundary."""
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from ..infra.diagnostics import Store, error_evidence, record
from .system import require_local_api

router = APIRouter(prefix='/api/diagnostics', dependencies=[Depends(require_local_api)])


class DiagnosticHTTPError(HTTPException):
    def __init__(self, status, detail, code, component, stage, *, recovery='unknown', provider=None, evidence=None):
        super().__init__(status, detail)
        self.classification = dict(code=code, component=component, stage=stage,
                                   recovery=recovery, provider=provider, evidence=evidence)


def root(request):
    return getattr(getattr(request.app.state, 'paths', None), 'root', None)


def _context(request):
    route = getattr(request.scope.get('route'), 'path', '').split('/')
    if len(route) < 3 or route[1] != 'api':
        return 'api', 'request', None
    names = set(route[2:])
    if route[2] == 'diagnostics':
        return 'storage', 'read', None
    if 'desktop-update' in names or 'check-update' in names:
        return 'update', 'install' if 'install' in names else 'fetch', None
    if 'storage' in names or 'corpora' in names:
        return 'storage', 'read' if request.method == 'GET' else 'write', None
    if names & {'export', 'exports'}:
        return 'export', 'render', None
    if 'media' in names:
        return 'media', 'fetch', None
    if names & {'ai', 'ai-batch', 'ai-cost', 'ai-jobs', 'ai-manual'}:
        return 'ai', 'fetch', None
    if names & {'review', 'text-review'}:
        return 'review', 'read' if request.method == 'GET' else 'save', None
    if 'templates' in names:
        return 'template', 'render' if 'preview' in names else 'read', None
    if names & {'plans', 'editor', 'scene'}:
        return 'editor', 'open' if request.method == 'GET' else 'save', None
    provider = route[2] if route[2] in ('napcat', 'wechat') else None
    if 'analyze' in names or 'analysis' in names:
        return 'analysis', 'start' if request.method == 'POST' else 'read', provider
    if names & {'archive', 'archives', 'plaintext'}:
        return 'archive', ('cleanup' if 'clear' in names else 'list' if 'archives' in names else 'archive'), provider
    if provider:
        stage = next((name for name in ('connect', 'prepare', 'inspect', 'preview') if name in names), None)
        return 'acquire', stage or ('discover' if names & {'groups', 'accounts'} else 'read'), provider
    return 'api', 'request', None


def from_request(request, status, error=None, *, code=None):
    component, stage, provider = _context(request)
    data = dict(component=component, stage=stage, provider=provider,
                code=code or ('operation.failed' if status >= 500 else 'request.rejected'))
    if isinstance(error, DiagnosticHTTPError):
        data.update(error.classification)
    facts = dict(data.pop('evidence', None) or {})
    for cause in (getattr(error, '__cause__', None), error):
        for key, value in error_evidence(cause).items():
            if value is not None:
                facts.setdefault(key, value)
    facts.update(httpStatus=status, method=request.method)
    return record(root(request), **data, evidence=facts)


def _store(request):
    return Store(root(request) / 'diagnostics')


@router.get('')
def recent(request: Request):
    return {'diagnostics': _store(request).recent()}


@router.post('/client-runtime')
async def client_runtime(request: Request):
    """Persist a small, allowlisted summary of an uncaught browser exception."""
    try:
        if int(request.headers.get('content-length', '0')) > 4096:
            raise HTTPException(413, '诊断内容过大')
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 4096:
                raise HTTPException(413, '诊断内容过大')
        body = json.loads(raw)
    except (ValueError, UnicodeError):
        raise HTTPException(400, '诊断内容无法读取') from None
    if not isinstance(body, dict):
        raise HTTPException(400, '诊断内容格式无效')
    evidence = body.get('evidence')
    if not isinstance(evidence, dict):
        evidence = {}
    value = record(root(request), 'client.runtime', 'client', 'render', evidence=evidence)
    return {'diagnostic': value}


@router.get('/{diagnostic_id}')
def preview(request: Request, diagnostic_id: str):
    value = _store(request).get(diagnostic_id)
    if value is None:
        raise HTTPException(404, '这份诊断已过期或本机没有保存')
    return value


@router.get('/{diagnostic_id}/download')
def download(request: Request, diagnostic_id: str):
    value = preview(request, diagnostic_id)
    return Response(json.dumps(value, ensure_ascii=False, indent=2), media_type='application/json',
                    headers={'Content-Disposition': f'attachment; filename="diagnostic-{value["id"]}.json"',
                             'Cache-Control': 'no-store'})
