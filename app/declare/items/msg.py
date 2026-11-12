"""消息行为：纯声明，无计算导入。"""

from ..item import ItemDecl, OutputDecl

ITEMS = (
    ItemDecl(
        id="msg.latency",
        computeRevision=2,
        name="个人回复时延",
        desc="别人说话后他多久回（按被回复者聚合）",
        domain="msg",
        grade="一档",
        cost="<10ms",
        layer="stats",
        sources=("message_facts",),
        params=("samples.factor", "samples.minimum", "samples.maximum"),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="msg.latency/main",
                schemaRevision=2,
                format={"unit": "秒"},
                rule={"rank": "asc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="msg.deadAir",
        name="冷场制造者",
        desc="谁说完话之后 30 分钟没人接",
        domain="msg",
        grade="一档",
        cost="<10ms",
        layer="stats",
        sources=("message_facts",),
        params=(
            "threshold.msg.dead_air_seconds",
            "samples.factor",
            "samples.minimum",
            "samples.maximum",
        ),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="msg.deadAir/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="msg.flood",
        name="刷屏段",
        desc="谁连续发 5 条以上、相邻不超 30 秒",
        domain="msg",
        grade="一档",
        cost="<10ms",
        layer="stats",
        sources=("message_facts",),
        params=("threshold.msg.flood_min_run", "threshold.msg.flood_max_gap_seconds"),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="msg.flood/main",
                schemaRevision=2,
                format={"unit": "段"},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="msg.longPost",
        name="长文轰炸",
        desc="谁发 200 字以上长文最多",
        domain="msg",
        grade="一档",
        cost="<10ms",
        layer="stats",
        computeRevision=2,
        sources=("message_facts",),
        params=("threshold.msg.long_post_chars",),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="msg.longPost/main",
                schemaRevision=2,
                format={"unit": "条"},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="msg.short",
        name="极短回复率",
        desc="1–2 个字的消息占比",
        domain="msg",
        grade="一档",
        cost="<10ms",
        layer="stats",
        sources=("message_facts",),
        params=(
            "threshold.msg.short_max_chars",
            "samples.factor",
            "samples.minimum",
            "samples.maximum",
        ),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="msg.short/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="msg.punct",
        name="标点密度",
        desc="每千字用几个标点，分不用/正常/密集三态",
        domain="msg",
        grade="一档",
        cost="<10ms",
        layer="stats",
        sources=("message_facts",),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="msg.punct/main",
                schemaRevision=2,
                format={"unit": "‰"},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="msg.typing",
        computeRevision=2,
        name="打字节奏",
        desc="相邻两条消息的间隔中位数",
        domain="msg",
        grade="一档",
        cost="<10ms",
        layer="stats",
        sources=("message_facts",),
        params=("samples.factor", "samples.minimum", "samples.maximum"),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="msg.typing/main",
                schemaRevision=2,
                format={"unit": "秒"},
                rule={"rank": "asc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="msg.particle",
        name="句尾语气词",
        desc="谁最爱用「呢吧啊哦嘛」结尾",
        domain="msg",
        grade="一档",
        cost="<10ms",
        layer="stats",
        sources=("message_facts",),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="cloud",
                schema="msg.particle/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="msg.count",
        name="按消息条数",
        desc="谁发得最多",
        domain="msg",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("message_facts",),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="msg.count/main",
                schemaRevision=2,
                format={"unit": "条"},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="msg.chars",
        name="按文本字数",
        desc="谁打的总字数最多",
        domain="msg",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("message_facts",),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="msg.chars/main",
                schemaRevision=2,
                format={"unit": "字"},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="msg.avgChars",
        name="按平均每条字数",
        desc="谁一条平均最长",
        domain="msg",
        grade="一档",
        cost="<1ms",
        layer="stats",
        sources=("message_facts",),
        params=("samples.factor", "samples.minimum", "samples.maximum"),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="msg.avgChars/main",
                schemaRevision=2,
                format={"unit": "字/条"},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="msg.recall",
        name="按撤回次数",
        desc="谁最爱撤回",
        domain="msg",
        grade="一档",
        cost="<1ms",
        layer="stats",
        computeRevision=2,
        sources=("messages", "event_facts"),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="msg.recall/main",
                schemaRevision=2,
                format={"unit": "次"},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="msg.lengthDist",
        name="长度分布",
        desc="他的消息长度分布和全群差多远（KS 距离）",
        domain="msg",
        grade="二档",
        cost="<10ms",
        layer="stats",
        sources=("message_facts",),
        params=("samples.factor", "samples.minimum", "samples.maximum"),
        outputs={
            "main": OutputDecl(
                subject="person",
                prim="rank",
                schema="msg.lengthDist/main",
                schemaRevision=2,
                format={"unit": ""},
                rule={"rank": "desc", "filter": "nonzero"},
            )
        },
    ),
    ItemDecl(
        id="msg.lengthHour",
        name="长度×时段",
        desc="一天里哪个时段的发言最长",
        domain="msg",
        grade="二档",
        cost="<10ms",
        layer="stats",
        sources=("message_facts",),
        params=(),
        outputs={
            "main": OutputDecl(
                subject="group",
                prim="dist",
                schema="msg.lengthHour/main",
                schemaRevision=2,
                format={"unit": "字"},
                rule={"rank": "none", "filter": "all"},
            ),
            "personal": OutputDecl(
                subject="person",
                prim="person",
                schema="msg.lengthHour/personal",
                schemaRevision=2,
                format={"unit": "字"},
                rule={"rank": "desc", "filter": "all"},
            ),
        },
    ),
)
