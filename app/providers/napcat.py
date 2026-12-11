"""NapCat (QQ) provider specification."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from . import capabilities as cap
from .spec import (
    AvatarPolicy,
    IdentityPolicy,
    MediaChannel,
    MediaConnectionState,
    PrivacyLabels,
    ProviderSpec,
)


def _napcat_parser(corpus: Any, dependencies: set) -> Any:
    from ..corpus.resolver import Lookup
    from ..ingest.napcat import NativeParser

    parser = NativeParser(())
    for mode in ("ids", "seqs", "clients", "names"):
        setattr(parser, mode, Lookup(corpus, mode, dependencies))
    return parser


def _publish_napcat_avatars(request: Any, export: Any, snapshot: dict, policy: Any) -> None:
    if policy.hides("avatar") or policy.hides("uin"):
        return
    from ..declare.avatars import remote_avatar

    for row in snapshot["roster"]:
        url = remote_avatar(row["address"])
        if url:
            row["avatarUrl"] = url


def _list_napcat_archives(request: Any) -> list[dict[str, Any]]:
    tasks = getattr(request.app.state, "napcat_tasks", None)
    if tasks is None:
        return []
    result: list[dict[str, Any]] = []
    for task in tasks.list():
        dataset = task.get("dataset")
        if not dataset:
            continue
        spec = task.get("spec") or {}
        result.append({
            "provider": "napcat",
            "providerName": "QQ",
            "groupName": spec.get("name") or "",
            "groupId": str(spec.get("group") or ""),
            "dataset": dataset,
            "archived": int(task.get("messages") or 0),
            "taskId": task.get("id") or "",
            "status": task.get("status") or "",
            "createdAt": task.get("updated") or spec.get("created") or "",
        })
    return result


class NapCatMediaAdapter:
    def connection_state(self, app_state: Any, export: Any) -> MediaConnectionState:
        status = app_state.napcat.status()
        external = status.get("mode") == "external"
        if not status["connected"]:
            if status["running"]:
                return MediaConnectionState(True, "starting", status["message"], "/qq", "前往 QQ 连接设置")
            if not status["prepared"]:
                msg = "请先配置外部 NapCat 桥接" if external else "请先准备 NapCat 运行环境"
                return MediaConnectionState(True, "unprepared", msg, "/qq", "前往 QQ 连接设置")
            msg = "外部 NapCat 未连接" if external else "NapCat 未连接"
            return MediaConnectionState(True, "stopped", msg, "/qq", "前往 QQ 连接设置")
        account = status.get("account") or {}
        uin = str(account.get("uin") or "")
        if uin in {"", "0"} or account.get("online") is False:
            msg = "请在外部 NapCat / QQ 中完成登录或账号验证" if external else "请在 QQ 窗口登录或完成账号验证"
            return MediaConnectionState(True, "login", msg, "/qq", "前往 QQ 连接设置")
        if uin != str(export.meta.raw["account"]):
            return MediaConnectionState(True, "wrongAccount", "请切换到此报告的原 QQ 账号", "/qq", "前往 QQ 连接设置")
        if status.get("busy"):
            return MediaConnectionState(True, "busy", "QQ 正在处理其他查询", "/qq", "前往 QQ 连接设置")
        msg = "外部 NapCat 已连接，原 QQ 账号在线" if external else "NapCat 已连接，原 QQ 账号在线"
        return MediaConnectionState(True, "ready", msg, "/qq", "前往 QQ 连接设置")

    def classify_keys(self, export: Any, keys: Sequence[str]) -> Mapping[str, MediaChannel]:
        return {key: MediaChannel.BRIDGE for key in keys}

    def fetch(self, paths: Any, snapshot: dict, selected: dict, export: Any, job: Any) -> dict:
        from ..napcat.media import fetch

        return fetch(paths, snapshot, selected, export, job)


NAPCAT_PROVIDER = ProviderSpec(
    id="napcat",
    display_name="QQ",
    exporter_name="GroupRecap / NapCat",
    acquire_route="/qq",
    acquire_label="从 QQ 获取",
    face_collection="qq-faces",
    face_label="QQ 表情",
    identity=IdentityPolicy(
        has_name_history=True,
        separate_unknown_senders=False,
        identity_cache_tag="identity-v1",
        filter_cache_tag="filtered-v4",
    ),
    privacy_labels=PrivacyLabels(
        account_label="成员 QQ 号",
        account_desc="保留昵称，号码替换为稳定代号；移除含号码的远程头像地址",
        group_id_label="群号",
        group_id_desc="可用于搜索群聊的号码",
        nickname_label="成员昵称",
        nickname_desc="用群友代号代替，保留统计关系",
    ),
    avatar=AvatarPolicy(
        exposes_account=True,
        publish=_publish_napcat_avatars,
    ),
    static_capabilities=frozenset({
        cap.IDENTITY_NAME_HISTORY,
        cap.IDENTITY_GROUP_TITLE,
        cap.IDENTITY_JOIN_EVENTS,
        cap.EMOTE_BUILTIN_FACE,
        cap.EMOTE_MARKET_FACE,
        cap.MEDIA_BATCH_LOCAL_FETCH,
        cap.EMOTE_STICKER,
        cap.MESSAGE_INTERACT,
        cap.MESSAGE_RECALL,
        cap.MESSAGE_CARD_URL,
        cap.MEDIA_VOICE_DURATION,
        cap.MEDIA_VIDEO_DURATION,
        cap.AVATAR_REMOTE_ACCOUNT_URL,
    }),
    parser_factory=_napcat_parser,
    media=NapCatMediaAdapter(),
    list_archives=_list_napcat_archives,
)
