# 当前配方、公式与合成输出示例

当前 153 个解读配方、66 个共享指标、212 个具名输出。全部由数据集 → 指标 → 配方执行。

本文件由 `python tools/build_analysis_methods.py` 生成；逐项方法的人工说明保存在 `tools/analysis_methods.tsv`，绑定、边界、源码和示例读取当前运行目录。示例只来自公开合成语料，不是现实群聊结论。

消息范围与成员筛选由整份报告统一设置，算法和预处理参数按项独立。自然日采用东八区。默认样本门槛为 `max(5, min(200, round(人均发言量 × 0.1)))`；某些指标另用回复数、资源次数或最低峰值作为样本，须查看输出的 `n / minN / state`。0 和不可用状态含义不同。

指标定义拥有公式，配方拥有指标实参、群级与个人投影。下列“共享公式”可以包含多项读数；“本项计算”解释选择了其中哪些读数。完整投影和字段用 `theme.py catalog --item <id>` 查询。

## 001 · group.profile · 群身份

本项计算：读取导出 chatInfo 的群名/群号、导出工具/版本/时间；发言人数取统计成员数。成员总数优先 memberCount，否则读取器回退到 statistics.senders 数量，因此覆盖率并不总可靠。

共享数据：`report_facts`；指标：`report.readings`；指标读数单位：条/比例/天。

共享公式：报告范围聚合与全导出质量观测的分母、比例和连续无记录日

配方操作：`report:group.profile`；实参绑定：`{}`。

解读：读取导出 chatInfo 的群名/群号、导出工具/版本/时间；发言人数取统计成员数。成员总数优先 memberCount，否则读取器回退到 statistics.senders 数量，因此覆盖率并不总可靠。 边界：质量检查基于整份导出；报告规模基于统一筛选范围。缺号与无记录不证明导出不完整。

可调参数：无。

指标实现：[app/measure/metric_report.py:6](../app/measure/metric_report.py#L6)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "meta",
    "facts": {
      "note": "这份报告讲的是哪个群、用什么导出的"
    },
    "detail": [
      {
        "key": "0",
        "cell": {
          "x": {
            "label": "群名",
            "ok": true,
            "value": "夜航船读书会"
          },
          "d": "夜航船读书会"
        }
      },
      {
        "key": "1",
        "cell": {
          "x": {
            "label": "群号",
            "ok": true,
            "value": "926399373"
          },
          "d": "926399373"
        }
      },
      {
        "key": "2",
        "cell": {
          "v": 18,
          "x": {
            "label": "发言人数",
            "ok": true
          },
          "d": "18 人"
        }
      }
    ]
  }
}
```

## 002 · group.span · 时间跨度

本项计算：对过滤后有发言的自然日去重：跨度=末日−首日+1；沉默日=跨度−活跃日；最长沉默=相邻活跃日差−1的最大值。

共享数据：`report_facts`；指标：`report.readings`；指标读数单位：条/比例/天。

共享公式：报告范围聚合与全导出质量观测的分母、比例和连续无记录日

配方操作：`report:group.span`；实参绑定：`{}`。

解读：对过滤后有发言的自然日去重：跨度=末日−首日+1；沉默日=跨度−活跃日；最长沉默=相邻活跃日差−1的最大值。 边界：质量检查基于整份导出；报告规模基于统一筛选范围。缺号与无记录不证明导出不完整。

可调参数：无。

指标实现：[app/measure/metric_report.py:6](../app/measure/metric_report.py#L6)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "meta",
    "facts": {
      "note": "2026-05-01 到 2026-12-05，共 219 天里有 193 天有发言记录"
    },
    "detail": [
      {
        "key": "0",
        "cell": {
          "x": {
            "label": "第一天",
            "ok": true,
            "value": "2026-05-01"
          },
          "d": "2026-05-01"
        }
      },
      {
        "key": "1",
        "cell": {
          "x": {
            "label": "最后一天",
            "ok": true,
            "value": "2026-12-05"
          },
          "d": "2026-12-05"
        }
      },
      {
        "key": "2",
        "cell": {
          "v": 219,
          "x": {
            "label": "跨度",
            "ok": true
          },
          "d": "219 天"
        }
      }
    ]
  }
}
```

## 003 · group.volume · 体量

本项计算：对过滤后消息计条数、正文字符总数、参与人数；日均=总条数÷有发言日数，人均=总条数÷参与人数，平均每条=字符数÷所有消息数。

共享数据：`report_facts`；指标：`report.readings`；指标读数单位：条/比例/天。

共享公式：报告范围聚合与全导出质量观测的分母、比例和连续无记录日

配方操作：`report:group.volume`；实参绑定：`{}`。

解读：对过滤后消息计条数、正文字符总数、参与人数；日均=总条数÷有发言日数，人均=总条数÷参与人数，平均每条=字符数÷所有消息数。 边界：质量检查基于整份导出；报告规模基于统一筛选范围。缺号与无记录不证明导出不完整。

可调参数：无。

指标实现：[app/measure/metric_report.py:6](../app/measure/metric_report.py#L6)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "meta",
    "facts": {
      "note": "只统计通过报告统一筛选的消息；日均分母为有发言记录的天数"
    },
    "detail": [
      {
        "key": "0",
        "cell": {
          "v": 3786,
          "x": {
            "label": "消息条数",
            "ok": true
          },
          "d": "3,786 条"
        }
      },
      {
        "key": "1",
        "cell": {
          "v": 32393,
          "x": {
            "label": "文本字数",
            "ok": true
          },
          "d": "32,393 字"
        }
      },
      {
        "key": "2",
        "cell": {
          "v": 18,
          "x": {
            "label": "参与人数",
            "ok": true
          },
          "d": "18 人"
        }
      }
    ]
  }
}
```

## 004 · group.filter · 剔除明细

本项计算：读取输入筛选统计：保留率=kept÷totalInput；逐原因列 dropped，并列出检测出的机器人。不是重新从报告展示数据推算。

共享数据：`report_facts`；指标：`report.readings`；指标读数单位：条/比例/天。

共享公式：报告范围聚合与全导出质量观测的分母、比例和连续无记录日

配方操作：`report:group.filter`；实参绑定：`{}`。

解读：读取输入筛选统计：保留率=kept÷totalInput；逐原因列 dropped，并列出检测出的机器人。不是重新从报告展示数据推算。 边界：质量检查基于整份导出；报告规模基于统一筛选范围。缺号与无记录不证明导出不完整。

可调参数：无。

指标实现：[app/measure/metric_report.py:6](../app/measure/metric_report.py#L6)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "meta",
    "facts": {
      "note": "保留 3786 条 / 原始 3823 条；判出 1 个机器人"
    },
    "detail": [
      {
        "key": "0",
        "cell": {
          "v": 3823,
          "x": {
            "label": "原始条数",
            "ok": true
          },
          "d": "3,823 条"
        }
      },
      {
        "key": "1",
        "cell": {
          "v": 3786,
          "x": {
            "label": "保留条数",
            "ok": true
          },
          "d": "3,786 条"
        }
      },
      {
        "key": "2",
        "cell": {
          "v": 37,
          "x": {
            "label": "剔除条数",
            "ok": true
          },
          "d": "37 条"
        }
      }
    ]
  }
}
```

## 005 · group.identity · 身份合并

本项计算：读取身份归并索引中的成员数、多名片身份数、合并数、改昵称数、名字回填条数、缺账号/完全无身份条数。

共享数据：`report_facts`；指标：`report.readings`；指标读数单位：条/比例/天。

共享公式：报告范围聚合与全导出质量观测的分母、比例和连续无记录日

配方操作：`report:group.identity`；实参绑定：`{}`。

解读：读取身份归并索引中的成员数、多名片身份数、合并数、改昵称数、名字回填条数、缺账号/完全无身份条数。 边界：质量检查基于整份导出；报告规模基于统一筛选范围。缺号与无记录不证明导出不完整。

可调参数：无。

指标实现：[app/measure/metric_report.py:6](../app/measure/metric_report.py#L6)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "meta",
    "facts": {
      "note": "整份导出归并后 19 人；0 个身份曾被合并"
    },
    "detail": [
      {
        "key": "0",
        "cell": {
          "v": 19,
          "x": {
            "label": "归并人数",
            "ok": true
          },
          "d": "19 个"
        }
      },
      {
        "key": "1",
        "cell": {
          "v": 0,
          "x": {
            "label": "多名片身份",
            "ok": true
          },
          "d": "0 个"
        }
      },
      {
        "key": "2",
        "cell": {
          "v": 0,
          "x": {
            "label": "合并身份数",
            "ok": true
          },
          "d": "0 个"
        }
      }
    ]
  }
}
```

## 006 · group.resources · 资源体积

本项计算：按资源类型累计发送次数和资源声明体积，列原始/归并后 JSON 文件大小；资源重复发送会重复累计，不等于去重磁盘占用。

共享数据：`report_facts`；指标：`report.readings`；指标读数单位：条/比例/天。

共享公式：报告范围聚合与全导出质量观测的分母、比例和连续无记录日

配方操作：`report:group.resources`；实参绑定：`{}`。

解读：按资源类型累计发送次数和资源声明体积，列原始/归并后 JSON 文件大小；资源重复发送会重复累计，不等于去重磁盘占用。 边界：质量检查基于整份导出；报告规模基于统一筛选范围。缺号与无记录不证明导出不完整。

可调参数：无。

指标实现：[app/measure/metric_report.py:6](../app/measure/metric_report.py#L6)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "meta",
    "facts": {
      "note": "媒体资源合计 54.2 MB（不含文本）"
    },
    "detail": [
      {
        "key": "0",
        "cell": {
          "v": 158,
          "x": {
            "label": "图片",
            "ok": true
          },
          "d": "28.3 MB · 158 个"
        }
      },
      {
        "key": "1",
        "cell": {
          "v": 2,
          "x": {
            "label": "视频",
            "ok": true
          },
          "d": "11.0 MB · 2 个"
        }
      },
      {
        "key": "2",
        "cell": {
          "v": 2,
          "x": {
            "label": "语音",
            "ok": true
          },
          "d": "0.1 MB · 2 个"
        }
      }
    ]
  }
}
```

## 007 · group.notices · 分析提示

本项计算：整份导出扫描已知字段质量规则，再将缺失、解析失败、零时长等诊断投影到报告。未命中只能称未发现已知缺陷，不能证明数据完整。

共享数据：`report_facts`；指标：`report.readings`；指标读数单位：条/比例/天。

共享公式：报告范围聚合与全导出质量观测的分母、比例和连续无记录日

配方操作：`report:group.notices`；实参绑定：`{}`。

解读：整份导出扫描已知字段质量规则，再将缺失、解析失败、零时长等诊断投影到报告。未命中只能称未发现已知缺陷，不能证明数据完整。 边界：质量检查基于整份导出；报告规模基于统一筛选范围。缺号与无记录不证明导出不完整。

可调参数：无。

指标实现：[app/measure/metric_report.py:6](../app/measure/metric_report.py#L6)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "meta",
    "facts": {
      "note": "整份导出的已知字段检查；未发现缺陷不代表导出完整"
    },
    "detail": [
      {
        "key": "0",
        "cell": {
          "v": 4,
          "x": {
            "label": "时长缺失",
            "ok": false
          },
          "d": "4 / 4"
        }
      }
    ]
  }
}
```

## 008 · time.rhythm · 昼夜节律指纹

本项计算：个人24小时发言向量归一化，与人工给定的晨型/夜型/双峰/全天/脉冲五条原型求余弦相似度；取最高相似度及标签，不是聚类或睡眠检测。

共享数据：`temporal`；指标：`activity.rhythm`；指标读数单位：相似度。

共享公式：成员 24 小时消息向量归一化，与五条人工参考曲线计算余弦相似度并选择最高者

配方操作：`rhythm`；实参绑定：`{}`。

解读：作息标签、类型分布与个人小时曲线可以配合展示。 边界：五种类型来自人工原型，不是学习出的分类，也不代表真实睡眠或人格。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metric_activity.py:109](../app/measure/metric_activity.py#L109)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 21,
        "v": 0.81,
        "d": "脉冲 · 相似度 0.81",
        "x": {
          "label": "脉冲",
          "score": 0.81,
          "messages": 298
        }
      }
    },
    "facts": {
      "note": "按与原型曲线的相似度分类（夜型 11 人；全天 3 人；脉冲 3 人）",
      "total": 17,
      "typeGroups": [
        {
          "label": "全天",
          "people": 3,
          "examples": [
            "20000015",
            "20000016",
            "20000018"
          ]
        },
        {
          "label": "夜型",
          "people": 11,
          "examples": [
            "20000010",
            "20000002",
            "20000011"
          ]
        },
        {
          "label": "脉冲",
          "people": 3,
          "examples": [
            "20000006",
            "20000009",
            "20000001"
          ]
        }
      ]
    }
  }
}
```

## 009 · time.night · 深夜份额

本项计算：配方 time.night 引用共享指标 activity.hourShare；数据集 temporal。公式：指定小时内消息数 ÷ 同一范围全部消息数；跨午夜按环形区间，终点不含。操作：person-share。参数：{'start': '$night.start_hour', 'end': '$night.end_hour'}。这是发消息的时间分布，不能证明睡眠时长。

共享数据：`temporal`；指标：`activity.hourShare`；指标读数单位：比例。

共享公式：指定小时内消息数 ÷ 同一范围全部消息数；跨午夜按环形区间，终点不含

配方操作：`person-share`；实参绑定：`{"start": "$night.start_hour", "end": "$night.end_hour"}`。

解读：夜间占比榜、昼夜比例卡、个人与全群对照都可使用同一个指标。 边界：这是发消息的时间分布，不能证明睡眠时长。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`、`night.start_hour`、`night.end_hour`。

指标实现：[app/measure/metrics.py:74](../app/measure/metrics.py#L74)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 21,
        "v": 0.22483221476510068,
        "x": {
          "numerator": 67,
          "denominator": 298
        }
      }
    },
    "facts": {
      "total": 17,
      "numerator": 873,
      "denominator": 3786,
      "note": "0–6 点（终点不含）；873 / 3786 条消息；个人样本门槛 21 条"
    }
  }
}
```

## 010 · time.weekend · 周末偏移

本项计算：个人周六日消息占比−全群周六日消息占比；标签按个人份额>40%为周末型、<20%为工作日型，其余均衡；没有比较两套小时作息。

共享数据：`temporal`；指标：`activity.weekendOffset`；指标读数单位：比例差。

共享公式：个人周末消息占比减同范围已识别成员的全群周末消息占比，保留个人周末分子与总数

配方操作：`weekend`；实参绑定：`{}`。

解读：对照个人与全群周末消息份额。 边界：没有按周末和平日的天数归一化，不代表每天的聊天强度。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metric_activity.py:122](../app/measure/metric_activity.py#L122)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 21,
        "v": -0.0307,
        "d": "周末型 · 周末 47.0%",
        "x": {
          "label": "周末型"
        }
      }
    },
    "facts": {
      "note": "全群周末占比 50.1%（周末型 16 人；均衡 1 人）",
      "total": 17,
      "typeGroups": [
        {
          "label": "周末型",
          "people": 16,
          "examples": [
            "20000015",
            "20000016",
            "20000003"
          ]
        },
        {
          "label": "均衡",
          "people": 1,
          "examples": [
            "20000018"
          ]
        }
      ]
    }
  }
}
```

## 011 · time.golden · 黄金 15 分钟

本项计算：滑动半开分钟窗口[start,start+15)，按条数降序、时间升序贪心取最多10个互不重叠窗口，附3条摘录；不是最优窗口集合。

共享数据：`temporal`；指标：`activity.denseWindow`；指标读数单位：条。

共享公式：分钟桶上连续十五分钟窗口的最大消息数，终点不含

配方操作：`time-window:golden`；实参绑定：`{}`。

解读：滑动半开分钟窗口[start,start+15)，按条数降序、时间升序贪心取最多10个互不重叠窗口，附3条摘录；不是最优窗口集合。 边界：分钟桶采用终点不含的十五分钟区间，不推断消息意义。

可调参数：无。

指标实现：[app/measure/metric_calendar.py:23](../app/measure/metric_calendar.py#L23)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "record",
    "row": {
      ".": {
        "v": 41,
        "d": "41 条",
        "x": {
          "ts": 1781308800000,
          "time": "06-13 08:00",
          "text": "06-13 08:00 – 08:00"
        }
      }
    },
    "facts": {
      "records": [
        {
          "value": 41,
          "ts": 1781308800000,
          "end_ts": 1781309700000,
          "text": "换了个名片\n\n👍😂\n\n👍",
          "people": 9,
          "members": [
            "20000001",
            "20000002",
            "20000003",
            "20000004",
            "20000005",
            "20000006",
            "20000007",
            "20000008"
          ]
        },
        {
          "value": 16,
          "ts": 1783612800000,
          "end_ts": 1783613700000,
          "text": "我想读绝版书吧\n\n要不读绝版书好了\n\n建议读绝版书成吗",
          "people": 7,
          "members": [
            "20000001",
            "20000002",
            "20000003",
            "20000004",
            "20000005",
            "20000010",
            "20000011"
          ]
        },
        {
          "value": 16,
          "ts": 1785937200000,
          "end_ts": 1785938100000,
          "text": "@闻笛 说句题外话，最近天气真的一秒入秋\n\n别卷了，十一点了都睡吧\n\n啊这",
          "people": 7,
          "members": [
            "20000001",
            "20000002",
            "20000003",
            "20000006",
            "20000008",
            "20000011",
            "20000014"
          ]
        },
        {
          "value": 16,
          "ts": 1796400000000,
          "end_ts": 1796400900000,
          "text": "这本书第三卷的节奏太慢了，我看了三天还没走出去\n\n有人看过他早期的短篇吗，比长篇锋利得多\n\n今晚八点老地方读书会，来不来",
          "people": 16,
          "members": [
            "20000001",
            "20000002",
            "20000003",
            "20000004",
            "20000005",
            "20000006",
            "20000007",
            "20000008"
          ]
        },
        {
          "value": 16,
          "ts": 1796401200000,
          "end_ts": 1796402100000,
          "text": "有人看过他早期的短篇吗，比长篇锋利得多\n\n今晚八点老地方读书会，来不来\n\n我先把上个月欠的书评补了",
          "people": 16,
          "members": [
            "20000001",
            "20000002",
            "20000003",
            "20000004",
            "20000005",
            "20000006",
            "20000007",
            "20000008"
          ]
        },
        {
          "value": 16,
          "ts": 1796402400000,
          "end_ts": 1796403300000,
          "text": "今晚八点老地方读书会，来不来\n\n我先把上个月欠的书评补了\n\n这个译者换人了，语气完全不一样",
          "people": 16,
          "members": [
            "20000001",
            "20000002",
            "20000003",
            "20000004",
            "20000005",
            "20000006",
            "20000007",
            "20000008"
          ]
        },
        {
          "value": 16,
          "ts": 1796403600000,
          "end_ts": 1796404500000,
          "text": "我先把上个月欠的书评补了\n\n这个译者换人了，语气完全不一样\n\n笑死",
          "people": 16,
          "members": [
            "20000001",
            "20000002",
            "20000003",
            "20000004",
            "20000005",
            "20000006",
            "20000007",
            "20000008"
          ]
        },
        {
          "value": 16,
          "ts": 1796404800000,
          "end_ts": 1796405700000,
          "text": "这个译者换人了，语气完全不一样\n\n笑死\n\n确实",
          "people": 16,
          "members": [
            "20000001",
            "20000002",
            "20000003",
            "20000004",
            "20000005",
            "20000006",
            "20000007",
            "20000008"
          ]
        },
        {
          "value": 16,
          "ts": 1796406000000,
          "end_ts": 1796406900000,
          "text": "笑死\n\n确实\n\n好",
          "people": 16,
          "members": [
            "20000001",
            "20000002",
            "20000003",
            "20000004",
            "20000005",
            "20000006",
            "20000007",
            "20000008"
          ]
        },
        {
          "value": 16,
          "ts": 1796407200000,
          "end_ts": 1796408100000,
          "text": "确实\n\n好\n\n？",
          "people": 16,
          "members": [
            "20000001",
            "20000002",
            "20000003",
            "20000004",
            "20000005",
            "20000006",
            "20000007",
            "20000008"
          ]
        }
      ],
      "note": "按分钟桶滑动连续 15 分钟窗口，终点不含；同样密集时取最早的一段"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 13,
        "d": "06-10 20:00 – 20:01",
        "x": {
          "start": 29684880,
          "count": 13
        }
      }
    }
  }
}
```

## 012 · time.lunch · 午休塌陷

本项计算：午间均量=(12点量+13点量)÷2；邻近均量=(10/11/14/15点量)÷4；v=午间÷邻近。<0.95标低谷，>1.05标高峰，其余持平。

共享数据：`temporal`；指标：`activity.hourContrast`；指标读数单位：比值。

共享公式：目标时段每小时平均消息量除以基准时段每小时平均消息量；基准为零时不适用

配方操作：`lunch`；实参绑定：`{"focus": [12, 13], "baseline": [10, 11, 14, 15]}`。

解读：午间与前后时段的热度对照。 边界：这是发消息量的对照，不能据此证明是否午休。

可调参数：无。

指标实现：[app/measure/metric_activity.py:134](../app/measure/metric_activity.py#L134)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "stat",
    "row": {
      ".": {
        "v": 1.57,
        "d": "1.57"
      }
    },
    "facts": {
      "lunch": 109.5,
      "around": 69.75,
      "note": "午休反而是小高峰：12–13 点平均 110 条/小时，10/11/14/15 点平均 70 条/小时"
    }
  }
}
```

## 013 · time.hour · 24 小时分布

本项计算：配方 time.hour 引用共享指标 activity.distribution；数据集 temporal。公式：按小时、星期或自然月汇总消息条数；月份保留年份并补齐首末观测月之间的空月。操作：distribution。参数：{'dimension': 'hour'}。 同时提供每小时图片数、四类表情使用次数、参与人数/成员和消息类型计数；消息条数仍为主值与均量分母。

共享数据：`temporal`；指标：`activity.distribution`；指标读数单位：条。

共享公式：按小时、星期或自然月汇总消息条数；月份保留年份并补齐首末观测月之间的空月

配方操作：`distribution`；实参绑定：`{"dimension": "hour"}`。

解读：小时钟盘、24 小时热度条、忙闲时段卡；个人报告显示自己的分布。 边界：

可调参数：无。

指标实现：[app/measure/metrics.py:101](../app/measure/metrics.py#L101)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "dist",
    "row": {
      "0": {
        "v": 335,
        "x": {
          "x": "00 点",
          "images": 7,
          "expressions": 64,
          "people": 18,
          "members": [
            "20000001",
            "20000002",
            "20000003",
            "20000004",
            "20000005",
            "20000006",
            "20000007",
            "20000008",
            "20000009",
            "20000010",
            "20000011",
            "20000012",
            "20000013",
            "20000014",
            "20000015",
            "20000016",
            "20000017",
            "20000018"
          ],
          "types": [
            {
              "kind": "face",
              "count": 24
            },
            {
              "kind": "image",
              "count": 7
            },
            {
              "kind": "sticker",
              "count": 4
            },
            {
              "kind": "text",
              "count": 300
            }
          ]
        }
      }
    },
    "facts": {
      "note": "最热闹 21 点（496 条）"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "v": 71,
        "n": 298,
        "x": {
          "hour": 20,
          "total": 298,
          "bins": [
            23,
            14,
            14,
            3,
            8,
            5,
            8,
            5,
            16,
            7,
            3,
            6,
            12,
            4,
            3,
            4,
            3,
            0,
            0,
            33,
            71,
            40,
            13,
            3
          ],
          "hours": [
            {
              "images": 0,
              "expressions": 1,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "text",
                  "count": 23
                }
              ]
            },
            {
              "images": 0,
              "expressions": 1,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "face",
                  "count": 1
                },
                {
                  "kind": "text",
                  "count": 13
                }
              ]
            },
            {
              "images": 0,
              "expressions": 0,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "text",
                  "count": 14
                }
              ]
            },
            {
              "images": 0,
              "expressions": 0,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "text",
                  "count": 3
                }
              ]
            },
            {
              "images": 0,
              "expressions": 2,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "face",
                  "count": 2
                },
                {
                  "kind": "text",
                  "count": 6
                }
              ]
            },
            {
              "images": 0,
              "expressions": 3,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "text",
                  "count": 5
                }
              ]
            },
            {
              "images": 0,
              "expressions": 1,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "face",
                  "count": 1
                },
                {
                  "kind": "text",
                  "count": 7
                }
              ]
            },
            {
              "images": 0,
              "expressions": 0,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "text",
                  "count": 5
                }
              ]
            },
            {
              "images": 0,
              "expressions": 11,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "text",
                  "count": 16
                }
              ]
            },
            {
              "images": 0,
              "expressions": 1,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "face",
                  "count": 1
                },
                {
                  "kind": "text",
                  "count": 6
                }
              ]
            },
            {
              "images": 0,
              "expressions": 0,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "text",
                  "count": 3
                }
              ]
            },
            {
              "images": 0,
              "expressions": 1,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "face",
                  "count": 1
                },
                {
                  "kind": "text",
                  "count": 5
                }
              ]
            },
            {
              "images": 0,
              "expressions": 3,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "face",
                  "count": 2
                },
                {
                  "kind": "text",
                  "count": 10
                }
              ]
            },
            {
              "images": 0,
              "expressions": 0,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "text",
                  "count": 4
                }
              ]
            },
            {
              "images": 0,
              "expressions": 0,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "text",
                  "count": 3
                }
              ]
            },
            {
              "images": 0,
              "expressions": 1,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "text",
                  "count": 4
                }
              ]
            },
            {
              "images": 0,
              "expressions": 1,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "face",
                  "count": 1
                },
                {
                  "kind": "text",
                  "count": 2
                }
              ]
            },
            {
              "images": 0,
              "expressions": 0,
              "people": 0,
              "members": [],
              "types": []
            },
            {
              "images": 0,
              "expressions": 0,
              "people": 0,
              "members": [],
              "types": []
            },
            {
              "images": 1,
              "expressions": 9,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "face",
                  "count": 1
                },
                {
                  "kind": "image",
                  "count": 1
                },
                {
                  "kind": "text",
                  "count": 31
                }
              ]
            },
            {
              "images": 1,
              "expressions": 16,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "face",
                  "count": 4
                },
                {
                  "kind": "file",
                  "count": 1
                },
                {
                  "kind": "image",
                  "count": 1
                },
                {
                  "kind": "sticker",
                  "count": 2
                },
                {
                  "kind": "text",
                  "count": 63
                }
              ]
            },
            {
              "images": 3,
              "expressions": 5,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "card",
                  "count": 2
                },
                {
                  "kind": "face",
                  "count": 2
                },
                {
                  "kind": "image",
                  "count": 3
                },
                {
                  "kind": "sticker",
                  "count": 1
                },
                {
                  "kind": "text",
                  "count": 32
                }
              ]
            },
            {
              "images": 1,
              "expressions": 1,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "face",
                  "count": 1
                },
                {
                  "kind": "forward",
                  "count": 1
                },
                {
                  "kind": "image",
                  "count": 1
                },
                {
                  "kind": "text",
                  "count": 10
                }
              ]
            },
            {
              "images": 1,
              "expressions": 1,
              "people": 1,
              "members": [
                "20000001"
              ],
              "types": [
                {
                  "kind": "image",
                  "count": 1
                },
                {
                  "kind": "text",
                  "count": 2
                }
              ]
            }
          ]
        }
      }
    }
  }
}
```

## 014 · time.weekday · 7 星期分布

本项计算：配方 time.weekday 引用共享指标 activity.distribution；数据集 temporal。公式：按小时、星期或自然月汇总消息条数；月份保留年份并补齐首末观测月之间的空月。操作：distribution。参数：{'dimension': 'weekday'}。条数尚未按各星期在报告内的出现天数归一化。

共享数据：`temporal`；指标：`activity.distribution`；指标读数单位：条。

共享公式：按小时、星期或自然月汇总消息条数；月份保留年份并补齐首末观测月之间的空月

配方操作：`distribution`；实参绑定：`{"dimension": "weekday"}`。

解读：一周的节奏、工作日与周末的形状。 边界：条数尚未按各星期在报告内的出现天数归一化。

可调参数：无。

指标实现：[app/measure/metrics.py:101](../app/measure/metrics.py#L101)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "dist",
    "row": {
      "0": {
        "v": 324,
        "x": {
          "x": "周一"
        }
      }
    },
    "facts": {
      "note": "最热闹 周六（1181 条）"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "v": 78,
        "n": 298,
        "x": {
          "weekday": 5,
          "total": 298,
          "bins": [
            22,
            38,
            31,
            25,
            42,
            78,
            62
          ]
        }
      }
    }
  }
}
```

## 015 · time.month · 月度分布

本项计算：配方 time.month 引用共享指标 activity.distribution；数据集 temporal。公式：按小时、星期或自然月汇总消息条数；月份保留年份并补齐首末观测月之间的空月。操作：distribution。参数：{'dimension': 'month'}。只表示所选导出范围，不等于完整自然月。 附相邻自然月环比：空月为0，不虚构导出前月份；首月开始日晚于可设门槛（默认10日）不参与比较；0基线/样本不足有显式状态。

共享数据：`temporal`；指标：`activity.distribution`；指标读数单位：条。

共享公式：按小时、星期或自然月汇总消息条数；月份保留年份并补齐首末观测月之间的空月

配方操作：`distribution`；实参绑定：`{"dimension": "month"}`。

解读：月度折线、月历、峰值月份；同一日计数可做逐日走势。 边界：只表示所选导出范围，不等于完整自然月。

可调参数：`threshold.cmp.month_start_max_day`、`threshold.cmp.change_min_month`、`threshold.cmp.change_min_total`。

指标实现：[app/measure/metrics.py:101](../app/measure/metrics.py#L101)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "dist",
    "row": {
      "2026-05": {
        "v": 407,
        "x": {
          "x": "2026-05"
        }
      }
    },
    "facts": {
      "comparisonMonths": [
        "2026-05",
        "2026-06",
        "2026-07",
        "2026-08",
        "2026-09",
        "2026-10",
        "2026-11",
        "2026-12"
      ],
      "excludedFirstMonth": "",
      "note": "最热闹 2026-06（652 条）"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "v": 67,
        "n": 298,
        "x": {
          "month": "2026-07",
          "total": 298,
          "bins": [
            26,
            57,
            67,
            52,
            36,
            16,
            3,
            41
          ],
          "labels": [
            "2026-05",
            "2026-06",
            "2026-07",
            "2026-08",
            "2026-09",
            "2026-10",
            "2026-11",
            "2026-12"
          ],
          "changes": [
            {
              "previous": "2026-05",
              "current": "2026-06",
              "before": 26,
              "after": 57,
              "state": "ok",
              "reason": "",
              "n": 26,
              "minN": 0,
              "percent": 119.2
            },
            {
              "previous": "2026-06",
              "current": "2026-07",
              "before": 57,
              "after": 67,
              "state": "ok",
              "reason": "",
              "n": 57,
              "minN": 0,
              "percent": 17.5
            },
            {
              "previous": "2026-07",
              "current": "2026-08",
              "before": 67,
              "after": 52,
              "state": "ok",
              "reason": "",
              "n": 67,
              "minN": 0,
              "percent": -22.4
            },
            {
              "previous": "2026-08",
              "current": "2026-09",
              "before": 52,
              "after": 36,
              "state": "ok",
              "reason": "",
              "n": 52,
              "minN": 0,
              "percent": -30.8
            },
            {
              "previous": "2026-09",
              "current": "2026-10",
              "before": 36,
              "after": 16,
              "state": "ok",
              "reason": "",
              "n": 36,
              "minN": 0,
              "percent": -55.6
            },
            {
              "previous": "2026-10",
              "current": "2026-11",
              "before": 16,
              "after": 3,
              "state": "insufficient",
              "reason": "baseline_samples",
              "n": 16,
              "minN": 20
            },
            {
              "previous": "2026-11",
              "current": "2026-12",
              "before": 3,
              "after": 41,
              "state": "insufficient",
              "reason": "baseline_samples",
              "n": 3,
              "minN": 20
            }
          ]
        }
      }
    }
  }
}
```

## 016 · time.early · 清晨份额

本项计算：配方 time.early 引用共享指标 activity.hourShare；数据集 temporal。公式：指定小时内消息数 ÷ 同一范围全部消息数；跨午夜按环形区间，终点不含。操作：person-share。参数：{'start': 5, 'end': 8}。早上发言不能证明早起，也不能推断职业。

共享数据：`temporal`；指标：`activity.hourShare`；指标读数单位：比例。

共享公式：指定小时内消息数 ÷ 同一范围全部消息数；跨午夜按环形区间，终点不含

配方操作：`person-share`；实参绑定：`{"start": 5, "end": 8}`。

解读：清晨出没的人；个人占比可以配合全群清晨基线展示。 边界：早上发言不能证明早起，也不能推断职业。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metrics.py:74](../app/measure/metrics.py#L74)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 21,
        "v": 0.06040268456375839,
        "x": {
          "numerator": 18,
          "denominator": 298
        }
      }
    },
    "facts": {
      "total": 17,
      "numerator": 366,
      "denominator": 3786,
      "note": "5–8 点（终点不含）；366 / 3786 条消息；个人样本门槛 21 条"
    }
  }
}
```

## 017 · msg.latency · 等到引用的时间

本项计算：引用回复与可定位原消息的时间差，仅取0–24小时，按原消息作者归类取中位数；不是回复者反应速度。

共享数据：`message_facts`；指标：`message.gapMedians`；指标读数单位：秒。

共享公式：本人≤60秒相邻发言间隔取均值，被引用等待≤24小时取中位数

配方操作：`message:latency`；实参绑定：`{"kind": "reply"}`。

解读：引用回复与可定位原消息的时间差，仅取0–24小时，按原消息作者归类取中位数；不是回复者反应速度。 边界：只描述导出范围内的发言行为，不推断真实能力或性格。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metric_messages.py:95](../app/measure/metric_messages.py#L95)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000007": {
        "n": 27,
        "minN": 21,
        "v": 45.0,
        "d": "45 秒"
      }
    },
    "facts": {
      "note": "按被回复者的回复时延中位数排序（越快越靠前）；只算 24 小时以内的回复，样本至少 21 次；最快 45 秒",
      "total": 1
    }
  }
}
```

## 018 · msg.deadAir · 冷场制造者

本项计算：发言至第一条他人消息的超时比例，末尾观察不足的事件排除；另累计超时相邻间隔作为不重叠沉默时长，前一发言者仅作索引，不作因果归因。

共享数据：`message_facts`；指标：`message.coldShare`；指标读数单位：比例。

共享公式：下一他人消息的超时占比；另累计相邻不重叠沉默间隔；排除末尾观察不足

配方操作：`message:deadAir`；实参绑定：`{"seconds": "$threshold.msg.dead_air_seconds"}`。

解读：发言至第一条他人消息的超时比例，末尾观察不足的事件排除；另累计超时相邻间隔作为不重叠沉默时长，前一发言者仅作索引，不作因果归因。 边界：只描述导出范围内的发言行为，不推断真实能力或性格。

可调参数：`threshold.msg.dead_air_seconds`、`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metric_messages.py:109](../app/measure/metric_messages.py#L109)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 21,
        "v": 0.21476510067114093,
        "d": "21.5%",
        "x": {
          "quietHours": 536.26,
          "quietSegments": 54
        }
      }
    },
    "facts": {
      "note": "发言后 30 分钟内没有别人说话的比例；末尾观察不足不参与。全群 21.7%；附加沉默总时长只计互不重叠的相邻消息间隔，归到上一位发言者作索引，不代表他造成冷场",
      "total": 16,
      "quietHours": 5143.46
    }
  }
}
```

## 019 · msg.flood · 最长连续发言

本项计算：同人连续发送、相邻≤阈值(默认60秒)、长度≥5条为事件；按最长段排序，同时输出总条数/段数及最长段摘录。

共享数据：`message_facts`；指标：`message.floodRuns`；指标读数单位：段。

共享公式：同人连续发送且相邻间隔不超过阈值的消息段

配方操作：`message:flood`；实参绑定：`{"seconds": "$threshold.msg.flood_max_gap_seconds", "minimum": "$threshold.msg.flood_min_run"}`。

解读：同人连续发送、相邻≤阈值(默认60秒)、长度≥5条为事件；按最长段排序，同时输出总条数/段数及最长段摘录。 边界：只描述导出范围内的发言行为，不推断真实能力或性格。

可调参数：`threshold.msg.flood_min_run`、`threshold.msg.flood_max_gap_seconds`。

指标实现：[app/measure/metric_messages.py:144](../app/measure/metric_messages.py#L144)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 12,
        "x": {
          "longest": 12,
          "segments": 1,
          "messages": 12,
          "ts": 1781092800000,
          "end_ts": 1781092856000,
          "text": "刷屏测试第 1 条\n[无正文消息]\n！！！\n有人知道这本书第 1 章讲什么吗？\n今天心情很开心，真好\n刷屏测试第 2 条\n刷屏测试第 3 条\n刷屏测试第 4 条\n刷屏测试第 5 条\n刷屏测试第 6 条\n刷屏测试第 7 条\n刷屏测试第 8 条"
        }
      }
    },
    "facts": {
      "note": "单人连续 ≥5 条且相邻 ≤60 秒算一段",
      "total": 3
    }
  }
}
```

## 020 · msg.longPost · 长文轰炸

本项计算：按人累计正文长度达到长文最少字数的消息数，输出次数；文字长度来自 text 元素正文，不含媒体占位符。

共享数据：`message_facts`；指标：`message.lengthThreshold`；指标读数单位：条/比例。

共享公式：阈值次数/对应分母；short仅统计非空正文

配方操作：`message:longPost`；实参绑定：`{"limit": "$threshold.msg.long_post_chars", "mode": "long"}`。

解读：同一消息读数可作排行、群体对照和个人卡。 边界：只描述导出范围内的发言行为，不推断真实能力或性格。

可调参数：`threshold.msg.long_post_chars`。

指标实现：[app/measure/metric_messages.py:61](../app/measure/metric_messages.py#L61)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 2
      }
    },
    "facts": {
      "records": [
        {
          "pid": "20000001",
          "ts": 1781532000000,
          "value": 377,
          "text": "今天重读第三遍，终于明白作者为什么要把第一章写成那样。表面上是写一个人的一天，其实是在给整本书定调子：所有后来发生的事情，在这一天里都已经埋好了种子，只是当时的读者和当时的主人公都不知道。这种写法最狠的地方在于，它不靠悬念吊着你，它靠的是「你已经知道结局但还是要看一遍过程」的那种宿命感。我上一次有这种感觉是读《百年孤独》的最后一章，你知道那个家族要完，但你还是要一页一页看着它完。后来我又想起《白鲸》的开头，那种把一个行业写成宇宙的写法，其实是同一路数的野心：作者不是要讲一个故事，他是要你记住一种呼吸的节奏。我们读书会读到现在，最常吵的就是这一点：有人觉得这是炫技，有人觉得这就是文学本来的样子。我倾向于后者。因为真正的好句子不是把话说清楚，而是让你在读完之后，忽然听见自己心里的回声。这本书做到了。所以哪怕第三卷慢得像在泥里走，我还是愿意跟着走完。",
          "truncated": false
        },
        {
          "pid": "20000002",
          "ts": 1781618400000,
          "value": 377,
          "text": "今天重读第三遍，终于明白作者为什么要把第一章写成那样。表面上是写一个人的一天，其实是在给整本书定调子：所有后来发生的事情，在这一天里都已经埋好了种子，只是当时的读者和当时的主人公都不知道。这种写法最狠的地方在于，它不靠悬念吊着你，它靠的是「你已经知道结局但还是要看一遍过程」的那种宿命感。我上一次有这种感觉是读《百年孤独》的最后一章，你知道那个家族要完，但你还是要一页一页看着它完。后来我又想起《白鲸》的开头，那种把一个行业写成宇宙的写法，其实是同一路数的野心：作者不是要讲一个故事，他是要你记住一种呼吸的节奏。我们读书会读到现在，最常吵的就是这一点：有人觉得这是炫技，有人觉得这就是文学本来的样子。我倾向于后者。因为真正的好句子不是把话说清楚，而是让你在读完之后，忽然听见自己心里的回声。这本书做到了。所以哪怕第三卷慢得像在泥里走，我还是愿意跟着走完。",
          "truncated": false
        },
        {
          "pid": "20000003",
          "ts": 1781704800000,
          "value": 377,
          "text": "今天重读第三遍，终于明白作者为什么要把第一章写成那样。表面上是写一个人的一天，其实是在给整本书定调子：所有后来发生的事情，在这一天里都已经埋好了种子，只是当时的读者和当时的主人公都不知道。这种写法最狠的地方在于，它不靠悬念吊着你，它靠的是「你已经知道结局但还是要看一遍过程」的那种宿命感。我上一次有这种感觉是读《百年孤独》的最后一章，你知道那个家族要完，但你还是要一页一页看着它完。后来我又想起《白鲸》的开头，那种把一个行业写成宇宙的写法，其实是同一路数的野心：作者不是要讲一个故事，他是要你记住一种呼吸的节奏。我们读书会读到现在，最常吵的就是这一点：有人觉得这是炫技，有人觉得这就是文学本来的样子。我倾向于后者。因为真正的好句子不是把话说清楚，而是让你在读完之后，忽然听见自己心里的回声。这本书做到了。所以哪怕第三卷慢得像在泥里走，我还是愿意跟着走完。",
          "truncated": false
        },
        {
          "pid": "20000001",
          "ts": 1781791200000,
          "value": 377,
          "text": "今天重读第三遍，终于明白作者为什么要把第一章写成那样。表面上是写一个人的一天，其实是在给整本书定调子：所有后来发生的事情，在这一天里都已经埋好了种子，只是当时的读者和当时的主人公都不知道。这种写法最狠的地方在于，它不靠悬念吊着你，它靠的是「你已经知道结局但还是要看一遍过程」的那种宿命感。我上一次有这种感觉是读《百年孤独》的最后一章，你知道那个家族要完，但你还是要一页一页看着它完。后来我又想起《白鲸》的开头，那种把一个行业写成宇宙的写法，其实是同一路数的野心：作者不是要讲一个故事，他是要你记住一种呼吸的节奏。我们读书会读到现在，最常吵的就是这一点：有人觉得这是炫技，有人觉得这就是文学本来的样子。我倾向于后者。因为真正的好句子不是把话说清楚，而是让你在读完之后，忽然听见自己心里的回声。这本书做到了。所以哪怕第三卷慢得像在泥里走，我还是愿意跟着走完。",
          "truncated": false
        },
        {
          "pid": "20000014",
          "ts": 1780411180272,
          "value": 44,
          "text": "@顾长风 第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完",
          "truncated": false
        },
        {
          "pid": "20000003",
          "ts": 1781787600000,
          "value": 41,
          "text": "这段话说得真好我抄下来了：一个人如果知道自己为什么而活，他就可以忍受任何一种生活。",
          "truncated": false
        },
        {
          "pid": "20000004",
          "ts": 1781791200000,
          "value": 41,
          "text": "这段话说得真好我抄下来了：一个人如果知道自己为什么而活，他就可以忍受任何一种生活。",
          "truncated": false
        },
        {
          "pid": "20000005",
          "ts": 1781794800000,
          "value": 41,
          "text": "这段话说得真好我抄下来了：一个人如果知道自己为什么而活，他就可以忍受任何一种生活。",
          "truncated": false
        },
        {
          "pid": "20000011",
          "ts": 1779110876354,
          "value": 40,
          "text": "第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完🎉",
          "truncated": false
        },
        {
          "pid": "20000004",
          "ts": 1791464274354,
          "value": 40,
          "text": "第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完📚",
          "truncated": false
        },
        {
          "pid": "20000001",
          "ts": 1791982108202,
          "value": 40,
          "text": "第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完📚",
          "truncated": false
        },
        {
          "pid": "20000002",
          "ts": 1778388441263,
          "value": 39,
          "text": "第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完",
          "truncated": false
        }
      ],
      "note": "清洗后 ≥200 字的条数；全群共 4 条，最长 377 字",
      "total": 4,
      "record": {
        "who": "沈砚",
        "chars": 377,
        "time": "06-15 22:00",
        "text": "今天重读第三遍，终于明白作者为什么要把第一章写成那样。表面上是写一个人的一天，其实是在给整本书定调子：所有后来发生的事情，在这一天里都已经埋好了种子，只是当时的读者和当时的主人公都不知道。这种写法最狠的地方在于，它不靠悬念吊着你，它靠的是「你已经知道结局但还是要看一遍过程」的那种宿命感。我上一次有这种感觉是读《百年孤独"
      }
    }
  }
}
```

## 021 · msg.short · 极短回复率

本项计算：仅统计非空正文；短句率=长度≤阈值的正文条数/非空正文条数，样本门槛也用文本条数。

共享数据：`message_facts`；指标：`message.lengthThreshold`；指标读数单位：条/比例。

共享公式：阈值次数/对应分母；short仅统计非空正文

配方操作：`message:short`；实参绑定：`{"limit": "$threshold.msg.short_max_chars", "mode": "short"}`。

解读：仅统计非空正文；短句率=长度≤阈值的正文条数/非空正文条数，样本门槛也用文本条数。 边界：只描述导出范围内的发言行为，不推断真实能力或性格。

可调参数：`threshold.msg.short_max_chars`、`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metric_messages.py:61](../app/measure/metric_messages.py#L61)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 267,
        "minN": 21,
        "v": 0.19101123595505617,
        "d": "19.1%"
      }
    },
    "facts": {
      "note": "非空文本中长度 ≤2 字的条数占比；全群 20.9%；纯图片等无正文消息不计入分母",
      "total": 16
    }
  }
}
```

## 022 · msg.punct · 标点密度

本项计算：对实际文本消息逐条统计标点，并按对应发送者归属；空正文不会使文本下标与消息身份错位。标点率的分子为标点数、分母为正文字符数。

共享数据：`message_facts`；指标：`message.summary`；指标读数单位：条/字/比例。

共享公式：成员消息数、字数、平均长度、资源次数比、标点密度与句尾词频

配方操作：`message:punct`；实参绑定：`{}`。

解读：同一消息读数可作排行、群体对照和个人卡。 边界：只描述导出范围内的发言行为，不推断真实能力或性格。

可调参数：无。

指标实现：[app/measure/metric_messages.py:14](../app/measure/metric_messages.py#L14)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 67.4,
        "d": "67.4‰"
      }
    },
    "facts": {
      "note": "每千字标点数（，。！？… 等中文标点合计）；只算发言 ≥500 字的人；全群 70.4‰",
      "total": 15
    }
  }
}
```

## 023 · msg.typing · 连着聊的间隔

本项计算：本人相邻两次发言间隔在0–60秒内的算术平均；中间可以有别人发言，不是打字/回复速度。

共享数据：`message_facts`；指标：`message.gapMedians`；指标读数单位：秒。

共享公式：本人≤60秒相邻发言间隔取均值，被引用等待≤24小时取中位数

配方操作：`message:typing`；实参绑定：`{"kind": "typing"}`。

解读：本人相邻两次发言间隔在0–60秒内的算术平均；中间可以有别人发言，不是打字/回复速度。 边界：只描述导出范围内的发言行为，不推断真实能力或性格。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metric_messages.py:95](../app/measure/metric_messages.py#L95)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 30,
        "minN": 21,
        "v": 20.1,
        "d": "20 秒"
      }
    },
    "facts": {
      "note": "本人前后两次发言相隔不超过 60 秒时的平均间隔；至少 21 个间隔，中间可有他人发言，不代表打字速度或回复速度",
      "total": 7
    }
  }
}
```

## 024 · msg.particle · 句尾语气词

本项计算：正文去尾部标点后，检查是否以给定语气词结尾；个人v=命中条数÷个人消息数，并给出最常用尾词。

共享数据：`message_facts`；指标：`message.summary`；指标读数单位：条/字/比例。

共享公式：成员消息数、字数、平均长度、资源次数比、标点密度与句尾词频

配方操作：`message:particle`；实参绑定：`{}`。

解读：同一消息读数可作排行、群体对照和个人卡。 边界：只描述导出范围内的发言行为，不推断真实能力或性格。

可调参数：无。

指标实现：[app/measure/metric_messages.py:14](../app/measure/metric_messages.py#L14)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "cloud",
    "row": {
      "吧": {
        "v": 138,
        "d": "138 次",
        "x": {
          "label": "吧",
          "senders": [
            {
              "pid": "20000001",
              "count": 16
            },
            {
              "pid": "20000008",
              "count": 12
            },
            {
              "pid": "20000014",
              "count": 12
            }
          ]
        }
      }
    },
    "facts": {
      "note": "句尾落在「呢吧啊哦嘛呗哈呀啦咯嗷诶」这 12 个字里的次数"
    }
  }
}
```

## 025 · msg.count · 按消息条数

本项计算：按稳定成员标识累计过滤后消息条数；完整成员格包括零值，不把只有事件端点的成员当未导入。

共享数据：`message_facts`；指标：`message.summary`；指标读数单位：条/字/比例。

共享公式：成员消息数、字数、平均长度、资源次数比、标点密度与句尾词频

配方操作：`message:count`；实参绑定：`{}`。

解读：同一消息读数可作排行、群体对照和个人卡。 边界：只描述导出范围内的发言行为，不推断真实能力或性格。

可调参数：无。

指标实现：[app/measure/metric_messages.py:14](../app/measure/metric_messages.py#L14)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 298.0
      }
    },
    "facts": {
      "note": "全群 3786 条；人均 210.3 条",
      "total": 18
    }
  }
}
```

## 026 · msg.chars · 按文本字数

本项计算：按人累加 text 元素拼接后的正文字符长度；不计图片/@占位符，不展开转发包内原文。

共享数据：`message_facts`；指标：`message.summary`；指标读数单位：条/字/比例。

共享公式：成员消息数、字数、平均长度、资源次数比、标点密度与句尾词频

配方操作：`message:chars`；实参绑定：`{}`。

解读：同一消息读数可作排行、群体对照和个人卡。 边界：只描述导出范围内的发言行为，不推断真实能力或性格。

可调参数：无。

指标实现：[app/measure/metric_messages.py:14](../app/measure/metric_messages.py#L14)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 3236.0
      }
    },
    "facts": {
      "note": "全群 32393 字",
      "total": 18
    }
  }
}
```

## 027 · msg.avgChars · 按平均每条字数

本项计算：个人正文字符总数÷个人所有消息条数，因此图片等无正文消息也在分母中；最少消息门槛后比较。 另保留全群与个人消息长度分桶（0、1–5、6–20、21–50、51–100、101+），不保留KS距离独立评分。

共享数据：`message_facts`；指标：`message.summary`；指标读数单位：条/字/比例。

共享公式：成员消息数、字数、平均长度、资源次数比、标点密度与句尾词频

配方操作：`message:avgChars`；实参绑定：`{}`。

解读：同一消息读数可作排行、群体对照和个人卡。 边界：只描述导出范围内的发言行为，不推断真实能力或性格。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metric_messages.py:14](../app/measure/metric_messages.py#L14)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 21,
        "v": 10.859060402684564,
        "d": "10.9 字/条",
        "x": {
          "lengthBins": [
            {
              "min": 0,
              "max": 0,
              "count": 31
            },
            {
              "min": 1,
              "max": 5,
              "count": 94
            },
            {
              "min": 6,
              "max": 20,
              "count": 158
            },
            {
              "min": 21,
              "max": 50,
              "count": 13
            },
            {
              "min": 51,
              "max": 100,
              "count": 0
            },
            {
              "min": 101,
              "count": 2
            }
          ]
        }
      }
    },
    "facts": {
      "lengthBins": [
        {
          "min": 0,
          "max": 0,
          "count": 407
        },
        {
          "min": 1,
          "max": 5,
          "count": 1308
        },
        {
          "min": 6,
          "max": 20,
          "count": 1934
        },
        {
          "min": 21,
          "max": 50,
          "count": 133
        },
        {
          "min": 51,
          "max": 100,
          "count": 0
        },
        {
          "min": 101,
          "count": 4
        }
      ],
      "note": "发言少于 21 条的人不判定（否则 1 条 200 字会霸榜）",
      "total": 17
    }
  }
}
```

## 028 · msg.recall · 按撤回次数

本项计算：扫描报告时间/成员范围内的scoped消息：is_system且system_subtype=1，或is_recalled=True便计撤回，按可解析发送者累计。只反映导出可见的撤回，不是从正常消息缺号推断。

共享数据：`event_facts`；指标：`event.summary`；指标读数单位：次/比例。

共享公式：系统事件、撤回以及月度类型计数与份额

配方操作：`history:recall`；实参绑定：`{}`。

解读：扫描报告时间/成员范围内的scoped消息：is_system且system_subtype=1，或is_recalled=True便计撤回，按可解析发送者累计。只反映导出可见的撤回，不是从正常消息缺号推断。 边界：仅描述报告观测范围，不推断动机或因果。

可调参数：无。

指标实现：[app/measure/metric_history.py:8](../app/measure/metric_history.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 2
      }
    },
    "facts": {
      "note": "全群撤回 6 次（撤回提示是系统消息，不进正文统计）",
      "total": 5
    }
  }
}
```

## 029 · msg.lengthHour · 每小时句长

本项计算：东八区24个自然小时内，消息字数的算术平均；无正文媒体计0字，无样本小时不编造0均长。

共享数据：`message_facts`；指标：`message.lengthByHour`；指标读数单位：字。

共享公式：东八区24小时消息字数算术平均数

配方操作：`message:lengthHour`；实参绑定：`{}`。

解读：东八区24个自然小时内，消息字数的算术平均；无正文媒体计0字，无样本小时不编造0均长。 边界：只描述导出范围内的发言行为，不推断真实能力或性格。

可调参数：无。

指标实现：[app/measure/metric_messages.py:178](../app/measure/metric_messages.py#L178)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "dist",
    "row": {
      "00 点": {
        "v": 7.9,
        "d": "7.9 字",
        "x": {
          "x": "00 点"
        }
      }
    },
    "facts": {
      "note": "各小时消息字数平均值（极差 8.2 字）；仅描述观察差异，不推断时间造成字数变化"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 64.1,
        "d": "22 点 · 64.1 字",
        "x": {
          "bucket": "22 点",
          "total": 298
        }
      }
    }
  }
}
```

## 030 · social.pagerank · @ 网络中心性

本项计算：在有向@网络按边次数加权做固定轮数PageRank，初始1/节点数，阻尼由参数给定；当前没有完整重分配悬挂节点质量，不是标准库精确版。

共享数据：`relation_facts`；指标：`relation.pagerank`；指标读数单位：次/比例。

共享公式：按 @ 边权迭代 PageRank；沿用不重分配悬挂节点质量的实验公式

配方操作：`social:pagerank`；实参绑定：`{"damping": "$threshold.social.pagerank_damping", "rounds": "$threshold.social.pagerank_rounds"}`。

解读：关系事件指标的群体结构与个人位置。 边界：互动记录不能证明真实私交、情感或影响力。

可调参数：`threshold.social.pagerank_damping`、`threshold.social.pagerank_rounds`。

指标实现：[app/measure/metric_relations.py:125](../app/measure/metric_relations.py#L125)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 0.031282865673584855,
        "d": "0.0313"
      }
    },
    "facts": {
      "note": "@ 有向图（14 人 / 55 条边）上的 PageRank，阻尼 0.85、30 轮；分高说明「被重要的人 @」",
      "total": 14
    }
  }
}
```

## 031 · social.focus · 专注度

本项计算：个人@+引用合并出边中最大对象的次数÷全部出边次数；附该对象。大值表示互动动作集中，不表示恋爱/现实关系。

共享数据：`relation_facts`；指标：`relation.summary`；指标读数单位：次/比例。

共享公式：双向权重、个人最大出边份额、对等度、单向联系和最强搭档

配方操作：`social:focus`；实参绑定：`{}`。

解读：关系事件指标的群体结构与个人位置。 边界：互动记录不能证明真实私交、情感或影响力。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metric_relations.py:12](../app/measure/metric_relations.py#L12)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 21,
        "v": 0.625,
        "d": "62.5%",
        "x": {
          "target": "20000010"
        }
      }
    },
    "facts": {
      "note": "最大出边占全部互动的比例；≥50% 的「专一型」有 6 人",
      "total": 14
    }
  }
}
```

## 032 · social.cited · 被引用率

本项计算：个人被引用次数÷个人发言数；引用同一条多次可重复累计，不能保证是不同发言的覆盖比例。

共享数据：`relation_facts`；指标：`relation.citedShare`；指标读数单位：比例。

共享公式：成员被回复次数除以其发言条数，以及同范围群级比例

配方操作：`social:cited`；实参绑定：`{}`。

解读：关系事件指标的群体结构与个人位置。 边界：互动记录不能证明真实私交、情感或影响力。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metric_relations.py:210](../app/measure/metric_relations.py#L210)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 21,
        "v": 0.03691275167785235,
        "d": "3.7%"
      }
    },
    "facts": {
      "note": "被回复次数 ÷ 发言条数；全群平均 5.6%（每条消息有这么大比例被人回复）",
      "total": 14
    }
  }
}
```

## 033 · social.triad · 三元环

本项计算：在无向互动图上数闭合三角形：主读数保留每个闭环的3个顶点参与数，另提供独立闭环数；不是三人关系亲密度或实际会话分组。

共享数据：`relation_facts`；指标：`relation.topology`；指标读数单位：次/比例。

共享公式：无向去重对象度数、闭环及实例；实验社区与二跳可达启发式

配方操作：`social:triad`；实参绑定：`{}`。

解读：关系事件指标的群体结构与个人位置。 边界：互动记录不能证明真实私交、情感或影响力。

可调参数：无。

指标实现：[app/measure/metric_relations.py:67](../app/measure/metric_relations.py#L67)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "stat",
    "row": {
      ".": {
        "v": 306,
        "d": "306 个"
      }
    },
    "facts": {
      "examples": [
        [
          "20000001",
          "20000002",
          "20000005"
        ],
        [
          "20000001",
          "20000002",
          "20000007"
        ],
        [
          "20000001",
          "20000002",
          "20000010"
        ],
        [
          "20000001",
          "20000002",
          "20000012"
        ],
        [
          "20000001",
          "20000004",
          "20000005"
        ],
        [
          "20000001",
          "20000004",
          "20000007"
        ],
        [
          "20000001",
          "20000005",
          "20000007"
        ],
        [
          "20000001",
          "20000005",
          "20000010"
        ]
      ],
      "triangles": 102,
      "nodes": 14,
      "edges": 61,
      "note": "把 @ 与回复合并成无向图：14 人 / 61 条边 / 306 次三角形顶点参与（每个三点闭环计 3 次，独立闭环 102 个）"
    }
  }
}
```

## 034 · social.forward · 按合并转发条数

本项计算：按人累计合并转发消息/元素数量；转发包内包含多少条另有字段，不能当成原创消息量。

共享数据：`message_facts`；指标：`message.flags`；指标读数单位：条。

共享公式：按成员汇总转发次数和含链接消息数

配方操作：`social:forward`；实参绑定：`{}`。

解读：按成员累计消息行为。 边界：

可调参数：无。

指标实现：[app/measure/metric_messages.py:10](../app/measure/metric_messages.py#L10)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 1.0
      }
    },
    "facts": {
      "note": "全群合并转发 3 条",
      "total": 3
    }
  }
}
```

## 035 · social.replySent · 按回复条数

本项计算：按发送者累计带引用回复的消息数，非语义“回复”检测；没点引用的自然接话不会计入。

共享数据：`relation_facts`；指标：`relation.events`；指标读数单位：次/比例。

共享公式：已解析的回复、提及与互动事件及各成员次数

配方操作：`social:replySent`；实参绑定：`{}`。

解读：关系事件指标的群体结构与个人位置。 边界：互动记录不能证明真实私交、情感或影响力。

可调参数：无。

指标实现：[app/measure/metric_relations.py:8](../app/measure/metric_relations.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 15.0,
        "x": {
          "share": 0.050335570469798654
        }
      }
    },
    "facts": {
      "note": "全群回复 213 条",
      "total": 14
    }
  }
}
```

## 036 · social.replyRecv · 按被回复次数

本项计算：将可解析引用的目标归到其作者，累计被引用次数；同一原消息被多人引用分别计数。

共享数据：`relation_facts`；指标：`relation.events`；指标读数单位：次/比例。

共享公式：已解析的回复、提及与互动事件及各成员次数

配方操作：`social:replyRecv`；实参绑定：`{}`。

解读：关系事件指标的群体结构与个人位置。 边界：互动记录不能证明真实私交、情感或影响力。

可调参数：无。

指标实现：[app/measure/metric_relations.py:8](../app/measure/metric_relations.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 11.0
      }
    },
    "facts": {
      "note": "全群被回复 212 次",
      "total": 14
    }
  }
}
```

## 037 · social.atSent · 按发出 @ 次数

本项计算：按发送者累计@动作，排除@全体并按身份索引解析目标；一条消息@多人可贡献多次。

共享数据：`relation_facts`；指标：`relation.events`；指标读数单位：次/比例。

共享公式：已解析的回复、提及与互动事件及各成员次数

配方操作：`social:atSent`；实参绑定：`{}`。

解读：关系事件指标的群体结构与个人位置。 边界：互动记录不能证明真实私交、情感或影响力。

可调参数：无。

指标实现：[app/measure/metric_relations.py:8](../app/measure/metric_relations.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 2.0
      }
    },
    "facts": {
      "note": "全群 @ 了 141 次",
      "total": 13
    }
  }
}
```

## 038 · social.atRecv · 按被 @ 次数

本项计算：按接收者累计能解析到自己的@动作；与消息条数不同，需有可解析目标身份。

共享数据：`relation_facts`；指标：`relation.events`；指标读数单位：次/比例。

共享公式：已解析的回复、提及与互动事件及各成员次数

配方操作：`social:atRecv`；实参绑定：`{}`。

解读：关系事件指标的群体结构与个人位置。 边界：互动记录不能证明真实私交、情感或影响力。

可调参数：无。

指标实现：[app/measure/metric_relations.py:8](../app/measure/metric_relations.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 8.0
      }
    },
    "facts": {
      "note": "全群被 @ 了 141 次",
      "total": 14
    }
  }
}
```

## 039 · social.linkCount · 按带链接消息数

本项计算：按人累计正文带链接标记的消息数；同条多个URL只计一条，不等于资源/卡片URL域名计数。

共享数据：`message_facts`；指标：`message.flags`；指标读数单位：条。

共享公式：按成员汇总转发次数和含链接消息数

配方操作：`social:linkCount`；实参绑定：`{}`。

解读：按成员累计消息行为。 边界：

可调参数：无。

指标实现：[app/measure/metric_messages.py:10](../app/measure/metric_messages.py#L10)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 2.0
      }
    },
    "facts": {
      "note": "全群带链接的消息 7 条",
      "total": 5
    }
  }
}
```

## 040 · social.interactSent · 按发出互动次数

本项计算：从可见系统互动事件解析发起者和受者，按发起者累计拍戳等次数；事件统计不受普通系统消息剔除方式简单等同。

共享数据：`relation_facts`；指标：`relation.events`；指标读数单位：次/比例。

共享公式：已解析的回复、提及与互动事件及各成员次数

配方操作：`social:interactSent`；实参绑定：`{}`。

解读：关系事件指标的群体结构与个人位置。 边界：互动记录不能证明真实私交、情感或影响力。

可调参数：无。

指标实现：[app/measure/metric_relations.py:8](../app/measure/metric_relations.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 2.0
      }
    },
    "facts": {
      "note": "全群发出互动 12 次",
      "total": 8
    }
  }
}
```

## 041 · social.interactRecv · 按被互动次数

本项计算：同一互动事件按受者累计次数；无法解析动作端点的事件不建立可靠个人计数。

共享数据：`relation_facts`；指标：`relation.events`；指标读数单位：次/比例。

共享公式：已解析的回复、提及与互动事件及各成员次数

配方操作：`social:interactRecv`；实参绑定：`{}`。

解读：关系事件指标的群体结构与个人位置。 边界：互动记录不能证明真实私交、情感或影响力。

可调参数：无。

指标实现：[app/measure/metric_relations.py:8](../app/measure/metric_relations.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 1.0
      }
    },
    "facts": {
      "note": "全群被互动 12 次",
      "total": 8
    }
  }
}
```

## 042 · social.balance · 双向对等度

本项计算：@+引用有向成员对双向均>0，balance=min(正向,反向)÷max(正向,反向)。群级只写balance≥0.8的配对，但v为双向次数之和，比例在x.balance。个人取balance最大搭档，并列取总量最大，不限制≥0.8；个人v是0–1比例。

共享数据：`relation_facts`；指标：`relation.summary`；指标读数单位：次/比例。

共享公式：双向权重、个人最大出边份额、对等度、单向联系和最强搭档

配方操作：`social:balance`；实参绑定：`{}`。

解读：关系事件指标的群体结构与个人位置。 边界：互动记录不能证明真实私交、情感或影响力。

可调参数：无。

指标实现：[app/measure/metric_relations.py:12](../app/measure/metric_relations.py#L12)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "pairs",
    "row": {
      "71c51bc17b1d49d502d9c625": {
        "v": 4,
        "d": "对等 100%（2 ↔ 2）",
        "x": {
          "a": "20000012",
          "b": "20000013",
          "balance": 1.0,
          "forward": 2,
          "backward": 2
        }
      }
    },
    "facts": {
      "note": "双向互动量之比 ≥80% 算对等关系；共 8 对"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 0.6,
        "d": "和 白露 对等 60%（10 ↔ 6）",
        "x": {
          "partner": "20000010",
          "partnerName": "白露",
          "total": 16
        }
      }
    }
  }
}
```

## 043 · social.repeatFaction · 复读派系

本项计算：配方 social.repeatFaction 引用共享指标 repeat.coParticipation；数据集 repeat_facts。公式：同一复读事件每位成员计一次，每对不同成员共同参与计一次。操作：pairs。参数：{}。共同复读不能证明私交。

共享数据：`repeat_facts`；指标：`repeat.coParticipation`；指标读数单位：段。

共享公式：同一复读事件每位成员计一次，每对不同成员共同参与计一次

配方操作：`pairs`；实参绑定：`{}`。

解读：展示谁经常一起参与复读；每对成员的共同事件数。 边界：共同复读不能证明私交。

可调参数：`repeat.window_seconds`、`repeat.max_skipped`、`repeat.min_chars`、`repeat.max_chars`、`repeat.min_event_count`。

指标实现：[app/measure/metrics.py:141](../app/measure/metrics.py#L141)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "pairs",
    "row": {
      "sha256:52f3376b7b9deb18ba8f2e350d090505a18b3611e98f3cb744093fdc490259ad": {
        "v": 8,
        "x": {
          "a": "20000001",
          "b": "20000002"
        }
      }
    },
    "facts": {
      "note": "同一段复读每人计一次，每对成员共同参与计一次；共 71 组关系"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 9,
        "x": {
          "events": 9
        }
      }
    }
  }
}
```

## 044 · social.at · @ 有向图

本项计算：按发送者→被@者累计有向边权，输出成员节点与边；多次同方向合并，不做语义关系判断。

共享数据：`relation_facts`；指标：`relation.events`；指标读数单位：次/比例。

共享公式：已解析的回复、提及与互动事件及各成员次数

配方操作：`social:at`；实参绑定：`{}`。

解读：关系事件指标的群体结构与个人位置。 边界：互动记录不能证明真实私交、情感或影响力。

可调参数：无。

指标实现：[app/measure/metric_relations.py:8](../app/measure/metric_relations.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "graph",
    "row": {
      "20000004": {
        "v": 332
      }
    },
    "facts": {
      "note": "@ 元素建的有向边：14 人 / 55 条边 / 141 次互动"
    },
    "edge": {
      "key": "1437b194d9c8854b7cdca786",
      "source": "20000004",
      "target": "20000008",
      "v": 1
    }
  }
}
```

## 045 · social.reply · 回复网络

本项计算：按引用发送者→目标作者累计有向边权，输出引用网络；找不到目标的引用会影响覆盖。

共享数据：`relation_facts`；指标：`relation.events`；指标读数单位：次/比例。

共享公式：已解析的回复、提及与互动事件及各成员次数

配方操作：`social:reply`；实参绑定：`{}`。

解读：关系事件指标的群体结构与个人位置。 边界：互动记录不能证明真实私交、情感或影响力。

可调参数：无。

指标实现：[app/measure/metric_relations.py:8](../app/measure/metric_relations.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "graph",
    "row": {
      "20000008": {
        "v": 231
      }
    },
    "facts": {
      "note": "回复元素反查原消息建的边：14 人 / 51 条边 / 182 次互动"
    },
    "edge": {
      "key": "04561f3825abb4ef37729c02",
      "source": "20000008",
      "target": "20000013",
      "v": 1
    }
  }
}
```

## 046 · social.interactVerbs · 互动动词分布

本项计算：可见互动事件按动作动词分组计数，例如拍/戳/踢；个人取最多的动作及次数。

共享数据：`relation_facts`；指标：`relation.events`；指标读数单位：次/比例。

共享公式：已解析的回复、提及与互动事件及各成员次数

配方操作：`social:interactVerbs`；实参绑定：`{}`。

解读：关系事件指标的群体结构与个人位置。 边界：互动记录不能证明真实私交、情感或影响力。

可调参数：无。

指标实现：[app/measure/metric_relations.py:8](../app/measure/metric_relations.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "dist",
    "row": {
      "拍了拍": {
        "v": 3,
        "d": "3 次 · 25.0%",
        "x": {
          "x": "拍了拍"
        }
      }
    },
    "facts": {
      "note": "共 12 次互动，5 种动词（动词由 QQ 随机分配，名字取最多那个）"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 1,
        "d": "拍了拍 1 次",
        "x": {
          "verb": "拍了拍",
          "verbs": 2,
          "total": 2
        }
      }
    }
  }
}
```

## 047 · social.isolated · 孤立者

本项计算：@与引用回复合成无向邻接，度数为不同对象数，双向同对象只计1；群页展示最低度人数与实例。

共享数据：`relation_facts`；指标：`relation.topology`；指标读数单位：次/比例。

共享公式：无向去重对象度数、闭环及实例；实验社区与二跳可达启发式

配方操作：`social:isolated`；实参绑定：`{}`。

解读：@与引用回复合成无向邻接，度数为不同对象数，双向同对象只计1；群页展示最低度人数与实例。 边界：互动记录不能证明真实私交、情感或影响力。

可调参数：无。

指标实现：[app/measure/metric_relations.py:67](../app/measure/metric_relations.py#L67)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 6.0,
        "x": {
          "messages": 298
        }
      }
    },
    "facts": {
      "note": "互动度数（@ + 回复的对手数）≤ 全群 10% 分位（0）的人，共 4 人；按度数升序",
      "total": 4,
      "minimumDegree": 0,
      "minimumPeople": 4,
      "examples": [
        "20000015",
        "20000016",
        "20000017",
        "20000018"
      ]
    }
  }
}
```

## 048 · rel.ignored · 被点名后没开口

本项计算：按被@者统计窗口内未开口比例；导出末尾覆盖不足观察窗口的事件排除，不推断看见或故意无视。

共享数据：`relation_facts`；指标：`relation.ignored`；指标读数单位：次/比例。

共享公式：被@后未在窗口开口的比例，末尾未覆盖窗口的事件排除

配方操作：`relation:ignored`；实参绑定：`{"seconds": "$threshold.rel.ignored_seconds"}`。

解读：按被@者统计窗口内未开口比例；导出末尾覆盖不足观察窗口的事件排除，不推断看见或故意无视。 边界：只描述导出里的联系，不推断感情或故意忽视。

可调参数：`threshold.rel.ignored_seconds`、`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metric_relations.py:142](../app/measure/metric_relations.py#L142)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000007": {
        "n": 35,
        "minN": 21,
        "v": 0.05714285714285714,
        "d": "5.7%"
      }
    },
    "facts": {
      "note": "被 @ 后 30 分钟内未开口的比例；末尾观察不足的事件不参与；不推断是否看见或故意不回应。全群 40.4%",
      "total": 141
    }
  }
}
```

## 049 · rel.chain · 追着回复

本项计算：连续两次引用回复的发送者及目标均相同，后一次计1；附主要追着回复的对象和次数，非回复消息不重置引用序列。

共享数据：`relation_facts`；指标：`relation.events`；指标读数单位：次/比例。

共享公式：已解析的回复、提及与互动事件及各成员次数

配方操作：`relation:chain`；实参绑定：`{}`。

解读：连续两次引用回复的发送者及目标均相同，后一次计1；附主要追着回复的对象和次数，非回复消息不重置引用序列。 边界：只描述导出里的联系，不推断感情或故意忽视。

可调参数：无。

指标实现：[app/measure/metric_relations.py:8](../app/measure/metric_relations.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 0.0
      }
    },
    "facts": {
      "note": "同一个人连着回复同一个人的次数（中间没换目标才算）",
      "total": 4
    }
  }
}
```

## 050 · rel.selfReply · 自回复

本项计算：引用中的sender_uin解析为本人时计数；当前不对缺sender_uin但可用message_id的自引用补判。

共享数据：`relation_facts`；指标：`relation.events`；指标读数单位：次/比例。

共享公式：已解析的回复、提及与互动事件及各成员次数

配方操作：`relation:selfReply`；实参绑定：`{}`。

解读：从同一份解析后的事件读取个人与配对结果。 边界：只描述导出里的联系，不推断感情或故意忽视。

可调参数：无。

指标实现：[app/measure/metric_relations.py:8](../app/measure/metric_relations.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 1
      }
    },
    "facts": {
      "note": "回复的对象是自己；共 30 条",
      "total": 30
    }
  }
}
```

## 051 · rel.pet · 被点名与互动的份额

本项计算：个人v=(收到@次数+收到拍戳等动作次数)÷个人发言量；不是单纯次数榜，不足发言门槛不比较，不能推断群宠/群欺。

共享数据：`relation_facts`；指标：`relation.participation`；指标读数单位：比例/布尔。

共享公式：被提及与互动次数比、回复倾向及无入向互动标记

配方操作：`relation:pet`；实参绑定：`{"floor": "@active_floor", "minimum": 100}`。

解读：从同一份解析后的事件读取个人与配对结果。 边界：只描述导出里的联系，不推断感情或故意忽视。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metric_relations.py:189](../app/measure/metric_relations.py#L189)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 21,
        "v": 0.030201342281879196,
        "d": "0.03 次/条"
      }
    },
    "facts": {
      "note": "(被 @ 次数 + 被互动次数) ÷ 发言条数；只展示收到这些互动的成员，不给零值成员贴群欺标签",
      "total": 17
    }
  }
}
```

## 052 · rel.replyTendency · 回复占比

本项计算：个人引用回复发送数÷个人总消息数，达到最少发言量才参与；没有比较熟人/陌生人。

共享数据：`relation_facts`；指标：`relation.participation`；指标读数单位：比例/布尔。

共享公式：被提及与互动次数比、回复倾向及无入向互动标记

配方操作：`relation:replyTendency`；实参绑定：`{"floor": "@active_floor", "minimum": "$threshold.rel.tendency_min_messages"}`。

解读：从同一份解析后的事件读取个人与配对结果。 边界：只描述导出里的联系，不推断感情或故意忽视。

可调参数：`threshold.rel.tendency_min_messages`。

指标实现：[app/measure/metric_relations.py:189](../app/measure/metric_relations.py#L189)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 100,
        "v": 0.050335570469798654,
        "d": "5.0%",
        "x": {
          "count": 15
        }
      }
    },
    "facts": {
      "note": "发出的消息里有多少条是「回复」；只算发言 ≥100 条的人",
      "total": 15
    }
  }
}
```

## 053 · rel.closest · 最黏的一对

本项计算：将@+引用有向边对同一成员对双向相加，按次数排列；个人取与自己合计次数最高的搭档。

共享数据：`relation_facts`；指标：`relation.summary`；指标读数单位：次/比例。

共享公式：双向权重、个人最大出边份额、对等度、单向联系和最强搭档

配方操作：`relation:closest`；实参绑定：`{}`。

解读：从同一份解析后的事件读取个人与配对结果。 边界：只描述导出里的联系，不推断感情或故意忽视。

可调参数：无。

指标实现：[app/measure/metric_relations.py:12](../app/measure/metric_relations.py#L12)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "pairs",
    "row": {
      "sha256:04561f3825abb4ef37729c028d0705d90dff51677c183f76ec043f16adda7389": {
        "v": 1,
        "x": {
          "a": "20000008",
          "b": "20000013"
        }
      }
    },
    "facts": {
      "note": "@ 与回复合并计权；双向合计后按次数排"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 16,
        "x": {
          "partner": "20000010",
          "total": 16
        }
      }
    }
  }
}
```

## 054 · rel.oneArrow · 互动方向差

本项计算：主向n达到minimum且n≥factor×反向back；评分=(n−back)×n/(n+back)，附原次数和方向份额，不解释为人际感情。

共享数据：`relation_facts`；指标：`relation.oneArrow`；指标读数单位：次/比例。

共享公式：达标方向(n-back)*n/(n+back)与原始双向次数

配方操作：`relation:oneArrow`；实参绑定：`{"minimum": "$threshold.rel.one_arrow_min", "factor": "$threshold.rel.one_arrow_factor"}`。

解读：主向n达到minimum且n≥factor×反向back；评分=(n−back)×n/(n+back)，附原次数和方向份额，不解释为人际感情。 边界：只描述导出里的联系，不推断感情或故意忽视。

可调参数：`threshold.rel.one_arrow_min`、`threshold.rel.one_arrow_factor`。

指标实现：[app/measure/metric_relations.py:176](../app/measure/metric_relations.py#L176)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "pairs",
    "row": {
      "sha256:c40a082e37f98bbcf03df0987eef818e91cc03dde2f9dce683b6ebec38335e2e": {
        "v": 9.167,
        "x": {
          "from": "20000008",
          "to": "20000005",
          "back": 1,
          "forward": 11,
          "share": 0.9166666666666666
        }
      }
    },
    "facts": {
      "note": "单向 ≥10 次、至少是反向的 3 倍；分数 = (正向−反向) × 正向 ÷ 双向合计。同时展示原次数与方向份额，不代表感情"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 0.0
      }
    }
  }
}
```

## 055 · rel.interact · 最常互动的搭档

本项计算：系统互动事件的发起→受者按无向配对双向合计；个人取与自己互动次数最多的搭档。

共享数据：`relation_facts`；指标：`relation.interactions`；指标读数单位：次/比例。

共享公式：互动动作无向合计及个人最强搭档

配方操作：`relation:interact`；实参绑定：`{}`。

解读：从同一份解析后的事件读取个人与配对结果。 边界：只描述导出里的联系，不推断感情或故意忽视。

可调参数：无。

指标实现：[app/measure/metric_relations.py:172](../app/measure/metric_relations.py#L172)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "pairs",
    "row": {
      "sha256:bd1bc4d28c035ad2fb2a5e0382c1bacb2d921eacb2f01032429b7e0196cab752": {
        "v": 2,
        "x": {
          "a": "20000001",
          "b": "20000004"
        }
      }
    },
    "facts": {
      "note": "互动动作（戳一戳、拍一拍…）的发起与受者合并计权"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 2,
        "x": {
          "partner": "20000004",
          "total": 2
        }
      }
    }
  }
}
```

## 056 · word.density · 分词率实验

本项计算：个人分词命中的词条数除以本人文本消息数；一条消息可以命中多个词，数值可以大于1。它表示词条密度，不代表语言能力。

共享数据：`language_facts`；指标：`language.density`；指标读数单位：次/比例。

共享公式：非标点 token 个数除以汉字数

配方操作：`language:density`；实参绑定：`{"minimum": "$threshold.word.density_min_chars"}`。

解读：共享词表或对齐后的语言读数用于词云、偏好和个人表达。 边界：实验性语言风格不能推断人格、智力或真实情绪。

可调参数：`threshold.word.density_min_chars`、`analyze.use_stopwords`、`segment.user_dict_paths`、`analyze.extra_words`、`segment.use_hmm`、`segment.max_token_length`。

指标实现：[app/measure/metric_language.py:17](../app/measure/metric_language.py#L17)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 0.39231327048585934,
        "d": "0.392 词/字"
      }
    },
    "facts": {
      "note": "非标点分词数 ÷ 汉字数；全群 0.417；只算 ≥500 字的人（分词率不能证明实词或虚词偏好）",
      "total": 15
    }
  }
}
```

## 057 · word.repeatInMsg · 单条内词重复

本项计算：每条分词后计各词次数，若某非标点词次数≥阈值，该消息给发送者+1；输出符合条件的消息条数，不是重复词的总次数。

共享数据：`language_facts`；指标：`language.repeatedWords`；指标读数单位：次/比例。

共享公式：同条消息相同 token 最大频次达到门槛的消息数

配方操作：`language:repeatInMsg`；实参绑定：`{"minimum": "$threshold.word.repeat_in_msg_min"}`。

解读：共享词表或对齐后的语言读数用于词云、偏好和个人表达。 边界：实验性语言风格不能推断人格、智力或真实情绪。

可调参数：`threshold.word.repeat_in_msg_min`、`analyze.use_stopwords`、`segment.user_dict_paths`、`analyze.extra_words`、`segment.use_hmm`、`segment.max_token_length`。

指标实现：[app/measure/metric_language.py:27](../app/measure/metric_language.py#L27)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 2,
        "x": {
          "text": "今天重读第三遍，终于明白作者为什么要把第一章写成那样。表面上是写一个人的一天，其实是在给整本书定调子：所有后来发生的事情，在这一天里都已经埋好了种子，只是当时的读者和当时的主人公都不知道。这种写法最狠的地方在于，它不靠悬念吊着你，它靠的是「你已经知道结局但还是要看一遍过程」的那种宿命感。我上一次有这种感觉是读《百年孤独》的最后一章，你知道那个家族要完，但你还是要一页一页看着它完。后来我又想起《白鲸》的开头，那种把一个行业写成宇宙的写法，其实是同一路数的野心：作者不是要讲一个故事，他是要你记住一种呼吸的节奏。我们读书会读到现在，最常吵的就是这一点：有人觉得这是炫技，有人觉得这就是文学本来的样子。我倾向于后者。因为真正的好句子不是把话说清楚，而是让你在读完之后，忽然听见自己心里的回声。这本书做到了。所以哪怕第三卷慢得像在泥里走，我还是愿意跟着走完。"
        }
      }
    },
    "facts": {
      "note": "一条消息里同一个词出现 ≥3 次的条数；全群共 4 条",
      "total": 4
    }
  }
}
```

## 058 · word.punctOnly · 纯标点消息

本项计算：去首尾空白后只剩预设标点和空白的消息给作者+1；按最少发言量门槛输出次数。

共享数据：`language_facts`；指标：`language.summary`；指标读数单位：次/比例。

共享公式：对齐发送者的词频、逐日逐月计数、标点与 emoji 位置

配方操作：`language:punctOnly`；实参绑定：`{}`。

解读：共享词表或对齐后的语言读数用于词云、偏好和个人表达。 边界：实验性语言风格不能推断人格、智力或真实情绪。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`、`analyze.use_stopwords`、`segment.user_dict_paths`、`analyze.extra_words`、`segment.use_hmm`、`segment.max_token_length`。

指标实现：[app/measure/metric_language.py:13](../app/measure/metric_language.py#L13)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 21,
        "v": 12
      }
    },
    "facts": {
      "note": "整条消息去掉标点后什么都不剩；全群共 196 条、占 5.2%",
      "total": 196
    }
  }
}
```

## 059 · word.cloud · 关键词云

本项计算：分词→词频挖掘→统一质量筛选（垃圾词、单字独立性、长度等）→最多保留topWords.keep；可选dedup输出先走复读折叠，词频v是次数。

共享数据：`word_freq`；指标：`language.cloud`；指标读数单位：次/比例。

共享公式：质量筛选后的挖掘词频，保留原始与去复读两种词表

配方操作：`language:cloud`；实参绑定：`{"settings": "@word_settings", "keep": "$topWords.keep"}`。

解读：共享词表或对齐后的语言读数用于词云、偏好和个人表达。 边界：实验性语言风格不能推断人格、智力或真实情绪。

可调参数：`topWords.keep`、`analyze.use_stopwords`、`segment.user_dict_paths`、`analyze.extra_words`、`segment.use_hmm`、`segment.max_token_length`、`words.pmi_threshold`、`words.entropy_threshold`、`words.new_word_min_freq`、`words.merge_min_freq`、`words.merge_min_prob`、`words.merge_max_len`、`words.max_ngram`、`words.enable_merge`、`analyze.top_words`、`words.min_word_len`、`words.max_word_len`、`words.min_freq`、`words.single_min_solo_ratio`、`words.single_min_solo_count`、`collapse.window_seconds`、`collapse.max_skipped`、`collapse.min_count`、`collapse.min_chars`、`collapse.max_chars`、`analyze.collapse_repeats`。

指标实现：[app/measure/metric_language.py:140](../app/measure/metric_language.py#L140)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "cloud",
    "row": {
      "好": {
        "v": 131,
        "x": {
          "sample": "刚进群，大家好",
          "samples": [
            "刚进群，大家好",
            "好",
            "第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完"
          ],
          "senders": [
            {
              "pid": "20000001",
              "count": 28
            },
            {
              "pid": "20000004",
              "count": 28
            },
            {
              "pid": "20000002",
              "count": 26
            }
          ],
          "topSenderPid": "20000002"
        }
      }
    },
    "facts": {
      "truncated": false,
      "totalOccurrences": 12134
    }
  },
  "dedup": {
    "subject": "group",
    "shape": "cloud"
  }
}
```

## 060 · word.abbrev · 缩写候选

本项计算：过滤URL/路径和常见英文后，取2–10个全大写字母的缩写候选；不自动认定为黑话。

共享数据：`language_facts`；指标：`language.summary`；指标读数单位：次/比例。

共享公式：对齐发送者的词频、逐日逐月计数、标点与 emoji 位置

配方操作：`language:abbrev`；实参绑定：`{}`。

解读：过滤URL/路径和常见英文后，取2–10个全大写字母的缩写候选；不自动认定为黑话。 边界：实验性语言风格不能推断人格、智力或真实情绪。

可调参数：`analyze.use_stopwords`、`segment.user_dict_paths`、`analyze.extra_words`、`segment.use_hmm`、`segment.max_token_length`。

指标实现：[app/measure/metric_language.py:13](../app/measure/metric_language.py#L13)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "cloud"
  }
}
```

## 061 · word.habit · 常用与特色词

本项计算：质量合格的2–16字词、本人至少3次且跨2天；评分=sqrt(次数)×log1p(上限30的平滑个人/全群频率比)。

共享数据：`language_facts`；指标：`language.preferences`；指标读数单位：次/比例。

共享公式：质量合格、跨日重复词的平滑频率偏好

配方操作：`language:habit`；实参绑定：`{"frequencies": "@frequencies"}`。

解读：质量合格的2–16字词、本人至少3次且跨2天；评分=sqrt(次数)×log1p(上限30的平滑个人/全群频率比)。 边界：实验性语言风格不能推断人格、智力或真实情绪。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`、`analyze.use_stopwords`、`segment.user_dict_paths`、`analyze.extra_words`、`segment.use_hmm`、`segment.max_token_length`、`words.pmi_threshold`、`words.entropy_threshold`、`words.new_word_min_freq`、`words.merge_min_freq`、`words.merge_min_prob`、`words.merge_max_len`、`words.max_ngram`、`words.enable_merge`、`analyze.top_words`、`words.min_word_len`、`words.max_word_len`、`words.min_freq`、`words.single_min_solo_ratio`、`words.single_min_solo_count`、`collapse.window_seconds`、`collapse.max_skipped`、`collapse.min_count`、`collapse.min_chars`、`collapse.max_chars`、`analyze.collapse_repeats`。

指标实现：[app/measure/metric_language.py:53](../app/measure/metric_language.py#L53)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 21,
        "v": 8.591242027423865,
        "x": {
          "preferences": [
            {
              "word": "真实",
              "score": 2.5030753020958443,
              "count": 7
            },
            {
              "word": "111",
              "score": 1.5197021536483868,
              "count": 5
            },
            {
              "word": "有人",
              "score": 6.529733914705103,
              "count": 14
            },
            {
              "word": "确实",
              "score": 1.9841442627542756,
              "count": 7
            },
            {
              "word": "本书",
              "score": 4.415806343864879,
              "count": 16
            },
            {
              "word": "第三卷",
              "score": 8.591242027423865,
              "count": 8
            },
            {
              "word": "节奏",
              "score": 8.591242027423865,
              "count": 8
            },
            {
              "word": "三天",
              "score": 1.8974000457485303,
              "count": 6
            },
            {
              "word": "读完",
              "score": 2.3423969259552124,
              "count": 8
            },
            {
              "word": "新来",
              "score": 1.9383237990357716,
              "count": 6
            },
            {
              "word": "朋友",
              "score": 1.9383237990357716,
              "count": 6
            },
            {
              "word": "自我介绍",
              "score": 2.0033193135182916,
              "count": 6
            },
            {
              "word": "今晚",
              "score": 8.411516434235045,
              "count": 6
            },
            {
              "word": "地方",
              "score": 2.3845564845810854,
              "count": 8
            },
            {
              "word": "读书会",
              "score": 2.3845564845810854,
              "count": 8
            },
            {
              "word": "救命",
              "score": 0.8660733888231141,
              "count": 3
            },
            {
              "word": "作者",
              "score": 3.2680461719782157,
              "count": 10
            },
            {
              "word": "后记",
              "score": 2.0492699033633976,
              "count": 6
            },
            {
              "word": "书写",
              "score": 2.0975085973141914,
              "count": 6
            },
            {
              "word": "七年",
              "score": 2.0975085973141914,
              "count": 6
            },
            {
              "word": "难怪",
              "score": 2.0975085973141914,
              "count": 6
            },
            {
              "word": "同意",
              "score": 1.457579337961028,
              "count": 5
            },
            {
              "word": "有没有",
              "score": 1.4879688893236334,
              "count": 5
            },
            {
              "word": "读着",
              "score": 1.5197021536483868,
              "count": 5
            },
            {
              "word": "发呆",
              "score": 1.5197021536483868,
              "count": 5
            },
            {
              "word": "第八十七",
              "score": 2.0492699033633976,
              "count": 6
            },
            {
              "word": "抄下来",
              "score": 1.981149339199966,
              "count": 6
            },
            {
              "word": "桌上",
              "score": 2.0492699033633976,
              "count": 6
            },
            {
              "word": "金句",
              "score": 2.0492699033633976,
              "count": 6
            },
            {
              "word": "心情",
              "score": 2.5547486620165287,
              "count": 5
            },
            {
              "word": "开心",
              "score": 2.5547486620165287,
              "count": 5
            },
            {
              "word": "上个月",
              "score": 1.8974000457485303,
              "count": 6
            },
            {
              "word": "书评",
              "score": 1.9594902600549964,
              "count": 6
            },
            {
              "word": "写成",
              "score": 3.9278490783415294,
              "count": 4
            },
            {
              "word": "一个",
              "score": 3.817679109863875,
              "count": 13
            },
            {
              "word": "写法",
              "score": 3.9278490783415294,
              "count": 4
            },
            {
              "word": "一页",
              "score": 3.9278490783415294,
              "count": 4
            },
            {
              "word": "绝版",
              "score": 8.302410175267298,
              "count": 7
            },
            {
              "word": "语气",
              "score": 0.7241031513246763,
              "count": 3
            },
            {
              "word": "yyds",
              "score": 1.428447284772686,
              "count": 5
            },
            {
              "word": "大概",
              "score": 2.64737968552179,
              "count": 4
            },
            {
              "word": "xswl",
              "score": 1.1137443729705436,
              "count": 4
            },
            {
              "word": "有点累",
              "score": 2.5547486620165287,
              "count": 5
            },
            {
              "word": "收到",
              "score": 1.0286418050332529,
              "count": 4
            },
            {
              "word": "承认",
              "score": 1.6239580418984048,
              "count": 5
            },
            {
              "word": "看不懂",
              "score": 1.6239580418984048,
              "count": 5
            },
            {
              "word": "两章",
              "score": 1.6239580418984048,
              "count": 5
            },
            {
              "word": "周五",
              "score": 3.957303149688715,
              "count": 3
            },
            {
              "word": "场子",
              "score": 3.957303149688715,
              "count": 3
            },
            {
              "word": "别卷",
              "score": 2.2689112176295736,
              "count": 7
            },
            {
              "word": "十一点",
              "score": 2.2689112176295736,
              "count": 7
            },
            {
              "word": "打卡",
              "score": 1.5036618548728922,
              "count": 5
            }
          ]
        }
      }
    },
    "facts": {
      "note": "至少 3 次、跨 2 天出现的 2–16 字词；平滑后的个人/全群频率偏好，限制罕见词放大；只算发言 ≥21 条的人"
    }
  }
}
```

## 062 · word.punctPersona · 标点人格

本项计算：构造个人17种标点每千字频率向量，固定初始化k-means分组，再按组特征给标签；v为类别编号，0是有效分类而非零行为。

共享数据：`language_facts`；指标：`language.punctuationPersona`；指标读数单位：次/比例。

共享公式：每千字标点向量经固定初始化 k-means 分成两类

配方操作：`language:punctPersona`；实参绑定：`{"minimum": "@sample_floor", "counts": "@counts"}`。

解读：共享词表或对齐后的语言读数用于词云、偏好和个人表达。 边界：实验性语言风格不能推断人格、智力或真实情绪。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`、`analyze.use_stopwords`、`segment.user_dict_paths`、`analyze.extra_words`、`segment.use_hmm`、`segment.max_token_length`。

指标实现：[app/measure/metric_language.py:116](../app/measure/metric_language.py#L116)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 21,
        "v": 0.0,
        "d": "平稳型",
        "x": {
          "label": "平稳型",
          "vector": [
            34.30160692212608,
            10.815822002472189,
            0.927070457354759,
            3.3992583436341164,
            0.0,
            0.0,
            4.944375772558715,
            1.2360939431396787,
            0.0,
            3.708281829419036,
            0.0,
            0.0,
            0.0,
            0.0,
            0.0,
            0.0,
            0.0
          ]
        }
      }
    },
    "facts": {
      "note": "17 种标点的每千字密度向量做 k-means（k=2）：平稳型 17 人；只算发言 ≥21 条的人",
      "typeGroups": [
        {
          "label": "平稳型",
          "people": 17,
          "examples": [
            "20000001",
            "20000002",
            "20000003"
          ]
        }
      ]
    }
  }
}
```

## 063 · word.pairs · 拼词建议

本项计算：先按标点切子句，枚举子句内相邻token对a/b；PMI=log2(对频次×相邻对总数÷[a在左位次数×b在右位次数])，同时求左右邻接熵−Σp·log2p，依频次/PMI/熵/长度/词典及功能词条件产拼词候选。群级v为候选频次，x仅写a/b/ab/PMI/评分，邻接熵未写入最终格；个人v为自己正文命中过的候选种数，非总命中次数。

共享数据：`language_facts`；指标：`language.pairContributions`；指标读数单位：次/比例。

共享公式：每条拼词建议在个人消息中命中的条数

配方操作：`language:pairs`；实参绑定：`{"pairs": "@word_pairs"}`。

解读：共享词表或对齐后的语言读数用于词云、偏好和个人表达。 边界：实验性语言风格不能推断人格、智力或真实情绪。

可调参数：`analyze.use_stopwords`、`segment.user_dict_paths`、`analyze.extra_words`、`segment.use_hmm`、`segment.max_token_length`、`wordpair.min_freq`、`wordpair.min_pmi`、`wordpair.min_entropy`、`wordpair.max_token_len`、`wordpair.n_examples`、`wordpair.example_pool`、`wordpair.score_cutoff`。

指标实现：[app/measure/metric_language.py:156](../app/measure/metric_language.py#L156)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "pairs",
    "row": {
      "sha256:d78ce0b72d38a2228ea93d394b40a20d96eec33893f322b724ef5d291808bb90": {
        "v": 100,
        "x": {
          "a": "读",
          "b": "绝版书",
          "ab": "读绝版书",
          "pmi": 5.89,
          "score": 4.597
        }
      }
    },
    "facts": {
      "note": "按 PMI + 左右熵筛出的拼词建议；合并后词表里就会多出这个词"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 1,
        "d": "推动 1 条拼词，最常用「读绝版书」",
        "x": {
          "pairs": 1,
          "best": "读绝版书"
        }
      }
    }
  }
}
```

## 064 · word.kaomoji · 颜文字

本项计算：每条正文正则查括号片段，限制内部长度、排除汉字及字母数字等；命中颜文字计频，不是完整Unicode颜文字标准识别。

共享数据：`language_facts`；指标：`language.kaomoji`；指标读数单位：次/比例。

共享公式：符合长度上限和字符限制的括号片段次数

配方操作：`language:kaomoji`；实参绑定：`{"maximum": "$threshold.word.kaomoji_max_chars"}`。

解读：共享词表或对齐后的语言读数用于词云、偏好和个人表达。 边界：实验性语言风格不能推断人格、智力或真实情绪。

可调参数：`threshold.word.kaomoji_max_chars`、`analyze.use_stopwords`、`segment.user_dict_paths`、`analyze.extra_words`、`segment.use_hmm`、`segment.max_token_length`。

指标实现：[app/measure/metric_language.py:41](../app/measure/metric_language.py#L41)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "cloud",
    "row": {
      "(╯‵□′)": {
        "v": 74,
        "x": {
          "word": "(╯‵□′)",
          "label": "(╯‵□′)",
          "samples": [
            "(╯‵□′)╯",
            "@陆小满 (╯‵□′)╯",
            "@苏未 (╯‵□′)╯"
          ],
          "senders": [
            {
              "pid": "20000002",
              "count": 9
            },
            {
              "pid": "20000005",
              "count": 7
            },
            {
              "pid": "20000007",
              "count": 7
            }
          ]
        }
      }
    },
    "facts": {
      "note": "括号里 1–12 个字符、不含汉字与字母数字的片段：2 种、共 77 次"
    }
  }
}
```

## 065 · topic.surge · 话题突增

本项计算：词的每天出现量包含范围内0日；z=(峰值−日均)/总体标准差。群级套用总量和z门槛；个人按自身活跃起止和峰值门槛取最大z，z在12位小数内相同则优先峰值高、词典序小的词。

共享数据：`language_facts`；指标：`language.surge`；指标读数单位：次/比例。

共享公式：词逐日频次峰值相对报告日均的标准分；个人以其首末发言范围为基线

配方操作：`topic:surge`；实参绑定：`{"start_day": "@start_day", "end_day": "@end_day", "minimum": "$threshold.topic.surge_min_total", "z_limit": "$threshold.topic.surge_z", "personal_minimum": "$threshold.topic.surge_person_min"}`。

解读：话题读数保留群级证据及个人对应观察。 边界：词表与先后回应只是规则读数，不代表真实情绪、语义回答或因果。

可调参数：`threshold.topic.surge_z`、`threshold.topic.surge_min_total`、`threshold.topic.surge_person_min`、`analyze.use_stopwords`、`segment.user_dict_paths`、`analyze.extra_words`、`segment.use_hmm`、`segment.max_token_length`。

指标实现：[app/measure/metric_language.py:191](../app/measure/metric_language.py#L191)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "record",
    "row": {
      ".": {
        "v": 120,
        "x": {
          "text": "绝版书",
          "day": "2026-07-10",
          "z": 14.7648230602334
        }
      }
    },
    "facts": {
      "note": "总量 ≥30 次的词里，单日偏离日均 ≥4.0 个标准差算突增；共 81 个词突增过",
      "candidates": [
        {
          "word": "那本",
          "day": "2026-12-05",
          "count": 17,
          "z": 13.13708726808385,
          "mean": 0.3150684931506849,
          "deviation": 1.2700632313971791,
          "total": 69
        },
        {
          "word": "绝版",
          "day": "2026-12-05",
          "count": 17,
          "z": 13.13708726808385,
          "mean": 0.3150684931506849,
          "deviation": 1.2700632313971791,
          "total": 69
        },
        {
          "word": "电子版",
          "day": "2026-12-05",
          "count": 17,
          "z": 13.206900322780056,
          "mean": 0.3013698630136986,
          "deviation": 1.2643867772806237,
          "total": 66
        },
        {
          "word": "一个",
          "day": "2026-12-05",
          "count": 17,
          "z": 12.258666172796902,
          "mean": 0.3698630136986301,
          "deviation": 1.3566024844697346,
          "total": 81
        },
        {
          "word": "xswl",
          "day": "2026-12-05",
          "count": 20,
          "z": 13.619248936921574,
          "mean": 0.3333333333333333,
          "deviation": 1.444034598218602,
          "total": 73
        },
        {
          "word": "去年",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.55123473121943,
          "mean": 0.2694063926940639,
          "deviation": 1.1608236385327813,
          "total": 59
        },
        {
          "word": "在读",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.55123473121943,
          "mean": 0.2694063926940639,
          "deviation": 1.1608236385327813,
          "total": 59
        },
        {
          "word": "这本",
          "day": "2026-12-05",
          "count": 32,
          "z": 14.091371462452868,
          "mean": 0.5251141552511416,
          "deviation": 2.233628282996811,
          "total": 115
        },
        {
          "word": "别卷",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.527171997440474,
          "mean": 0.2922374429223744,
          "deviation": 1.1612007713104964,
          "total": 64
        },
        {
          "word": "十一点",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.527171997440474,
          "mean": 0.2922374429223744,
          "deviation": 1.1612007713104964,
          "total": 64
        },
        {
          "word": "译者",
          "day": "2026-12-05",
          "count": 20,
          "z": 13.525499650207994,
          "mean": 0.3926940639269406,
          "deviation": 1.449654832956322,
          "total": 86
        },
        {
          "word": "换人",
          "day": "2026-12-05",
          "count": 20,
          "z": 13.525499650207994,
          "mean": 0.3926940639269406,
          "deviation": 1.449654832956322,
          "total": 86
        },
        {
          "word": "语气",
          "day": "2026-12-05",
          "count": 20,
          "z": 13.53838278252268,
          "mean": 0.3835616438356164,
          "deviation": 1.4489498983208058,
          "total": 84
        },
        {
          "word": "救命",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.353439598561339,
          "mean": 0.3059360730593607,
          "deviation": 1.1752825038899695,
          "total": 67
        },
        {
          "word": "awsl",
          "day": "2026-12-05",
          "count": 20,
          "z": 13.652937047252815,
          "mean": 0.3150684931506849,
          "deviation": 1.4418092926613348,
          "total": 69
        },
        {
          "word": "周五",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.330075543651658,
          "mean": 0.2831050228310502,
          "deviation": 1.1790552068291913,
          "total": 62
        },
        {
          "word": "场子",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.330075543651658,
          "mean": 0.2831050228310502,
          "deviation": 1.1790552068291913,
          "total": 62
        },
        {
          "word": "我订",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.474720279206398,
          "mean": 0.2648401826484018,
          "deviation": 1.1677540973992173,
          "total": 58
        },
        {
          "word": "老规矩",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.474720279206398,
          "mean": 0.2648401826484018,
          "deviation": 1.1677540973992173,
          "total": 58
        },
        {
          "word": "靠窗",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.474720279206398,
          "mean": 0.2648401826484018,
          "deviation": 1.1677540973992173,
          "total": 58
        },
        {
          "word": "那桌",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.474720279206398,
          "mean": 0.2648401826484018,
          "deviation": 1.1677540973992173,
          "total": 58
        },
        {
          "word": "明天",
          "day": "2026-12-05",
          "count": 16,
          "z": 12.921311451455816,
          "mean": 0.3105022831050228,
          "deviation": 1.2142341569459867,
          "total": 68
        },
        {
          "word": "上个月",
          "day": "2026-12-05",
          "count": 20,
          "z": 14.033429387682926,
          "mean": 0.2968036529680365,
          "deviation": 1.4040186331307845,
          "total": 65
        },
        {
          "word": "书评",
          "day": "2026-12-05",
          "count": 20,
          "z": 14.06372907199693,
          "mean": 0.2831050228310502,
          "deviation": 1.4019677765570975,
          "total": 62
        },
        {
          "word": "承认",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.432217880337744,
          "mean": 0.2785388127853881,
          "deviation": 1.1704292863078027,
          "total": 61
        },
        {
          "word": "看不懂",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.432217880337744,
          "mean": 0.2785388127853881,
          "deviation": 1.1704292863078027,
          "total": 61
        },
        {
          "word": "两章",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.432217880337744,
          "mean": 0.2785388127853881,
          "deviation": 1.1704292863078027,
          "total": 61
        },
        {
          "word": "本书",
          "day": "2026-12-05",
          "count": 37,
          "z": 14.050573720987265,
          "mean": 0.7214611872146118,
          "deviation": 2.58199697273545,
          "total": 158
        },
        {
          "word": "第三卷",
          "day": "2026-12-05",
          "count": 17,
          "z": 13.679441416069873,
          "mean": 0.319634703196347,
          "deviation": 1.2193747382995082,
          "total": 70
        },
        {
          "word": "节奏",
          "day": "2026-12-05",
          "count": 17,
          "z": 13.690867704078,
          "mean": 0.3150684931506849,
          "deviation": 1.2186905802821755,
          "total": 69
        },
        {
          "word": "太慢",
          "day": "2026-12-05",
          "count": 17,
          "z": 13.73868248743074,
          "mean": 0.2968036529680365,
          "deviation": 1.215778613583464,
          "total": 65
        },
        {
          "word": "三天",
          "day": "2026-12-05",
          "count": 17,
          "z": 13.73868248743074,
          "mean": 0.2968036529680365,
          "deviation": 1.215778613583464,
          "total": 65
        },
        {
          "word": "说句",
          "day": "2026-12-05",
          "count": 16,
          "z": 12.838656023542622,
          "mean": 0.365296803652968,
          "deviation": 1.2177834788685993,
          "total": 80
        },
        {
          "word": "题外话",
          "day": "2026-12-05",
          "count": 16,
          "z": 12.838656023542622,
          "mean": 0.365296803652968,
          "deviation": 1.2177834788685993,
          "total": 80
        },
        {
          "word": "天气",
          "day": "2026-12-05",
          "count": 16,
          "z": 12.997535927840886,
          "mean": 0.3470319634703196,
          "deviation": 1.2043027327203477,
          "total": 76
        },
        {
          "word": "真的",
          "day": "2026-12-05",
          "count": 16,
          "z": 12.997535927840886,
          "mean": 0.3470319634703196,
          "deviation": 1.2043027327203477,
          "total": 76
        },
        {
          "word": "一秒",
          "day": "2026-12-05",
          "count": 16,
          "z": 12.997535927840886,
          "mean": 0.3470319634703196,
          "deviation": 1.2043027327203477,
          "total": 76
        },
        {
          "word": "入秋",
          "day": "2026-12-05",
          "count": 16,
          "z": 12.997535927840886,
          "mean": 0.3470319634703196,
          "deviation": 1.2043027327203477,
          "total": 76
        },
        {
          "word": "新来",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.273353133307424,
          "mean": 0.2876712328767123,
          "deviation": 1.183749773649556,
          "total": 63
        },
        {
          "word": "朋友",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.273353133307424,
          "mean": 0.2876712328767123,
          "deviation": 1.183749773649556,
          "total": 63
        },
        {
          "word": "自我介绍",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.357267927918304,
          "mean": 0.273972602739726,
          "deviation": 1.177338620601521,
          "total": 60
        },
        {
          "word": "这段",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.070065173378579,
          "mean": 0.3515981735159817,
          "deviation": 1.1972703746234608,
          "total": 77
        },
        {
          "word": "yyds",
          "day": "2026-12-05",
          "count": 20,
          "z": 13.679290002159512,
          "mean": 0.3333333333333333,
          "deviation": 1.437696449418204,
          "total": 73
        },
        {
          "word": "有人",
          "day": "2026-12-05",
          "count": 18,
          "z": 12.756008050165098,
          "mean": 0.4885844748858447,
          "deviation": 1.3727974658096511,
          "total": 107
        },
        {
          "word": "看过",
          "day": "2026-12-05",
          "count": 18,
          "z": 13.579535226892608,
          "mean": 0.3333333333333333,
          "deviation": 1.3009772699495632,
          "total": 73
        },
        {
          "word": "早期",
          "day": "2026-12-05",
          "count": 18,
          "z": 13.599125180039337,
          "mean": 0.3242009132420091,
          "deviation": 1.2997747173253729,
          "total": 71
        },
        {
          "word": "短篇",
          "day": "2026-12-05",
          "count": 18,
          "z": 13.599125180039337,
          "mean": 0.3242009132420091,
          "deviation": 1.2997747173253729,
          "total": 71
        },
        {
          "word": "长篇",
          "day": "2026-12-05",
          "count": 18,
          "z": 13.599125180039337,
          "mean": 0.3242009132420091,
          "deviation": 1.2997747173253729,
          "total": 71
        },
        {
          "word": "锋利",
          "day": "2026-12-05",
          "count": 18,
          "z": 13.599125180039337,
          "mean": 0.3242009132420091,
          "deviation": 1.2997747173253729,
          "total": 71
        },
        {
          "word": "确实",
          "day": "2026-12-05",
          "count": 20,
          "z": 13.792712906471316,
          "mean": 0.3561643835616438,
          "deviation": 1.424218407911745,
          "total": 78
        },
        {
          "word": "读完",
          "day": "2026-12-05",
          "count": 19,
          "z": 13.739808108367598,
          "mean": 0.3470319634703196,
          "deviation": 1.3575857748093259,
          "total": 76
        },
        {
          "word": "作者",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.150136443518223,
          "mean": 0.3013698630136986,
          "deviation": 1.1937997909310094,
          "total": 66
        },
        {
          "word": "后记",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.520068571258843,
          "mean": 0.2648401826484018,
          "deviation": 1.1638372789618558,
          "total": 58
        },
        {
          "word": "书写",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.595893183684389,
          "mean": 0.2557077625570776,
          "deviation": 1.1580182357078752,
          "total": 56
        },
        {
          "word": "七年",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.595893183684389,
          "mean": 0.2557077625570776,
          "deviation": 1.1580182357078752,
          "total": 56
        },
        {
          "word": "难怪",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.595893183684389,
          "mean": 0.2557077625570776,
          "deviation": 1.1580182357078752,
          "total": 56
        },
        {
          "word": "有没有",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.417764012731247,
          "mean": 0.3150684931506849,
          "deviation": 1.1689676083114071,
          "total": 69
        },
        {
          "word": "读着",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.442611459510896,
          "mean": 0.3059360730593607,
          "deviation": 1.1674862413609968,
          "total": 67
        },
        {
          "word": "发呆",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.442611459510896,
          "mean": 0.3059360730593607,
          "deviation": 1.1674862413609968,
          "total": 67
        },
        {
          "word": "打卡",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.297269384040423,
          "mean": 0.3105022831050228,
          "deviation": 1.1799037278830902,
          "total": 68
        },
        {
          "word": "真实",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.611269191948965,
          "mean": 0.2511415525114155,
          "deviation": 1.1570455499332861,
          "total": 55
        },
        {
          "word": "第八十七",
          "day": "2026-12-05",
          "count": 18,
          "z": 13.858883474779928,
          "mean": 0.2648401826484018,
          "deviation": 1.2796961493778072,
          "total": 58
        },
        {
          "word": "那段",
          "day": "2026-12-05",
          "count": 18,
          "z": 13.858883474779928,
          "mean": 0.2648401826484018,
          "deviation": 1.2796961493778072,
          "total": 58
        },
        {
          "word": "写得",
          "day": "2026-12-05",
          "count": 18,
          "z": 13.858883474779928,
          "mean": 0.2648401826484018,
          "deviation": 1.2796961493778072,
          "total": 58
        },
        {
          "word": "真好",
          "day": "2026-12-05",
          "count": 18,
          "z": 13.858883474779928,
          "mean": 0.2648401826484018,
          "deviation": 1.2796961493778072,
          "total": 58
        },
        {
          "word": "抄下来",
          "day": "2026-12-05",
          "count": 18,
          "z": 13.708048251141792,
          "mean": 0.2785388127853881,
          "deviation": 1.2927778530206537,
          "total": 61
        },
        {
          "word": "桌上",
          "day": "2026-12-05",
          "count": 18,
          "z": 13.858883474779928,
          "mean": 0.2648401826484018,
          "deviation": 1.2796961493778072,
          "total": 58
        },
        {
          "word": "发现",
          "day": "2026-12-05",
          "count": 18,
          "z": 13.858883474779928,
          "mean": 0.2648401826484018,
          "deviation": 1.2796961493778072,
          "total": 58
        },
        {
          "word": "整页",
          "day": "2026-12-05",
          "count": 18,
          "z": 13.858883474779928,
          "mean": 0.2648401826484018,
          "deviation": 1.2796961493778072,
          "total": 58
        },
        {
          "word": "金句",
          "day": "2026-12-05",
          "count": 18,
          "z": 13.858883474779928,
          "mean": 0.2648401826484018,
          "deviation": 1.2796961493778072,
          "total": 58
        },
        {
          "word": "收到",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.07326799524958,
          "mean": 0.3698630136986301,
          "deviation": 1.195579941601509,
          "total": 81
        },
        {
          "word": "111",
          "day": "2026-12-05",
          "count": 16,
          "z": 13.309514021277787,
          "mean": 0.3059360730593607,
          "deviation": 1.1791613053527497,
          "total": 67
        },
        {
          "word": "今晚",
          "day": "2026-12-05",
          "count": 19,
          "z": 13.647321993356844,
          "mean": 0.3424657534246575,
          "deviation": 1.3671205424520163,
          "total": 75
        },
        {
          "word": "八点",
          "day": "2026-12-05",
          "count": 19,
          "z": 13.655995047482035,
          "mean": 0.3378995433789954,
          "deviation": 1.3665866450399762,
          "total": 74
        },
        {
          "word": "地方",
          "day": "2026-12-05",
          "count": 19,
          "z": 13.655995047482035,
          "mean": 0.3378995433789954,
          "deviation": 1.3665866450399762,
          "total": 74
        },
        {
          "word": "读书会",
          "day": "2026-12-05",
          "count": 19,
          "z": 13.655995047482035,
          "mean": 0.3378995433789954,
          "deviation": 1.3665866450399762,
          "total": 74
        },
        {
          "word": "不来",
          "day": "2026-12-05",
          "count": 19,
          "z": 13.726024174660768,
          "mean": 0.319634703196347,
          "deviation": 1.3609450966354086,
          "total": 70
        },
        {
          "word": "名片",
          "day": "2026-06-13",
          "count": 25,
          "z": 14.477594493277223,
          "mean": 0.136986301369863,
          "deviation": 1.7173442528850673,
          "total": 30
        },
        {
          "word": "绝版书",
          "day": "2026-07-10",
          "count": 120,
          "z": 14.7648230602334,
          "mean": 0.547945205479452,
          "deviation": 8.090314005607343,
          "total": 120
        },
        {
          "word": "理解",
          "day": "2026-08-09",
          "count": 120,
          "z": 14.7648230602334,
          "mean": 0.547945205479452,
          "deviation": 8.090314005607343,
          "total": 120
        },
        {
          "word": "叶青梧",
          "day": "2026-11-07",
          "count": 32,
          "z": 14.743422864344483,
          "mean": 0.1598173515981735,
          "deviation": 2.159619441249574,
          "total": 35
        }
      ]
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 24.0,
        "d": "「绝版书」2026-07-10 那天 24 次（z=14.6）",
        "x": {
          "word": "绝版书",
          "day": "2026-07-10",
          "z": 14.63
        }
      }
    }
  }
}
```

## 066 · topic.question · 提问密度

本项计算：按问号或预设句首/句尾疑问词规则识别疑似问句，按作者计数和样本门槛；没有语义模型。

共享数据：`relation_facts`；指标：`relation.events`；指标读数单位：次/比例。

共享公式：已解析的回复、提及与互动事件及各成员次数

配方操作：`topic:question`；实参绑定：`{}`。

解读：话题读数保留群级证据及个人对应观察。 边界：词表与先后回应只是规则读数，不代表真实情绪、语义回答或因果。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metric_relations.py:8](../app/measure/metric_relations.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 40,
        "minN": 10,
        "v": 40,
        "x": {
          "text": "有人看过他早期的短篇吗，比长篇锋利得多\n\n？\n\n同意 ？"
        }
      }
    },
    "facts": {
      "note": "提问 = 含问号，或以句首/句尾疑问词开头结尾（只数问号会漏掉大部分）；全群 405 条提问",
      "total": 405
    }
  }
}
```

## 067 · topic.answerRate · 问句后续互动率

本项计算：问号/疑问词规则识别问句；其后10分钟内出现第一条其他成员消息即算被回答，不要求引用或语义相关。群级v=被回答问句数÷问句数×100，detail给两项计数及首次后继中位秒数；没有个人投影。

共享数据：`relation_facts`；指标：`relation.events`；指标读数单位：次/比例。

共享公式：已解析的回复、提及与互动事件及各成员次数

配方操作：`topic:answerRate`；实参绑定：`{}`。

解读：话题读数保留群级证据及个人对应观察。 边界：词表与先后回应只是规则读数，不代表真实情绪、语义回答或因果。

可调参数：无。

指标实现：[app/measure/metric_relations.py:8](../app/measure/metric_relations.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "stat",
    "row": {
      ".": {
        "v": 83.2,
        "n": 405
      }
    },
    "facts": {
      "note": "提问后 10 分钟内有其他人开口算有后续互动；不判断语义上是否回答。共 405 个提问，337 个有后续互动",
      "delaysSeconds": [
        108.902,
        156.609,
        102.156,
        192.209,
        75.681,
        175.317,
        91.958,
        105.988,
        103.061,
        152.857,
        92.428,
        247.043,
        113.236,
        12.853,
        23.984,
        117.002,
        35.357,
        112.928,
        108.856,
        48.754,
        41.937,
        68.574,
        23.662,
        77.505,
        30.509,
        55.919,
        116.779,
        138.767,
        96.863,
        126.417,
        60.0,
        134.022,
        300.0,
        167.637,
        131.928,
        90.0,
        53.69,
        66.171,
        55.888,
        70.517,
        233.953,
        131.025,
        90.0,
        98.27,
        541.845,
        101.012,
        58.679,
        243.427,
        19.077,
        163.606,
        90.0,
        90.0,
        90.0,
        90.0,
        88.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        90.0,
        0.0,
        109.433,
        126.088,
        16.822,
        31.546,
        90.0,
        60.395,
        303.622,
        12.979,
        81.729,
        88.166,
        30.42,
        35.493,
        116.65,
        119.516,
        179.504,
        90.0,
        37.743,
        96.039,
        100.846,
        102.889,
        157.278,
        66.804,
        90.0,
        86.317,
        99.773,
        53.041,
        12.809,
        124.482,
        0.0,
        118.2,
        220.316,
        200.926,
        197.198,
        137.013,
        101.053,
        480.482,
        356.217,
        96.736,
        38.719,
        160.272,
        28.05,
        74.141,
        24.329,
        66.942,
        122.685,
        90.0,
        103.426,
        117.695,
        151.084,
        11.808,
        0.0,
        90.0,
        242.551,
        137.41,
        50.554,
        90.0,
        222.924,
        81.678,
        52.922,
        93.127,
        84.094,
        0.0,
        67.41,
        126.53,
        88.336,
        103.437,
        38.905,
        49.293,
        125.998,
        119.075,
        90.0,
        104.144,
        55.42,
        101.777,
        93.698,
        98.026,
        132.655,
        116.858,
        90.0,
        85.067,
        112.976,
        101.835,
        40.206,
        43.381,
        90.0,
        99.595,
        167.538,
        208.674,
        133.064,
        13.204,
        0.0,
        278.532,
        225.117,
        72.485,
        76.579,
        81.432,
        133.26,
        117.766,
        90.0,
        85.932,
        84.445,
        122.234,
        90.0,
        95.594,
        205.989,
        38.948,
        34.641,
        90.0,
        540.0,
        240.0,
        600.0,
        300.0,
        45.0,
        360.0,
        60.0,
        300.0,
        120.0,
        480.0,
        180.0,
        540.0,
        240.0,
        600.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        300.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0,
        20.0
      ]
    },
    "detail": [
      {
        "key": "asks",
        "cell": {
          "v": 405,
          "x": {
            "label": "提问数"
          }
        }
      },
      {
        "key": "answered",
        "cell": {
          "v": 337,
          "x": {
            "label": "随后有人开口"
          }
        }
      },
      {
        "key": "medianDelay",
        "cell": {
          "v": 90.0,
          "n": 337,
          "x": {
            "label": "首次回应中位"
          }
        }
      }
    ]
  }
}
```

## 068 · topic.proper · 高频未登录词

本项计算：读取高频未登录词候选，按词典不包含及频率等门槛筛选并计频；不知道是不是人名、专名或群梗。

共享数据：`language_facts`；指标：`language.proper`；指标读数单位：次/比例。

共享公式：频次表中词典外的至少双字词

配方操作：`topic:proper`；实参绑定：`{"frequencies": "@frequencies", "known_words": "@known_words"}`。

解读：话题读数保留群级证据及个人对应观察。 边界：词表与先后回应只是规则读数，不代表真实情绪、语义回答或因果。

可调参数：`analyze.use_stopwords`、`segment.user_dict_paths`、`analyze.extra_words`、`segment.use_hmm`、`segment.max_token_length`、`words.pmi_threshold`、`words.entropy_threshold`、`words.new_word_min_freq`、`words.merge_min_freq`、`words.merge_min_prob`、`words.merge_max_len`、`words.max_ngram`、`words.enable_merge`、`analyze.top_words`、`words.min_word_len`、`words.max_word_len`、`words.min_freq`、`words.single_min_solo_ratio`、`words.single_min_solo_count`、`collapse.window_seconds`、`collapse.max_skipped`、`collapse.min_count`、`collapse.min_chars`、`collapse.max_chars`、`analyze.collapse_repeats`。

指标实现：[app/measure/metric_language.py:300](../app/measure/metric_language.py#L300)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "cloud",
    "row": {
      "进群": {
        "v": 4
      }
    },
    "facts": {
      "note": "分词词典里没有的高频词：166 个（人名 / 梗 / 黑话都在这一类）"
    }
  }
}
```

## 069 · topic.cooccur · 词共现绑定

本项计算：限制高频前N词，每条消息按词集合两两计共现；达到共同出现次数后v=log2(共现次数×合格消息数÷左右词各自计数)，x保留次数；是PMI式指标。

共享数据：`language_facts`；指标：`language.cooccurrence`；指标读数单位：次/比例。

共享公式：同条唯一词集合配对，累计次数和 PMI；共现图共用此表

配方操作：`topic:cooccur`；实参绑定：`{"frequencies": "@frequencies", "top": "$threshold.topic.cooccur_top"}`。

解读：话题读数保留群级证据及个人对应观察。 边界：词表与先后回应只是规则读数，不代表真实情绪、语义回答或因果。

可调参数：`threshold.topic.cooccur_min`、`threshold.topic.cooccur_top`、`threshold.topic.cooccur_person_min`、`analyze.use_stopwords`、`segment.user_dict_paths`、`analyze.extra_words`、`segment.use_hmm`、`segment.max_token_length`、`words.pmi_threshold`、`words.entropy_threshold`、`words.new_word_min_freq`、`words.merge_min_freq`、`words.merge_min_prob`、`words.merge_max_len`、`words.max_ngram`、`words.enable_merge`、`analyze.top_words`、`words.min_word_len`、`words.max_word_len`、`words.min_freq`、`words.single_min_solo_ratio`、`words.single_min_solo_count`、`collapse.window_seconds`、`collapse.max_skipped`、`collapse.min_count`、`collapse.min_chars`、`collapse.max_chars`、`analyze.collapse_repeats`。

指标实现：[app/measure/metric_language.py:239](../app/measure/metric_language.py#L239)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "pairs",
    "row": {
      "好→，": {
        "v": 0.48,
        "x": {
          "from": "好",
          "to": "，",
          "count": 41,
          "leftCount": 65,
          "rightCount": 983
        }
      }
    },
    "facts": {
      "note": "只看前 300 个高频词，同一条消息里一起出现 ≥15 次才算一对",
      "populationWords": [
        "(",
        ")",
        "/",
        "0",
        "1",
        "10",
        "100",
        "101",
        "102",
        "103",
        "104",
        "105",
        "106",
        "107",
        "108",
        "109",
        "11",
        "110",
        "111",
        "12",
        "13",
        "14",
        "15",
        "16",
        "17",
        "18",
        "19",
        "2",
        "20",
        "21",
        "22",
        "23",
        "24",
        "25",
        "26",
        "27",
        "28",
        "29",
        "3",
        "30",
        "31",
        "32",
        "33",
        "4",
        "42",
        "5",
        "6",
        "7",
        "8",
        "9",
        "@",
        "awsl",
        "dddd",
        "nsdd",
        "u1s1",
        "xswl",
        "yyds",
        "—",
        "…",
        "′",
        "‵",
        "╯",
        "□",
        "▽",
        "。",
        "《",
        "「",
        "」",
        "一个",
        "一点",
        "一种",
        "一秒入秋",
        "一章",
        "一页",
        "七年",
        "三天",
        "上",
        "上个月",
        "不",
        "不来",
        "不读",
        "不靠",
        "两章",
        "主人公",
        "书",
        "书写",
        "书评",
        "事",
        "事情",
        "人",
        "人理",
        "今晚八点",
        "会儿",
        "作者",
        "倾向",
        "做",
        "先",
        "写",
        "写得真好",
        "写成",
        "写法",
        "凌晨",
        "刚",
        "别卷",
        "刷屏",
        "十一点",
        "压力好大",
        "去年在读",
        "发呆",
        "发现整页",
        "发生",
        "句子",
        "叶青梧",
        "吊着",
        "同意",
        "名",
        "名片",
        "后者",
        "后记",
        "听",
        "听见",
        "吹",
        "周五",
        "周五场子",
        "周迟",
        "呼吸",
        "回声",
        "在于",
        "地方",
        "场子",
        "埋好",
        "大概",
        "天气真的",
        "太",
        "好",
        "宇宙",
        "完",
        "定",
        "家族",
        "宿命",
        "就读",
        "干脆",
        "建议",
        "开头",
        "开心",
        "很",
        "心情",
        "忍受",
        "念",
        "忽然",
        "悬念",
        "想",
        "想起",
        "感",
        "感觉",
        "慢得",
        "成",
        "我来",
        "我订",
        "或许",
        "打卡",
        "承认",
        "抄",
        "抄下来",
        "换",
        "收到",
        "改个",
        "故事",
        "救命",
        "整本书",
        "文学",
        "新来",
        "早安",
        "早期短篇",
        "明天",
        "明白",
        "最常吵",
        "最狠",
        "有人",
        "有人看过",
        "有没有",
        "有点累",
        "朋友",
        "本书",
        "本书第三卷",
        "本来",
        "条",
        "林照",
        "样子",
        "桌上",
        "欠",
        "次",
        "死",
        "段",
        "毫秒",
        "求",
        "江宁",
        "沈砚",
        "没",
        "泥里",
        "测试",
        "温叙",
        "炫技",
        "点",
        "爆",
        "理解",
        "生活",
        "白鲸",
        "百年孤独",
        "看",
        "看一遍",
        "看不懂",
        "看着",
        "真",
        "真实",
        "睡",
        "确实",
        "种子",
        "程一鸣",
        "章",
        "笑",
        "第一章",
        "第三卷",
        "第三遍",
        "第八十七",
        "终于",
        "结局",
        "绝版",
        "绝版书",
        "绝版电子版",
        "老",
        "老地",
        "老规矩靠窗",
        "而活",
        "聊",
        "自我介绍",
        "自言自语",
        "节奏",
        "节奏太慢",
        "苏未",
        "行不行",
        "行业",
        "补",
        "表面",
        "让你在",
        "记住",
        "讲",
        "许知白",
        "译者换人",
        "话",
        "语气",
        "说",
        "说句题外话",
        "读",
        "读书会",
        "读到",
        "读完",
        "读着",
        "读绝版书",
        "读者",
        "调子",
        "贴",
        "走",
        "跟着",
        "路数",
        "路过",
        "过程",
        "还",
        "这是",
        "这本",
        "这段",
        "这段话",
        "进群",
        "那本",
        "那桌",
        "那段",
        "那种",
        "都",
        "里",
        "重读",
        "野心",
        "金句",
        "长篇锋利",
        "长风",
        "闻笛",
        "陆小满",
        "难怪",
        "页",
        "顾",
        "！",
        "，",
        "：",
        "？",
        "￣",
        "🎉",
        "👍",
        "📚",
        "🔥",
        "😂",
        "🥲"
      ],
      "eligibleMessages": 2169
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 20,
        "d": "「绝版书 + 读」同条 20 次",
        "x": {
          "left": "绝版书",
          "right": "读",
          "pairs": 4644
        }
      }
    }
  }
}
```

## 070 · topic.migration · 话题迁移

本项计算：各月取频次最高的前N词，频次并列按词典序；相邻有词月份比较Jaccard交集/并集，并保留共有、新增和退出词。该项不是自然月环比。

共享数据：`language_facts`；指标：`language.migration`；指标读数单位：次/比例。

共享公式：相邻有词月份 top 词集合 Jaccard 与新增移除集合

配方操作：`topic:migration`；实参绑定：`{"top": "$threshold.topic.migration_top", "personal_top": "$threshold.topic.migration_person_top"}`。

解读：话题读数保留群级证据及个人对应观察。 边界：词表与先后回应只是规则读数，不代表真实情绪、语义回答或因果。

可调参数：`threshold.topic.migration_top`、`threshold.topic.migration_person_top`、`threshold.topic.migration_min_months`、`analyze.use_stopwords`、`segment.user_dict_paths`、`analyze.extra_words`、`segment.use_hmm`、`segment.max_token_length`。

指标实现：[app/measure/metric_language.py:260](../app/measure/metric_language.py#L260)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "compare",
    "row": {
      "left": {
        "v": 3,
        "x": {
          "label": "2026-11"
        }
      }
    },
    "facts": {
      "note": "相邻有词月份的 top 300 词集合 Jaccard 相似度；展示最近一次，越高说明话题越稳定",
      "transitions": [
        {
          "from": "2026-05",
          "to": "2026-06",
          "jaccard": 0.302,
          "shared": 85,
          "fresh": 188,
          "removed": 8,
          "beforeWords": [
            "111",
            "awsl",
            "xswl",
            "yyds",
            "一个",
            "一秒",
            "七年",
            "三天",
            "上个月",
            "不来",
            "两章",
            "书写",
            "书评",
            "人理",
            "今晚",
            "作者",
            "入秋",
            "八点",
            "写得",
            "凌晨",
            "别卷",
            "十一点",
            "去年",
            "发呆",
            "发现",
            "同意",
            "后记",
            "周五",
            "周迟",
            "在读",
            "地方",
            "场子",
            "天气",
            "太慢",
            "我订",
            "打卡",
            "承认",
            "抄下来",
            "换人",
            "收到",
            "救命",
            "整页",
            "新来",
            "早安",
            "早期",
            "明天",
            "有人",
            "有没有",
            "朋友",
            "本书",
            "林照",
            "桌上",
            "沈砚",
            "温叙",
            "电子版",
            "看不懂",
            "看过",
            "真好",
            "真实",
            "真的",
            "短篇",
            "确实",
            "秦望",
            "第三卷",
            "第八十七",
            "绝版",
            "老地",
            "老规矩",
            "自我介绍",
            "自言自语",
            "节奏",
            "苏未",
            "译者",
            "语气",
            "说句",
            "读书会",
            "读完",
            "读着",
            "路过",
            "这本",
            "这段",
            "进群",
            "那本",
            "那桌",
            "那段",
            "金句",
            "锋利",
            "长篇",
            "闻笛",
            "陆小满",
            "难怪",
            "靠窗",
            "题外话"
          ],
          "afterWords": [
            "10",
            "100",
            "101",
            "102",
            "103",
            "104",
            "105",
            "106",
            "107",
            "108",
            "109",
            "11",
            "110",
            "111",
            "12",
            "13",
            "14",
            "15",
            "16",
            "17",
            "18",
            "19",
            "20",
            "21",
            "22",
            "23",
            "24",
            "25",
            "26",
            "27",
            "28",
            "29",
            "30",
            "31",
            "32",
            "33",
            "34",
            "35",
            "36",
            "37",
            "38",
            "39",
            "40",
            "41",
            "42",
            "43",
            "44",
            "45",
            "46",
            "47",
            "48",
            "49",
            "50",
            "51",
            "52",
            "53",
            "54",
            "55",
            "56",
            "57",
            "58",
            "59",
            "60",
            "61",
            "62",
            "63",
            "64",
            "65",
            "66",
            "67",
            "68",
            "69",
            "70",
            "71",
            "72",
            "73",
            "74",
            "75",
            "76",
            "77",
            "78",
            "79",
            "80",
            "81",
            "82",
            "83",
            "84",
            "85",
            "86",
            "87",
            "88",
            "89",
            "90",
            "91",
            "92",
            "93",
            "94",
            "95",
            "96",
            "97",
            "98",
            "99",
            "article",
            "awsl",
            "xswl",
            "yyds",
            "一个",
            "一点",
            "一种",
            "一秒",
            "一章",
            "一页",
            "七年",
            "三天",
            "上个月",
            "不来",
            "不靠",
            "两章",
            "主人公",
            "书写",
            "书评",
            "事情",
            "人理",
            "今晚",
            "作者",
            "值得一看",
            "倾向",
            "入秋",
            "八点",
            "写得",
            "写成",
            "写法",
            "别卷",
            "刷屏",
            "十一点",
            "压力",
            "去年",
            "发呆",
            "发现",
            "发生",
            "句子",
            "吊着",
            "同意",
            "名片",
            "后者",
            "后记",
            "听见",
            "周五",
            "周迟",
            "呼吸",
            "回声",
            "在于",
            "在读",
            "地方",
            "场子",
            "埋好",
            "大概",
            "天气",
            "太慢",
            "好大",
            "宇宙",
            "家族",
            "宿命",
            "开头",
            "开心",
            "心情",
            "忍受",
            "忽然",
            "悬念",
            "想起",
            "感觉",
            "慢得",
            "我订",
            "打卡",
            "承认",
            "抄下来",
            "换人",
            "收到",
            "改个",
            "故事",
            "救命",
            "整本书",
            "整页",
            "文学",
            "新来",
            "早期",
            "明天",
            "明白",
            "晚一",
            "最常吵",
            "最狠",
            "有人",
            "有没有",
            "有点累",
            "朋友",
            "本书",
            "本来",
            "林照",
            "样子",
            "桌上",
            "毫秒",
            "江宁",
            "沈砚",
            "泥里",
            "测试",
            "消息",
            "炫技",
            "生活",
            "电子版",
            "白鲸",
            "百年孤独",
            "看一遍",
            "看不懂",
            "看着",
            "看过",
            "真好",
            "真实",
            "真的",
            "短篇",
            "确实",
            "种子",
            "程一鸣",
            "第一章",
            "第三卷",
            "第三遍",
            "第八十七",
            "终于",
            "结局",
            "绝版",
            "老规矩",
            "而活",
            "自我介绍",
            "自言自语",
            "节奏",
            "行业",
            "表面",
            "被删",
            "让你在",
            "记住",
            "许知白",
            "译者",
            "语气",
            "说句",
            "读书会",
            "读到",
            "读完",
            "读着",
            "读者",
            "调子",
            "跟着",
            "路数",
            "路过",
            "过程",
            "这是",
            "这本",
            "这条",
            "这段",
            "这段话",
            "这篇",
            "那本",
            "那桌",
            "那段",
            "那种",
            "重读",
            "野心",
            "金句",
            "锋利",
            "长篇",
            "长风",
            "陆小满",
            "难怪",
            "靠窗",
            "题外话"
          ]
        },
        {
          "from": "2026-06",
          "to": "2026-07",
          "jaccard": 0.309,
          "shared": 89,
          "fresh": 15,
          "removed": 184,
          "beforeWords": [
            "10",
            "100",
            "101",
            "102",
            "103",
            "104",
            "105",
            "106",
            "107",
            "108",
            "109",
            "11",
            "110",
            "111",
            "12",
            "13",
            "14",
            "15",
            "16",
            "17",
            "18",
            "19",
            "20",
            "21",
            "22",
            "23",
            "24",
            "25",
            "26",
            "27",
            "28",
            "29",
            "30",
            "31",
            "32",
            "33",
            "34",
            "35",
            "36",
            "37",
            "38",
            "39",
            "40",
            "41",
            "42",
            "43",
            "44",
            "45",
            "46",
            "47",
            "48",
            "49",
            "50",
            "51",
            "52",
            "53",
            "54",
            "55",
            "56",
            "57",
            "58",
            "59",
            "60",
            "61",
            "62",
            "63",
            "64",
            "65",
            "66",
            "67",
            "68",
            "69",
            "70",
            "71",
            "72",
            "73",
            "74",
            "75",
            "76",
            "77",
            "78",
            "79",
            "80",
            "81",
            "82",
            "83",
            "84",
            "85",
            "86",
            "87",
            "88",
            "89",
            "90",
            "91",
            "92",
            "93",
            "94",
            "95",
            "96",
            "97",
            "98",
            "99",
            "article",
            "awsl",
            "xswl",
            "yyds",
            "一个",
            "一点",
            "一种",
            "一秒",
            "一章",
            "一页",
            "七年",
            "三天",
            "上个月",
            "不来",
            "不靠",
            "两章",
            "主人公",
            "书写",
            "书评",
            "事情",
            "人理",
            "今晚",
            "作者",
            "值得一看",
            "倾向",
            "入秋",
            "八点",
            "写得",
            "写成",
            "写法",
            "别卷",
            "刷屏",
            "十一点",
            "压力",
            "去年",
            "发呆",
            "发现",
            "发生",
            "句子",
            "吊着",
            "同意",
            "名片",
            "后者",
            "后记",
            "听见",
            "周五",
            "周迟",
            "呼吸",
            "回声",
            "在于",
            "在读",
            "地方",
            "场子",
            "埋好",
            "大概",
            "天气",
            "太慢",
            "好大",
            "宇宙",
            "家族",
            "宿命",
            "开头",
            "开心",
            "心情",
            "忍受",
            "忽然",
            "悬念",
            "想起",
            "感觉",
            "慢得",
            "我订",
            "打卡",
            "承认",
            "抄下来",
            "换人",
            "收到",
            "改个",
            "故事",
            "救命",
            "整本书",
            "整页",
            "文学",
            "新来",
            "早期",
            "明天",
            "明白",
            "晚一",
            "最常吵",
            "最狠",
            "有人",
            "有没有",
            "有点累",
            "朋友",
            "本书",
            "本来",
            "林照",
            "样子",
            "桌上",
            "毫秒",
            "江宁",
            "沈砚",
            "泥里",
            "测试",
            "消息",
            "炫技",
            "生活",
            "电子版",
            "白鲸",
            "百年孤独",
            "看一遍",
            "看不懂",
            "看着",
            "看过",
            "真好",
            "真实",
            "真的",
            "短篇",
            "确实",
            "种子",
            "程一鸣",
            "第一章",
            "第三卷",
            "第三遍",
            "第八十七",
            "终于",
            "结局",
            "绝版",
            "老规矩",
            "而活",
            "自我介绍",
            "自言自语",
            "节奏",
            "行业",
            "表面",
            "被删",
            "让你在",
            "记住",
            "许知白",
            "译者",
            "语气",
            "说句",
            "读书会",
            "读到",
            "读完",
            "读着",
            "读者",
            "调子",
            "跟着",
            "路数",
            "路过",
            "过程",
            "这是",
            "这本",
            "这条",
            "这段",
            "这段话",
            "这篇",
            "那本",
            "那桌",
            "那段",
            "那种",
            "重读",
            "野心",
            "金句",
            "锋利",
            "长篇",
            "长风",
            "陆小满",
            "难怪",
            "靠窗",
            "题外话"
          ],
          "afterWords": [
            "111",
            "awsl",
            "dddd",
            "nsdd",
            "u1s1",
            "xswl",
            "yyds",
            "一个",
            "一秒",
            "七年",
            "三天",
            "上个月",
            "不来",
            "不读",
            "两个",
            "两章",
            "书写",
            "书评",
            "今晚",
            "作者",
            "入秋",
            "八点",
            "写得",
            "别卷",
            "十一点",
            "压力",
            "去年",
            "发呆",
            "发现",
            "同意",
            "后记",
            "周五",
            "周迟",
            "在读",
            "地方",
            "场子",
            "大概",
            "天气",
            "太慢",
            "好大",
            "就读",
            "干脆",
            "建议",
            "开心",
            "心情",
            "我订",
            "或许",
            "打卡",
            "承认",
            "抄下来",
            "换人",
            "收到",
            "救命",
            "整页",
            "新来",
            "早期",
            "明天",
            "有人",
            "有没有",
            "有点累",
            "有话",
            "朋友",
            "本书",
            "林照",
            "桌上",
            "温叙",
            "电子版",
            "白露",
            "看不懂",
            "看过",
            "真好",
            "真实",
            "真的",
            "短篇",
            "确实",
            "第三卷",
            "第八十七",
            "绝版",
            "绝版书",
            "老地",
            "老规矩",
            "自我介绍",
            "节奏",
            "行不行",
            "许知白",
            "译者",
            "语气",
            "说句",
            "读书会",
            "读完",
            "读着",
            "这本",
            "这条",
            "这段",
            "那本",
            "那桌",
            "那段",
            "金句",
            "锋利",
            "长篇",
            "陆小满",
            "难怪",
            "靠窗",
            "题外话"
          ]
        },
        {
          "from": "2026-07",
          "to": "2026-08",
          "jaccard": 0.388,
          "shared": 85,
          "fresh": 115,
          "removed": 19,
          "beforeWords": [
            "111",
            "awsl",
            "dddd",
            "nsdd",
            "u1s1",
            "xswl",
            "yyds",
            "一个",
            "一秒",
            "七年",
            "三天",
            "上个月",
            "不来",
            "不读",
            "两个",
            "两章",
            "书写",
            "书评",
            "今晚",
            "作者",
            "入秋",
            "八点",
            "写得",
            "别卷",
            "十一点",
            "压力",
            "去年",
            "发呆",
            "发现",
            "同意",
            "后记",
            "周五",
            "周迟",
            "在读",
            "地方",
            "场子",
            "大概",
            "天气",
            "太慢",
            "好大",
            "就读",
            "干脆",
            "建议",
            "开心",
            "心情",
            "我订",
            "或许",
            "打卡",
            "承认",
            "抄下来",
            "换人",
            "收到",
            "救命",
            "整页",
            "新来",
            "早期",
            "明天",
            "有人",
            "有没有",
            "有点累",
            "有话",
            "朋友",
            "本书",
            "林照",
            "桌上",
            "温叙",
            "电子版",
            "白露",
            "看不懂",
            "看过",
            "真好",
            "真实",
            "真的",
            "短篇",
            "确实",
            "第三卷",
            "第八十七",
            "绝版",
            "绝版书",
            "老地",
            "老规矩",
            "自我介绍",
            "节奏",
            "行不行",
            "许知白",
            "译者",
            "语气",
            "说句",
            "读书会",
            "读完",
            "读着",
            "这本",
            "这条",
            "这段",
            "那本",
            "那桌",
            "那段",
            "金句",
            "锋利",
            "长篇",
            "陆小满",
            "难怪",
            "靠窗",
            "题外话"
          ],
          "afterWords": [
            "10",
            "100",
            "101",
            "102",
            "103",
            "104",
            "105",
            "106",
            "107",
            "108",
            "109",
            "11",
            "110",
            "111",
            "112",
            "113",
            "114",
            "115",
            "116",
            "117",
            "118",
            "119",
            "12",
            "120",
            "13",
            "14",
            "15",
            "16",
            "17",
            "18",
            "19",
            "20",
            "21",
            "22",
            "23",
            "24",
            "25",
            "26",
            "27",
            "28",
            "29",
            "30",
            "31",
            "32",
            "33",
            "34",
            "35",
            "36",
            "37",
            "38",
            "39",
            "40",
            "41",
            "42",
            "43",
            "44",
            "45",
            "46",
            "47",
            "48",
            "49",
            "50",
            "51",
            "52",
            "53",
            "54",
            "55",
            "56",
            "57",
            "58",
            "59",
            "60",
            "61",
            "62",
            "63",
            "64",
            "65",
            "66",
            "67",
            "68",
            "69",
            "70",
            "71",
            "72",
            "73",
            "74",
            "75",
            "76",
            "77",
            "78",
            "79",
            "80",
            "81",
            "82",
            "83",
            "84",
            "85",
            "86",
            "87",
            "88",
            "89",
            "90",
            "91",
            "92",
            "93",
            "94",
            "95",
            "96",
            "97",
            "98",
            "99",
            "awsl",
            "xswl",
            "yyds",
            "一个",
            "一秒",
            "七年",
            "三天",
            "上个月",
            "不来",
            "两章",
            "书写",
            "书评",
            "今晚",
            "作者",
            "入秋",
            "八点",
            "写得",
            "别卷",
            "十一点",
            "压力",
            "去年",
            "发呆",
            "发现",
            "同意",
            "后记",
            "周五",
            "在读",
            "地方",
            "场子",
            "大概",
            "天气",
            "太慢",
            "好大",
            "开心",
            "心情",
            "我订",
            "打卡",
            "承认",
            "抄下来",
            "换人",
            "收到",
            "救命",
            "整页",
            "新来",
            "早期",
            "明天",
            "有人",
            "有没有",
            "有点累",
            "朋友",
            "本书",
            "桌上",
            "江宁",
            "理解",
            "电子版",
            "看不懂",
            "看过",
            "真好",
            "真实",
            "真的",
            "短篇",
            "确实",
            "程一鸣",
            "第三卷",
            "第八十七",
            "绝版",
            "老规矩",
            "自我介绍",
            "节奏",
            "译者",
            "语气",
            "说句",
            "读书会",
            "读完",
            "读着",
            "路过",
            "这本",
            "这段",
            "那本",
            "那桌",
            "那段",
            "金句",
            "锋利",
            "长篇",
            "闻笛",
            "陆小满",
            "难怪",
            "靠窗",
            "题外话"
          ]
        },
        {
          "from": "2026-08",
          "to": "2026-09",
          "jaccard": 0.449,
          "shared": 93,
          "fresh": 7,
          "removed": 107,
          "beforeWords": [
            "10",
            "100",
            "101",
            "102",
            "103",
            "104",
            "105",
            "106",
            "107",
            "108",
            "109",
            "11",
            "110",
            "111",
            "112",
            "113",
            "114",
            "115",
            "116",
            "117",
            "118",
            "119",
            "12",
            "120",
            "13",
            "14",
            "15",
            "16",
            "17",
            "18",
            "19",
            "20",
            "21",
            "22",
            "23",
            "24",
            "25",
            "26",
            "27",
            "28",
            "29",
            "30",
            "31",
            "32",
            "33",
            "34",
            "35",
            "36",
            "37",
            "38",
            "39",
            "40",
            "41",
            "42",
            "43",
            "44",
            "45",
            "46",
            "47",
            "48",
            "49",
            "50",
            "51",
            "52",
            "53",
            "54",
            "55",
            "56",
            "57",
            "58",
            "59",
            "60",
            "61",
            "62",
            "63",
            "64",
            "65",
            "66",
            "67",
            "68",
            "69",
            "70",
            "71",
            "72",
            "73",
            "74",
            "75",
            "76",
            "77",
            "78",
            "79",
            "80",
            "81",
            "82",
            "83",
            "84",
            "85",
            "86",
            "87",
            "88",
            "89",
            "90",
            "91",
            "92",
            "93",
            "94",
            "95",
            "96",
            "97",
            "98",
            "99",
            "awsl",
            "xswl",
            "yyds",
            "一个",
            "一秒",
            "七年",
            "三天",
            "上个月",
            "不来",
            "两章",
            "书写",
            "书评",
            "今晚",
            "作者",
            "入秋",
            "八点",
            "写得",
            "别卷",
            "十一点",
            "压力",
            "去年",
            "发呆",
            "发现",
            "同意",
            "后记",
            "周五",
            "在读",
            "地方",
            "场子",
            "大概",
            "天气",
            "太慢",
            "好大",
            "开心",
            "心情",
            "我订",
            "打卡",
            "承认",
            "抄下来",
            "换人",
            "收到",
            "救命",
            "整页",
            "新来",
            "早期",
            "明天",
            "有人",
            "有没有",
            "有点累",
            "朋友",
            "本书",
            "桌上",
            "江宁",
            "理解",
            "电子版",
            "看不懂",
            "看过",
            "真好",
            "真实",
            "真的",
            "短篇",
            "确实",
            "程一鸣",
            "第三卷",
            "第八十七",
            "绝版",
            "老规矩",
            "自我介绍",
            "节奏",
            "译者",
            "语气",
            "说句",
            "读书会",
            "读完",
            "读着",
            "路过",
            "这本",
            "这段",
            "那本",
            "那桌",
            "那段",
            "金句",
            "锋利",
            "长篇",
            "闻笛",
            "陆小满",
            "难怪",
            "靠窗",
            "题外话"
          ],
          "afterWords": [
            "111",
            "15",
            "16",
            "17",
            "18",
            "19",
            "awsl",
            "xswl",
            "yyds",
            "一个",
            "一秒",
            "七年",
            "三天",
            "上个月",
            "不来",
            "两章",
            "书写",
            "书评",
            "今晚",
            "作者",
            "入秋",
            "八点",
            "写得",
            "别卷",
            "十一点",
            "压力",
            "去年",
            "发呆",
            "发现",
            "叶青梧",
            "同意",
            "后记",
            "周五",
            "周迟",
            "在读",
            "地方",
            "场子",
            "大概",
            "天气",
            "太慢",
            "好大",
            "开心",
            "心情",
            "我订",
            "打卡",
            "承认",
            "抄下来",
            "换人",
            "收到",
            "救命",
            "整页",
            "新来",
            "早期",
            "明天",
            "有人",
            "有没有",
            "有点累",
            "朋友",
            "本书",
            "林照",
            "桌上",
            "江宁",
            "电子版",
            "看不懂",
            "看过",
            "真好",
            "真实",
            "真的",
            "短篇",
            "确实",
            "秦望",
            "第三卷",
            "第八十七",
            "绝版",
            "老地",
            "老规矩",
            "自我介绍",
            "节奏",
            "苏未",
            "译者",
            "语气",
            "说句",
            "读书会",
            "读完",
            "读着",
            "路过",
            "这本",
            "这段",
            "那本",
            "那桌",
            "那段",
            "金句",
            "锋利",
            "长篇",
            "长风",
            "闻笛",
            "陆小满",
            "难怪",
            "靠窗",
            "题外话"
          ]
        },
        {
          "from": "2026-09",
          "to": "2026-10",
          "jaccard": 0.821,
          "shared": 87,
          "fresh": 6,
          "removed": 13,
          "beforeWords": [
            "111",
            "15",
            "16",
            "17",
            "18",
            "19",
            "awsl",
            "xswl",
            "yyds",
            "一个",
            "一秒",
            "七年",
            "三天",
            "上个月",
            "不来",
            "两章",
            "书写",
            "书评",
            "今晚",
            "作者",
            "入秋",
            "八点",
            "写得",
            "别卷",
            "十一点",
            "压力",
            "去年",
            "发呆",
            "发现",
            "叶青梧",
            "同意",
            "后记",
            "周五",
            "周迟",
            "在读",
            "地方",
            "场子",
            "大概",
            "天气",
            "太慢",
            "好大",
            "开心",
            "心情",
            "我订",
            "打卡",
            "承认",
            "抄下来",
            "换人",
            "收到",
            "救命",
            "整页",
            "新来",
            "早期",
            "明天",
            "有人",
            "有没有",
            "有点累",
            "朋友",
            "本书",
            "林照",
            "桌上",
            "江宁",
            "电子版",
            "看不懂",
            "看过",
            "真好",
            "真实",
            "真的",
            "短篇",
            "确实",
            "秦望",
            "第三卷",
            "第八十七",
            "绝版",
            "老地",
            "老规矩",
            "自我介绍",
            "节奏",
            "苏未",
            "译者",
            "语气",
            "说句",
            "读书会",
            "读完",
            "读着",
            "路过",
            "这本",
            "这段",
            "那本",
            "那桌",
            "那段",
            "金句",
            "锋利",
            "长篇",
            "长风",
            "闻笛",
            "陆小满",
            "难怪",
            "靠窗",
            "题外话"
          ],
          "afterWords": [
            "111",
            "20",
            "21",
            "22",
            "23",
            "24",
            "awsl",
            "xswl",
            "yyds",
            "一个",
            "一秒",
            "七年",
            "三天",
            "上个月",
            "不来",
            "两章",
            "书写",
            "书评",
            "今晚",
            "作者",
            "入秋",
            "八点",
            "写得",
            "别卷",
            "十一点",
            "压力",
            "去年",
            "发呆",
            "发现",
            "叶青梧",
            "同意",
            "后记",
            "周五",
            "在读",
            "地方",
            "场子",
            "大概",
            "天气",
            "太慢",
            "好大",
            "开心",
            "心情",
            "我订",
            "打卡",
            "承认",
            "抄下来",
            "换人",
            "收到",
            "救命",
            "整页",
            "新来",
            "早期",
            "明天",
            "有人",
            "有没有",
            "有点累",
            "朋友",
            "本书",
            "桌上",
            "江宁",
            "电子版",
            "看不懂",
            "看过",
            "真好",
            "真实",
            "真的",
            "短篇",
            "确实",
            "第三卷",
            "第八十七",
            "绝版",
            "老规矩",
            "自我介绍",
            "节奏",
            "许知白",
            "译者",
            "语气",
            "说句",
            "读书会",
            "读完",
            "读着",
            "这本",
            "这段",
            "那本",
            "那桌",
            "那段",
            "金句",
            "锋利",
            "长篇",
            "陆小满",
            "难怪",
            "靠窗",
            "题外话"
          ]
        },
        {
          "from": "2026-10",
          "to": "2026-11",
          "jaccard": 0.118,
          "shared": 12,
          "fresh": 9,
          "removed": 81,
          "beforeWords": [
            "111",
            "20",
            "21",
            "22",
            "23",
            "24",
            "awsl",
            "xswl",
            "yyds",
            "一个",
            "一秒",
            "七年",
            "三天",
            "上个月",
            "不来",
            "两章",
            "书写",
            "书评",
            "今晚",
            "作者",
            "入秋",
            "八点",
            "写得",
            "别卷",
            "十一点",
            "压力",
            "去年",
            "发呆",
            "发现",
            "叶青梧",
            "同意",
            "后记",
            "周五",
            "在读",
            "地方",
            "场子",
            "大概",
            "天气",
            "太慢",
            "好大",
            "开心",
            "心情",
            "我订",
            "打卡",
            "承认",
            "抄下来",
            "换人",
            "收到",
            "救命",
            "整页",
            "新来",
            "早期",
            "明天",
            "有人",
            "有没有",
            "有点累",
            "朋友",
            "本书",
            "桌上",
            "江宁",
            "电子版",
            "看不懂",
            "看过",
            "真好",
            "真实",
            "真的",
            "短篇",
            "确实",
            "第三卷",
            "第八十七",
            "绝版",
            "老规矩",
            "自我介绍",
            "节奏",
            "许知白",
            "译者",
            "语气",
            "说句",
            "读书会",
            "读完",
            "读着",
            "这本",
            "这段",
            "那本",
            "那桌",
            "那段",
            "金句",
            "锋利",
            "长篇",
            "陆小满",
            "难怪",
            "靠窗",
            "题外话"
          ],
          "afterWords": [
            "25",
            "今晚",
            "会儿",
            "压力",
            "叶青梧",
            "周迟",
            "大概",
            "好大",
            "开心",
            "心情",
            "我来",
            "有人",
            "有点累",
            "本书",
            "来讲",
            "林照",
            "沈砚",
            "温叙",
            "苏未",
            "许知白",
            "陆小满"
          ]
        },
        {
          "from": "2026-11",
          "to": "2026-12",
          "jaccard": 0.032,
          "shared": 3,
          "fresh": 74,
          "removed": 18,
          "beforeWords": [
            "25",
            "今晚",
            "会儿",
            "压力",
            "叶青梧",
            "周迟",
            "大概",
            "好大",
            "开心",
            "心情",
            "我来",
            "有人",
            "有点累",
            "本书",
            "来讲",
            "林照",
            "沈砚",
            "温叙",
            "苏未",
            "许知白",
            "陆小满"
          ],
          "afterWords": [
            "111",
            "awsl",
            "xswl",
            "yyds",
            "一个",
            "一秒",
            "七年",
            "三天",
            "上个月",
            "不来",
            "两章",
            "书写",
            "书评",
            "今晚",
            "作者",
            "入秋",
            "八点",
            "写得",
            "别卷",
            "十一点",
            "去年",
            "发呆",
            "发现",
            "后记",
            "周五",
            "在读",
            "地方",
            "场子",
            "天气",
            "太慢",
            "我订",
            "打卡",
            "承认",
            "抄下来",
            "换人",
            "收到",
            "救命",
            "整页",
            "新来",
            "早期",
            "明天",
            "有人",
            "有没有",
            "朋友",
            "本书",
            "桌上",
            "电子版",
            "看不懂",
            "看过",
            "真好",
            "真实",
            "真的",
            "短篇",
            "确实",
            "第三卷",
            "第八十七",
            "绝版",
            "老规矩",
            "自我介绍",
            "节奏",
            "译者",
            "语气",
            "说句",
            "读书会",
            "读完",
            "读着",
            "这本",
            "这段",
            "那本",
            "那桌",
            "那段",
            "金句",
            "锋利",
            "长篇",
            "难怪",
            "靠窗",
            "题外话"
          ]
        }
      ]
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 8,
        "minN": 2,
        "v": 0.059,
        "d": "2026-11 → 2026-12 留存 6%（2 个词）",
        "x": {
          "months": 8,
          "shared": 2,
          "fresh": 28,
          "removed": 4
        }
      }
    }
  }
}
```

## 071 · topic.linkType · 链接内容类型

本项计算：提取卡片URL和资源URL，按域名子串匹配视频/代码/文章等类别，其他归其他；群级按类计次数，个人取最多类。

共享数据：`resource_facts`；指标：`resource.linkTypes`；指标读数单位：次/比例。

共享公式：卡片与资源 URL 按域名提示分类

配方操作：`topic:linkType`；实参绑定：`{}`。

解读：话题读数保留群级证据及个人对应观察。 边界：词表与先后回应只是规则读数，不代表真实情绪、语义回答或因果。

可调参数：无。

指标实现：[app/measure/metric_resources.py:229](../app/measure/metric_resources.py#L229)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "dist",
    "row": {
      "社交": {
        "v": 1
      }
    },
    "facts": {
      "note": "按域名归类链接内容：共 6 条链接"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 1,
        "d": "代码仓库 1 条（共 2 条链接）",
        "x": {
          "type": "代码仓库",
          "total": 2,
          "kinds": 2
        }
      }
    }
  }
}
```

## 072 · media.hotImage · 全群最热图片

本项计算：遍历kind=image且有MD5的资源，按MD5计发送次数，群级只列重复发送的图并附最常发者；个人取自己发最多的MD5。

共享数据：`resource_facts`；指标：`resource.media`；指标读数单位：次/字节。

共享公式：一次聚合图片身份、发送者、卡片来源、域名、标题、扩展名、逐月体积与个人最大资源

配方操作：`media:hotImage`；实参绑定：`{}`。

解读：重复图片热度和个人最常发送图片。 边界：群级展示至少出现两次的图片，个人保留自己的最常用。

可调参数：无。

指标实现：[app/measure/metric_resources.py:149](../app/measure/metric_resources.py#L149)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "rank",
    "row": {
      "iiiiiiiiiiiiiiiiiiiiiiiiiiiiiiii": {
        "v": 99,
        "x": {
          "label": "图 iiiiiiii…",
          "topSender": "20000004",
          "imageUrl": ""
        }
      }
    },
    "facts": {
      "note": "按 md5 去重：14 张图里 2 张被发过不止一次",
      "total": 2
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 7.0,
        "d": "图 iiiiiiii… · 7 次",
        "x": {
          "md5": "iiiiiiii",
          "distinct": 4
        }
      }
    }
  }
}
```

## 073 · media.space · 空间账单

本项计算：仅资源size>0，按人和类型累加每次发送的字节数；个人v仍是字节，d格式化成KB/MB。多次发送同一资源重复累计。

共享数据：`resource_facts`；指标：`resource.media`；指标读数单位：次/字节。

共享公式：一次聚合图片身份、发送者、卡片来源、域名、标题、扩展名、逐月体积与个人最大资源

配方操作：`media:space`；实参绑定：`{}`。

解读：成员资源体积与全群类型构成。 边界：仅统计导出提供的体积字段。

可调参数：无。

指标实现：[app/measure/metric_resources.py:149](../app/measure/metric_resources.py#L149)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 3977155,
        "d": "3.8 MB"
      }
    },
    "facts": {
      "note": "资源体积合计 54.2 MB（image 28.3 MB、file 14.8 MB、video 11.0 MB、audio 64.0 KB）",
      "total": 14
    }
  }
}
```

## 074 · media.cards · 卡片来源榜

本项计算：只要有card_title或card_url便计卡片，按链接域名映射来源App，不能解析归其他；个人取最多的来源及次数。

共享数据：`resource_facts`；指标：`resource.media`；指标读数单位：次/字节。

共享公式：一次聚合图片身份、发送者、卡片来源、域名、标题、扩展名、逐月体积与个人最大资源

配方操作：`media:cards`；实参绑定：`{}`。

解读：分享卡片按平台分类，个人展示主要分享平台。 边界：平台由域名提示识别，不代表来源应用的精确识别。

可调参数：无。

指标实现：[app/measure/metric_resources.py:149](../app/measure/metric_resources.py#L149)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "rank",
    "row": {
      "book.douban.com": {
        "v": 1,
        "x": {
          "label": "book.douban.com"
        }
      }
    },
    "facts": {
      "note": "按卡片链接的域名归类；解析不出域名的都算「其他」",
      "total": 6
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 1.0,
        "d": "GitHub 1 条卡片",
        "x": {
          "total": 2,
          "app": "GitHub"
        }
      }
    }
  }
}
```

## 075 · media.links · 链接域名谱

本项计算：从card_url及所有资源url解析域名并累加；未遍历普通正文的每个URL，所以不能泛称全部外链；个人取最多域名。

共享数据：`resource_facts`；指标：`resource.media`；指标读数单位：次/字节。

共享公式：一次聚合图片身份、发送者、卡片来源、域名、标题、扩展名、逐月体积与个人最大资源

配方操作：`media:links`；实参绑定：`{}`。

解读：卡片和资源地址的域名分布。 边界：同一消息的多个链接分别计数，不是唯一消息数。

可调参数：无。

指标实现：[app/measure/metric_resources.py:149](../app/measure/metric_resources.py#L149)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "rank",
    "row": {
      "book.douban.com": {
        "v": 1,
        "x": {
          "label": "book.douban.com"
        }
      }
    },
    "facts": {
      "note": "卡片链接与资源 URL 共 6 个域名",
      "total": 6
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 1.0,
        "d": "book.douban.com 1 条链接",
        "x": {
          "total": 2,
          "domain": "book.douban.com",
          "hosts": 2
        }
      }
    }
  }
}
```

## 076 · media.dedup · 图片去重账本

本项计算：image总发送次数−非空MD5种数=重复量，重复率=重复量÷总发送数；缺MD5也会进入总量但不进种数，因此可能高估重复。

共享数据：`resource_facts`；指标：`resource.media`；指标读数单位：次/字节。

共享公式：一次聚合图片身份、发送者、卡片来源、域名、标题、扩展名、逐月体积与个人最大资源

配方操作：`media:dedup`；实参绑定：`{}`。

解读：图片发送次数与 MD5 去重数量对照。 边界：沿用图片总数减已知 MD5 种数口径；缺 MD5 时不能当作真实重复率。

可调参数：无。

指标实现：[app/measure/metric_resources.py:149](../app/measure/metric_resources.py#L149)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "stat",
    "row": {
      ".": {
        "v": 144,
        "x": {
          "ratio": 0.9113924050632911
        }
      }
    },
    "facts": {
      "note": "图片 158 张、按 md5 去重后 14 张"
    },
    "detail": [
      {
        "key": "total",
        "cell": {
          "v": 158,
          "x": {
            "label": "图片总数"
          }
        }
      },
      {
        "key": "unique",
        "cell": {
          "v": 14,
          "x": {
            "label": "去重后"
          }
        }
      },
      {
        "key": "ratio",
        "cell": {
          "v": 0.9114,
          "x": {
            "label": "重复率"
          }
        }
      }
    ]
  }
}
```

## 077 · media.imageCount · 按图片张数

本项计算：按个人bucket.images累计普通图片数（贴纸另计）；附注的资源图片总数可能包含其他image子类型，需区分。

共享数据：`resource_facts`；指标：`resource.media`；指标读数单位：次/字节。

共享公式：一次聚合图片身份、发送者、卡片来源、域名、标题、扩展名、逐月体积与个人最大资源

配方操作：`media:imageCount`；实参绑定：`{}`。

解读：个人普通图片发送量与全群去重概览。 边界：个人普通图片计数和全群 image 资源总数范围不同，保留原口径。

可调参数：无。

指标实现：[app/measure/metric_resources.py:149](../app/measure/metric_resources.py#L149)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 7
      }
    },
    "facts": {
      "note": "全群 158 张图（按 md5 去重后 14 张，见「同一张图被反复发」）",
      "total": 14
    }
  }
}
```

## 078 · media.fileSize · 按单文件体积

本项计算：遍历kind=file且size>0，每人取最大的单文件字节数和名字；不是总文件占用。

共享数据：`resource_facts`；指标：`resource.media`；指标读数单位：次/字节。

共享公式：一次聚合图片身份、发送者、卡片来源、域名、标题、扩展名、逐月体积与个人最大资源

配方操作：`media:fileSize`；实参绑定：`{}`。

解读：每位成员最大文件纪录。 边界：只取 file 类型且提供正数体积的资源。

可调参数：无。

指标实现：[app/measure/metric_resources.py:149](../app/measure/metric_resources.py#L149)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 2097152,
        "d": "2.0 MB",
        "x": {
          "filename": "读书笔记.pdf"
        }
      }
    },
    "facts": {
      "note": "每人取自己发过的最大一个文件（全群最大 12.0 MB）",
      "total": 4
    }
  }
}
```

## 079 · media.spaceTrend · 每月上传体积

本项计算：按消息所属YYYY-MM累计正size资源字节，v=字节÷1024²并保留bytes；个人取自己的最大上传月份。

共享数据：`resource_facts`；指标：`resource.media`；指标读数单位：次/字节。

共享公式：一次聚合图片身份、发送者、卡片来源、域名、标题、扩展名、逐月体积与个人最大资源

配方操作：`media:spaceTrend`；实参绑定：`{}`。

解读：按自然年月累计体积与个人峰值月。 边界：年月不合并，缺资源体积不代表没有分享。

可调参数：无。

指标实现：[app/measure/metric_resources.py:149](../app/measure/metric_resources.py#L149)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "series",
    "row": {
      "2026-05": {
        "v": 5.04,
        "x": {
          "bytes": 5280000
        }
      }
    },
    "facts": {
      "note": "按资源体积合计 54.2 MB"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 2.46,
        "d": "2026-07 · 2.5 MB",
        "x": {
          "month": "2026-07",
          "months": 7
        }
      }
    }
  }
}
```

## 080 · media.fileTypes · 文件类型谱

本项计算：从每个资源filename取扩展名并映射图片/视频/音频/文档/压缩包/代码/其他/无扩展名，按发送次数计数；个人取最高类型。

共享数据：`resource_facts`；指标：`resource.media`；指标读数单位：次/字节。

共享公式：一次聚合图片身份、发送者、卡片来源、域名、标题、扩展名、逐月体积与个人最大资源

配方操作：`media:fileTypes`；实参绑定：`{}`。

解读：资源扩展名分类和个人主要类型。 边界：按文件名推断，不验证实际文件内容。

可调参数：无。

指标实现：[app/measure/metric_resources.py:149](../app/measure/metric_resources.py#L149)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "dist",
    "row": {
      "图片": {
        "v": 159,
        "x": {
          "label": "图片"
        }
      }
    },
    "facts": {
      "extensions": [
        {
          "ext": "amr",
          "count": 2
        },
        {
          "ext": "gif",
          "count": 53
        },
        {
          "ext": "jpg",
          "count": 106
        },
        {
          "ext": "mp4",
          "count": 2
        },
        {
          "ext": "pdf",
          "count": 1
        },
        {
          "ext": "xlsx",
          "count": 1
        },
        {
          "ext": "zip",
          "count": 1
        }
      ],
      "note": "扩展名前六：jpg 106、gif 53、mp4 2、amr 2、pdf 1、xlsx 1"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 10.0,
        "d": "图片 10 个",
        "x": {
          "total": 11,
          "group": "图片",
          "exts": 3
        }
      }
    }
  }
}
```

## 081 · emote.overview · 表情四类账本

本项计算：逐消息统计QQ face、market_face、sticker次数，加正文Unicode有效emoji簇个数，累加四类总量/各类使用人数/份额。一条消息可以贡献多类多次。 各类另保留使用人数与参与人数分母；使用次数、成员渗透率为不同读数。

共享数据：`emote_facts`；指标：`expression.summary`；指标读数单位：次/条。

共享公式：四类互斥出现次数、使用人数、裸发、多表情消息及群级和个人时间分布

配方操作：`expression:emote:overview`；实参绑定：`{}`。

解读：同一表情库存可作排行、情绪分布与个人偏好卡。 边界：情绪来自字形或名称规则，不代表成员真实情绪；未知名称不虚构。

可调参数：无。

指标实现：[app/measure/metric_emotes.py:43](../app/measure/metric_emotes.py#L43)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "stat",
    "row": {
      ".": {
        "v": 784
      }
    },
    "facts": {
      "note": "四类互斥计数，一条消息可以带多个表情"
    },
    "detail": [
      {
        "key": "face",
        "cell": {
          "v": 199,
          "x": {
            "label": "QQ 自带表情",
            "people": 14,
            "share": 0.2538265306122449,
            "participants": 18,
            "penetration": 0.7777777777777778
          }
        }
      },
      {
        "key": "market",
        "cell": {
          "v": 181,
          "x": {
            "label": "商城表情",
            "people": 14,
            "share": 0.2308673469387755,
            "participants": 18,
            "penetration": 0.7777777777777778
          }
        }
      },
      {
        "key": "sticker",
        "cell": {
          "v": 53,
          "x": {
            "label": "表情包",
            "people": 14,
            "share": 0.06760204081632654,
            "participants": 18,
            "penetration": 0.7777777777777778
          }
        }
      }
    ]
  }
}
```

## 082 · emote.count · 按表情总数

本项计算：按人累计QQ表情、商城表情、贴纸次数，加有效Unicode emoji簇个数；v是出现次数，不是含表情消息条数。 个人资料另保留四类计数、合计、不同QQ自带表情种数及Unicode字形种数。

共享数据：`emote_facts`；指标：`expression.summary`；指标读数单位：次/条。

共享公式：四类互斥出现次数、使用人数、裸发、多表情消息及群级和个人时间分布

配方操作：`expression:emote:count`；实参绑定：`{}`。

解读：同一表情库存可作排行、情绪分布与个人偏好卡。 边界：情绪来自字形或名称规则，不代表成员真实情绪；未知名称不虚构。

可调参数：无。

指标实现：[app/measure/metric_emotes.py:43](../app/measure/metric_emotes.py#L43)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 58.0,
        "x": {
          "kinds": {
            "face": 14,
            "market": 12,
            "sticker": 3,
            "emoji": 29
          },
          "total": 58,
          "distinctFace": 5,
          "distinctEmoji": 6
        }
      }
    },
    "facts": {
      "note": "四类合计 784 次（按稳定成员标识统计）",
      "total": 16
    }
  }
}
```

## 083 · emote.byHour · 表情分时

本项计算：将每条消息四类表情出现次数之和按小时累加；个人取最多表情的小时及该小时次数。

共享数据：`emote_facts`；指标：`expression.summary`；指标读数单位：次/条。

共享公式：四类互斥出现次数、使用人数、裸发、多表情消息及群级和个人时间分布

配方操作：`expression:emote:byHour`；实参绑定：`{}`。

解读：同一表情库存可作排行、情绪分布与个人偏好卡。 边界：情绪来自字形或名称规则，不代表成员真实情绪；未知名称不虚构。

可调参数：无。

指标实现：[app/measure/metric_emotes.py:43](../app/measure/metric_emotes.py#L43)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "dist",
    "row": {
      "0": {
        "v": 64,
        "x": {
          "label": "00 点"
        }
      }
    },
    "facts": {
      "note": "四类表情逐次累计；最多的是 08 点（100 次）"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 16.0,
        "d": "20 点 · 16 次",
        "x": {
          "hour": 20,
          "total": 58,
          "buckets": 16
        }
      }
    }
  }
}
```

## 084 · emote.byMonth · 表情分月

本项计算：将四类表情出现次数按YYYY-MM累加；个人取自己最多的月份及次数。

共享数据：`emote_facts`；指标：`expression.summary`；指标读数单位：次/条。

共享公式：四类互斥出现次数、使用人数、裸发、多表情消息及群级和个人时间分布

配方操作：`expression:emote:byMonth`；实参绑定：`{}`。

解读：同一表情库存可作排行、情绪分布与个人偏好卡。 边界：情绪来自字形或名称规则，不代表成员真实情绪；未知名称不虚构。

可调参数：无。

指标实现：[app/measure/metric_emotes.py:43](../app/measure/metric_emotes.py#L43)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "dist",
    "row": {
      "2026-05": {
        "v": 95,
        "x": {
          "label": "2026-05"
        }
      }
    },
    "facts": {
      "note": "四类表情逐次累计；最多的是 2026-06（211 次）"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 22.0,
        "d": "2026-06 · 22 次",
        "x": {
          "month": "2026-06",
          "total": 58,
          "buckets": 8
        }
      }
    }
  }
}
```

## 085 · emote.byWeek · 表情分星期

本项计算：将四类表情出现次数按星期累加；个人取自己最多的星期及次数。

共享数据：`emote_facts`；指标：`expression.summary`；指标读数单位：次/条。

共享公式：四类互斥出现次数、使用人数、裸发、多表情消息及群级和个人时间分布

配方操作：`expression:emote:byWeek`；实参绑定：`{}`。

解读：同一表情库存可作排行、情绪分布与个人偏好卡。 边界：情绪来自字形或名称规则，不代表成员真实情绪；未知名称不虚构。

可调参数：无。

指标实现：[app/measure/metric_emotes.py:43](../app/measure/metric_emotes.py#L43)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "dist",
    "row": {
      "0": {
        "v": 80,
        "x": {
          "label": "周一"
        }
      }
    },
    "facts": {
      "note": "四类表情逐次累计；最多的是 周六（243 次）"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 23.0,
        "d": "周六 · 23 次",
        "x": {
          "weekday": 5,
          "total": 58,
          "buckets": 7
        }
      }
    }
  }
}
```

## 086 · emote.heat · 表情热力

本项计算：将四类表情出现次数按星期×小时组合累计，输出非空热力格；个人取自己的最大格及次数。

共享数据：`emote_facts`；指标：`expression.summary`；指标读数单位：次/条。

共享公式：四类互斥出现次数、使用人数、裸发、多表情消息及群级和个人时间分布

配方操作：`expression:emote:heat`；实参绑定：`{}`。

解读：同一表情库存可作排行、情绪分布与个人偏好卡。 边界：情绪来自字形或名称规则，不代表成员真实情绪；未知名称不虚构。

可调参数：无。

指标实现：[app/measure/metric_emotes.py:43](../app/measure/metric_emotes.py#L43)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "calendar",
    "row": {
      "4:00": {
        "v": 7,
        "x": {
          "x": "周五",
          "y": "00 点"
        }
      }
    },
    "facts": {
      "note": "四类表情逐次累计；最热的一格是 周六 08 点（92 次）"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 11.0,
        "d": "周六 08 点 · 11 次",
        "x": {
          "weekday": 5,
          "hour": 8
        }
      }
    }
  }
}
```

## 087 · emote.ribbon · 表情逐日丝带

本项计算：在报告日范围逐日累计四类表情次数，空日补0；个人取自己最高日次数，不是自动输出个人全趋势。

共享数据：`emote_facts`；指标：`expression.summary`；指标读数单位：次/条。

共享公式：四类互斥出现次数、使用人数、裸发、多表情消息及群级和个人时间分布

配方操作：`expression:emote:ribbon`；实参绑定：`{}`。

解读：同一表情库存可作排行、情绪分布与个人偏好卡。 边界：情绪来自字形或名称规则，不代表成员真实情绪；未知名称不虚构。

可调参数：无。

指标实现：[app/measure/metric_emotes.py:43](../app/measure/metric_emotes.py#L43)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "series",
    "row": {
      "2026-05-01": {
        "v": 4
      }
    },
    "facts": {
      "note": "219 天里共 784 次表情（四类逐次累计）"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 11.0,
        "d": "2026-06-13 · 11 次",
        "x": {
          "day": 20617,
          "days": 35
        }
      }
    }
  }
}
```

## 088 · face.count · 按自带表情次数

本项计算：按发送者累计QQ自带face元素个数，不混入商城表情和Unicode符号。

共享数据：`emote_facts`；指标：`expression.inventory`；指标读数单位：次/比特。

共享公式：命名字形计数与Unicode16.0示意分组，不推断人的情绪

配方操作：`expression:face:count`；实参绑定：`{"kind": "face"}`。

解读：同一表情库存可作排行、情绪分布与个人偏好卡。 边界：情绪来自字形或名称规则，不代表成员真实情绪；未知名称不虚构。

可调参数：无。

指标实现：[app/measure/metric_emotes.py:19](../app/measure/metric_emotes.py#L19)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 14.0
      }
    },
    "facts": {
      "note": "全群 199 次 QQ 自带表情，5 种",
      "total": 14
    }
  }
}
```

## 089 · face.top · 最常用自带表情

本项计算：QQ face按可用标识/名称归一后计出现次数，附使用者等；个人取自己最常用的一个表情。

共享数据：`emote_facts`；指标：`expression.inventory`；指标读数单位：次/比特。

共享公式：命名字形计数与Unicode16.0示意分组，不推断人的情绪

配方操作：`expression:face:top`；实参绑定：`{"kind": "face"}`。

解读：同一表情库存可作排行、情绪分布与个人偏好卡。 边界：情绪来自字形或名称规则，不代表成员真实情绪；未知名称不虚构。

可调参数：无。

指标实现：[app/measure/metric_emotes.py:19](../app/measure/metric_emotes.py#L19)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "rank",
    "row": {
      "微笑": {
        "v": 48,
        "x": {
          "label": "/微笑",
          "users": 14
        }
      }
    },
    "facts": {
      "note": "共 5 种自带表情、199 次",
      "total": 5
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 4,
        "d": "/捂脸",
        "x": {
          "label": "捂脸",
          "distinct": 5
        }
      }
    }
  }
}
```

## 090 · market.count · 按商城表情次数

本项计算：按人累计market_face元素次数，与QQ自带face分开。

共享数据：`emote_facts`；指标：`expression.summary`；指标读数单位：次/条。

共享公式：四类互斥出现次数、使用人数、裸发、多表情消息及群级和个人时间分布

配方操作：`expression:market:count`；实参绑定：`{}`。

解读：同一表情库存可作排行、情绪分布与个人偏好卡。 边界：情绪来自字形或名称规则，不代表成员真实情绪；未知名称不虚构。

可调参数：无。

指标实现：[app/measure/metric_emotes.py:43](../app/measure/metric_emotes.py#L43)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 12.0
      }
    },
    "facts": {
      "note": "全群 181 次商城表情，6 种、来自 3 个表情包",
      "total": 14
    }
  }
}
```

## 091 · pack.count · 按表情包发送次数

本项计算：仅消息含sticker且资源kind=image、subtype=sticker、有MD5时形成事件，按人计发送次数；缺MD5的贴纸不在本项中。

共享数据：`resource_facts`；指标：`resource.stickers`；指标读数单位：次。

共享公式：按图片 MD5 识别表情包，累计发送次数、成员库存、首次时间、逐月发送与资源体积

配方操作：`sticker:count`；实参绑定：`{}`。

解读：按人累计发送次数，可与库存卡组合呈现。 边界：每次资源出现计一次，不等同于含表情包消息数。

可调参数：无。

指标实现：[app/measure/metric_resources.py:61](../app/measure/metric_resources.py#L61)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 3
      }
    },
    "facts": {
      "note": "全群 53 次表情包，7 张不同的图",
      "total": 14
    }
  }
}
```

## 092 · pack.inventory · 全群表情包库存

本项计算：从有效贴纸事件按MD5去重：v为不同图数，detail含总发送次数、使用者数、被发过两次以上种数。

共享数据：`resource_facts`；指标：`resource.stickers`；指标读数单位：次。

共享公式：按图片 MD5 识别表情包，累计发送次数、成员库存、首次时间、逐月发送与资源体积

配方操作：`sticker:inventory`；实参绑定：`{}`。

解读：全群发送次数、不同图片、使用人数和复用图片概览。 边界：按 MD5 去重，缺少标识的图片不计入库存。

可调参数：无。

指标实现：[app/measure/metric_resources.py:61](../app/measure/metric_resources.py#L61)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "stat",
    "row": {
      ".": {
        "v": 7
      }
    },
    "facts": {
      "note": "全群一共发过 53 次、14 人用过；去重按图片 md5"
    },
    "detail": [
      {
        "key": "sent",
        "cell": {
          "v": 53,
          "x": {
            "label": "发送次数",
            "ok": true
          }
        }
      },
      {
        "key": "distinct",
        "cell": {
          "v": 7,
          "x": {
            "label": "不同图片",
            "ok": true
          }
        }
      },
      {
        "key": "people",
        "cell": {
          "v": 14,
          "x": {
            "label": "用过的人",
            "ok": true
          }
        }
      }
    ]
  }
}
```

## 093 · pack.people · 每人库存

本项计算：每位成员使用过的不同贴纸MD5种数；不等于用户收藏夹里有多少图。

共享数据：`resource_facts`；指标：`resource.stickers`；指标读数单位：次。

共享公式：按图片 MD5 识别表情包，累计发送次数、成员库存、首次时间、逐月发送与资源体积

配方操作：`sticker:people`；实参绑定：`{}`。

解读：每位成员使用过的不同图片数，可与发送次数对照。 边界：仅观察到的使用库存，不代表设备收藏。

可调参数：无。

指标实现：[app/measure/metric_resources.py:61](../app/measure/metric_resources.py#L61)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 3
      }
    },
    "facts": {
      "note": "14 人用过表情包；最多 3 张、中位 1 张、11 人只有 1 张",
      "total": 14
    }
  }
}
```

## 094 · pack.top · 最热表情包

本项计算：优先MD5、缺失时用完整URL识别自定义贴纸，不按可能重名的文件名合图；附可用导出图片地址。 完整MD5作为资源身份；个人保留前10候选供交付按去重预算选用。群级附范围内首次/末次观测及最早使用者，不声称原创或真实首发。

共享数据：`resource_facts`；指标：`resource.stickers`；指标读数单位：次。

共享公式：按图片 MD5 识别表情包，累计发送次数、成员库存、首次时间、逐月发送与资源体积

配方操作：`sticker:top`；实参绑定：`{}`。

解读：优先MD5、缺失时用完整URL识别自定义贴纸，不按可能重名的文件名合图；附可用导出图片地址。 边界：图片链接来自导出，可能失效；没有链接时不能凭 MD5 还原图片。

可调参数：无。

指标实现：[app/measure/metric_resources.py:61](../app/measure/metric_resources.py#L61)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "rank",
    "row": {
      "ssssssssssssssssssssssssssssssss": {
        "v": 47,
        "x": {
          "label": "ssssssss",
          "users": 14,
          "members": [
            "20000001",
            "20000002",
            "20000003",
            "20000004",
            "20000005",
            "20000006",
            "20000007",
            "20000008",
            "20000009",
            "20000010",
            "20000011",
            "20000012",
            "20000013",
            "20000014"
          ],
          "bytes": 80000,
          "first_ts": 1778241995929,
          "last_ts": 1792069107674,
          "first_pid": "20000010",
          "imageUrl": ""
        }
      }
    },
    "facts": {
      "note": "点开图片查看使用记录；首次和末次仅指本次报告范围内观测，不能代表真实首发。",
      "total": 7
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "v": 1,
        "n": 3,
        "x": {
          "md5": "ssssssssssssssssssssssssssssssss",
          "top": [
            {
              "md5": "solo0xxxxxxxxxxxxxxxxxxxxxxxxxxx",
              "count": 1
            },
            {
              "md5": "solo3xxxxxxxxxxxxxxxxxxxxxxxxxxx",
              "count": 1
            },
            {
              "md5": "ssssssssssssssssssssssssssssssss",
              "count": 1
            }
          ],
          "distinct": 3,
          "total": 3,
          "imageUrl": ""
        }
      }
    }
  }
}
```

## 095 · pack.solo · 独占表情包

本项计算：每张贴纸MD5只由一个成员用过时归给该成员，按人累计这类图的种数；不证明原创。

共享数据：`resource_facts`；指标：`resource.stickers`；指标读数单位：次。

共享公式：按图片 MD5 识别表情包，累计发送次数、成员库存、首次时间、逐月发送与资源体积

配方操作：`sticker:solo`；实参绑定：`{}`。

解读：只被一名成员使用的图片库存。 边界：所选报告范围内独占，不推断图片来源或版权。

可调参数：无。

指标实现：[app/measure/metric_resources.py:61](../app/measure/metric_resources.py#L61)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 2
      }
    },
    "facts": {
      "note": "全群 7 张里有 6 张（85.7%）只有一个人用过",
      "total": 3
    }
  }
}
```

## 096 · pack.spread · 表情包先后使用

本项计算：每张图按时间排序，从首次发送找第一位不同成员的首次跟用，≤30天才保留；按首发→跟用成员对统计图数及延迟中位数。

共享数据：`resource_facts`；指标：`resource.stickerSpread`；指标读数单位：张。

共享公式：每张表情包首次发送后，首位不同成员在时限内跟用计一次传播；保留来源、跟用者与时延

配方操作：`sticker-spread`；实参绑定：`{"max_hours": 720}`。

解读：传播搭档和个人带动记录共用每张图的首位跟用事件。 边界：观察到的先后使用不能证明真实传播或因果关系。

可调参数：无。

指标实现：[app/measure/metric_resources.py:108](../app/measure/metric_resources.py#L108)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "pairs",
    "row": {
      "sha256:e08766db92803e3f4f5916015e6fc7bbfaff153185f944247731e5bc4858c3ce": {
        "v": 1,
        "x": {
          "a": "20000010",
          "b": "20000008",
          "hours": 23.73,
          "samplesHours": [
            23.729174444444446
          ]
        }
      }
    },
    "facts": {
      "note": "口径：同一张表情包，报告内最早观测使用者之后 30 天内第二人使用（不证明传播）；1 张出现先后使用，中位 23.7 小时"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 0.0
      }
    }
  }
}
```

## 097 · pack.density · 表情包密度

本项计算：个人有效MD5贴纸发送次数÷个人总消息条数，达到最少消息门槛；分子是贴纸次数，未必严格等于含贴纸消息数。

共享数据：`resource_facts`；指标：`resource.stickers`；指标读数单位：次。

共享公式：按图片 MD5 识别表情包，累计发送次数、成员库存、首次时间、逐月发送与资源体积

配方操作：`sticker:density`；实参绑定：`{}`。

解读：个人表情包出现次数与消息条数对照。 边界：一条消息可以出现多张表情包，比例可能超过 100%。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metric_resources.py:61](../app/measure/metric_resources.py#L61)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 21,
        "v": 0.010067114093959731,
        "d": "1.0%"
      }
    },
    "facts": {
      "note": "分母是该人全部消息条数；14 人发过表情包，中位 1.5%、最高 3.1%",
      "total": 14
    }
  }
}
```

## 098 · pack.favorite · 个人最爱一张

本项计算：每人按贴纸MD5计数，取频率最大的一张及次数；附种类数等，不是跨群收藏偏好。

共享数据：`resource_facts`；指标：`resource.stickers`；指标读数单位：次。

共享公式：按图片 MD5 识别表情包，累计发送次数、成员库存、首次时间、逐月发送与资源体积

配方操作：`sticker:favorite`；实参绑定：`{}`。

解读：个人反复使用的那张图片和展示门槛。 边界：门槛只决定默认展示，不改变已计算的次数。

可调参数：`threshold.pack.favorite_min`。

指标实现：[app/measure/metric_resources.py:61](../app/measure/metric_resources.py#L61)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 1,
        "x": {
          "md5": "ssssssssssssssssssssssssssssssss",
          "total": 3,
          "eligible": false,
          "imageUrl": ""
        }
      }
    },
    "facts": {
      "note": "每人取自己发得最多的那一张；默认展示至少 3 次的记录"
    }
  }
}
```

## 099 · pack.timeline · 表情包月趋势

本项计算：逐YYYY-MM统计贴纸发送次数及首次观测新MD5等信息；个人取最多发送的月份。

共享数据：`resource_facts`；指标：`resource.stickers`；指标读数单位：次。

共享公式：按图片 MD5 识别表情包，累计发送次数、成员库存、首次时间、逐月发送与资源体积

配方操作：`sticker:timeline`；实参绑定：`{}`。

解读：每月发送次数与全群首次出现的图片数。 边界：个人新增指本人用过且全群首次出现于该月的图片。

可调参数：无。

指标实现：[app/measure/metric_resources.py:61](../app/measure/metric_resources.py#L61)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "series",
    "row": {
      "2026-05": {
        "v": 12,
        "x": {
          "new": 1
        }
      }
    },
    "facts": {
      "note": "按月统计发送次数与全群首次出现的表情包张数"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 1.0,
        "d": "2026-08 · 1 次（当月全群新增中用过 0 张）",
        "x": {
          "month": 202608,
          "months": 3,
          "total": 3,
          "groupNew": 0
        }
      }
    }
  }
}
```

## 100 · pack.space · 表情包体积

本项计算：主v为每次贴纸发送的声明size之和；每个MD5取最大正size，detail列有size的去重图种数、发送总体积、去重总体积、单图size中位/最大/最小。无size不补估；没有个人投影。

共享数据：`resource_facts`；指标：`resource.stickers`；指标读数单位：次。

共享公式：按图片 MD5 识别表情包，累计发送次数、成员库存、首次时间、逐月发送与资源体积

配方操作：`sticker:space`；实参绑定：`{}`。

解读：累计发送体积与去重库存体积对照。 边界：缺少体积的图片不计入体积分布，不代表零字节。

可调参数：无。

指标实现：[app/measure/metric_resources.py:61](../app/measure/metric_resources.py#L61)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "stat",
    "row": {
      ".": {
        "v": 4120015
      }
    },
    "facts": {
      "note": "发出去的表情包合计 3.9 MB（去重后 429.7 KB）；单张中位 58.6 KB、最小 58.6 KB"
    },
    "detail": [
      {
        "key": "distinct",
        "cell": {
          "v": 7,
          "x": {
            "label": "去重张数",
            "ok": true
          }
        }
      },
      {
        "key": "sent",
        "cell": {
          "v": 4120015,
          "x": {
            "label": "发送总体积",
            "ok": true
          }
        }
      },
      {
        "key": "unique",
        "cell": {
          "v": 440015,
          "x": {
            "label": "去重总体积",
            "ok": true
          }
        }
      }
    ]
  }
}
```

## 101 · emoji.count · 按 emoji 个数

本项计算：对正文Unicode emoji分簇并按规则归一，剔除不支持的黑白符号/旗帜等，按人累计有效簇个数，非码点数。

共享数据：`emote_facts`；指标：`expression.inventory`；指标读数单位：次/比特。

共享公式：命名字形计数与Unicode16.0示意分组，不推断人的情绪

配方操作：`expression:emoji:count`；实参绑定：`{"kind": "emoji"}`。

解读：同一表情库存可作排行、情绪分布与个人偏好卡。 边界：情绪来自字形或名称规则，不代表成员真实情绪；未知名称不虚构。

可调参数：无。

指标实现：[app/measure/metric_emotes.py:19](../app/measure/metric_emotes.py#L19)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 29
      }
    },
    "facts": {
      "note": "全群 351 个 emoji 字形，6 种",
      "total": 16
    }
  }
}
```

## 102 · emoji.top · 最常用 emoji

本项计算：对有效Unicode emoji簇归一后计频，附不同使用者；个人取自己最多的字形与次数。

共享数据：`emote_facts`；指标：`expression.inventory`；指标读数单位：次/比特。

共享公式：命名字形计数与Unicode16.0示意分组，不推断人的情绪

配方操作：`expression:emoji:top`；实参绑定：`{"kind": "emoji"}`。

解读：同一表情库存可作排行、情绪分布与个人偏好卡。 边界：情绪来自字形或名称规则，不代表成员真实情绪；未知名称不虚构。

可调参数：无。

指标实现：[app/measure/metric_emotes.py:19](../app/measure/metric_emotes.py#L19)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "rank",
    "row": {
      "😂": {
        "v": 150,
        "x": {
          "label": "😂",
          "users": 16,
          "members": [
            "20000004",
            "20000003",
            "20000006",
            "20000008",
            "20000002",
            "20000014"
          ]
        }
      }
    },
    "facts": {
      "note": "全群共 6 种 emoji",
      "total": 6
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 9,
        "d": "🎉",
        "x": {
          "glyph": "🎉",
          "distinct": 6,
          "total": 29
        }
      }
    }
  }
}
```

## 103 · emoji.mood · Emoji 字形分类

本项计算：查Unicode Emoji16.0官方示意字形分组，未收录字形单列；不再由自建哭笑词表推测人的情绪。

共享数据：`emote_facts`；指标：`expression.inventory`；指标读数单位：次/比特。

共享公式：命名字形计数与Unicode16.0示意分组，不推断人的情绪

配方操作：`expression:emoji:mood`；实参绑定：`{"kind": "emoji"}`。

解读：同一表情库存可作排行、情绪分布与个人偏好卡。 边界：情绪来自字形或名称规则，不代表成员真实情绪；未知名称不虚构。

可调参数：无。

指标实现：[app/measure/metric_emotes.py:19](../app/measure/metric_emotes.py#L19)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "dist",
    "row": {
      "面部与情感符号": {
        "v": 169,
        "x": {
          "x": "面部与情感符号"
        }
      }
    },
    "facts": {
      "note": "共 351 次 emoji；按 Unicode Emoji 16.0 字形分组，不据此推断成员情绪"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 13,
        "d": "面部与情感符号",
        "x": {
          "cat": "面部与情感符号",
          "total": 29
        }
      }
    }
  }
}
```

## 104 · meme.hot · 梗榜

本项计算：长梗通道先清URL/长ASCII，再归一正文（NFKC、去emoji/标点、小写、去部分尾词），从整句和相邻多token串产候选。统计次数n、人数U、跨度h、出现天数D、整句/句尾份额与凝固度；评分=log2(1+n)×log2(1+U)×[1+log2(1+h)/4+log2(1+D)/4]×固定度²，再做子串抑制及模板/接龙/通用短语/梗/长尾规则分类。本项仅保留梗/通用短语，群级v是次数（不是评分）；个人原正文子串匹配取最常候选的消息命中数，同时提供命中最多的八个候选及各自消息命中数。 短候选也是统一候选输入；共享质量筛选并按原文去重，取消独立短梗产品项。

共享数据：`meme_facts`；指标：`culture.memes`；指标读数单位：次/段。

共享公式：完整候选的个人逐消息命中次数、最常用候选和判定类别命中种数

配方操作：`culture:hot`；实参绑定：`{}`。

解读：长梗通道先清URL/长ASCII，再归一正文（NFKC、去emoji/标点、小写、去部分尾词），从整句和相邻多token串产候选。统计次数n、人数U、跨度h、出现天数D、整句/句尾份额与凝固度；评分=log2(1+n)×log2(1+U)×[1+log2(1+h)/4+log2(1+D)/4]×固定度²，再做子串抑制及模板/接龙/通用短语/梗/长尾规则分类。本项仅保留梗/通用短语，群级v是次数（不是评分）；个人原正文子串匹配取最常候选的消息命中数。 边界：命中数表示包含该候选的消息数；候选挖掘受阈值与语料影响，不保证它是群体认可的梗。

可调参数：`analyze.use_stopwords`、`segment.user_dict_paths`、`analyze.extra_words`、`segment.use_hmm`、`segment.max_token_length`、`analyze.meme_min_count`、`analyze.meme_min_len`、`memes.max_len`、`memes.max_tokens`、`analyze.meme_min_cjk_ratio`、`memes.doc_cap`、`memes.fixedness_min`、`memes.cohesion_min`、`memes.cohesion_full`、`memes.meme_cohesion_min`、`memes.meme_min_senders`、`memes.burst_gap_h`、`memes.burst_share_max`、`memes.burst_dur_max_h`、`memes.burst_nb_max`、`memes.meme_burst_share_max`、`memes.meme_burst_nb_max`、`memes.persona_min_clusters`、`memes.persona_min_senders`、`memes.persona_min_len`、`memes.persona_penalty`、`memes.copy_len`、`memes.copy_overlap`、`memes.pure_text_only`、`memes.slots_top`、`words.pmi_threshold`、`words.entropy_threshold`、`words.new_word_min_freq`、`words.merge_min_freq`、`words.merge_min_prob`、`words.merge_max_len`、`words.max_ngram`、`words.enable_merge`、`analyze.top_words`、`words.min_word_len`、`words.max_word_len`、`words.min_freq`、`words.single_min_solo_ratio`、`words.single_min_solo_count`、`collapse.window_seconds`、`collapse.max_skipped`、`collapse.min_count`、`collapse.min_chars`、`collapse.max_chars`、`analyze.collapse_repeats`、`shortmeme.min_freq`、`shortmeme.min_occ`、`shortmeme.min_senders`、`shortmeme.min_frame_share`、`shortmeme.max_link_ratio`、`shortmeme.max_span_tokens`。

指标实现：[app/measure/metric_culture.py:8](../app/measure/metric_culture.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "rank",
    "row": {
      "这个译者换人了语气完全不一样": {
        "v": 84,
        "x": {
          "label": "这个译者换人了语气完全不一样",
          "text": "这个译者换人了语气完全不一样",
          "count": 84,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 5224.415,
          "days": 55,
          "top_share": 0.011904761904761904,
          "self_ratio": 0.994922969187675,
          "end_ratio": 1.0,
          "cohesion": 26.898677021378333,
          "fixedness": 1.0,
          "bursts": 56,
          "burst_share": 0.17857142857142858,
          "burst_duration_h": 4.588888888888889,
          "score": 145.1291221908133,
          "source": "A1",
          "first_ts": 1777638926000,
          "last_ts": 1796446820000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "程一鸣",
              "count": 1
            },
            {
              "word": "苏未",
              "count": 1
            },
            {
              "word": "江宁",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": []
        }
      }
    },
    "facts": {
      "total": 129,
      "verdicts": [
        {
          "label": "接龙",
          "count": 28
        },
        {
          "label": "梗",
          "count": 124
        },
        {
          "label": "通用短语",
          "count": 5
        }
      ],
      "note": "共 157 条候选，其中「梗」与「通用短语」129 条"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 28.0,
        "d": "不",
        "x": {
          "text": "不",
          "candidates": 129,
          "top": [
            {
              "text": "不",
              "count": 28
            },
            {
              "text": "好",
              "count": 28
            },
            {
              "text": "真",
              "count": 25
            },
            {
              "text": "这本",
              "count": 25
            },
            {
              "text": "绝版书",
              "count": 24
            },
            {
              "text": "段",
              "count": 21
            },
            {
              "text": "人",
              "count": 20
            },
            {
              "text": "看",
              "count": 18
            }
          ]
        }
      }
    }
  }
}
```

## 105 · meme.repeat · 复读榜

本项计算：正文去所有空白并casefold，按相同键追踪；相邻同文间隔≤window_seconds、夹杂消息≤max_skipped且长度合格便延续事件，条数达到min_event_count保留，不要求必须多人。群级v为段长度，x含去重参与者/起头者/时间；个人v为自己起头的合格段数。

共享数据：`repeat_facts`；指标：`repeat.summary`；指标读数单位：次/段。

共享公式：完整复读事件、首发段数与被跟随次数

配方操作：`culture:repeat`；实参绑定：`{}`。

解读：正文去所有空白并casefold，按相同键追踪；相邻同文间隔≤window_seconds、夹杂消息≤max_skipped且长度合格便延续事件，条数达到min_event_count保留，不要求必须多人。群级v为段长度，x含去重参与者/起头者/时间；个人v为自己起头的合格段数。 边界：命中数表示包含该候选的消息数；候选挖掘受阈值与语料影响，不保证它是群体认可的梗。

可调参数：`repeat.window_seconds`、`repeat.max_skipped`、`repeat.min_chars`、`repeat.max_chars`、`repeat.min_event_count`。

指标实现：[app/measure/metric_culture.py:56](../app/measure/metric_culture.py#L56)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "rank",
    "row": {
      "sha256:dc0ef59f574c3cfceca51fb2cdfca7d47746f88b018a8b0ae3f10d8c8ee9ddb3": {
        "v": 120,
        "x": {
          "members": [
            "20000004",
            "20000005",
            "20000006",
            "20000007",
            "20000008",
            "20000009",
            "20000010",
            "20000011",
            "20000012",
            "20000001",
            "20000002",
            "20000003"
          ],
          "senders": 12,
          "initiator": "20000004",
          "ts": 1786206000000,
          "durationSeconds": 50820.0,
          "label": "我觉得是这样"
        }
      }
    },
    "facts": {
      "note": "共 20 段复读事件（窗口内相同文本连续出现达到所设门槛）",
      "total": 20
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 7.0,
        "d": "起头 7 段；本人接着复读 19 次",
        "x": {
          "segments": 7,
          "followed": 19
        }
      }
    }
  }
}
```

## 106 · meme.numeric · 纯数字串

本项计算：正则[0-9]{2,}提取连续数字串，累计出现次数occ及整条正文只含该串的次数；裸发率=裸发次数÷occ，按min_occ/min_bare_ratio筛选。群级v=occ；个人原文子串匹配取最多候选的消息命中数，可能含更长数字串的子串，不自动证明是梗。

共享数据：`numeric_facts`；指标：`culture.numeric`；指标读数单位：次/段。

共享公式：数字串候选的个人逐消息命中次数

配方操作：`culture:numeric`；实参绑定：`{}`。

解读：正则[0-9]{2,}提取连续数字串，累计出现次数occ及整条正文只含该串的次数；裸发率=裸发次数÷occ，按min_occ/min_bare_ratio筛选。群级v=occ；个人原文子串匹配取最多候选的消息命中数，可能含更长数字串的子串，不自动证明是梗。 边界：命中数表示包含该候选的消息数；候选挖掘受阈值与语料影响，不保证它是群体认可的梗。

可调参数：`numeric.min_occ`、`analyze.numeric_min_bare_ratio`。

指标实现：[app/measure/metric_culture.py:8](../app/measure/metric_culture.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "rank",
    "row": {
      "111": {
        "v": 67,
        "x": {
          "label": "111",
          "samples": [
            "111",
            "同意 111",
            "111🔥"
          ],
          "senders": 16,
          "bareRatio": 0.925
        }
      }
    },
    "facts": {
      "total": 1,
      "note": "共 1 个数字串（出现 ≥10 次），裸发率越高越像梗"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 5.0,
        "d": "111",
        "x": {
          "text": "111",
          "candidates": 1
        }
      }
    }
  }
}
```

## 107 · meme.verdicts · 五类判定

本项计算：将所有长梗候选按梗/接龙/模板/通用短语/长尾等判定计种数；个人v为命中候选最多类别的候选种数，不是该类词总出现次数。

共享数据：`meme_facts`；指标：`culture.memes`；指标读数单位：次/段。

共享公式：完整候选的个人逐消息命中次数、最常用候选和判定类别命中种数

配方操作：`culture:verdicts`；实参绑定：`{}`。

解读：将所有长梗候选按梗/接龙/模板/通用短语/长尾等判定计种数；个人v为命中候选最多类别的候选种数，不是该类词总出现次数。 边界：命中数表示包含该候选的消息数；候选挖掘受阈值与语料影响，不保证它是群体认可的梗。

可调参数：`analyze.use_stopwords`、`segment.user_dict_paths`、`analyze.extra_words`、`segment.use_hmm`、`segment.max_token_length`、`analyze.meme_min_count`、`analyze.meme_min_len`、`memes.max_len`、`memes.max_tokens`、`analyze.meme_min_cjk_ratio`、`memes.doc_cap`、`memes.fixedness_min`、`memes.cohesion_min`、`memes.cohesion_full`、`memes.meme_cohesion_min`、`memes.meme_min_senders`、`memes.burst_gap_h`、`memes.burst_share_max`、`memes.burst_dur_max_h`、`memes.burst_nb_max`、`memes.meme_burst_share_max`、`memes.meme_burst_nb_max`、`memes.persona_min_clusters`、`memes.persona_min_senders`、`memes.persona_min_len`、`memes.persona_penalty`、`memes.copy_len`、`memes.copy_overlap`、`memes.pure_text_only`、`memes.slots_top`、`words.pmi_threshold`、`words.entropy_threshold`、`words.new_word_min_freq`、`words.merge_min_freq`、`words.merge_min_prob`、`words.merge_max_len`、`words.max_ngram`、`words.enable_merge`、`analyze.top_words`、`words.min_word_len`、`words.max_word_len`、`words.min_freq`、`words.single_min_solo_ratio`、`words.single_min_solo_count`、`collapse.window_seconds`、`collapse.max_skipped`、`collapse.min_count`、`collapse.min_chars`、`collapse.max_chars`、`analyze.collapse_repeats`、`shortmeme.min_freq`、`shortmeme.min_occ`、`shortmeme.min_senders`、`shortmeme.min_frame_share`、`shortmeme.max_link_ratio`、`shortmeme.max_span_tokens`。

指标实现：[app/measure/metric_culture.py:8](../app/measure/metric_culture.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "dist",
    "row": {
      "梗": {
        "v": 124,
        "x": {
          "label": "梗"
        }
      }
    },
    "facts": {
      "note": "共 157 条候选参与判定"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 103.0,
        "d": "「梗」103 条",
        "x": {
          "verdict": "梗",
          "verdicts": 3,
          "total": 124
        }
      }
    }
  }
}
```

## 108 · meme.stats · 梗统计

本项计算：直接输出挖掘器stats中的文档数、候选数、保留/抑制等计数；用于诊断，没有独立群行为公式。

共享数据：`meme_facts`；指标：`culture.memes`；指标读数单位：次/段。

共享公式：完整候选的个人逐消息命中次数、最常用候选和判定类别命中种数

配方操作：`culture:stats`；实参绑定：`{}`。

解读：直接输出挖掘器stats中的文档数、候选数、保留/抑制等计数；用于诊断，没有独立群行为公式。 边界：命中数表示包含该候选的消息数；候选挖掘受阈值与语料影响，不保证它是群体认可的梗。

可调参数：`analyze.use_stopwords`、`segment.user_dict_paths`、`analyze.extra_words`、`segment.use_hmm`、`segment.max_token_length`、`analyze.meme_min_count`、`analyze.meme_min_len`、`memes.max_len`、`memes.max_tokens`、`analyze.meme_min_cjk_ratio`、`memes.doc_cap`、`memes.fixedness_min`、`memes.cohesion_min`、`memes.cohesion_full`、`memes.meme_cohesion_min`、`memes.meme_min_senders`、`memes.burst_gap_h`、`memes.burst_share_max`、`memes.burst_dur_max_h`、`memes.burst_nb_max`、`memes.meme_burst_share_max`、`memes.meme_burst_nb_max`、`memes.persona_min_clusters`、`memes.persona_min_senders`、`memes.persona_min_len`、`memes.persona_penalty`、`memes.copy_len`、`memes.copy_overlap`、`memes.pure_text_only`、`memes.slots_top`、`words.pmi_threshold`、`words.entropy_threshold`、`words.new_word_min_freq`、`words.merge_min_freq`、`words.merge_min_prob`、`words.merge_max_len`、`words.max_ngram`、`words.enable_merge`、`analyze.top_words`、`words.min_word_len`、`words.max_word_len`、`words.min_freq`、`words.single_min_solo_ratio`、`words.single_min_solo_count`、`collapse.window_seconds`、`collapse.max_skipped`、`collapse.min_count`、`collapse.min_chars`、`collapse.max_chars`、`analyze.collapse_repeats`、`shortmeme.min_freq`、`shortmeme.min_occ`、`shortmeme.min_senders`、`shortmeme.min_frame_share`、`shortmeme.max_link_ratio`、`shortmeme.max_span_tokens`。

指标实现：[app/measure/metric_culture.py:8](../app/measure/metric_culture.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "meta",
    "facts": {
      "note": "两阶段挖梗：相同输入与参数的预处理结果可以复用",
      "allCandidates": [
        {
          "text": "这个译者换人了语气完全不一样",
          "count": 84,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 5224.415,
          "days": 55,
          "top_share": 0.011904761904761904,
          "self_ratio": 0.994922969187675,
          "end_ratio": 1.0,
          "cohesion": 26.898677021378333,
          "fixedness": 1.0,
          "bursts": 56,
          "burst_share": 0.17857142857142858,
          "burst_duration_h": 4.588888888888889,
          "score": 145.1291221908133,
          "source": "A1",
          "first_ts": 1777638926000,
          "last_ts": 1796446820000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "程一鸣",
              "count": 1
            },
            {
              "word": "苏未",
              "count": 1
            },
            {
              "word": "江宁",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "这段我要念给你听",
          "count": 76,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 5194.514683611111,
          "days": 51,
          "top_share": 0.013157894736842105,
          "self_ratio": 0.9921052631578946,
          "end_ratio": 1.0,
          "cohesion": 24.15476470073981,
          "fixedness": 1.0,
          "bursts": 50,
          "burst_share": 0.21052631578947367,
          "burst_duration_h": 4.916666666666667,
          "score": 141.1624203724233,
          "source": "A1",
          "first_ts": 1777730947139,
          "last_ts": 1796431200000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "林照",
              "count": 1
            },
            {
              "word": "闻笛",
              "count": 1
            },
            {
              "word": "周迟",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "说句题外话最近天气真的一秒入秋",
          "count": 76,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 5200.598416944445,
          "days": 49,
          "top_share": 0.013157894736842105,
          "self_ratio": 0.990970072239422,
          "end_ratio": 1.0,
          "cohesion": 28.198445930303194,
          "fixedness": 1.0,
          "bursts": 50,
          "burst_share": 0.21052631578947367,
          "burst_duration_h": 4.916666666666667,
          "score": 140.81088183294187,
          "source": "A1",
          "first_ts": 1777706645699,
          "last_ts": 1796428800000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "闻笛",
              "count": 2
            },
            {
              "word": "顾长风",
              "count": 1
            },
            {
              "word": "陆小满",
              "count": 1
            },
            {
              "word": "温叙",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "有人看过他早期的短篇吗比长篇锋利得多",
          "count": 71,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 5184.049320555556,
          "days": 46,
          "top_share": 0.014084507042253521,
          "self_ratio": 1.0,
          "end_ratio": 1.0,
          "cohesion": 48.89261035015236,
          "fixedness": 1.0,
          "bursts": 49,
          "burst_share": 0.22535211267605634,
          "burst_duration_h": 4.916666666666667,
          "score": 138.0426608624546,
          "source": "A1",
          "first_ts": 1777781822446,
          "last_ts": 1796444400000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "今晚八点老地方读书会来不来",
          "count": 70,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 4901.899666944444,
          "days": 45,
          "top_share": 0.014285714285714285,
          "self_ratio": 1.0,
          "end_ratio": 1.0,
          "cohesion": 28.724437119819807,
          "fixedness": 1.0,
          "bursts": 47,
          "burst_share": 0.22857142857142856,
          "burst_duration_h": 4.916666666666667,
          "score": 136.88895439051197,
          "source": "A1",
          "first_ts": 1778798761199,
          "last_ts": 1796445600000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "有没有人跟我一样读着读着就开始发呆",
          "count": 67,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 5123.113295833334,
          "days": 46,
          "top_share": 0.014925373134328358,
          "self_ratio": 0.9984289080911233,
          "end_ratio": 1.0,
          "cohesion": 42.70879693388711,
          "fixedness": 1.0,
          "bursts": 46,
          "burst_share": 0.23880597014925373,
          "burst_duration_h": 4.916666666666667,
          "score": 136.09160189473454,
          "source": "A1",
          "first_ts": 1777986792135,
          "last_ts": 1796430000000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "周迟",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "我先睡了明天聊",
          "count": 68,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 5222.095878055556,
          "days": 40,
          "top_share": 0.014705882352941176,
          "self_ratio": 0.9901960784313727,
          "end_ratio": 1.0,
          "cohesion": 15.359537289614819,
          "fixedness": 1.0,
          "bursts": 41,
          "burst_share": 0.23529411764705882,
          "burst_duration_h": 4.916666666666667,
          "score": 135.50483357053793,
          "source": "A1",
          "first_ts": 1777642454839,
          "last_ts": 1796442000000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "沈砚",
              "count": 1
            },
            {
              "word": "周迟",
              "count": 1
            },
            {
              "word": "江宁",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "这本书第三卷的节奏太慢了我看了三天还没走出去",
          "count": 65,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 5204.622204722222,
          "days": 46,
          "top_share": 0.015384615384615385,
          "self_ratio": 1.0,
          "end_ratio": 1.0,
          "cohesion": 51.48996480764654,
          "fixedness": 1.0,
          "bursts": 47,
          "burst_share": 0.24615384615384617,
          "burst_duration_h": 4.916666666666667,
          "score": 135.26938491734276,
          "source": "A1",
          "first_ts": 1777706560063,
          "last_ts": 1796443200000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "别卷了十一点了都睡",
          "count": 64,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 5238.525489166666,
          "days": 44,
          "top_share": 0.015625,
          "self_ratio": 0.9932528409090908,
          "end_ratio": 1.0,
          "cohesion": 16.797132643135168,
          "fixedness": 1.0,
          "bursts": 45,
          "burst_share": 0.25,
          "burst_duration_h": 4.916666666666667,
          "score": 134.44800834513495,
          "source": "A1",
          "first_ts": 1777566508239,
          "last_ts": 1796425200000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "顾长风",
              "count": 1
            },
            {
              "word": "江宁",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "谁有那本绝版的电子版求一个",
          "count": 66,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 5244.685833333333,
          "days": 37,
          "top_share": 0.015151515151515152,
          "self_ratio": 1.0,
          "end_ratio": 1.0,
          "cohesion": 31.432758461555025,
          "fixedness": 1.0,
          "bursts": 42,
          "burst_share": 0.24242424242424243,
          "burst_duration_h": 4.916666666666667,
          "score": 133.92255816213375,
          "source": "A1",
          "first_ts": 1777566231000,
          "last_ts": 1796447100000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "我先把上个月欠的书评补了",
          "count": 62,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 5223.358372777778,
          "days": 40,
          "top_share": 0.016129032258064516,
          "self_ratio": 0.996774193548387,
          "end_ratio": 1.0,
          "cohesion": 28.749680016234485,
          "fixedness": 1.0,
          "bursts": 40,
          "burst_share": 0.25806451612903225,
          "burst_duration_h": 4.916666666666667,
          "score": 132.59557792923962,
          "source": "A1",
          "first_ts": 1777642709858,
          "last_ts": 1796446800000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "许知白",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "这本书我吹爆",
          "count": 63,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 5153.294611944444,
          "days": 37,
          "top_share": 0.015873015873015872,
          "self_ratio": 0.9867724867724867,
          "end_ratio": 1.0,
          "cohesion": 12.943320329439342,
          "fixedness": 1.0,
          "bursts": 40,
          "burst_share": 0.25396825396825395,
          "burst_duration_h": 4.916666666666667,
          "score": 132.30802564237416,
          "source": "A1",
          "first_ts": 1777895179397,
          "last_ts": 1796447040000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "同意",
              "count": 2
            },
            {
              "word": "陆小满",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "我承认我看不懂最后两章",
          "count": 61,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 5199.994722222223,
          "days": 39,
          "top_share": 0.01639344262295082,
          "self_ratio": 0.9964871194379391,
          "end_ratio": 1.0,
          "cohesion": 17.89861994429647,
          "fixedness": 1.0,
          "bursts": 44,
          "burst_share": 0.26229508196721313,
          "burst_duration_h": 4.916666666666667,
          "score": 131.82741489668257,
          "source": "A1",
          "first_ts": 1777706419000,
          "last_ts": 1796426400000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "许知白",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "突然想起来去年这个时候我们也在读这本",
          "count": 59,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 5240.572249444444,
          "days": 38,
          "top_share": 0.01694915254237288,
          "self_ratio": 0.9983050847457627,
          "end_ratio": 1.0,
          "cohesion": 42.70318964161757,
          "fixedness": 1.0,
          "bursts": 42,
          "burst_share": 0.2711864406779661,
          "burst_duration_h": 4.916666666666667,
          "score": 130.62725889327345,
          "source": "A1",
          "first_ts": 1777566339902,
          "last_ts": 1796432400000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "苏未",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "新来的朋友先做个自我介绍",
          "count": 60,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 5192.548286944444,
          "days": 36,
          "top_share": 0.016666666666666666,
          "self_ratio": 0.9966666666666666,
          "end_ratio": 1.0,
          "cohesion": 23.770125912402726,
          "fixedness": 1.0,
          "bursts": 40,
          "burst_share": 0.26666666666666666,
          "burst_duration_h": 4.916666666666667,
          "score": 130.61385643122023,
          "source": "A1",
          "first_ts": 1777730826167,
          "last_ts": 1796424000000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "程一鸣",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "周五的场子我订了老规矩靠窗那桌",
          "count": 58,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 5216.802936111111,
          "days": 38,
          "top_share": 0.017241379310344827,
          "self_ratio": 0.9959432048681541,
          "end_ratio": 1.0,
          "cohesion": 29.549769196744073,
          "fixedness": 1.0,
          "bursts": 36,
          "burst_share": 0.27586206896551724,
          "burst_duration_h": 4.916666666666667,
          "score": 130.05162239213834,
          "source": "A1",
          "first_ts": 1777642309430,
          "last_ts": 1796422800000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "闻笛",
              "count": 1
            },
            {
              "word": "沈砚",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": [
            {
              "text": "周五的场子",
              "n": 62,
              "senders": 16
            }
          ]
        },
        {
          "text": "第八十七页那段写得真好抄下来贴在桌上后来发现整页都是金句根本抄不完",
          "count": 58,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 5016.288538055555,
          "days": 36,
          "top_share": 0.017241379310344827,
          "self_ratio": 0.9985632183908046,
          "end_ratio": 1.0,
          "cohesion": 86.38767134289643,
          "fixedness": 1.0,
          "bursts": 37,
          "burst_share": 0.27586206896551724,
          "burst_duration_h": 4.916666666666667,
          "score": 129.25522872362848,
          "source": "A1",
          "first_ts": 1778388441263,
          "last_ts": 1796447080000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "顾长风",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "作者在后记里说这本书写了七年难怪",
          "count": 56,
          "senders": 16,
          "verdict": "梗",
          "span_hours": 5148.332247777777,
          "days": 36,
          "top_share": 0.017857142857142856,
          "self_ratio": 0.9960317460317459,
          "end_ratio": 1.0,
          "cohesion": 39.66652378897458,
          "fixedness": 1.0,
          "bursts": 36,
          "burst_share": 0.2857142857142857,
          "burst_duration_h": 4.916666666666667,
          "score": 128.3854215838374,
          "source": "A1",
          "first_ts": 1777893603908,
          "last_ts": 1796427600000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "林照",
              "count": 1
            },
            {
              "word": "秦望",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "今天心情很开心真好",
          "count": 30,
          "senders": 6,
          "verdict": "梗",
          "span_hours": 3480.0,
          "days": 30,
          "top_share": 0.03333333333333333,
          "self_ratio": 1.0,
          "end_ratio": 1.0,
          "cohesion": 29.334504036015304,
          "fixedness": 1.0,
          "bursts": 30,
          "burst_share": 0.03333333333333333,
          "burst_duration_h": 0.0,
          "score": 72.04261102767452,
          "source": "A1",
          "first_ts": 1781092800000,
          "last_ts": 1793620800000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "有点累压力好大",
          "count": 30,
          "senders": 6,
          "verdict": "梗",
          "span_hours": 3480.0,
          "days": 30,
          "top_share": 0.03333333333333333,
          "self_ratio": 1.0,
          "end_ratio": 1.0,
          "cohesion": 12.106222672919126,
          "fixedness": 1.0,
          "bursts": 30,
          "burst_share": 0.03333333333333333,
          "burst_duration_h": 0.0,
          "score": 72.04261102767452,
          "source": "A1",
          "first_ts": 1781092860000,
          "last_ts": 1793620860000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "章讲什么吗",
          "count": 25,
          "senders": 6,
          "verdict": "梗",
          "span_hours": 3456.0,
          "days": 25,
          "top_share": 0.04,
          "self_ratio": 0.3419047619047618,
          "end_ratio": 1.0,
          "cohesion": 15.799438064292305,
          "fixedness": 1.0,
          "bursts": 25,
          "burst_share": 0.04,
          "burst_duration_h": 0.0,
          "score": 67.4824918558781,
          "source": "A2",
          "first_ts": 1781092800000,
          "last_ts": 1793534400000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "道这本书第1",
              "count": 1
            },
            {
              "word": "道这本书第2",
              "count": 1
            },
            {
              "word": "道这本书第3",
              "count": 1
            },
            {
              "word": "道这本书第4",
              "count": 1
            },
            {
              "word": "道这本书第5",
              "count": 1
            },
            {
              "word": "道这本书第6",
              "count": 1
            },
            {
              "word": "道这本书第7",
              "count": 1
            },
            {
              "word": "道这本书第8",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "个问题这段怎么理解",
          "count": 120,
          "senders": 12,
          "verdict": "接龙",
          "span_hours": 13.883333333333333,
          "days": 1,
          "top_share": 0.008333333333333333,
          "self_ratio": 0.7450174825174827,
          "end_ratio": 1.0,
          "cohesion": 18.267060272888198,
          "fixedness": 1.0,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 13.883333333333333,
          "score": 56.938312652097345,
          "source": "A2",
          "first_ts": 1786204800000,
          "last_ts": 1786254780000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "第1",
              "count": 1
            },
            {
              "word": "第2",
              "count": 1
            },
            {
              "word": "第3",
              "count": 1
            },
            {
              "word": "第4",
              "count": 1
            },
            {
              "word": "第5",
              "count": 1
            },
            {
              "word": "第6",
              "count": 1
            },
            {
              "word": "第7",
              "count": 1
            },
            {
              "word": "第8",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": [
            {
              "text": "问题这段怎么理解",
              "n": 120,
              "senders": 12
            },
            {
              "text": "这段怎么理解",
              "n": 120,
              "senders": 12
            },
            {
              "text": "段怎么理解",
              "n": 120,
              "senders": 12
            },
            {
              "text": "个问题这段怎么",
              "n": 120,
              "senders": 12
            },
            {
              "text": "问题这段怎么",
              "n": 120,
              "senders": 12
            },
            {
              "text": "个问题这段",
              "n": 120,
              "senders": 12
            }
          ]
        },
        {
          "text": "我觉得是这样",
          "count": 120,
          "senders": 12,
          "verdict": "接龙",
          "span_hours": 14.116666666666667,
          "days": 1,
          "top_share": 0.008333333333333333,
          "self_ratio": 1.0,
          "end_ratio": 1.0,
          "cohesion": 8.1882656842483,
          "fixedness": 0.7617666052655188,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 14.116666666666667,
          "score": 33.12399687071225,
          "source": "A1",
          "first_ts": 1786206000000,
          "last_ts": 1786256820000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "条自言自语没人理我",
          "count": 110,
          "senders": 1,
          "verdict": "接龙",
          "span_hours": 327.0,
          "days": 14,
          "top_share": 0.00909090909090909,
          "self_ratio": 0.7498092816274635,
          "end_ratio": 1.0,
          "cohesion": 13.158030287929755,
          "fixedness": 1.0,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 327.0,
          "score": 27.62684671508005,
          "source": "A2",
          "first_ts": 1780157100000,
          "last_ts": 1781334300000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "第1",
              "count": 1
            },
            {
              "word": "第2",
              "count": 1
            },
            {
              "word": "第3",
              "count": 1
            },
            {
              "word": "第4",
              "count": 1
            },
            {
              "word": "第5",
              "count": 1
            },
            {
              "word": "第6",
              "count": 1
            },
            {
              "word": "第7",
              "count": 1
            },
            {
              "word": "第8",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": [
            {
              "text": "自言自语没人理我",
              "n": 110,
              "senders": 1
            },
            {
              "text": "条自言自语没人理",
              "n": 110,
              "senders": 1
            },
            {
              "text": "自言自语没人理",
              "n": 110,
              "senders": 1
            },
            {
              "text": "条自言自语没",
              "n": 110,
              "senders": 1
            },
            {
              "text": "条自言自语",
              "n": 110,
              "senders": 1
            },
            {
              "text": "自言自语没",
              "n": 110,
              "senders": 1
            }
          ]
        },
        {
          "text": "有人知道这本书第",
          "count": 25,
          "senders": 6,
          "verdict": "通用短语",
          "span_hours": 3456.0,
          "days": 25,
          "top_share": 0.04,
          "self_ratio": 0.547047619047619,
          "end_ratio": 0.0,
          "cohesion": 13.53207360154312,
          "fixedness": 0.547047619047619,
          "bursts": 25,
          "burst_share": 0.04,
          "burst_duration_h": 0.0,
          "score": 20.194884575207443,
          "source": "A2",
          "first_ts": 1781092800000,
          "last_ts": 1793534400000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [
            {
              "word": "1章讲什么吗",
              "count": 1
            },
            {
              "word": "2章讲什么吗",
              "count": 1
            },
            {
              "word": "3章讲什么吗",
              "count": 1
            },
            {
              "word": "4章讲什么吗",
              "count": 1
            },
            {
              "word": "5章讲什么吗",
              "count": 1
            },
            {
              "word": "6章讲什么吗",
              "count": 1
            },
            {
              "word": "7章讲什么吗",
              "count": 1
            },
            {
              "word": "8章讲什么吗",
              "count": 1
            }
          ],
          "contains": [
            {
              "text": "有人知道这本书",
              "n": 25,
              "senders": 6
            },
            {
              "text": "知道这本书第",
              "n": 25,
              "senders": 6
            },
            {
              "text": "有人知道这",
              "n": 25,
              "senders": 6
            },
            {
              "text": "知道这本书",
              "n": 25,
              "senders": 6
            }
          ]
        },
        {
          "text": "读绝版书成吗",
          "count": 15,
          "senders": 5,
          "verdict": "接龙",
          "span_hours": 2.8,
          "days": 1,
          "top_share": 0.06666666666666667,
          "self_ratio": 0.75,
          "end_ratio": 1.0,
          "cohesion": 11.612130984621755,
          "fixedness": 0.9757581865388597,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.8,
          "score": 17.045945885392154,
          "source": "A2",
          "first_ts": 1783612980000,
          "last_ts": 1783623060000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "建议",
              "count": 5
            },
            {
              "word": "最好",
              "count": 5
            },
            {
              "word": "干脆",
              "count": 5
            }
          ],
          "right_slots": [],
          "contains": [
            {
              "text": "绝版书成吗",
              "n": 15,
              "senders": 5
            },
            {
              "text": "读绝版书成",
              "n": 15,
              "senders": 5
            }
          ]
        },
        {
          "text": "读绝版书可以吗",
          "count": 15,
          "senders": 5,
          "verdict": "接龙",
          "span_hours": 2.8,
          "days": 1,
          "top_share": 0.06666666666666667,
          "self_ratio": 0.777777777777778,
          "end_ratio": 1.0,
          "cohesion": 11.349096578787961,
          "fixedness": 0.9593185361742476,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.8,
          "score": 16.476401645924476,
          "source": "A2",
          "first_ts": 1783613250000,
          "last_ts": 1783623330000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "觉得",
              "count": 5
            },
            {
              "word": "要不",
              "count": 5
            },
            {
              "word": "或许",
              "count": 5
            }
          ],
          "right_slots": [],
          "contains": [
            {
              "text": "绝版书可以吗",
              "n": 15,
              "senders": 5
            },
            {
              "text": "读绝版书可以",
              "n": 15,
              "senders": 5
            },
            {
              "text": "绝版书可以",
              "n": 15,
              "senders": 5
            }
          ]
        },
        {
          "text": "我也这么觉得",
          "count": 16,
          "senders": 4,
          "verdict": "接龙",
          "span_hours": 8.25,
          "days": 1,
          "top_share": 0.0625,
          "self_ratio": 1.0,
          "end_ratio": 1.0,
          "cohesion": 9.588803613832027,
          "fixedness": 0.8493002258645017,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 8.25,
          "score": 14.050096658341086,
          "source": "A1",
          "first_ts": 1793982165000,
          "last_ts": 1794011865000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "叶青梧说说",
          "count": 32,
          "senders": 4,
          "verdict": "接龙",
          "span_hours": 8.433333333333334,
          "days": 1,
          "top_share": 0.03125,
          "self_ratio": 1.0,
          "end_ratio": 1.0,
          "cohesion": 8.209829716448224,
          "fixedness": 0.763114357278014,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 8.433333333333334,
          "score": 14.047096727666451,
          "source": "A1",
          "first_ts": 1793980800000,
          "last_ts": 1794011160000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "大概是说第",
          "count": 19,
          "senders": 6,
          "verdict": "通用短语",
          "span_hours": 3456.0,
          "days": 19,
          "top_share": 0.05263157894736842,
          "self_ratio": 0.52046783625731,
          "end_ratio": 0.0,
          "cohesion": 10.252852235284204,
          "fixedness": 0.46363444771209583,
          "bursts": 19,
          "burst_share": 0.05263157894736842,
          "burst_duration_h": 0.0,
          "score": 13.090918502867327,
          "source": "A2",
          "first_ts": 1781092890000,
          "last_ts": 1793534490000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [
            {
              "word": "1章的事",
              "count": 1
            },
            {
              "word": "2章的事",
              "count": 1
            },
            {
              "word": "3章的事",
              "count": 1
            },
            {
              "word": "5章的事",
              "count": 1
            },
            {
              "word": "6章的事",
              "count": 1
            },
            {
              "word": "7章的事",
              "count": 1
            },
            {
              "word": "9章的事",
              "count": 1
            },
            {
              "word": "10章的事",
              "count": 1
            }
          ],
          "contains": []
        },
        {
          "text": "换了个名片",
          "count": 30,
          "senders": 1,
          "verdict": "接龙",
          "span_hours": 23.2,
          "days": 2,
          "top_share": 0.03333333333333333,
          "self_ratio": 1.0,
          "end_ratio": 1.0,
          "cohesion": 11.250441060859021,
          "fixedness": 0.9531525663036888,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 23.2,
          "score": 11.456891232698398,
          "source": "A1",
          "first_ts": 1781265600000,
          "last_ts": 1781349120000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "那就读绝版书",
          "count": 10,
          "senders": 5,
          "verdict": "接龙",
          "span_hours": 2.7,
          "days": 1,
          "top_share": 0.1,
          "self_ratio": 0.8333333333333334,
          "end_ratio": 0.5,
          "cohesion": 11.691185173640282,
          "fixedness": 0.8172492277937647,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.7,
          "score": 10.284217420122976,
          "source": "A2",
          "first_ts": 1783613070000,
          "last_ts": 1783622790000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [
            {
              "word": "怎么样",
              "count": 5
            }
          ],
          "contains": [
            {
              "text": "就读绝版书",
              "n": 10,
              "senders": 5
            }
          ]
        },
        {
          "text": "读绝版书好了",
          "count": 15,
          "senders": 5,
          "verdict": "接龙",
          "span_hours": 2.8,
          "days": 1,
          "top_share": 0.06666666666666667,
          "self_ratio": 0.75,
          "end_ratio": 1.0,
          "cohesion": 7.787433163518518,
          "fixedness": 0.7367145727199074,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.8,
          "score": 9.717067491733964,
          "source": "A2",
          "first_ts": 1783612890000,
          "last_ts": 1783622970000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "要不",
              "count": 5
            },
            {
              "word": "或许",
              "count": 5
            },
            {
              "word": "觉得",
              "count": 5
            }
          ],
          "right_slots": [],
          "contains": [
            {
              "text": "绝版书好了",
              "n": 15,
              "senders": 5
            },
            {
              "text": "读绝版书好",
              "n": 15,
              "senders": 5
            }
          ]
        },
        {
          "text": "读绝版书怎么样",
          "count": 15,
          "senders": 5,
          "verdict": "接龙",
          "span_hours": 2.8,
          "days": 1,
          "top_share": 0.06666666666666667,
          "self_ratio": 0.777777777777778,
          "end_ratio": 1.0,
          "cohesion": 7.6294089760535915,
          "fixedness": 0.7268380610033495,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.8,
          "score": 9.458276814618241,
          "source": "A2",
          "first_ts": 1783613430000,
          "last_ts": 1783623510000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "还是",
              "count": 5
            },
            {
              "word": "那就",
              "count": 5
            },
            {
              "word": "准备",
              "count": 5
            }
          ],
          "right_slots": [],
          "contains": [
            {
              "text": "绝版书怎么样",
              "n": 15,
              "senders": 5
            }
          ]
        },
        {
          "text": "读绝版书行不行",
          "count": 15,
          "senders": 5,
          "verdict": "接龙",
          "span_hours": 2.8,
          "days": 1,
          "top_share": 0.06666666666666667,
          "self_ratio": 0.777777777777778,
          "end_ratio": 1.0,
          "cohesion": 7.6294089760535915,
          "fixedness": 0.7268380610033495,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.8,
          "score": 9.458276814618241,
          "source": "A2",
          "first_ts": 1783613160000,
          "last_ts": 1783623240000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "咱们",
              "count": 5
            },
            {
              "word": "我想",
              "count": 5
            },
            {
              "word": "不如",
              "count": 5
            }
          ],
          "right_slots": [],
          "contains": [
            {
              "text": "绝版书行不行",
              "n": 15,
              "senders": 5
            }
          ]
        },
        {
          "text": "我先看会儿书",
          "count": 16,
          "senders": 1,
          "verdict": "接龙",
          "span_hours": 8.25,
          "days": 1,
          "top_share": 0.0625,
          "self_ratio": 1.0,
          "end_ratio": 1.0,
          "cohesion": 16.210859253484223,
          "fixedness": 1.0,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 8.25,
          "score": 8.388958894746466,
          "source": "A1",
          "first_ts": 1793982120000,
          "last_ts": 1794011820000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "想读绝版书",
          "count": 10,
          "senders": 5,
          "verdict": "接龙",
          "span_hours": 2.7,
          "days": 1,
          "top_share": 0.1,
          "self_ratio": 0.6944444444444444,
          "end_ratio": 0.5,
          "cohesion": 12.0,
          "fixedness": 0.6944444444444444,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.7,
          "score": 7.425697057790698,
          "source": "A2",
          "first_ts": 1783612800000,
          "last_ts": 1783622520000,
          "copypasta": false,
          "left_slots": [
            {
              "word": "我",
              "count": 10
            }
          ],
          "right_slots": [
            {
              "word": "行不行",
              "count": 5
            }
          ],
          "contains": []
        },
        {
          "text": "干脆读绝版书",
          "count": 10,
          "senders": 5,
          "verdict": "接龙",
          "span_hours": 2.7,
          "days": 1,
          "top_share": 0.1,
          "self_ratio": 0.875,
          "end_ratio": 0.5,
          "cohesion": 7.6294089760535915,
          "fixedness": 0.6359833033779307,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.7,
          "score": 6.228072221860262,
          "source": "A2",
          "first_ts": 1783613340000,
          "last_ts": 1783623060000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [
            {
              "word": "成吗",
              "count": 5
            }
          ],
          "contains": []
        },
        {
          "text": "建议读绝版书",
          "count": 10,
          "senders": 5,
          "verdict": "接龙",
          "span_hours": 2.7,
          "days": 1,
          "top_share": 0.1,
          "self_ratio": 0.875,
          "end_ratio": 0.5,
          "cohesion": 7.6294089760535915,
          "fixedness": 0.6359833033779307,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.7,
          "score": 6.228072221860262,
          "source": "A2",
          "first_ts": 1783612980000,
          "last_ts": 1783622700000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [
            {
              "word": "成吗",
              "count": 5
            }
          ],
          "contains": []
        },
        {
          "text": "最好读绝版书",
          "count": 10,
          "senders": 5,
          "verdict": "接龙",
          "span_hours": 2.7,
          "days": 1,
          "top_share": 0.1,
          "self_ratio": 0.875,
          "end_ratio": 0.5,
          "cohesion": 7.6294089760535915,
          "fixedness": 0.6359833033779307,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.7,
          "score": 6.228072221860262,
          "source": "A2",
          "first_ts": 1783613700000,
          "last_ts": 1783623420000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [
            {
              "word": "成吗",
              "count": 5
            }
          ],
          "contains": []
        },
        {
          "text": "不如读绝版书",
          "count": 10,
          "senders": 5,
          "verdict": "接龙",
          "span_hours": 2.7,
          "days": 1,
          "top_share": 0.1,
          "self_ratio": 0.8333333333333334,
          "end_ratio": 0.5,
          "cohesion": 7.6294089760535915,
          "fixedness": 0.6056983841694579,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.7,
          "score": 5.649045099192982,
          "source": "A2",
          "first_ts": 1783613520000,
          "last_ts": 1783623240000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [
            {
              "word": "行不行",
              "count": 5
            }
          ],
          "contains": []
        },
        {
          "text": "准备读绝版书",
          "count": 10,
          "senders": 5,
          "verdict": "接龙",
          "span_hours": 2.7,
          "days": 1,
          "top_share": 0.1,
          "self_ratio": 0.8333333333333334,
          "end_ratio": 0.5,
          "cohesion": 7.6294089760535915,
          "fixedness": 0.6056983841694579,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.7,
          "score": 5.649045099192982,
          "source": "A2",
          "first_ts": 1783613790000,
          "last_ts": 1783623510000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [
            {
              "word": "怎么样",
              "count": 5
            }
          ],
          "contains": []
        },
        {
          "text": "咱们读绝版书",
          "count": 10,
          "senders": 5,
          "verdict": "接龙",
          "span_hours": 2.7,
          "days": 1,
          "top_share": 0.1,
          "self_ratio": 0.8333333333333334,
          "end_ratio": 0.5,
          "cohesion": 7.6294089760535915,
          "fixedness": 0.6056983841694579,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.7,
          "score": 5.649045099192982,
          "source": "A2",
          "first_ts": 1783613160000,
          "last_ts": 1783622880000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [
            {
              "word": "行不行",
              "count": 5
            }
          ],
          "contains": []
        },
        {
          "text": "还是读绝版书",
          "count": 10,
          "senders": 5,
          "verdict": "接龙",
          "span_hours": 2.7,
          "days": 1,
          "top_share": 0.1,
          "self_ratio": 0.8333333333333334,
          "end_ratio": 0.5,
          "cohesion": 7.491905452303656,
          "fixedness": 0.5985367423074821,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.7,
          "score": 5.516248760324079,
          "source": "A2",
          "first_ts": 1783613430000,
          "last_ts": 1783623150000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [
            {
              "word": "怎么样",
              "count": 5
            }
          ],
          "contains": []
        },
        {
          "text": "许知白你觉得",
          "count": 6,
          "senders": 1,
          "verdict": "接龙",
          "span_hours": 2.5,
          "days": 1,
          "top_share": 0.16666666666666666,
          "self_ratio": 1.0,
          "end_ratio": 1.0,
          "cohesion": 14.809968731784474,
          "fixedness": 1.0,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.5,
          "score": 4.777665336657868,
          "source": "A1",
          "first_ts": 1794672900000,
          "last_ts": 1794681900000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "要不读绝版书",
          "count": 10,
          "senders": 5,
          "verdict": "通用短语",
          "span_hours": 2.7,
          "days": 1,
          "top_share": 0.1,
          "self_ratio": 0.7083333333333334,
          "end_ratio": 0.0,
          "cohesion": 8.570169772678915,
          "fixedness": 0.5564918909779728,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.7,
          "score": 4.768479197830038,
          "source": "A2",
          "first_ts": 1783612890000,
          "last_ts": 1783622610000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [
            {
              "word": "好了",
              "count": 5
            },
            {
              "word": "可以吗",
              "count": 5
            }
          ],
          "contains": [
            {
              "text": "不读绝版书",
              "n": 10,
              "senders": 5
            }
          ]
        },
        {
          "text": "或许读绝版书",
          "count": 10,
          "senders": 5,
          "verdict": "通用短语",
          "span_hours": 2.7,
          "days": 1,
          "top_share": 0.1,
          "self_ratio": 0.7083333333333334,
          "end_ratio": 0.0,
          "cohesion": 7.6294089760535915,
          "fixedness": 0.5148436265440393,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.7,
          "score": 4.08143508416693,
          "source": "A2",
          "first_ts": 1783613610000,
          "last_ts": 1783623330000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [
            {
              "word": "好了",
              "count": 5
            },
            {
              "word": "可以吗",
              "count": 5
            }
          ],
          "contains": []
        },
        {
          "text": "沈砚你觉得",
          "count": 6,
          "senders": 1,
          "verdict": "接龙",
          "span_hours": 2.5,
          "days": 1,
          "top_share": 0.16666666666666666,
          "self_ratio": 1.0,
          "end_ratio": 1.0,
          "cohesion": 7.189816802601018,
          "fixedness": 0.6993635501625637,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.5,
          "score": 2.33680090818601,
          "source": "A1",
          "first_ts": 1794672000000,
          "last_ts": 1794681000000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "苏未你觉得",
          "count": 6,
          "senders": 1,
          "verdict": "接龙",
          "span_hours": 2.5,
          "days": 1,
          "top_share": 0.16666666666666666,
          "self_ratio": 1.0,
          "end_ratio": 1.0,
          "cohesion": 7.189816802601018,
          "fixedness": 0.6993635501625637,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.5,
          "score": 2.33680090818601,
          "source": "A1",
          "first_ts": 1794673500000,
          "last_ts": 1794682500000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "周迟你觉得",
          "count": 6,
          "senders": 1,
          "verdict": "接龙",
          "span_hours": 2.5,
          "days": 1,
          "top_share": 0.16666666666666666,
          "self_ratio": 1.0,
          "end_ratio": 1.0,
          "cohesion": 7.019891801158706,
          "fixedness": 0.6887432375724192,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.5,
          "score": 2.2663679542793234,
          "source": "A1",
          "first_ts": 1794672600000,
          "last_ts": 1794681600000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "林照你觉得",
          "count": 6,
          "senders": 1,
          "verdict": "接龙",
          "span_hours": 2.5,
          "days": 1,
          "top_share": 0.16666666666666666,
          "self_ratio": 1.0,
          "end_ratio": 1.0,
          "cohesion": 7.019891801158706,
          "fixedness": 0.6887432375724192,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.5,
          "score": 2.2663679542793234,
          "source": "A1",
          "first_ts": 1794672300000,
          "last_ts": 1794681300000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "陆小满你觉得",
          "count": 6,
          "senders": 1,
          "verdict": "接龙",
          "span_hours": 2.5,
          "days": 1,
          "top_share": 0.16666666666666666,
          "self_ratio": 1.0,
          "end_ratio": 1.0,
          "cohesion": 6.730385183963721,
          "fixedness": 0.6706490739977325,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.5,
          "score": 2.148851400617507,
          "source": "A1",
          "first_ts": 1794673200000,
          "last_ts": 1794682200000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "刷屏测试第",
          "count": 9,
          "senders": 1,
          "verdict": "接龙",
          "span_hours": 0.017777777777777778,
          "days": 1,
          "top_share": 0.1111111111111111,
          "self_ratio": 0.7142857142857143,
          "end_ratio": 0.0,
          "cohesion": 10.585171936018162,
          "fixedness": 0.6511237471436679,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 0.017777777777777778,
          "score": 1.769415772172511,
          "source": "A2",
          "first_ts": 1781092800000,
          "last_ts": 1781092864000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [
            {
              "word": "1条",
              "count": 1
            },
            {
              "word": "2条",
              "count": 1
            },
            {
              "word": "3条",
              "count": 1
            },
            {
              "word": "4条",
              "count": 1
            },
            {
              "word": "5条",
              "count": 1
            },
            {
              "word": "6条",
              "count": 1
            },
            {
              "word": "7条",
              "count": 1
            },
            {
              "word": "8条",
              "count": 1
            }
          ],
          "contains": []
        },
        {
          "text": "觉得读绝版书",
          "count": 10,
          "senders": 5,
          "verdict": "通用短语",
          "span_hours": 2.7,
          "days": 1,
          "top_share": 0.1,
          "self_ratio": 0.7083333333333334,
          "end_ratio": 0.0,
          "cohesion": 3.4435424307422573,
          "fixedness": 0.0,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.7,
          "score": 0.0,
          "source": "A2",
          "first_ts": 1783613250000,
          "last_ts": 1783622970000,
          "copypasta": false,
          "left_slots": [],
          "right_slots": [
            {
              "word": "可以吗",
              "count": 5
            },
            {
              "word": "好了",
              "count": 5
            }
          ],
          "contains": []
        },
        {
          "text": "没",
          "count": 175,
          "senders": 17,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "不",
          "count": 146,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "睡",
          "count": 133,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "好",
          "count": 131,
          "senders": 17,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "都",
          "count": 126,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "段",
          "count": 120,
          "senders": 12,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "理解",
          "count": 120,
          "senders": 12,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "绝版书",
          "count": 120,
          "senders": 5,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "这本",
          "count": 115,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "有人",
          "count": 103,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "译者换人",
          "count": 86,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "还",
          "count": 85,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "语气",
          "count": 84,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "收到",
          "count": 81,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "看",
          "count": 81,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "说句题外话",
          "count": 80,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "确实",
          "count": 78,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "念",
          "count": 77,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "这段",
          "count": 77,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "天气真的",
          "count": 76,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "听",
          "count": 76,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "一秒入秋",
          "count": 76,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "读完",
          "count": 76,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "人",
          "count": 76,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "今晚八点",
          "count": 74,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "地方",
          "count": 74,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "读书会",
          "count": 74,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "有人看过",
          "count": 73,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "笑",
          "count": 73,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "死",
          "count": 73,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "一个",
          "count": 73,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "早期短篇",
          "count": 71,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "长篇锋利",
          "count": 71,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "想",
          "count": 71,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "老",
          "count": 70,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "不来",
          "count": 70,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "有没有",
          "count": 69,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "那本",
          "count": 69,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "走",
          "count": 69,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "明天",
          "count": 68,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "聊",
          "count": 68,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "打卡",
          "count": 68,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "读着",
          "count": 67,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "发呆",
          "count": 67,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "救命",
          "count": 67,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "求",
          "count": 66,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "绝版电子版",
          "count": 66,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "本书第三卷",
          "count": 66,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "三天",
          "count": 65,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "节奏太慢",
          "count": 65,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "上个月",
          "count": 65,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "十一点",
          "count": 64,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "别卷",
          "count": 64,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "吹",
          "count": 63,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "朋友",
          "count": 63,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "爆",
          "count": 63,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "新来",
          "count": 63,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "书评",
          "count": 62,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "欠",
          "count": 62,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "补",
          "count": 62,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "周五场子",
          "count": 62,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "里",
          "count": 62,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "完",
          "count": 62,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "作者",
          "count": 62,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "看不懂",
          "count": 61,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "承认",
          "count": 61,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "两章",
          "count": 61,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "抄下来",
          "count": 61,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "做",
          "count": 60,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "自我介绍",
          "count": 60,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "去年在读",
          "count": 59,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "写得真好",
          "count": 58,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "发现整页",
          "count": 58,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "后记",
          "count": 58,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "我订",
          "count": 58,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "抄",
          "count": 58,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "桌上",
          "count": 58,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "老规矩靠窗",
          "count": 58,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "贴",
          "count": 58,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "那段",
          "count": 58,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "金句",
          "count": 58,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "页",
          "count": 58,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "第八十七",
          "count": 58,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "那桌",
          "count": 58,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "七年",
          "count": 56,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "书写",
          "count": 56,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "难怪",
          "count": 56,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "真实",
          "count": 55,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "太",
          "count": 55,
          "senders": 16,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "叶青梧",
          "count": 35,
          "senders": 5,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "真",
          "count": 33,
          "senders": 6,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "压力好大",
          "count": 30,
          "senders": 6,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "开心",
          "count": 30,
          "senders": 6,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "很",
          "count": 30,
          "senders": 6,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "心情",
          "count": 30,
          "senders": 6,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "有点累",
          "count": 30,
          "senders": 6,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "讲",
          "count": 29,
          "senders": 6,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "温叙",
          "count": 20,
          "senders": 4,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "事",
          "count": 19,
          "senders": 6,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "大概",
          "count": 19,
          "senders": 6,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "成",
          "count": 15,
          "senders": 5,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "行不行",
          "count": 15,
          "senders": 5,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "早安",
          "count": 12,
          "senders": 6,
          "verdict": "梗",
          "source": "short",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [],
          "contains": []
        }
      ],
      "suppressedCandidates": [
        {
          "text": "问题这段怎么理解",
          "count": 120,
          "senders": 12,
          "verdict": "接龙",
          "span_hours": 13.883333333333333,
          "days": 1,
          "top_share": 0.008333333333333333,
          "self_ratio": 0.6622377622377613,
          "end_ratio": 1.0,
          "cohesion": 15.021303858486242,
          "fixedness": 1.0,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 13.883333333333333,
          "score": 56.938312652097345,
          "source": "A2",
          "first_ts": 1786204800000,
          "last_ts": 1786254780000,
          "contained_in": "个问题这段怎么理解",
          "copypasta": false,
          "left_slots": [
            {
              "word": "第1个",
              "count": 1
            },
            {
              "word": "第2个",
              "count": 1
            },
            {
              "word": "第3个",
              "count": 1
            },
            {
              "word": "第4个",
              "count": 1
            },
            {
              "word": "第5个",
              "count": 1
            },
            {
              "word": "第6个",
              "count": 1
            },
            {
              "word": "第7个",
              "count": 1
            },
            {
              "word": "第8个",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "这段怎么理解",
          "count": 120,
          "senders": 12,
          "verdict": "接龙",
          "span_hours": 13.883333333333333,
          "days": 1,
          "top_share": 0.008333333333333333,
          "self_ratio": 0.4966783216783214,
          "end_ratio": 1.0,
          "cohesion": 10.96819252202668,
          "fixedness": 0.9355120326266675,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 13.883333333333333,
          "score": 49.83142979819764,
          "source": "A2",
          "first_ts": 1786204800000,
          "last_ts": 1786254780000,
          "contained_in": "个问题这段怎么理解",
          "copypasta": false,
          "left_slots": [
            {
              "word": "第1个问题",
              "count": 1
            },
            {
              "word": "第2个问题",
              "count": 1
            },
            {
              "word": "第3个问题",
              "count": 1
            },
            {
              "word": "第4个问题",
              "count": 1
            },
            {
              "word": "第5个问题",
              "count": 1
            },
            {
              "word": "第6个问题",
              "count": 1
            },
            {
              "word": "第7个问题",
              "count": 1
            },
            {
              "word": "第8个问题",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "段怎么理解",
          "count": 120,
          "senders": 12,
          "verdict": "接龙",
          "span_hours": 13.883333333333333,
          "days": 1,
          "top_share": 0.008333333333333333,
          "self_ratio": 0.41389860139860163,
          "end_ratio": 1.0,
          "cohesion": 8.106222672919126,
          "fixedness": 0.7566389170574453,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 13.883333333333333,
          "score": 32.597323538076246,
          "source": "A2",
          "first_ts": 1786204800000,
          "last_ts": 1786254780000,
          "contained_in": "个问题这段怎么理解",
          "copypasta": false,
          "left_slots": [
            {
              "word": "10个问题这",
              "count": 2
            },
            {
              "word": "11个问题这",
              "count": 2
            },
            {
              "word": "12个问题这",
              "count": 2
            },
            {
              "word": "13个问题这",
              "count": 2
            },
            {
              "word": "14个问题这",
              "count": 2
            },
            {
              "word": "15个问题这",
              "count": 2
            },
            {
              "word": "16个问题这",
              "count": 2
            },
            {
              "word": "17个问题这",
              "count": 2
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "个问题这段怎么",
          "count": 120,
          "senders": 12,
          "verdict": "接龙",
          "span_hours": 13.883333333333333,
          "days": 1,
          "top_share": 0.008333333333333333,
          "self_ratio": 0.5794580419580423,
          "end_ratio": 0.0,
          "cohesion": 14.213948936428636,
          "fixedness": 0.5794580419580423,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 13.883333333333333,
          "score": 19.11826961533515,
          "source": "A2",
          "first_ts": 1786204800000,
          "last_ts": 1786254780000,
          "contained_in": "个问题这段怎么理解",
          "copypasta": false,
          "left_slots": [
            {
              "word": "第1",
              "count": 1
            },
            {
              "word": "第2",
              "count": 1
            },
            {
              "word": "第3",
              "count": 1
            },
            {
              "word": "第4",
              "count": 1
            },
            {
              "word": "第5",
              "count": 1
            },
            {
              "word": "第6",
              "count": 1
            },
            {
              "word": "第7",
              "count": 1
            },
            {
              "word": "第8",
              "count": 1
            }
          ],
          "right_slots": [
            {
              "word": "理解",
              "count": 120
            }
          ],
          "contains": []
        },
        {
          "text": "自言自语没人理我",
          "count": 110,
          "senders": 1,
          "verdict": "接龙",
          "span_hours": 327.0,
          "days": 14,
          "top_share": 0.00909090909090909,
          "self_ratio": 0.6664971392244111,
          "end_ratio": 1.0,
          "cohesion": 9.092846119169618,
          "fixedness": 0.8183028824481011,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 327.0,
          "score": 18.49947825168373,
          "source": "A2",
          "first_ts": 1780157100000,
          "last_ts": 1781334300000,
          "contained_in": "条自言自语没人理我",
          "copypasta": false,
          "left_slots": [
            {
              "word": "第1条",
              "count": 1
            },
            {
              "word": "第2条",
              "count": 1
            },
            {
              "word": "第3条",
              "count": 1
            },
            {
              "word": "第4条",
              "count": 1
            },
            {
              "word": "第5条",
              "count": 1
            },
            {
              "word": "第6条",
              "count": 1
            },
            {
              "word": "第7条",
              "count": 1
            },
            {
              "word": "第8条",
              "count": 1
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "有人知道这本书",
          "count": 25,
          "senders": 6,
          "verdict": "通用短语",
          "span_hours": 3456.0,
          "days": 25,
          "top_share": 0.04,
          "self_ratio": 0.47866666666666674,
          "end_ratio": 0.0,
          "cohesion": 10.736978596150728,
          "fixedness": 0.44088127633484264,
          "bursts": 25,
          "burst_share": 0.04,
          "burst_duration_h": 0.0,
          "score": 13.116997069757016,
          "source": "A2",
          "first_ts": 1781092800000,
          "last_ts": 1793534400000,
          "contained_in": "有人知道这本书第",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [
            {
              "word": "第1章讲什么",
              "count": 1
            },
            {
              "word": "第2章讲什么",
              "count": 1
            },
            {
              "word": "第3章讲什么",
              "count": 1
            },
            {
              "word": "第4章讲什么",
              "count": 1
            },
            {
              "word": "第5章讲什么",
              "count": 1
            },
            {
              "word": "第6章讲什么",
              "count": 1
            },
            {
              "word": "第7章讲什么",
              "count": 1
            },
            {
              "word": "第8章讲什么",
              "count": 1
            }
          ],
          "contains": []
        },
        {
          "text": "问题这段怎么",
          "count": 120,
          "senders": 12,
          "verdict": "通用短语",
          "span_hours": 13.883333333333333,
          "days": 1,
          "top_share": 0.008333333333333333,
          "self_ratio": 0.4966783216783214,
          "end_ratio": 0.0,
          "cohesion": 10.96819252202668,
          "fixedness": 0.4646485462748882,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 13.883333333333333,
          "score": 12.292883286866898,
          "source": "A2",
          "first_ts": 1786204800000,
          "last_ts": 1786254780000,
          "contained_in": "个问题这段怎么理解",
          "copypasta": false,
          "left_slots": [
            {
              "word": "第1个",
              "count": 1
            },
            {
              "word": "第2个",
              "count": 1
            },
            {
              "word": "第3个",
              "count": 1
            },
            {
              "word": "第4个",
              "count": 1
            },
            {
              "word": "第5个",
              "count": 1
            },
            {
              "word": "第6个",
              "count": 1
            },
            {
              "word": "第7个",
              "count": 1
            },
            {
              "word": "第8个",
              "count": 1
            }
          ],
          "right_slots": [
            {
              "word": "理解",
              "count": 120
            }
          ],
          "contains": []
        },
        {
          "text": "条自言自语没人理",
          "count": 110,
          "senders": 1,
          "verdict": "接龙",
          "span_hours": 327.0,
          "days": 14,
          "top_share": 0.00909090909090909,
          "self_ratio": 0.6664971392244111,
          "end_ratio": 0.0,
          "cohesion": 11.752617207539311,
          "fixedness": 0.6561921440076364,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 327.0,
          "score": 11.895792260901676,
          "source": "A2",
          "first_ts": 1780157100000,
          "last_ts": 1781334300000,
          "contained_in": "条自言自语没人理我",
          "copypasta": false,
          "left_slots": [
            {
              "word": "第1",
              "count": 1
            },
            {
              "word": "第2",
              "count": 1
            },
            {
              "word": "第3",
              "count": 1
            },
            {
              "word": "第4",
              "count": 1
            },
            {
              "word": "第5",
              "count": 1
            },
            {
              "word": "第6",
              "count": 1
            },
            {
              "word": "第7",
              "count": 1
            },
            {
              "word": "第8",
              "count": 1
            }
          ],
          "right_slots": [
            {
              "word": "我",
              "count": 110
            }
          ],
          "contains": []
        },
        {
          "text": "绝版书成吗",
          "count": 15,
          "senders": 5,
          "verdict": "接龙",
          "span_hours": 2.8,
          "days": 1,
          "top_share": 0.06666666666666667,
          "self_ratio": 0.625,
          "end_ratio": 1.0,
          "cohesion": 8.035833345027728,
          "fixedness": 0.752239584064233,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.8,
          "score": 10.130924153903859,
          "source": "A2",
          "first_ts": 1783612980000,
          "last_ts": 1783623060000,
          "contained_in": "读绝版书成吗",
          "copypasta": false,
          "left_slots": [
            {
              "word": "建议读",
              "count": 5
            },
            {
              "word": "最好读",
              "count": 5
            },
            {
              "word": "干脆读",
              "count": 5
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "绝版书可以吗",
          "count": 15,
          "senders": 5,
          "verdict": "接龙",
          "span_hours": 2.8,
          "days": 1,
          "top_share": 0.06666666666666667,
          "self_ratio": 0.6666666666666665,
          "end_ratio": 1.0,
          "cohesion": 7.772798939193933,
          "fixedness": 0.7357999336996208,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.8,
          "score": 9.692954782718202,
          "source": "A2",
          "first_ts": 1783613250000,
          "last_ts": 1783623330000,
          "contained_in": "读绝版书可以吗",
          "copypasta": false,
          "left_slots": [
            {
              "word": "觉得读",
              "count": 5
            },
            {
              "word": "要不读",
              "count": 5
            },
            {
              "word": "或许读",
              "count": 5
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "周五的场子",
          "count": 62,
          "senders": 16,
          "verdict": "通用短语",
          "span_hours": 5216.802936111111,
          "days": 40,
          "top_share": 0.016129032258064516,
          "self_ratio": 0.350885515496521,
          "end_ratio": 0.0,
          "cohesion": 7.286327454243841,
          "fixedness": 0.2475130516778055,
          "bursts": 38,
          "burst_share": 0.25806451612903225,
          "burst_duration_h": 4.916666666666667,
          "score": 8.122486725214532,
          "source": "A2",
          "first_ts": 1777642309430,
          "last_ts": 1796422800000,
          "contained_in": "周五的场子我订了老规矩靠窗那桌",
          "copypasta": false,
          "left_slots": [
            {
              "word": "同意",
              "count": 4
            },
            {
              "word": "闻笛",
              "count": 1
            },
            {
              "word": "沈砚",
              "count": 1
            }
          ],
          "right_slots": [
            {
              "word": "我订了老规矩",
              "count": 58
            },
            {
              "word": "我",
              "count": 4
            }
          ],
          "contains": []
        },
        {
          "text": "知道这本书第",
          "count": 25,
          "senders": 6,
          "verdict": "通用短语",
          "span_hours": 3456.0,
          "days": 25,
          "top_share": 0.04,
          "self_ratio": 0.4102857142857145,
          "end_ratio": 0.0,
          "cohesion": 9.186781513590248,
          "fixedness": 0.3381467545270644,
          "bursts": 25,
          "burst_share": 0.04,
          "burst_duration_h": 0.0,
          "score": 7.716165925101969,
          "source": "A2",
          "first_ts": 1781092800000,
          "last_ts": 1793534400000,
          "contained_in": "有人知道这本书第",
          "copypasta": false,
          "left_slots": [
            {
              "word": "有人",
              "count": 25
            }
          ],
          "right_slots": [
            {
              "word": "1章讲什么吗",
              "count": 1
            },
            {
              "word": "2章讲什么吗",
              "count": 1
            },
            {
              "word": "3章讲什么吗",
              "count": 1
            },
            {
              "word": "4章讲什么吗",
              "count": 1
            },
            {
              "word": "5章讲什么吗",
              "count": 1
            },
            {
              "word": "6章讲什么吗",
              "count": 1
            },
            {
              "word": "7章讲什么吗",
              "count": 1
            },
            {
              "word": "8章讲什么吗",
              "count": 1
            }
          ],
          "contains": []
        },
        {
          "text": "个问题这段",
          "count": 120,
          "senders": 12,
          "verdict": "通用短语",
          "span_hours": 13.883333333333333,
          "days": 1,
          "top_share": 0.008333333333333333,
          "self_ratio": 0.41389860139860163,
          "end_ratio": 0.0,
          "cohesion": 10.160837599969074,
          "fixedness": 0.3663219298287457,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 13.883333333333333,
          "score": 7.64065217403211,
          "source": "A2",
          "first_ts": 1786204800000,
          "last_ts": 1786254780000,
          "contained_in": "个问题这段怎么理解",
          "copypasta": false,
          "left_slots": [
            {
              "word": "第1",
              "count": 1
            },
            {
              "word": "第2",
              "count": 1
            },
            {
              "word": "第3",
              "count": 1
            },
            {
              "word": "第4",
              "count": 1
            },
            {
              "word": "第5",
              "count": 1
            },
            {
              "word": "第6",
              "count": 1
            },
            {
              "word": "第7",
              "count": 1
            },
            {
              "word": "第8",
              "count": 1
            }
          ],
          "right_slots": [
            {
              "word": "怎么理解",
              "count": 120
            }
          ],
          "contains": []
        },
        {
          "text": "自言自语没人理",
          "count": 110,
          "senders": 1,
          "verdict": "通用短语",
          "span_hours": 327.0,
          "days": 14,
          "top_share": 0.00909090909090909,
          "self_ratio": 0.5831849968213613,
          "end_ratio": 0.0,
          "cohesion": 7.687433038779174,
          "fixedness": 0.42599597497314406,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 327.0,
          "score": 5.013514893535868,
          "source": "A2",
          "first_ts": 1780157100000,
          "last_ts": 1781334300000,
          "contained_in": "条自言自语没人理我",
          "copypasta": false,
          "left_slots": [
            {
              "word": "第1条",
              "count": 1
            },
            {
              "word": "第2条",
              "count": 1
            },
            {
              "word": "第3条",
              "count": 1
            },
            {
              "word": "第4条",
              "count": 1
            },
            {
              "word": "第5条",
              "count": 1
            },
            {
              "word": "第6条",
              "count": 1
            },
            {
              "word": "第7条",
              "count": 1
            },
            {
              "word": "第8条",
              "count": 1
            }
          ],
          "right_slots": [
            {
              "word": "我",
              "count": 110
            }
          ],
          "contains": []
        },
        {
          "text": "绝版书好了",
          "count": 15,
          "senders": 5,
          "verdict": "通用短语",
          "span_hours": 2.8,
          "days": 1,
          "top_share": 0.06666666666666667,
          "self_ratio": 0.625,
          "end_ratio": 1.0,
          "cohesion": 4.211135523924489,
          "fixedness": 0.5131959702452806,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.8,
          "score": 4.715233164132928,
          "source": "A2",
          "first_ts": 1783612890000,
          "last_ts": 1783622970000,
          "contained_in": "读绝版书好了",
          "copypasta": false,
          "left_slots": [
            {
              "word": "要不读",
              "count": 5
            },
            {
              "word": "或许读",
              "count": 5
            },
            {
              "word": "觉得读",
              "count": 5
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "绝版书怎么样",
          "count": 15,
          "senders": 5,
          "verdict": "通用短语",
          "span_hours": 2.8,
          "days": 1,
          "top_share": 0.06666666666666667,
          "self_ratio": 0.6666666666666665,
          "end_ratio": 1.0,
          "cohesion": 4.053111336459563,
          "fixedness": 0.5033194585287226,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.8,
          "score": 4.53548922459194,
          "source": "A2",
          "first_ts": 1783613430000,
          "last_ts": 1783623510000,
          "contained_in": "读绝版书怎么样",
          "copypasta": false,
          "left_slots": [
            {
              "word": "还是读",
              "count": 5
            },
            {
              "word": "那就读",
              "count": 5
            },
            {
              "word": "准备读",
              "count": 5
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "绝版书行不行",
          "count": 15,
          "senders": 5,
          "verdict": "通用短语",
          "span_hours": 2.8,
          "days": 1,
          "top_share": 0.06666666666666667,
          "self_ratio": 0.6666666666666665,
          "end_ratio": 1.0,
          "cohesion": 4.053111336459563,
          "fixedness": 0.5033194585287226,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.8,
          "score": 4.53548922459194,
          "source": "A2",
          "first_ts": 1783613160000,
          "last_ts": 1783623240000,
          "contained_in": "读绝版书行不行",
          "copypasta": false,
          "left_slots": [
            {
              "word": "咱们读",
              "count": 5
            },
            {
              "word": "我想读",
              "count": 5
            },
            {
              "word": "不如读",
              "count": 5
            }
          ],
          "right_slots": [],
          "contains": []
        },
        {
          "text": "我想读绝版书",
          "count": 10,
          "senders": 5,
          "verdict": "通用短语",
          "span_hours": 2.7,
          "days": 1,
          "top_share": 0.1,
          "self_ratio": 0.8333333333333334,
          "end_ratio": 0.5,
          "cohesion": 6.207003031826715,
          "fixedness": 0.5316147412409749,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.7,
          "score": 4.351672883704016,
          "source": "A2",
          "first_ts": 1783612800000,
          "last_ts": 1783622520000,
          "contained_in": "想读绝版书",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [
            {
              "word": "行不行",
              "count": 5
            }
          ],
          "contains": []
        },
        {
          "text": "读绝版书可以",
          "count": 15,
          "senders": 5,
          "verdict": "通用短语",
          "span_hours": 2.8,
          "days": 1,
          "top_share": 0.06666666666666667,
          "self_ratio": 0.6666666666666665,
          "end_ratio": 0.0,
          "cohesion": 7.366374570219797,
          "fixedness": 0.4735989404258248,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.8,
          "score": 4.015671165799129,
          "source": "A2",
          "first_ts": 1783613250000,
          "last_ts": 1783623330000,
          "contained_in": "读绝版书可以吗",
          "copypasta": false,
          "left_slots": [
            {
              "word": "觉得",
              "count": 5
            },
            {
              "word": "要不",
              "count": 5
            },
            {
              "word": "或许",
              "count": 5
            }
          ],
          "right_slots": [
            {
              "word": "吗",
              "count": 15
            }
          ],
          "contains": []
        },
        {
          "text": "有人知道这",
          "count": 25,
          "senders": 6,
          "verdict": "通用短语",
          "span_hours": 3456.0,
          "days": 25,
          "top_share": 0.04,
          "self_ratio": 0.3419047619047618,
          "end_ratio": 0.0,
          "cohesion": 7.043763204777548,
          "fixedness": 0.2359947018163773,
          "bursts": 25,
          "burst_share": 0.04,
          "burst_duration_h": 0.0,
          "score": 3.7583361119524143,
          "source": "A2",
          "first_ts": 1781092800000,
          "last_ts": 1793534400000,
          "contained_in": "有人知道这本书第",
          "copypasta": false,
          "left_slots": [],
          "right_slots": [
            {
              "word": "本书第1章讲",
              "count": 1
            },
            {
              "word": "本书第2章讲",
              "count": 1
            },
            {
              "word": "本书第3章讲",
              "count": 1
            },
            {
              "word": "本书第4章讲",
              "count": 1
            },
            {
              "word": "本书第5章讲",
              "count": 1
            },
            {
              "word": "本书第6章讲",
              "count": 1
            },
            {
              "word": "本书第7章讲",
              "count": 1
            },
            {
              "word": "本书第8章讲",
              "count": 1
            }
          ],
          "contains": []
        },
        {
          "text": "读绝版书成",
          "count": 15,
          "senders": 5,
          "verdict": "通用短语",
          "span_hours": 2.8,
          "days": 1,
          "top_share": 0.06666666666666667,
          "self_ratio": 0.625,
          "end_ratio": 0.0,
          "cohesion": 7.6294089760535915,
          "fixedness": 0.4542737881270934,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.8,
          "score": 3.69463938071025,
          "source": "A2",
          "first_ts": 1783612980000,
          "last_ts": 1783623060000,
          "contained_in": "读绝版书成吗",
          "copypasta": false,
          "left_slots": [
            {
              "word": "建议",
              "count": 5
            },
            {
              "word": "最好",
              "count": 5
            },
            {
              "word": "干脆",
              "count": 5
            }
          ],
          "right_slots": [
            {
              "word": "吗",
              "count": 15
            }
          ],
          "contains": []
        },
        {
          "text": "条自言自语没",
          "count": 110,
          "senders": 1,
          "verdict": "通用短语",
          "span_hours": 327.0,
          "days": 14,
          "top_share": 0.00909090909090909,
          "self_ratio": 0.49987285441830875,
          "end_ratio": 0.0,
          "cohesion": 7.573974988995889,
          "fixedness": 0.3615947446697181,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 327.0,
          "score": 3.6122311870715182,
          "source": "A2",
          "first_ts": 1780157100000,
          "last_ts": 1781334300000,
          "contained_in": "条自言自语没人理我",
          "copypasta": false,
          "left_slots": [
            {
              "word": "第1",
              "count": 1
            },
            {
              "word": "第2",
              "count": 1
            },
            {
              "word": "第3",
              "count": 1
            },
            {
              "word": "第4",
              "count": 1
            },
            {
              "word": "第5",
              "count": 1
            },
            {
              "word": "第6",
              "count": 1
            },
            {
              "word": "第7",
              "count": 1
            },
            {
              "word": "第8",
              "count": 1
            }
          ],
          "right_slots": [
            {
              "word": "人理我",
              "count": 110
            }
          ],
          "contains": []
        },
        {
          "text": "知道这本书",
          "count": 25,
          "senders": 6,
          "verdict": "通用短语",
          "span_hours": 3456.0,
          "days": 25,
          "top_share": 0.04,
          "self_ratio": 0.3419047619047618,
          "end_ratio": 0.0,
          "cohesion": 6.391686508197854,
          "fixedness": 0.22206044383589454,
          "bursts": 25,
          "burst_share": 0.04,
          "burst_duration_h": 0.0,
          "score": 3.327618407064089,
          "source": "A2",
          "first_ts": 1781092800000,
          "last_ts": 1793534400000,
          "contained_in": "有人知道这本书第",
          "copypasta": false,
          "left_slots": [
            {
              "word": "有人",
              "count": 25
            }
          ],
          "right_slots": [
            {
              "word": "第1章讲什么",
              "count": 1
            },
            {
              "word": "第2章讲什么",
              "count": 1
            },
            {
              "word": "第3章讲什么",
              "count": 1
            },
            {
              "word": "第4章讲什么",
              "count": 1
            },
            {
              "word": "第5章讲什么",
              "count": 1
            },
            {
              "word": "第6章讲什么",
              "count": 1
            },
            {
              "word": "第7章讲什么",
              "count": 1
            },
            {
              "word": "第8章讲什么",
              "count": 1
            }
          ],
          "contains": []
        },
        {
          "text": "读绝版书好",
          "count": 15,
          "senders": 5,
          "verdict": "通用短语",
          "span_hours": 2.8,
          "days": 1,
          "top_share": 0.06666666666666667,
          "self_ratio": 0.625,
          "end_ratio": 0.0,
          "cohesion": 5.8358598535210175,
          "fixedness": 0.38421327552816475,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.8,
          "score": 2.6429042634586524,
          "source": "A2",
          "first_ts": 1783612890000,
          "last_ts": 1783622970000,
          "contained_in": "读绝版书好了",
          "copypasta": false,
          "left_slots": [
            {
              "word": "要不",
              "count": 5
            },
            {
              "word": "或许",
              "count": 5
            },
            {
              "word": "觉得",
              "count": 5
            }
          ],
          "right_slots": [
            {
              "word": "了",
              "count": 15
            }
          ],
          "contains": []
        },
        {
          "text": "就读绝版书",
          "count": 10,
          "senders": 5,
          "verdict": "通用短语",
          "span_hours": 2.7,
          "days": 1,
          "top_share": 0.1,
          "self_ratio": 0.6944444444444444,
          "end_ratio": 0.5,
          "cohesion": 4.053111336459562,
          "fixedness": 0.34952740175605734,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.7,
          "score": 1.8811553801851717,
          "source": "A2",
          "first_ts": 1783613070000,
          "last_ts": 1783622790000,
          "contained_in": "那就读绝版书",
          "copypasta": false,
          "left_slots": [
            {
              "word": "那",
              "count": 10
            }
          ],
          "right_slots": [
            {
              "word": "怎么样",
              "count": 5
            }
          ],
          "contains": []
        },
        {
          "text": "条自言自语",
          "count": 110,
          "senders": 1,
          "verdict": "通用短语",
          "span_hours": 327.0,
          "days": 14,
          "top_share": 0.00909090909090909,
          "self_ratio": 0.4165607120152575,
          "end_ratio": 0.0,
          "cohesion": 4.065184168760138,
          "fixedness": 0.2099774287420566,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 327.0,
          "score": 1.2180820536828352,
          "source": "A2",
          "first_ts": 1780157100000,
          "last_ts": 1781334300000,
          "contained_in": "条自言自语没人理我",
          "copypasta": false,
          "left_slots": [
            {
              "word": "第1",
              "count": 1
            },
            {
              "word": "第2",
              "count": 1
            },
            {
              "word": "第3",
              "count": 1
            },
            {
              "word": "第4",
              "count": 1
            },
            {
              "word": "第5",
              "count": 1
            },
            {
              "word": "第6",
              "count": 1
            },
            {
              "word": "第7",
              "count": 1
            },
            {
              "word": "第8",
              "count": 1
            }
          ],
          "right_slots": [
            {
              "word": "没人理我",
              "count": 110
            }
          ],
          "contains": []
        },
        {
          "text": "不读绝版书",
          "count": 10,
          "senders": 5,
          "verdict": "通用短语",
          "span_hours": 2.7,
          "days": 1,
          "top_share": 0.1,
          "self_ratio": 0.5902777777777778,
          "end_ratio": 0.0,
          "cohesion": 3.8015899514362714,
          "fixedness": 0.0,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.7,
          "score": 0.0,
          "source": "A2",
          "first_ts": 1783612890000,
          "last_ts": 1783622610000,
          "contained_in": "要不读绝版书",
          "copypasta": false,
          "left_slots": [
            {
              "word": "要",
              "count": 10
            }
          ],
          "right_slots": [
            {
              "word": "好了",
              "count": 5
            },
            {
              "word": "可以吗",
              "count": 5
            }
          ],
          "contains": []
        },
        {
          "text": "绝版书可以",
          "count": 15,
          "senders": 5,
          "verdict": "通用短语",
          "span_hours": 2.8,
          "days": 1,
          "top_share": 0.06666666666666667,
          "self_ratio": 0.5555555555555555,
          "end_ratio": 0.0,
          "cohesion": 3.7900769306257684,
          "fixedness": 0.0,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 2.8,
          "score": 0.0,
          "source": "A2",
          "first_ts": 1783613250000,
          "last_ts": 1783623330000,
          "contained_in": "读绝版书可以吗",
          "copypasta": false,
          "left_slots": [
            {
              "word": "觉得读",
              "count": 5
            },
            {
              "word": "要不读",
              "count": 5
            },
            {
              "word": "或许读",
              "count": 5
            }
          ],
          "right_slots": [
            {
              "word": "吗",
              "count": 15
            }
          ],
          "contains": []
        },
        {
          "text": "自言自语没",
          "count": 110,
          "senders": 1,
          "verdict": "通用短语",
          "span_hours": 327.0,
          "days": 14,
          "top_share": 0.00909090909090909,
          "self_ratio": 0.4165607120152575,
          "end_ratio": 0.0,
          "cohesion": 3.5087908202357525,
          "fixedness": 0.0,
          "bursts": 1,
          "burst_share": 1.0,
          "burst_duration_h": 327.0,
          "score": 0.0,
          "source": "A2",
          "first_ts": 1780157100000,
          "last_ts": 1781334300000,
          "contained_in": "条自言自语没人理我",
          "copypasta": false,
          "left_slots": [
            {
              "word": "第1条",
              "count": 1
            },
            {
              "word": "第2条",
              "count": 1
            },
            {
              "word": "第3条",
              "count": 1
            },
            {
              "word": "第4条",
              "count": 1
            },
            {
              "word": "第5条",
              "count": 1
            },
            {
              "word": "第6条",
              "count": 1
            },
            {
              "word": "第7条",
              "count": 1
            },
            {
              "word": "第8条",
              "count": 1
            }
          ],
          "right_slots": [
            {
              "word": "人理我",
              "count": 110
            }
          ],
          "contains": []
        }
      ]
    },
    "detail": [
      {
        "key": "messages",
        "cell": {
          "v": 3786,
          "x": {
            "label": "输入消息数",
            "ok": true
          }
        }
      },
      {
        "key": "documents",
        "cell": {
          "v": 1992,
          "x": {
            "label": "参与统计的消息数",
            "ok": true
          }
        }
      },
      {
        "key": "stageA1",
        "cell": {
          "v": 31,
          "x": {
            "label": "阶段 A1 候选",
            "ok": true
          }
        }
      }
    ]
  }
}
```

## 109 · meme.repeatFollowers · 接着复读的次数

本项计算：本人接着发送一次同文记1，含两条形成的跟随和同人重复；A→B→C→B得B2/C1/A0，不是A被跟随3次。

共享数据：`repeat_facts`；指标：`repeat.summary`；指标读数单位：次/段。

共享公式：完整复读事件、首发段数与被跟随次数

配方操作：`culture:repeatFollowers`；实参绑定：`{}`。

解读：本人接着发送一次同文记1，含两条形成的跟随和同人重复；A→B→C→B得B2/C1/A0，不是A被跟随3次。 边界：命中数表示包含该候选的消息数；候选挖掘受阈值与语料影响，不保证它是群体认可的梗。

可调参数：`repeat.window_seconds`、`repeat.max_skipped`、`repeat.min_chars`、`repeat.max_chars`、`repeat.min_event_count`。

指标实现：[app/measure/metric_culture.py:56](../app/measure/metric_culture.py#L56)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 19
      }
    },
    "facts": {
      "note": "共 15 人接着复读过；按本人跟随条数计，包含两条形成的跟随及同人重复",
      "total": 15
    }
  }
}
```

## 110 · meme.repeatInitiators · 复读起头段数

本项计算：本人作为达到门槛的复读事件最早发送者，每段计1；附最长起头复读原文，不证明原创身份。

共享数据：`repeat_facts`；指标：`repeat.summary`；指标读数单位：次/段。

共享公式：完整复读事件、首发段数与被跟随次数

配方操作：`culture:repeatInitiators`；实参绑定：`{}`。

解读：本人作为达到门槛的复读事件最早发送者，每段计1；附最长起头复读原文，不证明原创身份。 边界：命中数表示包含该候选的消息数；候选挖掘受阈值与语料影响，不保证它是群体认可的梗。

可调参数：`repeat.window_seconds`、`repeat.max_skipped`、`repeat.min_chars`、`repeat.max_chars`、`repeat.min_event_count`。

指标实现：[app/measure/metric_culture.py:56](../app/measure/metric_culture.py#L56)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 7,
        "x": {
          "text": "读到哪了"
        }
      }
    },
    "facts": {
      "note": "共 9 人起过头；按达到门槛的事件段数计，不证明原创",
      "total": 9
    }
  }
}
```

## 111 · meme.shortStats · 短梗统计

本项计算：直接输出短梗挖掘通道stats的输入、候选、筛选等统计，不是另一套短梗排名。

共享数据：`short_meme_facts`；指标：`culture.short`；指标读数单位：次/段。

共享公式：短梗候选的个人逐消息命中次数

配方操作：`culture:shortStats`；实参绑定：`{}`。

解读：直接输出短梗挖掘通道stats的输入、候选、筛选等统计，不是另一套短梗排名。 边界：命中数表示包含该候选的消息数；候选挖掘受阈值与语料影响，不保证它是群体认可的梗。

可调参数：`analyze.use_stopwords`、`segment.user_dict_paths`、`analyze.extra_words`、`segment.use_hmm`、`segment.max_token_length`、`words.pmi_threshold`、`words.entropy_threshold`、`words.new_word_min_freq`、`words.merge_min_freq`、`words.merge_min_prob`、`words.merge_max_len`、`words.max_ngram`、`words.enable_merge`、`analyze.top_words`、`words.min_word_len`、`words.max_word_len`、`words.min_freq`、`words.single_min_solo_ratio`、`words.single_min_solo_count`、`collapse.window_seconds`、`collapse.max_skipped`、`collapse.min_count`、`collapse.min_chars`、`collapse.max_chars`、`analyze.collapse_repeats`、`shortmeme.min_freq`、`shortmeme.min_occ`、`shortmeme.min_senders`、`shortmeme.min_frame_share`、`shortmeme.max_link_ratio`、`shortmeme.max_span_tokens`。

指标实现：[app/measure/metric_culture.py:8](../app/measure/metric_culture.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "meta",
    "facts": {
      "note": "短梗通道：复用现成词频，按 token 边界扫 1–3 连续 token"
    },
    "detail": [
      {
        "key": "texts",
        "cell": {
          "v": 3379,
          "x": {
            "label": "文本条数",
            "ok": true
          }
        }
      },
      {
        "key": "vocabulary",
        "cell": {
          "v": 131,
          "x": {
            "label": "候选词数",
            "ok": true
          }
        }
      },
      {
        "key": "scannedSpans",
        "cell": {
          "v": 131,
          "x": {
            "label": "扫描片段数",
            "ok": true
          }
        }
      }
    ]
  }
}
```

## 112 · meme.numericStats · 数字串统计

本项计算：直接输出数字串通道stats，如输入正文数、命中/保留候选数等，不是新内容发现。

共享数据：`numeric_facts`；指标：`culture.numeric`；指标读数单位：次/段。

共享公式：数字串候选的个人逐消息命中次数

配方操作：`culture:numericStats`；实参绑定：`{}`。

解读：直接输出数字串通道stats，如输入正文数、命中/保留候选数等，不是新内容发现。 边界：命中数表示包含该候选的消息数；候选挖掘受阈值与语料影响，不保证它是群体认可的梗。

可调参数：`numeric.min_occ`、`analyze.numeric_min_bare_ratio`。

指标实现：[app/measure/metric_culture.py:8](../app/measure/metric_culture.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "meta",
    "facts": {
      "note": "数字串清单不自动判定为梗，裸发率只是一列读数"
    },
    "detail": [
      {
        "key": "texts",
        "cell": {
          "v": 3379,
          "x": {
            "label": "文本条数",
            "ok": true
          }
        }
      },
      {
        "key": "distinct",
        "cell": {
          "v": 111,
          "x": {
            "label": "不同数字串数",
            "ok": true
          }
        }
      },
      {
        "key": "passed",
        "cell": {
          "v": 1,
          "x": {
            "label": "通过筛选数",
            "ok": true
          }
        }
      }
    ]
  }
}
```

## 113 · person.roster · 成员名册

本项计算：按报告成员输出消息数v，x含文字量、活跃天数、首次日期、名字并集、头衔；用于选成员和核对。

共享数据：`member_facts`；指标：`member.summary`；指标读数单位：个/条。

共享公式：成员身份元信息与行为基础计数

配方操作：`member:roster`；实参绑定：`{}`。

解读：按报告成员输出消息数v，x含文字量、活跃天数、首次日期、名字并集、头衔；用于选成员和核对。 边界：只反映报告范围内的消息与事件，不据沉默、邻近距离或元信息判断现实性格与关系。

可调参数：无。

指标实现：[app/measure/metric_members.py:7](../app/measure/metric_members.py#L7)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 298,
        "x": {
          "chars": 3236,
          "days": 92,
          "first": "2026-05-05",
          "first_ts": 1777910400000,
          "aliases": [
            "沈砚"
          ],
          "title": "群主"
        }
      }
    },
    "facts": {
      "note": "共 18 人；aliases 是导出里出现过的全部名字"
    }
  }
}
```

## 114 · person.twin · 相似度双子

本项计算：按参考队列标准化九维行为向量，以欧氏距离求精确最近邻。参考队列按发言量和稳定身份排序；个人邻居覆盖全部达标成员，KD树剪枝与穷举同值，平局按稳定身份。

共享数据：`member_facts`；指标：`member.twins`；指标读数单位：距离。

共享公式：参考队列标准化九维向量，精确最近邻和参考成员两两距离

配方操作：`member:twin`；实参绑定：`{"minimum": "$threshold.person.twin_min_messages", "top": "$threshold.person.twin_top", "start": "$night.start_hour", "end": "$night.end_hour"}`。

解读：按参考队列标准化九维行为向量，以欧氏距离求精确最近邻。参考队列按发言量和稳定身份排序；个人邻居覆盖全部达标成员，KD树剪枝与穷举同值，平局按稳定身份。 边界：只反映报告范围内的消息与事件，不据沉默、邻近距离或元信息判断现实性格与关系。

可调参数：`threshold.person.twin_min_messages`、`threshold.person.twin_top`、`night.start_hour`、`night.end_hour`。

指标实现：[app/measure/metric_members.py:36](../app/measure/metric_members.py#L36)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "pairs",
    "row": {
      "sha256:52f3376b7b9deb18ba8f2e350d090505a18b3611e98f3cb744093fdc490259ad": {
        "v": 2.291,
        "x": {
          "from": "20000001",
          "to": "20000002"
        }
      }
    },
    "facts": {
      "note": "9 维行为向量标准化后的欧氏距离；只比发言 ≥100 条的前 60 人；个人最近邻覆盖全部合格成员",
      "referencePeople": [
        "20000004",
        "20000002",
        "20000003",
        "20000005",
        "20000001",
        "20000007",
        "20000006",
        "20000011",
        "20000012",
        "20000008",
        "20000010",
        "20000009",
        "20000014",
        "20000013",
        "20000018"
      ],
      "means": [
        246.66666666666666,
        8.712766143353779,
        0.04164700552507328,
        0.10027911876049563,
        0.22320003566923993,
        0.05522799412578091,
        0.03792174884476641,
        0.0015135481968716875,
        74.26666666666667
      ],
      "deviations": [
        59.28874729285108,
        1.8962849127314128,
        0.017235380110048718,
        0.0317405930657189,
        0.036224935131306854,
        0.022825537113595813,
        0.03238058586614845,
        0.0023601716035751563,
        21.252346275699118
      ]
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 100,
        "v": 1.48,
        "x": {
          "like": "20000003",
          "vector": [
            298,
            10.859060402684564,
            0.03355704697986577,
            0.087248322147651,
            0.22483221476510068,
            0.050335570469798654,
            0.006711409395973154,
            0.006711409395973154,
            92
          ]
        }
      }
    }
  }
}
```

## 115 · person.rename · 改名史

本项计算：从身份索引取群名片/昵称/备注别名集合，v=非空别名数，x含names；没有顺序和变更日期，不是修改次数。

共享数据：`member_facts`；指标：`member.summary`；指标读数单位：个/条。

共享公式：成员身份元信息与行为基础计数

配方操作：`member:rename`；实参绑定：`{}`。

解读：从身份索引取群名片/昵称/备注别名集合，v=非空别名数，x含names；没有顺序和变更日期，不是修改次数。 边界：只反映报告范围内的消息与事件，不据沉默、邻近距离或元信息判断现实性格与关系。

可调参数：无。

指标实现：[app/measure/metric_members.py:7](../app/measure/metric_members.py#L7)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 1,
        "x": {
          "names": [
            "沈砚"
          ],
          "eligible": false,
          "messageCount": 298
        }
      }
    },
    "facts": {
      "note": "名字来自群名片、昵称、备注的并集；共 1 人有多个名字"
    }
  }
}
```

## 116 · person.avatar · 头像映射

本项计算：按成员输出头像资源映射/可用性等事实；v=0等可能只是占位，无行为统计意义。

共享数据：`member_facts`；指标：`member.summary`；指标读数单位：个/条。

共享公式：成员身份元信息与行为基础计数

配方操作：`member:avatar`；实参绑定：`{}`。

解读：按成员输出头像资源映射/可用性等事实；v=0等可能只是占位，无行为统计意义。 边界：只反映报告范围内的消息与事件，不据沉默、邻近距离或元信息判断现实性格与关系。

可调参数：无。

指标实现：[app/measure/metric_members.py:7](../app/measure/metric_members.py#L7)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 0.0,
        "x": {
          "uin": "20000001",
          "hasAddress": true
        }
      }
    },
    "facts": {
      "note": "18 人里 18 个能对上号（头像资源由交付层按隐私设置提供）"
    }
  }
}
```

## 117 · life.silence · 沉默期

本项计算：相邻消息的观测间隔≥阈值，保留最长20段及边界人物/时刻/正文；不累计导出结束后的未知时长。

共享数据：`message_gaps`；指标：`activity.silence`；指标读数单位：毫秒/次。

共享公式：相邻消息间隔达到阈值时记录沉默与首位开口者；个人最长间隔使用自己的相邻消息

配方操作：`silence:silence`；实参绑定：`{"seconds": "$threshold.life.silence_seconds"}`。

解读：群级最长消息间隔与个人最长间隔纪录。 边界：群级沉默阈值独立；个人间隔不套用群级阈值。

可调参数：`threshold.life.silence_seconds`。

指标实现：[app/measure/metric_activity.py:75](../app/measure/metric_activity.py#L75)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "record",
    "row": {
      ".": {
        "v": 353.08,
        "d": "14.7 天",
        "x": {
          "pid": "20000001",
          "sourcePid": "20000011",
          "ts": 1794682500000,
          "end_ts": 1795953600000
        }
      }
    },
    "facts": {
      "records": [
        {
          "value": 353.08,
          "pid": "20000001",
          "sourcePid": "20000011",
          "ts": 1794682500000,
          "end_ts": 1795953600000,
          "text": "收尾：@苏未 你觉得呢\n再开口："
        },
        {
          "value": 111.37,
          "pid": "20000008",
          "sourcePid": "20000003",
          "ts": 1794011865000,
          "end_ts": 1794412800000,
          "text": "收尾：我也这么觉得\n再开口：今晚谁来讲"
        },
        {
          "value": 99.98,
          "pid": "20000003",
          "sourcePid": "20000001",
          "ts": 1793620860000,
          "end_ts": 1793980800000,
          "text": "收尾：有点累，压力好大\n再开口：@叶青梧 说说呗"
        },
        {
          "value": 95.98,
          "pid": "20000001",
          "sourcePid": "20000006",
          "ts": 1793188860000,
          "end_ts": 1793534400000,
          "text": "收尾：有点累，压力好大\n再开口：有人知道这本书第 25 章讲什么吗？"
        },
        {
          "value": 71.96,
          "pid": "20000010",
          "sourcePid": "20000009",
          "ts": 1794412960000,
          "end_ts": 1794672000000,
          "text": "收尾：我来我来第 4 次\n再开口：@沈砚 你觉得呢"
        },
        {
          "value": 38.58,
          "pid": "20000008",
          "sourcePid": "20000007",
          "ts": 1779490318379,
          "end_ts": 1779629215000,
          "text": "收尾：谁有那本绝版的电子版，求一个\n再开口："
        },
        {
          "value": 37.72,
          "pid": "20000005",
          "sourcePid": "20000005",
          "ts": 1790461001950,
          "end_ts": 1790596800000,
          "text": "收尾：这本书第三卷的节奏太慢了，我看了三天还没走出去\n再开口：今天心情很开心，真好"
        },
        {
          "value": 37.26,
          "pid": "20000002",
          "sourcePid": "20000007",
          "ts": 1791758669071,
          "end_ts": 1791892800000,
          "text": "收尾：突然想起来，去年这个时候我们也在读这本\n再开口：今天心情很开心，真好"
        },
        {
          "value": 27.8,
          "pid": "20000002",
          "sourcePid": "20000012",
          "ts": 1790842320000,
          "end_ts": 1790942400000,
          "text": "收尾：\n再开口：有人知道这本书第 20 章讲什么吗？"
        },
        {
          "value": 27.46,
          "pid": "20000012",
          "sourcePid": "20000001",
          "ts": 1779362618972,
          "end_ts": 1779461482000,
          "text": "收尾：这段我要念给你听🥲\n再开口：读完了 🎉🎉"
        },
        {
          "value": 27.28,
          "pid": "20000002",
          "sourcePid": "20000011",
          "ts": 1778065316045,
          "end_ts": 1778163510000,
          "text": "收尾：笑死\n再开口：打卡"
        },
        {
          "value": 25.98,
          "pid": "20000007",
          "sourcePid": "20000001",
          "ts": 1779192571025,
          "end_ts": 1779286109000,
          "text": "收尾：读完了 🎉\n再开口："
        },
        {
          "value": 25.51,
          "pid": "20000007",
          "sourcePid": "20000006",
          "ts": 1784288008695,
          "end_ts": 1784379836000,
          "text": "收尾：突然想起来，去年这个时候我们也在读这本\n再开口："
        },
        {
          "value": 25.36,
          "pid": "20000002",
          "sourcePid": "20000004",
          "ts": 1785076224049,
          "end_ts": 1785167526000,
          "text": "收尾：\n再开口："
        },
        {
          "value": 25.31,
          "pid": "20000004",
          "sourcePid": "20000010",
          "ts": 1792069200572,
          "end_ts": 1792160320000,
          "text": "收尾：笑死\n再开口："
        },
        {
          "value": 24.41,
          "pid": "20000005",
          "sourcePid": "20000007",
          "ts": 1791555899667,
          "end_ts": 1791643766000,
          "text": "收尾：有没有人跟我一样，读着读着就开始发呆\n再开口：我承认我看不懂最后两章"
        },
        {
          "value": 24.13,
          "pid": "20000003",
          "sourcePid": "20000013",
          "ts": 1785246115146,
          "end_ts": 1785332999000,
          "text": "收尾：\n再开口：啊这"
        },
        {
          "value": 24.1,
          "pid": "20000009",
          "sourcePid": "20000001",
          "ts": 1779888354741,
          "end_ts": 1779975127000,
          "text": "收尾：\n再开口：这本书第三卷的节奏太慢了，我看了三天还没走出去"
        },
        {
          "value": 24.0,
          "pid": "20000002",
          "sourcePid": "20000001",
          "ts": 1795953600000,
          "end_ts": 1796040000000,
          "text": "收尾：\n再开口："
        },
        {
          "value": 24.0,
          "pid": "20000003",
          "sourcePid": "20000002",
          "ts": 1796040000000,
          "end_ts": 1796126400000,
          "text": "收尾：\n再开口："
        }
      ],
      "note": "相邻两条消息间隔 ≥12 小时的段：共 147 段"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 647.98,
        "d": "27.0 天",
        "x": {
          "gaps": 297,
          "hours": 647.98
        }
      }
    }
  }
}
```

## 118 · life.revival · 复活事件

本项计算：相邻消息间隔达到设定小时阈值时，将后条作者计为复活发起者并记时长；个人v为此类事件数。 个人长期无发言后回归另用personalReturnCount/returnDays记录，区别于全群沉默后再开口事件。

共享数据：`message_gaps`；指标：`activity.silence`；指标读数单位：毫秒/次。

共享公式：相邻消息间隔达到阈值时记录沉默与首位开口者；个人最长间隔使用自己的相邻消息

配方操作：`silence:revival`；实参绑定：`{"seconds": "$threshold.life.silence_seconds"}`。

解读：沉默后的首位开口者、次数和累计沉默时长。 边界：只表示相邻消息先后，不代表此人引发了后续讨论。

可调参数：`threshold.life.silence_seconds`、`threshold.life.return_days`。

指标实现：[app/measure/metric_activity.py:75](../app/measure/metric_activity.py#L75)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "pairs",
    "row": {
      "a7e2b04978101dc312e3d692": {
        "v": 12,
        "d": "12 次 · 最长 111.4 小时",
        "x": {
          "from": "20000008",
          "longestHours": 111.37083333333334,
          "hours": 338.0
        }
      }
    },
    "facts": {
      "note": "每次 ≥12 小时的沉默之后，第一个开口的人计 1 次；共 147 次沉默。to 是这个人救活过的最长一段沉默"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 12.0,
        "d": "救活 12 次沉默，最长 353.1 小时",
        "x": {
          "times": 12,
          "hours": 353.1,
          "personalReturnCount": 0,
          "returnDays": 30
        }
      }
    }
  }
}
```

## 119 · life.curve · 活跃度曲线

本项计算：报告范围逐日计消息，空日补0；个人v为自己最高发言日条数，x给日期和有发言天数，并非完整个人曲线。

共享数据：`temporal`；指标：`activity.calendar`；指标读数单位：条/人/天。

共享公式：报告日期轴、七日滑动均值、每日与每月参与人数、前 20% 成员消息份额及个人活跃跨度

配方操作：`calendar:curve`；实参绑定：`{"start_day": "@start_day", "end_day": "@end_day"}`。

解读：逐日消息与七日均线，个人展示自己的单日峰值。 边界：零值只表示报告范围内无记录。

可调参数：无。

指标实现：[app/measure/metric_activity.py:21](../app/measure/metric_activity.py#L21)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "series",
    "row": {
      "2026-05-01": {
        "v": 21,
        "x": {
          "label": 21.0
        }
      }
    },
    "facts": {
      "note": "峰值 2026-12-05 640 条、最冷清 1 条；纵轴是每日条数，label 是 7 日滑动均值"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 40.0,
        "d": "2026-12-05 · 40 条",
        "x": {
          "day": 20792,
          "days": 92
        }
      }
    }
  }
}
```

## 120 · life.activePeople · 每日活跃人数

本项计算：报告范围逐日统计不同发言成员数，空日补0；个人v为自己有发言的自然日数量。 个人另附最长连续活跃天数与起止日期，仅指报告范围内发言。

共享数据：`temporal`；指标：`activity.calendar`；指标读数单位：条/人/天。

共享公式：报告日期轴、七日滑动均值、每日与每月参与人数、前 20% 成员消息份额及个人活跃跨度

配方操作：`calendar:activePeople`；实参绑定：`{"start_day": "@start_day", "end_day": "@end_day"}`。

解读：每天开口人数，个人展示点亮了多少天。 边界：开口人数不等于全群成员数。

可调参数：无。

指标实现：[app/measure/metric_activity.py:21](../app/measure/metric_activity.py#L21)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "series",
    "row": {
      "2026-05-01": {
        "v": 7
      }
    },
    "facts": {
      "note": "每日开口人数：中位 6、最高 16、最低（有人的日子）1"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 92.0,
        "d": "开口 92 天（数据共 219 天）",
        "x": {
          "days": 92,
          "span": 219,
          "streakDays": 10,
          "streakStart": 20636,
          "streakEnd": 20645
        }
      }
    }
  }
}
```

## 121 · life.concentration · 参与集中度

本项计算：只对总消息≥10条的日子计算：按成员条数降序取max(1,round(当天人数×20%))人，群级v=其条数÷当天总条数×100。个人v为自己开口的各天中个人条数÷当天全群条数的算术平均（0–1）；个人不受每日10条限制。

共享数据：`temporal`；指标：`activity.calendar`；指标读数单位：条/人/天。

共享公式：报告日期轴、七日滑动均值、每日与每月参与人数、前 20% 成员消息份额及个人活跃跨度

配方操作：`calendar:concentration`；实参绑定：`{"start_day": "@start_day", "end_day": "@end_day"}`。

解读：每日头部 20% 的消息份额，个人展示自己活跃日的平均份额。 边界：群级只取当天至少 10 条；个人不使用这个群级筛选。

可调参数：无。

指标实现：[app/measure/metric_activity.py:21](../app/measure/metric_activity.py#L21)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "series",
    "row": {
      "2026-05-01": {
        "v": 23.81,
        "x": {
          "label": 21
        }
      }
    },
    "facts": {
      "note": "只算当天 ≥10 条的日子；前 20% 的人占当天条数的比例中位 36.4%"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 0.176,
        "d": "他开口的日子平均占 17.6%",
        "x": {
          "days": 92
        }
      }
    }
  }
}
```

## 122 · life.span · 观测活跃跨度

本项计算：个人首末发言日差+1天，群级按1、2–7、8–30、31–90、91–180、181–365、366+分桶；个人v为其跨度天数。

共享数据：`temporal`；指标：`activity.calendar`；指标读数单位：条/人/天。

共享公式：报告日期轴、七日滑动均值、每日与每月参与人数、前 20% 成员消息份额及个人活跃跨度

配方操作：`calendar:span`；实参绑定：`{"start_day": "@start_day", "end_day": "@end_day"}`。

解读：按个人首末发言跨度分桶，个人页保留起止日期。 边界：首次观测不是入群时间，跨度不是连续活跃天数。

可调参数：无。

指标实现：[app/measure/metric_activity.py:21](../app/measure/metric_activity.py#L21)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "dist",
    "row": {
      "d1": {
        "v": 2,
        "x": {
          "label": "1 天",
          "minDays": 1,
          "maxDays": 1
        }
      }
    },
    "facts": {
      "people": 18,
      "medianDays": 218.0,
      "note": "活跃跨度 = 末次发言 − 首次发言 + 1 天（含首末两天）；p50 218 天、只活跃一天的有 2 人"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 215.0,
        "d": "2026-05-05 → 2026-12-05 · 215 天",
        "x": {
          "first": 20578,
          "last": 20792
        }
      }
    }
  }
}
```

## 123 · life.halfLife · 最近发言距数据末尾

本项计算：报告末日−个人最后活跃日，群级按0、1–7、8–30、31–90、91–180、181+分桶；个人v为该天数，没有半衰期模型。

共享数据：`temporal`；指标：`activity.calendar`；指标读数单位：条/人/天。

共享公式：报告日期轴、七日滑动均值、每日与每月参与人数、前 20% 成员消息份额及个人活跃跨度

配方操作：`calendar:halfLife`；实参绑定：`{"start_day": "@start_day", "end_day": "@end_day"}`。

解读：成员末次发言距报告终点的天数分布。 边界：沉默不能证明退群；名称不代表真正的统计半衰期。

可调参数：`threshold.life.half_life_days`。

指标实现：[app/measure/metric_activity.py:21](../app/measure/metric_activity.py#L21)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "dist",
    "row": {
      "d0": {
        "v": 16,
        "x": {
          "label": "0 天",
          "minDays": 0,
          "maxDays": 0
        }
      }
    },
    "facts": {
      "people": 18,
      "medianDays": 0.0,
      "quietPeople": 2,
      "thresholdDays": 30,
      "note": "末次发言距数据末尾的天数：中位 0 天；超过 30 天没说话的有 2 人"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 0.0,
        "d": "最后一次 2026-12-05，距数据末尾 0 天",
        "x": {
          "last": 20792,
          "end": 20792
        }
      }
    }
  }
}
```

## 124 · life.monthlyPeople · 月度活跃人数

本项计算：按YYYY-MM统计至少发言一次的成员数；个人v为自己发言跨越的不同月份数。

共享数据：`temporal`；指标：`activity.calendar`；指标读数单位：条/人/天。

共享公式：报告日期轴、七日滑动均值、每日与每月参与人数、前 20% 成员消息份额及个人活跃跨度

配方操作：`calendar:monthlyPeople`；实参绑定：`{"start_day": "@start_day", "end_day": "@end_day"}`。

解读：逐月开口人数，个人展示跨越的活跃月份数。 边界：只计观察到的活跃月份，不判断导出完整。

可调参数：无。

指标实现：[app/measure/metric_activity.py:21](../app/measure/metric_activity.py#L21)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "series",
    "row": {
      "2026-05": {
        "v": 17
      }
    },
    "facts": {
      "note": "每月开口的人数：最高 17 人、最低 13 人"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 8.0,
        "d": "跨 8 个月",
        "x": {
          "months": 8
        }
      }
    }
  }
}
```

## 125 · rec.longest · 最长一条

本项计算：遍历正文长度取全群最大，写时间和摘录；个人v为自己的最大消息长度，不是总字数；附个人原文（最多12000字符）与明确的truncated标记。

共享数据：`message_facts`；指标：`message.records`；指标读数单位：字/人/次。

共享公式：最长文本、同秒参与、相邻同毫秒、单条 Unicode 切簇最大数

配方操作：`record:longest`；实参绑定：`{}`。

解读：消息纪录与个人自己的高光时刻使用相同证据。 边界：纪录只描述所选数据，不推断行为动机。

可调参数：无。

指标实现：[app/measure/metric_messages.py:239](../app/measure/metric_messages.py#L239)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "record",
    "row": {
      ".": {
        "v": 377,
        "x": {
          "pid": "20000001",
          "ts": 1781532000000,
          "text": "今天重读第三遍，终于明白作者为什么要把第一章写成那样。表面上是写一个人的一天，其实是在给整本书定调子：所有后来发生的事情，在这一天里都已经埋好了种子，只是当时的读者和当时的主人公都不知道。这种写法最狠的地方在于，它不靠悬念吊着你，它靠的是「你已经知道结局但还是要看一遍过程」的那种宿命感。我上一次有这种感觉是读《百年孤独"
        }
      }
    },
    "facts": {
      "records": [
        {
          "pid": "20000001",
          "ts": 1781532000000,
          "value": 377,
          "text": "今天重读第三遍，终于明白作者为什么要把第一章写成那样。表面上是写一个人的一天，其实是在给整本书定调子：所有后来发生的事情，在这一天里都已经埋好了种子，只是当时的读者和当时的主人公都不知道。这种写法最狠的地方在于，它不靠悬念吊着你，它靠的是「你已经知道结局但还是要看一遍过程」的那种宿命感。我上一次有这种感觉是读《百年孤独》的最后一章，你知道那个家族要完，但你还是要一页一页看着它完。后来我又想起《白鲸》的开头，那种把一个行业写成宇宙的写法，其实是同一路数的野心：作者不是要讲一个故事，他是要你记住一种呼吸的节奏。我们读书会读到现在，最常吵的就是这一点：有人觉得这是炫技，有人觉得这就是文学本来的样子。我倾向于后者。因为真正的好句子不是把话说清楚，而是让你在读完之后，忽然听见自己心里的回声。这本书做到了。所以哪怕第三卷慢得像在泥里走，我还是愿意跟着走完。",
          "truncated": false
        },
        {
          "pid": "20000002",
          "ts": 1781618400000,
          "value": 377,
          "text": "今天重读第三遍，终于明白作者为什么要把第一章写成那样。表面上是写一个人的一天，其实是在给整本书定调子：所有后来发生的事情，在这一天里都已经埋好了种子，只是当时的读者和当时的主人公都不知道。这种写法最狠的地方在于，它不靠悬念吊着你，它靠的是「你已经知道结局但还是要看一遍过程」的那种宿命感。我上一次有这种感觉是读《百年孤独》的最后一章，你知道那个家族要完，但你还是要一页一页看着它完。后来我又想起《白鲸》的开头，那种把一个行业写成宇宙的写法，其实是同一路数的野心：作者不是要讲一个故事，他是要你记住一种呼吸的节奏。我们读书会读到现在，最常吵的就是这一点：有人觉得这是炫技，有人觉得这就是文学本来的样子。我倾向于后者。因为真正的好句子不是把话说清楚，而是让你在读完之后，忽然听见自己心里的回声。这本书做到了。所以哪怕第三卷慢得像在泥里走，我还是愿意跟着走完。",
          "truncated": false
        },
        {
          "pid": "20000003",
          "ts": 1781704800000,
          "value": 377,
          "text": "今天重读第三遍，终于明白作者为什么要把第一章写成那样。表面上是写一个人的一天，其实是在给整本书定调子：所有后来发生的事情，在这一天里都已经埋好了种子，只是当时的读者和当时的主人公都不知道。这种写法最狠的地方在于，它不靠悬念吊着你，它靠的是「你已经知道结局但还是要看一遍过程」的那种宿命感。我上一次有这种感觉是读《百年孤独》的最后一章，你知道那个家族要完，但你还是要一页一页看着它完。后来我又想起《白鲸》的开头，那种把一个行业写成宇宙的写法，其实是同一路数的野心：作者不是要讲一个故事，他是要你记住一种呼吸的节奏。我们读书会读到现在，最常吵的就是这一点：有人觉得这是炫技，有人觉得这就是文学本来的样子。我倾向于后者。因为真正的好句子不是把话说清楚，而是让你在读完之后，忽然听见自己心里的回声。这本书做到了。所以哪怕第三卷慢得像在泥里走，我还是愿意跟着走完。",
          "truncated": false
        },
        {
          "pid": "20000001",
          "ts": 1781791200000,
          "value": 377,
          "text": "今天重读第三遍，终于明白作者为什么要把第一章写成那样。表面上是写一个人的一天，其实是在给整本书定调子：所有后来发生的事情，在这一天里都已经埋好了种子，只是当时的读者和当时的主人公都不知道。这种写法最狠的地方在于，它不靠悬念吊着你，它靠的是「你已经知道结局但还是要看一遍过程」的那种宿命感。我上一次有这种感觉是读《百年孤独》的最后一章，你知道那个家族要完，但你还是要一页一页看着它完。后来我又想起《白鲸》的开头，那种把一个行业写成宇宙的写法，其实是同一路数的野心：作者不是要讲一个故事，他是要你记住一种呼吸的节奏。我们读书会读到现在，最常吵的就是这一点：有人觉得这是炫技，有人觉得这就是文学本来的样子。我倾向于后者。因为真正的好句子不是把话说清楚，而是让你在读完之后，忽然听见自己心里的回声。这本书做到了。所以哪怕第三卷慢得像在泥里走，我还是愿意跟着走完。",
          "truncated": false
        },
        {
          "pid": "20000014",
          "ts": 1780411180272,
          "value": 44,
          "text": "@顾长风 第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完",
          "truncated": false
        },
        {
          "pid": "20000003",
          "ts": 1781787600000,
          "value": 41,
          "text": "这段话说得真好我抄下来了：一个人如果知道自己为什么而活，他就可以忍受任何一种生活。",
          "truncated": false
        },
        {
          "pid": "20000004",
          "ts": 1781791200000,
          "value": 41,
          "text": "这段话说得真好我抄下来了：一个人如果知道自己为什么而活，他就可以忍受任何一种生活。",
          "truncated": false
        },
        {
          "pid": "20000005",
          "ts": 1781794800000,
          "value": 41,
          "text": "这段话说得真好我抄下来了：一个人如果知道自己为什么而活，他就可以忍受任何一种生活。",
          "truncated": false
        },
        {
          "pid": "20000011",
          "ts": 1779110876354,
          "value": 40,
          "text": "第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完🎉",
          "truncated": false
        },
        {
          "pid": "20000004",
          "ts": 1791464274354,
          "value": 40,
          "text": "第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完📚",
          "truncated": false
        },
        {
          "pid": "20000001",
          "ts": 1791982108202,
          "value": 40,
          "text": "第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完📚",
          "truncated": false
        },
        {
          "pid": "20000002",
          "ts": 1778388441263,
          "value": 39,
          "text": "第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完",
          "truncated": false
        },
        {
          "pid": "20000002",
          "ts": 1779637884559,
          "value": 39,
          "text": "第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完",
          "truncated": false
        },
        {
          "pid": "20000009",
          "ts": 1780322289103,
          "value": 39,
          "text": "第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完",
          "truncated": false
        },
        {
          "pid": "20000001",
          "ts": 1780665168057,
          "value": 39,
          "text": "第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完",
          "truncated": false
        },
        {
          "pid": "20000009",
          "ts": 1780905393937,
          "value": 39,
          "text": "第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完",
          "truncated": false
        },
        {
          "pid": "20000004",
          "ts": 1780905493493,
          "value": 39,
          "text": "第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完",
          "truncated": false
        },
        {
          "pid": "20000010",
          "ts": 1781360026800,
          "value": 39,
          "text": "第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完",
          "truncated": false
        },
        {
          "pid": "20000001",
          "ts": 1781445117689,
          "value": 39,
          "text": "第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完",
          "truncated": false
        },
        {
          "pid": "20000004",
          "ts": 1781882699569,
          "value": 39,
          "text": "第八十七页那段写得真好，抄下来贴在桌上 —— 后来发现整页都是金句，根本抄不完",
          "truncated": false
        }
      ],
      "note": "全群一共 3786 条消息，最长这条 377 字"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 377.0,
        "d": "377 字 · 06-15 22:00",
        "x": {
          "chars": 377,
          "ts": 1781532000000,
          "text": "今天重读第三遍，终于明白作者为什么要把第一章写成那样。表面上是写一个人的一天，其实是在给整本书定调子：所有后来发生的事情，在这一天里都已经埋好了种子，只是当时的读者和当时的主人公都不知道。这种写法最狠的地方在于，它不靠悬念吊着你，它靠的是「你已经知道结局但还是要看一遍过程」的那种宿命感。我上一次有这种感觉是读《百年孤独》的最后一章，你知道那个家族要完，但你还是要一页一页看着它完。后来我又想起《白鲸》的开头，那种把一个行业写成宇宙的写法，其实是同一路数的野心：作者不是要讲一个故事，他是要你记住一种呼吸的节奏。我们读书会读到现在，最常吵的就是这一点：有人觉得这是炫技，有人觉得这就是文学本来的样子。我倾向于后者。因为真正的好句子不是把话说清楚，而是让你在读完之后，忽然听见自己心里的回声。这本书做到了。所以哪怕第三卷慢得像在泥里走，我还是愿意跟着走完。",
          "truncated": false
        }
      }
    }
  }
}
```

## 126 · rec.busiestMinute · 最热闹一分钟

本项计算：消息按固定分钟桶计数，取最大桶并记录时间；个人v为自己最忙分钟桶条数，不是滑动60秒窗。

共享数据：`message_facts`；指标：`message.records`；指标读数单位：字/人/次。

共享公式：最长文本、同秒参与、相邻同毫秒、单条 Unicode 切簇最大数

配方操作：`record:busiestMinute`；实参绑定：`{}`。

解读：消息纪录与个人自己的高光时刻使用相同证据。 边界：纪录只描述所选数据，不推断行为动机。

可调参数：无。

指标实现：[app/measure/metric_messages.py:239](../app/measure/metric_messages.py#L239)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "record",
    "row": {
      ".": {
        "v": 41,
        "x": {
          "people": 9,
          "ts": 1781308800000,
          "text": "06-13 08:00"
        }
      }
    },
    "facts": {
      "records": [
        {
          "ts": 1781308800000,
          "end_ts": 1781308860000,
          "value": 41,
          "people": 9,
          "members": [
            "20000001",
            "20000002",
            "20000003",
            "20000004",
            "20000005",
            "20000006",
            "20000007",
            "20000008"
          ]
        },
        {
          "ts": 1781092800000,
          "end_ts": 1781092860000,
          "value": 12,
          "people": 1,
          "members": [
            "20000001"
          ]
        },
        {
          "ts": 1781355600000,
          "end_ts": 1781355660000,
          "value": 6,
          "people": 1,
          "members": [
            "20000004"
          ]
        },
        {
          "ts": 1781438400000,
          "end_ts": 1781438460000,
          "value": 5,
          "people": 5,
          "members": [
            "20000005",
            "20000006",
            "20000007",
            "20000008",
            "20000009"
          ]
        },
        {
          "ts": 1781870400000,
          "end_ts": 1781870460000,
          "value": 5,
          "people": 5,
          "members": [
            "20000001",
            "20000002",
            "20000003",
            "20000004",
            "20000005"
          ]
        },
        {
          "ts": 1781953200000,
          "end_ts": 1781953260000,
          "value": 5,
          "people": 5,
          "members": [
            "20000001",
            "20000002",
            "20000003",
            "20000004",
            "20000005"
          ]
        },
        {
          "ts": 1783613400000,
          "end_ts": 1783613460000,
          "value": 4,
          "people": 4,
          "members": [
            "20000003",
            "20000004",
            "20000010",
            "20000011"
          ]
        },
        {
          "ts": 1779121680000,
          "end_ts": 1779121740000,
          "value": 3,
          "people": 2,
          "members": [
            "20000013",
            "20000014"
          ]
        },
        {
          "ts": 1779887820000,
          "end_ts": 1779887880000,
          "value": 3,
          "people": 3,
          "members": [
            "20000002",
            "20000005",
            "20000009"
          ]
        },
        {
          "ts": 1779888000000,
          "end_ts": 1779888060000,
          "value": 3,
          "people": 3,
          "members": [
            "20000005",
            "20000009",
            "20000011"
          ]
        },
        {
          "ts": 1781092860000,
          "end_ts": 1781092920000,
          "value": 3,
          "people": 3,
          "members": [
            "20000001",
            "20000002",
            "20000003"
          ]
        },
        {
          "ts": 1781953260000,
          "end_ts": 1781953320000,
          "value": 3,
          "people": 3,
          "members": [
            "20000001",
            "20000002",
            "20000006"
          ]
        },
        {
          "ts": 1782224520000,
          "end_ts": 1782224580000,
          "value": 3,
          "people": 2,
          "members": [
            "20000007",
            "20000009"
          ]
        },
        {
          "ts": 1783430880000,
          "end_ts": 1783430940000,
          "value": 3,
          "people": 3,
          "members": [
            "20000002",
            "20000003",
            "20000008"
          ]
        },
        {
          "ts": 1783684800000,
          "end_ts": 1783684860000,
          "value": 3,
          "people": 3,
          "members": [
            "20000001",
            "20000006",
            "20000008"
          ]
        },
        {
          "ts": 1784040420000,
          "end_ts": 1784040480000,
          "value": 3,
          "people": 2,
          "members": [
            "20000004",
            "20000005"
          ]
        },
        {
          "ts": 1785335820000,
          "end_ts": 1785335880000,
          "value": 3,
          "people": 3,
          "members": [
            "20000004",
            "20000009",
            "20000014"
          ]
        },
        {
          "ts": 1786620240000,
          "end_ts": 1786620300000,
          "value": 3,
          "people": 1,
          "members": [
            "20000006"
          ]
        },
        {
          "ts": 1789384560000,
          "end_ts": 1789384620000,
          "value": 3,
          "people": 2,
          "members": [
            "20000001",
            "20000003"
          ]
        },
        {
          "ts": 1789384800000,
          "end_ts": 1789384860000,
          "value": 3,
          "people": 2,
          "members": [
            "20000001",
            "20000006"
          ]
        }
      ],
      "note": "这一分钟里有 9 个人同时说话"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 12.0,
        "d": "06-10 20:00 · 12 条",
        "x": {
          "minute": 29684880,
          "total": 298
        }
      }
    }
  }
}
```

## 127 · rec.sameSecond · 一秒多人

本项计算：消息按时间戳整秒分桶，统计每桶不同作者人数，取最大；个人取自己参与过的最高并发人数。

共享数据：`message_facts`；指标：`message.records`；指标读数单位：字/人/次。

共享公式：最长文本、同秒参与、相邻同毫秒、单条 Unicode 切簇最大数

配方操作：`record:sameSecond`；实参绑定：`{}`。

解读：消息纪录与个人自己的高光时刻使用相同证据。 边界：纪录只描述所选数据，不推断行为动机。

可调参数：无。

指标实现：[app/measure/metric_messages.py:239](../app/measure/metric_messages.py#L239)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "record",
    "row": {
      ".": {
        "v": 9,
        "x": {
          "members": [
            "20000001",
            "20000002",
            "20000003",
            "20000004",
            "20000005",
            "20000006",
            "20000007",
            "20000008",
            "20000009"
          ],
          "ts": 1781308800000,
          "text": "06-13 08:00"
        }
      }
    },
    "facts": {
      "records": [
        {
          "ts": 1781308800000,
          "end_ts": 1781308801000,
          "value": 9,
          "members": [
            "20000001",
            "20000002",
            "20000003",
            "20000004",
            "20000005",
            "20000006",
            "20000007",
            "20000008",
            "20000009"
          ]
        },
        {
          "ts": 1781438400000,
          "end_ts": 1781438401000,
          "value": 5,
          "members": [
            "20000005",
            "20000006",
            "20000007",
            "20000008",
            "20000009"
          ]
        },
        {
          "ts": 1783684800000,
          "end_ts": 1783684801000,
          "value": 3,
          "members": [
            "20000001",
            "20000006",
            "20000008"
          ]
        },
        {
          "ts": 1777564800000,
          "end_ts": 1777564801000,
          "value": 2,
          "members": [
            "20000010",
            "20000017"
          ]
        },
        {
          "ts": 1781791200000,
          "end_ts": 1781791201000,
          "value": 2,
          "members": [
            "20000001",
            "20000004"
          ]
        },
        {
          "ts": 1782129600000,
          "end_ts": 1782129601000,
          "value": 2,
          "members": [
            "20000003",
            "20000012"
          ]
        },
        {
          "ts": 1783166400000,
          "end_ts": 1783166401000,
          "value": 2,
          "members": [
            "20000004",
            "20000005"
          ]
        },
        {
          "ts": 1783339200000,
          "end_ts": 1783339201000,
          "value": 2,
          "members": [
            "20000001",
            "20000003"
          ]
        },
        {
          "ts": 1783468800000,
          "end_ts": 1783468801000,
          "value": 2,
          "members": [
            "20000001",
            "20000006"
          ]
        },
        {
          "ts": 1785844800000,
          "end_ts": 1785844801000,
          "value": 2,
          "members": [
            "20000001",
            "20000006"
          ]
        },
        {
          "ts": 1786204800000,
          "end_ts": 1786204801000,
          "value": 2,
          "members": [
            "20000001",
            "20000016"
          ]
        },
        {
          "ts": 1786209840000,
          "end_ts": 1786209841000,
          "value": 2,
          "members": [
            "20000001",
            "20000012"
          ]
        },
        {
          "ts": 1786216140000,
          "end_ts": 1786216141000,
          "value": 2,
          "members": [
            "20000003",
            "20000004"
          ]
        },
        {
          "ts": 1786222440000,
          "end_ts": 1786222441000,
          "value": 2,
          "members": [
            "20000006",
            "20000007"
          ]
        },
        {
          "ts": 1786228740000,
          "end_ts": 1786228741000,
          "value": 2,
          "members": [
            "20000009",
            "20000010"
          ]
        },
        {
          "ts": 1786235040000,
          "end_ts": 1786235041000,
          "value": 2,
          "members": [
            "20000001",
            "20000012"
          ]
        },
        {
          "ts": 1786241340000,
          "end_ts": 1786241341000,
          "value": 2,
          "members": [
            "20000003",
            "20000004"
          ]
        },
        {
          "ts": 1786247640000,
          "end_ts": 1786247641000,
          "value": 2,
          "members": [
            "20000006",
            "20000007"
          ]
        },
        {
          "ts": 1786253940000,
          "end_ts": 1786253941000,
          "value": 2,
          "members": [
            "20000009",
            "20000010"
          ]
        },
        {
          "ts": 1786276800000,
          "end_ts": 1786276801000,
          "value": 2,
          "members": [
            "20000001",
            "20000005"
          ]
        }
      ],
      "note": "同一秒里不同发送者的最大人数；共 28 秒出现过多人同秒"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 9.0,
        "d": "06-13 08:00 · 9 人同秒",
        "x": {
          "second": 1781308800,
          "people": 9
        }
      }
    }
  }
}
```

## 128 · rec.copyPaste · 复制粘贴怪

本项计算：先在全群按strip后相同正文分组，正文长度与全群重复次数达阈值则保留，再给每条的作者+1；个人v为参与这些重复正文的消息条数。无需本人重复同一正文，也不限接续或时间窗。

共享数据：`message_facts`；指标：`message.contentRepetition`；指标读数单位：次/比例。

共享公式：非空去首尾空白正文频次、复制段与文本重复率

配方操作：`record:copyPaste`；实参绑定：`{"min_chars": "$threshold.rec.copy_min_chars", "min_hits": "$threshold.rec.copy_min_hits"}`。

解读：消息纪录与个人自己的高光时刻使用相同证据。 边界：纪录只描述所选数据，不推断行为动机。

可调参数：`threshold.rec.copy_min_chars`、`threshold.rec.copy_min_hits`。

指标实现：[app/measure/metric_messages.py:200](../app/measure/metric_messages.py#L200)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 82
      }
    },
    "facts": {
      "note": "正文 ≥10 字且被发过 ≥2 次的段子：27 组；最大一组 79 条「这个译者换人了，语气完全不一样」",
      "total": 27
    }
  }
}
```

## 129 · rec.repetitive · 最重复的人

本项计算：仅非空去首尾空白正文：1−不同正文种数/非空正文条数；图片等空正文不进入分母。

共享数据：`message_facts`；指标：`message.contentRepetition`；指标读数单位：次/比例。

共享公式：非空去首尾空白正文频次、复制段与文本重复率

配方操作：`record:repetitive`；实参绑定：`{"min_chars": 40, "min_hits": 2}`。

解读：仅非空去首尾空白正文：1−不同正文种数/非空正文条数；图片等空正文不进入分母。 边界：纪录只描述所选数据，不推断行为动机。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metric_messages.py:200](../app/measure/metric_messages.py#L200)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 21,
        "v": 0.5468164794007491,
        "d": "54.7%"
      }
    },
    "facts": {
      "note": "文本重复率 = 1 − 不同非空正文数 ÷ 非空正文条数；无正文媒体不参与；只算发言 ≥21 条的人",
      "total": 17
    }
  }
}
```

## 130 · rec.topText · 最高频文本

本项计算：群级strip正文完全相同计频，仅保留次数>1；个人每次重建全群候选，再数自己在候选中的最高频文本；v为自己的命中次数。

共享数据：`message_facts`；指标：`message.contentRepetition`；指标读数单位：次/比例。

共享公式：非空去首尾空白正文频次、复制段与文本重复率

配方操作：`record:topText`；实参绑定：`{"min_chars": 40, "min_hits": 2}`。

解读：消息纪录与个人自己的高光时刻使用相同证据。 边界：纪录只描述所选数据，不推断行为动机。

可调参数：无。

指标实现：[app/measure/metric_messages.py:200](../app/measure/metric_messages.py#L200)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "rank",
    "row": {
      "刚进群，大家好": {
        "v": 4,
        "x": {
          "label": "刚进群，大家好"
        }
      }
    },
    "facts": {
      "note": "完全相同（去掉首尾空白）的正文：131 种被发过不止一次",
      "total": 131
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 10.0,
        "d": "我觉得是这样 · 10 次",
        "x": {
          "text": "我觉得是这样",
          "matching": 79,
          "group": 131
        }
      }
    }
  }
}
```

## 131 · rec.imageBurst · 一分钟发图纪录

本项计算：每人滑动窗口内图片张数的最大值排行；达标窗口次数只作补充，重叠窗口不是独立爆发事件。

共享数据：`message_facts`；指标：`message.imageBursts`；指标读数单位：次。

共享公式：以每条图为起点的同人定长窗口图片数达到门槛的次数，重叠窗口分别计数

配方操作：`record:imageBurst`；实参绑定：`{"seconds": "$threshold.rec.burst_window_seconds", "minimum": "$threshold.rec.burst_min_images"}`。

解读：每人滑动窗口内图片张数的最大值排行；达标窗口次数只作补充，重叠窗口不是独立爆发事件。 边界：纪录只描述所选数据，不推断行为动机。

可调参数：`threshold.rec.burst_window_seconds`、`threshold.rec.burst_min_images`。

指标实现：[app/measure/metric_messages.py:319](../app/measure/metric_messages.py#L319)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 0.0,
        "x": {
          "windows": 0
        }
      }
    },
    "facts": {
      "note": "60 秒内连发 ≥5 张图算一次；最猛的一次 6 张（许知白）",
      "total": 2
    }
  }
}
```

## 132 · rec.sameMillisecond · 同一毫秒连发

本项计算：全群相邻两条timestamp_ms完全相同则后条作者+1；不要求两条同一作者，且导出整秒精度会制造大量相同时间。

共享数据：`message_facts`；指标：`message.records`；指标读数单位：字/人/次。

共享公式：最长文本、同秒参与、相邻同毫秒、单条 Unicode 切簇最大数

配方操作：`record:sameMillisecond`；实参绑定：`{}`。

解读：消息纪录与个人自己的高光时刻使用相同证据。 边界：纪录只描述所选数据，不推断行为动机。

可调参数：无。

指标实现：[app/measure/metric_messages.py:239](../app/measure/metric_messages.py#L239)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 18
      }
    },
    "facts": {
      "note": "相邻两条消息时间戳完全相同：共 83 次（导出精度可能影响这个数）",
      "total": 83
    }
  }
}
```

## 133 · cmp.stability · 月榜常驻

本项计算：每个自然月按发言量取topN成员，按人计入榜月份数；不是只统计冠军更换。

共享数据：`temporal`；指标：`activity.monthLeaders`；指标读数单位：次/月。

共享公式：按月对成员消息数排序，汇总前 N 名出现次数及每月冠军

配方操作：`comparison:stability`；实参绑定：`{"top": "$threshold.cmp.stability_top", "sort_keys": "@sort_keys"}`。

解读：每月前若干名成员的出现次数。 边界：只统计有发言的月份。

可调参数：`threshold.cmp.stability_top`。

指标实现：[app/measure/metric_calendar.py:92](../app/measure/metric_calendar.py#L92)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "v": 7
      }
    },
    "facts": {
      "note": "每月前 10 名：8 个月里出现过 15 人，其中 3 人月月上榜",
      "total": 8
    }
  }
}
```

## 134 · cmp.oneDayKing · 一日之王

本项计算：单成员×自然日消息数，保留前20个组合，并给每个人自己的峰值日。

共享数据：`temporal`；指标：`activity.dailyRecord`；指标读数单位：条。

共享公式：成员逐日消息数的个人峰值及全群最高纪录

配方操作：`comparison:one_day_king`；实参绑定：`{}`。

解读：单成员×自然日消息数，保留前20个组合，并给每个人自己的峰值日。 边界：

可调参数：无。

指标实现：[app/measure/metric_calendar.py:58](../app/measure/metric_calendar.py#L58)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "record",
    "row": {
      ".": {
        "v": 40,
        "x": {
          "pid": "20000010",
          "ts": 1796400000000,
          "text": "2026-12-05"
        }
      }
    },
    "facts": {
      "note": "全年单人单日条数的最高纪录；一共统计了 18 个人、1121 个「人 × 天」组合",
      "records": [
        {
          "pid": "20000001",
          "ts": 1796400000000,
          "end_ts": 1796486400000,
          "value": 40
        },
        {
          "pid": "20000002",
          "ts": 1796400000000,
          "end_ts": 1796486400000,
          "value": 40
        },
        {
          "pid": "20000003",
          "ts": 1796400000000,
          "end_ts": 1796486400000,
          "value": 40
        },
        {
          "pid": "20000004",
          "ts": 1796400000000,
          "end_ts": 1796486400000,
          "value": 40
        },
        {
          "pid": "20000005",
          "ts": 1796400000000,
          "end_ts": 1796486400000,
          "value": 40
        },
        {
          "pid": "20000006",
          "ts": 1796400000000,
          "end_ts": 1796486400000,
          "value": 40
        },
        {
          "pid": "20000007",
          "ts": 1796400000000,
          "end_ts": 1796486400000,
          "value": 40
        },
        {
          "pid": "20000008",
          "ts": 1796400000000,
          "end_ts": 1796486400000,
          "value": 40
        },
        {
          "pid": "20000009",
          "ts": 1796400000000,
          "end_ts": 1796486400000,
          "value": 40
        },
        {
          "pid": "20000010",
          "ts": 1796400000000,
          "end_ts": 1796486400000,
          "value": 40
        },
        {
          "pid": "20000011",
          "ts": 1796400000000,
          "end_ts": 1796486400000,
          "value": 40
        },
        {
          "pid": "20000012",
          "ts": 1796400000000,
          "end_ts": 1796486400000,
          "value": 40
        },
        {
          "pid": "20000013",
          "ts": 1796400000000,
          "end_ts": 1796486400000,
          "value": 40
        },
        {
          "pid": "20000014",
          "ts": 1796400000000,
          "end_ts": 1796486400000,
          "value": 40
        },
        {
          "pid": "20000015",
          "ts": 1796400000000,
          "end_ts": 1796486400000,
          "value": 40
        },
        {
          "pid": "20000016",
          "ts": 1796400000000,
          "end_ts": 1796486400000,
          "value": 40
        },
        {
          "pid": "20000002",
          "ts": 1781280000000,
          "end_ts": 1781366400000,
          "value": 33
        },
        {
          "pid": "20000004",
          "ts": 1783612800000,
          "end_ts": 1783699200000,
          "value": 28
        },
        {
          "pid": "20000002",
          "ts": 1783612800000,
          "end_ts": 1783699200000,
          "value": 26
        },
        {
          "pid": "20000002",
          "ts": 1786204800000,
          "end_ts": 1786291200000,
          "value": 26
        }
      ]
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 40.0,
        "d": "2026-12-05 · 40 条",
        "x": {
          "day": 20792,
          "days": 92
        }
      }
    }
  }
}
```

## 135 · cmp.imageTextRatio · 图文比

本项计算：个人图片资源出现次数除以本人消息数，比较发送资源次数和消息量；一条消息可含多图，数值可超过100%，不能称图片消息占比。

共享数据：`message_facts`；指标：`message.summary`；指标读数单位：条/字/比例。

共享公式：成员消息数、字数、平均长度、资源次数比、标点密度与句尾词频

配方操作：`message:imageTextRatio`；实参绑定：`{}`。

解读：资源出现次数与消息总数对照。 边界：一条可以包含多个资源，比例可能超过 100%，不是含图消息率。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metric_messages.py:14](../app/measure/metric_messages.py#L14)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 21,
        "v": 0.12080536912751678,
        "d": "12.1%"
      }
    },
    "facts": {
      "note": "图、贴纸与 QQ 表情出现次数 ÷ 总消息条数；全群 14.2%（一条可含多个资源）",
      "total": 17
    }
  }
}
```

## 136 · cmp.monthlyChampion · 月度冠军

本项计算：按年月统计冠军并附每月前三位；同条数为并列，稳定成员顺序决定截断名额。个人仍统计夺冠次数。

共享数据：`temporal`；指标：`activity.monthLeaders`；指标读数单位：次/月。

共享公式：按月对成员消息数排序，汇总前 N 名出现次数及每月冠军

配方操作：`comparison:monthly_champion`；实参绑定：`{"top": 10, "sort_keys": "@sort_keys"}`。

解读：按年月统计冠军并附每月前三位；同条数为并列，稳定成员顺序决定截断名额。个人仍统计夺冠次数。 边界：同条数沿用稳定身份排序规则。

可调参数：无。

指标实现：[app/measure/metric_calendar.py:92](../app/measure/metric_calendar.py#L92)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "calendar",
    "row": {
      "2026-05": {
        "v": 39,
        "x": {
          "x": "2026-05",
          "pid": "20000003"
        }
      }
    },
    "facts": {
      "note": "8 个月的冠军一共换过 6 个人",
      "podium": [
        {
          "month": "2026-05",
          "members": [
            {
              "pid": "20000003",
              "count": 39
            },
            {
              "pid": "20000013",
              "count": 39
            },
            {
              "pid": "20000002",
              "count": 37
            }
          ]
        },
        {
          "month": "2026-06",
          "members": [
            {
              "pid": "20000018",
              "count": 102
            },
            {
              "pid": "20000002",
              "count": 70
            },
            {
              "pid": "20000001",
              "count": 57
            }
          ]
        },
        {
          "month": "2026-07",
          "members": [
            {
              "pid": "20000004",
              "count": 80
            },
            {
              "pid": "20000001",
              "count": 67
            },
            {
              "pid": "20000002",
              "count": 65
            }
          ]
        },
        {
          "month": "2026-08",
          "members": [
            {
              "pid": "20000008",
              "count": 64
            },
            {
              "pid": "20000003",
              "count": 59
            },
            {
              "pid": "20000007",
              "count": 58
            }
          ]
        },
        {
          "month": "2026-09",
          "members": [
            {
              "pid": "20000004",
              "count": 42
            },
            {
              "pid": "20000005",
              "count": 41
            },
            {
              "pid": "20000006",
              "count": 39
            }
          ]
        },
        {
          "month": "2026-10",
          "members": [
            {
              "pid": "20000007",
              "count": 37
            },
            {
              "pid": "20000012",
              "count": 36
            },
            {
              "pid": "20000004",
              "count": 35
            }
          ]
        },
        {
          "month": "2026-11",
          "members": [
            {
              "pid": "20000010",
              "count": 18
            },
            {
              "pid": "20000011",
              "count": 18
            },
            {
              "pid": "20000007",
              "count": 16
            }
          ]
        },
        {
          "month": "2026-12",
          "members": [
            {
              "pid": "20000003",
              "count": 42
            },
            {
              "pid": "20000001",
              "count": 41
            },
            {
              "pid": "20000002",
              "count": 41
            }
          ]
        }
      ]
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 0.0,
        "d": "0 次"
      }
    }
  }
}
```

## 137 · cmp.halfYear · 前半段 vs 后半段

本项计算：按报告自然日数取中点，分前半段/后半段；分别求条数/字数/参与人数/人均等并比较百分比；不是自然年半年。个人比自身前后条数。

共享数据：`temporal`；指标：`activity.halfPeriod`；指标读数单位：条/人/字。

共享公式：报告天数中点前后消息数、字数、人数及个人变化率

配方操作：`comparison:half_year`；实参绑定：`{"start_day": "@start_day", "end_day": "@end_day"}`。

解读：报告期间对半后的规模对照。 边界：前后天数可能相差一天，不是自然半年度。

可调参数：`threshold.cmp.change_min_month`。

指标实现：[app/measure/metric_calendar.py:108](../app/measure/metric_calendar.py#L108)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "pairs",
    "row": {
      "消息条数": {
        "v": -19.4,
        "x": {
          "metric": "消息条数",
          "before": 2096.0,
          "after": 1690.0,
          "unit": "条"
        }
      }
    },
    "facts": {
      "note": "按天数对半分：前半段 2026-05-01 至 2026-08-17（109 天），后半段 2026-08-18 至 2026-12-05（110 天）；变化相对前半段计算",
      "firstDays": 109,
      "secondDays": 110,
      "middleDate": "2026-08-18"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 187,
        "minN": 20,
        "v": -40.6,
        "d": "前 109 天 187 条 → 后 111 条",
        "x": {
          "before": 187,
          "after": 111,
          "middle": 20683
        }
      }
    }
  }
}
```

## 138 · play.undercover · 谁是卧底

本项计算：个人取长度≥2的分词计频得p，全群质量筛选词频归一得q；v=Σp(w)·ln(p(w)/q(w))，q缺词用1e−9兜底，保留4位小数。个人发言达本项阈值且词出现≥20才求值；两边词表不完全一致，分值受缺词兜底影响，不等同标准同词表KL或真实卧底身份。

共享数据：`language_facts`；指标：`language.divergence`；指标读数单位：次/比例。

共享公式：个人内容词分布相对全群词频分布的 KL 散度

配方操作：`play:undercover`；实参绑定：`{"frequencies": "@frequencies"}`。

解读：个人取长度≥2的分词计频得p，全群质量筛选词频归一得q；v=Σp(w)·ln(p(w)/q(w))，q缺词用1e−9兜底，保留4位小数。个人发言达本项阈值且词出现≥20才求值；两边词表不完全一致，分值受缺词兜底影响，不等同标准同词表KL或真实卧底身份。 边界：娱乐性规则分类，不是心理测量；须展示样本不足和边界状态，不作人格诊断。

可调参数：`threshold.play.undercover_min_messages`、`analyze.use_stopwords`、`segment.user_dict_paths`、`analyze.extra_words`、`segment.use_hmm`、`segment.max_token_length`、`words.pmi_threshold`、`words.entropy_threshold`、`words.new_word_min_freq`、`words.merge_min_freq`、`words.merge_min_prob`、`words.merge_max_len`、`words.max_ngram`、`words.enable_merge`、`analyze.top_words`、`words.min_word_len`、`words.max_word_len`、`words.min_freq`、`words.single_min_solo_ratio`、`words.single_min_solo_count`、`collapse.window_seconds`、`collapse.max_skipped`、`collapse.min_count`、`collapse.min_chars`、`collapse.max_chars`、`analyze.collapse_repeats`。

指标实现：[app/measure/metric_language.py:170](../app/measure/metric_language.py#L170)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "rank",
    "row": {
      "20000001": {
        "v": 3.9545,
        "n": 298,
        "minN": 50,
        "x": {
          "messages": 298,
          "words": 693,
          "distinct": 175,
          "minimumMessages": 50,
          "minimumWords": 20
        }
      }
    },
    "facts": {
      "note": "用词分布与全群分布的 KL 散度；发言 ≥50 条且内容词样本 ≥20 个",
      "total": 15
    }
  }
}
```

## 139 · play.mbti · 群聊行为字母卡

本项计算：四轴EI=(@次数+引用数)/消息数，SN=≥长文阈值消息数/消息数，TF=(图片+贴纸+QQ表情+商城表情)数/消息数，JP=个人活跃日/全群活跃日。至少4位达标成员，各轴≥中位数取前字母E/S/T/J，否则I/N/F/P，近中位阈值标edge；高长文率实际取S，高视觉率实际取T，与文字端点说明相反。类型在x.type，没有连续分值v；非心理测量。

共享数据：`member_facts`；指标：`member.playfulTypes`；指标读数单位：类型。

共享公式：群内中位数切分四轴；不足四位样本充分成员不分类

配方操作：`member:mbti`；实参绑定：`{"floor": "@active_floor", "long_chars": "$threshold.play.mbti_long_chars", "edge_ratio": "$threshold.play.mbti_edge_ratio"}`。

解读：四轴EI=(@次数+引用数)/消息数，SN=≥长文阈值消息数/消息数，TF=(图片+贴纸+QQ表情+商城表情)数/消息数，JP=个人活跃日/全群活跃日。至少4位达标成员，各轴≥中位数取前字母E/S/T/J，否则I/N/F/P，近中位阈值标edge；高长文率实际取S，高视觉率实际取T，与文字端点说明相反。类型在x.type，没有连续分值v；非心理测量。 边界：娱乐性的群内相对分组，不是心理学人格测验。

可调参数：`threshold.play.mbti_long_chars`、`threshold.play.mbti_edge_ratio`、`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metric_members.py:111](../app/measure/metric_members.py#L111)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 21,
        "x": {
          "type": "ISFJ",
          "edge": false,
          "axes": {
            "EI": 0.057,
            "SN": 0.0268,
            "TF": 0.1208,
            "JP": 0.4767
          },
          "value": "ISFJ",
          "messageCount": 298
        }
      }
    },
    "facts": {
      "note": "四轴按群内中位数切分：主动 @/回复占比高记 E，长文占比高记 S，视觉资源/消息比高记 T，活跃日占比高记 J，低者分别 I/N/F/P。发言 <21 条标未定，距切点 <10% 标边界型（11 人）；行为字母卡，不是心理测验",
      "cutoffs": {
        "EI": 0.0866,
        "SN": 0.0179,
        "TF": 0.1367,
        "JP": 0.3679
      },
      "cohortPeople": 17,
      "typeGroups": [
        {
          "label": "ENFP",
          "people": 1,
          "examples": [
            "20000012"
          ]
        },
        {
          "label": "ENTJ",
          "people": 3,
          "examples": [
            "20000005",
            "20000006",
            "20000008"
          ]
        },
        {
          "label": "ENTP",
          "people": 1,
          "examples": [
            "20000010"
          ]
        },
        {
          "label": "ESFJ",
          "people": 2,
          "examples": [
            "20000003",
            "20000011"
          ]
        },
        {
          "label": "ESTJ",
          "people": 2,
          "examples": [
            "20000004",
            "20000007"
          ]
        },
        {
          "label": "INFJ",
          "people": 1,
          "examples": [
            "20000002"
          ]
        },
        {
          "label": "INFP",
          "people": 1,
          "examples": [
            "20000018"
          ]
        },
        {
          "label": "INTP",
          "people": 1,
          "examples": [
            "20000013"
          ]
        },
        {
          "label": "ISFJ",
          "people": 1,
          "examples": [
            "20000001"
          ]
        },
        {
          "label": "ISFP",
          "people": 2,
          "examples": [
            "20000015",
            "20000016"
          ]
        },
        {
          "label": "ISTP",
          "people": 2,
          "examples": [
            "20000009",
            "20000014"
          ]
        }
      ]
    }
  }
}
```

## 140 · struct.pareto · 二八分布

本项计算：至少5位有发言成员，按消息降序取max(1,round(人数×20%))人；群级v=头部条数÷总量×100（1位小数），detail列总人数、头部人数、头部条数。round采用Python舍入规则，不是ceil。

共享数据：`temporal`；指标：`activity.structure`；指标读数单位：比例/bit。

共享公式：消息份额的基尼、HHI、前20%份额和小时熵

配方操作：`structure:pareto`；实参绑定：`{}`。

解读：至少5位有发言成员，按消息降序取max(1,round(人数×20%))人；群级v=头部条数÷总量×100（1位小数），detail列总人数、头部人数、头部条数。round采用Python舍入规则，不是ceil。 边界：描述本报告的分布形状，不作群体健康、平等程度或现实社交关系的价值判断。

可调参数：无。

指标实现：[app/measure/metric_structure.py:9](../app/measure/metric_structure.py#L9)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "stat",
    "row": {
      ".": {
        "v": 33.3,
        "d": "33.3%"
      }
    },
    "facts": {
      "note": "18 人里前 4 人（前 20%）说了 1262 条，占 33.3%"
    },
    "detail": [
      {
        "key": "0",
        "cell": {
          "v": 18,
          "d": "18 人",
          "x": {
            "label": "人数"
          }
        }
      },
      {
        "key": "1",
        "cell": {
          "v": 4,
          "d": "4 人",
          "x": {
            "label": "前 20%"
          }
        }
      },
      {
        "key": "2",
        "cell": {
          "v": 1262,
          "d": "1262 条",
          "x": {
            "label": "他们占的条数"
          }
        }
      }
    ]
  }
}
```

## 141 · hist.necro · 隔了很久的引用

本项计算：可定位且早于引用的原消息距引用的天数，保留最长20次与双方正文摘录；个人归到原消息作者。

共享数据：`relation_facts`；指标：`relation.archaeology`；指标读数单位：天。

共享公式：有效引用原消息和回复时间差，群级与个人最大值

配方操作：`history:necro`；实参绑定：`{}`。

解读：可定位且早于引用的原消息距引用的天数，保留最长20次与双方正文摘录；个人归到原消息作者。 边界：引用、系统事件和类型仅在导出可解析范围内计数，缺失字段不应推断为没有发生。

可调参数：无。

指标实现：[app/measure/metric_history.py:31](../app/measure/metric_history.py#L31)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "record",
    "row": {
      ".": {
        "v": 69.97,
        "x": {
          "pid": "20000003",
          "replyPid": "20000011",
          "ts": 1777642616500,
          "sample": "啊这",
          "days": 69.97434606481481
        }
      }
    },
    "facts": {
      "records": [
        {
          "value": 69.97,
          "pid": "20000011",
          "sourcePid": "20000003",
          "ts": 1777642616500,
          "end_ts": 1783688400000,
          "text": "原消息：啊这\n引用回复：翻到两个月前这条，突然有话说"
        },
        {
          "value": 5.54,
          "pid": "20000006",
          "sourcePid": "20000006",
          "ts": 1787965716251,
          "end_ts": 1788444098000,
          "text": "原消息：这本书我吹爆 😂😂\n引用回复：同意 确实"
        },
        {
          "value": 4.93,
          "pid": "20000001",
          "sourcePid": "20000012",
          "ts": 1785421760448,
          "end_ts": 1785847388000,
          "text": "原消息：awsl\n引用回复：同意 。。。"
        },
        {
          "value": 4.67,
          "pid": "20000003",
          "sourcePid": "20000011",
          "ts": 1787920153265,
          "end_ts": 1788323887000,
          "text": "原消息：笑死\n引用回复：同意 太真实了"
        },
        {
          "value": 4.08,
          "pid": "20000005",
          "sourcePid": "20000005",
          "ts": 1781704743905,
          "end_ts": 1782056941247,
          "text": "原消息：笑死\n引用回复：同意 说句题外话，"
        },
        {
          "value": 4.04,
          "pid": "20000011",
          "sourcePid": "20000013",
          "ts": 1785588198226,
          "end_ts": 1785937536922,
          "text": "原消息：……\n引用回复：同意 yyds"
        },
        {
          "value": 4.03,
          "pid": "20000012",
          "sourcePid": "20000013",
          "ts": 1792586376414,
          "end_ts": 1792934415101,
          "text": "原消息：读完了 🎉\n引用回复：同意 新来的朋友先"
        },
        {
          "value": 4.0,
          "pid": "20000012",
          "sourcePid": "20000012",
          "ts": 1792244014788,
          "end_ts": 1792589896000,
          "text": "原消息：啊这\n引用回复：同意 yyds"
        },
        {
          "value": 3.7,
          "pid": "20000007",
          "sourcePid": "20000007",
          "ts": 1781176645843,
          "end_ts": 1781496653000,
          "text": "原消息：\n引用回复：同意 笑死"
        },
        {
          "value": 3.5,
          "pid": "20000004",
          "sourcePid": "20000005",
          "ts": 1783570830002,
          "end_ts": 1783873221307,
          "text": "原消息：今晚八点老地方读书会，来不来\n引用回复：同意 好"
        },
        {
          "value": 3.41,
          "pid": "20000007",
          "sourcePid": "20000013",
          "ts": 1778991382000,
          "end_ts": 1779286371462,
          "text": "原消息：这个译者换人了，语气完全不一样\n引用回复：同意 有没有人跟我"
        },
        {
          "value": 3.06,
          "pid": "20000008",
          "sourcePid": "20000004",
          "ts": 1788963119221,
          "end_ts": 1789227871293,
          "text": "原消息：收到\n引用回复：同意 说句题外话，"
        },
        {
          "value": 3.06,
          "pid": "20000005",
          "sourcePid": "20000005",
          "ts": 1784384445794,
          "end_ts": 1784648711803,
          "text": "原消息：我承认我看不懂最后两章\n引用回复：同意 这个译者换人"
        },
        {
          "value": 3.05,
          "pid": "20000007",
          "sourcePid": "20000007",
          "ts": 1780232838024,
          "end_ts": 1780496410789,
          "text": "原消息：这个译者换人了，语气完全不一样\n引用回复：同意 我先把上个月"
        },
        {
          "value": 3.03,
          "pid": "20000011",
          "sourcePid": "20000004",
          "ts": 1791210327025,
          "end_ts": 1791471986962,
          "text": "原消息：\n引用回复：同意 在的"
        },
        {
          "value": 3.01,
          "pid": "20000006",
          "sourcePid": "20000006",
          "ts": 1790772521282,
          "end_ts": 1791032192806,
          "text": "原消息：\n引用回复：同意 太真实了"
        },
        {
          "value": 3.01,
          "pid": "20000006",
          "sourcePid": "20000006",
          "ts": 1784981769470,
          "end_ts": 1785241436868,
          "text": "原消息：有没有人跟我一样，读着读着就开始发呆\n引用回复：同意 好"
        },
        {
          "value": 2.98,
          "pid": "20000007",
          "sourcePid": "20000009",
          "ts": 1786292088762,
          "end_ts": 1786549691170,
          "text": "原消息：\n引用回复：同意 (╯‵□′)"
        },
        {
          "value": 2.98,
          "pid": "20000011",
          "sourcePid": "20000009",
          "ts": 1786292088762,
          "end_ts": 1786549545000,
          "text": "原消息：\n引用回复：同意 有人看过他早"
        },
        {
          "value": 2.93,
          "pid": "20000001",
          "sourcePid": "20000002",
          "ts": 1785937779438,
          "end_ts": 1786190981746,
          "text": "原消息：周五的场子我订了，老规矩靠窗那桌\n引用回复：同意 笑死"
        }
      ],
      "note": "被回复的消息距自己发出多久；共 211 次有效回溯"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 1.15,
        "d": "沈砚 隔了 1.1 天才回他",
        "x": {
          "ref": 2346,
          "times": 11,
          "replyPid": "20000001"
        }
      }
    }
  }
}
```

## 142 · hist.types · 消息类型演化

本项计算：按YYYY-MM和标准消息类型计数，v为当月总数，x中各类百分比/次数；个人投影是自己最多消息类型及数量。

共享数据：`event_facts`；指标：`event.summary`；指标读数单位：次/比例。

共享公式：系统事件、撤回以及月度类型计数与份额

配方操作：`history:types`；实参绑定：`{}`。

解读：按YYYY-MM和标准消息类型计数，v为当月总数，x中各类百分比/次数；个人投影是自己最多消息类型及数量。 边界：引用、系统事件和类型仅在导出可解析范围内计数，缺失字段不应推断为没有发生。

可调参数：无。

指标实现：[app/measure/metric_history.py:8](../app/measure/metric_history.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "series",
    "row": {
      "2026-05": {
        "v": 407,
        "x": {
          "text": 87.7,
          "image": 4.4,
          "sticker": 2.9,
          "face": 4.9,
          "card": 0.0,
          "forward": 0.0,
          "video": 0.0,
          "audio": 0.0,
          "file": 0.0,
          "system": 0.0,
          "wallet": 0.0,
          "empty": 0.0,
          "counts": {
            "text": 357,
            "image": 18,
            "face": 20,
            "sticker": 12
          }
        }
      }
    },
    "facts": {
      "note": "每条是当月各类型占比（%）；占比最高的四类：文字 89.6%、表情 5.8%、图片 2.7%、贴纸 1.5%"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 267.0,
        "d": "文字 · 267 条",
        "x": {
          "kind": "text",
          "kinds": 7,
          "total": 298
        }
      }
    }
  }
}
```

## 143 · hist.system · 系统消息史

本项计算：从原始可见事件按系统子类型/事件类型计次数及历史信息；个人取与自己相关的系统事件数，不证明完整进退群历史。

共享数据：`event_facts`；指标：`event.summary`；指标读数单位：次/比例。

共享公式：系统事件、撤回以及月度类型计数与份额

配方操作：`history:system`；实参绑定：`{}`。

解读：从原始可见事件按系统子类型/事件类型计次数及历史信息；个人取与自己相关的系统事件数，不证明完整进退群历史。 边界：引用、系统事件和类型仅在导出可解析范围内计数，缺失字段不应推断为没有发生。

可调参数：无。

指标实现：[app/measure/metric_history.py:8](../app/measure/metric_history.py#L8)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "dist",
    "row": {
      "戳一戳": {
        "v": 12,
        "x": {
          "label": "戳一戳"
        }
      }
    },
    "facts": {
      "note": "报告范围内 3811 条消息里系统事件 20 条，占 0.5%"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 2.0,
        "d": "「戳一戳」2 次",
        "x": {
          "event": "戳一戳",
          "total": 10
        }
      }
    }
  }
}
```

## 144 · cross.cardCrowd · 卡片×人群

本项计算：按成员计有卡片标题或URL的消息数，share=卡片条数÷自己的总发言数×100；不是先推断某类人口特征。

共享数据：`resource_facts`；指标：`resource.cardCrowd`；指标读数单位：次/比例/秒。

共享公式：每人卡片条数和占本人消息份额

配方操作：`cross:cardCrowd`；实参绑定：`{"counts": "@counts"}`。

解读：按成员计有卡片标题或URL的消息数，share=卡片条数÷自己的总发言数×100；不是先推断某类人口特征。 边界：按观察到的消息行为分组作描述性对比；分组相关性不能解释为关系强弱或因果。

可调参数：无。

指标实现：[app/measure/metric_cross.py:94](../app/measure/metric_cross.py#L94)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "pairs",
    "row": {
      "sha256:796818c150b1f6385d7ad851cc28ca7bb880781b111d51970e13ca488ee86673": {
        "v": 2,
        "x": {
          "from": "20000001",
          "share": 0.7
        }
      }
    },
    "facts": {
      "note": "卡片消息最多的人；share 是他自己发言里卡片占的比例"
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "v": 2,
        "d": "发过 2 条卡片",
        "x": {
          "total": 298
        }
      }
    }
  }
}
```

## 145 · cross.lengthCrowd · 长度×人群

本项计算：达标活跃成员按消息数中位数分多/少两组（并列不拆），每组v=总字数÷总条数；个人为自身均长。

共享数据：`member_facts`；指标：`cross.cohorts`；指标读数单位：次/比例/秒。

共享公式：成员中位数/头衔/冷场首尾四分位分组及其完整分母

配方操作：`cross:lengthCrowd`；实参绑定：`{"mode": "length", "floor": "@active_floor", "seconds": 1800}`。

解读：达标活跃成员按消息数中位数分多/少两组（并列不拆），每组v=总字数÷总条数；个人为自身均长。 边界：按观察到的消息行为分组作描述性对比；分组相关性不能解释为关系强弱或因果。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metric_cross.py:9](../app/measure/metric_cross.py#L9)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "compare",
    "row": {
      "left": {
        "v": 8.6,
        "x": {
          "people": 9,
          "messages": 2551,
          "average": 283.4,
          "charsPerMessage": 8.6,
          "members": [
            "20000001",
            "20000002",
            "20000003",
            "20000004",
            "20000005",
            "20000006",
            "20000007",
            "20000011",
            "20000012"
          ],
          "label": "发言多的那半"
        }
      }
    },
    "facts": {
      "note": "按活跃者发言条数中位数（233 条）分组，比较各组平均每条字数；同条数的人留在同组",
      "sampleFloor": 21
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "n": 298,
        "minN": 21,
        "v": 10.859,
        "d": "平均 10.9 字/条",
        "x": {
          "messages": 298
        }
      }
    }
  }
}
```

## 146 · cross.botHuman · 机器人×人类

本项计算：在同一报告消息/成员范围内临时保留机器人，再按检测名单划机器人/人类计数；个人为自己占人类消息份额，机器人标不适用。

共享数据：`bot_population`；指标：`population.comparison`；指标读数单位：次/比例/秒。

共享公式：同一报告筛选下暂保留机器人，两个互斥人群的消息数与份额

配方操作：`cross:botHuman`；实参绑定：`{}`。

解读：在同一报告消息/成员范围内临时保留机器人，再按检测名单划机器人/人类计数；个人为自己占人类消息份额，机器人标不适用。 边界：按观察到的消息行为分组作描述性对比；分组相关性不能解释为关系强弱或因果。

可调参数：`samples.factor`、`samples.minimum`、`samples.maximum`。

指标实现：[app/measure/metric_cross.py:106](../app/measure/metric_cross.py#L106)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "compare",
    "row": {
      "left": {
        "v": 12,
        "x": {
          "label": "机器人",
          "people": 1,
          "share": 0.00315955766192733
        }
      }
    },
    "facts": {
      "note": "按同一时间、成员和消息类型筛选统计；此诊断对比暂保留被识别的机器人，两个群体互不重叠。",
      "totalMessages": 3798
    }
  },
  "personal": {
    "subject": "person",
    "shape": "person",
    "row": {
      "20000001": {
        "v": 7.871,
        "n": 298,
        "minN": 21,
        "x": {
          "messages": 298,
          "humanMessages": 3786
        }
      }
    }
  }
}
```

## 147 · cross.repeatNet · 复读×人群

本项计算：配方 cross.repeatNet 引用共享指标 repeat.coParticipation；数据集 repeat_facts。公式：同一复读事件每位成员计一次，每对不同成员共同参与计一次。操作：network。参数：{}。节点数和边权的含义不同；展示应限制可见节点。

共享数据：`repeat_facts`；指标：`repeat.coParticipation`；指标读数单位：段。

共享公式：同一复读事件每位成员计一次，每对不同成员共同参与计一次

配方操作：`network`；实参绑定：`{}`。

解读：同一份共同参与表画关系图；节点是参与段数，边是共同段数。 边界：节点数和边权的含义不同；展示应限制可见节点。

可调参数：`repeat.window_seconds`、`repeat.max_skipped`、`repeat.min_chars`、`repeat.max_chars`、`repeat.min_event_count`。

指标实现：[app/measure/metrics.py:141](../app/measure/metrics.py#L141)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "graph",
    "row": {
      "20000001": {
        "v": 9
      }
    },
    "facts": {
      "note": "同一段复读每人计一次，每对成员共同参与计一次；共 71 组关系"
    },
    "edge": {
      "key": "sha256:52f3376b7b9deb18ba8f2e350d090505a18b3611e98f3cb744093fdc490259ad",
      "source": "20000001",
      "target": "20000002",
      "v": 8
    }
  }
}
```

## 148 · qa.seqGap · seq 缺口

本项计算：所有原始可用整数seq取[min,max]，缺号=区间长度−不同seq数；缺口占比=缺号÷区间长度，不等于真实丢消息数量。

共享数据：`report_facts`；指标：`report.readings`；指标读数单位：条/比例/天。

共享公式：报告范围聚合与全导出质量观测的分母、比例和连续无记录日

配方操作：`report:qa.seqGap`；实参绑定：`{}`。

解读：所有原始可用整数seq取[min,max]，缺号=区间长度−不同seq数；缺口占比=缺号÷区间长度，不等于真实丢消息数量。 边界：质量检查基于整份导出；报告规模基于统一筛选范围。缺号与无记录不证明导出不完整。

可调参数：无。

指标实现：[app/measure/metric_report.py:6](../app/measure/metric_report.py#L6)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "meta",
    "facts": {
      "note": "序号区间 1001–4969，应有 3969 条，实际 3823 个不同序号；缺号仅作质量提示"
    },
    "detail": [
      {
        "key": "0",
        "cell": {
          "v": 146,
          "x": {
            "label": "缺号条数",
            "ok": true
          },
          "d": "146 条"
        }
      },
      {
        "key": "1",
        "cell": {
          "v": 3.7,
          "x": {
            "label": "缺口占比",
            "ok": true
          },
          "d": "3.7%"
        }
      },
      {
        "key": "2",
        "cell": {
          "x": {
            "label": "序号区间",
            "ok": true,
            "value": "1001–4969"
          },
          "d": "1001–4969"
        }
      }
    ]
  }
}
```

## 149 · qa.emptyRef · 空引用

本项计算：在整份导出的消息ID集合中检查引用是否存在；报告时间/成员筛选不制造假缺失。引用无ID和ID无法找到分别记录，只能提示导出内不可定位。

共享数据：`report_facts`；指标：`report.readings`；指标读数单位：条/比例/天。

共享公式：报告范围聚合与全导出质量观测的分母、比例和连续无记录日

配方操作：`report:qa.emptyRef`；实参绑定：`{}`。

解读：在整份导出的消息ID集合中检查引用是否存在；报告时间/成员筛选不制造假缺失。引用无ID和ID无法找到分别记录，只能提示导出内不可定位。 边界：质量检查基于整份导出；报告规模基于统一筛选范围。缺号与无记录不证明导出不完整。

可调参数：无。

指标实现：[app/measure/metric_report.py:6](../app/measure/metric_report.py#L6)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "meta",
    "facts": {
      "note": "在整份导出中查找引用，报告筛选不制造假缺失"
    },
    "detail": [
      {
        "key": "0",
        "cell": {
          "v": 213,
          "x": {
            "label": "回复消息",
            "ok": true
          },
          "d": "213 条"
        }
      },
      {
        "key": "1",
        "cell": {
          "v": 1,
          "x": {
            "label": "空引用",
            "ok": true
          },
          "d": "1 条"
        }
      },
      {
        "key": "2",
        "cell": {
          "v": 99.5,
          "x": {
            "label": "解析率",
            "ok": true
          },
          "d": "99.5%"
        }
      }
    ]
  }
}
```

## 150 · qa.cardParse · 卡片解析失败

本项计算：原始标准类型为card的消息中，存在标题或URL视为可解析；解析率=有字段条数÷卡片条数，不校验全部卡片内容。

共享数据：`report_facts`；指标：`report.readings`；指标读数单位：条/比例/天。

共享公式：报告范围聚合与全导出质量观测的分母、比例和连续无记录日

配方操作：`report:qa.cardParse`；实参绑定：`{}`。

解读：原始标准类型为card的消息中，存在标题或URL视为可解析；解析率=有字段条数÷卡片条数，不校验全部卡片内容。 边界：质量检查基于整份导出；报告规模基于统一筛选范围。缺号与无记录不证明导出不完整。

可调参数：无。

指标实现：[app/measure/metric_report.py:6](../app/measure/metric_report.py#L6)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "meta",
    "facts": {
      "note": "卡片字段解析情况"
    },
    "detail": [
      {
        "key": "0",
        "cell": {
          "v": 6,
          "x": {
            "label": "卡片消息",
            "ok": true
          },
          "d": "6 条"
        }
      },
      {
        "key": "1",
        "cell": {
          "v": 6,
          "x": {
            "label": "取到标题或链接",
            "ok": true
          },
          "d": "6 条"
        }
      },
      {
        "key": "2",
        "cell": {
          "v": 100.0,
          "x": {
            "label": "解析率",
            "ok": true
          },
          "d": "100.0%"
        }
      }
    ]
  }
}
```

## 151 · qa.missingField · 字段缺失

本项计算：扫描原始消息的seq/正文/发送者/资源等字段，输出缺失或空值次数；不同字段的适用分母需要看详情标签。

共享数据：`report_facts`；指标：`report.readings`；指标读数单位：条/比例/天。

共享公式：报告范围聚合与全导出质量观测的分母、比例和连续无记录日

配方操作：`report:qa.missingField`；实参绑定：`{}`。

解读：扫描原始消息的seq/正文/发送者/资源等字段，输出缺失或空值次数；不同字段的适用分母需要看详情标签。 边界：质量检查基于整份导出；报告规模基于统一筛选范围。缺号与无记录不证明导出不完整。

可调参数：无。

指标实现：[app/measure/metric_report.py:6](../app/measure/metric_report.py#L6)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "meta",
    "facts": {
      "note": "全量 3823 条消息的字段填充情况；图片与系统消息没有正文是正常情况"
    },
    "detail": [
      {
        "key": "0",
        "cell": {
          "v": 0,
          "x": {
            "label": "无 QQ 号",
            "ok": true
          },
          "d": "0 条 · 0.0%"
        }
      },
      {
        "key": "1",
        "cell": {
          "v": 3823,
          "x": {
            "label": "无群名片",
            "ok": true
          },
          "d": "3,823 条 · 100.0%"
        }
      },
      {
        "key": "2",
        "cell": {
          "v": 3823,
          "x": {
            "label": "无昵称",
            "ok": true
          },
          "d": "3,823 条 · 100.0%"
        }
      }
    ]
  }
}
```

## 152 · qa.videoDuration · 视频时长全 0

本项计算：逐个读取视频资源的duration字段，统计缺失、零时长与有效时长；不把视频subtype误作时长，不据此推断真实播放情况。

共享数据：`report_facts`；指标：`report.readings`；指标读数单位：条/比例/天。

共享公式：报告范围聚合与全导出质量观测的分母、比例和连续无记录日

配方操作：`report:qa.videoDuration`；实参绑定：`{}`。

解读：逐个读取视频资源的duration字段，统计缺失、零时长与有效时长；不把视频subtype误作时长，不据此推断真实播放情况。 边界：质量检查基于整份导出；报告规模基于统一筛选范围。缺号与无记录不证明导出不完整。

可调参数：无。

指标实现：[app/measure/metric_report.py:6](../app/measure/metric_report.py#L6)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "meta",
    "facts": {
      "note": "视频资源实际时长字段的填充情况"
    },
    "detail": [
      {
        "key": "0",
        "cell": {
          "v": 2,
          "x": {
            "label": "视频消息",
            "ok": true
          },
          "d": "2 条"
        }
      },
      {
        "key": "1",
        "cell": {
          "v": 2,
          "x": {
            "label": "时长为空",
            "ok": false,
            "hint": "导出未提供时长时，不能分析视频长度"
          },
          "d": "2 条"
        }
      },
      {
        "key": "2",
        "cell": {
          "v": 100.0,
          "x": {
            "label": "占比",
            "ok": false
          },
          "d": "100.0%"
        }
      }
    ]
  }
}
```

## 153 · qa.systemShare · 系统消息占比

本项计算：原始消息is_system计数÷原始总消息数，列系统数/总数/比例；不受娱乐榜单过滤后分母替代。

共享数据：`report_facts`；指标：`report.readings`；指标读数单位：条/比例/天。

共享公式：报告范围聚合与全导出质量观测的分母、比例和连续无记录日

配方操作：`report:qa.systemShare`；实参绑定：`{}`。

解读：原始消息is_system计数÷原始总消息数，列系统数/总数/比例；不受娱乐榜单过滤后分母替代。 边界：质量检查基于整份导出；报告规模基于统一筛选范围。缺号与无记录不证明导出不完整。

可调参数：无。

指标实现：[app/measure/metric_report.py:6](../app/measure/metric_report.py#L6)；配方声明：[recipes.py](../app/declare/recipes.py)。

合成输出节选（每个具名输出各取一行；完整数据请用 catalog）：

```json
{
  "main": {
    "subject": "group",
    "shape": "meta",
    "facts": {
      "note": "全量 3823 条里系统消息 20 条"
    },
    "detail": [
      {
        "key": "0",
        "cell": {
          "v": 3823,
          "x": {
            "label": "全量消息",
            "ok": true
          },
          "d": "3,823 条"
        }
      },
      {
        "key": "1",
        "cell": {
          "v": 20,
          "x": {
            "label": "系统消息",
            "ok": true
          },
          "d": "20 条"
        }
      },
      {
        "key": "2",
        "cell": {
          "v": 0.5,
          "x": {
            "label": "占比",
            "ok": true
          },
          "d": "0.5%"
        }
      }
    ]
  }
}
```
