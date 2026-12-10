"""可玩性：纯声明，无计算导入。"""

from ..item import ItemDecl, OutputDecl

ITEMS = (
    ItemDecl(
        id="play.undercover",
        computeRevision=2,
        name="谁是卧底",
        desc="用词最独特的人（卧底式玩法）",
        domain="play",
        grade="一档",
        cost="分词前置 8.4s",
        layer="stats",
        sources=("messages", "word_freq", "language_facts"),
        params=("threshold.play.undercover_min_messages",),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="play.undercover/main",
                schemaRevision=2,
                format={"unit": "", "digits": 2},
                rule={"rank": "desc", "filter": "nonzero", "top": 20},
            )
        },
    ),
    ItemDecl(
        id="play.mbti",
        name="群聊行为字母卡",
        desc="按四种聊天行为相对分组，仅作娱乐分类",
        computeRevision=3,
        domain="play",
        grade="二档",
        cost="<100ms",
        layer="stats",
        sources=("messages", "member_facts"),
        params=(
            "threshold.play.mbti_long_chars",
            "threshold.play.mbti_edge_ratio",
            "samples.factor",
            "samples.minimum",
            "samples.maximum",
        ),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="person",
                schema="play.mbti/main",
                schemaRevision=3,
                format={"unit": "", "typeCounts": True},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="play.solitaire",
        name="群接龙积极分子",
        desc="谁最常发起或参与群接龙",
        domain="play",
        grade="二档",
        cost="<10ms",
        layer="stats",
        sources=("messages", "share_facts"),
        params=(),
        requires=("activity.solitaire",),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="play.solitaire/main",
                schemaRevision=1,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="play.wallet",
        name="群红包与转账",
        desc="每人发红包与转账的次数分布（不统计金额）",
        domain="play",
        grade="二档",
        cost="<10ms",
        layer="stats",
        sources=("messages", "share_facts"),
        params=(),
        requires=("activity.wallet",),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="play.wallet/main",
                schemaRevision=1,
                format={"unit": "次", "details": (("redPackets", {"prefix": "红包 ", "unit": " 次"}),)},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
)
