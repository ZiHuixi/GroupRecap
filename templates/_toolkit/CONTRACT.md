# 当前主题契约

本文件说明作者接口；可执行来源为 `app/compose/`、`app/view/`、`app/deliver/`。具体分析字段通过 `python tools/theme.py catalog` 从声明生成，不在这里复制一份固定清单。

已迁移的配方及其共享指标见 [RECIPES.md](RECIPES.md)。目录同时提供 `metrics` 与逐项 `recipe`，用于核对公式和复用关系；实际绑定仍使用具名输出。没有 `recipe` 的项目尚未切换到声明式配方执行。

## 清单与入口

`manifest.json` 的字段为 `id / name / version / updatedAt / releaseNotes / description / tagline / author / default / theme / page / entry / assets / sharedAssets / modules / slotModules / groups / defaultPlan / personalPlan / motions / defaultMotion / aiSlots / aiStyle / rasterAvatars / posterScopes`。模块可声明命名 AI 文案槽位与主题语气，见 [AI.md](AI.md)。`page` 为正数 `{width,height}`，通常 390×844。entry 为 `{document,styles:[...],scripts:[...]}`，都使用主题内相对路径。

`version` 记录模板自身的版本，例如 `1.0.0`。内置模板随应用包交付。每个清单都必须声明版本。

草稿验收和发布要求明确声明 `posterScopes`。该字段是一个数组，元素为实际具有默认版式的 `group` 或 `person`，没有海报时使用空数组。选人流程、海报规格和验收标记见 [群员选择与 PNG 海报](READER-UI.md)。

可选的 `updatedAt` 使用 `YYYY-MM-DD`，用于选模板页显示所安装版本的日期。`releaseNotes` 是兼容字段，可填写 1–500 字。用户可从更新提示前往发行页查看新版改动。

