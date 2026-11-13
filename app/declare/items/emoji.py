"""Unicode 表情：纯声明，无计算导入。"""

from ..item import ItemDecl, OutputDecl

ITEMS = (
    ItemDecl(
        id="emoji.count",
        name="按 emoji 个数",
        desc="谁打的 Unicode emoji 字符最多",
        domain="emoji",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("emote_facts",),
        params=(),
        computeRevision=2,
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="emoji.count/main",
                schemaRevision=2,
                format={"unit": "个"},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="emoji.top",
        name="最常用 emoji",
        desc="哪个 emoji 用得最多（实测 😭 638 次、62 人用过）",
        domain="emoji",
        grade="一档",
        cost="<10ms",
        layer="stats",
        sources=("emote_facts",),
        params=(),
        computeRevision=2,
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="rank",
                schema="emoji.top/main",
                schemaRevision=2,
                format={"unit": "次", "details": (("users", {"unit": " 人用过"}),)},
                rule={"rank": "desc", "filter": "nonzero"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="emoji.top/personal",
                schemaRevision=2,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
    ItemDecl(
        id="emoji.mood",
        name="Emoji 字形分类",
        desc="按 Unicode 字形分组，不推断发言者情绪",
        domain="emoji",
        grade="二档",
        cost="<10ms",
        layer="stats",
        sources=("emote_facts",),
        params=(),
        computeRevision=3,
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="dist",
                schema="emoji.mood/main",
                schemaRevision=3,
                format={"unit": "次", "share": True},
                rule={"rank": "desc", "filter": "all"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="emoji.mood/personal",
                schemaRevision=3,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
)
