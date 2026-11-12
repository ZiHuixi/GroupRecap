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
        computeRevision=2,
        id="play.stickerCup",
        name="表情包大赛",
        desc="单张表情被用最多的排行",
        domain="play",
        grade="一档",
        cost="<10ms",
        layer="stats",
        sources=("messages", "resource_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="rank",
                schema="play.stickerCup/main",
                schemaRevision=3,
                format={
                    "unit": "次",
                    "references": (("topSender", "topSenderName"),),
                    "details": (("topSenderName", {"prefix": "用最多的是 "}),),
                },
                rule={"rank": "desc", "filter": "nonzero"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="play.stickerCup/personal",
                schemaRevision=3,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
    ItemDecl(
        id="play.mbti",
        name="群聊行为字母卡",
        desc="按四种聊天行为相对分组，仅作娱乐分类",
        computeRevision=2,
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
)
