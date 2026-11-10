/* Explicit named-output presentation decisions. Edit alongside manifest bindings. */
window.STANDARD_ADAPTATIONS = {
  "group.profile::main": {
    "title": "群身份",
    "description": "群名、群号、群主、成员总数——这份报告讲的是哪个群",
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
    }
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
    }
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
    }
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
    }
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
    }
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
    }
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
    }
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
    }
  },
  "time.night::main": {
    "title": "深夜份额",
    "description": "0–5 点发言占个人总条数的比例",
    "domain": "时间作息",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "",
      "style": "percent",
      "digits": 1
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    }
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
    }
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
    }
  },
  "time.golden::personal": {
    "title": "黄金 15 分钟 · 个人明细",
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
    }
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
    }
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
    }
  },
  "time.hour::personal": {
    "title": "24 小时分布 · 个人明细",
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
    }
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
    }
  },
  "time.weekday::personal": {
    "title": "7 星期分布 · 个人明细",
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
    }
  },
  "time.month::main": {
    "title": "12 月分布",
    "description": "一年里哪个月最吵",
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
    }
  },
  "time.month::personal": {
    "title": "12 月分布 · 个人明细",
    "description": "一年里哪个月最吵",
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
    }
  },
  "time.allNight::main": {
    "title": "熬夜代价",
    "description": "熬夜的第二天是不是话变少了",
    "domain": "时间作息",
    "view": "comparison",
    "prim": "compare",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "time.allNight::personal": {
    "title": "熬夜代价 · 个人明细",
    "description": "熬夜的第二天是不是话变少了",
    "domain": "时间作息",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "nights",
      "after",
      "before"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "time.drift::main": {
    "title": "月度作息漂移",
    "description": "每月作息分布和上个月差多远",
    "domain": "时间作息",
    "view": "trend",
    "prim": "series",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "time.drift::personal": {
    "title": "月度作息漂移 · 个人明细",
    "description": "每月作息分布和上个月差多远",
    "domain": "时间作息",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "months",
      "worst"
    ],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "time.early::main": {
    "title": "清晨份额",
    "description": "5–8 点发言占比，看谁起得早",
    "domain": "时间作息",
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
    }
  },
  "msg.latency::main": {
    "title": "个人回复时延",
    "description": "别人说话后他多久回（按被回复者聚合）",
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
    }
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
    }
  },
  "msg.flood::main": {
    "title": "刷屏段",
    "description": "谁连续发 5 条以上、相邻不超 30 秒",
    "domain": "消息行为",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [
      "longest"
    ],
    "format": {
      "unit": "段"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    }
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
    }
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
    }
  },
  "msg.punct::main": {
    "title": "标点密度",
    "description": "每千字用几个标点，分不用/正常/密集三态",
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
    }
  },
  "msg.typing::main": {
    "title": "打字节奏",
    "description": "相邻两条消息的间隔中位数",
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
    }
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
    }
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
    }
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
    }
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
    }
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
    }
  },
  "msg.lengthDist::main": {
    "title": "长度分布",
    "description": "他的消息长度分布和全群差多远（KS 距离）",
    "domain": "消息行为",
    "view": "vector",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    }
  },
  "msg.lengthHour::main": {
    "title": "长度×时段",
    "description": "一天里哪个时段的发言最长",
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
    }
  },
  "msg.lengthHour::personal": {
    "title": "长度×时段 · 个人明细",
    "description": "一天里哪个时段的发言最长",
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
    }
  },
  "social.pagerank::main": {
    "title": "影响力 PageRank",
    "description": "谁在这个 @ 网络里最核心",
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
    }
  },
  "social.focus::main": {
    "title": "专注度",
    "description": "他 @ 的人里，有没有一个人占了过半",
    "domain": "社交网络",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [
      "target"
    ],
    "format": {
      "unit": "",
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
    }
  },
  "social.cited::main": {
    "title": "被引用率",
    "description": "他的发言被回复的比例",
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
    }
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
    }
  },
  "social.forward::main": {
    "title": "按合并转发条数",
    "description": "谁转发得最多",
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
    }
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
    }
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
    }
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
    }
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
    }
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
    }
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
    }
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
    }
  },
  "social.balance::main": {
    "title": "双向对等度",
    "description": "两个人互相回复的比例是否对等",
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
    }
  },
  "social.balance::personal": {
    "title": "双向对等度 · 个人明细",
    "description": "两个人互相回复的比例是否对等",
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
    }
  },
  "social.arrow::main": {
    "title": "纯单箭头",
    "description": "只有 A 找 B、B 从不找 A 的配对",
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
    }
  },
  "social.arrow::personal": {
    "title": "纯单箭头 · 个人明细",
    "description": "只有 A 找 B、B 从不找 A 的配对",
    "domain": "社交网络",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "target",
      "targetName"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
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
    }
  },
  "social.repeatFaction::personal": {
    "title": "复读派系 · 个人明细",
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
    }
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
    }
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
    }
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
    }
  },
  "social.interactVerbs::personal": {
    "title": "互动动词分布 · 个人明细",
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
    }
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
    }
  },
  "social.bridge::main": {
    "title": "桥接者",
    "description": "连接两个圈子的人是谁",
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
    }
  },
  "social.community::main": {
    "title": "小团体",
    "description": "用标签传播把群切成几个圈子",
    "domain": "社交网络",
    "view": "community",
    "prim": "graph",
    "subject": "group",
    "fields": [
      "members"
    ],
    "format": {
      "unit": "",
      "nodes": "community"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "rel.ignored::main": {
    "title": "谁总被无视",
    "description": "被 @ 后 30 分钟没说话的比例",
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
    }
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
    }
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
    }
  },
  "rel.pet::main": {
    "title": "群宠/群欺",
    "description": "被 @ 和被互动最多/最少的人",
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
    }
  },
  "rel.replyTendency::main": {
    "title": "回复倾向",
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
    }
  },
  "rel.closest::main": {
    "title": "最黏的一对",
    "description": "两个人互相回复次数最多的组合",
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
    }
  },
  "rel.closest::personal": {
    "title": "最黏的一对 · 个人明细",
    "description": "两个人互相回复次数最多的组合",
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
    }
  },
  "rel.oneArrow::main": {
    "title": "单箭头榜",
    "description": "我总找你、你从不理我",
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
      "unit": "次",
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
    }
  },
  "rel.oneArrow::personal": {
    "title": "单箭头榜 · 个人明细",
    "description": "我总找你、你从不理我",
    "domain": "关系情感",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "to",
      "back"
    ],
    "format": {
      "unit": "次",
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
    }
  },
  "rel.intimate::main": {
    "title": "亲密配对",
    "description": "回复间隔特别短、频率特别高的对",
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
    }
  },
  "rel.intimate::personal": {
    "title": "亲密配对 · 个人明细",
    "description": "回复间隔特别短、频率特别高的对",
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
      "partnerVerb": "交替"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "rel.interact::main": {
    "title": "拍一拍冤家",
    "description": "戳来戳去最多的一对",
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
    }
  },
  "rel.interact::personal": {
    "title": "拍一拍冤家 · 个人明细",
    "description": "戳来戳去最多的一对",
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
    }
  },
  "rel.hobby::main": {
    "title": "同好配对",
    "description": "表情/链接/话题偏好最像的一对",
    "domain": "关系情感",
    "view": "pairs",
    "prim": "pairs",
    "subject": "group",
    "fields": [
      "from",
      "to",
      "sharedPids",
      "sharedCount"
    ],
    "format": {
      "unit": "",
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
      "listReferences": [
        [
          "sharedPids",
          "shared",
          5
        ]
      ],
      "details": [
        [
          "sharedCount",
          {
            "unit": " 个共同对象"
          }
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "rel.hobby::personal": {
    "title": "同好配对 · 个人明细",
    "description": "表情/链接/话题偏好最像的一对",
    "domain": "关系情感",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "with"
    ],
    "format": {
      "unit": "",
      "references": [
        [
          "with",
          "withName"
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "rel.cold::main": {
    "title": "冷落者",
    "description": "发言很多但几乎没人回复的人",
    "domain": "关系情感",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [
      "count"
    ],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    }
  },
  "word.density::main": {
    "title": "信息密度",
    "description": "每句话有多少实词，去掉虚词后还剩多少",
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
    }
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
    }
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
    }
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
      "filter": "nonzero"
    }
  },
  "word.cloud::dedup": {
    "title": "关键词云 · 去复读",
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
      "filter": "nonzero"
    }
  },
  "word.abbrev::main": {
    "title": "缩写与字母词",
    "description": "yyds、awsl、xswl 这类字母词谁用得最多",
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
    }
  },
  "word.habit::main": {
    "title": "口头禅",
    "description": "每个人自己最常用的那几个词",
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
    }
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
    }
  },
  "word.emojiPos::main": {
    "title": "表情位置三态",
    "description": "表情放句首/句中/句尾的偏好",
    "domain": "语言文本",
    "view": "composition",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "条",
      "share": true,
      "order": [
        "单独",
        "句尾",
        "句中"
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "word.emojiPos::personal": {
    "title": "表情位置三态 · 个人明细",
    "description": "表情放句首/句中/句尾的偏好",
    "domain": "语言文本",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "pos",
      "total",
      "kinds"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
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
    }
  },
  "word.pairs::personal": {
    "title": "拼词建议 · 个人明细",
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
    }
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
    }
  },
  "topic.surge::main": {
    "title": "话题突增",
    "description": "哪个词某天突然被刷起来",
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
    }
  },
  "topic.surge::personal": {
    "title": "话题突增 · 个人明细",
    "description": "哪个词某天突然被刷起来",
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
    }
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
    }
  },
  "topic.answerRate::main": {
    "title": "问句回答率",
    "description": "一个提问多久有人回答、多少没被回答",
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
    }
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
    }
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
    }
  },
  "topic.cooccur::personal": {
    "title": "词共现绑定 · 个人明细",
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
    }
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
    }
  },
  "topic.migration::personal": {
    "title": "话题迁移 · 个人明细",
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
    }
  },
  "topic.sentiment::main": {
    "title": "情绪倾向",
    "description": "按月看整体情绪正负变化",
    "domain": "话题语义",
    "view": "trend",
    "prim": "series",
    "subject": "group",
    "fields": [
      "positive",
      "negative"
    ],
    "format": {
      "unit": "%",
      "details": [
        [
          "positive",
          {
            "unit": "正词"
          }
        ],
        [
          "negative",
          {
            "unit": "负词"
          }
        ]
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "topic.sentiment::personal": {
    "title": "情绪倾向 · 个人明细",
    "description": "按月看整体情绪正负变化",
    "domain": "话题语义",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "positive",
      "negative"
    ],
    "format": {
      "unit": "%"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "topic.linkType::main": {
    "title": "链接内容类型",
    "description": "分享的链接是视频/文章/代码仓库",
    "domain": "话题语义",
    "view": "histogram",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "topic.linkType::personal": {
    "title": "链接内容类型 · 个人明细",
    "description": "分享的链接是视频/文章/代码仓库",
    "domain": "话题语义",
    "view": "profile",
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
    }
  },
  "topic.cluster::main": {
    "title": "上下文话题聚类",
    "description": "把消息按话题自动聚成几堆",
    "domain": "话题语义",
    "view": "network",
    "prim": "graph",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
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
    }
  },
  "media.hotImage::personal": {
    "title": "全群最热图片 · 个人明细",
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
    }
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
    }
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
    }
  },
  "media.cards::personal": {
    "title": "卡片来源榜 · 个人明细",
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
    }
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
    }
  },
  "media.links::personal": {
    "title": "链接域名谱 · 个人明细",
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
    }
  },
  "media.biggest::main": {
    "title": "最大的图",
    "description": "单张图体积最大的是哪张、谁发的",
    "domain": "媒体文件",
    "view": "record",
    "prim": "record",
    "subject": "group",
    "fields": [
      "ts",
      "filename"
    ],
    "format": {
      "unit": "MB",
      "style": "bytes"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "media.biggest::personal": {
    "title": "最大的图 · 个人明细",
    "description": "单张图体积最大的是哪张、谁发的",
    "domain": "媒体文件",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "size"
    ],
    "format": {
      "unit": "MB"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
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
    }
  },
  "media.shareTitles::main": {
    "title": "分享内容考古",
    "description": "被分享最多的标题是什么",
    "domain": "媒体文件",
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
      "filter": "nonzero"
    }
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
    }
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
    }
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
    }
  },
  "media.spaceTrend::personal": {
    "title": "每月上传体积 · 个人明细",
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
    }
  },
  "media.fileTypes::main": {
    "title": "文件类型谱",
    "description": "图片/视频/文件的扩展名分布",
    "domain": "媒体文件",
    "view": "histogram",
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
    }
  },
  "media.fileTypes::personal": {
    "title": "文件类型谱 · 个人明细",
    "description": "图片/视频/文件的扩展名分布",
    "domain": "媒体文件",
    "view": "profile",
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
    }
  },
  "emote.overview::main": {
    "title": "表情四类账本",
    "description": "QQ 自带表情 / 商城表情 / 表情包 / Unicode 表情符号，四类各多少条、多少人、多少种",
    "domain": "表情总览",
    "view": "stat",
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
    }
  },
  "emote.mix::main": {
    "title": "四类构成比",
    "description": "四类各占表情总量的百分之几",
    "domain": "表情总览",
    "view": "composition",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "次",
      "share": true,
      "order": [
        "face",
        "market",
        "sticker",
        "emoji",
        "QQ 自带表情",
        "商城表情",
        "表情包",
        "Unicode emoji"
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "emote.mix::personal": {
    "title": "四类构成比 · 个人明细",
    "description": "四类各占表情总量的百分之几",
    "domain": "表情总览",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "kind",
      "total",
      "kinds"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "emote.count::main": {
    "title": "按表情总数",
    "description": "把四类加起来，谁发得最多",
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
    }
  },
  "emote.people::main": {
    "title": "四类渗透率",
    "description": "每一类各有百分之几的人用过",
    "domain": "表情总览",
    "view": "composition",
    "prim": "dist",
    "subject": "group",
    "fields": [
      "share"
    ],
    "format": {
      "unit": "人",
      "details": [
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
    }
  },
  "emote.people::personal": {
    "title": "四类渗透率 · 个人明细",
    "description": "每一类各有百分之几的人用过",
    "domain": "表情总览",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "kinds"
    ],
    "format": {
      "unit": "类"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "emote.bare::main": {
    "title": "裸表情率",
    "description": "只发表情、一个字不打的消息占多少",
    "domain": "表情总览",
    "view": "stat",
    "prim": "stat",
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
            "unit": " 人"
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
    }
  },
  "emote.multi::main": {
    "title": "多表情消息",
    "description": "一条消息里塞了几个表情",
    "domain": "表情总览",
    "view": "composition",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "条",
      "share": true,
      "order": [
        "repeat",
        "mix",
        "同一个表情重复",
        "不同表情混搭"
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "emote.multi::personal": {
    "title": "多表情消息 · 个人明细",
    "description": "一条消息里塞了几个表情",
    "domain": "表情总览",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "messages",
      "emoji"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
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
    }
  },
  "emote.byHour::personal": {
    "title": "表情分时 · 个人明细",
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
    }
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
    }
  },
  "emote.byMonth::personal": {
    "title": "表情分月 · 个人明细",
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
    }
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
    }
  },
  "emote.byWeek::personal": {
    "title": "表情分星期 · 个人明细",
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
    }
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
    }
  },
  "emote.heat::personal": {
    "title": "表情热力 · 个人明细",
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
    }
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
    }
  },
  "emote.ribbon::personal": {
    "title": "表情逐日丝带 · 个人明细",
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
    }
  },
  "face.count::main": {
    "title": "按自带表情次数",
    "description": "谁发的 QQ 小黄脸最多",
    "domain": "QQ 自带表情",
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
    }
  },
  "face.top::main": {
    "title": "最常用自带表情",
    "description": "哪个小黄脸用得最多",
    "domain": "QQ 自带表情",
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
    }
  },
  "face.top::personal": {
    "title": "最常用自带表情 · 个人明细",
    "description": "哪个小黄脸用得最多",
    "domain": "QQ 自带表情",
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
    }
  },
  "face.mood::main": {
    "title": "自带表情情绪",
    "description": "按哭/笑/怒/惊/爱 5 类情绪分",
    "domain": "QQ 自带表情",
    "view": "composition",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "次",
      "order": [
        "哭",
        "笑",
        "怒",
        "惊",
        "爱",
        "赞",
        "惨",
        "其他"
      ],
      "share": true
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "face.mood::personal": {
    "title": "自带表情情绪 · 个人明细",
    "description": "按哭/笑/怒/惊/爱 5 类情绪分",
    "domain": "QQ 自带表情",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "mood",
      "total"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "face.diversity::main": {
    "title": "自带表情多样性",
    "description": "用过几种小黄脸，是不是只反复用那两三个",
    "domain": "QQ 自带表情",
    "view": "histogram",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "次",
      "order": [
        "top3",
        "next7",
        "rest",
        "前 3 名",
        "4–10 名",
        "11 名以后"
      ],
      "share": true
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "face.diversity::personal": {
    "title": "自带表情多样性 · 个人明细",
    "description": "用过几种小黄脸，是不是只反复用那两三个",
    "domain": "QQ 自带表情",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "distinct",
      "total"
    ],
    "format": {
      "unit": "比特"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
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
    }
  },
  "market.top::main": {
    "title": "最常用商城表情",
    "description": "哪个商城表情用得最多",
    "domain": "商城表情",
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
    }
  },
  "market.top::personal": {
    "title": "最常用商城表情 · 个人明细",
    "description": "哪个商城表情用得最多",
    "domain": "商城表情",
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
    }
  },
  "market.package::main": {
    "title": "商城表情出处",
    "description": "这些商城表情都来自哪些表情包",
    "domain": "商城表情",
    "view": "histogram",
    "prim": "dist",
    "subject": "group",
    "fields": [
      "package",
      "distinct"
    ],
    "format": {
      "unit": "次",
      "share": true
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "market.package::personal": {
    "title": "商城表情出处 · 个人明细",
    "description": "这些商城表情都来自哪些表情包",
    "domain": "商城表情",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "package",
      "packages",
      "total"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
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
    }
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
    }
  },
  "pack.people::main": {
    "title": "每人库存",
    "description": "谁收藏的表情包最多",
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
    }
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
    }
  },
  "pack.top::personal": {
    "title": "最热表情包 · 个人明细",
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
    }
  },
  "pack.reuse::main": {
    "title": "表情包复用率",
    "description": "一张表情平均被发几次、多少张只被发过一次",
    "domain": "表情包",
    "view": "histogram",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "张",
      "share": true,
      "order": [
        "once",
        "few",
        "many",
        "over20",
        "只发过 1 次",
        "2–5 次",
        "6–20 次",
        "21 次以上"
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "pack.reuse::personal": {
    "title": "表情包复用率 · 个人明细",
    "description": "一张表情平均被发几次、多少张只被发过一次",
    "domain": "表情包",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "distinct",
      "repeated",
      "total"
    ],
    "format": {
      "unit": "%",
      "style": "percent"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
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
    }
  },
  "pack.spread::main": {
    "title": "表情包传播链",
    "description": "第一个人用过之后，隔多久第二个人才跟用",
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
    }
  },
  "pack.spread::personal": {
    "title": "表情包传播链 · 个人明细",
    "description": "第一个人用过之后，隔多久第二个人才跟用",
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
    }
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
    }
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
    }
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
    }
  },
  "pack.timeline::personal": {
    "title": "表情包月趋势 · 个人明细",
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
    }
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
    }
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
    }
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
    }
  },
  "emoji.top::personal": {
    "title": "最常用 emoji · 个人明细",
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
    }
  },
  "emoji.mood::main": {
    "title": "emoji 情绪分类",
    "description": "按 10 类情绪分（哭/笑/怒/惊/爱/赞/食/兽/物/杂）",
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
    }
  },
  "emoji.mood::personal": {
    "title": "emoji 情绪分类 · 个人明细",
    "description": "按 10 类情绪分（哭/笑/怒/惊/爱/赞/食/兽/物/杂）",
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
    }
  },
  "emoji.diversity::main": {
    "title": "emoji 多样性",
    "description": "用过多少种 emoji、集中度如何",
    "domain": "Unicode 表情",
    "view": "histogram",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "次",
      "order": [
        "top10",
        "next20",
        "rest",
        "前 10 名",
        "11–30 名"
      ],
      "share": true
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "emoji.diversity::personal": {
    "title": "emoji 多样性 · 个人明细",
    "description": "用过多少种 emoji、集中度如何",
    "domain": "Unicode 表情",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "distinct",
      "total"
    ],
    "format": {
      "unit": "比特"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "meme.hot::main": {
    "title": "梗榜",
    "description": "全群公认的梗，按出现次数排",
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
    }
  },
  "meme.hot::personal": {
    "title": "梗榜 · 个人明细",
    "description": "全群公认的梗，按出现次数排",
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
    }
  },
  "meme.long::main": {
    "title": "长梗榜",
    "description": "多字短语型的长梗（≥4 字）",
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
    }
  },
  "meme.long::personal": {
    "title": "长梗榜 · 个人明细",
    "description": "多字短语型的长梗（≥4 字）",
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
    }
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
    }
  },
  "meme.repeat::personal": {
    "title": "复读榜 · 个人明细",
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
    }
  },
  "meme.chain::main": {
    "title": "接龙榜",
    "description": "接龙事件最多的是哪一段",
    "domain": "梗文化",
    "view": "memes",
    "prim": "rank",
    "subject": "group",
    "fields": [
      "text",
      "senders",
      "durationSeconds",
      "ts",
      "initiator"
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
          "durationSeconds",
          {
            "scale": 0.016666666666666666,
            "digits": 0,
            "unit": " 分钟",
            "prefix": "持续 "
          }
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    }
  },
  "meme.chain::personal": {
    "title": "接龙榜 · 个人明细",
    "description": "接龙事件最多的是哪一段",
    "domain": "梗文化",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "segments",
      "best"
    ],
    "format": {
      "unit": "段"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "meme.short::main": {
    "title": "短梗通道",
    "description": "2–4 字、词典里没有但用法固定的词",
    "domain": "梗文化",
    "view": "memes",
    "prim": "rank",
    "subject": "group",
    "fields": [
      "senders",
      "inDict"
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
      "filter": "nonzero",
      "top": 30
    }
  },
  "meme.short::personal": {
    "title": "短梗通道 · 个人明细",
    "description": "2–4 字、词典里没有但用法固定的词",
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
    }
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
    }
  },
  "meme.numeric::personal": {
    "title": "纯数字串 · 个人明细",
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
    }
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
    }
  },
  "meme.verdicts::personal": {
    "title": "五类判定 · 个人明细",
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
    }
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
    }
  },
  "meme.repeatFollowers::main": {
    "title": "按被复读次数",
    "description": "谁的话最常被大家跟着复读",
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
    }
  },
  "meme.repeatInitiators::main": {
    "title": "按首发次数",
    "description": "谁最爱起头带节奏",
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
    }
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
    }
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
    }
  },
  "person.ghost::main": {
    "title": "装死者",
    "description": "加群了但几乎不说话的人",
    "domain": "行为画像",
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
    }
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
    }
  },
  "person.twin::main": {
    "title": "相似度双子",
    "description": "行为最像的两个人",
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
    }
  },
  "person.twin::personal": {
    "title": "相似度双子 · 个人明细",
    "description": "行为最像的两个人",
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
    }
  },
  "person.robotLike::main": {
    "title": "最像机器人",
    "description": "发言规律得像定时任务的人",
    "domain": "行为画像",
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
    }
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
    }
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
    }
  },
  "person.air::main": {
    "title": "空气人",
    "description": "在群里但完全没存在感的人",
    "domain": "行为画像",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "count",
      "days"
    ],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "asc",
      "filter": "nonzero"
    }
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
    }
  },
  "life.silence::personal": {
    "title": "沉默期 · 个人明细",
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
    }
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
    }
  },
  "life.revival::personal": {
    "title": "复活事件 · 个人明细",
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
    }
  },
  "life.cohort::main": {
    "title": "老人 vs 新人",
    "description": "建群就在的人和后来加入的人，行为差多少",
    "domain": "生命周期",
    "view": "comparison",
    "prim": "compare",
    "subject": "group",
    "fields": [
      "people",
      "average",
      "averageChars",
      "nightShare"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "life.cohort::personal": {
    "title": "老人 vs 新人 · 个人明细",
    "description": "建群就在的人和后来加入的人，行为差多少",
    "domain": "生命周期",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "mine",
      "cohort",
      "people"
    ],
    "format": {
      "unit": "%"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "life.curve::main": {
    "title": "活跃度曲线",
    "description": "每一天发了多少条，一眼看出群的起伏",
    "domain": "生命周期",
    "view": "trend",
    "prim": "series",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "life.curve::personal": {
    "title": "活跃度曲线 · 个人明细",
    "description": "每一天发了多少条，一眼看出群的起伏",
    "domain": "生命周期",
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
    }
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
    }
  },
  "life.activePeople::personal": {
    "title": "每日活跃人数 · 个人明细",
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
    }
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
    }
  },
  "life.concentration::personal": {
    "title": "参与集中度 · 个人明细",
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
    }
  },
  "life.span::main": {
    "title": "存活率曲线",
    "description": "第一次说话的人，多少天后还在说",
    "domain": "生命周期",
    "view": "histogram",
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
    }
  },
  "life.span::personal": {
    "title": "存活率曲线 · 个人明细",
    "description": "第一次说话的人，多少天后还在说",
    "domain": "生命周期",
    "view": "profile",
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
    }
  },
  "life.halfLife::main": {
    "title": "半衰期",
    "description": "一半活跃的人多久换一批",
    "domain": "生命周期",
    "view": "histogram",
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
    }
  },
  "life.halfLife::personal": {
    "title": "半衰期 · 个人明细",
    "description": "一半活跃的人多久换一批",
    "domain": "生命周期",
    "view": "profile",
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
    }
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
    }
  },
  "life.monthlyPeople::personal": {
    "title": "月度活跃人数 · 个人明细",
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
    }
  },
  "life.phase::main": {
    "title": "生命阶段拐点",
    "description": "群的活跃度有没有明显的阶段性转折",
    "domain": "生命周期",
    "view": "trend",
    "prim": "series",
    "subject": "group",
    "fields": [
      "change",
      "turning"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "life.phase::personal": {
    "title": "生命阶段拐点 · 个人明细",
    "description": "群的活跃度有没有明显的阶段性转折",
    "domain": "生命周期",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "from",
      "to",
      "months"
    ],
    "format": {
      "unit": "%"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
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
    }
  },
  "rec.longest::personal": {
    "title": "最长一条 · 个人明细",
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
    }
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
    }
  },
  "rec.busiestMinute::personal": {
    "title": "最热闹一分钟 · 个人明细",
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
    }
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
    }
  },
  "rec.sameSecond::personal": {
    "title": "一秒多人 · 个人明细",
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
    }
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
    }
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
    }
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
    }
  },
  "rec.topText::personal": {
    "title": "最高频文本 · 个人明细",
    "description": "被发过最多遍的同一段文字",
    "domain": "极端纪录",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "text",
      "matching",
      "group"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "rec.emojiBomb::main": {
    "title": "表情轰炸",
    "description": "一条消息里表情最多的",
    "domain": "极端纪录",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "个",
      "factReferences": [
        [
          "best",
          "pid",
          "who"
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    }
  },
  "rec.imageBurst::main": {
    "title": "图片连发",
    "description": "连续发图最多的人",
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
    }
  },
  "rec.floodKing::main": {
    "title": "连续刷屏王",
    "description": "一口气连发最多条的人",
    "domain": "极端纪录",
    "view": "ranking",
    "prim": "rank",
    "subject": "person",
    "fields": [],
    "format": {
      "unit": "段"
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    }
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
    }
  },
  "cmp.stability::main": {
    "title": "榜单稳定度",
    "description": "冠军榜换过几个人",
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
    }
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
    }
  },
  "cmp.oneDayKing::personal": {
    "title": "一日之王 · 个人明细",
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
    }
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
    }
  },
  "cmp.dayNight::main": {
    "title": "昼夜比",
    "description": "每个人白天/夜里发言比例",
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
    }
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
    }
  },
  "cmp.monthlyChampion::personal": {
    "title": "月度冠军 · 个人明细",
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
    }
  },
  "cmp.monthOverMonth::main": {
    "title": "环比变化",
    "description": "这个月比上个月多了还是少了",
    "domain": "对比排名",
    "view": "change",
    "prim": "pairs",
    "subject": "group",
    "fields": [
      "from",
      "to",
      "before",
      "after"
    ],
    "format": {
      "unit": "%",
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
      "rank": "none",
      "filter": "all"
    }
  },
  "cmp.monthOverMonth::personal": {
    "title": "环比变化 · 个人明细",
    "description": "这个月比上个月多了还是少了",
    "domain": "对比排名",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "from",
      "to",
      "before",
      "after",
      "months",
      "transitions"
    ],
    "format": {
      "unit": "%"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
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
    }
  },
  "cmp.halfYear::personal": {
    "title": "前半段 vs 后半段 · 个人明细",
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
    }
  },
  "cmp.qaRole::main": {
    "title": "提问/回答角色",
    "description": "谁专门问、谁专门答",
    "domain": "对比排名",
    "view": "roles",
    "prim": "pairs",
    "subject": "group",
    "fields": [
      "from",
      "to"
    ],
    "format": {
      "unit": "次",
      "eligibleField": "eligible",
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
      "rank": "none",
      "filter": "nonzero"
    }
  },
  "cmp.qaRole::personal": {
    "title": "提问/回答角色 · 个人明细",
    "description": "谁专门问、谁专门答",
    "domain": "对比排名",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "asked",
      "answered",
      "partner",
      "partnerTimes"
    ],
    "format": {
      "unit": "次",
      "references": [
        [
          "partner",
          "partnerName"
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "cmp.weekly::main": {
    "title": "周榜",
    "description": "按周排的冠军变化",
    "domain": "对比排名",
    "view": "trend",
    "prim": "series",
    "subject": "group",
    "fields": [
      "people",
      "week"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "cmp.weekly::personal": {
    "title": "周榜 · 个人明细",
    "description": "按周排的冠军变化",
    "domain": "对比排名",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "week",
      "weeks",
      "total"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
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
    }
  },
  "play.stickerCup::main": {
    "title": "表情包大赛",
    "description": "单张表情被用最多的排行",
    "domain": "可玩性",
    "view": "ranking",
    "prim": "rank",
    "subject": "group",
    "fields": [
      "topSender",
      "senders"
    ],
    "format": {
      "unit": "次",
      "references": [
        [
          "topSender",
          "topSenderName"
        ]
      ],
      "details": [
        [
          "topSenderName",
          {
            "prefix": "用最多的是 "
          }
        ]
      ]
    },
    "rule": {
      "rank": "desc",
      "filter": "nonzero"
    }
  },
  "play.stickerCup::personal": {
    "title": "表情包大赛 · 个人明细",
    "description": "单张表情被用最多的排行",
    "domain": "可玩性",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "token",
      "distinct",
      "total"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "play.mbti::main": {
    "title": "群内 MBTI",
    "description": "四轴二分出 16 型人格（M=Member，B=Behavior）",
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
    }
  },
  "struct.gini::main": {
    "title": "发言基尼",
    "description": "发言是不是高度集中",
    "domain": "结构统计",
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
    }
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
    }
  },
  "struct.entropy::main": {
    "title": "时间熵",
    "description": "发言在 24 小时里摊得匀不匀",
    "domain": "结构统计",
    "view": "stat",
    "prim": "stat",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "bit"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "struct.hhi::main": {
    "title": "HHI",
    "description": "发言集中度指数",
    "domain": "结构统计",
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
    }
  },
  "struct.density::main": {
    "title": "网络密度",
    "description": "@ 网络里实际连了多少条边",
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
    }
  },
  "struct.lengthEntropy::main": {
    "title": "长度熵",
    "description": "消息长度分得散不散",
    "domain": "结构统计",
    "view": "stat",
    "prim": "stat",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "bit"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "struct.textEntropy::main": {
    "title": "文本熵",
    "description": "用词多样性",
    "domain": "结构统计",
    "view": "stat",
    "prim": "stat",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "bit"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "struct.zipf::main": {
    "title": "词频 Zipf",
    "description": "词频分布是不是符合幂律",
    "domain": "结构统计",
    "view": "zipf",
    "prim": "dist",
    "subject": "group",
    "fields": [
      "word"
    ],
    "format": {
      "unit": "次",
      "axis": "natural"
    },
    "rule": {
      "rank": "none",
      "filter": "all",
      "top": 30
    }
  },
  "struct.zipf::personal": {
    "title": "词频 Zipf · 个人明细",
    "description": "词频分布是不是符合幂律",
    "domain": "结构统计",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "words",
      "distinct"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "struct.repeatPower::main": {
    "title": "复读幂律",
    "description": "复读次数分布的长尾有多长",
    "domain": "结构统计",
    "view": "histogram",
    "prim": "dist",
    "subject": "group",
    "fields": [],
    "format": {
      "unit": "段",
      "axis": "natural"
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "struct.repeatPower::personal": {
    "title": "复读幂律 · 个人明细",
    "description": "复读次数分布的长尾有多长",
    "domain": "结构统计",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "segments",
      "longest"
    ],
    "format": {
      "unit": "段"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "hist.necro::main": {
    "title": "化石级消息",
    "description": "隔了很久才被回复的老消息",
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
    }
  },
  "hist.necro::personal": {
    "title": "化石级消息 · 个人明细",
    "description": "隔了很久才被回复的老消息",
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
    }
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
    }
  },
  "hist.types::personal": {
    "title": "消息类型演化 · 个人明细",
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
    }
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
    }
  },
  "hist.system::personal": {
    "title": "系统消息史 · 个人明细",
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
    }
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
    }
  },
  "cross.cardCrowd::personal": {
    "title": "卡片×人群 · 个人明细",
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
    }
  },
  "cross.replyBond::main": {
    "title": "回复×关系强度",
    "description": "关系越近回复越快吗",
    "domain": "跨维度",
    "view": "comparison",
    "prim": "compare",
    "subject": "group",
    "fields": [
      "people"
    ],
    "format": {
      "unit": "秒",
      "relationPairs": true,
      "omitFacts": [
        "pairs"
      ],
      "details": [
        [
          "people",
          {
            "unit": "对关系"
          }
        ]
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "cross.replyBond::personal": {
    "title": "回复×关系强度 · 个人明细",
    "description": "关系越近回复越快吗",
    "domain": "跨维度",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "total"
    ],
    "format": {
      "unit": "次"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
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
    }
  },
  "cross.lengthCrowd::personal": {
    "title": "长度×人群 · 个人明细",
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
    }
  },
  "cross.titleBehavior::main": {
    "title": "头衔×行为",
    "description": "有头衔的人行为有没有不同",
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
      "unit": "条",
      "details": [
        [
          "people",
          {
            "unit": "人"
          }
        ],
        [
          "charsPerMessage",
          {
            "unit": "字/条"
          }
        ]
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "cross.titleBehavior::personal": {
    "title": "头衔×行为 · 个人明细",
    "description": "有头衔的人行为有没有不同",
    "domain": "跨维度",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "messages"
    ],
    "format": {
      "unit": ""
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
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
    }
  },
  "cross.botHuman::personal": {
    "title": "机器人×人类 · 个人明细",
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
    }
  },
  "cross.deadAirBond::main": {
    "title": "高低冷场率对比",
    "description": "实验项：按相邻消息间隔计算冷场率，对比最高与最低的四分之一人群",
    "domain": "跨维度",
    "view": "comparison",
    "prim": "compare",
    "subject": "group",
    "fields": [
      "people",
      "chances",
      "cold",
      "members"
    ],
    "format": {
      "unit": "%",
      "omitFacts": [
        "observations"
      ],
      "details": [
        [
          "chances",
          {
            "unit": "次机会"
          }
        ]
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "cross.deadAirBond::personal": {
    "title": "高低冷场率对比 · 个人明细",
    "description": "实验项：按相邻消息间隔计算冷场率，对比最高与最低的四分之一人群",
    "domain": "跨维度",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "chance"
    ],
    "format": {
      "unit": "%"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "cross.timeCrowd::main": {
    "title": "时段×人群",
    "description": "哪类人集中在哪个时段说话",
    "domain": "跨维度",
    "view": "histogram",
    "prim": "dist",
    "subject": "group",
    "fields": [
      "people",
      "members"
    ],
    "format": {
      "order": [
        "凌晨 0–5",
        "早上 6–8",
        "上午 9–11",
        "午间 12–13",
        "下午 14–17",
        "傍晚 18–22",
        "深夜 23"
      ],
      "unit": "条",
      "share": true,
      "details": [
        [
          "people",
          {
            "unit": "人"
          }
        ]
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "cross.timeCrowd::personal": {
    "title": "时段×人群 · 个人明细",
    "description": "哪类人集中在哪个时段说话",
    "domain": "跨维度",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "bucket",
      "total"
    ],
    "format": {
      "unit": "条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "cross.emojiHour::main": {
    "title": "表情×时段",
    "description": "表情用量和时段的关系",
    "domain": "跨维度",
    "view": "histogram",
    "prim": "dist",
    "subject": "group",
    "fields": [
      "messages",
      "amount"
    ],
    "format": {
      "order": [
        "凌晨 0–5",
        "早上 6–8",
        "上午 9–11",
        "午间 12–13",
        "下午 14–17",
        "傍晚 18–22",
        "深夜 23"
      ],
      "unit": "个/条",
      "details": [
        [
          "messages",
          {
            "unit": "条消息"
          }
        ]
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "cross.emojiHour::personal": {
    "title": "表情×时段 · 个人明细",
    "description": "表情用量和时段的关系",
    "domain": "跨维度",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "bucket",
      "messages"
    ],
    "format": {
      "unit": "个/条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
  },
  "cross.imageHour::main": {
    "title": "图片×时段",
    "description": "发图和时段的关系",
    "domain": "跨维度",
    "view": "histogram",
    "prim": "dist",
    "subject": "group",
    "fields": [
      "messages",
      "amount"
    ],
    "format": {
      "order": [
        "凌晨 0–5",
        "早上 6–8",
        "上午 9–11",
        "午间 12–13",
        "下午 14–17",
        "傍晚 18–22",
        "深夜 23"
      ],
      "unit": "张/条",
      "details": [
        [
          "messages",
          {
            "unit": "条消息"
          }
        ]
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "cross.imageHour::personal": {
    "title": "图片×时段 · 个人明细",
    "description": "发图和时段的关系",
    "domain": "跨维度",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "bucket",
      "messages"
    ],
    "format": {
      "unit": "张/条"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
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
    }
  },
  "cross.typeHour::main": {
    "title": "类型×时段",
    "description": "各时段偏爱哪种消息类型",
    "domain": "跨维度",
    "view": "histogram",
    "prim": "dist",
    "subject": "group",
    "fields": [
      "top",
      "messages",
      "counts"
    ],
    "format": {
      "order": [
        "凌晨 0–5",
        "早上 6–8",
        "上午 9–11",
        "午间 12–13",
        "下午 14–17",
        "傍晚 18–22",
        "深夜 23"
      ],
      "unit": "%",
      "details": [
        [
          "top",
          {
            "prefix": "主类型 "
          }
        ],
        [
          "messages",
          {
            "unit": "条消息"
          }
        ]
      ]
    },
    "rule": {
      "rank": "none",
      "filter": "all"
    }
  },
  "cross.typeHour::personal": {
    "title": "类型×时段 · 个人明细",
    "description": "各时段偏爱哪种消息类型",
    "domain": "跨维度",
    "view": "profile",
    "prim": "person",
    "subject": "person",
    "fields": [
      "bucket",
      "top",
      "messages"
    ],
    "format": {
      "unit": "%"
    },
    "rule": {
      "rank": "desc",
      "filter": "all"
    }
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
    }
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
    }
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
    }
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
    }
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
    }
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
    }
  }
};
