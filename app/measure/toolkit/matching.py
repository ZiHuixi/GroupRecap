"""Exact multi-pattern matching with one hit per pattern per message."""

from collections import deque


class PhraseMatcher:
    def __init__(self, phrases):
        self.edges = [{}]
        self.fail = [0]
        self.output = [[]]
        for phrase in sorted(set(phrases)):
            if not phrase:
                continue
            node = 0
            for char in phrase:
                if char not in self.edges[node]:
                    self.edges[node][char] = len(self.edges)
                    self.edges.append({})
                    self.fail.append(0)
                    self.output.append([])
                node = self.edges[node][char]
            self.output[node].append(phrase)
        queue = deque(self.edges[0].values())
        while queue:
            node = queue.popleft()
            for char, target in self.edges[node].items():
                queue.append(target)
                fallback = self.fail[node]
                while fallback and char not in self.edges[fallback]:
                    fallback = self.fail[fallback]
                self.fail[target] = self.edges[fallback].get(char, 0)
                self.output[target].extend(self.output[self.fail[target]])

    def matches(self, text):
        node = 0
        found = set()
        for char in text:
            while node and char not in self.edges[node]:
                node = self.fail[node]
            node = self.edges[node].get(char, 0)
            found.update(self.output[node])
        return found

    def spans(self, text):
        """Yield every overlapping literal occurrence in one pass."""
        node = 0
        for end, char in enumerate(text, 1):
            while node and char not in self.edges[node]:
                node = self.fail[node]
            node = self.edges[node].get(char, 0)
            for phrase in self.output[node]:
                yield phrase, end-len(phrase), end

    def contains(self, text):
        """Return as soon as any literal matches."""
        edges, fail, output = self.edges, self.fail, self.output
        node = 0
        for char in text:
            while node and char not in edges[node]:
                node = fail[node]
            node = edges[node].get(char, 0)
            if output[node]:
                return True
        return False
