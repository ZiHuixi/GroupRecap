# 当前主题契约

本文件说明作者接口；可执行来源为 `app/compose/`、`app/view/`、`app/deliver/`。具体分析字段通过 `python tools/theme.py catalog` 从声明生成，不在这里复制一份固定清单。

已迁移的配方及其共享指标见 [RECIPES.md](RECIPES.md)。目录同时提供 `metrics` 与逐项 `recipe`，用于核对公式和复用关系；实际绑定仍使用具名输出。没有 `recipe` 的项目尚未切换到声明式配方执行。

## 清单与入口

`manifest.json` 的字段为 `id / name / description / tagline / default / theme / page / entry / assets / modules / slotModules / groups / defaultPlan / personalPlan / motions / defaultMotion / aiSlots`。模块可声明命名 AI 文案槽位，见 [AI.md](AI.md)。`page` 为正数 `{width,height}`，通常 390×844。entry 为 `{document,styles:[...],scripts:[...]}`，都使用主题内相对路径。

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

需要基础原语时在 stage 前加 `_shared/primitives.js`，需要交互图表时加 `_shared/echarts.js`。共享脚本按入口出现顺序内联。资源用 `assets:[{path:"assets/example.svg"}]` 声明并在 HTML/CSS 用相对路径引用；入口及资源不能逃出主题目录。禁止导出时残留外部脚本、样式和未声明的图片依赖；用户选择接口头像时，允许平台提供的 QQ 头像图片地址。字体采用系统字体或声明的本地资源。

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
- `drop` 保留统计名次，由 presenter 从完整候选中补位后再截取展示数量；不要在主题中按数组位置重新编号。`limit` 可以超过默认展示条数，仍受平台能力范围限制。真正排除账号或词语由编辑器的数据校对触发重新分析，主题只消费新结果。
- 模块可声明 `review:"primary"`（默认）或 `review:"reference"`。正文保持 primary；聚合全部结果的附录、按需参考明细使用 reference，避免把所有输入挤进编辑器的重点校对列表。reference 只影响校对优先级，不改变输入绑定、计算、展示和覆盖检查。
- `options` 支持 `text / longtext / number / range / bool / select / color`；每项声明 `label / default`；选择项为 `choices:[{value,label}]`，数字范围可声明 `min / max / step`。可声明 `section:"content"` 放入“展示内容”，省略或 `appearance` 放入“外观”。标准主题 `capabilities` 模块演示全部类型。标准主题榜单的 `visibleCount` 控制首屏条数（最多 30），`data.limit` 控制展开后条数，不得把两者合为一个写死的截断。

## Plan 与拼装

整份 Plan 为 `{theme,mode,items,overrides,personal?}`；personal 是同主题下结构相同但不能再嵌套 personal 的个人版式分支。当前视角的 Plan 为 `{theme,mode,items,overrides}`，`mode` 为 `default` 或 `custom`。默认模式展开清单的 defaultPlan；自定义模式展开 items。支持具名组引用、内联 items 和组内嵌套，实例有稳定 id。覆盖项以展开后的屏 id（槽位用 `屏id.索引`）为键，可以改 `hidden / source / data / options`。由应用处理覆盖与展开，主题不能重写第二套规则。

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

个人报告可以有自己的阅读路由，而不必塞进一个弹窗。标准主题在同一离线 HTML 内使用 `#personal`：隐藏群体舞台、显示独立 main，保留返回位置与浏览器历史。号码和姓名不写入 URL。新增页面需同时考虑入口、返回、前进/后退、窄屏、稀疏样本及页面标题恢复。主题自有路由由主题实现；群聊与个人分别使用各自的 Scene 集合，屏结构由同一个 `expand` 编排器生成，不能再在个人路由里硬编码章节顺序。

个人报告也需要策展：主体按数据含义编排重点章节，用图形和上下文讲述；完整明细适合作为末尾按需展开的附录。章节可以组合同一成员多个已声明输出，但不能扫描原消息或发明结论。重建某一阅读区域时，标准图表的 `disposeWithin(root)` 可释放该区域记录而保留其他区域的图表与观察器。


## 群聊与个人版式

模块和模块组用 `scope:"group" | "person"` 声明视角，省略为 group；槽位框架共用。`defaultPlan` 是群聊默认版式，`personalPlan` 是个人默认版式，两者都使用相同的节点、分组、槽位、实例覆盖和动效契约。模块不能跨视角混用，个人模块的 inputs / accepts 只能绑定 subject=person 的具名输出。

整份可保存 Plan 为 `{theme,mode,items,overrides,personal?:{theme,mode,items,overrides}}`。personal 不得再次嵌套 personal。两个分支独立编辑，群聊的结构操作不得覆盖 personal。重置当前版式只重置当前分支。所有成员共用 personal 版式，预览成员不存入 Plan。

POST scene/html 接口额外接受 `{scope:"person",member:"发布后的 pid"}` 预览上下文；省略 scope 则 group。成员必须在报告名单中。编辑器切换群聊/个人，提供成员选择，并过滤对应视角的模块与组。

