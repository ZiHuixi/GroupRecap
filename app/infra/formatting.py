"""Formatting shared by stored analysis facts and report views."""


def human_bytes(value: float, digits: int = 1) -> str:
    """Format byte counts using the report's existing 1024-based units."""
    if abs(value) < 1024:
        return f"{int(value)} B"
    size = float(value)
    for unit in ("KB", "MB", "GB", "TB", "PB", "EB"):
        size /= 1024
        if abs(size) < 1024 or unit == "EB":
            return f"{size:.{digits}f} {unit}"
