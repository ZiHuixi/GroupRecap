"""Core data source (provider) contract.

Adding a new message source implements a ProviderSpec and registers it in
app.providers.registry without scattering platform conditionals across core code.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional, Protocol, Sequence

from .capabilities import validate_capabilities


class MediaChannel(str, Enum):
    """How one media item will be obtained when building a report."""

    LOCAL = "local"
    BRIDGE = "bridge"
    VENDOR_CDN = "vendor_cdn"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class MediaConnectionState:
    """Whether fetching media requires connecting an external client/bridge."""

    required: bool
    state: str
    message: str
    setup_route: str = ""
    setup_label: str = ""

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "required": self.required,
            "state": self.state,
            "message": self.message,
        }
        if self.setup_route:
            data["setupRoute"] = self.setup_route
        if self.setup_label:
            data["setupLabel"] = self.setup_label
        return data


class MediaAdapter(Protocol):
    def connection_state(self, app_state: Any, export: Any) -> MediaConnectionState: ...

    def classify_keys(self, export: Any, keys: Sequence[str]) -> Mapping[str, MediaChannel]: ...

    def fetch(self, paths: Any, snapshot: dict, selected: dict, export: Any, job: Any) -> dict: ...


@dataclass(frozen=True, slots=True)
class IdentityPolicy:
    has_name_history: bool = True
    separate_unknown_senders: bool = False
    identity_cache_tag: str = "identity-v1"
    filter_cache_tag: str = "filtered-v4"
    inline_text_syntax: bool = False


@dataclass(frozen=True, slots=True)
class PrivacyLabels:
    account_label: str
    account_desc: str
    group_id_label: str
    group_id_desc: str
    nickname_label: str = "成员昵称"
    nickname_desc: str = "用群友代号代替，保留统计关系"

    def as_dict(self) -> dict[str, list[str]]:
        return {
            "uin": [self.account_label, self.account_desc],
            "group_id": [self.group_id_label, self.group_id_desc],
            "nickname": [self.nickname_label, self.nickname_desc],
        }


@dataclass(frozen=True, slots=True)
class AvatarPolicy:
    #: True when avatar references expose an external account identifier (e.g. QQ UIN URL).
    exposes_account: bool
    #: Apply avatar references onto snapshot['roster'] rows in-place.
    publish: Callable[[Any, Any, dict, Any], None]


@dataclass(frozen=True)
class ArchiveListing:
    archives: list[dict[str, Any]]
    diagnostics: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    display_name: str
    exporter_name: str
    acquire_route: str
    acquire_label: str
    identity: IdentityPolicy
    privacy_labels: PrivacyLabels
    avatar: AvatarPolicy
    static_capabilities: frozenset[str]
    parser_factory: Callable[[Any, set], Any]
    media: MediaAdapter
    list_archives: Callable[[Any], list[dict[str, Any]] | ArchiveListing]
    face_collection: str = ""
    face_label: str = "自带表情"
    dataset_capabilities: Optional[Callable[[Any], frozenset[str]]] = None
    extra_meta: Mapping[str, Any] = field(default_factory=dict)
    find_archive: Optional[Callable[[Any, str], dict[str, Any] | None]] = None

    def __post_init__(self):
        if not self.id or not self.display_name:
            raise ValueError("Provider requires id and display_name")
        object.__setattr__(self, "static_capabilities", validate_capabilities(self.static_capabilities))

    def capabilities_for(self, export: Any = None) -> frozenset[str]:
        if export is not None and self.dataset_capabilities is not None:
            return validate_capabilities(self.static_capabilities | self.dataset_capabilities(export))
        return self.static_capabilities

    def ui_meta(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "displayName": self.display_name,
            "acquireRoute": self.acquire_route,
            "acquireLabel": self.acquire_label,
            "faceCollection": self.face_collection,
            "faceLabel": self.face_label,
            "privacyLabels": self.privacy_labels.as_dict(),
            "capabilities": sorted(self.static_capabilities),
            "avatarExposesAccount": self.avatar.exposes_account,
        }


def provider_archive_dir(paths: Any, provider_id: str) -> Path:
    return paths.provider_dir(provider_id)
