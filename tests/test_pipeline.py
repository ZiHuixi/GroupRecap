# -*- coding: utf-8 -*-
"""端到端流水线测试：一份 QCE 导出 -> 一份 report.json。

覆盖 app/pipeline.py 的十三段流水线：STAGES 权重、进度回调、AnalyzeOptions
每个开关的真实效果、报告结构、落盘与异常路径。

约定（与 tests/ 其它文件一致）：

* 全部用 tests/_helpers 的合成夹具，绝不读 exports/ 下的真实导出；
* 只断言稳定量（集合、区间、顺序），不断言 timings 的具体秒数、也不断言
  json_bytes 的精确值——那些会随机器与 jieba 版本浮动；
* 每个用例独占 tmp_path 下的一个子目录，因为 write_export 固定写 export.json。

注意两处**已知缺陷**（见 tests/BUGS-FOUND.md）：手滑榜绕过时间窗与剔除名单、
隐私模式下 topWords 的 topSender 未脱敏。这两条用例断言的是**当前实现**，
缺陷修好后应当改成期望行为。
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path
from typing import Dict, List

import pytest

from app.ingest.privacy import PrivacyPolicy, assert_clean
from app.pipeline import (
    STAGES,
    AnalysisResult,
    AnalyzeOptions,
    _Progress,
    find_avatar_zip,
    new_report_id,
    run_analysis,
)
from tests._helpers import (
    TS_2026_10_27_0600Z,
    leaderboard_fixture,
    msg,
    text_element,
    user,
    write_export,
)

#: report 顶层必须有的键
REPORT_KEYS = {
    "meta",
    "topWords",
    "hourDistribution",
    "monthDistribution",
    "weekdayDistribution",
    "avatars",
    "senders",
    "report_id",
}

#: meta 必须有的键
META_KEYS = {
    "group_name",
    "group_id",
    "group_avatar",
    "title",
    "exporter",
    "qce_version",
    "source_file",
    "source_bytes",
    "streamed",
    "time_range",
    "days",
    "total_messages",
    "analyzed_messages",
    "filter",
    "identity",
    "bots",
    "timings",
    "generated_at",
    "top_n",
    "warnings",
    "resourceStats",
    "avatar_bytes",
    "avatar_source_bytes",
    "privacy",
}


# --------------------------------------------------------------- 本文件自用工具


def _case_dir(tmp_path: Path, name: str) -> Path:
    """每个用例独占一个子目录（write_export 固定写 export.json）。"""

    folder = tmp_path / name
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _run(tmp_path: Path, name: str, messages=None, **option_kwargs) -> AnalysisResult:
    """在独立子目录里跑一次完整流水线，报告落在 report.json。"""

    folder = _case_dir(tmp_path, name)
    export = write_export(folder, leaderboard_fixture() if messages is None else messages, name="测试群")
    return run_analysis(
        str(export),
        options=AnalyzeOptions(**option_kwargs),
        output_path=str(folder / "report.json"),
    )


def _write_named(folder: Path, filename: str, messages: List[Dict[str, object]]) -> Path:
    """写一份**指定文件名**的导出（find_avatar_zip 靠文件名匹配头像包）。"""

    folder.mkdir(parents=True, exist_ok=True)
    payload = {
        "metadata": {"name": "QQChatExporter", "version": "0.1.0", "exportedAt": "2026-10-27T06:00:00Z"},
        "chatInfo": {"name": "测试群", "peerUid": "926399373", "type": "group"},
        "statistics": {"senders": [], "messageCount": len(messages)},
        "messages": messages,
        "exportOptions": {"version": "6", "preferGroupMemberName": True},
    }
    path = folder / filename
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def _png_bytes(size: int = 120) -> bytes:
    """造一张纯色 PNG（没有 Pillow 就跳过整个用例）。"""

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (size, size), (10, 20, 30)).save(buffer, format="PNG")
    return buffer.getvalue()


#: 分析项载荷里「放行数组」的槽位名（与 app/render/blocks.py 的 ROW_SLOTS 同源）。
#: 报告里不再有 leaderboards 段，所有榜都是 blocks 里的一个分析项。
ROW_SLOTS = ("rows", "pairs", "bins", "points", "cells", "words", "nodes")


def _block(report: Dict[str, object], key: str) -> Dict[str, object]:
    """取一个分析项条目；不存在时抛 KeyError（测试要的是明确失败）。"""

    return report["blocks"]["items"][key]


def _rows(report: Dict[str, object], key: str) -> List[object]:
    """取一个分析项的行数组（rank/pairs/dist/series/calendar/cloud/graph 各有槽位）。"""

    payload = _block(report, key).get("payload") or {}
    for slot in ROW_SLOTS:
        value = payload.get(slot)
        if isinstance(value, list):
            return list(value)
    return []


def _rank_blocks(report: Dict[str, object]) -> Dict[str, object]:
    """所有 rank 型分析项，按 id 索引 —— 「每个榜都该有行」这类断言用。"""

    items = (report.get("blocks") or {}).get("items") or {}
    return {
        key: item
        for key, item in items.items()
        if str((item.get("payload") or {}).get("prim") or item.get("prim") or "") == "rank"
    }


# ------------------------------------------------------------------ 常量与结构


def test_stages_are_fourteen_weighted_segments_in_fixed_order() -> None:
    """STAGES 是 14 段、权重和为 1、key 不重复且顺序固定。"""

    assert len(STAGES) == 14
    assert [key for key, _label, _weight in STAGES] == [
        "load",
        "identity",
        "filter",
        "segment",
        "words",
        "stats",
        "emoji",
        "memes",
        "chains",
        "insights",
        "avatars",
        "render",
        "privacy",
        "save",
    ]
    assert sum(weight for _key, _label, weight in STAGES) == pytest.approx(1.0)
    assert all(weight > 0 for _key, _label, weight in STAGES)
    assert all(label for _key, label, _weight in STAGES)


def test_analyze_options_is_frozen() -> None:
    """AnalyzeOptions 是 frozen dataclass：防止流水线中途改用户选择。"""

    from dataclasses import FrozenInstanceError

    options = AnalyzeOptions()
    assert options.privacy_mode == "private"
    assert options.top_n == 10
    assert options.with_avatars is True
    with pytest.raises(FrozenInstanceError):
        options.top_n = 3  # type: ignore[misc]


def test_progress_callback_advances_monotonically_and_ends_at_one(tmp_path: Path) -> None:
    """progress 回调的 stage 顺序单调前进，ratio 不减，最后一次是 1.0。"""

    seen: List[tuple] = []
    folder = _case_dir(tmp_path, "progress")
    export = write_export(folder, leaderboard_fixture(), name="测试群")

    run_analysis(
        str(export),
        options=AnalyzeOptions(),
        output_path=str(folder / "report.json"),
        progress=lambda stage, message, ratio: seen.append((stage, message, ratio)),
    )

    assert seen, "progress 回调一次都没被调用"
    stage_order = [stage for stage, _msg, _ratio in seen]
    stage_keys = [key for key, _label, _weight in STAGES]
    # 每个 stage 只能出现一次或连续多次，且整体顺序与 STAGES 一致
    collapsed = [stage for i, stage in enumerate(stage_order) if i == 0 or stage_order[i - 1] != stage]
    assert collapsed == stage_keys[: len(collapsed)]
    assert set(stage_order) <= set(stage_keys)

    ratios = [ratio for _stage, _msg, ratio in seen]
    assert ratios == sorted(ratios), "进度条不能倒退"
    assert all(0.0 <= ratio <= 1.0 for ratio in ratios)
    assert seen[-1][0] == "save"
    assert seen[-1][2] == pytest.approx(1.0)
    assert seen[-1][1] == "报告已生成"


def test_progress_helper_ignores_unknown_stage_and_clamps_ratio() -> None:
    """_Progress：未知 stage 不推进总进度，ratio 被夹到 [0, 1]。"""

    events: List[tuple] = []
    tick = _Progress(lambda stage, label, ratio: events.append((stage, label, ratio)))

    tick("load", 0.5)
    first = events[-1][2]
    tick("no-such-stage", 0.5)
    assert events[-1][2] == pytest.approx(first)  # 未知段权重 0，进度不动
    assert events[-1][1] == "no-such-stage"  # label 回落成 stage 名
    tick("load", 5.0)
    #: 权重来自 STAGES 的第一段（load），改权重时这里要跟着改
    assert events[-1][2] == pytest.approx(dict((k, w) for k, _l, w in STAGES)["load"])
    assert events[-1][2] <= 1.0

    tick = _Progress(None)  # 不传回调也不能炸
    tick("load", 1.0)


def test_report_structure_keys(tmp_path: Path) -> None:
    """report 顶层键与 meta 键齐全（用子集断言，容忍以后新增字段）。"""

    result = _run(tmp_path, "keys")
    report = result.report

    assert REPORT_KEYS <= set(report)
    assert META_KEYS <= set(report["meta"])
    assert report["report_id"] == result.report_id
    assert report["meta"]["title"] == "测试群 · 年度报告"
    assert report["meta"]["exporter"] == "QQChatExporter"
    assert report["meta"]["total_messages"] == 21
    assert report["meta"]["analyzed_messages"] == 21
    assert report["meta"]["top_n"] == 10


def test_blocks_hold_every_registered_item_in_order(tmp_path: Path) -> None:
    """候选包里的 blocks 装着全部已注册分析项，顺序与清单一致。"""

    from app.core.insights.registry import ids

    report = _run(tmp_path, "boards").report
    block = report["blocks"]

    assert set(block) == {"version", "order", "items", "errors"}
    #: 报告里的项是**产出的那部分**（数据不够的项不会凭空造一行），
    #: 但它们的相对次序必须与清单一致。
    declared = [key for key in ids() if key in set(block["order"])]
    assert list(block["order"]) == declared
    assert set(block["items"]) == set(block["order"])
    assert block["errors"] == {}
    for key, item in block["items"].items():
        assert item["name"], key
        assert item["prim"], key
        assert isinstance(item["payload"], dict), key


def test_plan_rows_match_anonymised_candidate_keys(tmp_path: Path) -> None:
    """匿名档下 plan 的行主键是假名（「群友 07」），套用必须在隐私裁剪之后。"""

    folder = _case_dir(tmp_path, "plan_anon")
    export = write_export(folder, leaderboard_fixture(), name="测试群")
    #: 先跑一次拿候选包，照着它的假名行主键勾一个值级覆写 + 一次删行
    probe = run_analysis(
        str(export),
        options=AnalyzeOptions(privacy_mode="share"),
        output_path=str(folder / "probe.json"),
    )
    assert probe.candidates is not None
    rows = _rows(probe.candidates, "msg.count")
    assert rows, "夹具里应该有可上榜的人"
    alias = str(rows[0]["name"])
    #: 分析项的行主键是 key（匿名档里它就是「群友 07」这种假名）；
    #: sender_key 只属于旧榜，新体系的行上没有这个字段。
    assert rows[0]["key"] == alias
    #: 匿名档下行上不留真实 uin（key 与 name 都换成了假名）。
    assert rows[0].get("uin") in (None, "", alias), "匿名档不许留真实 uin"

    plan = {
        "version": 2,
        "blocks": [
            {"key": "msg.count", "cells": {alias: {"display": "改过的说明"}}},
            {"key": "msg.chars", "drop": [str(rows[-1]["name"])]},
        ],
    }
    result = run_analysis(
        str(export),
        options=AnalyzeOptions(privacy_mode="share"),
        output_path=str(folder / "report.json"),
        plan=plan,
    )
    out = _rows(result.report, "msg.count")
    assert out[0]["name"] == alias
    assert out[0]["display"] == "改过的说明", "匿名档下行级/值级覆写必须能命中"
    characters = _rows(result.report, "msg.chars")
    assert all(row["name"] != str(rows[-1]["name"]) for row in characters)


def test_plan_is_applied_to_official_report_only(tmp_path: Path) -> None:
    """plan 套在正式报告上；**候选包永远是全量** —— 取舍页要能撤回。"""

    full = _run(tmp_path, "plan-none")
    default = _run(tmp_path, "plan-default")
    #: 显式传 None 与不传必须一模一样（老调用方一个字都不用改）
    assert list(full.report["blocks"]["order"]) == list(default.report["blocks"]["order"])

    folder = _case_dir(tmp_path, "plan-on")
    export = write_export(folder, leaderboard_fixture(), name="测试群")
    plan = {
        "version": 2,
        "blocks": [{"key": "msg.count", "title": "话痨榜（改过）"}, {"key": "msg.chars", "on": False}],
    }
    result = run_analysis(
        str(export),
        options=AnalyzeOptions(),
        output_path=str(folder / "report.json"),
        plan=plan,
    )
    items = result.report["blocks"]["items"]
    assert items["msg.count"]["title"] == "话痨榜（改过）"
    assert "msg.chars" not in items
    assert "msg.chars" not in result.report["blocks"]["order"]
    #: 候选包不受 plan 影响：关掉的项还在、标题还是清单里的中性名
    assert result.candidates is not None
    candidate_items = result.candidates["blocks"]["items"]
    assert "msg.chars" in candidate_items
    assert candidate_items["msg.count"]["name"] == "按消息条数"


def test_filter_stats_shape(tmp_path: Path) -> None:
    """meta.filter 的计数自洽：kept + droppedTotal == totalInput。"""

    stats = _run(tmp_path, "filter").report["meta"]["filter"]

    assert stats["totalInput"] == 21
    assert stats["kept"] == 21
    assert stats["textMessages"] == 19
    assert stats["textlessKept"] == 2
    assert stats["droppedTotal"] == 0
    assert {
        "system",
        "recalled",
        "bot",
        "card",
        "forward",
        "pureImage",
        "sticker",
        "excluded",
        "notOnly",
        "short",
        "empty",
    } <= set(stats["dropped"])
    assert stats["kept"] + stats["droppedTotal"] == stats["totalInput"]


def test_distributions_sum_to_analyzed_messages(tmp_path: Path) -> None:
    """小时/月/星期分布的长度与合计都要对得上。"""

    report = _run(tmp_path, "dist").report

    assert len(report["hourDistribution"]) == 24
    assert len(report["monthDistribution"]) == 12
    assert len(report["weekdayDistribution"]) == 7
    assert sum(report["hourDistribution"]) == report["meta"]["analyzed_messages"]
    assert sum(report["monthDistribution"]) == report["meta"]["analyzed_messages"]
    assert sum(report["weekdayDistribution"]) == report["meta"]["analyzed_messages"]
    assert report["monthDistribution"][9] == 21  # 2026-10 -> 下标 9
    assert report["weekdayDistribution"][1] == 21  # 周二 -> 下标 1


def test_top_words_entries_have_sender_attribution(tmp_path: Path) -> None:
    """topWords 条目带词频与发言人归属。"""

    words = _run(tmp_path, "words").report["topWords"]

    assert len(words) == 12
    assert [row["rank"] for row in words] == list(range(1, len(words) + 1))
    assert [row["freq"] for row in words] == sorted((row["freq"] for row in words), reverse=True)
    for row in words:
        assert {"word", "freq", "length", "isSingleChar", "isEmoji", "topSender", "topSenderName"} <= set(row)
        assert row["topSenderName"]


def test_senders_sorted_by_message_count_desc(tmp_path: Path) -> None:
    """senders 按发言条数降序，且键齐全。"""

    senders = _run(tmp_path, "senders").report["senders"]

    assert len(senders) == 7
    counts = [row["message_count"] for row in senders]
    assert counts == sorted(counts, reverse=True)
    for row in senders:
        assert {"key", "uin", "name", "message_count", "analyzed_messages", "is_bot"} <= set(row)


# --------------------------------------------------------------------- 落盘与 id


def test_explicit_output_path_is_written_and_matches_report(tmp_path: Path) -> None:
    """给了 output_path 就真的落盘，读回来与 result.report 等价、字节数一致。"""

    folder = _case_dir(tmp_path, "write")
    export = write_export(folder, leaderboard_fixture(), name="测试群")
    out = folder / "report.json"

    result = run_analysis(str(export), options=AnalyzeOptions(), report_id="fixed-id-123", output_path=str(out))

    assert Path(result.json_path) == out
    assert out.is_file()
    raw = out.read_bytes()
    assert result.json_bytes == len(raw)
    assert json.loads(raw.decode("utf-8")) == result.report
    assert result.report_id == "fixed-id-123"
    assert result.report["report_id"] == "fixed-id-123"


def test_output_path_creates_nested_directories(tmp_path: Path) -> None:
    """output_path 的父目录不存在时自动 mkdir -p。"""

    folder = _case_dir(tmp_path, "nested")
    export = write_export(folder, leaderboard_fixture(), name="测试群")
    out = folder / "a" / "b" / "report.json"

    result = run_analysis(str(export), options=AnalyzeOptions(), output_path=str(out))

    assert out.is_file()
    assert Path(result.json_path) == out


def test_missing_output_path_does_not_touch_disk(tmp_path: Path) -> None:
    """不传 output_path 时写进 os.devnull（nul），不产生任何报告文件。"""

    folder = _case_dir(tmp_path, "noout")
    export = write_export(folder, leaderboard_fixture(), name="测试群")

    result = run_analysis(str(export), options=AnalyzeOptions())

    assert str(result.json_path) == str(Path(export).parent / "nul") or str(result.json_path).lower().endswith("nul")
    assert list(folder.glob("*.json")) == [export]
    assert result.json_bytes > 0
    assert result.report["report_id"] == result.report_id


def test_auto_report_id_format(tmp_path: Path) -> None:
    """不传 report_id 时自动生成 YYYYMMDD-HHMMSS-xxxxxx。"""

    result = _run(tmp_path, "rid")

    assert re.match(r"^\d{8}-\d{6}-[0-9a-f]{6}$", result.report_id)
    assert new_report_id() != new_report_id()  # 随机后缀保证不撞


def test_seconds_and_timings_are_recorded(tmp_path: Path) -> None:
    """耗时字段存在且非负；timings 覆盖除 privacy/save 外的每个 stage。"""

    result = _run(tmp_path, "timing")

    assert 0 <= result.seconds < 30  # 首跑含 jieba 词典加载（约 2 秒），别卡太死
    # TimingBreakdown 只覆盖「有耗时统计的段」；privacy / save 两段没有单独计时
    unexpected = {key for key, _label, _weight in STAGES} - {"privacy", "save"}
    assert set(result.timings) == unexpected | {"total"}
    assert all(value >= 0 for value in result.timings.values())
    assert set(result.report["meta"]["timings"]) == set(result.timings)
    assert result.timings["total"] >= max(result.timings[key] for key in unexpected if key != "total")


# ------------------------------------------------------------------ 选项开关


def test_top_n_is_recorded_but_does_not_truncate_insights(tmp_path: Path) -> None:
    """top_n 只写进 meta；分析项的行由分析项自己定长，不按它截断。

    旧榜按 top_n 切，新体系不是 —— 取舍界面要能拖榜长而不重新分析，
    所以候选包按宽口径建、正式报告也只是少了被关掉的项。
    """

    report = _run(tmp_path, "topn", top_n=3).report

    assert report["meta"]["top_n"] == 3
    #: 至少有一个 rank 项的行数超过 3 —— 证明它没有被 top_n 截断
    assert any(len(_rows(report, key)) > 3 for key in _rank_blocks(report))


def test_top_words_limit(tmp_path: Path) -> None:
    """top_words 只影响热词条数。"""

    assert len(_run(tmp_path, "tw3", top_words=3).report["topWords"]) == 3


def test_with_memes_false_only_empties_meme_board(tmp_path: Path) -> None:
    """关掉长梗：meme 榜还在，但 items/verdictCounts/stats 全空。"""

    report = _run(tmp_path, "nomemes", with_memes=False).report

    #: 关掉长梗：梗相关的分析项不再产出（没数据就不进 blocks），
    #: 但常规榜不受影响。
    for key in ("meme.hot", "meme.long", "meme.verdicts", "meme.stats"):
        assert key not in report["blocks"]["items"], key
    assert _rows(report, "msg.count"), "关长梗不该影响常规榜"


def test_with_chains_false_empties_chain_board(tmp_path: Path) -> None:
    """关掉接龙：chain 榜保留但 items 为空。"""

    report = _run(tmp_path, "nochains", with_chains=False).report

    assert "meme.chain" not in report["blocks"]["items"]


def test_with_avatars_false_yields_no_avatars_and_no_warning(tmp_path: Path) -> None:
    """关掉头像：avatars 为空，也不再提醒「没找到头像包」。"""

    report = _run(tmp_path, "noavatars", with_avatars=False).report

    assert report["avatars"] == {}
    assert report["meta"]["avatar_bytes"] == 0
    assert not any("头像包" in item for item in report["meta"]["warnings"])


def test_with_avatars_true_without_zip_uses_api(tmp_path: Path) -> None:
    """默认开头像但目录里没有 zip：auto 档退到接口档，只记 uin 不下载。

    这条用例原先断言「没 zip 就 avatars 为空 + 报警告」。Phase F 把默认口径改成
    avatar_source="auto"（有包用包、没包走接口），于是没 zip 时 avatars 变成
    {uin: uin} —— 值是裸 uin，前端/模板看到裸数字才去 /api/avatar 现取。
    真正「一个头像都没有」的情形现在只剩显式 none 档与 zip 档缺包两种。
    """

    report = _run(tmp_path, "nozip").report

    assert report["avatars"], "auto 档没 zip 时应该退到接口档"
    assert all(key == value for key, value in report["avatars"].items())
    assert not any("没有找到头像包" in item for item in report["meta"]["warnings"])


def test_avatar_source_zip_without_zip_warns(tmp_path: Path) -> None:
    """显式 zip 档但目录里没有 zip：这才是「真的没头像」，要给警告。"""

    report = _run(tmp_path, "ziponly", avatar_source="zip").report

    assert report["avatars"] == {}
    assert any("没有找到头像包" in item for item in report["meta"]["warnings"])


def test_avatar_source_none_yields_no_avatars(tmp_path: Path) -> None:
    """显式 none 档：一个都不取，也不报警告（用户自己关的）。"""

    report = _run(tmp_path, "noneavatar", avatar_source="none").report

    assert report["avatars"] == {}
    assert not any("头像包" in item for item in report["meta"]["warnings"])


def test_time_window_filters_messages(tmp_path: Path) -> None:
    """start_ms/end_ms 是毫秒闭区间，filter.totalInput 跟着变。"""

    base = TS_2026_10_27_0600Z

    only_start = _run(tmp_path, "win_start", start_ms=base).report["meta"]["filter"]
    assert only_start["totalInput"] == 19
    assert only_start["kept"] == 19

    only_end = _run(tmp_path, "win_end", end_ms=base + 3000).report["meta"]["filter"]
    assert only_end["totalInput"] == 6
    assert only_end["kept"] == 6

    window = _run(tmp_path, "win_both", start_ms=base, end_ms=base + 5000).report["meta"]["filter"]
    assert window["totalInput"] == 6
    assert window["kept"] == 6

    empty = _run(tmp_path, "win_empty", start_ms=base + 10**9, end_ms=base + 10**9 + 1).report
    assert empty["meta"]["filter"]["totalInput"] == 0
    assert empty["meta"]["filter"]["kept"] == 0
    assert empty["meta"]["total_messages"] == 21  # 源文件条数不受窗口影响


def test_exclude_uins_drops_from_boards_but_keeps_sender_row(tmp_path: Path) -> None:
    """剔除某人：消息进 dropped.excluded，榜里不再出现，但 senders 保留统计行。"""

    report = _run(tmp_path, "exclude", exclude_uins=("10007",)).report
    stats = report["meta"]["filter"]

    assert stats["dropped"]["excluded"] == 12
    assert stats["kept"] == 9
    assert stats["kept"] + stats["droppedTotal"] == stats["totalInput"]

    assert len(report["senders"]) == 7
    excluded = [row for row in report["senders"] if row["uin"] == "10007"]
    assert len(excluded) == 1
    assert excluded[0]["message_count"] == 12
    assert excluded[0]["analyzed_messages"] == 0

    for key in _rank_blocks(report):
        assert all(row.get("uin") != "10007" for row in _rows(report, key)), key


def test_only_uins_keeps_only_selected(tmp_path: Path) -> None:
    """只保留某人：其余进 dropped.notOnly。"""

    stats = _run(tmp_path, "only", only_uins=("10007",)).report["meta"]["filter"]

    assert stats["kept"] == 12
    assert stats["dropped"]["notOnly"] == 9
    assert stats["kept"] + stats["droppedTotal"] == stats["totalInput"]


def test_collapse_repeats_adds_secondary_word_list(tmp_path: Path) -> None:
    """剔除复读：多出一份 topWordsNoRepeat，并写进 warnings。"""

    report = _run(tmp_path, "collapse", collapse_repeats=True).report

    assert "topWordsNoRepeat" in report
    assert len(report["topWordsNoRepeat"]) > 0
    assert any("折叠" in item for item in report["meta"]["warnings"])
    assert "topWordsNoRepeat" not in _run(tmp_path, "collapse_off").report


def test_force_stream_marks_report_as_streamed(tmp_path: Path) -> None:
    """force_stream 走 ijson 流式解析，结果与普通路径一致。"""

    report = _run(tmp_path, "stream", force_stream=True).report

    assert report["meta"]["streamed"] is True
    assert report["meta"]["total_messages"] == 21
    assert _rows(report, "msg.count")


def test_bot_messages_are_dropped_and_reported(tmp_path: Path) -> None:
    """机器人消息默认被剔除，名单与条数写进 meta。

    判据是「硬名字词 + 模板证据」（filters.py 的 bot_min_hits），所以这里给 6
    条模板消息 —— 真群里的机器人不可能只发一句就被判出来，这也正是修
    NuanFuBot 误判时定下的口径：光看名字会误伤真人，名字必须配上模板才算数。
    """

    messages = leaderboard_fixture() + [
        msg(
            msg_id="bot%d" % index,
            seq=990 + index,
            ts=TS_2026_10_27_0600Z + 9000 + index * 1000,
            sender=user("99999", "签到机器人"),
            elements=[text_element("第 %d 个起床" % index)],
        )
        for index in range(6)
    ]

    report = _run(tmp_path, "bots", messages=messages).report
    assert report["meta"]["bots"] == ["99999"]
    assert report["meta"]["filter"]["dropped"]["bot"] == 6
    assert any("机器人" in item for item in report["meta"]["warnings"])
    # 机器人仍然留在 senders 里（标记 is_bot，分析条数归零），只是不进榜
    bot_rows = [row for row in report["senders"] if row["uin"] == "99999"]
    assert len(bot_rows) == 1
    assert bot_rows[0]["is_bot"] is True
    assert bot_rows[0]["analyzed_messages"] == 0
    for key in _rank_blocks(report):
        assert all(row.get("uin") != "99999" for row in _rows(report, key)), key

    kept = _run(tmp_path, "bots_off", messages=messages, drop_bots=False).report
    assert kept["meta"]["bots"] == []
    assert kept["meta"]["filter"]["dropped"]["bot"] == 0
    assert len(kept["senders"]) == 8
    kept_bot = [row for row in kept["senders"] if row["uin"] == "99999"]
    assert kept_bot and kept_bot[0]["analyzed_messages"] == 6


# ------------------------------------------------------------------ 头像


def test_find_avatar_zip_matches_group_prefix(tmp_path: Path) -> None:
    """头像包按 group_<群名>_<群号>_ 前缀匹配，路径不匹配就返回 None。"""

    from PIL import Image  # noqa: F401  (没有 Pillow 的机器上让 pytest 跳过)

    folder = _case_dir(tmp_path, "avatarzip")
    export = _write_named(folder, "group_测试群_926399373_20261027.json", [])
    assert find_avatar_zip(export) is None  # 还没有 avatars/ 目录

    avatars = folder / "avatars"
    avatars.mkdir()
    (avatars / "group_avatars_测试群_926399373_1.zip").write_bytes(b"PK\x05\x06" + b"\x00" * 18)
    (avatars / "group_avatars_别的群_123_1.zip").write_bytes(b"PK\x05\x06" + b"\x00" * 18)
    assert find_avatar_zip(export) == avatars / "group_avatars_测试群_926399373_1.zip"

    plain = _write_named(folder, "export.json", [])
    assert find_avatar_zip(plain) is None


def test_avatar_zip_is_embedded_as_data_uri(tmp_path: Path) -> None:
    """同目录的头像包会被自动发现并压成 data URI 内嵌。"""

    pytest.importorskip("PIL")
    png = _png_bytes()

    folder = _case_dir(tmp_path, "avatars")
    export = _write_named(folder, "group_测试群_926399373_20261027.json", leaderboard_fixture())
    avatars = folder / "avatars"
    avatars.mkdir()
    zip_path = avatars / "group_avatars_测试群_926399373_1.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr("夜猫_10001.png", png)
        archive.writestr("话痨_10003.png", png)

    report = run_analysis(str(export), options=AnalyzeOptions(), output_path=str(folder / "report.json")).report

    assert sorted(report["avatars"]) == ["10001", "10003"]
    assert all(uri.startswith("data:image/webp;base64,") for uri in report["avatars"].values())
    assert report["meta"]["avatar_bytes"] > 0
    assert report["meta"]["avatar_source_bytes"] == zip_path.stat().st_size
    assert not any("头像包" in item for item in report["meta"]["warnings"])


def test_avatars_path_option_overrides_auto_discovery(tmp_path: Path) -> None:
    """显式给 avatars_path 时，即使导出文件名不匹配也能用上头像。"""

    pytest.importorskip("PIL")
    png = _png_bytes()

    folder = _case_dir(tmp_path, "avataropt")
    export = _write_named(folder, "export.json", leaderboard_fixture())
    zip_path = folder / "任意名字.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr("夜猫_10001.png", png)

    report = run_analysis(
        str(export),
        options=AnalyzeOptions(avatars_path=str(zip_path)),
        output_path=str(folder / "report.json"),
    ).report

    assert sorted(report["avatars"]) == ["10001"]
    assert find_avatar_zip(export) is None  # 自动发现这条路上确实没有


# ------------------------------------------------------------------ 隐私


def test_private_mode_keeps_everything(tmp_path: Path) -> None:
    """默认 private：什么都不隐藏，uin 与群名都在。"""

    report = _run(tmp_path, "priv_private").report
    privacy = report["meta"]["privacy"]

    assert privacy["mode"] == "private"
    assert privacy["hidden"] == []
    assert privacy["anonymized_senders"] == 0
    assert report["meta"]["group_name"] == "测试群"
    assert report["meta"]["group_id"] == "926399373"
    assert any(row["uin"] for row in report["senders"])


def test_share_mode_anonymizes_uins_but_keeps_group_name(tmp_path: Path) -> None:
    """share：uin/群号/链接/文件名隐藏，群名保留，发言人换成群友NN。"""

    report = _run(tmp_path, "priv_share", privacy_mode="share").report
    privacy = report["meta"]["privacy"]

    assert privacy["mode"] == "share"
    assert privacy["hidden"] == ["filename", "group_id", "resource_url", "uin"]
    assert report["meta"]["group_name"] == "测试群"
    assert report["meta"]["group_id"] == ""
    assert privacy["anonymized_senders"] == 7
    assert all(row["uin"] == "" for row in report["senders"])
    assert all(re.match(r"^群友\d{2}$", row["name"]) for row in report["senders"])


def test_public_mode_hides_group_and_coarsens_time(tmp_path: Path) -> None:
    """public：群名/群号/精确时间都抹掉，assert_clean 自检通过。"""

    report = _run(tmp_path, "priv_public", privacy_mode="public").report
    privacy = report["meta"]["privacy"]

    assert privacy["mode"] == "public"
    assert set(privacy["hidden"]) == {
        "avatar",
        "filename",
        "group_id",
        "group_name",
        "precise_time",
        "resource_url",
        "uin",
    }
    assert report["meta"]["group_name"] == ""
    assert report["meta"]["group_id"] == ""
    assert report["avatars"] == {}
    assert re.match(r"^\d{4}-\d{2}-\d{2}$", report["meta"]["generated_at"])
    assert re.match(r"^\d{4}-\d{2}-\d{2}$", report["meta"]["time_range"]["start"])
    assert "start_ms" not in report["meta"]["time_range"]
    assert assert_clean(report, PrivacyPolicy.from_mode("public")) == []


def test_unknown_privacy_mode_raises_value_error(tmp_path: Path) -> None:
    """拼错隐私模式要报错，不能静默降级成 private。"""

    folder = _case_dir(tmp_path, "priv_bad")
    export = write_export(folder, leaderboard_fixture(), name="测试群")

    with pytest.raises(ValueError) as excinfo:
        run_analysis(str(export), options=AnalyzeOptions(privacy_mode="bogus"), output_path=str(folder / "r.json"))

    assert "bogus" in str(excinfo.value)


# --------------------------------------------------------- 曾经的两个缺陷（已修，留作回归）


def test_recall_board_respects_time_window_and_excludes(tmp_path: Path) -> None:
    """手滑榜必须和别的榜吃同一个时间窗（BUGS-FOUND recall 条，已修）。

    曾经 app/pipeline.py 把 export.messages（全量）直接传给
    compute_recall_board，于是 start_ms/end_ms 与 exclude_uins 在「手滑榜」上
    双双失效：窗口外的人照样上榜、被剔除的人也照样出现。

    修法是传 scoped（时间窗内、但**尚未**按过滤规则裁过的全量）——撤回提示
    本身是 system 消息，apply_filters 默认会丢掉，所以不能传 kept。
    """

    base = TS_2026_10_27_0600Z
    messages = [
        msg(
            msg_id="old",
            seq=1,
            ts=base - 40 * 3_600_000,
            sender=user("10001", "甲"),
            elements=[text_element("手滑")],
            recalled=True,
        ),
        msg(
            msg_id="new",
            seq=2,
            ts=base,
            sender=user("10002", "乙"),
            elements=[text_element("手滑")],
            recalled=True,
        ),
    ]

    report = _run(tmp_path, "recall_window", messages=messages, start_ms=base - 1000, end_ms=base + 1000).report
    assert report["meta"]["filter"]["totalInput"] == 1  # 时间窗本身生效了
    #: 只有窗口内的 10002 该上榜（分析项吃的是 scoped，与旧榜同一个窗口）
    assert {row["key"] for row in _rows(report, "msg.recall")} == {"10002"}

    report2 = _run(tmp_path, "recall_ex", messages=messages, exclude_uins=("10001", "10002")).report
    assert report2["meta"]["filter"]["kept"] == 0
    #: 两个人都被剔除 → 一项都产不出，所以整个分析项不出现（而不是空榜）。
    assert "msg.recall" not in report2["blocks"]["items"]


def test_public_mode_scrubs_topword_sender(tmp_path: Path) -> None:
    """public 模式下 topWords 的 topSender/topSenderName 也要脱敏（已修）。

    曾经 apply_privacy 只处理 senders / leaderboards / avatars / bots，漏了
    topWords：报告里所有人都是「群友NN」，热词表却点名「谁最常说这个词」。
    """

    report = _run(tmp_path, "topword_privacy", privacy_mode="public").report

    assert all(row["name"].startswith("群友") for row in report["senders"])
    for row in report["topWords"]:
        assert not str(row.get("topSender") or "").isdigit(), row
        assert not str(row.get("topSenderName") or "").isdigit(), row
    assert assert_clean(report, PrivacyPolicy.from_mode("public")) == []


# ------------------------------------------------------------------ 其它路径


def test_empty_export_produces_empty_but_valid_report(tmp_path: Path) -> None:
    """零消息导出不报错，结构完整、所有榜为空。"""

    report = _run(tmp_path, "empty", messages=[]).report

    assert report["meta"]["total_messages"] == 0
    assert report["meta"]["analyzed_messages"] == 0
    assert report["topWords"] == []
    assert report["senders"] == []
    assert sum(report["hourDistribution"]) == 0
    for key in _rank_blocks(report):
        assert _rows(report, key) == [], key


def test_two_runs_with_same_report_id_are_deterministic(tmp_path: Path) -> None:
    """同一份导出、同一个 report_id 跑两次，除耗时外结果一致。"""

    folder = _case_dir(tmp_path, "det")
    export = write_export(folder, leaderboard_fixture(), name="测试群")

    first = run_analysis(str(export), options=AnalyzeOptions(), report_id="det-1", output_path=str(folder / "1.json"))
    second = run_analysis(str(export), options=AnalyzeOptions(), report_id="det-1", output_path=str(folder / "2.json"))

    for key in ("blocks", "topWords", "hourDistribution", "monthDistribution", "weekdayDistribution", "senders"):
        assert first.report[key] == second.report[key], key
    assert first.report["report_id"] == second.report["report_id"] == "det-1"

    meta_a = {k: v for k, v in first.report["meta"].items() if k not in ("timings", "generated_at")}
    meta_b = {k: v for k, v in second.report["meta"].items() if k not in ("timings", "generated_at")}
    assert meta_a == meta_b


def test_missing_export_raises_file_not_found(tmp_path: Path) -> None:
    """路径不存在时抛 FileNotFoundError，不吞异常。"""

    with pytest.raises(FileNotFoundError):
        run_analysis(str(tmp_path / "nope.json"), options=AnalyzeOptions())


def test_broken_json_raises_decode_error(tmp_path: Path) -> None:
    """坏 JSON 抛 JSONDecodeError。"""

    folder = _case_dir(tmp_path, "badjson")
    broken = folder / "export.json"
    broken.write_text("{oops", encoding="utf-8")

    with pytest.raises(json.JSONDecodeError):
        run_analysis(str(broken), options=AnalyzeOptions())


def test_output_path_pointing_to_directory_raises(tmp_path: Path) -> None:
    """output_path 指向已存在目录时抛 OSError（PermissionError）。"""

    folder = _case_dir(tmp_path, "outdir")
    export = write_export(folder, leaderboard_fixture(), name="测试群")
    target = folder / "iam_a_dir"
    target.mkdir()

    with pytest.raises(OSError):
        run_analysis(str(export), options=AnalyzeOptions(), output_path=str(target))
