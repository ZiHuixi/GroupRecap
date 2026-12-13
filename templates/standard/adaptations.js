/* Explicit named-output presentation decisions. Edit alongside manifest bindings. */
window.STANDARD_ADAPTATIONS = {
  "group.profile::main": {
    "title": "群身份",
    "description": "群名、群标识、群主、成员总数——这份报告讲的是哪个群",
    "domain": "群级元信息",
    "view": "checks",
    "prim": "meta",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "群名、群标识、群主、成员总数——这份报告讲的是哪个群"
  },
  "group.span::main": {
    "title": "时间跨度",
    "description": "第一条到最后一条隔了多少天、中间断没断",
    "domain": "群级元信息",
    "view": "checks",
    "prim": "meta",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "第一条到最后一条隔了多少天、中间断没断"
  },
  "group.volume::main": {
    "title": "体量",
    "description": "总条数、总字数、参与人数、日均条数",
    "domain": "群级元信息",
    "view": "checks",
    "prim": "meta",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "总条数、总字数、参与人数、日均条数"
  },
  "group.filter::main": {
    "title": "剔除明细",
    "description": "剔掉了多少条、为什么剔（机器人/系统/空消息）",
    "domain": "群级元信息",
    "view": "checks",
    "prim": "meta",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "剔掉了多少条、为什么剔（机器人/系统/空消息）"
  },
  "group.identity::main": {
    "title": "身份合并",
    "description": "同一个人换了号或改了名，合并成了几条",
    "domain": "群级元信息",
    "view": "checks",
    "prim": "meta",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "同一个人换了号或改了名，合并成了几条"
  },
  "group.resources::main": {
    "title": "资源体积",
    "description": "图片/视频/文件各占多少 MB",
    "domain": "群级元信息",
    "view": "checks",
    "prim": "meta",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "图片/视频/文件各占多少 MB"
  },
  "group.notices::main": {
    "title": "分析提示",
    "description": "数据本身有什么毛病（缺字段、解析失败、时长全 0）",
    "domain": "群级元信息",
    "view": "checks",
    "prim": "meta",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "数据本身有什么毛病（缺字段、解析失败、时长全 0）"
  },
  "time.rhythm::main": {
    "title": "昼夜节律指纹",
    "description": "把每个人的作息归成晨型/夜型/双峰/全天/脉冲",
    "domain": "时间作息",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [
      "score",
      "messages"
    ],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "把每个人的作息归成晨型/夜型/双峰/全天/脉冲"
  },
  "time.night::main": {
    "title": "深夜份额",
    "description": "本项设定的夜间时段内，发言占个人总条数的比例",
    "domain": "时间作息",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [
      "numerator",
      "denominator"
    ],
    "format": {
      "unit": "",
      "style": "percent",
      "digits": 1
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "本项设定的夜间时段内，发言占个人总条数的比例"
  },
  "time.weekend::main": {
    "title": "周末偏移",
    "description": "同一个人周末和平日的作息差多少",
    "domain": "时间作息",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "absdesc",
      "filter": "nonzero"
    },
    "story": "同一个人周末和平日的作息差多少"
  },
  "time.golden::main": {
    "title": "黄金 15 分钟",
    "description": "全群最密集的 15 分钟是哪一段",
    "domain": "时间作息",
    "view": "record",
    "prim": "record",
    "subject": "group",
    "fields": [
      "ts",
      "time",
      "text"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "全群最密集的 15 分钟是哪一段"
  },
  "time.golden::personal": {
    "title": "黄金 15 分钟",
    "description": "全群最密集的 15 分钟是哪一段",
    "domain": "时间作息",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "start",
      "count"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "全群最密集的 15 分钟是哪一段"
  },
  "time.lunch::main": {
    "title": "午休塌陷",
    "description": "12–13 点是不是真的比前后小时安静",
    "domain": "时间作息",
    "view": "stat",
    "prim": "stat",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "12–13 点是不是真的比前后小时安静"
  },
  "time.hour::main": {
    "title": "24 小时分布",
    "description": "一天里哪个小时最吵、哪个最静",
    "domain": "时间作息",
    "view": "columns",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "条",
      "axis": "number"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "一天里哪个小时最吵、哪个最静"
  },
  "time.hour::personal": {
    "title": "24 小时分布",
    "description": "一天里哪个小时最吵、哪个最静",
    "domain": "时间作息",
    "view": "vector",
    "prim": "person",
    "subject": "person",
    "fields": [
      "hour",
      "total",
      "bins"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "一天里哪个小时最吵、哪个最静"
  },
  "time.weekday::main": {
    "title": "7 星期分布",
    "description": "一周里哪天最吵",
    "domain": "时间作息",
    "view": "columns",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "条",
      "axis": "number"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "一周里哪天最吵"
  },
  "time.weekday::personal": {
    "title": "7 星期分布",
    "description": "一周里哪天最吵",
    "domain": "时间作息",
    "view": "vector",
    "prim": "person",
    "subject": "person",
    "fields": [
      "weekday",
      "total",
      "bins"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "一周里哪天最吵"
  },
  "time.month::main": {
    "title": "月度分布",
    "description": "按自然年月统计消息数，跨年不合并",
    "domain": "时间作息",
    "view": "columns",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "按自然年月统计消息数，跨年不合并"
  },
  "time.month::personal": {
    "title": "月度分布",
    "description": "按自然年月统计消息数，跨年不合并",
    "domain": "时间作息",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "month",
      "total"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "按自然年月统计消息数，跨年不合并"
  },
  "time.early::main": {
    "title": "清晨份额",
    "description": "5–8 点发言占比，看谁起得早",
    "domain": "时间作息",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [
      "numerator",
      "denominator"
    ],
    "format": {
      "unit": "",
      "style": "percent",
      "digits": 1
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "5–8 点发言占比，看谁起得早"
  },
  "msg.latency::main": {
    "title": "等到引用的时间",
    "description": "消息发出后，等到引用回复的时长；按被引用者统计",
    "domain": "消息行为",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "秒"
    },
    "rule": {
      "rank": "asc",
      "filter": "nonzero"
    },
    "story": "消息发出后，等到引用回复的时长；按被引用者统计"
  },
  "msg.deadAir::main": {
    "title": "冷场制造者",
    "description": "谁说完话之后 30 分钟没人接",
    "domain": "消息行为",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁说完话之后 30 分钟没人接"
  },
  "msg.flood::main": {
    "title": "最长连续发言",
    "description": "按最长连发条数排序，同时保留连发消息总量、段数和内容摘录",
    "domain": "消息行为",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [
      "longest"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "按最长连发条数排序，同时保留连发消息总量、段数和内容摘录"
  },
  "msg.longPost::main": {
    "title": "长文轰炸",
    "description": "谁发 200 字以上长文最多",
    "domain": "消息行为",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁发 200 字以上长文最多"
  },
  "msg.short::main": {
    "title": "极短回复率",
    "description": "1–2 个字的消息占比",
    "domain": "消息行为",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "1–2 个字的消息占比"
  },
  "msg.punct::main": {
    "title": "标点密度",
    "description": "每千字中文标点出现数",
    "domain": "消息行为",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "‰"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "每千字中文标点出现数"
  },
  "msg.typing::main": {
    "title": "连着聊的间隔",
    "description": "本人两次发言相隔不超过一分钟时的平均间隔，不代表打字或回复速度",
    "domain": "消息行为",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "秒"
    },
    "rule": {
      "rank": "asc",
      "filter": "nonzero"
    },
    "story": "本人两次发言相隔不超过一分钟时的平均间隔，不代表打字或回复速度"
  },
  "msg.particle::main": {
    "title": "句尾语气词",
    "description": "谁最爱用「呢吧啊哦嘛」结尾",
    "domain": "消息行为",
    "view": "cloud",
    "prim": "cloud",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁最爱用「呢吧啊哦嘛」结尾"
  },
  "msg.count::main": {
    "title": "按消息条数",
    "description": "谁发得最多",
    "domain": "消息行为",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁发得最多"
  },
  "msg.chars::main": {
    "title": "按文本字数",
    "description": "谁打的总字数最多",
    "domain": "消息行为",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "字"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁打的总字数最多"
  },
  "msg.avgChars::main": {
    "title": "按平均每条字数",
    "description": "谁一条平均最长",
    "domain": "消息行为",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "字/条"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁一条平均最长"
  },
  "msg.recall::main": {
    "title": "按撤回次数",
    "description": "谁最爱撤回",
    "domain": "消息行为",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁最爱撤回"
  },
  "msg.lengthHour::main": {
    "title": "每小时句长",
    "description": "逐小时消息字数平均值，保留有效样本",
    "domain": "消息行为",
    "view": "columns",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "字"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "逐小时消息字数平均值，保留有效样本"
  },
  "msg.lengthHour::personal": {
    "title": "每小时句长",
    "description": "逐小时消息字数平均值，保留有效样本",
    "domain": "消息行为",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "bucket",
      "total"
    ],
    "format": {
      "unit": "字"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "逐小时消息字数平均值，保留有效样本"
  },
  "social.pagerank::main": {
    "title": "@ 网络中心性",
    "description": "只描述明确 @ 网络中的连接位置，不代表综合影响力",
    "domain": "社交网络",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "只描述明确 @ 网络中的连接位置，不代表综合影响力"
  },
  "social.focus::main": {
    "title": "互动专注度",
    "description": "至少发起 3 次互动后，发给同一人的互动最多占多少",
    "domain": "社交网络",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [
      "target"
    ],
    "format": {
      "unit": "",
      "style": "percent",
      "references": [
        [
          "target",
          "targetName"
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "至少发起 3 次互动后，发给同一人的互动最多占多少"
  },
  "social.cited::main": {
    "title": "被引用频次",
    "description": "每发言 100 条，平均被引用多少次。同一条可被多次引用。",
    "domain": "社交网络",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次/百条",
      "scale": 100
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "每发言 100 条，平均被引用多少次。同一条可被多次引用。"
  },
  "social.triad::main": {
    "title": "三元环",
    "description": "三个人互相都说过话的组合有多少",
    "domain": "社交网络",
    "view": "stat",
    "prim": "stat",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "三个人互相都说过话的组合有多少"
  },
  "social.forward::main": {
    "title": "搬运工",
    "description": "谁分享的合并聊天记录最多",
    "domain": "社交网络",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": ["messages", "share", "containedMessages", "unexpanded"],
    "format": {
      "unit": "份"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁转发得最多"
  },
  "social.replySent::main": {
    "title": "按回复条数",
    "description": "谁最爱回复别人",
    "domain": "社交网络",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁最爱回复别人"
  },
  "social.replyRecv::main": {
    "title": "按被回复次数",
    "description": "谁最常被别人回复",
    "domain": "社交网络",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁最常被别人回复"
  },
  "social.atSent::main": {
    "title": "按发出 @ 次数",
    "description": "谁最爱 @ 人",
    "domain": "社交网络",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁最爱 @ 人"
  },
  "social.atRecv::main": {
    "title": "按被 @ 次数",
    "description": "谁最常被 @",
    "domain": "社交网络",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁最常被 @"
  },
  "social.linkCount::main": {
    "title": "按带链接消息数",
    "description": "谁最爱发链接",
    "domain": "社交网络",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁最爱发链接"
  },
  "social.interactSent::main": {
    "title": "按发出互动次数",
    "description": "谁最爱戳别人",
    "domain": "社交网络",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁最爱戳别人"
  },
  "social.interactRecv::main": {
    "title": "按被互动次数",
    "description": "谁最常被戳",
    "domain": "社交网络",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁最常被戳"
  },
  "social.balance::main": {
    "title": "双向对等度",
    "description": "双方各发起至少 2 次互动，较少一方达到另一方的 80%",
    "domain": "社交网络",
    "view": "pairs",
    "prim": "pairs",
    "subject": "group",
    "fields": [
      "a",
      "b",
      "balance",
      "forward",
      "backward"
    ],
    "format": {
      "unit": "次",
      "references": [
        [
          "a",
          "a_name"
        ],
        [
          "b",
          "b_name"
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "双方各发起至少 2 次互动，较少一方达到另一方的 80%"
  },
  "social.balance::personal": {
    "title": "双向对等度",
    "description": "双方各发起至少 2 次互动，较少一方达到另一方的 80%",
    "domain": "社交网络",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "partner",
      "partnerName",
      "total"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "双方各发起至少 2 次互动，较少一方达到另一方的 80%"
  },
  "social.repeatFaction::main": {
    "title": "复读派系",
    "description": "一起复读同一句的人构成小圈子",
    "domain": "社交网络",
    "view": "pairs",
    "prim": "pairs",
    "subject": "group",
    "fields": [
      "a",
      "b"
    ],
    "format": {
      "unit": "次",
      "references": [
        [
          "a",
          "a_name"
        ],
        [
          "b",
          "b_name"
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "一起复读同一句的人构成小圈子"
  },
  "social.repeatFaction::personal": {
    "title": "复读派系",
    "description": "一起复读同一句的人构成小圈子",
    "domain": "社交网络",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "events"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "一起复读同一句的人构成小圈子"
  },
  "social.at::main": {
    "title": "@ 有向图",
    "description": "谁 @ 谁，画出有向网络",
    "domain": "社交网络",
    "view": "network",
    "prim": "graph",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "",
      "nodes": "person"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "谁 @ 谁，画出有向网络"
  },
  "social.reply::main": {
    "title": "回复网络",
    "description": "谁回复谁，另一张有向图",
    "domain": "社交网络",
    "view": "network",
    "prim": "graph",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "",
      "nodes": "person"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "谁回复谁，另一张有向图"
  },
  "social.interactVerbs::main": {
    "title": "互动动词分布",
    "description": "踢了踢/拍了拍/戳了戳各用了多少次",
    "domain": "社交网络",
    "view": "histogram",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "踢了踢/拍了拍/戳了戳各用了多少次"
  },
  "social.interactVerbs::personal": {
    "title": "互动动词分布",
    "description": "踢了踢/拍了拍/戳了戳各用了多少次",
    "domain": "社交网络",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "verb",
      "verbs",
      "total"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "踢了踢/拍了拍/戳了戳各用了多少次"
  },
  "social.isolated::main": {
    "title": "孤立者",
    "description": "只跟一两个人说话的人",
    "domain": "社交网络",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [
      "messages"
    ],
    "format": {
      "unit": "个"
    },
    "rule": {
      "rank": "asc",
      "filter": "all",
      "pct": {
        "q": 0.1,
        "side": "low"
      }
    },
    "story": "只跟一两个人说话的人"
  },
  "rel.ignored::main": {
    "title": "被点名后没开口",
    "description": "按被 @ 的成员统计，随后未观察到发言不等于故意无视",
    "domain": "关系情感",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "%"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "按被 @ 的成员统计，随后未观察到发言不等于故意无视"
  },
  "rel.chain::main": {
    "title": "追着回复",
    "description": "一个话题里连续回复同一个人",
    "domain": "关系情感",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "一个话题里连续回复同一个人"
  },
  "rel.selfReply::main": {
    "title": "自回复",
    "description": "回复自己消息的人",
    "domain": "关系情感",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "回复自己消息的人"
  },
  "rel.pet::main": {
    "title": "被点名与互动的份额",
    "description": "被点名及被互动次数相对发言量的读数，不评群欺或真实感情",
    "domain": "关系情感",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次/条"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "被点名及被互动次数相对发言量的读数，不评群欺或真实感情"
  },
  "rel.replyTendency::main": {
    "title": "回复占比",
    "description": "他更愿意回熟人还是回所有人",
    "domain": "关系情感",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "%"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "本人消息中引用回复的占比，同时附回复条数"
  },
  "rel.closest::main": {
    "title": "互动最多的组合",
    "description": "按两人之间的 @ 和引用回复总次数排名，包含单向互动",
    "domain": "关系情感",
    "view": "pairs",
    "prim": "pairs",
    "subject": "group",
    "fields": [
      "a",
      "b"
    ],
    "format": {
      "unit": "次",
      "references": [
        [
          "a",
          "a_name"
        ],
        [
          "b",
          "b_name"
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "all",
      "top": 20
    },
    "story": "按两人之间的 @ 和引用回复总次数排名，包含单向互动"
  },
  "rel.closest::personal": {
    "title": "互动最多的组合",
    "description": "按两人之间的 @ 和引用回复总次数排名，包含单向互动",
    "domain": "关系情感",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "partner",
      "total"
    ],
    "format": {
      "unit": "次",
      "references": [
        [
          "partner",
          "partnerName"
        ]
      ],
      "partnerVerb": "共"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "按两人之间的 @ 和引用回复总次数排名，包含单向互动"
  },
  "rel.oneArrow::main": {
    "title": "互动方向差",
    "description": "同时考虑互动量和方向偏差，并列出双向次数",
    "domain": "关系情感",
    "view": "pairs",
    "prim": "pairs",
    "subject": "group",
    "fields": [
      "from",
      "to",
      "back"
    ],
    "format": {
      "unit": "分",
      "references": [
        [
          "from",
          "fromName"
        ],
        [
          "to",
          "toName"
        ]
      ],
      "details": [
        [
          "back",
          {
            "prefix": "对方回 ",
            "unit": " 次"
          }
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "同时考虑互动量和方向偏差，并列出双向次数"
  },
  "rel.oneArrow::personal": {
    "title": "互动方向差",
    "description": "同时考虑互动量和方向偏差，并列出双向次数",
    "domain": "关系情感",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "to",
      "back"
    ],
    "format": {
      "unit": "分",
      "references": [
        [
          "to",
          "toName"
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "同时考虑互动量和方向偏差，并列出双向次数"
  },
  "rel.interact::main": {
    "title": "最常互动的搭档",
    "description": "拍戳等明确动作的双方合计次数",
    "domain": "关系情感",
    "view": "pairs",
    "prim": "pairs",
    "subject": "group",
    "fields": [
      "a",
      "b"
    ],
    "format": {
      "unit": "次",
      "references": [
        [
          "a",
          "a_name"
        ],
        [
          "b",
          "b_name"
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "all",
      "top": 20
    },
    "story": "拍戳等明确动作的双方合计次数"
  },
  "rel.interact::personal": {
    "title": "最常互动的搭档",
    "description": "拍戳等明确动作的双方合计次数",
    "domain": "关系情感",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "partner",
      "total"
    ],
    "format": {
      "unit": "次",
      "references": [
        [
          "partner",
          "partnerName"
        ]
      ],
      "partnerVerb": "互动"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "拍戳等明确动作的双方合计次数"
  },
  "word.density::main": {
    "title": "分词率实验",
    "description": "非标点分词数除以汉字数，不是实词占比",
    "domain": "语言文本",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "非标点分词数除以汉字数，不是实词占比"
  },
  "word.repeatInMsg::main": {
    "title": "单条内词重复",
    "description": "同一条消息里同一个词说了几遍",
    "domain": "语言文本",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "同一条消息里同一个词说了几遍"
  },
  "word.punctOnly::main": {
    "title": "纯标点消息",
    "description": "只发「？？？」「……」的消息有多少条",
    "domain": "语言文本",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "只发「？？？」「……」的消息有多少条"
  },
  "word.cloud::main": {
    "title": "关键词云",
    "description": "全群最常出现的词",
    "domain": "语言文本",
    "view": "cloud",
    "prim": "cloud",
    "subject": "group",
    "fields": [
      "sample",
      "topSenderPid"
    ],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero",
      "top": 150
    },
    "story": "全群最常出现的词"
  },
  "word.cloud::dedup": {
    "title": "关键词云",
    "description": "全群最常出现的词",
    "domain": "语言文本",
    "view": "cloud",
    "prim": "cloud",
    "subject": "group",
    "fields": [
      "sample",
      "topSenderPid"
    ],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero",
      "top": 150
    },
    "story": "全群最常出现的词"
  },
  "word.abbrev::main": {
    "title": "缩写候选",
    "description": "过滤链接和路径后的全大写字母候选，不自动认定为黑话",
    "domain": "语言文本",
    "view": "cloud",
    "prim": "cloud",
    "subject": "group",
    "fields": [
      "word"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero",
      "top": 80
    },
    "story": "过滤链接和路径后的全大写字母候选，不自动认定为黑话"
  },
  "word.habit::main": {
    "title": "常用与特色词",
    "description": "跨日重复出现的词，结合平滑后的个人相对偏好",
    "domain": "语言文本",
    "view": "words",
    "prim": "person",
    "subject": "person",
    "fields": [
      "preferences"
    ],
    "format": {
      "unit": "",
      "wordsTop": 3
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "跨日重复出现的词，结合平滑后的个人相对偏好"
  },
  "word.punctPersona::main": {
    "title": "标点人格",
    "description": "用不用句号、几个感叹号，分成几种人",
    "domain": "语言文本",
    "view": "vector",
    "prim": "person",
    "subject": "person",
    "fields": [
      "vector"
    ],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "用不用句号、几个感叹号，分成几种人"
  },
  "word.pairs::main": {
    "title": "拼词建议",
    "description": "哪两个词老挨在一起，建议合成一个词",
    "domain": "语言文本",
    "view": "wordpairs",
    "prim": "pairs",
    "subject": "group",
    "fields": [
      "a",
      "b",
      "ab",
      "pmi",
      "score"
    ],
    "format": {
      "unit": "次",
      "details": [
        [
          "pmi",
          {
            "prefix": "PMI ",
            "digits": 2
          }
        ],
        [
          "ab",
          {
            "prefix": "合并后「",
            "suffix": "」"
          }
        ]
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "哪两个词老挨在一起，建议合成一个词"
  },
  "word.pairs::personal": {
    "title": "拼词建议",
    "description": "哪两个词老挨在一起，建议合成一个词",
    "domain": "语言文本",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "pairs",
      "best"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "哪两个词老挨在一起，建议合成一个词"
  },
  "word.kaomoji::main": {
    "title": "颜文字",
    "description": "(╯°□°)╯ 这类颜文字谁在用",
    "domain": "语言文本",
    "view": "cloud",
    "prim": "cloud",
    "subject": "group",
    "fields": [
      "word"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero",
      "top": 60
    },
    "story": "(╯°□°)╯ 这类颜文字谁在用"
  },
  "topic.surge::main": {
    "title": "话题突增",
    "description": "哪些词在某天比平时出现得多。同一条消息中重复出现也逐次计数。",
    "domain": "话题语义",
    "view": "record",
    "prim": "record",
    "subject": "group",
    "fields": [
      "text",
      "day",
      "z"
    ],
    "format": {
      "unit": "次",
      "omitFacts": [
        "candidates"
      ],
      "details": [
        [
          "day",
          {}
        ],
        [
          "z",
          {
            "prefix": "z=",
            "digits": 1
          }
        ]
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "哪些词在某天比平时出现得多。同一条消息中重复出现也逐次计数。"
  },
  "topic.surge::personal": {
    "title": "话题突增",
    "description": "哪些词在某天比平时出现得多。同一条消息中重复出现也逐次计数。",
    "domain": "话题语义",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "word",
      "day",
      "z"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "哪些词在某天比平时出现得多。同一条消息中重复出现也逐次计数。"
  },
  "topic.question::main": {
    "title": "提问密度",
    "description": "谁最爱提问（问号∪疑问词，不只数问号）",
    "domain": "话题语义",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁最爱提问（问号∪疑问词，不只数问号）"
  },
  "topic.answerRate::main": {
    "title": "问句后续互动率",
    "description": "引用或后续发言只表示互动，不等于语义回答",
    "domain": "话题语义",
    "view": "stat",
    "prim": "stat",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "%",
      "omitFacts": [
        "delaysSeconds"
      ],
      "detailFormats": {
        "asks": {
          "unit": "个"
        },
        "answered": {
          "unit": "个"
        },
        "medianDelay": {
          "unit": "秒"
        }
      }
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "引用或后续发言只表示互动，不等于语义回答"
  },
  "topic.proper::main": {
    "title": "高频未登录词",
    "description": "词典里没有但出现很多的词（人名/梗/黑话）",
    "domain": "话题语义",
    "view": "cloud",
    "prim": "cloud",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "词典里没有但出现很多的词（人名/梗/黑话）"
  },
  "topic.cooccur::main": {
    "title": "词共现绑定",
    "description": "哪两个词总是同时出现",
    "domain": "话题语义",
    "view": "wordpairs",
    "prim": "pairs",
    "subject": "group",
    "fields": [
      "from",
      "to",
      "count",
      "leftCount",
      "rightCount"
    ],
    "format": {
      "unit": "PMI",
      "references": [
        [
          "from",
          "fromName"
        ],
        [
          "to",
          "toName"
        ]
      ],
      "details": [
        [
          "count",
          {
            "unit": "次共现"
          }
        ]
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "哪两个词总是同时出现"
  },
  "topic.cooccur::personal": {
    "title": "词共现绑定",
    "description": "哪两个词总是同时出现",
    "domain": "话题语义",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "left",
      "right",
      "pairs"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "哪两个词总是同时出现"
  },
  "topic.migration::main": {
    "title": "话题迁移",
    "description": "上个月聊的词这个月还在不在",
    "domain": "话题语义",
    "view": "migration",
    "prim": "compare",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "个词",
      "vocabularyTransitions": true
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "上个月聊的词这个月还在不在"
  },
  "topic.migration::personal": {
    "title": "话题迁移",
    "description": "上个月聊的词这个月还在不在",
    "domain": "话题语义",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "months",
      "shared",
      "fresh",
      "removed"
    ],
    "format": {
      "unit": "",
      "style": "percent"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "上个月聊的词这个月还在不在"
  },
  "topic.linkType::main": {
    "title": "链接内容类型",
    "description": "分享的链接是视频/文章/代码仓库",
    "domain": "话题语义",
    "view": "composition",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "分享的链接是视频/文章/代码仓库"
  },
  "topic.linkType::personal": {
    "title": "链接内容类型",
    "description": "分享的链接是视频/文章/代码仓库",
    "domain": "话题语义",
    "view": "composition",
    "prim": "person",
    "subject": "person",
    "fields": [
      "type",
      "total",
      "kinds"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "分享的链接是视频/文章/代码仓库"
  },
  "media.hotImage::main": {
    "title": "全群最热图片",
    "description": "同一张图被反复发了多少次",
    "domain": "媒体文件",
    "view": "media",
    "prim": "rank",
    "subject": "group",
    "fields": [
      "topSender"
    ],
    "format": {
      "unit": "次",
      "references": [
        [
          "topSender",
          "topSenderName"
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "同一张图被反复发了多少次"
  },
  "media.hotImage::personal": {
    "title": "全群最热图片",
    "description": "同一张图被反复发了多少次",
    "domain": "媒体文件",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "distinct"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "同一张图被反复发了多少次"
  },
  "media.space::main": {
    "title": "空间账单",
    "description": "按人/按类型算存储占用",
    "domain": "媒体文件",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "MB"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "按人/按类型算存储占用"
  },
  "media.cards::main": {
    "title": "卡片来源榜",
    "description": "分享卡片来自哪个 App（B站/微博…）",
    "domain": "媒体文件",
    "view": "media",
    "prim": "rank",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero",
      "top": 30
    },
    "story": "分享卡片来自哪个 App（B站/微博…）"
  },
  "media.cards::personal": {
    "title": "卡片来源榜",
    "description": "分享卡片来自哪个 App（B站/微博…）",
    "domain": "媒体文件",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "app",
      "total"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "分享卡片来自哪个 App（B站/微博…）"
  },
  "media.links::main": {
    "title": "链接域名谱",
    "description": "链接都指向哪些域名",
    "domain": "媒体文件",
    "view": "media",
    "prim": "rank",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero",
      "top": 30
    },
    "story": "链接都指向哪些域名"
  },
  "media.links::personal": {
    "title": "链接域名谱",
    "description": "链接都指向哪些域名",
    "domain": "媒体文件",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "domain",
      "hosts",
      "total"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "链接都指向哪些域名"
  },
  "media.dedup::main": {
    "title": "图片去重账本",
    "description": "发了多少张图、去重后多少张、重复率",
    "domain": "媒体文件",
    "view": "stat",
    "prim": "stat",
    "subject": "group",
    "fields": [
      "ratio"
    ],
    "format": {
      "unit": "张",
      "details": [
        [
          "ratio",
          {
            "style": "percent",
            "prefix": "重复率 "
          }
        ]
      ],
      "detailFormats": {
        "ratio": {
          "style": "percent"
        }
      }
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "发了多少张图、去重后多少张、重复率"
  },
  "media.imageCount::main": {
    "title": "按图片张数",
    "description": "谁发的图最多",
    "domain": "媒体文件",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "张"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁发的图最多"
  },
  "media.fileSize::main": {
    "title": "按单文件体积",
    "description": "谁发的文件最大",
    "domain": "媒体文件",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [
      "filename"
    ],
    "format": {
      "unit": "B",
      "style": "bytes"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero",
      "top": 30
    },
    "story": "谁发的文件最大"
  },
  "media.spaceTrend::main": {
    "title": "每月上传体积",
    "description": "按月看上传了多少 MB",
    "domain": "媒体文件",
    "view": "trend",
    "prim": "series",
    "subject": "group",
    "fields": [
      "bytes"
    ],
    "format": {
      "unit": "MB"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "按月看上传了多少 MB"
  },
  "media.spaceTrend::personal": {
    "title": "每月上传体积",
    "description": "按月看上传了多少 MB",
    "domain": "媒体文件",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "month",
      "months"
    ],
    "format": {
      "unit": "MB"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "按月看上传了多少 MB"
  },
  "media.fileTypes::main": {
    "title": "文件类型谱",
    "description": "图片/视频/文件的扩展名分布",
    "domain": "媒体文件",
    "view": "composition",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "个",
      "share": true
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "图片/视频/文件的扩展名分布"
  },
  "media.fileTypes::personal": {
    "title": "文件类型谱",
    "description": "图片/视频/文件的扩展名分布",
    "domain": "媒体文件",
    "view": "composition",
    "prim": "person",
    "subject": "person",
    "fields": [
      "group",
      "exts",
      "total"
    ],
    "format": {
      "unit": "个"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "图片/视频/文件的扩展名分布"
  },
  "emote.overview::main": {
    "title": "表情分类账本",
    "description": "自带表情 / 商城表情 / 表情包 / Unicode 表情符号，各类各多少条、多少人、多少种",
    "domain": "表情总览",
    "view": "composition",
    "prim": "stat",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "次",
      "details": [
        [
          "people",
          {
            "unit": " 人用过"
          }
        ],
        [
          "share",
          {
            "style": "percent"
          }
        ]
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "自带表情 / 商城表情 / 表情包 / Unicode 表情符号，各类各多少条、多少人、多少种"
  },
  "emote.count::main": {
    "title": "按表情总数",
    "description": "把各类表情加起来，谁发得最多",
    "domain": "表情总览",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "把四类加起来，谁发得最多"
  },
  "emote.byHour::main": {
    "title": "表情分时",
    "description": "一天里哪个小时表情最多",
    "domain": "表情总览",
    "view": "columns",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "次",
      "axis": "natural"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "一天里哪个小时表情最多"
  },
  "emote.byHour::personal": {
    "title": "表情分时",
    "description": "一天里哪个小时表情最多",
    "domain": "表情总览",
    "view": "vector",
    "prim": "person",
    "subject": "person",
    "fields": [
      "hour",
      "total",
      "buckets"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "一天里哪个小时表情最多"
  },
  "emote.byMonth::main": {
    "title": "表情分月",
    "description": "一年里哪个月表情最多",
    "domain": "表情总览",
    "view": "columns",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "一年里哪个月表情最多"
  },
  "emote.byMonth::personal": {
    "title": "表情分月",
    "description": "一年里哪个月表情最多",
    "domain": "表情总览",
    "view": "vector",
    "prim": "person",
    "subject": "person",
    "fields": [
      "month",
      "total",
      "buckets"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "一年里哪个月表情最多"
  },
  "emote.byWeek::main": {
    "title": "表情分星期",
    "description": "一周里哪天表情最多",
    "domain": "表情总览",
    "view": "columns",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "次",
      "axis": "natural"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "一周里哪天表情最多"
  },
  "emote.byWeek::personal": {
    "title": "表情分星期",
    "description": "一周里哪天表情最多",
    "domain": "表情总览",
    "view": "vector",
    "prim": "person",
    "subject": "person",
    "fields": [
      "weekday",
      "total",
      "buckets"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "一周里哪天表情最多"
  },
  "emote.heat::main": {
    "title": "表情热力",
    "description": "星期×小时的二维热力图",
    "domain": "表情总览",
    "view": "heatmap",
    "prim": "calendar",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "星期×小时的二维热力图"
  },
  "emote.heat::personal": {
    "title": "表情热力",
    "description": "星期×小时的二维热力图",
    "domain": "表情总览",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "weekday",
      "hour"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "星期×小时的二维热力图"
  },
  "emote.ribbon::main": {
    "title": "表情逐日丝带",
    "description": "每天表情量的逐日色带",
    "domain": "表情总览",
    "view": "trend",
    "prim": "series",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "次",
      "axis": "natural"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "每天表情量的逐日色带"
  },
  "emote.ribbon::personal": {
    "title": "表情逐日丝带",
    "description": "每天表情量的逐日色带",
    "domain": "表情总览",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "day",
      "days"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "每天表情量的逐日色带"
  },
  "face.count::main": {
    "title": "按自带表情次数",
    "description": "谁发的自带表情最多",
    "domain": "自带表情",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁发的自带表情最多"
  },
  "face.top::main": {
    "title": "最常用自带表情",
    "description": "哪个自带表情用得最多",
    "domain": "自带表情",
    "view": "glyphs",
    "prim": "rank",
    "subject": "group",
    "fields": [
      "users"
    ],
    "format": {
      "unit": "次",
      "details": [
        [
          "users",
          {
            "unit": " 人用过"
          }
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "哪个自带表情用得最多"
  },
  "face.top::personal": {
    "title": "最常用自带表情",
    "description": "哪个自带表情用得最多",
    "domain": "自带表情",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "distinct"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "哪个自带表情用得最多"
  },
  "market.count::main": {
    "title": "按商城表情次数",
    "description": "谁发的商城表情最多",
    "domain": "商城表情",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁发的商城表情最多"
  },
  "pack.count::main": {
    "title": "按表情包发送次数",
    "description": "谁发的表情包最多",
    "domain": "表情包",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁发的表情包最多"
  },
  "pack.inventory::main": {
    "title": "全群表情包库存",
    "description": "一共用过多少张、按 md5 去重后多少张",
    "domain": "表情包",
    "view": "stat",
    "prim": "stat",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "张",
      "details": [
        [
          "share",
          {
            "style": "percent"
          }
        ]
      ],
      "detailFormats": {
        "sent": {
          "unit": "次"
        },
        "people": {
          "unit": "人"
        }
      }
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "一共用过多少张、按 md5 去重后多少张"
  },
  "pack.people::main": {
    "title": "每人库存",
    "description": "谁用过的不同表情包最多",
    "domain": "表情包",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "张"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁用过的不同表情包最多"
  },
  "pack.top::main": {
    "title": "最热表情包",
    "description": "单张被发最多的是哪张",
    "domain": "表情包",
    "view": "media",
    "prim": "rank",
    "subject": "group",
    "fields": [
      "users",
      "members",
      "bytes",
      "first_ts"
    ],
    "format": {
      "unit": "次",
      "details": [
        [
          "users",
          {
            "unit": " 人用过"
          }
        ],
        [
          "bytes",
          {
            "style": "bytes"
          }
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "单张被发最多的是哪张"
  },
  "pack.top::personal": {
    "title": "最热表情包",
    "description": "单张被发最多的是哪张",
    "domain": "表情包",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "distinct",
      "total"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "单张被发最多的是哪张"
  },
  "pack.solo::main": {
    "title": "独占表情包",
    "description": "谁手里那些只有自己在用的表情包最多",
    "domain": "表情包",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "张"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁手里那些只有自己在用的表情包最多"
  },
  "pack.spread::main": {
    "title": "表情包先后使用",
    "description": "报告内最早观测使用者之后，隔多久观测到第二人使用；不证明传播",
    "domain": "表情包",
    "view": "pairs",
    "prim": "pairs",
    "subject": "group",
    "fields": [
      "a",
      "b",
      "hours",
      "samplesHours"
    ],
    "format": {
      "unit": "张",
      "references": [
        [
          "a",
          "a_name"
        ],
        [
          "b",
          "b_name"
        ]
      ],
      "details": [
        [
          "hours",
          {
            "style": "hours",
            "prefix": "中位 ",
            "suffix": " 后跟用"
          }
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "all",
      "top": 20
    },
    "story": "报告内最早观测使用者之后，隔多久观测到第二人使用；不证明传播"
  },
  "pack.spread::personal": {
    "title": "表情包先后使用",
    "description": "报告内最早观测使用者之后，隔多久观测到第二人使用；不证明传播",
    "domain": "表情包",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "spread",
      "median",
      "partner",
      "partnerTimes"
    ],
    "format": {
      "unit": "张"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "报告内最早观测使用者之后，隔多久观测到第二人使用；不证明传播"
  },
  "pack.density::main": {
    "title": "表情包密度",
    "description": "他发的消息里含表情包的占几成",
    "domain": "表情包",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "他发的消息里含表情包的占几成"
  },
  "pack.favorite::main": {
    "title": "个人最爱一张",
    "description": "每个人自己反复用的那一张",
    "domain": "表情包",
    "view": "favorite",
    "prim": "person",
    "subject": "person",
    "fields": [
      "total"
    ],
    "format": {
      "unit": "次",
      "eligibleField": "eligible",
      "details": [
        [
          "md5",
          {
            "truncate": 8
          }
        ],
        [
          "total",
          {
            "prefix": "他总共 ",
            "unit": " 张"
          }
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "每个人自己反复用的那一张"
  },
  "pack.timeline::main": {
    "title": "表情包月趋势",
    "description": "每月发了多少张、新收了几张",
    "domain": "表情包",
    "view": "trend",
    "prim": "series",
    "subject": "group",
    "fields": [
      "new"
    ],
    "format": {
      "unit": "次",
      "details": [
        [
          "new",
          {
            "prefix": "新增 ",
            "unit": " 张"
          }
        ]
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "每月发了多少张、新收了几张"
  },
  "pack.timeline::personal": {
    "title": "表情包月趋势",
    "description": "每月发了多少张、新收了几张",
    "domain": "表情包",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "month",
      "months",
      "total",
      "groupNew"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "每月发了多少张、新收了几张"
  },
  "pack.space::main": {
    "title": "表情包体积",
    "description": "这些表情包总共多大",
    "domain": "表情包",
    "view": "stat",
    "prim": "stat",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "",
      "style": "bytes",
      "detailFormats": {
        "distinct": {
          "unit": "张"
        }
      }
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "这些表情包总共多大"
  },
  "emoji.count::main": {
    "title": "按 emoji 个数",
    "description": "谁打的 Unicode emoji 字符最多",
    "domain": "Unicode 表情",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "个"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁打的 Unicode emoji 字符最多"
  },
  "emoji.top::main": {
    "title": "最常用 emoji",
    "description": "哪个 emoji 用得最多",
    "domain": "Unicode 表情",
    "view": "glyphs",
    "prim": "rank",
    "subject": "group",
    "fields": [
      "users"
    ],
    "format": {
      "unit": "次",
      "details": [
        [
          "users",
          {
            "unit": " 人用过"
          }
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "哪个 emoji 用得最多"
  },
  "emoji.top::personal": {
    "title": "最常用 emoji",
    "description": "哪个 emoji 用得最多",
    "domain": "Unicode 表情",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "glyph",
      "distinct",
      "total"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "哪个 emoji 用得最多"
  },
  "emoji.mood::main": {
    "title": "Emoji 字形分类",
    "description": "按 Unicode 字形分组，不推断发言者情绪",
    "domain": "Unicode 表情",
    "view": "composition",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "次",
      "share": true
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "按 Unicode 字形分组，不推断发言者情绪"
  },
  "emoji.mood::personal": {
    "title": "Emoji 字形分类",
    "description": "按 Unicode 字形分组，不推断发言者情绪",
    "domain": "Unicode 表情",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "cat",
      "total"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "按 Unicode 字形分组，不推断发言者情绪"
  },
  "meme.hot::main": {
    "title": "梗榜",
    "description": "常用表达，按命中消息数排",
    "domain": "梗文化",
    "view": "memes",
    "prim": "rank",
    "subject": "group",
    "fields": [
      "text",
      "count",
      "senders",
      "verdict",
      "span_hours",
      "days",
      "top_share",
      "self_ratio",
      "end_ratio",
      "cohesion",
      "fixedness",
      "bursts",
      "burst_share",
      "burst_duration_h",
      "score",
      "source",
      "first_ts",
      "last_ts",
      "persona",
      "contained_in",
      "copypasta",
      "left_slots",
      "right_slots",
      "contains"
    ],
    "format": {
      "unit": "次",
      "details": [
        [
          "senders",
          {
            "unit": " 人用过"
          }
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "常用表达，按命中消息数排"
  },
  "meme.hot::personal": {
    "title": "梗榜",
    "description": "常用表达，按命中消息数排",
    "domain": "梗文化",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "text",
      "candidates"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "常用表达，按命中消息数排"
  },
  "meme.repeat::main": {
    "title": "复读榜",
    "description": "被复读最多的那句话",
    "domain": "梗文化",
    "view": "memes",
    "prim": "rank",
    "subject": "group",
    "fields": [
      "members",
      "senders",
      "initiator",
      "ts",
      "durationSeconds"
    ],
    "format": {
      "unit": "条",
      "references": [
        [
          "initiator",
          "initiatorName"
        ]
      ],
      "details": [
        [
          "senders",
          {
            "unit": " 人"
          }
        ],
        [
          "initiatorName",
          {
            "prefix": "起头的是 "
          }
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "被复读最多的那句话"
  },
  "meme.repeat::personal": {
    "title": "复读榜",
    "description": "被复读最多的那句话",
    "domain": "梗文化",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "segments",
      "followed"
    ],
    "format": {
      "unit": "段"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "被复读最多的那句话"
  },
  "meme.numeric::main": {
    "title": "纯数字串",
    "description": "666/233/799 这类数字梗，裸发率多少",
    "domain": "梗文化",
    "view": "memes",
    "prim": "rank",
    "subject": "group",
    "fields": [
      "senders",
      "bareRatio"
    ],
    "format": {
      "unit": "次",
      "details": [
        [
          "senders",
          {
            "unit": " 人"
          }
        ],
        [
          "bareRatio",
          {
            "style": "percent",
            "prefix": "裸发 "
          }
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero",
      "top": 30
    },
    "story": "666/233/799 这类数字梗，裸发率多少"
  },
  "meme.numeric::personal": {
    "title": "纯数字串",
    "description": "666/233/799 这类数字梗，裸发率多少",
    "domain": "梗文化",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "text",
      "candidates"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "666/233/799 这类数字梗，裸发率多少"
  },
  "meme.verdicts::main": {
    "title": "五类判定",
    "description": "候选词被判定为梗/接龙/模板/通用短语/长尾",
    "domain": "梗文化",
    "view": "histogram",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "条",
      "share": true
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "候选词被判定为梗/接龙/模板/通用短语/长尾"
  },
  "meme.verdicts::personal": {
    "title": "五类判定",
    "description": "候选词被判定为梗/接龙/模板/通用短语/长尾",
    "domain": "梗文化",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "verdict",
      "verdicts",
      "total"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "候选词被判定为梗/接龙/模板/通用短语/长尾"
  },
  "meme.stats::main": {
    "title": "梗统计",
    "description": "候选数、保留数、抑制数",
    "domain": "梗文化",
    "view": "checks",
    "prim": "meta",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "",
      "omitFacts": [
        "allCandidates",
        "suppressedCandidates"
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "候选数、保留数、抑制数"
  },
  "meme.repeatFollowers::main": {
    "title": "接着复读的次数",
    "description": "按本人跟随发送次数计，包含两条形成的跟随和同人重复",
    "domain": "梗文化",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "按本人跟随发送次数计，包含两条形成的跟随和同人重复"
  },
  "meme.repeatInitiators::main": {
    "title": "复读起头段数",
    "description": "按本人起头且达到门槛的复读段数计，不证明原创",
    "domain": "梗文化",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "按本人起头且达到门槛的复读段数计，不证明原创"
  },
  "meme.shortStats::main": {
    "title": "短梗统计",
    "description": "短梗通道的统计明细",
    "domain": "梗文化",
    "view": "checks",
    "prim": "meta",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "短梗通道的统计明细"
  },
  "meme.numericStats::main": {
    "title": "数字串统计",
    "description": "数字串的统计明细",
    "domain": "梗文化",
    "view": "checks",
    "prim": "meta",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "数字串的统计明细"
  },
  "person.roster::main": {
    "title": "成员名册",
    "description": "每个成员的名字、号、发言量、首次出现",
    "domain": "行为画像",
    "view": "directory",
    "prim": "person",
    "subject": "person",
    "fields": [
      "chars",
      "days",
      "first",
      "first_ts",
      "aliases",
      "title"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "每个成员的名字、号、发言量、首次出现"
  },
  "person.twin::main": {
    "title": "聊天行为相似度",
    "description": "九项聊天行为的距离越小越相似。每人单独找最近对象，并列取一位，双方未必互选。",
    "domain": "行为画像",
    "view": "pairs",
    "prim": "pairs",
    "subject": "group",
    "fields": [
      "from",
      "to"
    ],
    "format": {
      "unit": "",
      "digits": 2,
      "references": [
        [
          "from",
          "fromName"
        ],
        [
          "to",
          "toName"
        ]
      ]
    },
    "rule": {
      "rank": "asc",
      "filter": "all"
    },
    "story": "九项聊天行为的距离越小越相似。每人单独找最近对象，并列取一位，双方未必互选。"
  },
  "person.twin::personal": {
    "title": "聊天行为相似度",
    "description": "九项聊天行为的距离越小越相似。每人单独找最近对象，并列取一位，双方未必互选。",
    "domain": "行为画像",
    "view": "vector",
    "prim": "person",
    "subject": "person",
    "fields": [
      "like",
      "vector"
    ],
    "format": {
      "unit": "",
      "references": [
        [
          "like",
          "likeName"
        ]
      ]
    },
    "rule": {
      "rank": "asc",
      "filter": "all"
    },
    "story": "九项聊天行为的距离越小越相似。每人单独找最近对象，并列取一位，双方未必互选。"
  },
  "person.rename::main": {
    "title": "改名史",
    "description": "谁改过名、改了几次、都叫过什么",
    "domain": "行为画像",
    "view": "history",
    "prim": "person",
    "subject": "person",
    "fields": [
      "names",
      "messageCount"
    ],
    "format": {
      "unit": "个",
      "eligibleField": "eligible"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁改过名、改了几次、都叫过什么"
  },
  "person.avatar::main": {
    "title": "头像映射",
    "description": "成员和头像的对应关系",
    "domain": "行为画像",
    "view": "avatars",
    "prim": "person",
    "subject": "person",
    "fields": [
      "hasAddress"
    ],
    "format": {
      "unit": "",
      "accountLabel": true
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "成员和头像的对应关系"
  },
  "life.silence::main": {
    "title": "沉默期",
    "description": "连续多少天没人说话，最长一次多久",
    "domain": "生命周期",
    "view": "record",
    "prim": "record",
    "subject": "group",
    "fields": [
      "ts",
      "end_ts"
    ],
    "format": {
      "unit": "小时",
      "transitionFrom": "sourcePid"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "连续多少天没人说话，最长一次多久"
  },
  "life.silence::personal": {
    "title": "沉默期",
    "description": "连续多少天没人说话，最长一次多久",
    "domain": "生命周期",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "gaps",
      "hours"
    ],
    "format": {
      "unit": "小时"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "连续多少天没人说话，最长一次多久"
  },
  "life.revival::main": {
    "title": "复活事件",
    "description": "沉默很久之后谁第一个把群救活",
    "domain": "生命周期",
    "view": "events",
    "prim": "pairs",
    "subject": "group",
    "fields": [
      "from",
      "longestHours",
      "hours"
    ],
    "format": {
      "unit": "次",
      "references": [
        [
          "from",
          "fromName"
        ]
      ],
      "durationTo": "longestHours"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "沉默很久之后谁第一个把群救活"
  },
  "life.revival::personal": {
    "title": "复活事件",
    "description": "沉默很久之后谁第一个把群救活",
    "domain": "生命周期",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "times",
      "hours"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "沉默很久之后谁第一个把群救活"
  },
  "life.curve::main": {
    "title": "活跃度曲线",
    "description": "每一天发了多少条，一眼看出群的起伏",
    "domain": "生命周期",
    "view": "columns",
    "prim": "series",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "每一天发了多少条，一眼看出群的起伏"
  },
  "life.curve::personal": {
    "title": "活跃度曲线",
    "description": "每一天发了多少条，一眼看出群的起伏",
    "domain": "生命周期",
    "view": "columns",
    "prim": "person",
    "subject": "person",
    "fields": [
      "day",
      "days"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "每一天发了多少条，一眼看出群的起伏"
  },
  "life.activePeople::main": {
    "title": "每日活跃人数",
    "description": "每天有多少人开口，数人不数条",
    "domain": "生命周期",
    "view": "trend",
    "prim": "series",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "人"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "每天有多少人开口，数人不数条"
  },
  "life.activePeople::personal": {
    "title": "每日活跃人数",
    "description": "每天有多少人开口，数人不数条",
    "domain": "生命周期",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "days",
      "span"
    ],
    "format": {
      "unit": "天"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "每天有多少人开口，数人不数条"
  },
  "life.concentration::main": {
    "title": "参与集中度",
    "description": "每天说话的人里，前 20% 占了多少条",
    "domain": "生命周期",
    "view": "trend",
    "prim": "series",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "%"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "每天说话的人里，前 20% 占了多少条"
  },
  "life.concentration::personal": {
    "title": "参与集中度",
    "description": "每天说话的人里，前 20% 占了多少条",
    "domain": "生命周期",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "days"
    ],
    "format": {
      "unit": "%",
      "style": "percent"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "每天说话的人里，前 20% 占了多少条"
  },
  "life.span::main": {
    "title": "观测活跃跨度",
    "description": "首次至末次发言的日历跨度，不是连续活跃天数或存活率",
    "domain": "生命周期",
    "view": "composition",
    "prim": "dist",
    "subject": "group",
    "fields": [
      "minDays",
      "maxDays"
    ],
    "format": {
      "unit": "人",
      "order": [
        "d1",
        "d2_7",
        "d8_30",
        "d31_90",
        "d91_180",
        "d181_365",
        "d366_plus",
        "只活跃 1 天",
        "1–7 天",
        "8–30 天",
        "31–90 天",
        "91–180 天",
        "181–365 天",
        "一年以上"
      ],
      "share": true
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "首次至末次发言的日历跨度，不是连续活跃天数或存活率"
  },
  "life.span::personal": {
    "title": "观测活跃跨度",
    "description": "首次至末次发言的日历跨度，不是连续活跃天数或存活率",
    "domain": "生命周期",
    "view": "composition",
    "prim": "person",
    "subject": "person",
    "fields": [
      "first",
      "last"
    ],
    "format": {
      "unit": "天"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "首次至末次发言的日历跨度，不是连续活跃天数或存活率"
  },
  "life.halfLife::main": {
    "title": "最近发言距数据末尾",
    "description": "成员末次发言距离报告末尾的天数，不证明离群",
    "domain": "生命周期",
    "view": "composition",
    "prim": "dist",
    "subject": "group",
    "fields": [
      "minDays",
      "maxDays"
    ],
    "format": {
      "unit": "人",
      "order": [
        "d0",
        "d1_7",
        "d8_30",
        "d31_90",
        "d91_180",
        "d181_plus",
        "最后一天还在",
        "1–7 天前",
        "8–30 天前",
        "31–90 天前",
        "91–180 天前",
        "半年以上没说话"
      ],
      "share": true
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "成员末次发言距离报告末尾的天数，不证明离群"
  },
  "life.halfLife::personal": {
    "title": "最近发言距数据末尾",
    "description": "成员末次发言距离报告末尾的天数，不证明离群",
    "domain": "生命周期",
    "view": "composition",
    "prim": "person",
    "subject": "person",
    "fields": [
      "last",
      "end"
    ],
    "format": {
      "unit": "天"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "成员末次发言距离报告末尾的天数，不证明离群"
  },
  "life.monthlyPeople::main": {
    "title": "月度活跃人数",
    "description": "按月看人数，不看条数",
    "domain": "生命周期",
    "view": "trend",
    "prim": "series",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "人"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "按月看人数，不看条数"
  },
  "life.monthlyPeople::personal": {
    "title": "月度活跃人数",
    "description": "按月看人数，不看条数",
    "domain": "生命周期",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "months"
    ],
    "format": {
      "unit": "个月"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "按月看人数，不看条数"
  },
  "rec.longest::main": {
    "title": "最长一条",
    "description": "全年最长的一条消息",
    "domain": "极端纪录",
    "view": "record",
    "prim": "record",
    "subject": "group",
    "fields": [
      "ts",
      "text"
    ],
    "format": {
      "unit": "字"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "全年最长的一条消息"
  },
  "rec.longest::personal": {
    "title": "最长一条",
    "description": "全年最长的一条消息",
    "domain": "极端纪录",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "chars",
      "ts"
    ],
    "format": {
      "unit": "字"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "全年最长的一条消息"
  },
  "rec.busiestMinute::main": {
    "title": "最热闹一分钟",
    "description": "单分钟消息数最多的是哪一分钟",
    "domain": "极端纪录",
    "view": "record",
    "prim": "record",
    "subject": "group",
    "fields": [
      "people",
      "ts",
      "text"
    ],
    "format": {
      "unit": "条",
      "whoCount": "people"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "单分钟消息数最多的是哪一分钟"
  },
  "rec.busiestMinute::personal": {
    "title": "最热闹一分钟",
    "description": "单分钟消息数最多的是哪一分钟",
    "domain": "极端纪录",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "minute",
      "total"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "单分钟消息数最多的是哪一分钟"
  },
  "rec.sameSecond::main": {
    "title": "一秒多人",
    "description": "同一秒里有几个人同时说话",
    "domain": "极端纪录",
    "view": "record",
    "prim": "record",
    "subject": "group",
    "fields": [
      "members",
      "ts",
      "text"
    ],
    "format": {
      "unit": "人",
      "whoMembers": "members",
      "whoLimit": 6
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "同一秒里有几个人同时说话"
  },
  "rec.sameSecond::personal": {
    "title": "一秒多人",
    "description": "同一秒里有几个人同时说话",
    "domain": "极端纪录",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "second",
      "people"
    ],
    "format": {
      "unit": "人"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "同一秒里有几个人同时说话"
  },
  "rec.copyPaste::main": {
    "title": "复制粘贴怪",
    "description": "把同一段话反复发的人",
    "domain": "极端纪录",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "把同一段话反复发的人"
  },
  "rec.repetitive::main": {
    "title": "最重复的人",
    "description": "重复内容占比最高的人",
    "domain": "极端纪录",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "%"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "重复内容占比最高的人"
  },
  "rec.topText::main": {
    "title": "最高频文本",
    "description": "被发过最多遍的同一段文字",
    "domain": "极端纪录",
    "view": "ranking",
    "prim": "rank",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero",
      "top": 30
    },
    "story": "被发过最多遍的同一段文字"
  },
  "rec.topText::personal": {
    "title": "最高频文本",
    "description": "被发过最多遍的同一段文字",
    "domain": "极端纪录",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "text",
      "matching",
      "group",
      "groupCount",
      "truncated"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "被发过最多遍的同一段文字"
  },
  "rec.imageBurst::main": {
    "title": "一分钟发图纪录",
    "description": "每人滑动窗口内最多发送的图片张数",
    "domain": "极端纪录",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "每人滑动窗口内最多发送的图片张数"
  },
  "rec.sameMillisecond::main": {
    "title": "同一毫秒连发",
    "description": "相邻消息时间戳完全相同（含导出精度影响）",
    "domain": "极端纪录",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "相邻消息时间戳完全相同（含导出精度影响）"
  },
  "cmp.stability::main": {
    "title": "月榜常驻",
    "description": "进入月度前若干名的月份数，不是冠军更替",
    "domain": "对比排名",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "个月"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "进入月度前若干名的月份数，不是冠军更替"
  },
  "cmp.oneDayKing::main": {
    "title": "一日之王",
    "description": "某一天发得特别多的人",
    "domain": "对比排名",
    "view": "record",
    "prim": "record",
    "subject": "group",
    "fields": [
      "ts",
      "text"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "某一天发得特别多的人"
  },
  "cmp.oneDayKing::personal": {
    "title": "一日之王",
    "description": "某一天发得特别多的人",
    "domain": "对比排名",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "day",
      "days"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "某一天发得特别多的人"
  },
  "cmp.imageTextRatio::main": {
    "title": "图文比",
    "description": "每个人图/文比例",
    "domain": "对比排名",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "%"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "每个人图/文比例"
  },
  "cmp.monthlyChampion::main": {
    "title": "月度冠军",
    "description": "每个月的发言冠军是谁",
    "domain": "对比排名",
    "view": "champions",
    "prim": "calendar",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "条",
      "references": [
        [
          "pid",
          "label"
        ]
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "每个月的发言冠军是谁"
  },
  "cmp.monthlyChampion::personal": {
    "title": "月度冠军",
    "description": "每个月的发言冠军是谁",
    "domain": "对比排名",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "wins",
      "month",
      "value"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "每个月的发言冠军是谁"
  },
  "cmp.halfYear::main": {
    "title": "前半段 vs 后半段",
    "description": "报告所选期间按天数对半分，比较前后两段的指标",
    "domain": "对比排名",
    "view": "change",
    "prim": "pairs",
    "subject": "group",
    "fields": [
      "metric",
      "before",
      "after",
      "unit"
    ],
    "format": {
      "unit": "%",
      "metricValues": true
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "报告所选期间按天数对半分，比较前后两段的指标"
  },
  "cmp.halfYear::personal": {
    "title": "前半段 vs 后半段",
    "description": "报告所选期间按天数对半分，比较前后两段的指标",
    "domain": "对比排名",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "before",
      "after",
      "middle"
    ],
    "format": {
      "unit": "%"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "报告所选期间按天数对半分，比较前后两段的指标"
  },
  "play.undercover::main": {
    "title": "谁是卧底",
    "description": "用词最独特的人（卧底式玩法）",
    "domain": "可玩性",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [
      "messages",
      "words",
      "distinct",
      "minimumMessages",
      "minimumWords"
    ],
    "format": {
      "unit": "",
      "digits": 2
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero",
      "top": 20
    },
    "story": "用词最独特的人（卧底式玩法）"
  },
  "play.mbti::main": {
    "title": "群聊行为字母卡",
    "description": "按四种聊天行为相对分组，仅作娱乐分类",
    "domain": "可玩性",
    "view": "types",
    "prim": "person",
    "subject": "person",
    "fields": [
      "value",
      "type",
      "edge",
      "messageCount",
      "axes"
    ],
    "format": {
      "unit": "",
      "typeCounts": true
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "按四种聊天行为相对分组，仅作娱乐分类"
  },
  "struct.pareto::main": {
    "title": "二八分布",
    "description": "前 20% 的人占了多少条",
    "domain": "结构统计",
    "view": "stat",
    "prim": "stat",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "%"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "前 20% 的人占了多少条"
  },
  "hist.necro::main": {
    "title": "隔了很久的引用",
    "description": "一条消息在多久之后又被引用，展示原文与时间证据",
    "domain": "群史考古",
    "view": "record",
    "prim": "record",
    "subject": "group",
    "fields": [
      "replyPid",
      "ts",
      "sample",
      "days"
    ],
    "format": {
      "unit": "天",
      "replyAfter": "replyPid"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "一条消息在多久之后又被引用，展示原文与时间证据"
  },
  "hist.necro::personal": {
    "title": "隔了很久的引用",
    "description": "一条消息在多久之后又被引用，展示原文与时间证据",
    "domain": "群史考古",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "ref",
      "times",
      "replyPid"
    ],
    "format": {
      "unit": "天"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "一条消息在多久之后又被引用，展示原文与时间证据"
  },
  "hist.types::main": {
    "title": "消息类型演化",
    "description": "文字/图片/表情/卡片的比例怎么变的",
    "domain": "群史考古",
    "view": "trend",
    "prim": "series",
    "subject": "group",
    "fields": [
      "text",
      "image",
      "sticker",
      "face",
      "card",
      "forward",
      "video",
      "audio",
      "file",
      "system",
      "wallet",
      "empty",
      "counts"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "文字/图片/表情/卡片的比例怎么变的"
  },
  "hist.types::personal": {
    "title": "消息类型演化",
    "description": "文字/图片/表情/卡片的比例怎么变的",
    "domain": "群史考古",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "kind",
      "kinds",
      "total"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "文字/图片/表情/卡片的比例怎么变的"
  },
  "hist.system::main": {
    "title": "系统消息史",
    "description": "撤回/戳一戳/加群这些系统事件的历史",
    "domain": "群史考古",
    "view": "histogram",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "次",
      "share": true
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "撤回/戳一戳/加群这些系统事件的历史"
  },
  "hist.system::personal": {
    "title": "系统消息史",
    "description": "撤回/戳一戳/加群这些系统事件的历史",
    "domain": "群史考古",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "event",
      "total"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "撤回/戳一戳/加群这些系统事件的历史"
  },
  "cross.cardCrowd::main": {
    "title": "卡片×人群",
    "description": "爱发卡片的是哪类人",
    "domain": "跨维度",
    "view": "pairs",
    "prim": "pairs",
    "subject": "group",
    "fields": [
      "from",
      "share"
    ],
    "format": {
      "unit": "条",
      "countTo": true,
      "references": [
        [
          "from",
          "fromName"
        ]
      ],
      "details": [
        [
          "share",
          {
            "unit": "%",
            "prefix": "占他发言 "
          }
        ]
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "爱发卡片的是哪类人"
  },
  "cross.cardCrowd::personal": {
    "title": "卡片×人群",
    "description": "爱发卡片的是哪类人",
    "domain": "跨维度",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "total"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "爱发卡片的是哪类人"
  },
  "cross.lengthCrowd::main": {
    "title": "长度×人群",
    "description": "活跃的人说话更长还是更短",
    "domain": "跨维度",
    "view": "comparison",
    "prim": "compare",
    "subject": "group",
    "fields": [
      "people",
      "messages",
      "average",
      "charsPerMessage",
      "members"
    ],
    "format": {
      "unit": "字/条",
      "details": [
        [
          "people",
          {
            "unit": "人"
          }
        ],
        [
          "messages",
          {
            "unit": "条"
          }
        ]
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "活跃的人说话更长还是更短"
  },
  "cross.lengthCrowd::personal": {
    "title": "长度×人群",
    "description": "活跃的人说话更长还是更短",
    "domain": "跨维度",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "messages"
    ],
    "format": {
      "unit": "字"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "活跃的人说话更长还是更短"
  },
  "cross.botHuman::main": {
    "title": "机器人×人类",
    "description": "机器人和人各占多少条",
    "domain": "跨维度",
    "view": "comparison",
    "prim": "compare",
    "subject": "group",
    "fields": [
      "people",
      "share"
    ],
    "format": {
      "unit": "条",
      "details": [
        [
          "people",
          {
            "unit": "人"
          }
        ],
        [
          "share",
          {
            "style": "percent"
          }
        ]
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "机器人和人各占多少条"
  },
  "cross.botHuman::personal": {
    "title": "机器人×人类",
    "description": "机器人和人各占多少条",
    "domain": "跨维度",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "messages",
      "humanMessages"
    ],
    "format": {
      "unit": "%"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "机器人和人各占多少条"
  },
  "cross.repeatNet::main": {
    "title": "复读×人群",
    "description": "复读网络里的圈子",
    "domain": "跨维度",
    "view": "network",
    "prim": "graph",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "",
      "nodes": "person"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "复读网络里的圈子"
  },
  "qa.seqGap::main": {
    "title": "seq 缺口",
    "description": "导出数据里序号跳过了多少条",
    "domain": "数据质量",
    "view": "checks",
    "prim": "meta",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "导出数据里序号跳过了多少条"
  },
  "qa.emptyRef::main": {
    "title": "空引用",
    "description": "回复目标找不到对应消息的有多少条",
    "domain": "数据质量",
    "view": "checks",
    "prim": "meta",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "回复目标找不到对应消息的有多少条"
  },
  "qa.cardParse::main": {
    "title": "卡片解析失败",
    "description": "卡片消息里解析不出字段的比例",
    "domain": "数据质量",
    "view": "checks",
    "prim": "meta",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "卡片消息里解析不出字段的比例"
  },
  "qa.missingField::main": {
    "title": "字段缺失",
    "description": "哪些字段整列为空",
    "domain": "数据质量",
    "view": "checks",
    "prim": "meta",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "哪些字段整列为空"
  },
  "qa.videoDuration::main": {
    "title": "视频时长全 0",
    "description": "视频消息的时长字段全为 0，不可用",
    "domain": "数据质量",
    "view": "checks",
    "prim": "meta",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "视频消息的时长字段全为 0，不可用"
  },
  "qa.systemShare::main": {
    "title": "系统消息占比",
    "description": "系统消息占全部消息的比例",
    "domain": "数据质量",
    "view": "checks",
    "prim": "meta",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    },
    "story": "系统消息占全部消息的比例"
  },
  "media.voice::main": {
    "title": "谁最爱发语音",
    "description": "每人发了多少条语音、累计多少秒",
    "domain": "媒体文件",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [
      "seconds",
      "average"
    ],
    "format": {
      "unit": "条",
      "details": [
        [
          "seconds",
          {
            "style": "duration"
          }
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "每人发了多少条语音、累计多少秒"
  },
  "media.voiceLength::main": {
    "title": "语音时长",
    "description": "每人语音累计时长与平均每条长度",
    "domain": "媒体文件",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [
      "count",
      "average"
    ],
    "format": {
      "unit": "秒",
      "details": [
        [
          "count",
          {
            "unit": " 条"
          }
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "每人语音累计时长与平均每条长度"
  },
  "media.call::main": {
    "title": "群语音与视频通话",
    "description": "每人发起的语音/视频通话次数统计",
    "domain": "媒体文件",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [
      "voice",
      "video"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "每人发起的语音/视频通话次数统计"
  },
  "share.miniApp::main": {
    "title": "常分享的小程序",
    "description": "群里分享最多的小程序以及转发人数",
    "domain": "分享内容",
    "view": "ranking",
    "prim": "rank",
    "subject": "group",
    "fields": [
      "people",
      "samples"
    ],
    "format": {
      "unit": "次",
      "details": [
        [
          "people",
          {
            "unit": " 人分享过"
          }
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "群里分享最多的小程序以及转发人数"
  },
  "share.miniApp::personal": {
    "title": "常分享的小程序",
    "description": "个人分享的小程序次数与最常转发的小程序",
    "domain": "分享内容",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "top",
      "topCount",
      "distinct"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "个人分享的小程序次数与最常转发的小程序"
  },
  "share.videoFeed::main": {
    "title": "视频动态与直播",
    "description": "群里转发最多的视频号作者与直播分享",
    "domain": "分享内容",
    "view": "ranking",
    "prim": "rank",
    "subject": "group",
    "fields": [
      "people",
      "live",
      "samples"
    ],
    "format": {
      "unit": "次",
      "details": [
        [
          "people",
          {
            "unit": " 人转发过"
          }
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "群里转发最多的视频号作者与直播分享"
  },
  "share.videoFeed::personal": {
    "title": "视频动态与直播",
    "description": "个人转发的视频号次数与常转作者",
    "domain": "分享内容",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "top",
      "topCount",
      "distinct",
      "live"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "个人转发的视频号次数与常转作者"
  },
  "share.article::main": {
    "title": "文章与公众号来源",
    "description": "群里分享最多的文章与公众号来源",
    "domain": "分享内容",
    "view": "ranking",
    "prim": "rank",
    "subject": "group",
    "fields": [
      "people",
      "samples"
    ],
    "format": {
      "unit": "次",
      "details": [
        [
          "people",
          {
            "unit": " 人分享过"
          }
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "群里分享最多的文章与公众号来源"
  },
  "share.article::personal": {
    "title": "文章与公众号来源",
    "description": "个人分享的文章次数与常转公众号",
    "domain": "分享内容",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "top",
      "topCount",
      "distinct"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    },
    "story": "个人分享的文章次数与常转公众号"
  },
  "play.solitaire::main": {
    "title": "群接龙积极分子",
    "description": "谁最常发起或参与群接龙",
    "domain": "趣味玩法",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [
      "count"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "谁最常发起或参与群接龙"
  },
  "play.wallet::main": {
    "title": "群红包与转账",
    "description": "每人发红包与转账的次数分布（不统计金额）",
    "domain": "趣味玩法",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [
      "redPackets",
      "transfers"
    ],
    "format": {
      "unit": "次",
      "details": [
        [
          "redPackets",
          {
            "prefix": "红包 ",
            "unit": " 次"
          }
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    },
    "story": "每人发红包与转账的次数分布（不统计金额）"
  }
};
