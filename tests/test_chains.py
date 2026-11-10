# -*- coding: utf-8 -*-
"""接龙（复读链）检测测试：app/measure/toolkit/chains.py。

覆盖三块：
  * 归一化与数据结构（normalize_chain_text / Chain / ChainResult）
  * detect_chains 的三条判据（时间窗 / 间隔 / 规模）与排序、截断
  * collapse_repeats 的折叠行为

全部用合成消息，不依赖 exports/ 下的真实导出。
"""

from __future__ import annotations

import json

import pytest

from app.measure.toolkit.chains import (
    Chain,
    ChainOptions,
    ChainResult,
    CollapseOptions,
    all_chains,
    collapse_repeats,
    detect_chains,
    format_table,
    normalize_chain_text,
)
from tests._helpers import TS_2026_10_27_0600Z, build, msg, text_element, user

BASE = TS_2026_10_27_0600Z


# ------------------------------------------------------------------ 构造器


def _built(specs):
    """specs: [(uin, name, text, ts)] -> (normalized, identity index)。

    消息顺序即 specs 顺序（detect_chains 按位置推进，要求时间升序）。
    """

    raws = [
        msg(
            msg_id="m%d" % i,
            seq=i + 1,
            ts=ts,
            sender=user(uin, name),
            elements=[text_element(text)],
        )
        for i, (uin, name, text, ts) in enumerate(specs)
    ]
    return build(raws)


def _repeaters(text, count=5, base=BASE, step_ms=30_000, uin_start=20001):
    """count 个不同的人依次发同一句话，每条间隔 step_ms。"""

    return [
        (str(uin_start + i), "人%d" % i, text, base + i * step_ms)
        for i in range(count)
    ]


def _chain_texts(result):
    return [c.text for c in result.chains]


# ------------------------------------------------------------ 归一化


def test_normalize_chain_text_strips_all_whitespace_and_casefolds() -> None:
    assert normalize_chain_text("  收到 收到  AbC ") == "收到收到abc"


def test_normalize_chain_text_keeps_punctuation() -> None:
    """只去空白与大小写，不剥标点：不同语气的刷屏刻意不合并。"""

    assert normalize_chain_text("谢谢老板！") == "谢谢老板！"
    assert normalize_chain_text("谢谢老板！") != normalize_chain_text("谢谢老板")


def test_normalize_chain_text_handles_empty_and_blank() -> None:
    assert normalize_chain_text("") == ""
    assert normalize_chain_text("   \t\n ") == ""


# ------------------------------------------------------------ 配置默认值


def test_chain_options_defaults_are_the_documented_thresholds() -> None:
    opt = ChainOptions()
    assert opt.window_seconds == 7200.0
    assert opt.max_skipped == 3
    assert opt.min_count == 5
    assert opt.min_participants == 5
    assert opt.min_chars == 2
    assert opt.max_chars == 60
    assert opt.top_n == 10


# ------------------------------------------------------------ 主路径


def test_detect_chains_baseline_five_people_one_chain() -> None:
    """5 个不同的人 2 分钟内依次复读，构成 1 条链。"""

    normalized, _ = _built(_repeaters("收到收到"))
    result = detect_chains(
        normalized, options=ChainOptions(min_count=5, min_participants=5)
    )

    assert len(result.chains) == 1
    chain = result.chains[0]
    assert chain.text == "收到收到"
    assert chain.count == 5
    assert chain.sender_count == 5
    assert chain.duration_seconds == 120.0
    assert chain.initiator_uin == "20001"
    assert result.stats == {"messages": 5, "chains": 1, "qualifiedBeforeRanking": 1}


def test_chain_participants_are_display_names_in_order() -> None:
    normalized, _ = _built(_repeaters("收到收到"))
    chain = detect_chains(
        normalized, options=ChainOptions(min_count=5, min_participants=5)
    ).chains[0]

    assert chain.participants == ["人0", "人1", "人2", "人3", "人4"]


def test_chain_as_dict_has_the_frontend_contract_keys() -> None:
    normalized, _ = _built(_repeaters("收到收到"))
    payload = detect_chains(
        normalized, options=ChainOptions(min_count=5, min_participants=5)
    ).chains[0].as_dict()

    assert set(payload) == {
        "text",
        "count",
        "senders",
        "duration_s",
        "start_ts",
        "initiator",
        "initiator_uin",
        "initiator_key",
        "participants",
    }
    assert payload["senders"] == 5
    assert payload["duration_s"] == 120.0
    assert payload["participants"] == ["人0", "人1", "人2", "人3", "人4"]
    # 生产路径（只传 key_of）下必须能直接进 JSON 响应
    assert json.dumps(payload, ensure_ascii=False)


