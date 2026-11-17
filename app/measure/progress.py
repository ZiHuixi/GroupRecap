"""Optional stage detail without pretending item counts measure elapsed work."""
from contextvars import ContextVar

DETAIL = ContextVar('analysis_stage_detail', default=None)


def report(message):
    callback = DETAIL.get()
    if callback:
        callback(message)
