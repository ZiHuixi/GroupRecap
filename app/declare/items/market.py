"""商城表情：纯声明，无计算导入。"""

from ..item import ItemDecl, OutputDecl

ITEMS = (
    ItemDecl(
        id="market.count",
        name="按商城表情次数",
        desc="谁发的商城表情最多",
        domain="market",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("emote_facts",),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="market.count/main",
                schemaRevision=2,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="market.top",
        name="最常用商城表情",
        desc="哪个商城表情用得最多",
        domain="market",
        grade="二档",
        cost="<10ms",
        layer="stats",
        sources=("emote_facts",),
        params=(),
        computeRevision=2,
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="rank",
                schema="market.top/main",
                schemaRevision=2,
                format={"unit": "次", "details": (("users", {"unit": " 人用过"}),)},
                rule={"rank": "desc", "filter": "nonzero"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="market.top/personal",
                schemaRevision=2,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
    ItemDecl(
        id="market.package",
        name="商城表情出处",
        desc="这些商城表情都来自哪些表情包",
        domain="market",
        grade="二档",
        cost="<10ms",
        layer="stats",
        sources=("emote_facts",),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="dist",
                schema="market.package/main",
                schemaRevision=2,
                format={"unit": "次", "share": True},
                rule={"rank": "desc", "filter": "all"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="market.package/personal",
                schemaRevision=2,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
)
