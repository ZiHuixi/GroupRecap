"""Preprocessing DAG declarations and per-item dependency closure."""
from dataclasses import dataclass
from types import MappingProxyType

from .source_data import SOURCE_DATA


@dataclass(frozen=True, slots=True)
class SourceDecl:
    id: str
    sources: tuple[str, ...] = ()
    params: tuple[str, ...] = ()
    computeRevision: int = 1


SOURCES = MappingProxyType({name: SourceDecl(name, parents, keys, computeRevision={"messages": 4, "message_facts": 3, "member_facts": 2, "temporal": 4, "meme_facts": 6, "short_meme_facts": 3, "word_freq": 4, "language_facts": 4, "relation_facts": 2, "event_facts": 2, "message_gaps": 2, "baseline_segmenter": 2, "known_words": 2, "texts": 2, "clean_corpus": 2, "resource_facts": 3, "memes": 13, "short_memes": 14, "numerics": 2, "word_pairs": 2, "repeats": 3, "repeat_facts": 2, "report_facts": 2, "words": 2}.get(name, 1))
                            for name, parents, keys in SOURCE_DATA})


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


def effective_keys(item):
    keys = list(item.params)
    for name in source_order(item.sources):
        keys.extend(SOURCES[name].params)
    return tuple(dict.fromkeys(keys))


# Invalid declarations fail before a background job starts.
source_order(SOURCES)
