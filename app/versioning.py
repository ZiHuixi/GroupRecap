"""Versions used by the application release tags and template manifests."""

import re

from packaging.version import Version

_NUMBER = r"(?:0|[1-9][0-9]*)"
_RELEASE_VERSION = re.compile(rf"{_NUMBER}\.{_NUMBER}\.{_NUMBER}(?:-(?:alpha|beta|rc)\.{_NUMBER})?")


def parse_release_version(value: object) -> Version | None:
    if not isinstance(value, str) or len(value) > 128 or not _RELEASE_VERSION.fullmatch(value):
        return None
    return Version(value)
