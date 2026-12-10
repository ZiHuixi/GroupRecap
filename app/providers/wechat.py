"""WeChat (Windows 4.x) provider specification."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from . import capabilities as cap
from .spec import (
    ArchiveListing,
    AvatarPolicy,
    IdentityPolicy,
    MediaChannel,
    MediaConnectionState,
    PrivacyLabels,
    ProviderSpec,
)


def _wechat_parser(corpus: Any, dependencies: set) -> Any:
    from ..corpus.resolver import Lookup
    from ..wechat.projection import Parser

    return Parser(corpus, Lookup(corpus, "ids", dependencies))


def _publish_wechat_avatars(request: Any, export: Any, snapshot: dict, policy: Any) -> None:
    if policy.hides("avatar"):
        return
    from ..infra import asset_store
    from ..wechat.archive import report_avatars, report_group_avatar

    rows = {row["pid"]: row for row in snapshot["roster"]}
    upload_id = snapshot["provenance"]["uploadId"]
    for pid, data in report_avatars(export, rows):
        resource = asset_store.publish(request.app.state.paths.assets, upload_id, data)
        rows[pid]["avatarRef"] = resource
    group_data = report_group_avatar(export)
    if group_data:
        snapshot["group"]["avatarRef"] = asset_store.publish(request.app.state.paths.assets, upload_id, group_data)


def _list_wechat_archives(request: Any) -> ArchiveListing:
    from ..api.wechat import list_archives

    listing = list_archives(request)
    return ArchiveListing([_archive_entry(item) for item in listing['archives'] if item.get('dataset')],
                          tuple(listing['diagnostics']))


def _find_wechat_archive(corpus: Any, dataset_id: str) -> dict[str, Any] | None:
    from ..api.wechat import _publications

    return next((_archive_entry(item) for item in _publications(corpus, dataset_id) if item.get('dataset')), None)


def _archive_entry(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "provider": "wechat",
        "providerName": "微信",
        "groupName": item.get("groupName") or "",
        "dataset": item["dataset"],
        "archived": int(item.get("archived") or 0),
        "analyzed": int(item.get("analyzed") or 0),
        "wechatVersion": item.get("wechatVersion") or "",
    }


class WeChatMediaAdapter:
    def connection_state(self, app_state: Any, export: Any) -> MediaConnectionState:
        return MediaConnectionState(
            required=False,
            state="ready",
            message="表情包将在获取时按需下载",
        )

    def classify_keys(self, export: Any, keys: Sequence[str]) -> Mapping[str, MediaChannel]:
        return {key: MediaChannel.VENDOR_CDN for key in keys}

    def fetch(self, paths: Any, snapshot: dict, selected: dict, export: Any, job: Any) -> dict:
        from ..wechat.media import fetch

        return fetch(paths, snapshot, selected, export, job)


WECHAT_PROVIDER = ProviderSpec(
    id="wechat",
    display_name="微信",
    exporter_name="GroupRecap / 微信",
    acquire_route="/wechat",
    acquire_label="从微信获取",
    face_collection="wechat-faces",
    face_label="微信表情",
    identity=IdentityPolicy(
        has_name_history=False,
        separate_unknown_senders=True,
        identity_cache_tag="identity-wechat-v3",
        filter_cache_tag="filtered-wechat-v2",
        inline_text_syntax=True,
    ),
    privacy_labels=PrivacyLabels(
        account_label="成员标识",
        account_desc="将本机成员标识替换为分享代号，保留统计关系",
        group_id_label="群标识",
        group_id_desc="用于在本机区分群聊",
        nickname_label="成员昵称",
        nickname_desc="用群友代号代替，保留统计关系",
    ),
    avatar=AvatarPolicy(
        exposes_account=False,
        publish=_publish_wechat_avatars,
    ),
    static_capabilities=frozenset({
        cap.IDENTITY_JOIN_EVENTS,
        cap.EMOTE_BUILTIN_FACE,
        cap.EMOTE_STICKER,
        cap.MESSAGE_INTERACT,
        cap.MESSAGE_RECALL,
        cap.MESSAGE_FORWARD_TREE,
        cap.MESSAGE_CARD_URL,
        cap.SHARE_MINI_APP,
        cap.SHARE_VIDEO_FEED,
        cap.SHARE_ARTICLE,
        cap.SHARE_LOCATION,
        cap.SHARE_CONTACT_CARD,
        cap.ACTIVITY_SOLITAIRE,
        cap.ACTIVITY_WALLET,
        cap.ACTIVITY_CALL,
        cap.MEDIA_VOICE_DURATION,
        cap.MEDIA_VIDEO_DURATION,
        cap.AVATAR_LOCAL_BLOB,
    }),
    parser_factory=_wechat_parser,
    media=WeChatMediaAdapter(),
    list_archives=_list_wechat_archives,
    find_archive=_find_wechat_archive,
)
