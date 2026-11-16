"""Word counts use contiguous original spans even after lexical filtering."""
from collections import Counter

import pytest

from app.measure.toolkit.words import WordMiner, WordMiningOptions


def miner():
    return WordMiner(WordMiningOptions(new_word_min_freq=100, merge_min_freq=2))


@pytest.mark.parametrize("text", ["苹果 香蕉", "苹果和香蕉", "苹果，香蕉", "苹果https://example.com香蕉"])
def test_removed_content_never_creates_merge_adjacency(text):
    result = miner().discover([text] * 5, [["苹果", "香蕉"]] * 5)
    assert "苹果香蕉" not in result.merged
    assert result.word_freq == Counter({"苹果": 5, "香蕉": 5})


def test_real_match_elsewhere_in_same_message_does_not_license_phantom_counts():
    text = "苹果香蕉，苹果 香蕉，苹果和香蕉"
    words = ["苹果", "香蕉", "，", "苹果", "香蕉", "，", "苹果", "香蕉"]
    result = miner().discover([text] * 5, [words] * 5, senders_per_text=["member"] * 5)
    assert result.merged["苹果香蕉"][2] == 5
    assert result.word_freq["苹果香蕉"] == 5
    assert result.word_freq["苹果"] == result.word_freq["香蕉"] == 10
    assert result.word_contributors["苹果香蕉"] == Counter({"member": 5})


def test_unknown_token_fails_closed_without_shifted_neighbor_alignment():
    words = ["苹果", "未知", "香蕉", "苹果", "香蕉"]
    result = miner().discover(["苹果 香蕉，苹果香蕉"] * 5, [words] * 5)
    assert result.merged["苹果香蕉"][2] == 5
    assert result.word_freq["苹果香蕉"] == 5
    assert result.word_freq["苹果"] == result.word_freq["香蕉"] == 5


def test_protected_split_indices_remain_original_indices_after_gap_alignment():
    text = "苹果 香蕉，苹果香蕉"
    words = ["苹果", "香蕉", "，", "苹果", "香蕉"]
    result = miner().discover([text] * 5, [words] * 5,
                              protected_token_spans=[{3, 4}] * 5)
    assert "苹果香蕉" in result.merged
    assert result.word_freq["苹果香蕉"] == 0
    assert result.word_freq["苹果"] == result.word_freq["香蕉"] == 10


def test_ambiguous_omitted_larger_token_keeps_original_counts_conservatively():
    # 原序列的「香蕉苹果」被排除后，首次「苹果」同形出现让偏移无法复原。
    # 当前接口宁可漏一次自动合并，也不把原 token 次数丢掉或额外增加。
    result = miner().discover(["香蕉苹果苹果香蕉"] * 5, [["苹果", "香蕉"]] * 5)
    assert "苹果香蕉" not in result.merged
    assert result.word_freq == Counter({"苹果": 5, "香蕉": 5})