桌面编辑器以大纲／当前屏／持久设置三栏组织，插入与替换前会用真实数据预览。模块组支持逐屏预览，槽内替换预览保留同屏的其他模块。因此需要持续提供准确的 `data-scene / data-mod / data-slot` 标记；编辑器编辑模式拦截点击用于选中模块，交互试读模式才执行主题的图表点击。两者都使用真实主题渲染，不需要为编辑器另写一套组件。编辑器会反复调用舞台启动及 `QQ_THEME.render` 更新 Scene，必须在重新渲染前释放旧图表、观察器和临时监听，不能依赖页面刷新才能重画。

个人 Scene 的输入是 `{personalSource:"itemId::outputId",prim}`，由编排器生成。主题从 `data.reader.outputs[personalSource].rows[pid]` 读取该人的行。它只做绑定和阅读，不在浏览器复制屏树展开、选源或排名算法。状态非 ok 时 rows 为空；显示 status，无样本时保留模块而非整屏跳过。个人模块使用 options 调整标题、文案、名次显示等，不开放 group 的 drop/limit/rename（会造成全群名次和个人展示的歧义）。

交付给主题的 data 只含 `analysisId / group / roster / addressing / privacy / avatars / reader / personalLayout / media`，不含原始消息、results、measures、参数和分析缓存。群聊图形从 layout.scenes 的 payload / inputs 取值。personalLayout 已按保存的 personal 分支编排，主题使用其 scenes 渲染个人入口；编辑器预览的 layout 本身也可能是 person。标准主题保留独立 #personal 阅读入口，`personal.js.render(instance)` 渲染模块，`renderers.js.sceneNode` 同时承载两个视角。

## 可上传的静态站点

产品默认导出 ZIP 站点包，解压后的 index.html、report.css、report-*.js、open-report.js、assets/ 和上传说明一起上传。无需后端、CDN、路由回退或特殊 gzip 响应头；本地 file:// 和静态 HTTP 子目录都能阅读。接口头像需联网，其余内容可离线阅读。脚本数据 gzip 后存入有序本地 JS 分片，浏览器用原生 DecompressionStream(gzip) 还原，要求较新的 Chrome/Edge/Firefox/Safari。主题不参与压缩、拆包和上传限制实现。

文件限制按保守十进制：单文件 25,000,000 字节，全站解压后总和 100,000,000 字节，边界值允许。JS 分片约 2 MB；头像按内容去重并作为二进制资源。检查包括 HTML、CSS、分片、图片、说明文件；不按 ZIP 压缩大小判断。超限直接报错并给出主要资源，不删减成员和结果。单 HTML 仍可通过导出 API 的 `format:"html"` 明确选择，同样检查上传预算；开发用 render 不受上传预算约束。压缩只改变传输方式，不是加密。


接口头像由报告 `<img>` 直接引用 `https://q1.qlogo.cn/g?b=qq&nk=QQ号&s=140`，不使用 fetch，不设置 crossOrigin，不要求接口 CORS。生成与导出不下载、不保存接口图片，也不设置人数上限；报告打开时由浏览器按需加载。图片地址会包含 QQ 号，隐藏号码或匿名寻址时删除远程地址，禁止通过接口 URL 绕过隐私设置。接口失败/断网回退昵称首字，remote 头像不占站点上传体积（地址文本本身仍计入）。ZIP 来源仍压缩并随包保存，以便完全离线阅读。舞台 `avatarUrl(pid)` 接受平台提供的受限远程地址，主题不能自行从匿名标识拼 QQ 号码。实例图形可以复用该地址，主题不要为它另建下载器或代理。图片采用 no-referrer，不发送报告所在页面地址。

编辑器的轻量预览会只提供当前成员的 `reader`，仍使用全体人口排名；此时额外的 `data.readerUrl` 是可选的本机个人投影入口，后缀追加编码后的发布 pid。标准主题在交互试读切换成员时按需读取并缓存；主题只在存在该字段时使用。正常导出没有该字段，仍提供完整 reader，不能为了预览优化让导出依赖本机服务。


## 按需报告素材

`data.media.images` 是资源身份到可用图片地址的映射，`data.media.personal[pid]` 是该成员实际入选的 `{md5,count}` 列表，`summary` 给出入选、成功、字节数及省略数量。预览为本机素材路由，离线导出为打包后的地址。只使用映射内的图片；不要自行下载QQ缓存或从MD5拼地址。个人页共用同一份图片映射，不为每人重复复制图片。

图像需求由当前Scene绑定和`visibleCount`计算。标准主题的图片输入是`pack.top::main`、`pack.favorite::main`、`media.hotImage::main`，个人图片输入为`pack.top::personal`（直接source或声明inputs）。图像只在这些语义来源中取；自定义个人模块需要在inputs明确声明`pack.top::personal`，不能偷偷从reader获取未声明素材。新类型需要同步引擎的素材需求解析与覆盖测试，不能在主题旁建立下载链路。

默认最多100张不同图片，个人0–10张按所有成员去重并集推荐。每人1张仍超限时推荐1并明确提示部分覆盖，用户可设0仅保留统计。动画必须以原始动画或保留全部动画时序的压缩格式展示，禁止静态首帧代替动画；缺图保留占位。`pack.top`还包含范围内首次/末次观测、最早使用者和人数，可在图片详情中解释，不能称原创者或真实首发。设置、缓存路径及QCE原消息定位不进入交付数据。
