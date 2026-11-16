"""Private, revisioned group history. Ordinary queries never decode raw records."""

from .store import Corpus, Dataset

__all__ = ['Corpus', 'Dataset']
