# -*- coding: utf-8 -*-
"""参数全开放：注册表 + 重新分析（只重跑脏的那几层）。

§1.6 的核心承诺有两条，这组用例就是钉它们的：

1. **改参数只重跑受影响的层，但结果必须与全新跑一遍逐字节一样**。
   RunCache 只缓存「与后续参数无关的中间产物」，不接受任何候选/榜单成品 ——
   所以本文件的主用例拿同一组参数做两次分析（一次带缓存、一次不带），
   把两份报告里的时间戳摘掉之后逐字段比。
2. **一个参数都没改就不该重跑**。用户点两下按钮不该白烧 10 秒，接口要
   直接回 stage=unchanged。

另有几条边界：源文件被清理过就没法重跑、参数越界要报人话、重新分析不能
把取舍页（plan）的改动冲掉。

全部合成数据，绝不读 exports/ 下的真实导出。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core import params as params_module
from app.pipeline import AnalyzeOptions, RunCache, run_analysis
from tests._helpers import leaderboard_fixture, write_export


# --------------------------------------------------------------- 本文件自用工具


def _case_dir(tmp_path: Path, name: str) -> Path:
    folder = tmp_path / name
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _run(export: Path, folder: Path, *, options: AnalyzeOptions, cache=None, report_id="rid-fixed"):
    return run_analysis(
        str(export),
        options=options,
        report_id=report_id,
        output_path=str(folder / "report.json"),
        cache=cache,
    )


def _stable(report: dict) -> dict:
    """摘掉「每次跑都会变」的字段，剩下的部分应当逐字段可复现。"""

    clone = json.loads(json.dumps(report))
    meta = clone.get("meta") or {}
    meta.pop("timings", None)
    meta.pop("generated_at", None)
    return clone


# ------------------------------------------------------------- 注册表本身


def test_registry_covers_every_dataclass_field():
    """注册表要覆盖全部选项 dataclass 的字段 —— 漏一个就等于那个参数改不了。"""

    total = len(params_module.order())
    assert total == 145
    assert len(set(params_module.order())) == total
    #: 分组顺序固定，前端按这个顺序铺折叠面板
    assert [key for key, _label in params_module.GROUPS] == [
        "analyze",
        "filters",
        "segment",
        "words",
        "wordpair",
        "memes",
        "shortmeme",
        "numeric",
        "emoji",
        "chains",
        "collapse",
        "repeat",
    ]


def test_registry_hides_bookkeeping_field():
    """overrides 是簿记字段（存非 analyze 组的覆写），不该冒充一个参数。"""

    assert "analyze.overrides" not in params_module.specs()
    assert all(not key.endswith(".overrides") for key in params_module.order())


def test_registry_marks_duplicates_read_only():
    """同一个概念只有一个规范位置，别处的同义项登记成只读。"""

    spec = params_module.specs()["memes.min_len"]
    assert spec.derived is True
    assert spec.derived_from == "analyze.meme_min_len"
    with pytest.raises(params_module.ParamError) as excinfo:
        params_module.validate({"memes.min_len": 6})
    assert "只读" in str(excinfo.value)


def test_registry_rejects_unknown_key():
    with pytest.raises(params_module.ParamError) as excinfo:
        params_module.validate({"analyze.no_such_thing": 1})
    assert "没有这个参数" in str(excinfo.value)


def test_registry_range_errors_are_human_readable():
    with pytest.raises(params_module.ParamError) as excinfo:
        params_module.validate({"analyze.top_n": 999})
    assert "top_n" in str(excinfo.value)


def test_changed_keys_ignores_list_tuple_difference():
    """快照过一遍 JSON 之后数组变成 list，校验出来又是 tuple —— 不能算成改动。

    真实现场：取舍页把 GET /api/params/{id} 的 values 原封不动贴回来，服务端
    却报 analyze.exclude_uins / analyze.only_uins / analyze.extra_words 都变了，
    于是 l1 被拖进重跑集合，一次「什么都没改」白烧 20 秒。
    """

    before = params_module.public_values(AnalyzeOptions())
    after = json.loads(json.dumps(before))
    assert params_module.changed_keys(before, after) == []

    after["analyze.top_n"] = 20
    assert params_module.changed_keys(before, after) == ["analyze.top_n"]


def test_apply_keeps_frozen_options_hashable():
    """AnalyzeOptions 是 frozen 的，会被当不可变快照传线程 —— 必须能 hash。"""

    options = params_module.apply(AnalyzeOptions(), {"analyze.extra_words": ["嘿嘿", "哈哈"]})
    assert options.extra_words == ("嘿嘿", "哈哈")
    assert isinstance(hash(options), int)


def test_layers_for_maps_parameter_to_minimum_rerun():
    """一根滑块该重跑几层，由参数自己说了算（不是界面猜的）。"""

    assert params_module.layers_for(["analyze.top_n"]) == ["render"]
    assert params_module.layers_for(["analyze.meme_min_len"]) == ["memes2", "render"]
    assert params_module.layers_for(["analyze.top_words"]) == ["finalize", "render"]
    #: 拼词自己一层：它是唯一真正慢的一步（实测 4.1s），不该跟着热词条数一起重算
    assert params_module.layers_for(["wordpair.min_freq"]) == ["wordpairs", "render"]
    assert params_module.layers_for(["analyze.with_wordpairs"]) == ["wordpairs", "render"]
    #: 过滤开关动的是 L1，L1 脏就等于整条重跑
    assert params_module.layers_for(["analyze.drop_bots"]) == list(params_module.LAYER_KEYS)


# -------------------------------------------------- 缓存重跑 == 全新跑（核心）


def test_cached_rerun_matches_fresh_run(tmp_path: Path):
    """只重跑 render 之后，报告必须与全新跑一遍逐字段相同。"""

    export = write_export(_case_dir(tmp_path, "cached"), leaderboard_fixture(), name="测试群")
    base = AnalyzeOptions()

    #: 第一次就得挂上 cache —— 缓存里装的是「这一次算出来的中间产物」，
    #: 拿一个全新的空 RunCache 去 prepare 只会得到一个空壳（见 _usable_layers）。
    cache = RunCache()
    first = _run(export, _case_dir(tmp_path, "cached"), options=base, cache=cache)
    assert first.layers == list(params_module.LAYER_KEYS)

    #: 换成一个「只影响 render」的参数：榜单条数
    bumped = params_module.apply(base, {"analyze.top_n": 5})
    cache.prepare(params_module.layers_for(["analyze.top_n"]))
    cached = _run(export, _case_dir(tmp_path, "cached"), options=bumped, cache=cache)
    assert cached.layers == ["render"]

    fresh = _run(export, _case_dir(tmp_path, "fresh"), options=bumped)

    assert _stable(cached.report) == _stable(fresh.report)
    #: 榜长真的变了（不是复用了上一轮那份 top_n=10 的榜单）
    for key, board in cached.report["leaderboards"].items():
        if key in ("meme", "chain", "repeat", "biggest_file"):
            continue
        assert len(board.get("entries", [])) <= 5


def test_cached_rerun_after_meme_parameter_matches_fresh(tmp_path: Path):
    """梗参数只脏 memes2，重跑出来的梗榜要与全新跑一样。"""

    export = write_export(_case_dir(tmp_path, "memes"), leaderboard_fixture(), name="测试群")
    base = AnalyzeOptions()

    cache = RunCache()
    _run(export, _case_dir(tmp_path, "memes"), options=base, cache=cache)
    bumped = params_module.apply(base, {"analyze.meme_min_len": 6})
    cache.prepare(params_module.layers_for(["analyze.meme_min_len"]))
    cached = _run(export, _case_dir(tmp_path, "memes"), options=bumped, cache=cache)
    assert cached.layers == ["memes2", "render"]

    fresh = _run(export, _case_dir(tmp_path, "memes_fresh"), options=bumped)
    assert _stable(cached.report) == _stable(fresh.report)


def test_wordpairs_layer_can_be_reused_on_its_own(tmp_path: Path):
    """只改拼词参数：拼词层重跑，但 l1 / mining / finalize 都不该动。

    拼词原来是塞在 finalize 里的（一起算、一起丢），于是改一次热词条数
    要白等 4.1 秒重算 PMI —— 这条钉住它已经被拆成独立的层。
    """

    export = write_export(_case_dir(tmp_path, "pairs"), leaderboard_fixture(), name="测试群")
    base = AnalyzeOptions()

    cache = RunCache()
    _run(export, _case_dir(tmp_path, "pairs"), options=base, cache=cache)
    assert cache.wordpairs_done is True

    bumped = params_module.apply(base, {"wordpair.min_freq": 30})
    cache.prepare(params_module.layers_for(["wordpair.min_freq"]))
    cached = _run(export, _case_dir(tmp_path, "pairs"), options=bumped, cache=cache)
    assert cached.layers == ["wordpairs", "render"]

    fresh = _run(export, _case_dir(tmp_path, "pairs_fresh"), options=bumped)
    assert _stable(cached.report) == _stable(fresh.report)


def test_word_count_change_does_not_recompute_wordpairs(tmp_path: Path):
    """热词条数变了一切照旧，只是拼词产物原样从缓存里搬过来。"""

    export = write_export(_case_dir(tmp_path, "words"), leaderboard_fixture(), name="测试群")
    base = AnalyzeOptions()

    cache = RunCache()
    first = _run(export, _case_dir(tmp_path, "words"), options=base, cache=cache)
    first_pairs = [dict(row) for row in first.word_pairs]

    bumped = params_module.apply(base, {"analyze.top_words": 50})
    cache.prepare(params_module.layers_for(["analyze.top_words"]))
    cached = _run(export, _case_dir(tmp_path, "words"), options=bumped, cache=cache)
    assert cached.layers == ["finalize", "render"]
    assert [dict(row) for row in cached.word_pairs] == first_pairs

    fresh = _run(export, _case_dir(tmp_path, "words_fresh"), options=bumped)
    assert _stable(cached.report) == _stable(fresh.report)


def test_cache_prepare_without_layers_reruns_everything():
    """prepare(None) 等于「什么都不复用」，用来兜住拿不准的调用方。"""

    cache = RunCache().prepare(["render"])
    assert "render" not in cache.ready
    assert "l1" in cache.ready

    cache.prepare()
    assert cache.ready == set()


def test_cache_release_drops_big_objects(tmp_path: Path):
    export = write_export(_case_dir(tmp_path, "release"), leaderboard_fixture(), name="测试群")
    cache = RunCache()
    result = _run(export, _case_dir(tmp_path, "release"), options=AnalyzeOptions(), cache=cache)
    assert cache.kept and cache.identity is not None

    cache.release()
    assert cache.kept == []
    assert cache.identity is None
    assert cache.ready == set()
    assert result.report["meta"]["analyzed_messages"] > 0


def test_incomplete_cache_falls_back_to_full_run(tmp_path: Path):
    """缓存里没有 kept 就老老实实全跑 —— 半份缓存不能当完整用。"""

    export = write_export(_case_dir(tmp_path, "partial"), leaderboard_fixture(), name="测试群")

    cache = RunCache().prepare(["render"])
    cache.report_id = "rid-fixed"
    cache.kept = []

    messages: list[str] = []

    def progress(stage: str, message: str, ratio: float) -> None:
        messages.append(message)

    result = run_analysis(
        str(export),
        options=AnalyzeOptions(),
        report_id="rid-fixed",
        output_path=str(_case_dir(tmp_path, "partial") / "report.json"),
        progress=progress,
        cache=cache,
    )
    assert result.layers == list(params_module.LAYER_KEYS)
    assert not any("复用" in message for message in messages)


def test_emoji_layer_can_be_reused_on_its_own(tmp_path: Path):
    """只改表情参数：只有表情层重跑，l1 / stats / 梗全都不动。

    表情维度只依赖 l1 的 kept + identity，与热词、梗、接龙全都无关 ——
    这条钉住它没有被塞进别的层里一起算（塞进去改一次表情榜长就要白等 8 秒）。
    """

    export = write_export(_case_dir(tmp_path, "emoji"), leaderboard_fixture(), name="测试群")
    base = AnalyzeOptions()

    cache = RunCache()
    _run(export, _case_dir(tmp_path, "emoji"), options=base, cache=cache)
    assert cache.emoji_done is True

    bumped = params_module.apply(base, {"emoji.top_glyphs": 60})
    cache.prepare(params_module.layers_for(["emoji.top_glyphs"]))
    cached = _run(export, _case_dir(tmp_path, "emoji"), options=bumped, cache=cache)
    assert cached.layers == ["emoji", "render"]

    fresh = _run(export, _case_dir(tmp_path, "emoji_fresh"), options=bumped)
    assert _stable(cached.report) == _stable(fresh.report)


def test_emoji_switch_off_leaves_no_top_level_key(tmp_path: Path):
    """关掉 with_emoji 之后报告顶层就没有 emoji 这个键（不是写一个空壳）。

    契约要求「一块不可用」与「一块是 0」在模板层可区分，所以这里钉的是
    「键在不在」，不是「值是不是 0」。
    """

    export = write_export(_case_dir(tmp_path, "noemoji"), leaderboard_fixture(), name="测试群")
    result = _run(
        export,
        _case_dir(tmp_path, "noemoji"),
        options=params_module.apply(AnalyzeOptions(), {"analyze.with_emoji": False}),
    )
    assert "emoji" not in result.report
    assert result.emoji is None


def test_emoji_survives_the_render_only_rerun(tmp_path: Path):
    """只重跑 render 时表情维度要从缓存里原样搬过来，不能悄悄消失。"""

    export = write_export(_case_dir(tmp_path, "emoji_keep"), leaderboard_fixture(), name="测试群")
    base = AnalyzeOptions()

    cache = RunCache()
    _run(export, _case_dir(tmp_path, "emoji_keep"), options=base, cache=cache)

    bumped = params_module.apply(base, {"analyze.top_n": 5})
    cache.prepare(params_module.layers_for(["analyze.top_n"]))
    cached = _run(export, _case_dir(tmp_path, "emoji_keep"), options=bumped, cache=cache)
    assert cached.layers == ["render"]
    #: 合成夹具里一条表情都没有 -> 缓存里存的是 None，报告里就不该冒出这个键
    assert cached.emoji is None
    assert "emoji" not in cached.report


def test_every_param_has_its_own_label():
    """每个参数都要有自己的中文标签。

    原来 _LABELS 只覆盖了一部分，剩下的直接拿字段名当标签（界面上就是
    「min_freq」「max_skipped」这种），中文用户根本认不出来。这条钉住
    「标签 != 字段名」，也就是「没有漏配」。
    """

    missing = [
        key
        for key, spec in params_module.specs().items()
        if spec.label == spec.field
    ]
    assert missing == []


def test_every_param_has_its_own_hint():
    """提示不能退化成那一句组级说明。

    组级说明（「过滤规则的细节。」）对 126 个参数里的 102 个都是同一句，
    等于没有提示。这里要求每一条的 hint 都不是它所在组的那句，且非空。
    """

    group_hints = set(params_module._GROUP_HINTS.values())
    leaked = [
        key
        for key, spec in params_module.specs().items()
        if not spec.hint or spec.hint in group_hints
    ]
    assert leaked == []


def test_param_hint_explains_the_actual_field():
    """抽查几条：提示要说人话，而不是复述字段名。"""

    specs = params_module.specs()
    assert "候选包" in specs["analyze.candidate_top_n"].hint
    assert "把接龙里的重复消息" in specs["analyze.collapse_repeats"].hint
    assert "只读" in specs["memes.min_len"].hint
    assert specs["analyze.candidate_top_n"].label == "候选包榜长"

# --------------------------------------------------------- 项级复用（189 项）

#: 只有这几项读梗产物。改一个梗参数，它们必须重算，其余项应当原样搬过来。
_MEME_ITEMS = {"meme.hot", "meme.long", "meme.verdicts", "meme.stats"}


def test_item_level_reuse_skips_unaffected_items(tmp_path: Path):
    """改梗参数时，只有读梗的那几项重算，别的项从上一轮原样搬过来。

    189 项全跑实测 5.08 秒（8.1 万条导出），而改一根滑块本来只需要重跑 memes2。
    项级复用靠 ItemDecl.sources 声明：这一轮重算的数据源与某项的来源没有交集，
    就直接搬旧块、连函数都不调。
    """

    export = write_export(_case_dir(tmp_path, "reuse"), leaderboard_fixture(), name="测试群")
    base = AnalyzeOptions()

    cache = RunCache()
    first = _run(export, _case_dir(tmp_path, "reuse"), options=base, cache=cache)
    #: 第一次分析没有上一轮 blocks，全部项都得算。
    assert first.insight_reused == 0

    bumped = params_module.apply(base, {"analyze.meme_min_len": 6})
    cache.prepare(params_module.layers_for(["analyze.meme_min_len"]))
    cached = _run(export, _case_dir(tmp_path, "reuse"), options=bumped, cache=cache)
    assert cached.insight_reused > 0

    fresh = _run(export, _case_dir(tmp_path, "reuse_fresh"), options=bumped)
    assert _stable(cached.report) == _stable(fresh.report)

    #: 读梗的项必须真跑（不能搬旧块），否则报告里的梗榜就是过期的。
    moved = {
        key
        for key in cached.report["blocks"]["items"]
        if cached.report["blocks"]["items"][key]
        != fresh.report["blocks"]["items"][key]
    }
    assert moved <= _MEME_ITEMS, "有没读梗的项被重算并改了结果：%s" % (moved - _MEME_ITEMS)


def test_item_level_reuse_reports_every_item(tmp_path: Path):
    """复用之后项数不能少 —— 搬过来的块与重算的块要拼成完整的一份。"""

    export = write_export(_case_dir(tmp_path, "reuse_all"), leaderboard_fixture(), name="测试群")
    base = AnalyzeOptions()

    cache = RunCache()
    first = _run(export, _case_dir(tmp_path, "reuse_all"), options=base, cache=cache)

    bumped = params_module.apply(base, {"analyze.top_n": 5})
    cache.prepare(params_module.layers_for(["analyze.top_n"]))
    cached = _run(export, _case_dir(tmp_path, "reuse_all"), options=bumped, cache=cache)

    assert sorted(cached.report["blocks"]["items"]) == sorted(first.report["blocks"]["items"])
    assert sorted(cached.report["blocks"]["order"]) == sorted(first.report["blocks"]["order"])


def test_no_source_changed_reuses_the_whole_insight_layer(tmp_path: Path):
    """一层都没重跑时，分析项整层搬走（连 ctx 构造的 0.47 秒都不该白付）。"""

    export = write_export(_case_dir(tmp_path, "reuse_whole"), leaderboard_fixture(), name="测试群")
    base = AnalyzeOptions()

    cache = RunCache()
    first = _run(export, _case_dir(tmp_path, "reuse_whole"), options=base, cache=cache)

    bumped = params_module.apply(base, {"analyze.top_n": 5})
    cache.prepare(params_module.layers_for(["analyze.top_n"]))
    cached = _run(export, _case_dir(tmp_path, "reuse_whole"), options=bumped, cache=cache)

    assert cached.layers == ["render"]
    #: 整层搬走时 reused 计数为 0（一个函数都没调），但 blocks 必须一模一样。
    assert cached.report["blocks"]["items"] == first.report["blocks"]["items"]

