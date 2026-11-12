"""QQ 自带表情：纯声明，无计算导入。"""

from ..item import ItemDecl, OutputDecl

ITEMS = (
    ItemDecl(
        id="face.count",
        name="按自带表情次数",
        desc="谁发的 QQ 小黄脸最多",
        domain="face",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("emote_facts",),
        params=(),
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
        name="最常用自带表情",
        desc="哪个小黄脸用得最多",
        domain="face",
        grade="一档",
        cost="<10ms",
        layer="stats",
        sources=("emote_facts",),
        params=(),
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
    ItemDecl(
        id="face.mood",
        name="自带表情情绪",
        desc="按哭/笑/怒/惊/爱 5 类情绪分",
        domain="face",
        grade="二档",
        cost="<10ms",
        layer="stats",
        sources=("emote_facts",),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="dist",
                schema="face.mood/main",
                schemaRevision=2,
                format={
                    "unit": "次",
                    "order": ("哭", "笑", "怒", "惊", "爱", "赞", "惨", "其他"),
                    "share": True,
                },
                rule={"rank": "none", "filter": "all"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="face.mood/personal",
                schemaRevision=2,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
    ItemDecl(
        id="face.diversity",
        name="自带表情多样性",
        desc="用过几种小黄脸，是不是只反复用那两三个",
        domain="face",
        grade="二档",
        cost="<10ms",
        layer="stats",
        sources=("emote_facts",),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="dist",
                schema="face.diversity/main",
                schemaRevision=2,
                format={
                    "unit": "次",
                    "order": ("top3", "next7", "rest", "前 3 名", "4–10 名", "11 名以后"),
                    "share": True,
                },
                rule={"rank": "none", "filter": "all"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="face.diversity/personal",
                schemaRevision=2,
                format={"unit": "比特"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
)
