"""Preprocessing DAG declarations and per-item dependency closure."""
from dataclasses import dataclass
from types import MappingProxyType

from .source_data import SOURCE_DATA, WORD_DISCOVERY_PARAMS


@dataclass(frozen=True, slots=True)
class SourceDecl:
    id: str
    sources: tuple[str, ...] = ()
    params: tuple[str, ...] = ()
    computeRevision: int = 1


SOURCES = MappingProxyType({name: SourceDecl(name, parents, keys, computeRevision={"messages": 5, "message_facts": 9, "member_facts": 5, "temporal": 9, "meme_facts": 17, "short_meme_facts": 3, "word_freq": 9, "language_facts": 9, "relation_facts": 6, "event_facts": 3, "message_gaps": 3, "baseline_segmenter": 2, "known_words": 2, "texts": 2, "clean_corpus": 6, "resource_facts": 4, "emote_facts": 3, "memes": 17, "short_memes": 17, "numerics": 2, "word_pairs": 2, "repeats": 3, "repeat_facts": 2, "report_facts": 5, "words": 3}.get(name, 1))
                            for name, parents, keys in SOURCE_DATA})


WORD_ASSIGNMENT_PARAMS = (*SOURCES['known_words'].params, *WORD_DISCOVERY_PARAMS)


def source_order(names):
    result, visiting, visited = [], set(), set()

    def visit(name):
        if name in visiting:
            raise ValueError("Cyclic source dependency: " + name)
        if name in visited:
            return
        if name not in SOURCES:
            raise ValueError("Unknown data source: " + name)
        visiting.add(name)
        for parent in SOURCES[name].sources:
            visit(parent)
        visiting.remove(name)
        visited.add(name)
        result.append(name)

    for name in names:
        visit(name)
    return tuple(result)


def shares_word_assignment(item):
    return 'word_freq' in source_order(item.sources)


def effective_keys(item):
    keys = list(item.params)
    for name in source_order(item.sources):
        keys.extend(SOURCES[name].params)
    return tuple(dict.fromkeys(keys))


# Invalid declarations fail before a background job starts.
source_order(SOURCES)
