"""Process-wide provider registry."""
from __future__ import annotations

from typing import Any

from .spec import ProviderSpec

DEFAULT_PROVIDER = "napcat"
_PROVIDERS: dict[str, ProviderSpec] = {}


def register(spec: ProviderSpec) -> ProviderSpec:
    _PROVIDERS[spec.id] = spec
    return spec


def unregister(provider_id: str) -> None:
    """Intended for isolated tests registering temporary mock providers."""
    _PROVIDERS.pop(provider_id, None)


def get(provider_id: str | None) -> ProviderSpec:
    key = (provider_id or "").strip() or DEFAULT_PROVIDER
    spec = _PROVIDERS.get(key)
    if spec is None:
        raise ValueError(f"Unknown message provider: {key}")
    return spec


def all_providers() -> tuple[ProviderSpec, ...]:
    return tuple(_PROVIDERS.values())


def provider_id_of_corpus(corpus: Any) -> str:
    meta = getattr(corpus, "meta", None)
    if isinstance(meta, dict) and meta.get("provider"):
        return str(meta["provider"])
    return DEFAULT_PROVIDER


def provider_id_of_export(export: Any) -> str:
    meta = getattr(export, "meta", None)
    raw = getattr(meta, "raw", None)
    if isinstance(raw, dict) and raw.get("provider"):
        return str(raw["provider"])
    return DEFAULT_PROVIDER


def for_corpus(corpus: Any) -> ProviderSpec:
    return get(provider_id_of_corpus(corpus))


def for_export(export: Any) -> ProviderSpec:
    return get(provider_id_of_export(export))


def capabilities_for_export(export: Any) -> frozenset[str]:
    return for_export(export).capabilities_for(export)
