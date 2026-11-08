# 模板作者入口

报告模板与报告编辑器的产品及数据标准只有一份：[REPORT-TEMPLATE-EDITOR-STANDARD.md](../../../docs/REPORT-TEMPLATE-EDITOR-STANDARD.md)。开始设计或修改模板前，必须先按该标准确认素材类别、数据关系、档位、默认模块组和动效。动效与分段格式的完整定义见 [主题契约 v4](../../../docs/CONTRACT-MOTION-V4.md)，实现细节（`app/render/layout.py`、`templates/_shared/stage.js`）以它为口径。

## 作者规则

- 模板模块固定组合数据时使用 `inputs`，不得把组合输入做成用户可替换的数据源。完全不读分析数据、只画固定装饰的模板模块是正式的**装饰型模块**：`inputs` 写空对象，并且至少要有一个 `options`，否则它在编辑器里没有任何可调项。
- 兼容模块使用 `accepts` 声明精确分析项 ID 和/或 `prim:<name>`。`prim:` 只出现在 `accepts` 里，`inputs` 的值必须是具体的分析项 ID。
- full 模块自带完整页面视觉；half/third 内容只进入同档位槽位模块。
- 槽位模块定义整页背景与槽位关系；half 是上下两个全宽行，third 是上下三个全宽行，任何屏幕宽度下都不能重排成并列列。空槽合法，移除槽内内容后槽位保留。
- 模块组是有序且可嵌套的固定页面组合。整组插入保留组边界；组内各屏的动效由 `groups.*.motion` 决定，写法见下节。
- 主题手机优先，同时适配电脑端；电脑端要不要等比缩放整页、怎么居中，都由主题自己的样式决定（平台只把 `page.width` / `page.height` 交给编辑器算画布比例，不代做缩放），不得改变页面比例、内容顺序或行槽结构。
- 所有展示数据来自处理后的报告数据，不得扫描原始聊天导出、虚构统计事实或篡改数值。
- 把群名、昵称、消息文本等不可信内容作为文本节点输出；不得通过 `innerHTML` 拼入页面。
- 内容库预览与报告画布使用相同模板渲染逻辑；内容库展示当前报告下的真实结果。

## 动效怎么写

先在清单里声明 `motions`（语义名 → CSS 动效名）和 `defaultMotion`，再让组去引用语义名：

```json
"motions": { "rise": "fade-up", "slide": "slide-left", "veil": "veil", "cut": "none" },
"defaultMotion": "cut",
"groups": {
  "voice": { "kind": "group", "motion": "rise", "items": [ ... ] },
  "volume": {
    "kind": "group",
    "motion": { "name": "rise", "sequence": ["veil", "rise", "slide"], "params": { "duration": 420 } },
    "items": [ ... ]
  }
}
```

- `motions` 必须是对象，写成数组会直接报错。`defaultMotion` 必须是它的键，`motions` 里至少要有一项映射到 `"none"`。
- `motion` 可以写字符串简写 `"rise"`，也可以写 `{name, sequence, params}`。没写就继承父段，最外层才回退到 `defaultMotion`。
- **段首屏用 `defaultMotion` 打切口**：除全书第一屏外，每一分段的第一屏一律用 `defaultMotion`，段内其余屏才用该段声明的动效。想让段首屏也走特定动效，就写 `sequence` —— `sequence[0]` 正是段首屏。
- `params` 原样透传给主题自己的渲染代码，清单这边不解释它的含义（例如 `duration` 由主题读取）。
- 分段是动效的单位，不是屏。`group` 是分段身份，两个同名分段（或两个匿名分段）仍然是两段。

## 工程校验

声明写完先跑 `python tools/check_theme.py`：它做静态结构与已删除字段的检查（照着旧契约写的清单会直接失败，并按标准 §8 的对照表给出替代写法），并真的跑一遍 `layout.build()`，把 `issues` 原样报出来 —— 那些是「这一屏没生成」的真实原因（模块不存在、档位不匹配、槽位超限、缺少固定输入、数据源接不上等）。它不判断设计好坏，也不代替在编辑器里的真实预览。

已有的合成语料可用于视觉回归：`dataset/make_corpus.py` 生成 `dataset/report.json`。先确认这些数据形状仍适用于目标模板模块，再使用；样例中的数据不代表真实分布。
