# 当前主题契约

本文件说明作者接口；可执行来源为 `app/compose/`、`app/view/`、`app/deliver/`。具体分析字段通过 `python tools/theme.py catalog` 从声明生成，不在这里复制一份固定清单。

## 清单与入口

`manifest.json` 的字段为 `id / name / description / tagline / default / theme / page / entry / assets / modules / slotModules / groups / defaultPlan / motions / defaultMotion`。`page` 为正数 `{width,height}`，通常 390×844。entry 为 `{document,styles:[...],scripts:[...]}`，都使用主题内相对路径。

入口保留以下锚点各一次，交付层按清单拼入样式和脚本，不需要自己拼 HTML：

```html
<link rel="stylesheet" href="./style.css">
<main id="deck"></main>
<script src="../_shared/util.js"></script>
<script src="../_shared/stage.js"></script>
<script src="./data.js"></script>
<script src="./layout.js"></script>
<script>window.__REPORT_BOOT_MANUAL__ = true;</script>
<script src="./renderers.js"></script>
```

需要基础原语时在 stage 前加 `_shared/primitives.js`，需要交互图表时加 `_shared/echarts.js`。共享脚本按入口出现顺序内联。资源用 `assets:[{path:"assets/example.svg"}]` 声明并在 HTML/CSS 用相对路径引用；入口及资源不能逃出主题目录。禁止导出时残留外部脚本、样式和图片依赖。字体采用系统字体或声明的本地资源。

## 模块与行槽

```json
{
  "modules": {
    "cover": {"tier":"full","renderer":"cover","inputs":{},"options":{}},
    "hour": {
      "name":"一天的节律","tier":"full","renderer":"rhythm",
      "accepts":["time.hour::main"],"data":{},
      "options":{"title":{"type":"text","label":"标题","default":"几点最热闹"}}
    },
    "volume-half": {
      "tier":"half","renderer":"rank","accepts":["msg.count::main"],"data":{"limit":5},"options":{}
    },
    "summary": {
      "tier":"full","renderer":"summary",
      "inputs":{"volume":"group.volume::main","span":"group.span::main"},"options":{}
    }
  },
  "slotModules": {
    "two":{"tier":"half","renderer":"rows","slots":["top","bottom"]}
  },
  "groups": {
    "intro":{"name":"概览","motion":"fade","items":[
      {"id":"summary","module":"summary"},
      {"id":"hour","module":"hour","source":"time.hour::main"},
      {"id":"voices","background":"two","modules":[
        {"module":"volume-half","source":"msg.count::main"},{"module":""}
      ]}
    ]}
  },
  "defaultPlan":[{"id":"intro","group":"intro"}],
  "motions":{"cut":"none","fade":"fade"},"defaultMotion":"cut"
}
```

- `inputs`：别名到固定具名输出的映射；供组合模块使用。
- `accepts`：精确输出列表，也可用 `prim:rank` 或 `domain:time`，后两者仅匹配 main。不要声明渲染器实际无法处理的来源。
- `source`：只写 `itemId::outputId` 字符串。`main / personal / dedup` 等输出各有独立声明，不推断默认输出。
- `tier`：`full` 整屏，`half` 上下两个全宽行，`third` 上下三个全宽行。不是左右列；空槽保留位置。
- `renderer` 是主题内分派名称，不是内置模块类型。装饰模块无需读取数据。
- `data` 是展示操作：`drop / rename / limit / caption`。允许范围由 catalog 的 capabilities 给出；不改变 Analysis 的事实。节点及实例设置相互独立。不能在模板中改变消息筛选或算法参数。
- `options` 支持 `text / longtext / number / range / bool / select / color`；每项声明 `label / default`；选择项为 `choices:[{value,label}]`，数字范围可声明 `min / max / step`。标准主题 `capabilities` 模块演示全部类型。

## Plan 与拼装

Plan 为 `{theme,mode,items,overrides}`，`mode` 为 `default` 或 `custom`。默认模式展开清单的 defaultPlan；自定义模式展开 items。支持具名组引用、内联 items 和组内嵌套，实例有稳定 id。覆盖项以展开后的屏 id（槽位用 `屏id.索引`）为键，可以改 `hidden / source / data / options`。由应用处理覆盖与展开，主题不能重写第二套规则。

Compose 产物为 `{theme,mode,scenes,issues,...}`。Scene 重要字段：`id / no / tier / group / sectionIndex / groupBoundary / motion / modules / background`。

`modules` 始终是实例数组。实例含 `module / tier / source / payload / inputs / options / ops`；空槽 module 为空字符串。`payload` 是可替换来源的展示值，`inputs` 为固定别名到展示值的映射；`ops` 是有效展示操作，作者通常直接画已应用操作的 payload。背景有模块标识和选项。不可用的实例由拼装器省略或保留空槽并报告 issues，主题不能编造数据补齐。

## 十二种展示原语

每个 payload 包含 `prim`，通常还有 `unit / note`。常见数值行字段 `key / name或label / value / display / rank`；额外字段是该具名输出的 schema，查 catalog 的 example。**value 用于几何，display 用于显示**；不能从 display 反推数值。比例原值可能为 0–1，单位与 scale 由输出声明给定。