模板作者可在清单写 `"author": {"name": "公开署名", "url": "https://example.com"}`，其中 `url` 可省略。不填写 `author` 时显示项目署名。交付层提供 `data.attribution`，其中 `project` 含 `name / url`，`template` 为模板名称，`author` 为可选的公开署名。页面和海报的呈现方式见 [项目与主题署名](READER-UI.md#项目与主题署名)。

入口保留以下锚点各一次，交付层按清单拼入样式和脚本，不需要自己拼 HTML：

```html
<html lang="zh-CN" data-report-reader>
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<link rel="stylesheet" href="./style.css">
<main id="deck"></main>
<script src="../_shared/util.js"></script>
<script src="../_shared/stage.js"></script>
<script src="./data.js"></script>
<script src="./layout.js"></script>
<script>window.__REPORT_BOOT_MANUAL__ = true;</script>
<script src="./renderers.js"></script>
```

需要基础原语时在 stage 前加 `_shared/primitives.js`，需要交互图表时加 `_shared/echarts.js`。共享脚本按入口出现顺序内联。资源用 `assets:[{path:"assets/example.svg"}]` 声明并在 HTML/CSS 用相对路径引用；入口及资源不能逃出主题目录。禁止导出时残留外部脚本、样式和未声明的图片依赖；用户选择接口头像时，允许平台提供的 QQ 头像图片地址。字体采用系统字体或声明的本地资源。

### 跨主题资源

公共素材统一放在 `templates/_shared/assets/`。主题清单顶层的 `sharedAssets` 列出始终需要的文件，例如 `['brand/mark.svg']`。在入口引入 `../_shared/assets.js` 后，用 `REPORT_SHARED_ASSETS.url('brand/mark.svg')` 取得交付地址。需要按版式选取的素材应在模块规则声明。

模块的 `sharedAssets` 每条规则指定 `collection`，其 `index.json` 将编号映射到可选的 `label` 和素材变体。`source` 约束主绑定，`input` 指向模块的固定输入别名。`idField` 用编号选取，`field` 用行字段选取，默认字段为 `label`。`limit` 指定最多取多少行，`limitOption` 从模块选项读取实际数量。省略 `limit` 时，`limitOption` 的 0 表示全部。`minimumOption` 从模块选项读取行的最低 `value`，`enabledOption` 在对应选项为 `false` 时跳过该规则。个人模块可声明 `personalChoices: true`，从 `source` 对应的个人投影选择可见成员的 `top` 条目。这里的筛选和数量要与渲染器一致。

图片集合可以提供 `still` 和 `motion`。例如 `REPORT_SHARED_ASSETS.image('qq-faces', row.faceId || row.label)` 会按读者的减少动态效果偏好选择变体。缺图时返回空字符串，主题可显示原名称。单文件 HTML 内联选中的资源，站点 ZIP 将它们按内容去重写入 `assets/`。主题预览使用本地资源 URL。


交付层在模板渲染前准备 `window.__REPORT_ASSETS__`（包内路径到资源 URL）。大型字体等同时被 CSS 和脚本引用时，共享该表中的单份资源，并同步安装样式；轻量预览复用资源 URL 前缀。作者仍使用普通相对路径声明 CSS 和资源，不需要自行加载字体、解压或内联。单文件与站点导出维持同一运行时资源表；站点打包进一步把相同二进制内容保存为同一个文件。

大型清单中的重复字符串可在传输时共享，渲染前恢复完整 `window.__REPORT_TEMPLATE__`。作者读取普通对象，不依赖导出 HTML 中该赋值的源码形状，也无需实现解码。

## 阅读容器与操作图标

套件发布入口要求根元素声明 `data-report-reader`。交付层内联共享阅读样式，舞台用清单的 `page.width / height` 初始化设计宽度和比例。每个 `data-scene` 是 `#deck` 的直接子元素。个人阅读可另设 `.personal-reading`，保留同样的直接子元素结构。使用 `viewport-fit=cover` 让主题背景延伸到屏幕边缘。

- 手机竖屏（不超过 600 CSS px）占满可用宽度。画面高度至少覆盖当前可用视口，较矮视口下保留设计所需高度，读者可纵向滚完整屏。标题、主要内容、页尾应各有稳定的区域。中间弹性空间和文字换行由主题安排，滚动阅读模式可按需安排明细滚动，图片和图形保持原比例。
- 横屏、平板和桌面居中。共享容器用视口高度给出合适的页面宽度，常规竖版主题在空间允许时保留至少 320 CSS px 的阅读宽度。滚动阅读模式下，内容超过当前视口时可以滚动。编辑器的 `flat` 模式按设计尺寸显示页面。
- 主题使用 `--report-page-width`、`--report-page-height` 和 `cqw`。通过 `--report-safe-top`、`--report-safe-bottom`、`--report-safe-inline` 给标题、正文和可点击控件留出安全区。带独立工具栏的主题在个人阅读容器内扣除工具栏占用的空间。正文、图表标注与操作控件要在小屏上可读可操作。
- 主题可在根元素声明 `data-report-reading="paged"`，启用共享阅读层的触摸、滚轮和键盘翻页。`--report-reading-height` 是当前可见高度，作为每屏的固定高度。主题可调整纵向留白、装饰高度和内容条数，保持正文宽度与页脚操作入口。整屏滑动落位后才会触发 `onSceneEnter`。编辑器 `flat` 预览使用清单尺寸。
- 主题可监听 `window` 的 `reportreadingresize` 事件获取 `event.detail.height`。在支持的可见高度内保持同屏必留模块、正文列宽、风格锚点和操作入口。优先收紧间距和非核心装饰，再按需减少当批条目，完整记录仍可继续翻批查看。正文在单屏内直接可读。可伸缩内容区按实际余量分配高度，短屏调整应可恢复到长屏基线。见 [主题风格锚点与屏高适配](RESPONSIVE.md)。
- 使用 `QQ_UTIL.icon(name)` 生成统一矢量图标。带文字的控件可用 `QQ_UTIL.iconText(label, name, leading)`，比如 `QQ_UTIL.iconText('返回', 'left', true)`。常用名称有 `left / right / up / down / up-right / left-right / reply / close`。纯图标按钮提供 `aria-label`。图标沿用当前文字颜色，聊天正文、昵称及数据中的字符按原文渲染。
- 把 `QQ_UTIL.reportCredit(data.attribution)` 放在实际渲染的最后一屏底部。共享组件输出项目链接与可选的公开主题作者，并提供浏览器验收标记。主题负责署名能看见、能点到，以及与页尾其他内容的排版。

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
- `optionalInputs`：可选的输入别名数组，必须属于 `inputs`。群聊中缺失或不可用时只省略该别名，其余输入继续呈现；不把缺失变成 0。默认输入均必需。`requiresAnyInput:true` 要求至少一个固定输入可用，否则由同一编排器省略整页；适合全部输入可选的数据总览。个人 scope 仍保留个人投影绑定和样本状态。
- `accepts`：精确输出列表，也可用 `prim:rank` 或 `domain:time`，后两者仅匹配 main。不要声明渲染器实际无法处理的来源。
- `source`：只写 `itemId::outputId` 字符串。`main / personal / dedup` 等输出各有独立声明，不推断默认输出。
- `tier`：`full` 整屏，`half` 上下两个全宽行，`third` 上下三个全宽行。不是左右列；空槽保留位置。
- `renderer` 是主题内分派名称，不是内置模块类型。装饰模块无需读取数据。
- `data` 声明默认展示操作。模块用 `dataControls` 显式开放右栏操作，可选值为 `unit / note / limit / drop / rename`。省略时右栏不生成这些控件。清单加载会校验每项操作与所有兼容输出的原语相符。
- `dataControls` 适用于绑定单个主输出的群报告模块。组合输入及个人模块用 `options` 声明控件，渲染器负责把选项关联到指定输入或画面。`data` 与历史实例覆盖仍参与拼装，控制右栏的声明独立生效。
- 群报告组合输入可通过 `editableInputRows` 为输入别名声明可隐藏的记录标签。只填写渲染器实际使用的标签，渲染时读取筛选后的输入记录。
- `drop` 保留统计名次，由 presenter 从完整候选中补位后再截取展示数量；不要在主题中按数组位置重新编号。`limit` 可以超过默认展示条数，仍受平台能力范围限制。真正排除账号或词语由编辑器的数据校对触发重新分析，主题只消费新结果。
- 模块可声明 `review:"primary"`（默认）或 `review:"reference"`。正文保持 primary；聚合全部结果的附录、按需参考明细使用 reference，避免把所有输入挤进编辑器的重点校对列表。reference 只影响校对优先级，不改变输入绑定、计算、展示和覆盖检查。
- `options` 支持 `text / longtext / number / range / bool / select / color`；每项声明 `label / default`；选择项为 `choices:[{value,label}]`，数字范围可声明 `min / max / step`。现有的 `section:"content"` 和 `section:"appearance"` 声明继续可读，编辑器按清单顺序在同一面板显示选项。独立展示的数据组可通过 `bool` 选项控制，并由渲染器据此显示。标准主题 `capabilities` 模块演示全部类型。标准主题榜单的 `visibleCount` 控制首屏条数（最多 30），`data.limit` 控制展示记录总数，包括可展开的部分。

每个右栏控件都应在预览或读者可打开的内容中有明确作用。把画面里的默认文案放入 `options.default`，渲染时读 `instance.options`。文本允许清空的控件应在清空时移除对应文案。发布前用 `python tools/theme.py verify <id> --editor --all-modules` 检查文案控件，并实际操作依赖数据量、图形或交互详情的设置。个人模板可加 `--scope person`。

## Plan 与拼装

整份 Plan 为 `{theme,mode,items,overrides,personal?}`；personal 是同主题下结构相同但不能再嵌套 personal 的个人版式分支。当前视角的 Plan 为 `{theme,mode,items,overrides}`，`mode` 为 `default` 或 `custom`。默认模式展开清单的 defaultPlan；自定义模式展开 items。支持具名组引用、内联 items 和组内嵌套，实例有稳定 id。覆盖项以展开后的屏 id（槽位用 `屏id.索引`）为键，可以改 `hidden / source / data / options`。由应用处理覆盖与展开，主题不能重写第二套规则。

在同一视角，组、屏和槽位的展开地址必须唯一。已发布页面保留原有标识即可继续命中已保存的覆盖项。覆盖目标被移除时，编辑器会列出该地址。

Compose 产物为 `{theme,mode,scenes,issues,...}`。Scene 重要字段：`id / no / tier / group / sectionIndex / groupBoundary / motion / modules / background`。

`modules` 始终是实例数组。实例含 `module / tier / source / payload / inputs / options / ops`；空槽 module 为空字符串。`payload` 是可替换来源的展示值，`inputs` 为固定别名到展示值的映射；`ops` 是有效展示操作，作者通常直接画已应用操作的 payload。背景有模块标识和选项。群聊中不可用的实例由拼装器省略或保留空槽并报告 issues；个人实例保留绑定，由主题显示对应成员的状态。主题不能编造数据补齐。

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

渲染器注册 `window.QQ_THEME={render(data,manifest,layout),destroy()}`，初始化末尾在 `__REPORT_BOOT_MANUAL__` 为真时调用 `QQ_STAGE.start()`。数据/清单/Scene 会由交付层注入；正常导出不要自己 fetch 数据。

每屏元素标记 `data-scene=scene.id`；模块标记 `data-mod`；背景和槽分别标记 `data-bg / data-slot`，供预览和编辑定位。舞台通过屏元素维护 `is-before / is-active / is-after`，主题负责样式、屏号和目录。

| QQ_STAGE 接口 | 用法 |
| --- | --- |
| avatarUrl(pid) | 返回平台提供的内联 data URI、受限接口 URL 或空串；空时使用名字首字等占位 |
| goTo(index)、current() | 跳转、读取当前屏；索引从 0 开始 |
| onSceneEnter(fn) | `fn(element,index)` |
| onBeforePageChange(fn) | `fn({from,to,fromEl,toEl,slideDuration})` 在 `goTo` 改变滚动位置前同步触发，可用于记录离开屏的可见坐标或安排入场动效。`slideDuration` 是分页过场的毫秒数，即时跳转及其他驱动返回 `0`。原生滚动不触发 |
| onPageChange(fn) | `fn({from,to,fromEl,toEl,direction,done})` |
| personalScenes(pid) | 返回已发布的该成员个人 Scene 集合，顺序来自同一编排器，并重新编号 |
| measureShared(key,{from,to}) | 测量同分段两屏中 data-share=key 的元素，返回 fromRect/toRect/fromEl/toEl 或 null |
| settle() | 在 DOM 完成后收集屏元素与状态，通常由 start 负责 |
| fail(message) | 展示启动失败，不吞掉错误 |

事件监听以函数引用去重；重绘不要不断创建新监听。主题负责自己的观察器、图表、动画和计时器清理。跨屏测量只提供几何，实际动画由主题实现；不要用覆盖层遮住报告或阻止正常点按。

`motions` 是语义名到 CSS 名的映射。组 motion 可以是字符串，或 `{name,sequence,params:{duration}}`。组嵌套与继承由拼装器处理，Scene 中的 `motion.css / motion.params` 已解析；`groupBoundary / sectionIndex` 表示实际连续分段，同名组重复引用不能当成一段。尊重减少动画偏好。主题驱动翻页若使用 done，动画结束务必调用；标准主题用原生滚动。

## 外部图表库

`window.QQ_CHARTS` 提供离线 ECharts 的 init/dispose/getInstanceByDom/graphic，已打包的图形和组件见 `web/scripts/theme-charts.mjs`。标准主题提供 SVG 绘制、触屏提示、延迟初始化、尺寸变化与销毁示例。图形交互不应依赖联网。新增组件要重建共享包并保留许可证；不要直接修改生成包。

## 离线个人阅读数据

`render(data, manifest, layout)` 的 `data.reader.outputs` 是交付时生成的个人阅读投影，键为精确的 `itemId::outputId`，只包含声明为 person 的输出。每项包含 `name / description / domain / itemId / outputId / prim / status / rows`，rows 按已经隐私处理的 pid 索引。行使用与 payload 相同的 `value / display / state / n / minN` 及声明额外字段；可排序的有效结果另有 `rank / of`，并列按竞争排名，显式零参与排名。无可排序值的项目不生成排名。

运行 `catalog` 后，每个 person 输出的 `reader` 描述投影路径与额外接口；`readerExample` 给出已格式化的真实或合成行。原始 extra 字段仍在 `fields.extra`，不要从群聊 payload 猜个人字段。

`meme.hot::personal` 的 `top:[{text,count}]` 最多八项，按本人命中消息数降序；同条消息对同候选只计一次。原有 `value/text` 的最多项语义保持一致。`rec.longest::personal` 的 `text` 保留最多 12,000 字符，`truncated` 明确说明是否截断；`chars/value` 仍为完整正文长度。两项个人 schema 已升级到 revision 4，旧快照需重新分析以得到新字段。

`meme.repeat::personal` 可提供 `examples`，最多八条不同原话，来自本人实际参与的合格事件。每条含 `text/count/members/initiator` 和可选 `ts/durationSeconds`；count 是整段消息总数，不是本人跟随次数。参与者与发起者均经过发布隐私处理。

个人关系行可以额外提供有上限的 `partners:[{pid,name,value,display}]`：`rel.closest::personal / rel.interact::personal` 为双边合计；`social.replySent / social.atSent` 为当前成员发往对方，`social.replyRecv / social.atRecv` 为对方发往当前成员。每行最多 12 位，只保留已发布的其他成员和有效正数边，顺序沿用已发布权重；缺失或不足不补成 0。该列表来自同一分析的关系事实，不扫描原消息，不据此推断现实关系。

`play.mbti::main` 的可选 `context` 提供 `behaviorMaps / people`，用于本人坐标与群内参照。两张图各含轴名、阈值、群内最大值、分界位置和 `{key,x,y}` 归一化坐标；尺度与群聊图相同，轻量个人预览也保留完整合格群体的尺度与坐标，不能只按当前成员重缩放。`people` 只包含已发布的 `{key,name,type}`；它不是该成员的个人结果行，样本状态仍读 `rows[pid]`。更换参照头像只改变展示子集，不能改变本人位置。


它基于整份报告当前成员与消息范围，不受某个模块的展示 limit/drop/rename 影响；不要把“全群第几名”标成“图中第几名”。它不改变持久化 Analysis，也不是另一个导入格式。只对实际声明的个人输出建立入口，不为纯群体数据编造个人结果。输出 status 非 ok 时 rows 为空，主题应展示对应状态。

标准主题的 `personal.js` 展示号码/名字查询、重名选择、头像浏览、以独立阅读路由呈现有主次的个人故事，页尾按领域展开完整结果，并在群体模块附上个人脚注。号码已隐藏时只能使用已发布名字或别名；不做身份还原，不向外部发送查询。自己的选择与正在浏览的成员分开保存，避免点击别人头像意外覆盖自己。

大规模关系图请参考标准主题的局部呈现：有界节点与边、成员搜索、无持续力场、按需初始化。不要把全图直接画成数千节点的环形或 N×N 表格。文字卡片与 SVG 词云可用 DOM/SVG 实现；无需为所有视觉都引入图表实例。

个人报告可以有自己的阅读路由，而不必塞进一个弹窗。标准主题在同一离线 HTML 内使用 `#personal/<pid>`：隐藏群体舞台、显示独立 main，保留返回位置与浏览器历史。号码和姓名不写入 URL。新增页面需同时考虑入口、返回、前进/后退、窄屏、稀疏样本及页面标题恢复。主题自有路由由主题实现；群聊与个人分别使用各自的 Scene 集合，屏结构由同一个 `expand` 编排器生成，不能再在个人路由里硬编码章节顺序。

个人报告也需要策展：主体按数据含义编排重点章节，用图形和上下文讲述；完整明细适合作为末尾按需展开的附录。章节可以组合同一成员多个已声明输出，但不能扫描原消息或发明结论。重建某一阅读区域时，标准图表的 `disposeWithin(root)` 可释放该区域记录而保留其他区域的图表与观察器。


## 群聊与个人版式

模块和模块组用 `scope:"group" | "person"` 声明视角，省略为 group；槽位框架共用。`defaultPlan` 是群聊默认版式，`personalPlan` 是个人默认版式，两者都使用相同的节点、分组、槽位、实例覆盖和动效契约。模块不能跨视角混用，个人模块的 inputs / accepts 只能绑定 subject=person 的具名输出。

整份可保存 Plan 为 `{theme,mode,items,overrides,personal?:{theme,mode,items,overrides}}`。personal 不得再次嵌套 personal。两个分支独立编辑，群聊的结构操作不得覆盖 personal。重置当前版式只重置当前分支。所有成员共用 personal 版式，预览成员不存入 Plan。

POST scene/html 接口额外接受 `{scope:"person",member:"发布后的 pid"}` 预览上下文；省略 scope 则 group。成员必须在报告名单中。编辑器切换群聊/个人，提供成员选择，并过滤对应视角的模块与组。

桌面编辑器以大纲／当前屏／持久设置三栏组织，插入与替换前会用真实数据预览。模块组支持逐屏预览，槽内替换预览保留同屏的其他模块。因此需要持续提供准确的 `data-scene / data-mod / data-slot` 标记；编辑器编辑模式拦截点击用于选中模块，交互试读模式才执行主题的图表点击。两者都使用真实主题渲染，不需要为编辑器另写一套组件。编辑器会反复调用舞台启动及 `QQ_THEME.render` 更新 Scene，必须在重新渲染前释放旧图表、观察器和临时监听，不能依赖页面刷新才能重画。

个人 Scene 的输入是 `{personalSource:"itemId::outputId",prim}`，由编排器生成。主题从 `data.reader.outputs[personalSource].rows[pid]` 读取该人的行。它只做绑定和阅读，不在浏览器复制屏树展开、选源或排名算法。状态非 ok 时 rows 为空；显示 status。默认保留模块的不足状态；需要按成员缩短叙事时，用下面的 personalWhen 交给统一编排器判断。个人模块使用 options 调整标题、文案、名次显示等，不开放 group 的 drop/limit/rename（会造成全群名次和个人展示的歧义）。

交付给主题的 data 只含 `analysisId / group / roster / addressing / privacy / avatars / reader / personalLayout / personalSceneIds / media / attribution`（编辑器另有按需 readerUrl / rasterAvatarsUrl），不含原始消息、results、measures、参数和分析缓存。群聊图形从 layout.scenes 的 payload / inputs 取值。personalLayout 已按保存的 personal 分支编排，主题使用其 scenes 渲染个人入口；编辑器预览的 layout 本身也可能是 person。标准主题保留独立 `#personal/<pid>` 阅读入口，`personal.js.render(instance)` 渲染模块，`renderers.js.sceneNode` 同时承载两个视角。

`meme.repeat::personal` 的 `examples / startedExamples / followedExamples` 分别为参与混合、本人起头、接过他人的已发布片段。每组独立按整段次数选择、按原话去重，最多八条；不得先截混合列表再推断另一组没有记录。`followedExamples` 只含起头者明确为其他已发布成员的片段；跟随统计还包含两条跟随和同人重复，因此展示片段不穷举总次数。起头/跟随名次分别绑定 `meme.repeatInitiators::main` 与 `meme.repeatFollowers::main`；不要把个人复合行的 rank 用于两个不同数字。

### 按成员缩短叙事

个人模块可以声明 `personalWhen:[{input:"某个已声明别名",field:"value",test:"positive"}]`，最多十二个条件，任意一个满足即可显示。field 必须是该输出声明或 reader 扩展中的字段；test 为 `valid`（行有效，0 也保留）、`positive`（数值大于 0）、`nonempty`（非空字符串/数组/对象）。没有此声明时沿用原有不足样本展示。若模块同时声明布尔选项 `showEmpty`，该选项为 true 时本实例保留空状态，其他实例仍按自己的条件判断。此能力不提供任意 JS、统计公式或原消息访问。

编排器对独立成员预览直接应用条件；离线与轻量预览同时提供完整 `personalLayout` 和 `personalSceneIds[pid]`。主题调用 `QQ_STAGE.personalScenes(pid)` 获取已筛选、按当前顺序编号的 Scene，不自己推算条件或重排章节。没有 personalSceneIds 的旧主题仍返回原 Scene。槽位屏在任一实际模块有效时保留原槽位；空槽不重排。浏览成员只改变当前成员的 Scene 集合，不修改 Plan.personal。

## 可上传的静态站点

产品默认导出 ZIP 站点包，解压后的 index.html、report.css、report-*.js、open-report.js、assets/ 和上传说明一起上传。无需后端、CDN、路由回退或特殊 gzip 响应头；本地 file:// 和静态 HTTP 子目录都能阅读。接口头像需联网，其余内容可离线阅读。脚本数据 gzip 后存入有序本地 JS 分片，浏览器用原生 DecompressionStream(gzip) 还原，要求较新的 Chrome/Edge/Firefox/Safari。主题不参与压缩、拆包和上传限制实现。

导出分别检查单文件、解压站点总量、文件数和 ZIP 大小，默认严格小于 200 MiB、500 MiB、2000 个和 200 MiB。「设置 → 导出」可调整。JS 分片约 2 MB，交付资源按内容去重。校验包含 HTML、CSS、分片、图片和说明文件。超限会给出失败原因及相关资源。开发用 render 可直接输出单文件 HTML。压缩用于减少传输体积。[用户侧容量与分享说明](../../docs/NAPCAT_USAGE.md#容量校验)


接口头像由报告 `<img>` 直接引用 `https://q1.qlogo.cn/g?b=qq&nk=QQ号&s=140`，不使用 fetch，不设置 crossOrigin，不要求接口 CORS。普通阅读不下载、保存接口图片，也不设置人数上限；报告打开时由浏览器按需加载。唯一例外是清单显式声明 rasterAvatars 的图片导出需求：平台交付层为允许发布的成员准备 96×96 WebP，供浏览器 Canvas 导出真实头像；模板不得自行下载或代理。编辑器只在点击生成海报时按需请求，静态导出随包提供。图片地址会包含 QQ 号，隐藏号码或匿名寻址时删除远程地址，禁止通过接口 URL 绕过隐私设置。接口失败/断网回退昵称首字，remote 头像不占站点上传体积（地址文本本身仍计入）。用主题工具的本机头像 ZIP 验证时，工具会压缩并随样张保存头像，便于离线阅读。舞台 `avatarUrl(pid)` 接受平台提供的受限远程地址，主题不能自行从匿名标识拼 QQ 号码。实例图形可以复用该地址，主题不要为它另建下载器或代理。图片采用 no-referrer，不发送报告所在页面地址。

编辑器的轻量预览会只提供当前成员的 `reader`，仍使用全体人口排名；此时额外的 `data.readerUrl` 是可选的本机个人投影入口，后缀追加编码后的发布 pid。标准主题在交互试读切换成员时按需读取并缓存；主题只在存在该字段时使用。正常导出没有该字段，仍提供完整 reader，不能为了预览优化让导出依赖本机服务。


## 按需报告素材

群页模块可以在 `modules.<id>.reportImages` 中声明实际需要的图片。每条规则默认读取主来源，也可用 `input` 指定具名输入。`limit` 是固定条数，`limitOption` 从实例选项读取条数（0 表示全部），`minimumOption` 从实例读取最低 `value`，`eligibleOnly` 跳过 `eligible: false` 的行。`primary` 优先安排主榜单，`representative` 为 `pack.spread::main` 的每组可见数据选择一张代表图。纯统计模块可声明空数组。旧模板的通用图片榜仍按 `visibleCount` 取图，默认 6 张。

同一张图片在各模块间去重。素材规划先安排群聊主榜单与其它可见图片，再按个人榜单名次和共用人数分配余量。同等覆盖时优先复用已获取素材。榜单先按筛选条件和展示条数确定行，之后再填入图片。未获取的行保留原名次和占位，后面的名次不会顶替它。

`data.media.images` 是资源身份到可用图片地址的映射，`data.media.personal[pid]` 是该成员实际入选的 `{md5,count}` 列表，`summary` 给出入选、成功、字节数及省略数量。预览为本机素材路由，离线导出为打包后的地址。只使用映射内的图片；不要自行下载QQ缓存或从MD5拼地址。个人页共用同一份图片映射，不为每人重复复制图片。

主题可用 `personalImageLimit` 声明每位成员最多需要的图片数（非负整数，省略时沿用 10）。个人模块可用 `personalImageSlots` 声明更少的槽位，纯统计模块可设为 0。规划取当前个人版式中使用个人图片的模块所需最大槽位，因为多个模块可以共用同一组图。最终规划受保存的候选和导出容量约束，个人页和个人海报按该成员的 `data.media.personal[pid]` 取图。新分析保存完整候选，阅读数据按主题所需张数截取，默认保留原有前 10 张。

群页图像规则支持 `pack.top::main`、`pack.favorite::main`、`media.hotImage::main`，以及显式使用代表图的 `pack.spread::main`。个人图片输入为 `pack.top::personal`（直接 source 或声明 inputs）。图像只在这些语义来源中取；自定义个人模块需要在inputs明确声明`pack.top::personal`，不能偷偷从reader获取未声明素材。新类型需要同步引擎的素材需求解析与覆盖测试，不能在主题旁建立下载链路。

默认最多100张不同图片，个人0–10张按所有成员去重并集推荐。每人1张仍超限时推荐1并明确提示部分覆盖，用户可设0仅保留统计。动画必须以原始动画或保留全部动画时序的压缩格式展示，禁止静态首帧代替动画；缺图保留占位。`pack.top`还包含范围内首次/末次观测、最早使用者和人数，可在图片详情中解释，不能称原创者或真实首发。补图设置、缓存路径及原消息定位信息不进入交付数据。


## 可导出图片中的头像

`rasterAvatars` 是可选需求，最多 4 条。`{"source":"msg.count::main","limit":3}` 选择正式已编排的 person/rank 输出前几位（limit 为 1–12 的整数），`{"scope":"person"}` 为存在 personalPlan 或个人 scope 的已发布名单准备头像；未声明则没有请求。普通 `data.avatars` 与舞台头像接口保持原有行为。

交付结果在 `data.media.rasterAvatars[pid] = {mime:"image/webp", base64:"..."}`，浏览器绘图时再拼接 data URI。独立编码避免站点打包把头像改为会污染 file:// Canvas 的外链资源。隐藏头像或号码时不准备；匿名寻址不下载远程头像，已有合法包内头像可复用。仅允许发布名单中的受限 QQ URL，拒绝重定向、损坏或过大图片，失败保留昵称首字。

编辑器为 `data.rasterAvatarsUrl` 提供同源按需接口；只在生成图片时读取结果，避免增加初始预览体积。静态交付没有该接口依赖。模板不得从匿名标识重建账号，不另建网络代理。
