"""Exact containment queries over the owners already admitted for one text."""

from bisect import bisect_right


class LiteralCoverage:
    """Containment by the sorted, equal-length occurrences of one literal."""
    __slots__ = ('owner', 'spans')

    def __init__(self, owner, spans):
        self.owner = (owner,)
        self.spans = spans

    def matching(self, start, end):
        return self.owner if self.covers(start, end) else ()

    def covers(self, start, end):
        index = bisect_right(self.spans, (start, float('inf'))) - 1
        return index >= 0 and end <= self.spans[index][1]


class SpanEnvelope:
    """Answer boolean containment using only the undominated intervals."""
    __slots__ = ('starts', 'ends')

    def __init__(self, intervals):
        self.starts, self.ends = [], []
        for start, end in sorted(intervals, key=lambda interval: (interval[0], -interval[1])):
            if not self.ends or end > self.ends[-1]:
                self.starts.append(start)
                self.ends.append(end)

    def covers(self, start, end):
        index = bisect_right(self.starts, start) - 1
        return index >= 0 and end <= self.ends[index]


def _priority_tree(points):
    """Balance by start, keeping the largest end at each subtree root."""
    if not points:
        return None
    lowest_start = points[0][0]
    pivot_index = max(range(len(points)), key=lambda i: points[i][1])
    pivot = points.pop(pivot_index)
    middle = len(points) // 2
    return lowest_start, pivot, _priority_tree(points[:middle]), _priority_tree(points[middle:])


class OwnerCoverage:
    """Report containing intervals in O(log R + K) for dense owner sets.

    R is the number of intervals on this text and K the number containing
    the query. The tree is built once for a cached row, and is discarded
    when admitting a new owner invalidates that row. Small rows scan directly.
    """
    __slots__ = ('intervals', '_tree')
    _INDEX_MIN = 32

    def __init__(self, intervals):
        self.intervals = intervals
        self._tree = None

    def __bool__(self):
        return bool(self.intervals)

    def matching(self, start, end):
        if len(self.intervals) < self._INDEX_MIN:
            return {owner for left, right, owner in self.intervals if left <= start and end <= right}
        return set(self._indexed_matches(start, end))

    def _indexed_matches(self, start, end):
        if self._tree is None:
            self._tree = _priority_tree(sorted(self.intervals, key=lambda row: row[0]))
        stack = [self._tree]
        while stack:
            min_start, (left, right, owner), before, after = stack.pop()
            if min_start > start or right < end:
                continue
            if left <= start:
                yield owner
            if after is not None:
                stack.append(after)
            if before is not None:
                stack.append(before)

    def covers(self, start, end):
        if len(self.intervals) < self._INDEX_MIN:
            return any(left <= start and end <= right for left, right, _ in self.intervals)
        return any(True for _ in self._indexed_matches(start, end))


EMPTY_COVERAGE = OwnerCoverage(())
