"""Capacity for separately packaged report images."""

from dataclasses import dataclass


@dataclass(frozen=True)
class MediaBudget:
    bytes: int
    files: int
    file_bytes: int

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
        )

    def fits(self, size, used, count):
        return size <= self.file_bytes and count < self.files and used + self.cost(size) <= self.bytes

    @staticmethod
    def cost(size):
        # Reserve room for ZIP entries, deflate overhead and report image references.
        return size + 256 + size // 1000
