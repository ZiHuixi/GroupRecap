# -*- coding: utf-8 -*-
"""统计层测试：小时/月/星期分布 + 14 个榜 + 兜底资源榜。

这里有一条**回归测试**（test_month_bucket_does_not_shift_by_days）守着
一个真实踩过的坑：日历分桶曾经写成 `ts // 86400000 + 8`，加的是 8 **天**
而不是 8 小时，导致月初/月末各 8 天的消息跨月——真实数据里 10 月的 1,308
条被算进了 11 月。这条用例用「本地时间 23:30 / 00:30」这一对边界做哨兵。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.core.stats import (
    LEADERBOARD_TITLES,
    NIGHT_HOURS,
    MORNING_HOURS,
    calendar_distribution,
    compute_leaderboards,
    hour_distribution,
)
from tests._helpers import (
    TS_2026_10_27_0600Z,
    build,
    image_element,
    leaderboard_fixture,
    msg,
    text_element,
    user,
)

SHANGHAI = timezone(timedelta(hours=8))


def _ms(local: str) -> int:
    """'2026-10-31 23:30' [+08] -> UTC 毫秒。"""

    naive = datetime.strptime(local, "%Y-%m-%d %H:%M")
    return int(naive.replace(tzinfo=SHANGHAI).timestamp() * 1000)


def _single(ts: int):
    raw = msg(msg_id="m", seq=1, ts=ts, sender=user("10001", "甲"), elements=[text_element("x")])
    return build([raw])


# ------------------------------------------------------------ 小时分布


def test_hour_distribution_has_24_buckets_and_sums_to_total() -> None:
    normalized, _ = build(leaderboard_fixture())
    buckets = hour_distribution(normalized)
    assert len(buckets) == 24
    assert sum(buckets) == len(normalized)


def test_hour_is_utc_plus_8_not_raw_utc() -> None:
    """06:00Z 必须落进 14 点桶，而不是 6 点桶。"""

    normalized, _ = _single(_ms("2026-10-27 14:00"))
    buckets = hour_distribution(normalized)
    assert buckets[14] == 1
    assert buckets[6] == 0


# ------------------------------------------------------------ 月/星期分布


def test_month_bucket_does_not_shift_by_days() -> None:
    """回归：本地 10-31 23:30 与 11-01 00:30 必须分别落进 10 月与 11 月。

    两者在 UTC 下**都是 10 月**（15:30Z / 16:30Z）。加 8 天会变成 11-08、
    11-09，于是两条都落进 11 月——那正是曾经的 bug。
    """

    late_october, _ = _single(_ms("2026-10-31 23:30"))
    early_november, _ = _single(_ms("2026-11-01 00:30"))

    months_oct, _ = calendar_distribution(late_october)
    months_nov, _ = calendar_distribution(early_november)

    assert months_oct[9] == 1, "本地 10-31 23:30 应落在 10 月"
    assert months_oct[10] == 0
    assert months_nov[10] == 1, "本地 11-01 00:30 应落在 11 月"
    assert months_nov[9] == 0


def test_month_buckets_survive_year_boundary() -> None:
    """跨年：本地 2027-01-01 00:30 == UTC 2026-12-31 16:30，必须落在 1 月。"""

    normalized, _ = _single(_ms("2027-01-01 00:30"))
    months, _ = calendar_distribution(normalized)
    assert months[0] == 1
    assert sum(months) == 1


def test_calendar_buckets_match_datetime_for_a_whole_week() -> None:
    """连续 7 天（每天两条）与 datetime 的月/星期判定逐条对齐。"""

    raws = []
    expected_months = [0] * 12
    expected_weekdays = [0] * 7
    start = datetime(2026, 10, 28, 9, 0, tzinfo=SHANGHAI)
    for i in range(7):
        for offset in (0, 12):
            local = start + timedelta(days=i, hours=offset)
            raws.append(
                msg(
                    msg_id="m%d_%d" % (i, offset),
                    seq=len(raws) + 1,
                    ts=int(local.timestamp() * 1000),
                    sender=user("10001", "甲"),
                    elements=[text_element("第 %d 条" % len(raws))],
                )
            )
            expected_months[local.month - 1] += 1
            expected_weekdays[local.weekday()] += 1

    normalized, _ = build(raws)
    months, weekdays = calendar_distribution(normalized)
    assert months == expected_months
    assert weekdays == expected_weekdays


def test_weekday_zero_is_monday() -> None:
    """2026-10-26 是周一；契约是 0=周一（不是 Python 的 0=周一之外的别的口径）。"""

    monday = datetime(2026, 10, 26, 12, 0, tzinfo=SHANGHAI)
    assert monday.weekday() == 0
    normalized, _ = _single(int(monday.timestamp() * 1000))
    _, weekdays = calendar_distribution(normalized)
    assert weekdays[0] == 1


def test_calendar_distribution_totals_match_input() -> None:
    normalized, _ = build(leaderboard_fixture())
    months, weekdays = calendar_distribution(normalized)
    assert len(months) == 12
    assert len(weekdays) == 7
    assert sum(months) == sum(weekdays) == len(normalized)


# ------------------------------------------------------------ 13 个榜


def test_leaderboard_titles_are_unique_and_ordered() -> None:
    keys = [key for key, _title, _unit in LEADERBOARD_TITLES]
    assert len(keys) == 13
    assert len(set(keys)) == 13
    assert "repeater" not in keys, "repeater 已删：相邻两条相同不等于复读"
    assert keys[0] == "talkative"


def test_all_13_leaderboards_have_data() -> None:
    normalized, identity = build(leaderboard_fixture())
    boards = compute_leaderboards(normalized, identity)

    assert len(boards.as_list()) == 13
    assert boards.empty_boards == [], "有榜单为空: %s" % boards.empty_boards
    assert boards.get("night_owl").top(1)[0].sender_key == "10001"
    assert boards.get("early_bird").top(1)[0].sender_key == "10002"
    assert boards.get("image_lover").top(1)[0].sender_key == "10003"
    assert boards.get("forward_king").top(1)[0].sender_key == "10003"
    assert boards.get("replied").top(1)[0].sender_key == "10003"
    assert boards.get("at_received").top(1)[0].sender_key == "10004"
    assert boards.get("emoji_king").top(1)[0].sender_key == "10005"
    assert boards.get("link_sharer").top(1)[0].sender_key == "10006"
    assert sum(boards.hour_distribution) == len(normalized)


def test_leaderboard_top_n_is_respected() -> None:
    normalized, identity = build(leaderboard_fixture())
    boards = compute_leaderboards(normalized, identity, top_n=2)
    for board in boards.as_list():
        assert len(board.entries) <= 2


def test_night_and_morning_hours_do_not_overlap() -> None:
    """深夜档 0..6 与早起档 6..9 的边界：6 点只算早起。"""

    assert tuple(NIGHT_HOURS) == (0, 1, 2, 3, 4, 5)
    assert tuple(MORNING_HOURS) == (6, 7, 8)
    assert not set(NIGHT_HOURS) & set(MORNING_HOURS)


def test_exclude_keys_removes_bot_from_replied_and_at_received() -> None:
    """bot 的消息被过滤了，但别人 reply/@ 它仍会让它上榜——必须显式排除。"""

    from tests._helpers import at_element, reply_element

    base = _ms("2026-10-27 14:00")
    raws = [
        msg(msg_id="b1", seq=1, ts=base - 1000, sender=user("2761493391", "NuanFuBot_9178"), elements=[text_element("机器人播报")]),
        msg(
            msg_id="m1",
            seq=2,
            ts=base,
            sender=user("10001", "甲"),
            elements=[reply_element("b1", "2761493391", "NuanFuBot_9178"), at_element("2761493391", "NuanFuBot_9178")],
        ),
        msg(msg_id="m2", seq=3, ts=base + 1000, sender=user("10002", "乙"), elements=[text_element("你好")]),
    ]
    normalized, identity = build(raws)

    naive = compute_leaderboards(normalized, identity)
    assert naive.get("replied").top(1)[0].sender_key == "2761493391"

    clean = compute_leaderboards(normalized, identity, exclude_keys=frozenset({"2761493391"}))
    assert all(e.sender_key != "2761493391" for e in clean.get("replied").entries)
    assert all(e.sender_key != "2761493391" for e in clean.get("at_received").entries)


def test_leaderboard_entry_rendering_is_stable() -> None:
    """display 是给人看的字符串，value 是排序用的数值——两者必须都有。"""

    normalized, identity = build(leaderboard_fixture())
    boards = compute_leaderboards(normalized, identity)
    for board in boards.as_list():
        for entry in board.entries:
            assert isinstance(entry.value, (int, float))
            assert isinstance(entry.display, str) and entry.display
            assert entry.rank >= 1


# ------------------------------------------------------------ 资源榜


def test_resource_boards_report_storage_and_images() -> None:
    from app.core.extra import compute_resource_boards, compute_recall_board

    normalized, identity = build(leaderboard_fixture())
    storage, image_board, biggest, stats = compute_resource_boards(normalized, identity)
    assert storage is not None
    assert image_board is not None
    assert isinstance(stats, dict)

    recall = compute_recall_board(normalized, identity)
    assert recall is not None


def _sized(size: int, name: str, seq: int, kind: str = "file", uin: str = "") -> dict:
    """一条只带一个附件、体积为 size 字节的消息（合成）。

    uin 省略时按 seq 各自成一个人；传同一个 uin 就是「同一个人发多条」。
    """

    return msg(
        msg_id="s%d" % seq,
        seq=seq,
        ts=TS_2026_10_27_0600Z,
        sender=user(uin or str(10000 + seq), name),
        elements=[{"type": kind, "data": {"filename": "a.bin", "size": size}}],
    )


def test_storage_board_value_is_bytes_and_display_is_readable() -> None:
    """回归：unit="MB" 的榜曾经把**字节**原样印成 MB。

    真实数据里 2,356,911,371 字节被显示成「2356911371.0 MB」，而正确值是
    2247.7 MB —— 差 1,048,576 倍。这里钉死两件事：value 保留字节原值
    （排序精度不能被四舍五入吃掉），display 是人读的大小。
    """

    from app.core.extra import compute_resource_boards

    raw = [_sized(2356911371, "甲", 1), _sized(1834679780, "乙", 2), _sized(14029, "丙", 3)]
    normalized, identity = build(raw)
    storage, _image_board, _biggest, _stats = compute_resource_boards(normalized, identity)

    rows = storage.entries
    assert [row.name for row in rows] == ["甲", "乙", "丙"]
    # value 是字节原值，不是 MB 数
    assert rows[0].value == 2356911371.0
    assert rows[2].value == 14029.0
    assert rows[0].display == "2247.7 MB"
    assert rows[1].display == "1749.7 MB"
    # 不足 1 MB 的行不许退化成「0.0 MB」
    assert rows[2].display == "13.7 KB"


def test_storage_board_keeps_byte_precision_when_sizes_are_close() -> None:
    """相邻的字节值不许因为先四舍五入成 MB 而并列。"""

    from app.core.extra import compute_resource_boards

    normalized, identity = build([_sized(1048575, "小", 1), _sized(1048576, "大", 2)])
    storage, _image_board, _biggest, _stats = compute_resource_boards(normalized, identity)

    assert [row.name for row in storage.entries] == ["大", "小"]
    assert storage.entries[0].value == 1048576.0
    assert storage.entries[1].value == 1048575.0


def test_image_board_display_uses_real_bytes_not_image_count() -> None:
    """回归：图片榜的 display 曾经把**张数**当成体积。

    旧输出是「2527 张 · 2527.0 MB」—— 后半段的 2527 是张数，不是体积。
    这个榜按张数排序（value = 张数），体积要另取 image_bytes。
    """

    from app.core.extra import compute_resource_boards

    raw = [_sized(300000, "图片党", k, kind="image", uin="10001") for k in range(1, 4)]
    normalized, identity = build(raw)
    _storage, image_board, _biggest, _stats = compute_resource_boards(normalized, identity)

    row = image_board.entries[0]
    assert row.value == 3.0            # 排序值 = 张数
    # 体积 = 900,000 字节 = 878.9 KB。旧实现会印成「3 张 · 3.0 MB」。
    assert row.display == "3 张 · 878.9 KB"


def test_image_board_omits_size_when_upstream_has_none() -> None:
    """上游没给 size 的图片不许显示「0.0 MB」，只写张数。"""

    from app.core.extra import compute_resource_boards

    normalized, identity = build([_sized(0, "无体积", 1, kind="image")])
    _storage, image_board, _biggest, _stats = compute_resource_boards(normalized, identity)

    assert image_board.entries[0].display == "1 张"
