"""Case-insensitive lexical keys without rewriting source text or tokens."""
from collections import Counter, defaultdict
from ...core.word_keys import word_key


def word_labels(forms, preferred=()):
    """Use a group's common observed spelling, with stable ties and user names."""
    labels = {key: min(counts, key=lambda text: (-counts[text], text))
              for key, counts in forms.items() if counts}
    for text in sorted(preferred, reverse=True):
        key = word_key(text)
        if key in labels:
            labels[key] = text
    return labels


def fold_counts(counts):
    result = Counter()
    for text, count in counts.items():
        result[word_key(text)] += count
    return result


def observed_forms(tokens):
    forms = defaultdict(Counter)
    for token in tokens:
        forms[word_key(token)][token] += 1
    return forms
