# -*- coding: utf-8 -*-
"""导入层测试（Phase A 回归）。

这组用例是 _archive/old-trees/proto/tests/test_ingest.py 的正式版：断言一条没删，夹具抽到
tests/_helpers.py。它们覆盖的是**踩过的坑**，不是想当然的行为：

  1. 时间戳是毫秒、小时按 Asia/Shanghai(+8) 换算
  2. 纯图消息的 msg.type 仍是 "text"，必须靠 elements 判成 IMAGE
  3. uin 缺失的系统消息（真实数据 3,870 条那一类）
  4. 一个 uin 多张群名片 -> 归并成 1 个人、aliases 全在
  5. bot 识别（名字信号 / 模板信号 / 反例：真人复读 100% 也不能误杀）

外加过滤独立开关、14 榜全非空、exclude_keys、垃圾词判据、QCE 读取/流式/limit。
全部合成数据，不依赖 63.7 MiB 真实导出。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.segment import SegmentOptions, Segmenter, is_junk_token
from app.core.stats import LEADERBOARD_TITLES, compute_leaderboards
from app.core.words import WordMiner, WordMiningOptions
from app.ingest.elements import summarize_elements
from app.ingest.filters import FilterRules, apply_filters, detect_bots
from app.ingest.identity import build_identity_index
from app.ingest.models import MessageKind, hour_from_ms
from app.ingest.qce import load_export, normalize_message
from tests._helpers import (
    TS_2026_10_27_0600Z,
    at_element,
    build,
    face_element,
    forward_element,
    image_element,
    leaderboard_fixture,
    market_face_element,
    msg,
    reply_element,
    system_element,
    text_element,
    user,
    write_export,
)


# ------------------------------------------------------- 1. 时间戳与小时换算


def test_timestamp_is_milliseconds_and_hour_is_utc_plus_8() -> None:
    """timestamp 是毫秒；小时按 +8 算，不是按 UTC 也不是按秒。"""

    assert hour_from_ms(TS_2026_10_27_0600Z) == 14  # 06:00Z -> 14:00 +8
    assert hour_from_ms(TS_2026_10_27_0600Z + 3_600_000) == 15
    # 跨日：16:00Z -> 次日 00:00 +8
    assert hour_from_ms(TS_2026_10_27_0600Z + 10 * 3_600_000) == 0

    raw = msg(
        msg_id="m1",
        seq=1,
        ts=TS_2026_10_27_0600Z,
        sender=user("10001", "甲"),
        elements=[text_element("你好")],
    )
    message = normalize_message(raw, 0)
    assert message.timestamp_ms == TS_2026_10_27_0600Z
    assert message.hour == 14

    # 若把毫秒当秒、或忘了 +8，这两个断言会立刻炸
    assert message.timestamp_ms > 10**12
    assert message.hour != 6


# ----------------------------------------------------------- 2. 纯图消息类型


def test_pure_image_message_is_image_even_if_declared_text() -> None:
    """msg.type 不可靠：纯图消息 declared type 仍是 "text"，必须靠 elements 判。"""

    raw = msg(
        msg_id="m1",
        seq=1,
        ts=TS_2026_10_27_0600Z,
        sender=user("10001", "甲"),
        elements=[image_element()],
        declared_type="text",
        text="[图片]",
    )
    message = normalize_message(raw, 0)
    assert message.kind is MessageKind.IMAGE
    assert message.image_count == 1
    assert message.sticker_count == 0
    # 正文必须来自 text 元素（这里没有），不能是 content.text 的占位符
    assert message.text == ""
    assert "[图片]" not in message.text


def test_sticker_is_not_counted_as_image() -> None:
    """subType=sticker 走表情包，不能进「图片狂魔」。"""

    raw = msg(
        msg_id="m1",
        seq=1,
        ts=TS_2026_10_27_0600Z,
        sender=user("10001", "甲"),
        elements=[image_element("sticker")],
    )
    message = normalize_message(raw, 0)
    assert message.kind is MessageKind.STICKER
    assert message.image_count == 0
    assert message.sticker_count == 1


def test_face_and_market_face_are_counted_separately() -> None:
    """H-0：QQ 自带表情与商城表情是两种元素，必须分开计数。

    旧版把两者合成一个 face_count（实测 kept 里合计 987 = 800 + 187），
    导致「自带表情用了多少」根本拿不到。
    """

    raw = msg(
        msg_id="m1",
        seq=1,
        ts=TS_2026_10_27_0600Z,
        sender=user("10001", "甲"),
        elements=[face_element(), face_element("2", "[撇嘴]"), market_face_element()],
    )
    message = normalize_message(raw, 0)
    assert message.kind is MessageKind.FACE
    assert message.face_count == 2
    assert message.market_face_count == 1


def test_market_face_alone_still_classifies_as_face() -> None:
    """只有商城表情时也要判成 FACE（不能掉进「其它」）。"""

    summary = summarize_elements(
        [market_face_element()], is_system=False, declared_type="text"
    )
    assert summary.kind is MessageKind.FACE
    assert summary.face_count == 0
    assert summary.market_face_count == 1


def test_text_element_wins_over_declared_type() -> None:
    summary = summarize_elements([text_element("在吗")], is_system=False, declared_type="json")
    assert summary.kind is MessageKind.TEXT
    assert summary.text == "在吗"


# --------------------------------------------------------- 3. uin 缺失的系统消息


def test_system_message_without_uin() -> None:
    """uin 缺失的 3870 条全是系统消息；它们不该被当成某个真实用户。"""

    raw = msg(
        msg_id="m1",
        seq=1,
        ts=TS_2026_10_27_0600Z,
        sender={"uid": "u_sys", "name": "系统消息", "nickname": "系统消息"},
        elements=[system_element(17, "甲 拍了拍 乙")],
        declared_type="system",
        system=True,
    )
    message = normalize_message(raw, 0)
    assert message.sender.uin is None
    assert message.is_system is True
    assert message.kind is MessageKind.SYSTEM
    assert message.system_subtype == 17

    normalized, identity = build([raw])
    key = identity.key_of(message.sender)
    # 没有 uin、只有 uid -> 落到 uid:<uid>，绝不能变成空 key 或 "None"
    assert key == "uid:u_sys"
    assert key in identity.senders
    assert identity.senders[key].uin is None


def test_null_uin_zero_is_not_a_real_person() -> None:
    """uin 会退化成字符串 "0"（16 条撤回消息）；同 uid 的真实 uin 要能回填。"""

    messages = [
        msg(
            msg_id="m1",
            seq=1,
            ts=TS_2026_10_27_0600Z,
            sender=user("3131352968", "晦夕", uid="u_A"),
            elements=[text_element("撤回前")],
        ),
        msg(
            msg_id="m2",
            seq=2,
            ts=TS_2026_10_27_0600Z + 1000,
            sender={"uin": "0", "uid": "u_A", "name": "晦夕"},
            elements=[system_element(1, "你撤回了一条消息")],
            declared_type="system",
            system=True,
            recalled=True,
        ),
    ]
    normalized, identity = build(messages)
    keys = {identity.key_of(m.sender) for m in normalized}
    assert keys == {"3131352968"}, "uin=0 的消息必须靠 uid 回填到真实 uin"
    assert identity.null_uin_messages == 1


# ------------------------------------------------------------- 4. 身份归并


def test_multiple_group_cards_merge_into_one_sender() -> None:
    """uin 3131352968 有 6 种群名片 -> 1 个人、6 个别名。"""

    cards = [
        "晦夕（He/Him/他）",
        "凶狠晦夕",
        "永雏晦夕",
        "晦夕（亡师李文亚）",
        "晦夕（尽孝黑豹中）",
        "21岁无孩宝爸自学西医中",
    ]
    messages = [
        msg(
            msg_id="m%d" % i,
            seq=i,
            ts=TS_2026_10_27_0600Z + i * 1000,
            sender=user("3131352968", card, nickname="晦夕", group_card=card),
            elements=[text_element("第 %d 条" % i)],
        )
        for i, card in enumerate(cards, start=1)
    ]
    normalized, identity = build(messages)

    assert len(identity.senders) == 1
    sender = identity.senders["3131352968"]
    assert sender.uin == "3131352968"
    assert len(sender.group_cards) == 6
    assert set(sender.group_cards) == set(cards)
    # aliases = 群名片 + 昵称 + 备注 + name，去重后 7 个（6 张名片 + 1 个昵称）
    assert "晦夕" in sender.aliases
    for card in cards:
        assert card in sender.aliases
    assert sender.display_name in cards  # 展示名必须是某张真实群名片
    assert identity.merged_keys == ("3131352968",)
    assert identity.raw_multi_card_uins == ("3131352968",)


def test_same_uin_different_uid_still_one_person() -> None:
    """同一个 uin 换了 uid（实测有 11 个 uid 出现两种 uin）仍归为 1 人。"""

    messages = [
        msg(
            msg_id="m1",
            seq=1,
            ts=TS_2026_10_27_0600Z,
            sender=user("2761493391", "NuanFuBot_9178", uid="u_old"),
            elements=[text_element("旧 uid")],
        ),
        msg(
            msg_id="m2",
            seq=2,
            ts=TS_2026_10_27_0600Z + 1000,
            sender=user("2761493391", "NuanFuBot_9178", uid="u_new"),
            elements=[text_element("新 uid")],
        ),
    ]
    _, identity = build(messages)
    assert len(identity.senders) == 1
    assert identity.senders["2761493391"].message_count == 2


def test_display_name_falls_back_to_nickname_then_key() -> None:
    messages = [
        msg(
            msg_id="m1",
            seq=1,
            ts=TS_2026_10_27_0600Z,
            sender={"uin": "123456", "uid": "u_x", "name": "", "nickname": "只有昵称"},
            elements=[text_element("hi")],
        ),
        msg(
            msg_id="m2",
            seq=2,
            ts=TS_2026_10_27_0600Z + 1000,
            sender={"uin": "654321", "uid": "u_y"},
            elements=[text_element("hi")],
        ),
    ]
    _, identity = build(messages)
    assert identity.senders["123456"].display_name == "只有昵称"
    assert identity.senders["654321"].display_name == "654321"


# --------------------------------------------------------------- 5. bot 识别


def test_bot_detected_by_name_signal() -> None:
    messages = [
        msg(
            msg_id="m1",
            seq=1,
            ts=TS_2026_10_27_0600Z,
            sender=user("2854196310", "Q群管家"),
            elements=[text_element("欢迎大佬加入群聊！欢迎新人积极水群～")],
        ),
        msg(
            msg_id="m2",
            seq=2,
            ts=TS_2026_10_27_0600Z + 1000,
            sender=user("10001", "真人"),
            elements=[text_element("欢迎欢迎")],
        ),
    ]
    normalized, identity = build(messages)
    bots = detect_bots(normalized, identity)
    assert [b.uin for b in bots] == ["2854196310"]
    # 改名之后 reason 带硬/软分层，不再是笼统的 name:
    assert "name-hard:管家" in bots[0].reasons


def test_bot_detected_by_template_ratio() -> None:
    """名字看不出来（示例甲），但 B 站推送模板占 28% -> 判 bot。"""

    messages = []
    for i in range(20):
        if i < 8:
            body = "【战鹰】二创 UP主：某某 点赞：12 投币：3"
        else:
            body = "普通聊天第 %d 句" % i
        messages.append(
            msg(
                msg_id="m%d" % i,
                seq=i,
                ts=TS_2026_10_27_0600Z + i * 1000,
                sender=user("91001", "示例甲"),
                elements=[text_element(body)],
            )
        )
    normalized, identity = build(messages)
    bots = detect_bots(normalized, identity)
    assert [b.uin for b in bots] == ["91001"]
    assert bots[0].template_hits == 8
    assert bots[0].hit_ratio == pytest.approx(0.4)


def test_real_user_repeater_is_not_a_bot() -> None:
    """重复率不能单独判 bot：真人复读 100% 也不能被误杀。"""

    messages = [
        msg(
            msg_id="m%d" % i,
            seq=i,
            ts=TS_2026_10_27_0600Z + i * 1000,
            sender=user("91002", "示例乙"),
            elements=[text_element("哈哈哈哈")],
        )
        for i in range(30)
    ]
    normalized, identity = build(messages)
    assert detect_bots(normalized, identity) == ()


def test_low_ratio_template_hits_do_not_flag_bot() -> None:
    """模板命中 2 条 / 2000 条 = 0.1%：比例闸门挡住误杀。"""

    messages = [
        msg(
            msg_id="m%d" % i,
            seq=i,
            ts=TS_2026_10_27_0600Z + i * 1000,
            sender=user("10001", "正常人"),
            elements=[
                text_element("正在为你找好吃的……" if i < 2 else "今天吃啥 %d" % i)
            ],
        )
        for i in range(2000)
    ]
    normalized, identity = build(messages)
    assert detect_bots(normalized, identity) == ()


def test_昵称里带_bot_的真人不会被误判成机器人() -> None:
    """回归：NuanFuBot_9178 是真人（模板命中 0），旧规则靠一条正则剔掉了他 7,577 条。"""

    messages = [
        msg(
            msg_id="m%d" % i,
            seq=i,
            ts=TS_2026_10_27_0600Z + i * 1000,
            sender=user("2761493391", "NuanFuBot_9178"),
            elements=[text_element("能吃苦就一直吃 %d" % i)],
        )
        for i in range(40)
    ]
    normalized, identity = build(messages)
    assert detect_bots(normalized, identity) == ()


def test_软名字词叠加高模板占比才定罪() -> None:
    """昵称带 Bot 且模板占 40% -> 判 bot；同样是真人名字但模板 0% -> 不判。"""

    messages = []
    for i in range(20):
        body = "【战鹰】二创 UP主：某某 点赞：12 投币：3" if i < 8 else "普通聊天 %d" % i
        messages.append(
            msg(
                msg_id="m%d" % i,
                seq=i,
                ts=TS_2026_10_27_0600Z + i * 1000,
                sender=user("9001", "SomeBotHelper"),
                elements=[text_element(body)],
            )
        )
    normalized, identity = build(messages)
    bots = detect_bots(normalized, identity)
    assert [b.uin for b in bots] == ["9001"]
    assert "name-soft:Bot" in bots[0].reasons


def test_硬名字词命中但零模板时仍不判() -> None:
    """硬词也要模板证据：光叫「小助手」但从不发模板句的可以是真人。"""

    messages = [
        msg(
            msg_id="m%d" % i,
            seq=i,
            ts=TS_2026_10_27_0600Z + i * 1000,
            sender=user("9002", "群友的小助手"),
            elements=[text_element("今天吃啥 %d" % i)],
        )
        for i in range(30)
    ]
    normalized, identity = build(messages)
    assert detect_bots(normalized, identity) == ()


# ------------------------------------------------------------------ 过滤


def test_filters_drop_system_and_bots_with_stats() -> None:
    messages = [
        msg(
            msg_id="m1",
            seq=1,
            ts=TS_2026_10_27_0600Z,
            sender=user("2854196310", "Q群管家"),
            elements=[text_element("欢迎加入本群")],
        ),
        msg(
            msg_id="m2",
            seq=2,
            ts=TS_2026_10_27_0600Z + 1000,
            sender={"uid": "u_sys", "name": "系统消息"},
            elements=[system_element(17, "拍了拍")],
            declared_type="system",
            system=True,
        ),
        msg(
            msg_id="m3",
            seq=3,
            ts=TS_2026_10_27_0600Z + 2000,
            sender=user("10001", "真人"),
            elements=[text_element("在的")],
        ),
    ]
    normalized, identity = build(messages)
    kept, stats = apply_filters(normalized, identity, FilterRules())

    assert [m.message_id for m in kept] == ["m3"]
    assert stats.total_input == 3
    assert stats.kept == 1
    assert stats.dropped_bot == 1
    assert stats.dropped_system == 1
    assert stats.dropped_total == 2
    assert stats.text_messages == 1
    assert [b.uin for b in stats.bots] == ["2854196310"]


def test_filter_rules_are_independent_switches() -> None:
    messages = [
        msg(
            msg_id="m1",
            seq=1,
            ts=TS_2026_10_27_0600Z,
            sender=user("10001", "甲"),
            elements=[image_element()],
        ),
        msg(
            msg_id="m2",
            seq=2,
            ts=TS_2026_10_27_0600Z + 1000,
            sender=user("10002", "乙"),
            elements=[text_element("文字")],
        ),
    ]
    normalized, identity = build(messages)

    kept, stats = apply_filters(normalized, identity, FilterRules())
    assert len(kept) == 2, "默认不丢纯图消息，否则「图片狂魔」会空"

    kept, stats = apply_filters(normalized, identity, FilterRules(drop_pure_image=True))
    assert [m.message_id for m in kept] == ["m2"]
    assert stats.dropped_pure_image == 1

    kept, _ = apply_filters(normalized, identity, FilterRules(exclude_uins=frozenset({"10001"})))
    assert [m.message_id for m in kept] == ["m2"]


# ------------------------------------------------------------------ 13 榜


def test_all_13_leaderboards_have_data() -> None:
    """13 个榜都不能空——这是硬验收 1 的合成数据版。"""

    base = TS_2026_10_27_0600Z
    messages = [
        # 深夜档（00:30 +8 = 前一天 16:30Z）
        msg(
            msg_id="n1",
            seq=1,
            ts=base - 13.5 * 3_600_000,
            sender=user("10001", "夜猫"),
            elements=[text_element("还没睡")],
        ),
        # 早起档（07:00 +8 = 前一天 23:00Z）
        msg(
            msg_id="e1",
            seq=2,
            ts=base - 7 * 3_600_000,
            sender=user("10002", "早起"),
            elements=[text_element("早")],
        ),
        msg(
            msg_id="t1",
            seq=3,
            ts=base,
            sender=user("10003", "话痨"),
            elements=[text_element("今天天气不错"), image_element(), at_element("10004", "被艾特")],
        ),
        msg(
            msg_id="t2",
            seq=4,
            ts=base + 1000,
            sender=user("10004", "被艾特"),
            elements=[reply_element("t1", "10003", "话痨"), text_element("是啊是啊")],
        ),
        msg(
            msg_id="t3",
            seq=5,
            ts=base + 2000,
            sender=user("10003", "话痨"),
            elements=[{"type": "forward", "data": {"title": "聊天记录", "messageCount": 3}}],
        ),
        msg(
            msg_id="t4",
            seq=6,
            ts=base + 3000,
            sender=user("10005", "表情帝"),
            elements=[{"type": "face", "data": {"id": "1", "name": "[微笑]"}}, image_element("sticker")],
        ),
        msg(
            msg_id="t5",
            seq=7,
            ts=base + 4000,
            sender=user("10006", "链接党"),
            elements=[text_element("看这个 https://example.com/x")],
        ),
        # 复读机：两条连续且文本完全相同、但不是同一个人
        msg(
            msg_id="t6",
            seq=8,
            ts=base + 5000,
            sender=user("10006", "链接党"),
            elements=[text_element("确实")],
        ),
        msg(
            msg_id="t7",
            seq=9,
            ts=base + 6000,
            sender=user("10005", "表情帝"),
            elements=[text_element("确实")],
        ),
    ]
    # 长文王要求每人 >= 10 条，补足样本量
    messages.extend(
        msg(
            msg_id="lw%d" % i,
            seq=100 + i,
            ts=base + 10_000 + i * 1000,
            sender=user("10007", "长文王"),
            elements=[text_element("这是一段足够长的正文内容，用来抬高平均字数。")],
        )
        for i in range(12)
    )
    normalized, identity = build(messages)
    boards = compute_leaderboards(normalized, identity)

    assert len(boards.as_list()) == 13
    assert len(LEADERBOARD_TITLES) == 13
    assert boards.empty_boards == [], "有榜单为空: %s" % boards.empty_boards
    assert boards.get("night_owl").top(1)[0].sender_key == "10001"
    assert boards.get("early_bird").top(1)[0].sender_key == "10002"
    assert boards.get("image_lover").top(1)[0].sender_key == "10003"
    assert boards.get("forward_king").top(1)[0].sender_key == "10003"
    assert boards.get("replied").top(1)[0].sender_key == "10003"
    assert boards.get("at_received").top(1)[0].sender_key == "10004"
    assert boards.get("emoji_king").top(1)[0].sender_key == "10005"
    assert boards.get("link_sharer").top(1)[0].sender_key == "10006"
    assert sum(boards.hour_distribution) == len(normalized)


def test_exclude_keys_removes_bot_from_replied_and_at_received() -> None:
    """bot 的消息被过滤了，但别人 reply/@ 它仍会让它上榜——必须显式排除。"""

    base = TS_2026_10_27_0600Z
    messages = [
        msg(
            msg_id="b1",
            seq=1,
            ts=base - 1000,
            sender=user("2761493391", "NuanFuBot_9178"),
            elements=[text_element("机器人播报")],
        ),
        msg(
            msg_id="m1",
            seq=2,
            ts=base,
            sender=user("10001", "甲"),
            elements=[reply_element("b1", "2761493391", "NuanFuBot_9178"), at_element("2761493391", "NuanFuBot_9178")],
        ),
        msg(
            msg_id="m2",
            seq=3,
            ts=base + 1000,
            sender=user("10002", "乙"),
            elements=[text_element("你好")],
        ),
    ]
    normalized, identity = build(messages)

    naive = compute_leaderboards(normalized, identity)
    assert naive.get("replied").top(1)[0].sender_key == "2761493391"

    clean = compute_leaderboards(normalized, identity, exclude_keys=frozenset({"2761493391"}))
    assert all(e.sender_key != "2761493391" for e in clean.get("replied").entries)
    assert all(e.sender_key != "2761493391" for e in clean.get("at_received").entries)


# --------------------------------------------------------- 垃圾词 / 新词闸门


def test_junk_token_rejects_digits_and_symbols_but_keeps_chinese() -> None:
    r"""验收 2 的判据：不含中文/英文字母即垃圾（^[\d\W]+$ 在 Unicode 下不可用）。"""

    assert is_junk_token("123") is True
    assert is_junk_token("!!!") is True
    assert is_junk_token("①①①") is True
    assert is_junk_token("。。。") is True
    assert is_junk_token("") is True
    assert is_junk_token("喵") is False
    assert is_junk_token("abc") is False
    assert is_junk_token("喵喵") is False
    assert is_junk_token("😀") is False, "纯 emoji 不算垃圾（表情帝要看）"


def test_word_miner_finds_repeated_phrase() -> None:
    texts = ["这个版本真的坐牢" for _ in range(60)] + ["今天吃什么好呢" for _ in range(30)]
    segmenter = Segmenter(SegmentOptions(use_stopwords=False))
    tokens = [segmenter.cut(text) for text in texts]
    miner = WordMiner(WordMiningOptions(top_n=50), segmenter)
    result = miner.discover(texts, tokens)

    assert result.scanned_messages == len(texts)
    assert result.word_freq, "词频表不能为空"
    # 高频整句片段应被词组合并或新词发现捞出来
    assert any("坐牢" in word for word in result.word_freq)


# ------------------------------------------------------------- QCE 读取层


def test_load_export_reads_header_and_messages(tmp_path: Path) -> None:
    messages = [
        msg(
            msg_id="m1",
            seq=1,
            ts=TS_2026_10_27_0600Z,
            sender=user("10001", "甲"),
            elements=[text_element("你好")],
        )
    ]
    path = write_export(tmp_path, messages, name="测试群")
    export = load_export(str(path))

    assert export.chat_info.name == "测试群"
    assert export.chat_info.group_id == "926399373", "groupId 在 peerUid 上"
    assert export.meta.exporter == "QQChatExporter", "导出器名在 metadata.name 上"
    assert export.streamed is False
    assert len(export.messages) == 1
    assert export.messages[0].text == "你好"


def test_load_export_streaming_matches_in_memory(tmp_path: Path) -> None:
    """ijson 流式与 json.load 必须给出完全一致的结果。"""

    messages = [
        msg(
            msg_id="m%d" % i,
            seq=i,
            ts=TS_2026_10_27_0600Z + i * 1000,
            sender=user("1000%d" % (i % 3), "用户%d" % (i % 3)),
            elements=[text_element("第 %d 条消息" % i), image_element()],
        )
        for i in range(50)
    ]
    path = write_export(tmp_path, messages)

    memory = load_export(str(path))
    streamed = load_export(str(path), force_stream=True)

    assert streamed.streamed is True
    assert streamed.chat_info == memory.chat_info
    assert [m.text for m in streamed.messages] == [m.text for m in memory.messages]
    assert [m.kind for m in streamed.messages] == [m.kind for m in memory.messages]
    assert [m.hour for m in streamed.messages] == [m.hour for m in memory.messages]
    assert len(streamed.messages) == 50


def test_limit_truncates_messages(tmp_path: Path) -> None:
    messages = [
        msg(
            msg_id="m%d" % i,
            seq=i,
            ts=TS_2026_10_27_0600Z + i,
            sender=user("10001", "甲"),
            elements=[text_element("x")],
        )
        for i in range(10)
    ]
    export = load_export(str(write_export(tmp_path, messages)), limit=3)
    assert len(export.messages) == 3