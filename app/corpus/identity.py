"""Identity versions are bound to frozen facts, reusable across report scopes."""
from dataclasses import replace
from ..declare.analysis import fingerprint
from ..ingest.identity import build_identity_index
from ..infra.performance import timed


@timed('pipeline', 'identity')
def identity_index(export):
    from .. import providers
    from ..measure.artifacts import ArtifactStore

    provider = providers.for_export(export)
    policy = provider.identity
    artifacts = ArtifactStore(export.messages.path.parent / 'identity')
    signature = fingerprint([policy.identity_cache_tag, export.meta.raw['dataset']])
    cached = artifacts.load(signature)
    if cached and hasattr(cached[0], 'separate_unknown_senders'):
        return cached[0]
    identity = build_identity_index(export.messages,
        weighted_references=export.messages.weighted_identity_references)
    if not policy.has_name_history or policy.separate_unknown_senders:
        updates = dict(has_name_history=policy.has_name_history,
                       separate_unknown_senders=policy.separate_unknown_senders)
        if not policy.has_name_history:
            updates.update(merged_keys=(), renamed_nicknames=(), raw_multi_card_uins=())
        identity = replace(identity, **updates)
    artifacts.save(signature, identity)
    return identity
