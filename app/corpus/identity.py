"""Identity versions are bound to frozen facts, reusable across report scopes."""
from ..declare.analysis import fingerprint
from ..ingest.identity import build_identity_index
from ..infra.performance import timed


@timed('pipeline', 'identity')
def identity_index(export):
    from ..measure.artifacts import ArtifactStore
    artifacts = ArtifactStore(export.messages.path.parent / 'identity')
    signature = fingerprint(['identity-v1',export.meta.raw['dataset']])
    cached = artifacts.load(signature)
    if cached:
        return cached[0]
    identity = build_identity_index(export.messages,
        weighted_references=export.messages.weighted_identity_references)
    artifacts.save(signature,identity)
    return identity
