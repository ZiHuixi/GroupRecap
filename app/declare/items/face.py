"""自带表情：纯声明，无计算导入。"""

from ..item import ItemDecl, OutputDecl

ITEMS = (
    ItemDecl(
        id="face.count",
        name="按自带表情次数",
        desc="谁发的平台自带表情最多",
        domain="face",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("emote_facts",),
        params=(),
        requires=("emote.builtin_face",),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="face.count/main",
                schemaRevision=2,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="face.top",
        computeRevision=3,
        name="最常用自带表情",
        desc="哪个自带表情用得最多",
        domain="face",
        grade="一档",
        cost="<10ms",
        layer="stats",
        sources=("emote_facts",),
        params=(),
        requires=("emote.builtin_face",),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="rank",
                schema="face.top/main",
                schemaRevision=2,
                format={"unit": "次", "details": (("users", {"unit": " 人用过"}),)},
                rule={"rank": "desc", "filter": "nonzero"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="face.top/personal",
                schemaRevision=2,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
)
