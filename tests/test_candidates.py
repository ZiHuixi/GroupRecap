# -*- coding: utf-8 -*-
"""候选包与头像外置：写盘、读回、路径白名单、与正式报告的差异。

A-5 的产物是**两份东西**：`reports/<rid>.json`（用户最终要的，top_n 小、头像
内联）与 `candidates/<rid>/candidates.json`（取舍界面的素材，top_n 大、头像外
置成 avatars/*.webp）。这组用例盯的是：

* 两份的口径差异是**只看 top_n 与头像**，别的字段一个不少；
* 头像文件名过白名单，拼路径的调用方拿不到任何文件；
* 删除报告时候选包一起清 —— 否则磁盘上会留一份没人认领的 1 MB。

全部合成数据，绝不读 exports/ 下的真实导出。
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest

from app.pipeline import AnalyzeOptions, run_analysis
from app.render import candidates as candidates_module
from app.render.candidates import (
    AVATAR_DIR,
    CANDIDATES_FILE,
    avatar_path,
    candidate_dir,
    read_candidate,
    remove_candidates,
    write_candidates,
)
from tests._helpers import leaderboard_fixture, write_export


# --------------------------------------------------------------- 本文件自用工具


def _case_dir(tmp_path: Path, name: str) -> Path:
    folder = tmp_path / name
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _png_bytes(size: int = 120) -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (size, size), (10, 20, 30)).save(buffer, format="PNG")
    return buffer.getvalue()


def _run(export: Path, folder: Path, **option_kwargs):
    return run_analysis(
        str(export),
        options=AnalyzeOptions(**option_kwargs),
        output_path=str(folder / "report.json"),
    )


# ============================================================ 1. 纯写盘层


def test_write_and_read_roundtrip(tmp_path: Path) -> None:
    """写进去什么，读回来就是什么（含中文与嵌套）。"""

    root = tmp_path / "candidates"
    payload = {"meta": {"群": "测试"}, "leaderboards": {"talkative": {"entries": []}}, "n": 3}

    path = write_candidates(root, "20260101-000000-abcdef", payload)

    assert path == candidate_dir(root, "20260101-000000-abcdef") / CANDIDATES_FILE
    assert path.is_file()
    assert read_candidate(root, "20260101-000000-abcdef") == payload


def test_write_is_atomic_leaves_no_tmp(tmp_path: Path) -> None:
    """落盘走 temp + os.replace，目录里不能留 .tmp。"""

    root = tmp_path / "candidates"
    write_candidates(root, "rid", {"a": 1})

    names = sorted(p.name for p in candidate_dir(root, "rid").iterdir())
    assert names == [CANDIDATES_FILE]


def test_write_candidates_stores_avatar_files(tmp_path: Path) -> None:
    """头像字节落成 avatars/*.webp，不在 JSON 里。"""

    root = tmp_path / "candidates"
    write_candidates(root, "rid", {"avatars": {"10001": "a0001.webp"}}, {"a0001.webp": b"RIFFxxxxWEBP"})

    stored = candidate_dir(root, "rid") / AVATAR_DIR / "a0001.webp"
    assert stored.read_bytes() == b"RIFFxxxxWEBP"


def test_rewrite_clears_stale_avatars(tmp_path: Path) -> None:
    """同一个 rid 重跑时，上一轮多出来的头像必须被清掉。"""

    root = tmp_path / "candidates"
    write_candidates(root, "rid", {}, {"a0001.webp": b"A", "a0002.webp": b"B"})
    write_candidates(root, "rid", {}, {"a0001.webp": b"A"})

    names = sorted(p.name for p in (candidate_dir(root, "rid") / AVATAR_DIR).iterdir())
    assert names == ["a0001.webp"]


@pytest.mark.parametrize(
    "name",
    ["../etc/passwd", "a0001.webp/../x.webp", "b0001.webp", "a.webp", "a00x1.webp", "a0001.png", ""],
)
def test_avatar_path_rejects_bad_names(tmp_path: Path, name: str) -> None:
    """只有 a<数字>.webp 这一种形状放行 —— 调用方拼的路径一律拿不到。"""

    root = tmp_path / "candidates"
    write_candidates(root, "rid", {}, {"a0001.webp": b"A"})
    assert avatar_path(root, "rid", name) is None


def test_avatar_path_accepts_generated_name(tmp_path: Path) -> None:
    root = tmp_path / "candidates"
    write_candidates(root, "rid", {}, {"a0007.webp": b"A"})

    path = avatar_path(root, "rid", "a0007.webp")
    assert path is not None and path.is_file()


def test_remove_candidates_deletes_whole_dir(tmp_path: Path) -> None:
    root = tmp_path / "candidates"
    write_candidates(root, "rid", {}, {"a0001.webp": b"A"})

    assert remove_candidates(root, "rid") is True
    assert not candidate_dir(root, "rid").exists()
    #: 幂等：再删一次返回 False 而不是抛
    assert remove_candidates(root, "rid") is False


def test_read_candidate_missing_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        read_candidate(tmp_path / "candidates", "不存在")


# ============================================================ 2. 流水线产出


def test_pipeline_produces_candidates_by_default(tmp_path: Path) -> None:
    folder = _case_dir(tmp_path, "cand_default")
    export = write_export(folder, leaderboard_fixture())

    result = _run(export, folder)

    assert result.candidates is not None
    assert result.candidates["report_id"] == result.report_id
    assert result.candidates["meta"]["candidate"] is True
    assert result.candidates["meta"]["candidateTopN"] == 200


def test_with_candidates_false_yields_none(tmp_path: Path) -> None:
    """关掉开关就回到 v2 行为：不多算一份、也不多给一个字段。"""

    folder = _case_dir(tmp_path, "cand_off")
    export = write_export(folder, leaderboard_fixture())

    result = _run(export, folder, with_candidates=False)

    assert result.candidates is None
    assert result.candidate_avatars == {}


def test_candidate_pack_is_wider_but_same_shape(tmp_path: Path) -> None:
    """候选包与正式报告同形，差别只有 top_n 与头像表示。"""

    folder = _case_dir(tmp_path, "cand_wide")
    export = write_export(folder, leaderboard_fixture())

    result = _run(export, folder, top_n=2, candidate_top_n=50)

    report, cand = result.report, result.candidates
    assert set(report) <= set(cand)
    #: 候选包是**全量**（含默认关的试验档 struct/cross/qa），正式报告按默认值裁过
    #: 一遍 —— 所以正式报告是候选包的子集，顺序也保持候选包的相对次序。
    cand_order = list(cand["blocks"]["order"])
    assert set(report["blocks"]["items"]) <= set(cand["blocks"]["items"])
    assert set(report["blocks"]["order"]) <= set(cand_order)
    assert [key for key in cand_order if key in set(report["blocks"]["order"])] == list(
        report["blocks"]["order"]
    )
    assert cand["meta"]["top_n"] == 50
    assert report["meta"]["top_n"] == 2


def test_candidate_rows_are_not_truncated_by_report_top_n(tmp_path: Path) -> None:
    """分析项不按 meta.top_n 截断 —— top_n 只切旧榜，新体系的行由分析项自己定长。

    这条用例钉住的是「候选包与正式报告的行完全一致」：取舍界面拖榜长不该
    需要重新分析，也不该因为 top_n 小而丢掉一半行。
    """

    folder = _case_dir(tmp_path, "cand_width")
    export = write_export(folder, leaderboard_fixture())

    result = _run(export, folder, top_n=1, candidate_top_n=3)

    report_rows = result.report["blocks"]["items"]["msg.count"]["payload"]["rows"]
    cand_rows = result.candidates["blocks"]["items"]["msg.count"]["payload"]["rows"]
    assert report_rows
    assert cand_rows == report_rows


def test_candidate_words_are_wider_than_report_words(tmp_path: Path) -> None:
    folder = _case_dir(tmp_path, "cand_words")
    export = write_export(folder, leaderboard_fixture())

    result = _run(export, folder, top_words=3)

    assert len(result.report["topWords"]) <= len(result.candidates["topWords"])


def test_candidate_word_sample_is_trimmed(tmp_path: Path) -> None:
    """候选包的热词例句截到 30 字，正式报告仍留完整例句。"""

    folder = _case_dir(tmp_path, "cand_sample")
    export = write_export(folder, leaderboard_fixture())

    result = _run(export, folder)

    for row in result.candidates["topWords"]:
        assert len(str(row.get("sample") or "")) <= 30


def test_candidate_avatars_are_files_not_data_uris(tmp_path: Path) -> None:
    """候选包里 avatars 是 uin -> 文件名，正式报告才是 data URI。"""

    pytest.importorskip("PIL")
    png = _png_bytes()

    folder = _case_dir(tmp_path, "cand_avatar")
    export = write_export(folder, leaderboard_fixture())
    zip_path = folder / "avatars.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr("夜猫_10001.png", png)

    result = _run(export, folder, avatars_path=str(zip_path))

    assert result.report["avatars"]["10001"].startswith("data:image/webp;base64,")
    assert result.candidates["avatars"]["10001"] == "a0001.webp"
    assert list(result.candidate_avatars) == ["a0001.webp"]
    assert result.candidate_avatars["a0001.webp"].startswith(b"RIFF")


def test_candidate_pack_respects_privacy_policy(tmp_path: Path) -> None:
    """候选包走同一条 apply_privacy，hide_uin 时不得漏 uin。"""

    folder = _case_dir(tmp_path, "cand_privacy")
    export = write_export(folder, leaderboard_fixture())

    result = _run(export, folder, privacy_mode="public")

    cand = result.candidates
    assert cand["meta"]["privacy"]["mode"] == "public"
    for row in cand["senders"]:
        assert row["uin"] == ""
        assert str(row["name"]).startswith("群友")


def test_candidates_serialisable(tmp_path: Path) -> None:
    folder = _case_dir(tmp_path, "cand_json")
    export = write_export(folder, leaderboard_fixture())

    result = _run(export, folder)

    text = json.dumps(result.candidates, ensure_ascii=False)
    assert json.loads(text)["report_id"] == result.report_id


def test_candidate_pack_has_its_own_timings(tmp_path: Path) -> None:
    """候选包再跑一次 build_report，但耗时是**另算的一份**。

    pipeline 传的是 replace(timings)：build_report 会把 timings.render 当自己的
    计时器重写一遍，共用同一个对象就会把正式报告的数改坏。这里只能看到「两份都
    有完整的 12 个耗时键」，真正的隔离靠那段 replace —— 见 pipeline 段 12.5 注释。
    """

    folder = _case_dir(tmp_path, "cand_timing")
    export = write_export(folder, leaderboard_fixture())

    result = _run(export, folder)

    report_timings = result.report["meta"]["timings"]
    cand_timings = result.candidates["meta"]["timings"]
    assert set(report_timings) == set(cand_timings)
    assert "total" in report_timings and "total" in cand_timings
    assert all(value >= 0.0 for value in cand_timings.values())
