"""Case-insensitive lexical identity cannot make saved rules ambiguous."""
import pytest

from app.declare.input_settings import input_settings


@pytest.mark.parametrize('settings', [
    {'mergedWords': {'gpt': '甲', 'GPT': '乙'}},
    {'mergedWords': {'a': 'B', 'b': '甲'}},
    {'mergedWords': {'a': 'B', 'b': 'A'}},
    {'joinedWords': ['GPT助手'], 'splitWords': {'gpt助手': ['gpt', '助手']}},
    {'joinedWords': ['GPT'], 'mergedWords': {'gpt': '助手'}},
    {'splitWords': {'GPT助手': ['GP', 'T助手'], 'gpt助手': ['gpt', '助手']}},
])
def test_case_collisions_cannot_silently_choose_a_rule_by_insertion_order(settings):
    with pytest.raises(ValueError):
        input_settings(settings)


def test_explicit_display_case_and_already_flattened_targets_remain_valid():
    settings = {'mergedWords': {'gpt': 'GPT', '大模型': 'GPT'}}
    assert input_settings(settings)['mergedWords'] == settings['mergedWords']
    splits = {'GPT助手': ['GPT', '助手'], 'gpt助手': ['gpt', '助手']}
    assert input_settings({'splitWords': splits})['splitWords'] == splits
