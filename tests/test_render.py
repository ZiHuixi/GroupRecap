# -*- coding: utf-8 -*-
"""报告装配层测试：build_report 的骨架、meta 契约、四类 payload 与边界。

这组用例守护的是 **report.json 对外的形状**——前端取值、AI 文案摘要、导出
文件全都按这个形状读，所以字段名、单位、时间格式一变形，坏的是整条展示
链路，而不是某个数字算错。

有一条用例刻意用 xfail(strict=False)：它记录的是**已知缺陷**（见
tests/BUGS-FOUND.md 的 meme-lab 节）。修好之后它变成 XPASS，既不会让
套件变红，也不会把缺陷从测试里抹掉。

所有数据都是合成夹具，绝不读 exports/ 下的真实导出。
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from app.core.chains import Chain
from app.core.extra import ExtraBoards
from app.core.stats import compute_sender_stats
from app.core.words import WordEntry
from app.ingest.filters import apply_filters
from app.ingest.identity import build_identity_index
from app.ingest.qce import ChatInfo, ExportMeta, QceExport, load_export
from app.render.report import (
    TimingBreakdown,
    build_report,
    is_emoji_word,
    iso,
)
from tests._helpers import leaderboard_fixture

SHANGHAI = timezone(timedelta(hours=8))


def _ms(local: str) -> int:
    """'2026-10-31 23:30' [+08] -> UTC 毫秒。"""

    naive = datetime.strptime(local, "%Y-%m-%d %H:%M")
    return int(naive.replace(tzinfo=SHANGHAI).timestamp() * 1000)


# --------------------------------------------------------------- 装配夹具


@pytest.fixture()
def parts(export_path):
    """(export, identity, sender_stats, filter_stats)：一份真实的最小导出。"""

    export = load_export(str(export_path))
    identity = build_identity_index(export.messages)
    kept, stats = apply_filters(export.messages, identity)
    sender_stats = compute_sender_stats(kept, identity)
    return export, identity, sender_stats, stats


def _report(parts, **kwargs):
    export, identity, sender_stats, stats = parts
    kwargs.setdefault("timings", TimingBreakdown())
    return build_report(export, identity, sender_stats, [], stats, **kwargs)


def _emoji_stub() -> dict:
    """一份最小的 emoji 块：只保证「是个 dict」且带几个模板必读的键。

    这里**不**重算真实数据 —— emoji 的形状由 app/core/emoji.py 与
    tests/test_emoji.py 负责，report.py 只关心「传了非 None 就写进顶层」。
    """

    return {
        "overview": {"occ": 3, "msgs": 2, "pct": 50.0, "distinct": 2, "people": 1, "all": []},
        "cats": {},
        "champion": {"e": "😭", "n": 2},
    }


def test_iso_renders_shanghai_offset() -> None:
    """毫秒时间戳必须落成 +08:00 的 ISO 串，前端直接展示不做时区换算。"""

    assert iso(1793080800000) == "2026-10-27T14:00:00+08:00"
    # 东八区跨日：UTC 16:30 == 本地次日 00:30
    assert iso(_ms("2026-10-31 00:30")).startswith("2026-10-31T00:30:00+08:00")


def test_is_emoji_word_only_accepts_pure_emoji() -> None:
    """判定的是「整个词都是 emoji」，不是「包含 emoji」——混排词不能被过滤。"""

    assert is_emoji_word("😭") is True
    assert is_emoji_word("😭\ufe0f") is True          # 带变体选择符
    assert is_emoji_word("牛魔😭") is False            # 混排是正常词
    assert is_emoji_word("abc") is False
    assert is_emoji_word("1") is False
    assert is_emoji_word("") is False
    assert is_emoji_word("\u200d") is False            # 只剩零宽连接符 -> 空


def test_timing_breakdown_as_dict_sums_twelve_phases() -> None:
    """12 个阶段各自 round(3) 之后 total 仍是和，不额外取整误差。"""

    timing = TimingBreakdown(load=1.0, identity=2.0, filter=3.0)
    data = timing.as_dict()
    assert set(data) == {
        "load", "identity", "filter", "segment", "words",
        "stats", "emoji", "memes", "chains", "insights", "avatars", "render", "total",
    }
    assert data["total"] == pytest.approx(timing.total)
    assert data["total"] == pytest.approx(6.0)


def test_render_timing_is_measured_by_build_report(parts) -> None:
    """render 阶段耗时由 build_report 自己测：调用方塞进来的值会被覆盖。

    这不是可有可无的细节——CLI 会把同一个 TimingBreakdown 一路传下来，
    如果 render 用调用方的值，性能面板上的「渲染」永远是 0。
    """

    report = _report(parts, timings=TimingBreakdown(render=99.0))
    timings = report["meta"]["timings"]
    assert timings["render"] >= 0.0
    assert timings["render"] < 99.0, "render 必须被重新测量"
    # 10 个真实分量之和 == total（render 也在这 10 个里）
    parts_sum = sum(v for k, v in timings.items() if k != "total")
    assert timings["total"] == pytest.approx(parts_sum)


# ---------------------------------------------------------------- 顶层骨架


def test_report_top_level_keys_are_stable(parts) -> None:
    """顶层 8 个必需键 + 2 个可选键是前端读取契约；多一个少一个都会让前端取值落空。"""

    report = _report(parts, emoji=_emoji_stub())
    assert {
        "meta",
        "topWords",
        "hourDistribution",
        "monthDistribution",
        "weekdayDistribution",
        "avatars",
        "senders",
        "emoji",
    } <= set(report)
    assert len(report) == 8  # 另一个可选键 topWordsNoRepeat 这里没传 dedup_words


def test_report_omits_emoji_key_when_payload_is_none(parts) -> None:
    """emoji 是可选键：没算出来（或群里一条表情都没有）就不写，模板按「块不可用」处理。"""

    report = _report(parts)
    assert "emoji" not in report
    assert len(report) == 7


def test_report_is_json_serializable(parts) -> None:
    """整个 report 必须能直接 json.dumps——有任何 set/Path/Enum 漏进来都会炸。"""

    report = _report(parts, top_n=3)
    text = json.dumps(report, ensure_ascii=False)
    assert json.loads(text)["meta"]["group_name"] == "测试群"


# -------------------------------------------------------------------- meta


def test_meta_has_required_identity_and_export_fields(parts) -> None:
    report = _report(parts)
    meta = report["meta"]
    assert {
        "group_name", "group_id", "group_avatar", "title", "exporter",
        "qce_version", "source_file", "source_bytes", "streamed",
        "time_range", "days", "total_messages", "analyzed_messages",
        "filter", "identity", "bots", "timings", "generated_at",
        "top_n", "warnings", "avatar_bytes", "avatar_source_bytes",
    } <= set(meta)
    assert meta["group_name"] == "测试群"
    assert meta["group_id"] == "926399373"
    assert meta["total_messages"] == len(leaderboard_fixture())


def test_meta_time_range_uses_first_and_last_message(parts) -> None:
    """time_range 的 start/end 必须是首末消息（按 +8 格式化），days 取一位小数。"""

    report = _report(parts)
    span = report["meta"]["time_range"]
    assert span["start_ms"] == 1793032200000   # 夹具最早一条：base - 13.5h
    assert span["end_ms"] > span["start_ms"]
    assert span["start"].endswith("+08:00")
    assert span["end"].endswith("+08:00")
    assert span["days"] == pytest.approx(round((span["end_ms"] - span["start_ms"]) / 86_400_000, 1))
    assert report["meta"]["days"] == span["days"]


def test_meta_time_range_of_empty_export() -> None:
    """0 条消息时 time_range 给全零/空串，不能出现 1970 年。"""

    export = QceExport(chat_info=ChatInfo(name="空群"), meta=ExportMeta(), statistics={}, messages=[])
    identity = build_identity_index([])
    sender_stats = compute_sender_stats([], identity)
    kept, stats = apply_filters([], identity)
    report = build_report(export, identity, sender_stats, [], stats, TimingBreakdown())
    assert report["meta"]["time_range"] == {
        "start_ms": 0, "end_ms": 0, "start": "", "end": "", "days": 0,
    }
    assert report["meta"]["total_messages"] == 0
    assert report["senders"] == []


def test_title_falls_back_to_group_name(parts) -> None:
    report = _report(parts)
    assert report["meta"]["title"] == "测试群 · 年度报告"


def test_title_and_group_avatar_can_be_overridden(parts) -> None:
    report = _report(parts, title="自定义标题", group_avatar="https://x/a.png")
    assert report["meta"]["title"] == "自定义标题"
    assert report["meta"]["group_avatar"] == "https://x/a.png"


def test_warnings_drop_blank_and_stringify(parts) -> None:
    """空白警告丢弃、非字符串转 str——前端直接 map 渲染，不能出现 3 这种数字。"""

    report = _report(parts, warnings=["  ", "w1", 3, ""])
    assert report["meta"]["warnings"] == ["w1", "3"]


def test_meta_filter_and_identity_sections_present(parts) -> None:
    report = _report(parts)
    assert {"bots", "dropped", "droppedTotal", "kept", "textMessages", "textlessKept", "totalInput"} <= set(
        report["meta"]["filter"]
    )
    identity = report["meta"]["identity"]
    assert {
        "senders", "raw_multi_card_uins", "multi_card_count", "merged_identities",
        "renamed_nicknames", "null_uin_messages", "name_backfilled", "no_identity_messages",
    } <= set(identity)
    assert identity["senders"] == len(parts[1].senders)


def test_bot_keys_mark_sender_rows(parts) -> None:
    """bots 列表既进 meta 也决定 senders 行的 is_bot，两处必须一致。"""

    _, identity, _, _ = parts
    one_key = next(iter(identity.senders))
    report = _report(parts, bot_keys=[one_key])
    assert report["meta"]["bots"] == [one_key]
    row = next(r for r in report["senders"] if r["key"] == one_key)
    assert row["is_bot"] is True
    assert all(r["is_bot"] is False for r in report["senders"] if r["key"] != one_key)


# ------------------------------------------------------------------ 发言人


def test_sender_rows_sorted_by_message_count(parts) -> None:
    report = _report(parts)
    counts = [row["message_count"] for row in report["senders"]]
    assert counts == sorted(counts, reverse=True)
    assert report["senders"], "夹具应当有发言人"


def test_sender_row_shape(parts) -> None:
    report = _report(parts)
    row = report["senders"][0]
    assert set(row) == {
        "key", "uin", "name", "title", "aliases", "group_cards",
        "nicknames", "remarks", "message_count", "analyzed_messages", "is_bot",
    }
    assert isinstance(row["aliases"], list)
    assert row["analyzed_messages"] >= 0


# --------------------------------------------------------------- 四类 payload


def test_word_payload_shape_and_emoji_flag(parts) -> None:
    export, identity, sender_stats, stats = parts
    words = [
        WordEntry(rank=1, word="🐟", freq=5, length=1, is_single_char=True, top_sender="k", top_sender_name="甲", sample=""),
        WordEntry(rank=2, word="牛魔", freq=4, length=2, is_single_char=False, top_sender="k", top_sender_name="甲", sample="牛魔了"),
    ]
    report = build_report(export, identity, sender_stats, words, stats, TimingBreakdown())
    first, second = report["topWords"]
    assert set(first) == {
        "rank", "word", "freq", "length", "isSingleChar", "isEmoji",
        "topSender", "topSenderName", "sample",
    }
    assert first["isEmoji"] is True
    assert second["isEmoji"] is False
    assert second["sample"] == "牛魔了"


def test_dedup_words_adds_optional_key(parts) -> None:
    """topWordsNoRepeat 只在真值时才出现；传空列表等价于没算。"""

    export, identity, sender_stats, stats = parts
    word = WordEntry(rank=1, word="梗", freq=1, length=1, is_single_char=True, top_sender="k", top_sender_name="甲", sample="")
    without = build_report(export, identity, sender_stats, [word], stats, TimingBreakdown())
    assert "topWordsNoRepeat" not in without
    empty = build_report(export, identity, sender_stats, [word], stats, TimingBreakdown(), dedup_words=[])
    assert "topWordsNoRepeat" not in empty
    with_dedup = build_report(export, identity, sender_stats, [word], stats, TimingBreakdown(), dedup_words=[word])
    assert with_dedup["topWordsNoRepeat"][0]["word"] == "梗"


def test_resource_stats_absent_when_empty(parts) -> None:
    report = _report(parts, extras=ExtraBoards())
    assert "resourceStats" not in report["meta"]


# ------------------------------------------------------------ 分布与头像透传


def test_distributions_default_to_zero_filled(parts) -> None:
    report = _report(parts)
    assert report["monthDistribution"] == [0] * 12
    assert report["weekdayDistribution"] == [0] * 7
    assert len(report["hourDistribution"]) == 24


def test_distributions_pass_through_when_given(parts) -> None:
    report = _report(parts, months=[1] * 12, weekdays=[2] * 7)
    assert report["monthDistribution"] == [1] * 12
    assert report["weekdayDistribution"] == [2] * 7


def test_avatars_pass_through(parts) -> None:
    report = _report(parts, avatars={"10001": "data:image/webp;base64,AA"}, avatar_bytes=12, avatar_source_bytes=99)
    assert report["avatars"] == {"10001": "data:image/webp;base64,AA"}
    assert report["meta"]["avatar_bytes"] == 12
    assert report["meta"]["avatar_source_bytes"] == 99
