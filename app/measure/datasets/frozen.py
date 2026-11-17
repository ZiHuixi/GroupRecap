"""Freeze aggregate tables so consumers cannot corrupt a shared metric instance."""
from collections.abc import Mapping
from types import MappingProxyType
from array import array


def freeze(value):
    # Evidence contains millions of primitive span coordinates and timestamps.
    # They are already immutable; avoid generic container/ABC checks for each.
    if type(value) in (str, int, float, bool, bytes, type(None)):
        return value
    from .pair_counts import PersonalPairs
    from .pair_storage import PairPeople, PairRows, PairSummaries
    from .source_documents import SourceDocuments
    if isinstance(value, (PersonalPairs, PairPeople, PairRows, PairSummaries, SourceDocuments)):
        return value
    from ..toolkit.meme_storage import WorkingPositions
    if isinstance(value, WorkingPositions):
        return value
    from ..artifacts import CURRENT_BUILD,PagedMapping,PagedSequence,IndexedMapping,IndexedSequence
    if isinstance(value,(PagedMapping,PagedSequence,IndexedMapping,IndexedSequence)):
        return value
    build = CURRENT_BUILD.get()
    if build and isinstance(value,Mapping) and len(value)>4096:
        store,signature = build
        return store.mapping(signature,value)
    if build and isinstance(value,(list,tuple,array)) and len(value)>4096:
        store,signature = build
        store.freeze_counter += 1
        label = 'frozen-sequence-'+str(store.freeze_counter)
        return store.rows(signature,label,(freeze(item) for item in value),force=True)
    if isinstance(value, Mapping):
        return MappingProxyType({key: freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple, array)):
        return tuple(freeze(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(value)
    return value


def freeze_pairs(items):
    """Stream a private evidence table without first allocating its whole dict."""
    from ..artifacts import CURRENT_BUILD
    build = CURRENT_BUILD.get()
    if build:
        return build[0].mapping(build[1],items)
    return dict(items)


def freeze_positions(items):
    from ..artifacts import CURRENT_BUILD
    build = CURRENT_BUILD.get()
    return build[0].positions(build[1],items) if build else dict(items)