def test_stats_keys_are_always_complete() -> None:
    normalized, _ = _built(_repeaters("收到收到"))
    stats = detect_chains(normalized).stats
    assert set(stats) == {"messages", "chains", "qualifiedBeforeRanking"}


# ------------------------------------------------------------ 判据：时间窗


def test_gap_beyond_window_breaks_the_chain() -> None:
    """间隔 8000 秒 > window_seconds(7200) -> 不构成链。"""

    normalized, _ = _built(_repeaters("收到收到", step_ms=8000 * 1000))
    result = detect_chains(
        normalized, options=ChainOptions(min_count=5, min_participants=5)
    )
    assert result.chains == []
    assert result.stats["chains"] == 0


def test_window_is_configurable() -> None:
    normalized, _ = _built(_repeaters("收到收到", step_ms=8000 * 1000))
    result = detect_chains(
        normalized,
        options=ChainOptions(
            min_count=5, min_participants=5, window_seconds=9000.0
        ),
    )
    assert len(result.chains) == 1


# ------------------------------------------------------------ 判据：间隔


def test_too_many_skipped_messages_breaks_the_chain() -> None:
    """两条复读之间夹 5 条别的消息 > max_skipped(3) -> 不成链。"""

    specs = list(_repeaters("收到收到", count=1))
    for j in range(5):
        specs.append(("30001", "路人", "别的话%d" % j, BASE + 1000 + j * 1000))
    # 剩下 4 个人接着复读（要跨过那 5 条）
    base_tail = BASE + 10_000
    specs.extend(
        (str(20002 + i), "人%d" % (i + 1), "收到收到", base_tail + i * 30_000)
        for i in range(4)
    )
    normalized, _ = _built(specs)

    result = detect_chains(
        normalized, options=ChainOptions(min_count=5, min_participants=5)
    )
    assert result.chains == []


def test_allowed_number_of_skipped_messages_still_chains() -> None:
    """夹 3 条（= max_skipped）仍算同一条链。"""

    specs = []
    for i in range(4):
        specs.append((str(20001 + i), "人%d" % i, "收到收到", BASE + i * 60_000))
        for j in range(3):
            specs.append(
                ("30001", "路人", "别的话%d" % j, BASE + i * 60_000 + (j + 1) * 1000)
            )
    specs.append(("20005", "人4", "收到收到", BASE + 4 * 60_000))
    normalized, _ = _built(specs)

    result = detect_chains(
        normalized, options=ChainOptions(min_count=5, min_participants=5)
    )
    assert len(result.chains) == 1
    assert result.chains[0].count == 5
    assert result.stats["messages"] == 17


# ------------------------------------------------------------ 判据：规模


def test_same_person_repeating_is_not_a_chain() -> None:
    """1 个人刷 6 条 -> 人数不足 min_participants。"""

    specs = [("20001", "独狼", "收到收到", BASE + i * 30_000) for i in range(6)]
    normalized, _ = _built(specs)
    result = detect_chains(
        normalized, options=ChainOptions(min_count=5, min_participants=5)
    )
    assert result.chains == []


def test_count_below_min_count_is_not_a_chain() -> None:
    normalized, _ = _built(_repeaters("收到收到", count=4))
    result = detect_chains(
        normalized, options=ChainOptions(min_count=5, min_participants=5)
    )
    assert result.chains == []


# ------------------------------------------------------------ 长度边界


def test_text_longer_than_max_chars_is_ignored() -> None:
    normalized, _ = _built(_repeaters("字" * 61))
    result = detect_chains(
        normalized, options=ChainOptions(min_count=5, min_participants=5)
    )
    assert result.chains == []


def test_text_exactly_max_chars_is_kept() -> None:
    normalized, _ = _built(_repeaters("字" * 60))
    result = detect_chains(
        normalized, options=ChainOptions(min_count=5, min_participants=5)
    )
    assert len(result.chains) == 1


def test_single_char_message_is_ignored_by_default() -> None:
    normalized, _ = _built(_repeaters("1"))
    result = detect_chains(
        normalized, options=ChainOptions(min_count=5, min_participants=5)
    )
    assert result.chains == []


def test_single_char_message_can_be_enabled_by_min_chars() -> None:
    normalized, _ = _built(_repeaters("1"))
    result = detect_chains(
        normalized, options=ChainOptions(min_count=5, min_participants=5, min_chars=1)
    )
    assert len(result.chains) == 1


# ------------------------------------------------------------ 排序与截断


