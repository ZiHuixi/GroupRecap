"""Shared lexical-input cleaning; message records and resource counts stay intact."""
from __future__ import annotations

from collections.abc import Iterable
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

# Bracketed tokens used by inline-syntax chat clients (standard built-in faces,
# legacy/traditional/English face aliases, and non-text media placeholders).
_EXTRA_BRACKET_TOKENS = frozenset((
    # Legacy / traditional / English built-in face aliases
    "龇牙", "捂臉", "戳鼻", "冷汗", "流汗", "左哼哼", "哈欠", "吓", "西瓜", "篮球", "乒乓",
    "饭", "闪电", "刀", "足球", "瓢虫", "差劲", "爱你", "NO", "爱情", "飞吻", "怄火", "磕头",
    "回头", "跳绳", "投降", "激动", "乱舞", "献吻", "左太极", "右太极", "双喜", "鞭炮", "灯笼",
    "发财", "K歌", "购物", "邮件", "帅", "喝彩", "祈祷", "爆筋", "棒棒糖", "喝奶", "下面", "香蕉",
    "飞机", "开车", "高铁左车头", "车厢", "高铁右车头", "多云", "下雨", "钞票", "熊猫", "灯泡",
    "风车", "闹钟", "打伞", "彩球", "钻戒", "沙发", "纸巾", "药", "手枪", "青蛙", "发", "鸡",
    "旺财", "社会", "吃糖", "慶祝", "發財", "破涕為笑", "翻白眼", "讓我看看", "苦澀", "裂開",
    "Facepalm", "NosePick", "Salute", "Party", "Doge", "Awesome", "Respect", "Wow", "Sigh",
    "LetMeSee", "Broken", "Bitter", "Hurt", "Emm", "Boring", "Smile", "Grin", "Laugh", "Cry",
    "Smirk", "Blush", "Shocked", "Scowl", "Shy", "Sleep", "Puke", "Cool", "Sick", "Sweat",
    # Non-text placeholder brackets occasionally embedded in quotes / captions
    "动画表情", "表情", "图片", "语音", "视频", "链接", "文件", "位置", "名片", "转账",
    "聊天记录", "合并转发的聊天记录", "语音通话", "视频通话", "小程序", "视频号", "拍了拍",
))

_BRACKET_RE = re.compile(r"\[([^\[\]\r\n]{1,24})\]")
_CHAIN_RE = re.compile(r"\A\s*[#＃][ \t]*接龙(?=\s|[：:#＃]|$)")
_SHARE_HEADER_RE = re.compile(r"\A[ \t]*【[^】\r\n]{1,80}】")
_LINK_SCHEME_RE = re.compile(r"https?://", re.IGNORECASE)

# Layer 1: exact WeChat four-per-em-space mention (`@Nickname\u2005`, supports spaces in name).
_MENTION_EMSPACE_RE = re.compile(r"(?<![A-Za-z0-9._%+-])[@＠][^\r\n\u2005@＠]{1,40}\u2005")
# Layer 3: fallback `@所有人` or `@Handle` terminated by whitespace/punctuation/end (protects emails).
_MENTION_GENERIC_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-])[@＠](?:所有人|(?![0-9]+(?:[\s,，。！？：；!?]|$))"
    r"[^\s\u2005@＠,，。！？：；!?\[\]【】()（）/]{1,24})(?=[\s\u2005,，。！？：；!?]|$)"
)


def _known_bracket_tokens() -> frozenset[str]:
    from ...wechat.faces import _face_lookup

    names = set(_face_lookup())
    names.update(token.lower() for token in _EXTRA_BRACKET_TOKENS)
    return frozenset(names)


def is_chain(text: str) -> bool:
    return bool(text and _CHAIN_RE.match(text))


def strip_urls(text: str) -> str:
    """Remove actual URL spans, preserving ordinary words such as bilibili/source."""
    if not text:
        return ""
    # Every supported spelling must have either a scheme colon or a dot.
    if ":" not in text and "." not in text:
        return text
    return URL_RE.sub(" ", text)


def _merge_spans(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not spans:
        return []
    spans.sort()
    merged: list[tuple[int, int]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


class TextCleaner:
    """Deterministic lexical cleaner with source-span reporting for review alignment."""

    def __init__(self, *, inline_syntax: bool = False, member_names: Iterable[str] = ()):
        self.inline_syntax = bool(inline_syntax)
        self._bracket_tokens = _known_bracket_tokens() if self.inline_syntax else frozenset()
        self._member_mention_re = None
        if self.inline_syntax:
            cleaned_names = sorted(
                {
                    name.strip()
                    for name in member_names
                    if isinstance(name, str) and 1 <= len(name.strip()) <= 40
                },
                key=lambda item: (-len(item), item),
            )
            if cleaned_names:
                alternation = "|".join(re.escape(name) for name in cleaned_names)
                self._member_mention_re = re.compile(
                    r"(?<![A-Za-z0-9._%+-])[@＠](?:" + alternation + r")(?=[\s\u2005,，。！？：；!?）)】\]\r\n]|$)"
                )

    def spans(self, text: str) -> list[tuple[int, int]]:
        if not text:
            return []
        if self.inline_syntax and is_chain(text):
            return [(0, len(text))]
        found: list[tuple[int, int]] = []
        if ":" in text or "." in text:
            found.extend(match.span() for match in URL_RE.finditer(text))
        if not self.inline_syntax:
            return _merge_spans(found)
        if "[" in text:
            for match in _BRACKET_RE.finditer(text):
                if match.group(1).strip().lower() in self._bracket_tokens:
                    found.append(match.span())
        if "@" in text or "＠" in text:
            found.extend(match.span() for match in _MENTION_EMSPACE_RE.finditer(text))
            if self._member_mention_re is not None:
                found.extend(match.span() for match in self._member_mention_re.finditer(text))
            found.extend(match.span() for match in _MENTION_GENERIC_RE.finditer(text))
        if "【" in text:
            header = _SHARE_HEADER_RE.match(text)
            if header and _LINK_SCHEME_RE.search(text, header.end()):
                found.append(header.span())
        return _merge_spans(found)

    def __call__(self, text: str) -> str:
        if not text:
            return ""
        if not self.inline_syntax:
            return strip_urls(text)
        spans = self.spans(text)
        if not spans:
            return text
        if len(spans) == 1 and spans[0] == (0, len(text)):
            return ""
        parts: list[str] = []
        previous = 0
        for start, end in spans:
            parts.append(text[previous:start])
            parts.append(" ")
            previous = end
        parts.append(text[previous:])
        return "".join(parts)


def build_text_cleaner(*, inline_syntax: bool = False, member_names: Iterable[str] = ()) -> TextCleaner:
    return TextCleaner(inline_syntax=inline_syntax, member_names=member_names)
