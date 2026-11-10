# 模板作者入口

报告模板、编辑器、校验器共用 [架构文档](../../../docs/ARCHITECTURE.md) 中的一套契约。不要添加另一套格式、字段别名或读取回退。

## 清单与数据

清单包含 `id / name / description / page / entry / assets / modules / slotModules / groups / defaultPlan / motions / defaultMotion`，可用 `theme` 指定配色、`default` 标记默认模板。

模块声明能力，不声明类型：

- `inputs`：别名到固定数据源的映射，组合不随用户替换 source。
- `accepts`：允许用户选择的数据源列表，可以写精确输出或 `prim:rank`、`domain:time`。
- `slots`：槽位布局，子模块按位置放入；空槽保留。
- 不读取数据的模块可用 `options` 提供装饰编辑项。

所有固定数据源与版面 source 必须指定输出，例如 `msg.count::main`、`meme.hot::personal`；不接受裸分析项名或对象引用。原语和域选择器只用于 accepts。

```json
{
  "modules": {
    "cover": {
      "tier": "full", "renderer": "cover", "inputs": {},
      "options": {"title": {"type": "text", "default": "年度报告", "label": "标题"}}
    },
    "rank": {
      "tier": "half", "renderer": "rank", "accepts": ["msg.count::main"],
      "data": {"limit": 10}, "options": {}
    }
  },
  "slotModules": {"split": {"tier": "half", "renderer": "split", "slots": ["top", "bottom"]}},
  "groups": {"voice": {"motion": "rise", "items": [
    {"id": "volume", "tier": "half", "background": "split", "modules": [
      {"module": "rank", "source": "msg.count::main"}, {"module": ""}
    ]}
  ]}},
  "defaultPlan": [{"id": "voice", "group": "voice"}]
}
```

`full` 自带整页视觉；`half` 为上下两个全宽行，`third` 为上下三个全宽行。手机与电脑均保留原行槽顺序。页面尺寸由 `page: {width, height}` 声明，桌面缩放与居中由模板样式实现。

Plan 保存 `theme / mode / items / overrides`。节点使用 `tier / module / source / data / options`，槽位屏使用 `background / modules`，组节点使用 `group / items / motion`。展开后 Scene 的 `modules` 是实例数组，含 `payload / inputs / options / ops`；`ops` 是拼装时解析的有效展示操作，用户版面保存的字段是 data。

渲染器直接消费实例 payload 或固定 inputs，不能再从另一份报告结构查数据。`window.QQ_PRIM` 提供十二种原语渲染；`window.QQ_STAGE` 提供翻页与内联头像。姓名、原文和文件名用文本节点输出，禁止拼进 innerHTML。

## 动效与分段

`motions` 是语义名到 CSS 名的对象，`defaultMotion` 引用其中一项。组动效既可写 `"rise"`，也可写 `{"name":"rise","sequence":["cut","rise"],"params":{"duration":420}}`。未设置时继承父组；跨段使用默认动效，sequence 可明确指定段内逐屏行为。

每屏的 `group / sectionIndex / groupBoundary` 分别标识组名、连续分段和段边界；同名组可以重复引用。主题使用已经解析的 `motion.css`，不自行再解释组树。跨屏测量可用 stage 的 measureShared 与 data-share。

## 检查与示例

```powershell
python tools/check_theme.py
python tools/theme.py render example --analysis templates/_toolkit/dataset/analysis.json
python tools/theme.py shoot example --pages 1,3
```

使用真实实例的 payload 预览；缺数据、样本不足和不支持的输出必须按诊断处理，不编造统计值。示例 Analysis 由 `dataset/make_corpus.py --analysis` 生成。设计完成后在手机和电脑尺寸检查整页、空槽、长名称、文本转义和翻页。
