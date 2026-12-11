"""Unified provider metadata and cross-source archive listing endpoints."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from .. import providers
from ..corpus.members import list_corpus_members
from ..corpus.snapshot import open_export
from ..corpus.store import Corpus, corpus_path
from ..declare.input_settings import input_settings
from ..infra.diagnostics import error_evidence, merge_evidence, operation_id, record
from ..providers.spec import ArchiveListing
from .analysis import _corpus_identity, _identity, _policy
from .diagnostics import DiagnosticHTTPError, root
from .system import require_local_api

router = APIRouter(prefix="/api", dependencies=[Depends(require_local_api)])


@router.get("/providers")
def list_providers():
    """Describe every registered message source, its capabilities and UI metadata."""
    return {
        "default": providers.DEFAULT_PROVIDER,
        "providers": [spec.ui_meta() for spec in providers.all_providers()],
    }


@router.get("/archives")
def list_all_archives(request: Request):
    """Aggregate archived datasets across all registered providers."""
    archives = []
    diagnostics = []
    operation = operation_id()
    request.state.archive_list_operation = operation
    for spec in providers.all_providers():
        try:
            listing = spec.list_archives(request)
            if isinstance(listing, ArchiveListing):
                archives.extend(listing.archives)
                diagnostics.extend(listing.diagnostics)
            else:
                archives.extend(listing)
        except Exception as error:
            diagnostics.append(record(root(request), 'archive.list.partial_failure', 'archive', 'list',
                recovery='partial_results', provider=spec.id, operation=operation,
                evidence=merge_evidence(error_evidence(error), {'subReason': 'archive_list_failed'})))
    return {"archives": archives, "diagnostics": diagnostics}


def _resolve_published_archive(request, corpus_id, dataset_id, *, expected_provider=None):
    paths = request.app.state.paths
    path = corpus_path(paths.corpora_root, corpus_id)
    if not path.is_file() or path.is_symlink() or path.parent.is_symlink():
        raise HTTPException(404, '找不到所选归档')
    with Corpus(path, readonly=True) as corpus:
        spec = providers.for_corpus(corpus)
        provider = spec.id
        if expected_provider and provider != expected_provider:
            raise HTTPException(404, '找不到所选归档')
        reference = corpus.dataset(dataset_id).as_dict()
        publication = spec.find_archive(corpus, dataset_id) if spec.find_archive else None
    if spec.find_archive:
        entries = [publication] if publication else []
    else:
        listing = spec.list_archives(request)
        entries = listing.archives if isinstance(listing, ArchiveListing) else listing
    match = next((entry for entry in entries if entry.get('dataset') == reference
                  and entry.get('status', 'complete') in ('complete', 'complete_with_warnings')), None)
    if match is None:
        raise HTTPException(404, '找不到已经发布的归档')
    return spec, reference, match


@router.get('/archives/{corpus_id}/{dataset_id}/members')
def archive_members(request: Request, corpus_id: str, dataset_id: str):
    paths = request.app.state.paths
    provider = None
    try:
        spec, reference, match = _resolve_published_archive(request, corpus_id, dataset_id)
        provider = spec.id
        if not match.get('archived'):
            return {'members': [], 'addressing': 'uin' if spec.avatar.exposes_account else 'uid'}
        export = open_export(paths.corpora_root, reference)
        identity = _corpus_identity(export)
        members = list_corpus_members(export, identity)
        return {
            'members': members,
            'addressing': 'uin' if spec.avatar.exposes_account else 'uid',
        }
    except HTTPException:
        raise
    except (ValueError, OSError, sqlite3.Error) as error:
        raise DiagnosticHTTPError(409, '当前无法读取归档成员列表，请核对归档或稍后重试',
            'archive.freeze.unavailable', 'archive', 'freeze', provider=provider,
            evidence=merge_evidence(error_evidence(error),
                                    {'subReason': 'archive_members_failed', 'failureStage': 'freeze'})) from None


@router.post('/archives/{corpus_id}/{dataset_id}/analyze', status_code=202)
def analyze_archive(request: Request, corpus_id: str, dataset_id: str, body: dict = Body(default={})):
    return submit_archive(request, corpus_id, dataset_id, body)


def submit_archive(request, corpus_id, dataset_id, body, *, expected_provider=None):
    """Resolve source and exact frozen settings from local publication data."""
    policy = _policy(body.get('privacy', {}))
    raw_input = body.get('inputSettings') or {}
    if not isinstance(raw_input, dict):
        raise HTTPException(400, 'inputSettings 必须是对象')
    paths = request.app.state.paths
    provider = None
    try:
        spec, reference, match = _resolve_published_archive(
            request, corpus_id, dataset_id, expected_provider=expected_provider,
        )
        provider = spec.id
        if not match.get('archived'):
            raise HTTPException(409, '归档没有可分析的消息')
        try:
            settings = input_settings({
                **raw_input,
                'startMs': raw_input.get('startMs', reference['startMs']) or reference['startMs'],
                'endMs': raw_input.get('endMs', reference['endMs']) or reference['endMs'],
            })
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
        analysis_id = _identity()
        request.app.state.analysis_supervisor.submit(dict(operation='native', analysisId=analysis_id,
            providerId=provider, dataset=reference, settings=settings,
            privacy=dict(mode=policy.mode, hide=sorted(policy.hide))))
        return {'analysisId': analysis_id}
    except HTTPException:
        raise
    except (ValueError, OSError, sqlite3.Error) as error:
        raise DiagnosticHTTPError(409, '当前无法启动分析，请核对归档或稍后重试',
            'archive.freeze.unavailable', 'archive', 'freeze', provider=provider,
            evidence=merge_evidence(error_evidence(error),
                                    {'subReason': 'archive_freeze_failed', 'failureStage': 'freeze'})) from None
