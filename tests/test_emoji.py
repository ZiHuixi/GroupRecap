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

from app.core.emoji import (
    BW,
    CAT_ORDER,
    EmojiOptions,
    FLAG_OK,
    WEEK_NAMES,
    cat_of,
    clusters,
    mine_emoji,
    norm,
)
from app.ingest.filters import apply_filters
from app.ingest.privacy import PrivacyPolicy, apply_privacy, assert_clean
from tests._helpers import build, msg, text_element, user

SHANGHAI = 8 * 3600
DAY_MS = 86_400_000


def _ms(local: str) -> int:
    """'2026-10-27 23:30' [+08] -> 毫秒时间戳（与 ingest 的口径一致）。"""

    from datetime import datetime, timedelta, timezone

    naive = datetime.strptime(local, "%Y-%m-%d %H:%M")
    return int(naive.replace(tzinfo=timezone(timedelta(hours=8))).timestamp() * 1000)


def _messages(rows: List[Dict[str, Any]]) -> Any:
    """[{text, ts, uin, name}] -> (kept, identity)。"""

    raw = [
        msg(
            msg_id="m%d" % index,
            seq=index,
            ts=row["ts"],
            sender=user(str(row["uin"]), str(row["name"])),
            elements=[text_element(row["text"])],
        )
        for index, row in enumerate(rows)
    ]
    normalized, identity = build(raw)
    kept, _stats = apply_filters(normalized, identity)
    return kept, identity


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


# --------------------------------------------------------------- 空输入


def test_mine_emoji_returns_none_without_any_emoji() -> None:
    """一条表情都没有时必须返回 None（不是空 dict）—— 顶层干脆不写这个键。"""

    assert mine_emoji([], None) is None  # type: ignore[arg-type]
    kept, identity = _messages(
        [
            {"text": "今天天气不错", "ts": _ms("2026-10-27 14:00"), "uin": 10001, "name": "甲"},
        ]
    )
    assert mine_emoji(kept, identity) is None


def test_mine_emoji_drops_flags_and_black_white_glyphs() -> None:
    """国旗与黑白字形都不算表情，只剩它们时整块还是 None。"""

    kept, identity = _messages(
        [
            {"text": "\U0001F1E8\U0001F1F3", "ts": _ms("2026-10-27 14:00"), "uin": 10001, "name": "甲"},
            {"text": "\u2713", "ts": _ms("2026-10-27 14:01"), "uin": 10001, "name": "甲"},
        ]
    )
    assert mine_emoji(kept, identity) is None


# --------------------------------------------------------------- 整块形状


def _payload(rows: List[Dict[str, Any]], **kwargs) -> Dict[str, Any]:
    kept, identity = _messages(rows)
    payload = mine_emoji(kept, identity, **kwargs)
    assert payload is not None
    return payload


def test_payload_has_every_contract_key() -> None:
    """契约的 22 个顶层键一个不少（docs/EMOJI-PAYLOAD.md）。"""

    payload = _payload(
        [
            {"text": "\U0001F62D", "ts": _ms("2026-10-27 14:00"), "uin": 10001, "name": "甲"},
        ]
    )
    assert set(payload) == {
        "overview", "byHour", "byMonth", "byWeek", "monthMsgs", "monthEmoji",
        "heat", "hTop", "mTop", "wTop", "weekNames", "cats", "catTop",
        "multi", "bare", "solo", "contagion", "champion", "ribbon",
        "people", "flat", "extremes",
    }
    assert set(payload["overview"]) == {"occ", "msgs", "pct", "distinct", "people", "all"}
    assert payload["weekNames"] == list(WEEK_NAMES)
    assert set(payload["cats"]) == set(CAT_ORDER)
    assert set(payload["catTop"]) == set(CAT_ORDER)
    assert len(payload["byHour"]) == 24
    assert len(payload["byMonth"]) == 12
    assert len(payload["byWeek"]) == 7
    assert len(payload["heat"]) == 7 and all(len(row) == 24 for row in payload["heat"])
    assert len(payload["hTop"]) == 24
    assert len(payload["mTop"]) == 12
    assert len(payload["wTop"]) == 7


def test_overview_counts_are_consistent() -> None:
    rows = [
        {"text": "\U0001F62D\U0001F62D", "ts": _ms("2026-10-27 14:00"), "uin": 10001, "name": "甲"},
        {"text": "\U0001F62D", "ts": _ms("2026-10-28 14:00"), "uin": 10002, "name": "乙"},
        {"text": "没表情", "ts": _ms("2026-10-28 15:00"), "uin": 10002, "name": "乙"},
    ]
    payload = _payload(rows)
    overview = payload["overview"]
    assert overview["occ"] == 3
    assert overview["msgs"] == 2
    assert overview["distinct"] == 1
    assert overview["people"] == 2
    assert overview["pct"] == pytest.approx(round(2 / 3 * 100, 2))
    assert overview["all"][0] == ["\U0001F62D", 3, 2]


