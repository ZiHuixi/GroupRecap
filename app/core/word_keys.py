"""Lexical identity shared by input validation and word analysis."""

_ASCII_LOWER = str.maketrans('ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')


def word_key(text: str) -> str:
    """Fold ASCII letters only; leave source spelling and other scripts intact."""
    return text.translate(_ASCII_LOWER)
