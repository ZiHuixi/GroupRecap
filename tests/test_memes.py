# -*- coding: utf-8 -*-
"""长梗挖掘测试：app/measure/toolkit/memes.py。

覆盖四块：
  * 文本清洗 / 归一化（clean_text / normalize_text）
  * 数据结构契约（MemeCandidate.as_dict / as_detail_dict / slot_profile、MemeResult）
  * mine_memes 的三道门槛与判定（孤例 / 人数 / 纯表情 / 纯感叹 / 判「梗」）
  * format_table 与两个已知缺陷（跨年 days、cohesion_min==cohesion_full 除零）

全部用合成消息；夹具控制在几十到二百余条（mine_memes 单次 < 1 秒）。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.measure.toolkit.memes import (
    MemeCandidate,
    MemeOptions,
    MemeResult,
    clean_text,
    format_table,
    mine_memes,
    normalize_text,
)
from app.measure.toolkit.segment import Segmenter
from tests._helpers import build, face_element, image_element, msg, text_element, user

SHANGHAI = timezone(timedelta(hours=8))
SEGMENTER = Segmenter()


# ------------------------------------------------------------------ 构造器


def _ms(local: str) -> int:
    """'2026-09-01 12:00' [+08] -> UTC 毫秒。"""

    naive = datetime.strptime(local, "%Y-%m-%d %H:%M")
    return int(naive.replace(tzinfo=SHANGHAI).timestamp() * 1000)


BASE = _ms("2026-09-01 12:00")


def _mine(specs, **opt_kwargs):
    """specs: [(uin, name, text, ts)] 或 [(uin, name, text, ts, elements)]。"""

    raws = []
    for i, spec in enumerate(specs):
        uin, name, text, ts = spec[0], spec[1], spec[2], spec[3]
        elements = spec[4] if len(spec) > 4 else [text_element(text)]
        raws.append(
            msg(
                msg_id="m%d" % i,
                seq=i + 1,
                ts=ts,
                sender=user(uin, name),
                elements=elements,
                text=text,
            )
        )
    normalized, identity = build(raws)
    options = MemeOptions(**opt_kwargs) if opt_kwargs else MemeOptions()
    return mine_memes(
        normalized, key_of=identity.key_of, cut=SEGMENTER.cut, options=options
    )


def _spread(text, count=80, senders=4, days=20):
    """count 条同一句话，摊在 days 天里，来自 senders 个不同的人。"""

    specs = []
    for i in range(count):
        day = i * days // count
        hour = 9 + (i % 8)
        uin = str(20001 + (i % senders))
        ts = BASE + day * 86_400_000 + (hour - 12) * 3_600_000
        specs.append((uin, "人%s" % uin[-1], text, ts))
    specs.sort(key=lambda s: s[3])
    return specs


FILLER = [
    "今天午饭吃什么",
    "这个赛季好难打",
    "老板又开会了",
    "明天几点集合",
    "这游戏更新了",
    "我刚下班到家",
    "天气终于凉快了",
    "晚上打不打本",
    "这电影挺好看的",
    "地铁上人真多",
]


def _meme_with_filler(meme_senders=4, meme_count=12, filler=200):
    """200 条日常填充 + 12 条「我去不早说」跨 19 天，4 人 -> 判「梗」。"""

    specs = []
    for i in range(filler):
        specs.append(
            (
                str(30001 + i % 10),
                "填%d" % (i % 10),
                FILLER[i % len(FILLER)] + "第%d" % i,
                BASE + i * 2 * 3_600_000,
            )
        )
    for k in range(meme_count):
        specs.append(
            (
                str(20001 + k % meme_senders),
                "人%d" % (k % meme_senders),
                "我去不早说",
                BASE + k * int(19 * 86_400_000 / (meme_count - 1)),
            )
        )
    specs.sort(key=lambda s: s[3])
    return specs


# ------------------------------------------------------------ 文本清洗


def test_clean_text_strips_url() -> None:
    cleaned = clean_text("看这个 https://example.com/x 好好笑")
    assert "http" not in cleaned
    assert "example.com" not in cleaned
    assert "看这个" in cleaned
    assert "好好笑" in cleaned


def test_clean_text_strips_long_ascii_runs() -> None:
    assert "abcdefghijklmnop" not in clean_text("abcdefghijklmnop 中文")
    assert "中文" in clean_text("abcdefghijklmnop 中文")


def test_clean_text_keeps_chinese_body_untouched() -> None:
    assert clean_text("群主什么时候cos蒂蒂") == "群主什么时候cos蒂蒂"
    assert clean_text("") == ""


def test_normalize_text_strips_tail_particle() -> None:
    """「…蒂蒂啊」与「…蒂蒂」必须并成一簇。"""

    assert normalize_text("群主什么时候cos蒂蒂啊") == "群主什么时候cos蒂蒂"


def test_normalize_text_keeps_short_strings_intact() -> None:
    """去尾词有 len>5 保护，否则「好耶」会被削成「好」。"""

    assert normalize_text("好耶") == "好耶"


def test_normalize_text_removes_punctuation_and_emoji() -> None:
    assert normalize_text("收到收到！！") == "收到收到"
    assert normalize_text("？？？？") == ""


def test_normalize_text_is_case_and_width_insensitive() -> None:
    assert normalize_text("ＣＯＳ蒂蒂") == normalize_text("cos蒂蒂")


# ------------------------------------------------------------ 数据结构


def _candidate(**kwargs):
    payload = dict(
        text="我去不早说",
        count=12,
        senders=4,
        span_hours=456.0,
        days=12,
        top_share=0.5,
        self_ratio=1.0,
        end_ratio=1.0,
        cohesion=15.16,
        fixedness=1.0,
        bursts=3,
        burst_share=0.4,
        burst_duration_h=0.5,
        score=35.5,
        verdict="梗",
        source="A1",
        first_ts=BASE,
        last_ts=BASE + 456 * 3_600_000,
    )
    payload.update(kwargs)
    return MemeCandidate(**payload)


def test_candidate_as_dict_has_the_exact_frontend_contract_keys() -> None:
    payload = _candidate().as_dict()
    assert list(payload) == [
        "text",
        "count",
        "senders",
        "span_h",
        "days",
        "score",
        "verdict",
        "first",
        "last",
        "slots",
    ]
    assert set(payload["slots"]) == {"left", "right"}


def test_candidate_as_detail_dict_is_a_superset_of_as_dict() -> None:
    candidate = _candidate()
    assert set(candidate.as_dict()) <= set(candidate.as_detail_dict())
    detail = candidate.as_detail_dict()
    for key in ("source", "cohesion", "fixedness", "slot_profile", "persona", "contains"):
        assert key in detail


def test_slot_profile_classifies_frame_shapes() -> None:
    fixed = _candidate(left_slots=[], right_slots=[])
    assert fixed.slot_profile == "整句固定"
    assert _candidate(left_slots=[("a", 3)], right_slots=[("b", 3)]).slot_profile == "整句固定"
    front = _candidate(
        left_slots=[("a", 3), ("b", 2), ("c", 2)], right_slots=[("d", 2)]
    )
    assert front.slot_profile == "前置槽位"
    back = _candidate(
        left_slots=[("d", 2)], right_slots=[("a", 3), ("b", 2), ("c", 2)]
    )
    assert back.slot_profile == "后置槽位"
    both = _candidate(
        left_slots=[("a", 2), ("b", 2), ("c", 2)],
        right_slots=[("d", 2), ("e", 2), ("f", 2)],
    )
    assert both.slot_profile == "两端可变"


def test_meme_result_helpers() -> None:
    first = _candidate(text="甲甲甲甲甲甲", verdict="梗")
    second = _candidate(text="乙乙乙乙乙乙", verdict="长尾", score=1.0)
    result = MemeResult(candidates=[first, second], stats={"messages": 2})

    assert result.top(1) == [first]
    assert result.top(10) == [first, second]
    assert result.by_verdict("梗") == [first]
    assert result.by_verdict("不存在") == []
    assert result.verdict_counts == {"梗": 1, "长尾": 1}


def test_empty_meme_result_is_json_ready() -> None:
    payload = MemeResult().as_dict()
    assert set(payload) == {"candidates", "stats", "verdictCounts"}
    assert payload["candidates"] == []
    assert payload["verdictCounts"] == {}


# ------------------------------------------------------------ 主流程：正面


def test_baseline_group_meme_is_mined_as_one_candidate() -> None:
    """「群主什么时候cos蒂蒂」80 条 / 4 人 / 20 天 -> 1 条候选，判「通用短语」。"""

    result = _mine(_spread("群主什么时候cos蒂蒂啊"))

    assert result.stats["messages"] == 80
    assert result.stats["documents"] == 80
    assert result.stats["stageA1"] == 1
    assert result.stats["stageA2"] > 0
    assert result.stats["candidates"] > 1
    assert result.stats["ownedFragments"] == result.stats["candidates"] - 1
    assert not result.suppressed
    assert result.stats["familyCount"] == 0
    candidate = result.candidates[0]
    assert candidate.text == "群主什么时候cos蒂蒂"
    assert candidate.count == 80
    assert candidate.senders == 4
    assert candidate.verdict == "通用短语"


def test_stats_keys_are_always_complete() -> None:
    result = _mine(_spread("群主什么时候cos蒂蒂啊"))
    assert set(result.stats) == {
        "messages",
        "documents",
        "stageA1",
        "stageA2",
        "copypastaFamilies",
        "candidates",
        "kept",
        "suppressed",
        "ownedFragments",
        "familyCount",
        "families",
        "candidateTermsTotal",
        "candidateTermsScanned",
        "candidateTermsTruncated",
        "workTruncated",
        "familyCandidateCount",
        "familiesTruncated",
        "familyMergeChecks",
        "familyMergeTruncated",
    }


def test_real_meme_is_judged_as_meme_with_enough_senders() -> None:
    """4 人跨 19 天反复用 -> 判「梗」；凝固度高、固定度满。"""

    result = _mine(_meme_with_filler(meme_senders=4))
    hits = [c for c in result.candidates if c.text == "我去不早说"]

    assert len(hits) == 1
    candidate = hits[0]
    assert candidate.senders == 4
    assert candidate.verdict == "梗"
    assert candidate.fixedness > 0.9
    assert candidate.score > 0


def test_meme_min_senders_gate_demotes_three_senders() -> None:
    """同样的语料只给 3 个人 -> 候选仍在，但降到「长尾」。"""

    result = _mine(_meme_with_filler(meme_senders=3))
    hits = [c for c in result.candidates if c.text == "我去不早说"]

    assert len(hits) == 1
    assert hits[0].senders == 3
    assert hits[0].verdict != "梗"


def test_meme_min_senders_option_is_honoured() -> None:
    specs = _meme_with_filler(meme_senders=4)
    result = _mine(specs, meme_min_senders=5)
    hits = [c for c in result.candidates if c.text == "我去不早说"]

    assert len(hits) == 1
    assert hits[0].verdict != "梗"


# ------------------------------------------------------------ 主流程：拦截


def test_single_message_is_not_a_meme() -> None:
    result = _mine([("20001", "甲", "群主什么时候cos蒂蒂啊", BASE)])

    assert result.stats["documents"] == 1
    assert result.stats["candidates"] == 0
    assert result.candidates == []


def test_below_min_count_is_not_a_meme() -> None:
    """5 条 < min_count(6)，A1 整句聚类阶段就被挡掉。"""

    result = _mine(_spread("群主什么时候cos蒂蒂啊", count=5, senders=5, days=1))

    assert result.stats["stageA1"] == 0
    assert result.stats["candidates"] == 0
    assert result.candidates == []


def test_pure_punctuation_messages_are_dropped() -> None:
    result = _mine(_spread("？？？？？？", count=8, senders=4, days=1))

    assert result.stats["documents"] == 0
    assert result.candidates == []


def test_pure_face_messages_are_dropped() -> None:
    specs = [
        (
            str(20001 + i % 4),
            "人%d" % (i % 4),
            "",
            BASE + i * 60_000,
            [face_element()],
        )
        for i in range(8)
    ]
    result = _mine(specs)

    assert result.stats["documents"] == 0
    assert result.candidates == []


def test_useless_repeated_char_texts_are_filtered() -> None:
    """「哈哈哈哈哈哈」「66666」进得了文档集，但没有信息量，不成候选。"""

    for text in ("哈哈哈哈哈哈", "66666", "冲冲冲冲冲"):
        result = _mine(_spread(text, count=8, senders=4, days=3))
        assert result.stats["documents"] == 8
        assert result.candidates == [], text


def test_image_messages_are_excluded_when_pure_text_only() -> None:
    specs = [
        (
            str(20001 + i % 4),
            "人%d" % (i % 4),
            "看这张图",
            BASE + i * 60_000,
            [text_element("看这张图"), image_element()],
        )
        for i in range(8)
    ]
    result = _mine(specs)
    assert result.stats["documents"] == 0
    assert result.candidates == []


def test_image_messages_are_kept_when_pure_text_only_is_off() -> None:
    specs = [
        (
            str(20001 + i % 4),
            "人%d" % (i % 4),
            "看这张图真的太好笑了",
            BASE + i * 60_000,
            [text_element("看这张图真的太好笑了"), image_element()],
        )
        for i in range(8)
    ]
    result = _mine(specs, pure_text_only=False)
    assert result.stats["documents"] == 8
    assert [c.text for c in result.candidates] == ["看这张图真的太好笑了"]


# ------------------------------------------------------------ 输出


def test_result_as_dict_is_json_ready() -> None:
    result = _mine(_meme_with_filler())
    payload = result.as_dict()

    assert set(payload) == {"candidates", "stats", "verdictCounts"}
    assert all(isinstance(c, dict) for c in payload["candidates"])
    assert sum(payload["verdictCounts"].values()) == len(result.candidates)


def test_verdict_counts_agrees_with_by_verdict() -> None:
    result = _mine(_meme_with_filler())
    for verdict, count in result.verdict_counts.items():
        assert len(result.by_verdict(verdict)) == count


def test_top_truncates_candidates() -> None:
    result = _mine(_meme_with_filler())
    assert len(result.top(1)) == 1
    assert len(result.top(3)) == 3
    assert len(result.top(100)) == len(result.candidates)


def test_format_table_lists_candidate_text() -> None:
    result = _mine(_meme_with_filler())
    table = format_table(result.candidates[:5])

    assert isinstance(table, str)
    assert "判定" in table
    assert result.candidates[0].text in table
    assert len(table.splitlines()) == min(5, len(result.candidates)) + 1


# ------------------------------------------------------------ 已知缺陷


def test_day_key_counts_same_day_across_years_separately() -> None:
    """_day_key 必须含年份：跨年同月日是两天。

    曾是 BUGS-FOUND.md 的 B-1（_day_key 只取 'MM-DD'），已在 memes.py 修掉，
    这条从 xfail 转正为回归用例。
    """

    specs = []
    for i in range(3):
        specs.append(
            (str(20001 + i), "人%d" % i, "年底冲业绩", _ms("2025-12-31 12:00") + i * 1000)
        )
    for i in range(3):
        specs.append(
            (str(20001 + i), "人%d" % i, "年底冲业绩", _ms("2026-12-31 12:00") + i * 1000)
        )
    result = _mine(specs)

    assert result.candidates, "6 条 3 人应进候选"
    assert result.candidates[0].days == 2


def test_fixedness_survives_equal_cohesion_thresholds() -> None:
    """cohesion_min == cohesion_full 时退化成阶跃闸门，不能除零。

    曾是 BUGS-FOUND.md 的 B-2，已在 memes.py 修掉（span <= 0 直接给满），
    这条从 xfail 转正为回归用例。
    """
    from app.measure.toolkit.memes import _fixedness

    value = _fixedness(
        1.0, 1.0, 10.0, MemeOptions(cohesion_min=5.0, cohesion_full=5.0)
    )
    assert isinstance(value, float)
    assert 0.0 <= value <= 1.0