def test_ribbon_arrays_are_equal_length() -> None:
    """丝带三个数组必须等长（模板按长度画，对不上就整块跳过）。"""

    rows = [
        {"text": "\U0001F62D", "ts": _ms("2026-10-27 14:00"), "uin": 10001, "name": "甲"},
        {"text": "没表情", "ts": _ms("2026-10-28 14:00"), "uin": 10002, "name": "乙"},
        {"text": "\U0001F602", "ts": _ms("2026-10-29 14:00"), "uin": 10001, "name": "甲"},
    ]
    payload = _payload(
        rows,
        start_ms=_ms("2026-10-27 00:00"),
        end_ms=_ms("2026-10-29 23:59"),
    )
    ribbon = payload["ribbon"]
    assert len(ribbon["day"]) == len(ribbon["msgs"]) == len(ribbon["density"]) == 3
    assert ribbon["day"] == [1, 0, 1]
    #: 中间那天只有一条没表情的消息 -> 密度 0，不是缺失
    assert ribbon["msgs"] == [1, 1, 1]
    assert ribbon["density"] == [100.0, 0.0, 100.0]


def test_champion_is_the_most_used_glyph() -> None:
    rows = [
        {"text": "\U0001F62D", "ts": _ms("2026-10-27 14:00"), "uin": 10001, "name": "甲"},
        {"text": "\U0001F62D", "ts": _ms("2026-10-27 14:05"), "uin": 10002, "name": "乙"},
        {"text": "\U0001F602", "ts": _ms("2026-10-27 14:10"), "uin": 10002, "name": "乙"},
    ]
    payload = _payload(rows)
    champion = payload["champion"]
    assert champion["e"] == "\U0001F62D"
    assert champion["n"] == 2
    assert champion["p"] == 2
    assert len(champion["series"]) == len(payload["ribbon"]["day"])
    #: 同分时按名字排（参考实现从 set 里取，顺序随 PYTHONHASHSEED 变，这里改成确定的）
    assert {row["name"] for row in champion["users"]} == {"甲", "乙"}
    assert all(row["n"] == 1 for row in champion["users"])


# --------------------------------------------------------------- 传染链


def test_contagion_requires_another_person_within_window() -> None:
    """判据：同一表情上一次是**别人**发的，且间隔 <= 120 秒；同一对要重复才上榜。"""

    base = _ms("2026-10-27 20:00")
    rows = [
        {"text": "\U0001F62D", "ts": base, "uin": 10001, "name": "甲"},
        {"text": "\U0001F62D", "ts": base + 10_000, "uin": 10002, "name": "乙"},
        {"text": "\U0001F62D", "ts": base + 20_000, "uin": 10001, "name": "甲"},
        {"text": "\U0001F62D", "ts": base + 30_000, "uin": 10002, "name": "乙"},
    ]
    payload = _payload(rows)
    row = payload["contagion"][0]
    assert row["e"] == "\U0001F62D"
    assert (row["from"], row["to"]) == ("甲", "乙")
    assert row["n"] == 2


def test_contagion_ignores_same_person_and_slow_gaps() -> None:
    """自己接自己不算传染；超过 120 秒也不算。"""

    base = _ms("2026-10-27 20:00")
    rows = [
        {"text": "\U0001F62D", "ts": base, "uin": 10001, "name": "甲"},
        {"text": "\U0001F62D", "ts": base + 5_000, "uin": 10001, "name": "甲"},
        {"text": "\U0001F62D", "ts": base + 10_000, "uin": 10002, "name": "乙"},
        {"text": "\U0001F62D", "ts": base + 10_000 + 130_000, "uin": 10001, "name": "甲"},
        {"text": "\U0001F62D", "ts": base + 10_000 + 260_000, "uin": 10002, "name": "乙"},
    ]
    payload = _payload(rows)
    assert payload["contagion"] == []


def test_contagion_window_is_configurable() -> None:
    """把窗口调到 180 秒，原本被判太慢的那一对就进来了。"""

    base = _ms("2026-10-27 20:00")
    rows = [
        {"text": "\U0001F62D", "ts": base, "uin": 10001, "name": "甲"},
        {"text": "\U0001F62D", "ts": base + 130_000, "uin": 10002, "name": "乙"},
        {"text": "\U0001F62D", "ts": base + 140_000, "uin": 10001, "name": "甲"},
        {"text": "\U0001F62D", "ts": base + 270_000, "uin": 10002, "name": "乙"},
    ]
    kept, identity = _messages(rows)
    payload = mine_emoji(
        kept, identity, options=EmojiOptions(contagion_window_seconds=180.0)
    )
    assert payload is not None
    assert payload["contagion"][0]["n"] == 2


