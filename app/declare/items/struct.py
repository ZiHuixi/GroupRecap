"""结构统计：纯声明，无计算导入。"""

from ..item import ItemDecl, OutputDecl

ITEMS = (
    ItemDecl(
        id="struct.gini",
        name="发言基尼",
        desc="发言是不是高度集中（实测 0.8169）",
        domain="struct",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "temporal"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="stat",
                schema="struct.gini/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="struct.pareto",
        name="二八分布",
        desc="前 20% 的人占了多少条（实测 87.7%）",
        domain="struct",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "temporal"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="stat",
                schema="struct.pareto/main",
                schemaRevision=2,
                format={"unit": "%"},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="struct.entropy",
        name="时间熵",
        desc="发言在 24 小时里摊得匀不匀（实测 4.089）",
        domain="struct",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "temporal"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="stat",
                schema="struct.entropy/main",
                schemaRevision=2,
                format={"unit": "bit"},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="struct.hhi",
        name="HHI",
        desc="发言集中度指数（实测 0.031）",
        domain="struct",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "temporal"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="stat",
                schema="struct.hhi/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="struct.density",
        name="网络密度",
        desc="@ 网络里实际连了多少条边",
        domain="struct",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "relation_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="stat",
                schema="struct.density/main",
                schemaRevision=2,
                format={"unit": "%"},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="struct.lengthEntropy",
        name="长度熵",
        desc="消息长度分得散不散",
        domain="struct",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "message_facts"),
        params=("threshold.struct.length_bucket",),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="stat",
                schema="struct.lengthEntropy/main",
                schemaRevision=2,
                format={"unit": "bit"},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="struct.textEntropy",
        name="文本熵",
        desc="用词多样性",
        domain="struct",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("messages", "word_freq", "language_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="stat",
                schema="struct.textEntropy/main",
                schemaRevision=2,
                format={"unit": "bit"},
                rule={"rank": "none", "filter": "all"},
            )
        },
    ),
    ItemDecl(
        id="struct.zipf",
        name="词频 Zipf",
        desc="词频分布是不是符合幂律",
        domain="struct",
        grade="二档",
        cost="<10ms",
        layer="stats",
        sources=("messages", "word_freq", "language_facts"),
        params=("threshold.struct.zipf_top", "threshold.struct.zipf_person_min"),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="dist",
                schema="struct.zipf/main",
                schemaRevision=2,
                format={"unit": "次", "axis": "natural"},
                rule={"rank": "none", "filter": "all", "top": 30},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="struct.zipf/personal",
                schemaRevision=2,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
    ItemDecl(
        id="struct.repeatPower",
        computeRevision=2,
        name="复读幂律",
        desc="复读次数分布的长尾有多长",
        domain="struct",
        grade="二档",
        cost="<10ms",
        layer="stats",
        sources=("messages", "repeats", "repeat_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="dist",
                schema="struct.repeatPower/main",
                schemaRevision=2,
                format={"unit": "段", "axis": "natural"},
                rule={"rank": "none", "filter": "all"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="struct.repeatPower/personal",
                schemaRevision=2,
                format={"unit": "段"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
)
