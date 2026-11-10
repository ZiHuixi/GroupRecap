# -*- coding: utf-8 -*-
"""表情维度测试：切簇边界、分类、整块产出与隐私裁剪。

守护的是 docs/EMOJI-PAYLOAD.md 那份契约：字段名、数组长度、判据阈值。
所有数据都是合成消息，绝不读 exports/ 下的真实导出。

性能口径不在这里断言（机器快慢差太多），但有一条「不是 O(n^2)」的粗筛：
用 5,000 条消息跑一遍，只要求它在秒级完成。
"""

from __future__ import annotations

from typing import Any, Dict, List

import pytest

from app.measure.toolkit.emoji import (
    BW,
    CAT_ORDER,
    FLAG_OK,
    cat_of,
    clusters,
    norm,
)
from app.ingest.filters import apply_filters
from tests._helpers import build, msg, text_element, user

# --------------------------------------------------------------- 切簇边界


def test_clusters_keeps_zwj_family_as_one_cluster() -> None:
    """家庭这类 ZWJ 组合表情必须整簇切出来，不能被拆成四个单人。"""

    text = "\U0001F468\u200D\U0001F469\u200D\U0001F467"
    out = clusters(text)
    assert out == [(text, "emoji")]


def test_clusters_swallows_skin_tone_and_variant_selector() -> None:
    """肤色修饰符与 VS16 属于同一个簇，归一化时才剥。"""

    assert clusters("\U0001F44D\U0001F3FD") == [("\U0001F44D\U0001F3FD", "emoji")]
    assert norm("\U0001F44D\U0001F3FD") == "\U0001F44D"
    #: 剥干净就返回原簇，不制造空串
    assert norm("\uFE0F") == "\uFE0F"
    assert clusters("\u2764\uFE0F") == [("\u2764\uFE0F", "symbol")]
    assert norm("\u2764\uFE0F") == "\u2764"


def test_clusters_recognizes_keycap_only_with_combining_mark() -> None:
    """键帽是「数字/#/* + 0x20E3」，裸数字不算。"""

    assert clusters("1\uFE0F\u20E3") == [("1\uFE0F\u20E3", "keycap")]
    assert clusters("1\u20E3") == [("1\u20E3", "keycap")]
    assert clusters("1") == []
    #: 0x20E3 不能进 VS 集合，否则 1️⃣ 会被削成 "1"
    assert norm("1\uFE0F\u20E3") == "1\u20E3"


def test_clusters_pairs_regional_indicators_into_flags() -> None:
    """两个区域指示符成一面旗；奇数尾巴单独算一个 flag。"""

    assert clusters("\U0001F1E8\U0001F1F3") == [("\U0001F1E8\U0001F1F3", "flag")]
    assert clusters("\U0001F1E8\U0001F1F3\U0001F1E8") == [
        ("\U0001F1E8\U0001F1F3", "flag"),
        ("\U0001F1E8", "flag"),
    ]
    #: FLAG_OK=False 是 Windows 不画国旗的既定取舍
    assert FLAG_OK is False


def test_clusters_ignores_plain_text() -> None:
    assert clusters("") == []
    assert clusters("今天天气不错") == []
    assert clusters("\u00A9") == []  # © 不在任何 RANGES


def test_bw_blacklist_is_a_string_set() -> None:
    """黑白字形黑名单：本机渲染成单色或根本不是彩色表情的那些。"""

    assert "✓" in BW and "♪" in BW and "→" in BW
    assert "😭" not in BW


# --------------------------------------------------------------- 分类


@pytest.mark.parametrize(
    "glyph, expected",
    [
        ("\U0001F62D", "哭"),   # 😭
        ("\U0001F602", "笑"),   # 😂
        ("\U0001F621", "怒"),   # 😡
        ("\U0001F92F", "惊"),   # 🤯（😱/😨 同时也在「哭」里，按优先级先归哭）
        ("\u2764", "爱"),       # ❤（剥掉 VS 之后）
        ("\U0001F44D", "赞"),   # 👍
        ("\U0001F37A", "食"),   # 🍺
        ("\U0001F414", "兽"),   # 🐔
        ("\U0001F308", "物"),   # 🌈
        ("\u2705", "杂"),       # ✅ 不在九类里
    ],
)
def test_cat_of_maps_glyphs_to_nine_categories(glyph: str, expected: str) -> None:
    assert cat_of(glyph) == expected


def test_cat_order_covers_nine_categories_plus_misc() -> None:
    """cats / catTop 永远给全 10 个键（九类 + 杂），前端不用判 undefined。"""

    assert CAT_ORDER == ("哭", "笑", "怒", "惊", "爱", "赞", "食", "兽", "物", "杂")