# --------------------------------------------------------------- 人格四维


def test_persona_four_dimensions_use_their_thresholds() -> None:
    """dense=msgShare>=中位数、single=share>=45、night=night>=45、emo=面类占比>=50%。"""

    night_ts = _ms("2026-10-27 23:00")
    day_ts = _ms("2026-10-27 12:00")
    rows = [
        # 只用 😭、全在深夜、每条都有表情 -> 四维全 True（除了 dense 看中位数）
        {"text": "\U0001F62D", "ts": night_ts, "uin": 10001, "name": "夜哭"},
        {"text": "\U0001F62D", "ts": night_ts + 1000, "uin": 10001, "name": "夜哭"},
        {"text": "\U0001F62D", "ts": night_ts + 2000, "uin": 10001, "name": "夜哭"},
        # 只用 🍺、全在白天、发言多但一半没表情
        {"text": "\U0001F37A", "ts": day_ts, "uin": 10002, "name": "白天喝"},
        {"text": "没表情", "ts": day_ts + 1000, "uin": 10002, "name": "白天喝"},
        {"text": "没表情", "ts": day_ts + 2000, "uin": 10002, "name": "白天喝"},
    ]
    payload = _payload(rows)
    people = {row["name"]: row for row in payload["people"]}
    assert set(people["夜哭"]["persona"]) == {"dense", "single", "night", "emo"}
    assert people["夜哭"]["share"] == 100.0
    assert people["夜哭"]["msgShare"] == 100.0
    assert people["夜哭"]["night"] == 100.0
    assert people["夜哭"]["persona"]["single"] is True
    assert people["夜哭"]["persona"]["night"] is True
    assert people["夜哭"]["persona"]["emo"] is True

    #: 白天喝：share=100 仍 >=45（只有一种表情），但 night=0、emo=0（🍺 属「食」）
    assert people["白天喝"]["night"] == 0.0
    assert people["白天喝"]["persona"]["night"] is False
    assert people["白天喝"]["persona"]["emo"] is False


def test_persona_is_only_computed_for_first_people() -> None:
    """只有前 persona_top 个人带 persona 键，其余人不带（省体积）。"""

    rows = [
        {"text": "\U0001F62D", "ts": _ms("2026-10-27 14:00") + index, "uin": 20000 + index, "name": "人%d" % index}
        for index in range(30)
    ]
    kept, identity = _messages(rows)
    payload = mine_emoji(kept, identity, options=EmojiOptions(persona_top=3))
    assert payload is not None
    with_persona = [row for row in payload["people"] if "persona" in row]
    assert len(with_persona) == 3


# --------------------------------------------------------------- 隐私裁剪


def _emoji_report() -> Dict[str, Any]:
    """一份带 emoji 块的最小报告（人名全在契约列出的那些位置）。"""

    return {
        "meta": {"group_name": "测试群", "group_id": "123456"},
        "senders": [
            {
                "key": "uin:10001",
                "uin": "10001",
                "name": "甲",
                "aliases": ["甲某"],
                "group_cards": [],
                "nicknames": [],
                "remarks": [],
                "message_count": 20,
            },
            {
                "key": "uin:10002",
                "uin": "10002",
                "name": "乙",
                "aliases": [],
                "group_cards": [],
                "nicknames": [],
                "remarks": [],
                "message_count": 10,
            },
        ],
        "avatars": {},
        "emoji": {
            "overview": {"occ": 5, "msgs": 3, "pct": 50.0, "distinct": 2, "people": 2, "all": []},
            "cats": {},
            "multi": {
                "repeatTop": [["\U0001F62D\U0001F62D", 2, [["甲", 1], ["乙", 1]]]],
                "mixTop": [["\U0001F62D\U0001F602", 1, [["乙", 1]]]],
                "peopleTop": [["甲", 3]],
                "repeatPeople": [["甲", 2]],
                "mixPeople": [["乙", 1]],
            },
            "bare": {"total": 2, "people": 1, "items": [], "top": [["甲", 2]]},
            "solo": {
                "solo": [{"e": "\U0001F602", "n": 1, "who": "乙"}],
                "soloCount": 1,
                "onceCount": 0,
                "once": [],
                "fresh": [],
            },
            "contagion": [{"e": "\U0001F62D", "from": "甲", "to": "乙", "n": 2}],
            "champion": {
                "e": "\U0001F62D",
                "n": 3,
                "p": 2,
                "first": "10-27",
                "last": "10-28",
                "users": [{"name": "甲", "n": 2}, {"name": "乙", "n": 1}],
                "series": [1, 2],
                "perDay": 1.5,
                "every": 3,
            },
            "people": [
                {"name": "甲", "uin": "10001", "n": 3, "top": [], "share": 100.0, "msgShare": 100.0, "night": 0.0},
                {"name": "乙", "uin": "10002", "n": 2, "top": [], "share": 50.0, "msgShare": 50.0, "night": 0.0},
            ],
            "flat": [{"name": "甲", "msgs": 3, "emoji": 3, "pct": 100.0}],
            "extremes": {
                "latest": {"t": "10-28 14:00", "who": "乙", "e": "\U0001F62D", "text": "…"},
                "peakDay": {"d": "10-27", "n": 2},
                "streak": 2,
                "quiet": {"n": 0},
            },
        },
    }


