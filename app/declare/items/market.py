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
        requires=("emote.market_face",),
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
)
