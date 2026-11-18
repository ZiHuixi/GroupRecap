"""Boundary completion learns literal dependencies without expression-specific lists."""

from app.measure.toolkit.shortmeme import ShortMemeOptions, mine_short_memes


def mine(tokens, **options):
    return mine_short_memes(
        ["".join(row) for row in tokens], tokens,
        ["member-%d" % (index % 4) for index in range(len(tokens))],
        [False] * len(tokens), options=ShortMemeOptions(**options),
    )


def test_constant_right_extension_completes_fragment_despite_diverse_full_contexts():
    endings = ["春天", "夏日", "秋风", "冬雪", "星光", "月色", "小河", "森林",
               "白云", "山谷", "清晨", "深夜"]
    result = mine([["蓝", "鲸", "鱼", ending] for ending in endings])
    items = {row.text: row for row in result.items}
    assert "蓝鲸" not in items
    assert items["蓝鲸鱼"].occ == 12
    assert items["蓝鲸鱼"].frame_share < 0.5
    assert items["蓝鲸鱼"].boundary_completion == {
        "source": "蓝鲸", "left": "", "right": "鱼", "share": 1.0,
    }
    assert sum(result.candidate_usage["蓝鲸鱼"].values()) == 12


def test_constant_left_extension_is_completed_from_data_too():
    beginnings = ["春天", "夏日", "秋风", "冬雪", "星光", "月色", "小河", "森林",
                  "白云", "山谷", "清晨", "深夜"]
    result = mine([[beginning, "云", "海", "星"] for beginning in beginnings])
    items = {row.text: row for row in result.items}
    assert "海星" not in items
    assert items["云海星"].occ == 12
    assert items["云海星"].boundary_completion["left"] == "云"


def test_completion_can_end_inside_a_token_without_changing_contiguous_evidence():
    endings = ['春风', '夏雨', '秋叶', '冬雪', '星光', '月色', '小河', '森林', '白云', '山谷', '清晨']
    tokens = [["蓝", "鲸", "鱼", ending] for ending in endings]
    tokens.append(["蓝", "鲸", "鱼游", "远方"])
    result = mine(tokens)
    item = next(item for item in result.items if item.text == "蓝鲸鱼")
    assert item.occ == 12
    assert item.boundary_completion["share"] == 1.0


def test_majority_is_insufficient_when_many_messages_have_different_continuations():
    tokens = [["蓝", "鲸", "鱼"] for _ in range(8)]
    tokens += [["蓝", "鲸", suffix] for suffix in ("船", "鸟", "树", "花")]
    result = mine(tokens)
    item = next(item for item in result.items if item.text == "蓝鲸")
    assert item.occ == 12
    assert item.boundary_completion is None


def test_punctuation_and_removed_content_cannot_be_used_to_complete_a_boundary():
    for barrier in ("，", ""):
        result = mine([["蓝", "鲸", barrier, "鱼"] for _ in range(12)])
        item = next(item for item in result.items if item.text == "蓝鲸")
        assert item.boundary_completion is None


def test_two_occurrences_with_different_continuations_do_not_create_fake_certainty():
    result = mine([["蓝", "鲸", "鱼", "，", "蓝", "鲸"] for _ in range(12)])
    item = next(item for item in result.items if item.text == "蓝鲸")
    assert item.boundary_completion is None


def test_partial_optional_prefix_cannot_leave_a_strong_outer_dependency():
    # The inner prefix is present everywhere; its own prefix is too variable
    # for 90% completion but still proves the completed expression is embedded.
    tokens = [[prefix, '云', '海', '星', '，'] for prefix in ['高'] * 8 + ['低'] * 4]
    from types import SimpleNamespace
    from app.measure.toolkit.shortmeme import _complete_boundaries

    items = [SimpleNamespace(text='海星', variants=[{'text': '海星', 'count': 12}], occ=12)]
    completions = _complete_boundaries(items, tokens, ShortMemeOptions(), {})
    assert not completions
    assert items == []


def test_four_character_extension_limit_cannot_create_a_truncated_candidate():
    result = mine([['蓝', '鲸', '甲乙丙丁戊', '，']] * 12)
    assert all(item.text not in {'蓝鲸', '蓝鲸甲乙丙丁'} for item in result.items)


def test_natural_edges_are_not_counted_as_a_shared_residual_character():
    result = mine([['蓝', '鲸', '鱼', '，']] * 12)
    item = next(item for item in result.items if item.text == '蓝鲸鱼')
    assert item.occ == 12
    assert item.boundary_completion['right'] == '鱼'