def test_privacy_replaces_every_emoji_name() -> None:
    """hide_uin 档把契约列出的 12 类人名全换成假名，people[].uin 清空。"""

    policy = PrivacyPolicy.from_mode("share")
    out, _stats = apply_privacy(_emoji_report(), policy)
    emoji = out["emoji"]

    assert emoji["people"][0]["name"] == "群友01"
    assert emoji["people"][1]["name"] == "群友02"
    assert emoji["people"][0]["uin"] == ""
    assert emoji["multi"]["repeatTop"][0][2][0][0] == "群友01"
    assert emoji["multi"]["repeatTop"][0][2][1][0] == "群友02"
    assert emoji["multi"]["mixTop"][0][2][0][0] == "群友02"
    assert emoji["multi"]["peopleTop"][0][0] == "群友01"
    assert emoji["multi"]["repeatPeople"][0][0] == "群友01"
    assert emoji["multi"]["mixPeople"][0][0] == "群友02"
    assert emoji["bare"]["top"][0][0] == "群友01"
    assert emoji["solo"]["solo"][0]["who"] == "群友02"
    assert emoji["contagion"][0]["from"] == "群友01"
    assert emoji["contagion"][0]["to"] == "群友02"
    assert [row["name"] for row in emoji["champion"]["users"]] == ["群友01", "群友02"]
    assert emoji["extremes"]["latest"]["who"] == "群友02"
    #: flat 不在契约清单里，但同样是**人名**（表情浓度榜）：隐私只能收窄不能放宽，
    #: 所以一并换掉，否则分享档里「谁最爱发表情」还是真名。
    assert emoji["flat"][0]["name"] == "群友01"


def test_privacy_keeps_emoji_names_in_private_mode() -> None:
    """private 档什么都不动：自己看的报告不该满屏「群友 07」。"""

    out, _stats = apply_privacy(_emoji_report(), PrivacyPolicy.from_mode("private"))
    assert out["emoji"]["people"][0]["name"] == "甲"
    assert out["emoji"]["people"][0]["uin"] == "10001"


def test_assert_clean_flags_leaked_emoji_names_and_uin() -> None:
    """自检要能抓到没裁干净的表情块。"""

    policy = PrivacyPolicy.from_mode("share")
    problems = assert_clean(_emoji_report(), policy)
    assert any("emoji.people[].uin" in p for p in problems)

    clean, _stats = apply_privacy(_emoji_report(), policy)
    assert assert_clean(clean, policy) == []


def test_privacy_tolerates_report_without_emoji() -> None:
    """没算表情的报告（顶层没有这个键）照样能裁。"""

    report = _emoji_report()
    report.pop("emoji")
    out, _stats = apply_privacy(report, PrivacyPolicy.from_mode("share"))
    assert "emoji" not in out
    assert assert_clean(out, PrivacyPolicy.from_mode("share")) == []


# --------------------------------------------------------------- 规模粗筛


def test_mine_emoji_is_not_quadratic() -> None:
    """5,000 条消息跑一遍必须在秒级完成 —— 只防 O(n^2) 回退，不断言具体秒数。"""

    import time

    base = _ms("2026-10-27 00:00")
    rows = [
        {
            "text": ("\U0001F62D" if index % 3 else "随便聊聊") + str(index),
            "ts": base + index * 60_000,
            "uin": 10000 + (index % 40),
            "name": "人%d" % (index % 40),
        }
        for index in range(5_000)
    ]
    kept, identity = _messages(rows)
    started = time.perf_counter()
    payload = mine_emoji(kept, identity)
    elapsed = time.perf_counter() - started
    assert payload is not None
    assert elapsed < 2.0, "表情维度退化成 O(n^2) 了：%.2fs" % elapsed