def _multi_chain():
    """3 条不同的刷屏：A 只有 3 条（不够），B 6 条，C 9 条。"""

    specs = []
    for i in range(3):
        specs.append((str(21001 + i), "甲%d" % i, "A句A句", BASE + i * 30_000))
    for i in range(6):
        specs.append(
            (str(22001 + i), "乙%d" % i, "B句B句", BASE + 3 * 3_600_000 + i * 30_000)
        )
    for i in range(9):
        specs.append(
            (str(23001 + i), "丙%d" % i, "C句C句", BASE + 6 * 3_600_000 + i * 30_000)
        )
    return _built(specs)


def test_multiple_chains_sorted_by_count_desc() -> None:
    normalized, _ = _multi_chain()
    result = detect_chains(normalized)

    assert _chain_texts(result) == ["C句C句", "B句B句"]
    assert [c.count for c in result.chains] == [9, 6]
    assert result.stats["chains"] == 2
    assert result.stats["qualifiedBeforeRanking"] == 2


def test_top_n_truncates_but_stats_counts_all_qualified() -> None:
    normalized, _ = _multi_chain()
    result = detect_chains(normalized, options=ChainOptions(top_n=1))

    assert _chain_texts(result) == ["C句C句"]
    assert result.stats["qualifiedBeforeRanking"] == 2


def test_chain_result_top_helper_truncates() -> None:
    normalized, _ = _multi_chain()
    result = detect_chains(normalized)
    assert len(result.top(1)) == 1
    assert len(result.top(10)) == 2
    assert result.top(0) == []


def test_all_chains_returns_every_qualified_chain() -> None:
    normalized, _ = _multi_chain()
    result = all_chains(normalized)
    assert _chain_texts(result) == ["C句C句", "B句B句"]


def test_default_chain_result_is_empty() -> None:
    empty = ChainResult()
    assert empty.chains == []
    assert empty.stats == {}
    assert empty.top() == []


# ------------------------------------------------------------ 已知缺陷


def test_participants_must_be_json_serializable_when_name_of_is_given() -> None:
    """name_of 必须收「归并主键」而不是 SenderRef（chains.py:166-170）。

    早期实现把 sender 对象直接传给 name_of，participants 里装的是 SenderRef，
    as_dict() 不可 JSON 序列化；现已在传入前先算 key。此用例钉住该契约。
    """
    normalized, identity = _built(_repeaters("收到收到"))
    result = detect_chains(
        normalized,
        options=ChainOptions(min_count=5, min_participants=5),
        name_of=identity.name_of,
        key_of=identity.key_of,
    )

    chain = result.chains[0]
    # 期望：participants 是字符串
    assert all(isinstance(p, str) for p in chain.participants)
    json.dumps(chain.as_dict(), ensure_ascii=False)


# ------------------------------------------------------------ 表格


def test_format_table_contains_header_and_text() -> None:
    normalized, _ = _built(_repeaters("收到收到"))
    result = detect_chains(
        normalized, options=ChainOptions(min_count=5, min_participants=5)
    )
    table = format_table(result.chains)

    assert isinstance(table, str)
    assert "文本" in table
    assert "收到收到" in table
    assert len(table.splitlines()) == 2  # 表头 + 1 行


# ------------------------------------------------------------ 剔除复读


def test_collapse_repeats_folds_a_chain_to_its_first_message() -> None:
    normalized, _ = _built(_repeaters("收到收到", count=5))
    kept, dropped, chain_count = collapse_repeats(
        normalized, options=CollapseOptions(min_count=3)
    )

    assert (len(kept), dropped, chain_count) == (1, 4, 1)
    assert kept[0].message_id == "m0"


def test_collapse_repeats_keeps_everything_below_min_count() -> None:
    normalized, _ = _built(_repeaters("收到收到", count=5))
    kept, dropped, chain_count = collapse_repeats(
        normalized, options=CollapseOptions(min_count=6)
    )

    assert (len(kept), dropped, chain_count) == (5, 0, 0)


def test_collapse_repeats_respects_its_own_window() -> None:
    """间隔 700 秒 > CollapseOptions.window_seconds(600) -> 不折叠。"""

    normalized, _ = _built(_repeaters("收到收到", step_ms=700 * 1000))
    kept, dropped, chain_count = collapse_repeats(
        normalized, options=CollapseOptions(min_count=3)
    )

    assert (len(kept), dropped, chain_count) == (5, 0, 0)


def test_collapse_repeats_keeps_unrelated_messages() -> None:
    specs = list(_repeaters("收到收到", count=5))
    specs.append(("30001", "路人", "完全不同的一句话", BASE + 10 * 60_000))
    normalized, _ = _built(specs)

    kept, dropped, chain_count = collapse_repeats(
        normalized, options=CollapseOptions(min_count=3)
    )

    assert (len(kept), dropped, chain_count) == (2, 4, 1)
    assert "完全不同的一句话" in [m.text for m in kept]
