"""Estimate capacity for standalone images and the exporter's media packs."""

from dataclasses import dataclass

from ..deliver.site import MAX_MEDIA_PACK_BYTES


@dataclass(frozen=True)
class MediaBudget:
    bytes: int
    files: int
    file_bytes: int
    pack_bytes: int = 0

    @classmethod
    def from_site(cls, info):
        files = max(0, info["fileCountLimit"] - info["fileCount"] - 1)
        file_bytes = info["fileLimit"] - 1
        if not files or info["largestFileBytes"] > file_bytes:
            return cls(0, 0, file_bytes)
        return cls(
            max(0, min(info["totalLimit"] - info["deployedBytes"],
                       info["zipLimit"] - info["zipBytes"]) - 1),
            files,
            file_bytes,
            min(file_bytes, MAX_MEDIA_PACK_BYTES),
        )

    @staticmethod
    def cost(size):
        # Reserve room for ZIP entries, deflate overhead and report image references.
        return size + 256 + size // 1000


class Allocation:
    """Track a conservative allowance for export compaction when files run short."""

    def __init__(self, budget):
        self.budget = budget
        self.count = self.bytes = self.packed = self.packable = self.pack_overhead = 0

    def add(self, size):
        budget = self.budget
        if budget is None:
            return True
        count, used = self.count + 1, self.bytes + budget.cost(size)
        packed, packable, overhead = self.packed, self.packable, self.pack_overhead
        # Base64 plus the media script's per-image entry.
        entry = (size + 2) // 3 * 4 + 128
        if entry <= budget.pack_bytes:
            packed, packable, overhead = packed + entry, packable + 1, overhead + entry - size
        if size > budget.file_bytes or used > budget.bytes:
            return False
        if count > budget.files:
            # Adjacent next-fit packs together exceed a pack's width. This
            # bounds the count regardless of the exporter's size ordering.
            packs = (2 * packed + budget.pack_bytes - 1) // budget.pack_bytes if packed > budget.pack_bytes else int(bool(packed))
            direct = count - packable
            if direct + packs > budget.files or used + overhead > budget.bytes:
                return False
        self.count, self.bytes = count, used
        self.packed, self.packable, self.pack_overhead = packed, packable, overhead
        return True
