"""Identity versions are bound to frozen facts, reusable across report scopes."""
from dataclasses import replace
from ..declare.analysis import fingerprint
from ..ingest.identity import build_identity_index
from ..infra.performance import timed


@timed('pipeline', 'identity')
def identity_index(export):
    from ..measure.artifacts import ArtifactStore
    artifacts = ArtifactStore(export.messages.path.parent / 'identity')
    wechat = export.meta.raw.get('provider') == 'wechat'
    signature = fingerprint(['identity-wechat-v2' if wechat else 'identity-v1',export.meta.raw['dataset']])
    cached = artifacts.load(signature)
    if cached and hasattr(cached[0], 'separate_unknown_senders'):
        return cached[0]
    identity = build_identity_index(export.messages,
        weighted_references=export.messages.weighted_identity_references)
    if wechat:
        identity = replace(identity, has_name_history=False, separate_unknown_senders=True,
                           merged_keys=(), renamed_nicknames=(), raw_multi_card_uins=())
    artifacts.save(signature,identity)
    return identity
