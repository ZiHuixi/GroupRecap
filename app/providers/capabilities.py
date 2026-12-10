"""Semantic, vendor-neutral capability identifiers shared across providers, engine, media and UI.

Every capability is named strictly by its semantic domain and feature (`<domain>.<feature>`),
never by a platform or vendor prefix. Providers declare which capabilities they satisfy; items,
planners and templates depend only on capabilities.
"""
from __future__ import annotations

from typing import Iterable

# Identity & membership
IDENTITY_NAME_HISTORY = "identity.name_history"
IDENTITY_GROUP_TITLE = "identity.group_title"
IDENTITY_JOIN_EVENTS = "identity.join_events"

# Expressions & stickers
EMOTE_BUILTIN_FACE = "emote.builtin_face"
EMOTE_MARKET_FACE = "emote.market_face"
EMOTE_STICKER = "emote.sticker"

# Message structure & interactions
MESSAGE_INTERACT = "message.interact"
MESSAGE_RECALL = "message.recall"
MESSAGE_FORWARD_TREE = "message.forward_tree"
MESSAGE_CARD_URL = "message.card_url"

# Rich shared items
SHARE_MINI_APP = "share.mini_app"
SHARE_VIDEO_FEED = "share.video_feed"
SHARE_ARTICLE = "share.article"
SHARE_LOCATION = "share.location"
SHARE_CONTACT_CARD = "share.contact_card"

# Group activities & events
ACTIVITY_SOLITAIRE = "activity.solitaire"
ACTIVITY_WALLET = "activity.wallet"
ACTIVITY_CALL = "activity.call"

# Media metadata & acquisition traits
MEDIA_VOICE_DURATION = "media.voice_duration"
MEDIA_VIDEO_DURATION = "media.video_duration"
MEDIA_BATCH_LOCAL_FETCH = "media.batch_local_fetch"

# Avatar transport characteristics
AVATAR_LOCAL_BLOB = "avatar.local_blob"
AVATAR_REMOTE_ACCOUNT_URL = "avatar.remote_account_url"

KNOWN_CAPABILITIES: frozenset[str] = frozenset({
    IDENTITY_NAME_HISTORY,
    IDENTITY_GROUP_TITLE,
    IDENTITY_JOIN_EVENTS,
    EMOTE_BUILTIN_FACE,
    EMOTE_MARKET_FACE,
    EMOTE_STICKER,
    MESSAGE_INTERACT,
    MESSAGE_RECALL,
    MESSAGE_FORWARD_TREE,
    MESSAGE_CARD_URL,
    SHARE_MINI_APP,
    SHARE_VIDEO_FEED,
    SHARE_ARTICLE,
    SHARE_LOCATION,
    SHARE_CONTACT_CARD,
    ACTIVITY_SOLITAIRE,
    ACTIVITY_WALLET,
    ACTIVITY_CALL,
    MEDIA_VOICE_DURATION,
    MEDIA_VIDEO_DURATION,
    MEDIA_BATCH_LOCAL_FETCH,
    AVATAR_LOCAL_BLOB,
    AVATAR_REMOTE_ACCOUNT_URL,
})


def validate_capabilities(capabilities: Iterable[str]) -> frozenset[str]:
    result = frozenset(capabilities)
    unknown = result - KNOWN_CAPABILITIES
    if unknown:
        raise ValueError("Unknown capabilities: " + ", ".join(sorted(unknown)))
    return result
