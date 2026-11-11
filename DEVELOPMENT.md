# 开发说明

程序只维护一套当前数据契约，不导入或转换已停用的报告格式。结构不符合当前声明的数据需要用原始聊天导出重新分析。

## 当前数据流

AI 文案采用主题槽位契约：`manifest.aiSlots[renderer]` 或 `module.aiSlots` 声明命名文本槽。`POST /api/ai/slots` 获取已放置模块的要求及精简事实，`POST /api/ai/modules` 按槽位分批显式生成。模型调用在请求线程池中执行，不阻塞预览事件循环，不自动重试。用户采用后保存在实例 `options._aiCopy`，个人文本按成员隔离；数据指纹过期时停止展示，静态导出不需要密钥。旧的总览文案接口已删除。主题作者见 [AI 契约](templates/_toolkit/AI.md)，浏览器验证见 `python tools/check_ai_workspace.py`。

`QCE 导出 → ingest → measure → Analysis → view → compose → Scene → deliver → HTML`

- `declare` 声明分析项、具名输出、参数和依赖。当前有 207 项分析，165 项有个人输出。
- `analyses/<analysisId>.json` 是唯一事实文件。参数按项保存，消息范围和成员筛选由整份报告统一设置。
- `view` 直接从事实生成榜单、名单、个人卡；没有报告、候选、台账和个人切片的第二份存储。
- `plans/<analysisId>.json` 保存用户版面，使用 `theme / mode / items / overrides`，`personal` 分支保存所有成员共用的个人版式。
- `reviews/<analysisId>.json` 只保存已检查的输出引用，与版式、统计事实分开。新计算结果不继承已检查状态。
- 数据源写成 `itemId::outputId`，例如 `msg.count::main`；不猜测省略的输出名。
- 模板通过 `inputs / accepts / slots` 声明能力，使用 `tier / data / options`，不声明模块类型。
- 重新分析生成新的分析标识，成功后才切换页面；计算修订和输入签名用于防止错误复用。
- 头像受分析隐私设置约束。接口来源直接使用受限 QQ 图片地址，不在本机下载；用户提供的 ZIP 头像作为站点资源交付。
- 本机数据库仅保存设置、词典、私有配置、原始输入引用和导出记录。

## 启动与验证

```powershell
npm --prefix web install
npm --prefix web run build
python -m app.main
```

开发前端可用 `npm --prefix web run dev`，同时启动后端。后端提供构建后的工作台，离线报告由模板生成。

```powershell
python -m pytest -ra
npm --prefix web run build
npm --prefix web test
python tools/check_theme.py
python tools/preview.py --analysis templates/_toolkit/dataset/analysis.json
python tools/check_editor_workspace.py --url http://127.0.0.1:8765
```

主要接口位于 `/api/analysis`，包括上传、任务状态、重新分析、视图、版面、资源和导出；模板、设置和应用控制有各自入口。个人卡统一通过 `/api/analysis/{id}/members/{address}` 读取，QQ 号查找通过同目录的 `lookup` 完成。

## 已确认的业务口径

- 每个分析项独立调整算法和预处理参数；报告的消息范围、成员与机器人筛选统一设置。
- 词云和热词明细使用同一套质量筛选；原消息与剔除复读的词表分别作为具名输出。
- 活跃跨度与沉默时长按互不重叠的自然日区间分桶。
- 表情分时、分月、星期、热力和逐日丝带统一累计四类表情，全群与个人口径相同。
- 名单只保留报告范围内参与的成员，明确排除的成员不会通过互动关系重新进入。
- 期间对半比较使用“前半段 vs 后半段”。月环比使用相邻自然月；首月是否纳入由起始日期阈值控制，不推断导出是否完整。

## 后续工作

先用实际数据评估实验性分析项的可解释性、样本门槛和性能，再决定保留哪些分析。编辑器以当前工作区为基准逐步改善，其余应用页面后续统一。

## 桌面编辑与数据校对

编辑器仅面向电脑，左侧大纲／内容库、中间当前屏、右侧持久设置面板。可切换连续总览或交互试读，预览使用同一主题渲染器。内容库点击先打开真实数据预览；模块组可逐屏预览，确认后才插入或替换。二分／三分模块明确放入当前槽，或创建对应的新槽位屏，不自动寻找报告末尾的空槽。

分析完成和历史记录都直接进入 `/select/{id}`。已删除旧报告总览、候选页、成员页、个人台账及其专用组件、数据转换，不保留旧页面路由或跳转适配。

预览默认按宽度显示，不再为了塞进一屏而把字缩小；可滚动、缩放或打开大窗，手机宽度与宽屏阅读分别检查。应用顶栏和工作区面板共用 `web/src/styles/editor.css` 的按钮、字段、色彩与间距，当前只应用到编辑器及其弹层。

`GET /api/analysis/{id}/editor` 仅返回群信息、名单和可用项，不下载整份事实并转换成旧 Report。已验证的只读快照按文件修订缓存（最多三份）；具名输出投影按快照与展示操作复用，自定义隐私预览不复用该缓存。编辑器首次加载主题文档，后续用服务端 Scene 更新同一主题运行时，不重复加载脚本和整份 HTML；主题 `render/destroy` 必须支持重复调用并清理图表与监听。

编辑器的个人 reader 只投影当前预览成员，排名仍基于全体。标准主题试读其他成员时按需请求 `preview-reader/{pid}`；正常 HTML/站点导出仍携带完整个人数据，不包含这个本机接口依赖。前端的 Scene 读取必须保留 payload、inputs、scope、member 与槽位信息。

版式历史覆盖群聊及个人两个分支，连续输入合并为一步，支持撤销／重做；切换预览成员不改变个人版式。选中项依赖稳定 Scene 标识，参数回灌不重置选择。预览的内容就绪信号与头像加载分离。

展示操作与统计校对分开：`drop` 只隐藏当前实例记录，保留原统计名次，从完整候选补位；`limit` 控制展开后的候选上限，可扩大到默认条数之外。标准主题的 `options.visibleCount` 独立控制首屏条数，最大 30；实际条数受候选上限与可用记录约束。整份报告排除账号或排除词语通过重新分析生成新快照，影响群聊、个人结果及其名次。排除词按完整 token／挖掘词匹配，不删除消息，也不做子串屏蔽；质量筛选仍按分析项自己的参数执行。

校对入口优先列出当前群聊／个人正文的具名输出并去重，附录等 `review:reference` 模块的输入留在“全部”中。共用数据入口包含成员发言量、词语与质量诊断。完整候选支持查询和分页，样本不足、不参与排名等状态仍可查看；不会要求用户逐项确认全部分析。

接口：`GET/PUT /api/analysis/{id}/review` 读取／保存已检查状态，`GET .../review/rows` 查询完整候选，`POST .../review/corrections` 追加账号／词语排除。追加在服务端合并，保护匿名报告中已隐藏的旧排除设置。重新计算后保留当前群聊、个人版式，旧快照及其校对状态保留，可恢复上次结果并沿用当前版式。算法参数继续由逐项参数接口处理，暂不提供任意手改分值或单元格的入口。

## 主题开发

默认主题为 `standard`，提供逐输出适配与离线交互图表。主题作者与 agent 从 [开发套件](templates/_toolkit/README.md) 开始；当前契约和脚手架随仓库提供。运行 `python tools/theme.py coverage standard --require-all` 核对绑定，`verify standard --all-modules` 检查全部模块的手机与桌面运行情况。真实分析与报告只放忽略目录。
