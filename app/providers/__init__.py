"""Registered message providers and capability definitions."""
from __future__ import annotations

from . import capabilities
from .napcat import NAPCAT_PROVIDER
from .registry import (
    DEFAULT_PROVIDER,
    all_providers,
    capabilities_for_export,
    for_corpus,
    for_export,
    get,
    provider_id_of_corpus,
    provider_id_of_export,
    register,
    unregister,
)
from .spec import (
    AvatarPolicy,
    IdentityPolicy,
    MediaAdapter,
    MediaChannel,
    MediaConnectionState,
    PrivacyLabels,
    ProviderSpec,
)
from .wechat import WECHAT_PROVIDER

register(NAPCAT_PROVIDER)
register(WECHAT_PROVIDER)

__all__ = [
    "AvatarPolicy",
    "DEFAULT_PROVIDER",
    "IdentityPolicy",
    "MediaAdapter",
    "MediaChannel",
    "MediaConnectionState",
    "NAPCAT_PROVIDER",
    "PrivacyLabels",
    "ProviderSpec",
    "WECHAT_PROVIDER",
    "all_providers",
    "capabilities",
    "capabilities_for_export",
    "for_corpus",
    "for_export",
    "get",
    "provider_id_of_corpus",
    "provider_id_of_export",
    "register",
    "unregister",
]
