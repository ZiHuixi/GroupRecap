# -*- coding: utf-8 -*-
"""Unicode emoji cluster extraction, normalization and category lookup."""

from __future__ import annotations

from typing import Dict, List, Tuple


# ------------------------------------------------------------------ 常量

#: 会被当成「表情基字」的码点区间。与 build-payload.py 的 RANGES 逐段一致（15 段）。
RANGES: Tuple[Tuple[int, int], ...] = (
    (0x1F600, 0x1F64F),
    (0x1F300, 0x1F5FF),
    (0x1F680, 0x1F6FF),
    (0x1F1E0, 0x1F1FF),
    (0x2702, 0x27B0),
    (0x1F900, 0x1F9FF),
    (0x1FA00, 0x1FA6F),
    (0x1FA70, 0x1FAFF),
    (0x2600, 0x26FF),
    (0x2300, 0x23FF),
    (0x1F000, 0x1F02F),
    (0x1F0A0, 0x1F0FF),
    (0x1F100, 0x1F1FF),
    (0x2B00, 0x2BFF),
    (0x1F650, 0x1F67F),
)

#: 肤色修饰符（单独出现不算表情，归一化时剥掉）。
SKIN = frozenset(range(0x1F3FB, 0x1F400))
#: 区域指示符（两个一组是国旗）。
REGIONAL = frozenset(range(0x1F1E6, 0x1F200))
#: 变体选择符。**不含** 0x20E3（那是键帽的组合符，含进去会把 1️⃣ 削成 "1"）。
VS = frozenset({0xFE0E, 0xFE0F})
#: 键帽组合符。
KEYCAP = 0x20E3
#: 实测在本机渲染成黑白字形、或根本不是彩色表情的「伪表情」。
BW = frozenset("✓✗✘☐☑☒✧⌒❛❜♫♪♩♬※→←↑↓↔")
#: 国旗开关。Windows 不画国旗，所以默认不算表情（与参考实现一致）。
FLAG_OK = False

#: 归一化时要剥掉的不可见修饰符。
_INVISIBLE = SKIN | VS

#: symbol 类（这些区段里的基字算「符号」而不是「表情」，仅作 kind 标注）。
_SYMBOL_RANGES: Tuple[Tuple[int, int], ...] = (
    (0x2600, 0x27BF),
    (0x2300, 0x23FF),
    (0x2B00, 0x2BFF),
)


def _build_base() -> frozenset:
    """RANGES 展开成码点集合，并剔掉肤色与变体选择符（= is_emoji_base 的语义）。

    参考实现是 `any(a <= c <= b for a,b in RANGES)`（15 次比较/字符）；换成集合
    查询之后，7.4 万条语料的单遍扫描才可能压进 1 秒以内。
    """

    codes: set = set()
    for low, high in RANGES:
        codes.update(range(low, high + 1))
    codes -= SKIN
    codes -= VS
    return frozenset(codes)


#: 表情基字的码点集合（O(1) 查询）。
EMOJI_BASE = _build_base()

#: 情绪分类。键序 = 优先级（先哭后笑…），值是按字面归类的字形串（宁窄不宽）。
#: 与参考实现逐字符一致：多字形的项（`❤️` / `✌️` / `🖐️`）在归一化剥掉 VS 之后
#: 仍能命中，因为 `in` 是子串判定。
CAT: Dict[str, str] = {
    "哭": "😭😢😿🥺😹😭😖😣😞😔😟😥😦😧😨😩😪😫😰😱😲😳🥹🤧",
    "笑": "😂🤣😄😃😀😁😆😊☺🙂😉😌🤪🤩😝😜🤗",
    "怒": "😡😠👿😤🤬😾😡💢🗯",
    "惊": "😱😨😰🙀😲😮😯😳🤯😵",
    "爱": "❤️🧡💛💚💙💜🖤🤍💔💕💞💓💗💖🥰😍😘💘❣",
    "赞": "👍👏🙌🙏💪🤝🫡👌✌️🤞🖐️✋☝️👆👇👉👈🤙🫲🤟",
    "食": "🍺🍻🍅🍊🍭🍛🥤🍜🍚🍖🍗🍕🍔🍟🍰🎂🍉🍇🍓🍑🍒🥭🍍🥥🥝🍇🧋☕🍵🥃🍷",
    "兽": "🐔🐮🐷🐇🐹🐯🦌🐸🐼🐨🐵🐶🐱🐺🦊🐻🐷🐗🐴🦄🐍🦋🐝🐟🐠🦐🦀",
    "物": "🌪🌫🌞🌙⭐✨💫🔥💧❄️🌈☀️🌊🍃🌺🌸🌹🌻",
}

