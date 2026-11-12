"""行为画像：纯声明，无计算导入。"""

from ..item import ItemDecl, OutputDecl

ITEMS = (
    ItemDecl(
        id="person.ghost",
        name="装死者",
        desc="加群了但几乎不说话的人",
        domain="person",
        grade="一档",
        cost="<10ms",
        layer="stats",
        sources=("messages", "member_facts"),
        params=("threshold.person.ghost_days",),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="person.ghost/main",
                schemaRevision=2,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="person.roster",
        name="成员名册",
        desc="每个成员的名字、号、发言量、首次出现",
        domain="person",
        grade="一档",
        cost="<10ms",
        layer="stats",
        sources=("messages", "member_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="person",
                schema="person.roster/main",
                schemaRevision=2,
                format={"unit": "条"},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="person.twin",
        name="相似度双子",
        desc="行为最像的两个人",
        domain="person",
        grade="二档",
        cost="<100ms",
        layer="stats",
        sources=("messages", "member_facts"),
        params=(
            "threshold.person.twin_min_messages",
            "threshold.person.twin_top",
            "night.start_hour",
            "night.end_hour",
        ),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="pairs",
                schema="person.twin/main",
                schemaRevision=2,
                format={
                    "unit": "",
                    "digits": 2,
                    "references": (("from", "fromName"), ("to", "toName")),
                },
                rule={"rank": "asc", "filter": "all"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="person.twin/personal",
                schemaRevision=2,
                format={"unit": "", "references": (("like", "likeName"),)},
                rule={"rank": "asc", "filter": "all"},
            ),
        },
    ),
    ItemDecl(
        id="person.rename",
        name="改名史",
        desc="谁改过名、改了几次、都叫过什么",
        domain="person",
        grade="二档",
        cost="<10ms",
        layer="stats",
        sources=("messages", "member_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="person",
                schema="person.rename/main",
                schemaRevision=2,
                format={"unit": "个", "eligibleField": "eligible"},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="person.avatar",
        name="头像映射",
        desc="成员和头像的对应关系",
        domain="person",
        grade="二档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "member_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="person",
                schema="person.avatar/main",
                schemaRevision=2,
                format={"unit": "", "accountLabel": True},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="person.air",
        name="空气人",
        desc="在群里但完全没存在感的人",
        domain="person",
        grade="三档",
        cost="<10ms",
        layer="stats",
        sources=("messages", "member_facts"),
        params=("threshold.person.air_max_messages",),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="person",
                schema="person.air/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "asc", "filter": "nonzero"},
            )
        },
    ),
)
