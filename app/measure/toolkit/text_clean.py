"""Shared lexical-input cleaning; message records and resource counts stay intact."""
from __future__ import annotations

import re

# URL bodies stop at CJK punctuation/text rather than swallowing a sentence
# pasted directly after a link. Bare domains cover b23.tv/bilibili.com shares.
_BODY = r"[^\s<>\[\]{}\\\"'，。！？；：（）【】\u3400-\u9fff]+"
URL_RE = re.compile(
    r"(?:https?://|ftp://|www\.)" + _BODY
    + r"|(?<![A-Za-z0-9_@.-])(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+"
      r"(?:com|cn|net|org|tv|io|me|co|cc|xyz|top|app|dev|info|edu|gov|uk|jp|de|ru|gg|link)"
      r"(?![A-Za-z0-9_-])(?::[0-9]{1,5})?(?:[/?#]" + _BODY + r")?",
    re.IGNORECASE,
)


def strip_urls(text: str) -> str:
    """Remove actual URL spans, preserving ordinary words such as bilibili/source."""
    if not text:
        return ""
    # Every supported spelling must have either a scheme colon or a dot.
    if ':' not in text and '.' not in text:
        return text
    return URL_RE.sub(" ", text)
