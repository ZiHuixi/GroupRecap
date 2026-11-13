"""Normalization and optional preprocessing repeat collapse."""
from app.measure.toolkit.chains import CollapseOptions, collapse_repeats, normalize_chain_text
from tests._helpers import TS_2026_10_27_0600Z, build, msg, text_element, user
BASE = TS_2026_10_27_0600Z

def _built(specs):
    """specs: [(uin, name, text, ts)] -> (normalized, identity index)。

    消息顺序即 specs 顺序（detect_chains 按位置推进，要求时间升序）。
    """

    raws = [
        msg(
            msg_id="m%d" % i,
            seq=i + 1,
            ts=ts,
            sender=user(uin, name),
            elements=[text_element(text)],
        )
        for i, (uin, name, text, ts) in enumerate(specs)
    ]
    return build(raws)


def _repeaters(text, count=5, base=BASE, step_ms=30_000, uin_start=20001):
    """count 个不同的人依次发同一句话，每条间隔 step_ms。"""

    return [
        (str(uin_start + i), "人%d" % i, text, base + i * step_ms)
        for i in range(count)
    ]


def test_normalize_chain_text_strips_all_whitespace_and_casefolds() -> None:
    assert normalize_chain_text("  收到 收到  AbC ") == "收到收到abc"


def test_normalize_chain_text_keeps_punctuation() -> None:
    """只去空白与大小写，不剥标点：不同语气的刷屏刻意不合并。"""

    assert normalize_chain_text("谢谢老板！") == "谢谢老板！"
    assert normalize_chain_text("谢谢老板！") != normalize_chain_text("谢谢老板")


def test_normalize_chain_text_handles_empty_and_blank() -> None:
    assert normalize_chain_text("") == ""
    assert normalize_chain_text("   \t\n ") == ""


def test_collapse_repeats_folds_a_chain_to_its_first_message() -> None:
    normalized, _ = _built(_repeaters("收到收到", count=5))
    kept, dropped, chain_count = collapse_repeats(
        normalized, options=CollapseOptions(min_count=3)
    )

    assert (len(kept), dropped, chain_count) == (1, 4, 1)
    assert kept[0].message_id == "m0"


def test_collapse_repeats_keeps_everything_below_min_count() -> None:
    normalized, _ = _built(_repeaters("收到收到", count=5))
    kept, dropped, chain_count = collapse_repeats(
        normalized, options=CollapseOptions(min_count=6)
    )

    assert (len(kept), dropped, chain_count) == (5, 0, 0)


def test_collapse_repeats_respects_its_own_window() -> None:
    """间隔 700 秒 > CollapseOptions.window_seconds(600) -> 不折叠。"""

    normalized, _ = _built(_repeaters("收到收到", step_ms=700 * 1000))
    kept, dropped, chain_count = collapse_repeats(
        normalized, options=CollapseOptions(min_count=3)
    )

    assert (len(kept), dropped, chain_count) == (5, 0, 0)


def test_collapse_repeats_keeps_unrelated_messages() -> None:
    specs = list(_repeaters("收到收到", count=5))
    specs.append(("30001", "路人", "完全不同的一句话", BASE + 10 * 60_000))
    normalized, _ = _built(specs)

    kept, dropped, chain_count = collapse_repeats(
        normalized, options=CollapseOptions(min_count=3)
    )

    assert (len(kept), dropped, chain_count) == (2, 4, 1)
    assert "完全不同的一句话" in [m.text for m in kept]