| prim | 主要字段 | 适合的展示 |
| --- | --- | --- |
| rank | rows | 排名、焦点成员、可点选横条；保留已有顺序和并列 |
| person | rows，可能有 types | 个人形态、类型卡、成员选择器；没有统一可排序数值时不用榜单 |
| stat | value/display，可能有 detail | 单个事实、刻度；没有明确上下界时不要画百分比进度 |
| record | value/display/who/text | 纪录、原文摘录、时间与作者 |
| dist | bins | 有序分桶；可相加组成才适合环图 |
| series | points，常用 x/value | 连续时间轴、趋势；缺值断开，禁止跳过缺值后连接 |
| calendar | cells，x/y/value 或日期冠军 | 热力格、逐日条带、日期冠军卡 |
| graph | nodes、edges | 关系图、矩阵；边用 source/target/value，位置不暗示社会距离 |
| cloud | words | 词频块、词云；面积或字号有明确映射 |
| pairs | pairs | 双向互动、配对、拼词、传播；方向和双边含义依声明 |
| compare | left/right、可能有 delta/transitions | 同口径双侧比较；保留样本状态及转换信息 |
| meta | checks | 范围、质量、元数据；保留检查提示 |

状态值 `insufficient`、`not_applicable` 以及空集合都应给可理解的文字；不足样本不能画成 0。显式 0 是有效值，负值不能被零下界裁掉。长名字可在刻度处省略，点选区必须显示完整名字。原文、昵称、文件名、词语一律 textContent / createTextNode，不拼进 HTML。主题只显示已经隐私处理的数据，不尝试还原账号、名字或头像。

## 启动、舞台与动效

渲染器注册 `window.QQ_THEME={render(data,manifest,layout),destroy()}`，初始化末尾在 `__REPORT_BOOT_MANUAL__` 为真时调用 `QQ_STAGE.start()`。数据/清单/Scene 会由交付层注入；不要自己 fetch。

每屏元素标记 `data-scene=scene.id`；模块标记 `data-mod`；背景和槽分别标记 `data-bg / data-slot`，供预览和编辑定位。舞台通过屏元素维护 `is-before / is-active / is-after`，主题负责样式、屏号和目录。

| QQ_STAGE 接口 | 用法 |
| --- | --- |
| avatarUrl(pid) | 返回内联 data URI 或空串；空时使用名字首字等占位 |
| goTo(index)、current() | 跳转、读取当前屏；索引从 0 开始 |
| onSceneEnter(fn) | `fn(element,index)` |
| onPageChange(fn) | `fn({from,to,fromEl,toEl,direction,done})` |
| measureShared(key,{from,to}) | 测量同分段两屏中 data-share=key 的元素，返回 fromRect/toRect/fromEl/toEl 或 null |
| settle() | 在 DOM 完成后收集屏元素与状态，通常由 start 负责 |
| fail(message) | 展示启动失败，不吞掉错误 |

事件监听以函数引用去重；重绘不要不断创建新监听。主题负责自己的观察器、图表、动画和计时器清理。跨屏测量只提供几何，实际动画由主题实现；不要用覆盖层遮住报告或阻止正常点按。

`motions` 是语义名到 CSS 名的映射。组 motion 可以是字符串，或 `{name,sequence,params:{duration}}`。组嵌套与继承由拼装器处理，Scene 中的 `motion.css / motion.params` 已解析；`groupBoundary / sectionIndex` 表示实际连续分段，同名组重复引用不能当成一段。尊重减少动画偏好。主题驱动翻页若使用 done，动画结束务必调用；标准主题用原生滚动。

## 外部图表库

`window.QQ_CHARTS` 提供离线 ECharts 的 init/dispose/getInstanceByDom/graphic，已打包的图形和组件见 `web/scripts/theme-charts.mjs`。标准主题提供 SVG 绘制、触屏提示、延迟初始化、尺寸变化与销毁示例。图形交互不应依赖联网。新增组件要重建共享包并保留许可证；不要直接修改生成包。

## 离线个人阅读数据

`render(data, manifest, layout)` 的 `data.reader.outputs` 是交付时生成的个人阅读投影，键为精确的 `itemId::outputId`，只包含声明为 person 的输出。每项包含 `name / description / domain / itemId / outputId / prim / status / rows`，rows 按已经隐私处理的 pid 索引。行使用与 payload 相同的 `value / display / state / n / minN` 及声明额外字段；可排序的有效结果另有 `rank / of`，并列按竞争排名，显式零参与排名。无可排序值的项目不生成排名。

它基于整份报告当前成员与消息范围，不受某个模块的展示 limit/drop/rename 影响；不要把“全群第几名”标成“图中第几名”。它不改变持久化 Analysis，也不是另一个导入格式。只对实际声明的个人输出建立入口，不为纯群体数据编造个人结果。输出 status 非 ok 时 rows 为空，主题应展示对应状态。

标准主题的 `personal.js` 展示号码/名字查询、重名选择、头像浏览、以独立阅读路由呈现有主次的个人故事，页尾按领域展开完整结果，并在群体模块附上个人脚注。号码已隐藏时只能使用已发布名字或别名；不做身份还原，不向外部发送查询。自己的选择与正在浏览的成员分开保存，避免点击别人头像意外覆盖自己。

大规模关系图请参考标准主题的局部呈现：有界节点与边、成员搜索、无持续力场、按需初始化。不要把全图直接画成数千节点的环形或 N×N 表格。文字卡片与 SVG 词云可用 DOM/SVG 实现；无需为所有视觉都引入图表实例。

个人报告可以有自己的阅读路由，而不必塞进一个弹窗。标准主题在同一离线 HTML 内使用 `#personal`：隐藏群体舞台、显示独立 main，保留返回位置与浏览器历史。号码和姓名不写入 URL。新增页面需同时考虑入口、返回、前进/后退、窄屏、稀疏样本及页面标题恢复。主题自有路由由主题实现，不把个人页注册为群体 Scene。

个人报告也需要策展：主体按数据含义编排重点章节，用图形和上下文讲述；完整明细适合作为末尾按需展开的附录。章节可以组合同一成员多个已声明输出，但不能扫描原消息或发明结论。重建某一阅读区域时，标准图表的 `disposeWithin(root)` 可释放该区域记录而保留其他区域的图表与观察器。