def test_optional_suffix_family_completes_a_shared_prefix_without_losing_variants():
    from app.measure.toolkit.shortmeme import ShortMeme, _complete_boundaries, _independent_support

    tokens = [['蓝', '鲸', '鱼', '啊', '，']] * 14 + [['蓝', '鲸', '鱼', '呢', '，']] * 12
    items = [ShortMeme(text='鲸鱼', occ=26, senders=4, frame_share=1., frame='蓝◇',
                       in_dict=False, jieba_freq=0, link_ratio=0.,
                       variants=[{'text': '鲸鱼', 'count': 26}, {'text': '鲸鱼啊', 'count': 14},
                                 {'text': '鲸鱼呢', 'count': 12}])]
    options = ShortMemeOptions()
    completions = _complete_boundaries(items, tokens, options, {})
    kept, _support = _independent_support(items, tokens, ['m%d' % (i % 4) for i in range(26)],
                                        [False] * 26, [''.join(row) for row in tokens], options, completions)
    item = kept[0]
    assert item.text == '蓝鲸鱼' and item.occ == 26
    assert {variant['text'] for variant in item.variants} == {'蓝鲸鱼', '蓝鲸鱼啊', '蓝鲸鱼呢'}
    assert item.boundary_completion['left'] == '蓝'


def test_two_completed_sources_share_positions_without_sharing_support():
    from app.measure.toolkit.shortmeme import ShortMeme, _independent_support

    def item(text):
        return ShortMeme(text=text, occ=20, senders=4, frame_share=1., frame='◇',
                         in_dict=False, jieba_freq=0, link_ratio=0.,
                         variants=[{'text': text, 'count': 20}],
                         boundary_completion={'source': text, 'left': '', 'right': '', 'share': 1.})

    # Two distinct original token anchors complete into overlapping forms.
    # Fourteen longer uses cover the short form; six separate uses survive.
    tokens = [['云', '海', '星', '光', '，']] * 14 + [['云', '海', '星', '，']] * 6
    texts = [''.join(row) for row in tokens]
    kept, support = _independent_support(
        [item('云海星'), item('云海星光')], tokens,
        ['member-%d' % (index % 4) for index in range(20)], [False] * 20, texts,
        ShortMemeOptions(min_occ=6),
        completions={'海星': ('云海星', '云', ''), '星光': ('云海星光', '云海', '')},
    )
    counts = {row.text: row.occ for row in kept}
    assert counts == {'云海星': 6, '云海星光': 14}
    assert set(support.indices('云海星')).isdisjoint(support.indices('云海星光'))


def test_major_fixed_branch_owns_only_its_positions_and_keeps_independent_remainder():
    surroundings = ['春天', '夏日', '秋风', '冬雪', '星光', '月色', '小河', '森林',
                    '白云', '山谷', '清晨', '深夜', '晴空', '细雨', '远山', '绿草',
                    '飞鸟', '长夜', '晨曦', '晚霞']
    tokens = [[outside, '云', '海', '星', '，'] for outside in surroundings]
    tokens += [['海', '星', '，']] * 12
    result = mine(tokens)
    items = {item.text: item for item in result.items}
    assert items['云海星'].occ == 20
    assert items['海星'].occ == 12
    assert items['云海星'].boundary_completion == {
        'source': '海星', 'left': '云', 'right': '', 'share': .625,
    }
    assert sum(result.candidate_usage['云海星'].values()) == 20
    assert sum(result.candidate_usage['海星'].values()) == 12


def test_ascii_continuation_is_not_a_natural_boundary_for_short_completion():
    from types import SimpleNamespace
    from app.measure.toolkit.shortmeme import _complete_boundaries

    items = [SimpleNamespace(text='海星', variants=[{'text': '海星', 'count': 12}], occ=12)]
    assert not _complete_boundaries(items, [['海', '星', 'abcde', '，']] * 12,
                                    ShortMemeOptions(), {})
    assert items == []


def test_fixed_branch_must_have_its_own_sender_and_link_eligibility():
    from app.measure.toolkit.shortmeme import ShortMeme, _complete_boundaries

    def item():
        return ShortMeme('海星', 32, 4, .5, '云◇', False, 0, 0.,
                         variants=[{'text': '海星', 'count': 32}])

    tokens = [[prefix, '云', '海', '星', '，'] for prefix in
              ['春天', '夏日', '秋风', '冬雪', '星光', '月色', '小河', '森林', '白云', '山谷'] * 2]
    tokens += [['海', '星', '，']] * 12
    senders = ['solo'] * 20 + ['member%d' % (i % 4) for i in range(12)]
    items = [item()]
    assert not _complete_boundaries(items, tokens, ShortMemeOptions(), {}, sender_keys=senders)
    assert len(items) == 1 and items[0].text == '海星'
    items = [item()]
    assert not _complete_boundaries(items, tokens, ShortMemeOptions(), {},
                                    has_link=[True] * 20 + [False] * 12)
    assert len(items) == 1 and items[0].text == '海星'
