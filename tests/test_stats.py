# -*- coding: utf-8 -*-
"""统计层测试：小时/月/星期分布 + 每人聚合桶 + 资源总账。

这里有一条**回归测试**（test_month_bucket_does_not_shift_by_days）守着
一个真实踩过的坑：日历分桶曾经写成 `ts // 86400000 + 8`，加的是 8 **天**
而不是 8 小时，导致月初/月末各 8 天的消息跨月——真实数据里 10 月的 1,308
条被算进了 11 月。这条用例用「本地时间 23:30 / 00:30」这一对边界做哨兵。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.core.stats import (
    NIGHT_HOURS,
    MORNING_HOURS,
    calendar_distribution,
    compute_sender_stats,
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


def test_sender_stats_cover_every_speaker() -> None:
    """每人一个聚合桶：消息数、图片/转发/表情/链接/夜里/早上都要落在对的人身上。"""

    normalized, identity = build(leaderboard_fixture())
    stats = compute_sender_stats(normalized, identity)

    assert stats.total_messages == len(normalized)
    assert sum(stats.hour_distribution) == len(normalized)
    assert set(stats.sender_stats) == {sender.key for sender in identity.senders.values()}

    night = stats.sender_stats[identity.key_of_uin("10001")]
    assert night.night_count == 1, "夜猫的 00:30 要落进深夜档"

    morning = stats.sender_stats[identity.key_of_uin("10002")]
    assert morning.morning_count == 1, "早起的 07:00 要落进早起档"

    talker = stats.sender_stats[identity.key_of_uin("10003")]
    assert talker.image_count == 1
    assert talker.forward_count == 1
    assert talker.at_sent == 1, "@ 别人要算在发起方"

    at_target = stats.sender_stats[identity.key_of_uin("10004")]
    assert at_target.at_received == 1, "@ 别人要算在被 @ 方"
    assert at_target.replied_count == 0

    replied_source = stats.sender_stats[identity.key_of_uin("10003")]
    assert replied_source.replied_count == 1, "被回复要算在被回复的那一方"

    emoji = stats.sender_stats[identity.key_of_uin("10005")]
    assert emoji.face_count == 1
    assert emoji.sticker_count == 1

    link = stats.sender_stats[identity.key_of_uin("10006")]
    assert link.link_count >= 1


def test_night_and_morning_hours_do_not_overlap() -> None:
    """深夜档 0..6 与早起档 6..9 的边界：6 点只算早起。"""

    assert tuple(NIGHT_HOURS) == (0, 1, 2, 3, 4, 5)
    assert tuple(MORNING_HOURS) == (6, 7, 8)
    assert not set(NIGHT_HOURS) & set(MORNING_HOURS)


def test_exclude_keys_removes_bot_from_replied_and_at_received() -> None:
    """bot 的消息被过滤了，但别人 reply/@ 它仍会记进它的桶——必须显式排除。"""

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
    bot = identity.key_of_uin("2761493391")

    naive = compute_sender_stats(normalized, identity)
    assert naive.sender_stats[bot].replied_count == 1
    assert naive.sender_stats[bot].at_received == 1

    clean = compute_sender_stats(normalized, identity, exclude_keys=frozenset({"2761493391"}))
    bucket = clean.sender_stats.get(bot)
    assert bucket is None or (bucket.replied_count == 0 and bucket.at_received == 0)
    #: 排除机器人不能把别人一起抹掉：@ 的发起方还在。
    assert clean.sender_stats[identity.key_of_uin("10001")].at_sent == 1


# ------------------------------------------------------------ 资源榜


def test_resource_stats_report_kind_counts_and_sizes() -> None:
    from app.core.extra import compute_resource_stats

    normalized, _identity = build(leaderboard_fixture())
    stats = compute_resource_stats(normalized)
    assert isinstance(stats, dict)
    #: 夹具里有两条图片元素（一条 photo、一条 sticker）：贴纸**也**算图片资源，
    #: 它在 `image_count` 与 `sticker_count` 里是分开计的，但群资产口径上仍是图片。
    assert stats["image"]["count"] == 2
    assert stats["image"]["label"] == "图片"
    assert stats["image"]["mb"] >= 0.0
    #: 夹具里没有普通文件 / 视频 / 音频，说话人不许凭空出现在字典里。
    assert set(stats) == {"image"}


