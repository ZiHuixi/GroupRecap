"""Unified provider metadata and cross-source archive listing endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from .. import providers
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
    for spec in providers.all_providers():
        try:
            archives.extend(spec.list_archives(request))
        except Exception:
            continue
    return {"archives": archives}
