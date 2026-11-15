# -*- coding: utf-8 -*-
"""分词封装（segment.py）单元测试。

这一层是**所有下游统计的地基**：词频、新词发现、拼词候选、梗榜都吃它的输出。
所以这里的坑也最多，先记在文件头：

* `known_words` 必须**先 initialize 再读**。jieba 的 FREQ 是惰性加载的，
  没加载时 len()==0，拼词候选的「a+b 已在词典里就跳过」这道过滤会静默失效
  （实测 inDict 从 97 掉到 0、候选从 681 涨到 778）。这不是性能问题，是**正确性**问题。
* **自定义词典绝不能写进模块级 jieba**。`jieba.add_word()` / `jieba.load_userdict()`
  改的是进程全局的 `jieba.dt`：A 报告加的词会留在进程里，让同一进程后续的
  每一个 Segmenter 都切出那个词（实测：加「青大骡德岛」之后，另一个新建的
  Segmenter 也切得出来）。segment.py 因此给带自定义词的实例配**私有 Tokenizer**。
  没有自定义词时仍走模块级共享实例，省掉约 0.5s 的词典加载。
* `max_token_length` 是**白名单式**的：超过上限的 token 直接丢。所以
  `max_token_length=0` 是「不限长」而不是「全部丢」，`limit <= 0` 走的就是这个分支。
* `cut_filtered` 只去**停用词表里有的词**。标点（「，」「。」）不在百度停用词表里，
  所以切出来照样在结果里 —— 别写「cut_filtered 只留实词」这种断言。
* 停用词表**必须显式传**给构造函数才会生效。`Segmenter()` 的 `_stopwords` 是空集，
  此时 `use_stopwords=True` 也是空转（pipeline 会自己 load_stopwords 传进来）。

全部用例只用构造出来的字符串，不读 exports/ 下的真实导出，也不断言 jieba 词典里
某个具体词的存在与否（词典版本会变）。
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

from app.measure.toolkit.segment import (
    DEFAULT_STOPWORDS_PATH,
    SegmentOptions,
    Segmenter,
    clean_text,
    is_emoji_char,
    is_junk_token,
    load_stopwords,
    split_sentences,
)

#: 一个 jieba 不认识的 6 字串（用生僻搭配，绝不可能是词典词）。
#: 用它来验证「自定义词典真的进到分词器里了」，而又不依赖词典内容。
RARE_WORD = "青大骡德岛"


# ------------------------------------------------------------------ 干净文本


def test_clean_text_strips_brackets_urls_and_whitespace() -> None:
    """方括号表情、链接、换行制表符都要在切词之前消失。"""

    assert clean_text("看这个https://x.com/a [微笑] 哈哈\n\t好") == "看这个 哈哈 好"


def test_clean_text_keeps_unclosed_bracket() -> None:
    """没有右括号的方括号不算表情，原样保留（宁可留符号也别吞正文）。"""

    assert clean_text("[微笑 你好") == "[微笑 你好"


def test_clean_text_handles_empty_and_blank() -> None:
    assert clean_text("") == ""
    assert clean_text("   \n\t ") == ""


def test_clean_text_keeps_plain_chinese_untouched() -> None:
    text = "今天天气不错，我们去打游戏吧"
    assert clean_text(text) == text


# ------------------------------------------------------------- 句读与垃圾判定


def test_split_sentences_drops_short_fragments() -> None:
    """长度 < 2 的碎片不当句子（「短」这种单字进新词发现只会添乱）。"""

    assert split_sentences("你好，世界！我很长。短") == ["你好", "世界", "我很长"]


def test_split_sentences_handles_empty_and_all_short() -> None:
    assert split_sentences("") == []
    assert split_sentences("a，b，c") == []


def test_split_sentences_splits_on_every_kind_of_separator() -> None:
    parts = split_sentences("甲甲，乙乙。丙丙！丁丁？戊戊、己己；庚庚：辛辛 壬壬\n癸癸")
    assert parts == ["甲甲", "乙乙", "丙丙", "丁丁", "戊戊", "己己", "庚庚", "辛辛", "壬壬", "癸癸"]


def test_is_junk_token_rejects_pure_digits_and_symbols() -> None:
    r"""垃圾词判据是「不含中文/英文字母且不是 emoji」。

    注意不能用 ^[\d\W]+$：\W 在 Unicode 下不匹配中文，会把「〇」「①」漏掉。
    """

    assert is_junk_token("") is True
    assert is_junk_token("123") is True
    assert is_junk_token("!!!") is True
    assert is_junk_token("。。。") is True
    assert is_junk_token("〇") is True
    assert is_junk_token("①") is True
    assert is_junk_token("　") is True, "全角空格也不是词"


def test_is_junk_token_keeps_chinese_english_and_emoji() -> None:
    assert is_junk_token("喵") is False
    assert is_junk_token("abc") is False
    assert is_junk_token("abc123") is False, "含字母就不是垃圾"
    assert is_junk_token("😂") is False, "纯 emoji 不算垃圾（表情帝榜要看）"
    assert is_junk_token("❤") is False


def test_is_emoji_char_requires_exactly_one_char() -> None:
    assert is_emoji_char("😂") is True
    assert is_emoji_char("❤") is True
    assert is_emoji_char("a") is False
    assert is_emoji_char("中") is False
    assert is_emoji_char("哈哈") is False, "多字符不算单个 emoji"
    assert is_emoji_char("") is False


# ------------------------------------------------------------------ 分词行为


@pytest.fixture(scope="module")
def seg() -> Segmenter:
    """不带自定义词典的分词器（走模块级共享实例，快）。"""

    return Segmenter(SegmentOptions(use_stopwords=False))


def test_backend_is_reported(seg: Segmenter) -> None:
    """backend 要么 jieba_fast 要么 jieba，不能是空串。"""

    assert seg.backend in ("jieba_fast", "jieba")


def test_cut_returns_tokens_without_whitespace(seg: Segmenter) -> None:
    tokens = seg.cut("今天天气不错")
    assert tokens, "正常中文句子不能被切空"
    assert all(token and not token.isspace() for token in tokens)
    assert "".join(tokens) == "今天天气不错", "切词不能丢字"


def test_cut_handles_empty_input(seg: Segmenter) -> None:
    assert seg.cut("") == []
    assert seg.cut("   ") == []
    assert seg.cut("\n\t") == []


def test_cut_strips_spaces_between_tokens(seg: Segmenter) -> None:
    assert seg.cut("a b") == ["a", "b"]


def test_cut_drops_tokens_longer_than_limit() -> None:
    """超长 token（实测有 200+ 字的粘连带）必须挡掉。

    造一个**确实是单个超长 token** 的输入：把它加进自定义词典，jieba 就会整体
    切出来，再由 max_token_length 决定留不留。自然文本里 jieba 会自己切碎，
    测不到这道闸门。
    """

    long_word = "啊" * 25
    limit = SegmentOptions().max_token_length
    assert len(long_word) > limit

    dropped = Segmenter(SegmentOptions(use_stopwords=False, extra_words=(long_word,)))
    assert dropped.cut(long_word) == [], "超过 max_token_length 的 token 要整条丢掉"

    kept = Segmenter(SegmentOptions(use_stopwords=False, extra_words=(long_word,), max_token_length=30))
    assert kept.cut(long_word) == [long_word], "放宽上限之后就要保留"

    assert all(len(t) <= limit for t in Segmenter(SegmentOptions(use_stopwords=False)).cut("啊" * 200))


def test_cut_with_zero_limit_means_unlimited(seg: Segmenter) -> None:
    """max_token_length=0 是「不限长」，不是「全部丢弃」。"""

    long_text = "啊" * 25
    unlimited = Segmenter(SegmentOptions(use_stopwords=False, max_token_length=0))
    tokens = unlimited.cut(long_text)
    assert tokens, "limit<=0 走的是不限长分支"
    assert "".join(tokens) == long_text


def test_cut_clean_applies_cleaning_first(seg: Segmenter) -> None:
    tokens = seg.cut_clean("看这个https://x.com/a [微笑] 哈哈\n\t好")
    joined = "".join(tokens)
    assert "http" not in joined
    assert "微笑" not in joined


def test_cut_filtered_drops_stopwords_only() -> None:
    """停用词表要显式传才生效；标点不在表里所以会留下。"""

    segmenter = Segmenter(SegmentOptions(use_stopwords=True), stopwords={"我们"})
    assert segmenter.cut_filtered("我们今天去吃饭") == ["今天", "去", "吃饭"]


def test_cut_filtered_keeps_punctuation() -> None:
    """标点不在百度停用词表里 —— 别指望 cut_filtered 只剩实词。"""

    assert load_stopwords()
    assert "，" not in load_stopwords(), "这条断言锁的是停用词表的实际内容"
    segmenter = Segmenter(SegmentOptions(use_stopwords=True), stopwords=load_stopwords())
    assert "，" in segmenter.cut_filtered("今天天气不错，我们去打游戏吧")


def test_cut_filtered_without_stopwords_is_a_noop(seg: Segmenter) -> None:
    """没传 stopwords 时 use_stopwords=True 也是空转。"""

    assert seg.cut_filtered("我们今天") == seg.cut("我们今天")


def test_cut_filtered_with_use_stopwords_false_keeps_everything() -> None:
    segmenter = Segmenter(SegmentOptions(use_stopwords=False), stopwords={"我们"})
    assert "我们" in segmenter.cut_filtered("我们今天去吃饭")


def test_filter_stopwords_works_on_token_lists() -> None:
    segmenter = Segmenter(SegmentOptions(use_stopwords=True), stopwords={"我们"})
    assert segmenter.filter_stopwords(["我们", "今天", "a"]) == ["今天", "a"]
    assert segmenter.filter_stopwords([]) == []


def test_cut_filtered_handles_empty_input(seg: Segmenter) -> None:
    assert seg.cut_filtered("") == []


# ------------------------------------------------------------------ 词典隔离


def test_known_words_is_populated_and_read_only(seg: Segmenter) -> None:
    """known_words 必须先 initialize 再读，否则 len()==0（会让拼词过滤静默失效）。"""

    known = seg.known_words
    assert len(known) > 100000, "jieba 词典至少十万量级"
    assert known.get("我们", 0) > 0


def test_extra_words_do_not_leak_into_other_segmenters() -> None:
    """自定义词只能进本实例（这条用例锁的就是曾经的全局污染 bug）。

    原实现直接调 `jieba.add_word`，改的是进程级 `jieba.dt`：新建一个
    Segmenter 也能切出那个词。现在改成私有 Tokenizer。
    """

    with_extra = Segmenter(SegmentOptions(use_stopwords=False, extra_words=(RARE_WORD,)))
    assert with_extra.cut(RARE_WORD) == [RARE_WORD], "本实例要能整体切出自定义词"

    fresh = Segmenter(SegmentOptions(use_stopwords=False))
    assert fresh.cut(RARE_WORD) != [RARE_WORD], "别的实例不能被污染"
    assert RARE_WORD not in fresh.known_words, "自定义词不能进共享词典"


def test_extra_words_are_visible_in_known_words() -> None:
    """带自定义词的实例，known_words 要反映私有词典。"""

    with_extra = Segmenter(SegmentOptions(use_stopwords=False, extra_words=(RARE_WORD,)))
    assert with_extra.known_words.get(RARE_WORD, 0) > 0


def test_user_dict_paths_are_loaded_privately(tmp_path: Path) -> None:
    dict_path = tmp_path / "user.dict"
    dict_path.write_text("%s 5 n\n" % RARE_WORD, encoding="utf-8")
    segmenter = Segmenter(SegmentOptions(use_stopwords=False, user_dict_paths=(str(dict_path),)))
    assert segmenter.cut("%s白开水" % RARE_WORD)[0] == RARE_WORD

    fresh = Segmenter(SegmentOptions(use_stopwords=False))
    assert RARE_WORD not in fresh.known_words


def test_missing_user_dict_raises() -> None:
    """词典文件不存在要立刻报错，而不是静默跑一份错的词典。"""

    missing = os.path.join(tempfile.gettempdir(), "groupreport_no_such_dict.txt")
    with pytest.raises(FileNotFoundError):
        Segmenter(SegmentOptions(user_dict_paths=(missing,)))


# ------------------------------------------------------------------ 停用词表


def test_stopwords_file_is_bundled_and_non_trivial() -> None:
    assert DEFAULT_STOPWORDS_PATH.exists(), "随包的停用词表必须在"
    words = load_stopwords()
    assert len(words) > 1000
    assert "的" in words
    assert "我们" in words


def test_load_stopwords_skips_comments_and_blanks() -> None:
    words = load_stopwords()
    assert "" not in words
    assert not any(word.startswith("#") for word in words)


def test_load_stopwords_missing_file_returns_empty_set() -> None:
    """文件不存在返回空集而不是抛错：停用词只是「少一层过滤」。"""

    missing = os.path.join(tempfile.gettempdir(), "groupreport_no_stopwords.txt")
    assert load_stopwords(missing) == frozenset()


def test_load_stopwords_is_cached() -> None:
    assert load_stopwords() is load_stopwords()


def test_load_stopwords_reads_custom_file(tmp_path: Path) -> None:
    path = tmp_path / "stop.txt"
    path.write_text("\ufeff# 注释\n\n甲\n乙\n", encoding="utf-8")
    assert load_stopwords(str(path)) == frozenset({"甲", "乙"})

# ------------------------------------------------------------------ 切词缓存
#: 缓存是纯优化，但它有两条必须钉住的语义：返回的 list 归调用方所有（改了不能
#: 影响下一次），以及到上限必须真的清空（否则就是内存泄漏）。


def test_cut_cache_returns_fresh_list_each_time() -> None:
    segmenter = Segmenter(SegmentOptions())
    first = segmenter.cut("今天版本真的很好玩")
    assert first, "先确认这句确实切得出来"
    first.append("调用方塞进去的脏数据")
    second = segmenter.cut("今天版本真的很好玩")
    assert second == [t for t in second if t != "调用方塞进去的脏数据"], (
        "缓存存的必须是 tuple，命中时要复制成新 list；"
        "否则调用方就地修改会把缓存污染掉"
    )


def test_cut_cache_hit_and_miss_agree() -> None:
    segmenter = Segmenter(SegmentOptions())
    text = "破防了兄弟们，这个版本真的顶"
    cold = segmenter.cut(text)
    warm = segmenter.cut(text)
    assert cold == warm


def test_cut_cache_skips_very_long_text() -> None:
    """超过 CACHE_MAX_TEXT 的文本不进缓存：长文极少重复，缓存只占内存。"""

    segmenter = Segmenter(SegmentOptions())
    long_text = "内卷" * (Segmenter.CACHE_MAX_TEXT // 2 + 10)
    assert len(long_text) > Segmenter.CACHE_MAX_TEXT
    segmenter.cut(long_text)
    assert not segmenter._cache, "超长文本不该进缓存"


def test_cut_cache_clears_when_full() -> None:
    """到条数上限时整体清空（不做逐条 LRU），语义是「装不下就重来」。

    上限改在**子类**上而不是实例上：Segmenter 用了 __slots__，实例属性塞不进去，
    而这正是我们要的 —— 缓存上限是类级策略，不该被某个实例临时改掉。
    """

    class TinyCacheSegmenter(Segmenter):
        CACHE_MAX_ENTRIES = 3

    segmenter = TinyCacheSegmenter(SegmentOptions())
    for index in range(3):
        segmenter.cut("第%d条测试文本" % index)
    assert len(segmenter._cache) == 3
    segmenter.cut("第四条测试文本")
    assert len(segmenter._cache) == 1, "到上限必须清空后重来，不能无限增长"


def test_clear_cache_empties_it() -> None:
    segmenter = Segmenter(SegmentOptions())
    segmenter.cut("清空我")
    assert segmenter._cache
    segmenter.clear_cache()
    assert not segmenter._cache
    assert segmenter._cache_chars == 0


def test_warm_up_returns_seconds_and_does_not_raise() -> None:
    """预热只提速，不许因为它失败而让服务起不来。"""

    from app.measure.toolkit.segment import warm_up

    seconds = warm_up()
    assert seconds >= 0.0

@pytest.mark.parametrize('link', [
    'https://www.bilibili.com/video/BV123?source=share',
    'HTTP://B23.TV/123456?source=share', 'www.bilibili.com/?source=test',
    'b23.tv/123456', 'bilibili.com/video/BV123?source=share',
])
def test_all_segment_entry_points_drop_url_components(seg, link):
    for cut in (seg.cut, seg.cut_clean, seg.cut_filtered):
        words = cut('前文 ' + link + ' 后文')
        joined = ''.join(words).lower()
        assert '前文' in joined and '后文' in joined
        assert not any(word in joined for word in ('source', 'bilibili', '123456', 'share', 'http'))


def test_urls_preserve_neighboring_chinese_and_ordinary_english(seg):
    from app.measure.toolkit.text_clean import strip_urls
    assert strip_urls('链接https://b23.tv/abcd，接着聊') == '链接 ，接着聊'
    assert 'source' in seg.cut('source bilibili')
    assert 'bilibili' in seg.cut('source bilibili')


def test_dictionary_cache_is_project_local_for_both_tokenizers(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.infra import paths
    import app.measure.toolkit.segment as segment
    fake_paths = SimpleNamespace(cache=tmp_path / 'project' / 'cache')
    monkeypatch.setattr(paths, 'get', lambda: fake_paths)
    plain = Segmenter()
    private = Segmenter(SegmentOptions(extra_words=('自己的词典',)))
    expected = str(fake_paths.cache / 'jieba')
    assert plain._jieba.dt.tmp_dir == expected
    assert private._tokenizer.tmp_dir == expected
    assert (fake_paths.cache / 'jieba' / 'jieba.cache').is_file()
