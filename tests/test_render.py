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
from app.core.memes import MemeCandidate, MemeResult
from app.core.stats import Leaderboard, LeaderboardEntry, compute_leaderboards
from app.core.words import WordEntry
from app.ingest.filters import apply_filters
from app.ingest.identity import build_identity_index
from app.ingest.qce import ChatInfo, ExportMeta, QceExport, load_export
from app.render.report import (
    TimingBreakdown,
    _biggest_file_payload,
    _chain_payload,
    _meme_payload,
    build_report,
    is_emoji_word,
    iso,
    leaderboard_dict,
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
    """(export, identity, boards, filter_stats)：一份能填满 14 个榜的最小导出。"""

    export = load_export(str(export_path))
    identity = build_identity_index(export.messages)
    kept, stats = apply_filters(export.messages, identity)
    boards = compute_leaderboards(kept, identity)
    return export, identity, boards, stats


def _report(parts, **kwargs):
    export, identity, boards, stats = parts
    kwargs.setdefault("timings", TimingBreakdown())
    return build_report(export, identity, boards, [], stats, **kwargs)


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


def _meme(text: str, verdict: str, **overrides) -> MemeCandidate:
    fields = dict(
        text=text,
        count=10,
        senders=5,
        span_hours=10.0,
        days=2,
        top_share=0.3,
        self_ratio=0.9,
        end_ratio=0.9,
        cohesion=10.0,
        fixedness=0.9,
        bursts=3,
        burst_share=0.3,
        burst_duration_h=1.0,
        score=50.0,
        verdict=verdict,
        source="a1",
        first_ts=1,
        last_ts=2,
    )
    fields.update(overrides)
    return MemeCandidate(**fields)


# ------------------------------------------------------------- 小工具函数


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
        "leaderboards",
        "topWords",
        "hourDistribution",
        "monthDistribution",
        "weekdayDistribution",
        "avatars",
        "senders",
        "emoji",
    } <= set(report)
    assert len(report) == 9  # 另一个可选键 topWordsNoRepeat 这里没传 dedup_words


def test_report_omits_emoji_key_when_payload_is_none(parts) -> None:
    """emoji 是可选键：没算出来（或群里一条表情都没有）就不写，模板按「块不可用」处理。"""

    report = _report(parts)
    assert "emoji" not in report
    assert len(report) == 8


def test_report_is_json_serializable(parts) -> None:
    """整个 report 必须能直接 json.dumps——有任何 set/Path/Enum 漏进来都会炸。"""

    report = _report(parts, top_n=3)
    text = json.dumps(report, ensure_ascii=False)
    assert json.loads(text)["meta"]["group_name"] == "测试群"


def test_leaderboards_contain_thirteen_plus_four_items(parts) -> None:
    """13 个 entries 型榜 + chain/repeat/meme/biggest_file 四个 items 型榜。"""

    report = _report(parts)
    boards = report["leaderboards"]
    assert {"talkative", "characters", "long_winded"} <= set(boards)
    assert "repeater" not in boards, "repeater 已被 repeat 三榜取代"
    # 四个 items 型榜固定在最后，前端按顺序渲染
    assert list(boards)[-4:] == ["chain", "repeat", "meme", "biggest_file"]
    # title 是中性 label：趣味名（「接龙榜」「梗榜」）在前端 store.ts 的 BOARD_ORDER
    assert boards["chain"]["title"] == "按接龙次数"
    assert boards["repeat"]["title"] == "按复读条数"
    assert boards["meme"]["title"] == "按长梗出现次数"
    assert boards["biggest_file"]["title"] == "按单文件体积"
    assert len(boards) == 17


def test_leaderboard_dict_exposes_rank_and_identity(parts) -> None:
    """entries 型榜的每一行都要带 rank/uin/sender_key，前端才能点进名片。"""

    report = _report(parts)
    board = report["leaderboards"]["talkative"]
    assert board["title"]
    assert board["unit"]
    for entry in board["entries"]:
        assert set(entry) == {
            "rank", "name", "uin", "sender_key", "value", "display", "message_count",
        }
        assert entry["rank"] >= 1


def test_leaderboard_dict_handles_empty_board() -> None:
    """空榜不能抛异常，entries 是空列表而不是 None（前端 .map 会炸）。"""

    board = Leaderboard(key="k", title="空榜", unit="条", entries=())
    payload = leaderboard_dict(board)
    assert payload == {"title": "空榜", "unit": "条", "entries": []}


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
    boards = compute_leaderboards([], identity)
    kept, stats = apply_filters([], identity)
    report = build_report(export, identity, boards, [], stats, TimingBreakdown())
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
    export, identity, boards, stats = parts
    words = [
        WordEntry(rank=1, word="🐟", freq=5, length=1, is_single_char=True, top_sender="k", top_sender_name="甲", sample=""),
        WordEntry(rank=2, word="牛魔", freq=4, length=2, is_single_char=False, top_sender="k", top_sender_name="甲", sample="牛魔了"),
    ]
    report = build_report(export, identity, boards, words, stats, TimingBreakdown())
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

    export, identity, boards, stats = parts
    word = WordEntry(rank=1, word="梗", freq=1, length=1, is_single_char=True, top_sender="k", top_sender_name="甲", sample="")
    without = build_report(export, identity, boards, [word], stats, TimingBreakdown())
    assert "topWordsNoRepeat" not in without
    empty = build_report(export, identity, boards, [word], stats, TimingBreakdown(), dedup_words=[])
    assert "topWordsNoRepeat" not in empty
    with_dedup = build_report(export, identity, boards, [word], stats, TimingBreakdown(), dedup_words=[word])
    assert with_dedup["topWordsNoRepeat"][0]["word"] == "梗"