#: 九类 + 「杂」（不在九类里的）。输出 `cats` / `catTop` 永远按这个顺序给全键。
CAT_ORDER: Tuple[str, ...] = ("哭", "笑", "怒", "惊", "爱", "赞", "食", "兽", "物", "杂")

# ------------------------------------------------------------------ 切簇


def is_emoji_base(char: str) -> bool:
    """这个字符能不能当表情簇的起点（肤色 / 变体选择符不算）。"""

    return ord(char) in EMOJI_BASE


def clusters(text: str) -> List[Tuple[str, str]]:
    """把一段正文切成表情簇，返回 `[(cluster, kind)]`。

    kind ∈ `emoji` / `symbol` / `flag` / `keycap`，与参考实现逐分支一致：

    * 区域指示符两两成国旗（奇数尾巴单独一个 flag）；
    * 键帽 `1️⃣` / `#️⃣` 只有「数字或 #/* 紧跟 0x20E3（中间可夹一个 FE0F）」才算；
    * 基字后面跟着的变体选择符 / 肤色会被吞进同一个簇，`ZWJ + 基字` 也继续吞
      （家庭 / 职业这类组合表情靠这条）。

    不是表情的字符原样跳过（它们不进结果，也不影响后面的切分）。
    """

    out: List[Tuple[str, str]] = []
    if not text:
        return out
    base = EMOJI_BASE
    length = len(text)
    index = 0
    while index < length:
        char = text[index]
        code = ord(char)
        if code in REGIONAL:
            stop = index
            while stop < length and ord(text[stop]) in REGIONAL:
                stop += 1
            run = text[index:stop]
            for step in range(0, len(run) - 1, 2):
                out.append((run[step:step + 2], "flag"))
            if len(run) % 2:
                out.append((run[-1], "flag"))
            index = stop
            continue
        if code not in base:
            if char in "0123456789#*" and index + 1 < length:
                nxt = ord(text[index + 1])
                if nxt == KEYCAP or (
                    nxt == 0xFE0F and index + 2 < length and ord(text[index + 2]) == KEYCAP
                ):
                    stop = index + 1
                    if ord(text[stop]) == 0xFE0F:
                        stop += 1
                    if stop < length and ord(text[stop]) == KEYCAP:
                        out.append((text[index:stop + 1], "keycap"))
                        index = stop + 1
                        continue
            index += 1
            continue
        stop = index + 1
        kind = "emoji"
        for low, high in _SYMBOL_RANGES:
            if low <= code <= high:
                kind = "symbol"
                break
        while stop < length:
            nxt = ord(text[stop])
            if nxt in VS or nxt in SKIN:
                stop += 1
                continue
            if nxt == 0x200D and stop + 1 < length and ord(text[stop + 1]) in base:
                stop += 2
                continue
            break
        out.append((text[index:stop], kind))
        index = stop
    return out


def norm(cluster: str) -> str:
    """剥掉肤色与变体选择符；剥空了就返回原簇（不制造空串）。"""

    stripped = "".join(char for char in cluster if ord(char) not in _INVISIBLE)
    return stripped or cluster


def cat_of(glyph: str) -> str:
    """字形 -> 九类之一，认不出就是「杂」。多字形项按首字符兜底（❤️ → 爱）。"""

    for name, chars in CAT.items():
        if glyph in chars or (len(glyph) > 1 and glyph[0] in chars):
            return name
    return "杂"
