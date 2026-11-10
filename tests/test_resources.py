from tests._helpers import build, leaderboard_fixture


def test_resource_stats_report_kind_counts_and_sizes() -> None:
    from app.measure.toolkit.extra import compute_resource_stats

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