def test_meme_payload_keeps_only_meme_and_phrase() -> None:
    """接龙与模板不进梗榜（接龙榜已有、模板是机器人话术）。"""

    memes = MemeResult(candidates=[
        _meme("梗一", "梗"),
        _meme("接龙一", "接龙"),
        _meme("模板一", "模板"),
        _meme("短语一", "通用短语"),
    ])
    payload = _meme_payload(memes, 10)
    assert [item["text"] for item in payload["items"]] == ["梗一", "短语一"]
    assert payload["title"] == "按长梗出现次数"
    assert payload["unit"] == "条"
    assert "verdictCounts" in payload and "stats" in payload


def test_meme_payload_respects_top_n() -> None:
    memes = MemeResult(candidates=[_meme("梗一", "梗"), _meme("接龙", "接龙"), _meme("梗二", "梗")])
    assert [i["text"] for i in _meme_payload(memes, 1)["items"]] == ["梗一"]
    assert [i["text"] for i in _meme_payload(memes, 2)["items"]] == ["梗一", "梗二"]


def test_meme_payload_handles_none() -> None:
    payload = _meme_payload(None, 10)
    assert payload["items"] == []
    assert payload["verdictCounts"] == {}
    assert payload["stats"] == {}


def test_meme_payload_top_n_zero_should_be_empty() -> None:
    """top_n=0 的语义是「不要梗榜」，返回值必须是空列表。"""

    memes = MemeResult(candidates=[_meme("梗一", "梗")])
    assert _meme_payload(memes, 0)["items"] == []


def test_meme_item_shape() -> None:
    memes = MemeResult(candidates=[_meme("我去不早说", "梗", count=36, senders=22)])
    item = _meme_payload(memes, 5)["items"][0]
    assert set(item) == {"text", "count", "senders", "span_h", "days", "score", "verdict", "first", "last", "slots"}
    assert item["text"] == "我去不早说"
    assert item["count"] == 36


def test_chain_payload_formats_start_time() -> None:
    """前端把 item.start 直接当字符串渲染，所以这里必须先转成 ISO。"""

    chain = Chain(
        text="青黑你们太坏了", count=19, participants=["a", "b"], duration_seconds=60.0,
        start_ts=1793080800000, initiator="甲", initiator_uin="10001",
        initiator_key="k", first_index=1,
    )
    payload = _chain_payload([chain], 10)
    assert payload["title"] == "按接龙次数"
    assert payload["items"][0]["start"] == "2026-10-27T14:00:00+08:00"
    assert payload["items"][0]["text"] == "青黑你们太坏了"


def test_chain_payload_zero_start_becomes_empty_string() -> None:
    chain = Chain(
        text="x", count=1, participants=[], duration_seconds=0.0, start_ts=0,
        initiator="", initiator_uin="", initiator_key="", first_index=0,
    )
    assert _chain_payload([chain], 10)["items"][0]["start"] == ""


def test_biggest_file_payload_converts_int_ts_only() -> None:
    """ts 只在「是 int 且 > 0」时才转时间串；0/None 一律空串，前端不用判断单位。"""

    extras = ExtraBoards(biggest_file=[
        {"name": "a.zip", "mb": 12.5, "ts": 1793080800000},
        {"name": "b.zip", "mb": 1.0, "ts": 0},
        {"name": "c.zip", "mb": 2.0, "ts": None},
    ])
    items = _biggest_file_payload(extras, 10)["items"]
    assert items[0]["ts"] == "2026-10-27T14:00:00+08:00"
    assert items[1]["ts"] == ""
    assert items[2]["ts"] == ""
    assert _biggest_file_payload(None, 10)["items"] == []


def test_extras_leaderboards_are_merged_and_counted(parts) -> None:
    """额外资源榜并进 leaderboards（不覆盖同名），resourceStats 才进 meta。"""

    extra_board = Leaderboard(
        key="storage",
        title="按文件体积",
        unit="MB",
        entries=(
            LeaderboardEntry(rank=1, sender_key="k", uin="10001", name="甲", value=1.0, display="1.0 MB", message_count=3),
        ),
    )
    extras = ExtraBoards(leaderboards={"storage": extra_board}, resource_stats={"total": {"kb": 1}})
    report = _report(parts, extras=extras)
    assert report["leaderboards"]["storage"]["title"] == "按文件体积"
    assert report["meta"]["resourceStats"] == {"total": {"kb": 1}}
    # 13 + 1 额外 + chain/repeat/meme/biggest_file = 18
    assert len(report["leaderboards"]) == 18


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
