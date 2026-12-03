# 创建与验证主题

从仓库根目录运行下面的命令。主题 id 为 1–32 位小写字母、数字、连字符或下划线，首位为字母或数字。

只做主题时，可以直接运行 `theme.py` 使用仓库的合成数据。全新检出缺少 Python 依赖时，在工作环境中运行 `python -m pip install -e .`。浏览器验收另需 Playwright 和 Chromium 或本机 Chrome，安装命令见 [套件说明](README.md)。

## 选择起点

```powershell
python tools/theme.py list
python tools/theme.py new example --name 示例主题
python tools/theme.py new example-full --from standard --name 完整示例
python tools/theme.py refs example
```

`new` 默认复制最小脚手架，`--from` 只复制被清单声明的运行资源；不复制参考、截图、开发记录。工作区为 `templates/_workshop/<id>/`。主题 id 必须与目录名一致。已有目录不会被覆盖。

新草稿自带 `.devlog/DECISIONS.md`，用于记录参考、样张反馈、默认版式逐屏表和验收结果。按 [Agent 创作流程](AGENT.md) 先确认样张方向，再填写完整的逐屏规划。从旧主题克隆时，补齐 [共享阅读容器](CONTRACT.md#阅读容器与操作图标) 和 [读者交互标记](READER-UI.md) 后再验收发布。

## 从当前数据声明设计

```powershell
python tools/theme.py catalog --out tools/out/catalog.json
python tools/theme.py catalog --item time.hour,social.balance --out tools/out/reference.json
python tools/theme.py catalog --analysis tools/out/private-analysis.json --item rel.closest
```

目录直接来自当前分析声明和输出 schema，包含名称、含义、具名输出、字段类型、单位格式、筛选排名规则、分析参数及示例 payload。默认示例使用合成 Analysis；`--analysis` 可以替换为应用产生的当前 Analysis。`example: null` 表示没有该输出，不是可以随意补零。

模块通过 `inputs` 固定组合多个输出，或通过 `accepts` 声明可替换来源；详见 [CONTRACT.md](CONTRACT.md)。绘图只消费已拼装 payload。

## 检查和预览

```powershell
python tools/theme.py check example --draft
python tools/theme.py coverage example --draft
python tools/theme.py render example --draft --out tools/out/example-group.html
python tools/theme.py render example --draft --scope person --out tools/out/example-person.html
python tools/theme.py render standard --all-modules --out tools/out/reference.html
python tools/theme.py verify example --draft --editor --all-modules --out tools/out/example-group-verification.json
python tools/theme.py verify example --draft --scope person --editor --all-modules --out tools/out/example-person-verification.json
python tools/theme.py shoot example --draft --pages 1,3 --out tools/out/example-group-shots
python tools/theme.py shoot example --draft --scope person --pages 1 --out tools/out/example-person-shots
```

- `check` 使用运行时的清单、拼装、HTML 交付，额外验证所有组、数据源、选项和行槽。
- `coverage` 列出每个具名输出有哪些模块能绑定。普通主题可只覆盖所需内容；样板主题用 `--require-all` 将漏项视为失败。
- `render` 生成可以直接打开的单文件 HTML；`--all-modules` 选择每个输出的一个专用整屏模块，供数据查阅，不枚举紧凑变体。
- `verify --all-modules` 逐批检查声明的模块和紧凑变体。共享容器的默认版式检查 360×780、390×844、430×932、667×375、768×1024 和 1440×900。模块批次检查 390×844 和 1440×1000，滚动触发延迟加载。检查启动、屏数、视口尺寸、居中、越界、遮挡、署名、操作图标以及模块可见性。`--editor` 另查编辑后的文案。JSON 记录浏览器引擎、实际渲染的模块和跳过原因。
- `shoot` 截取默认版式中指定的屏，两种宽度各一套。屏号从 1 开始，缺数据被拼装器省略后，屏号可能变化。

`verify --draft` 与 `publish` 用产品打包器生成的站点文件检查默认版式和 [群员选择与 PNG 海报](READER-UI.md)。结果中的 `readerUI` 记录实测 PNG 宽高及群员选择检查结果。安装 `python -m playwright install webkit` 后，可用 `verify <id> --draft --engine webkit` 补查 WebKit。iPhone Safari、Android 真机及目标分享入口按实际设备试读，重点查看工具栏变化、安全区、横竖切换和保存图片。

`render / verify / shoot` 都可加 `--analysis <当前快照路径>`，以及 `--avatars <本机头像zip路径>` 一起验证真实头像；头像匹配要求快照保留账号且允许头像；`verify / shoot` 可加 `--browser <浏览器程序路径>`。输出默认在忽略的 `tools/out/`，截图也可存本机 `.devlog/shots`。不要提交真实数据和截图。

检查移动端的图表文字、长名字、选中后的完整信息、0 与负数、单点、缺值、不足样本、空槽及翻页；桌面仍保持上下行槽。持续轴缺值应断开，不能拿 0 填补；比例图必须是能相加的同口径组成。

分页主题由 `verify` 和 `publish` 自动进行[分页逐屏检查](RESPONSIVE.md#用-verify-执行分页检查)。另按代表屏的长屏基线、短屏档位和实际设备补测。当前通用视口矩阵用于基础回归，逐屏核对同屏内容、弹性区、风格锚点和翻页手感时，可用开发者工具调整视口，再在目标分享入口验证工具栏和安全区。截图用稳定屏 ID 对应各档位。见 [分页验收](RESPONSIVE.md#分页验收)。

## 图片榜素材验收

先核对 [按需报告素材契约](CONTRACT.md#按需报告素材)。用榜单条目足够多的合成数据检查以下场景。

1. 在默认版式中，对照榜单渲染条数和「报告素材」需求清单。比如默认展示前 50 名时，给这 50 张预留足够的素材名额，用图片身份核对前 50 名都在清单内。
2. 在模块设置中把条数从 50 改成 40，重新打开「报告素材」并核对初始清单包含前 40 名，预览只展示前 40 名。核对是否有其他模块或个人页仍引用第 41–50 名。用只保留该榜单的测试版式可直接验证 50 和 40 两个数量。
3. 用缺一张原图、后续候选可用的数据试跑。核对缺图名次仍显示占位、原有排名保持原顺序，并单独核对素材总数和榜单有图数。

## 交互与离线图表

可复用标准主题的 `charts.js`，或引入 `_shared/echarts.js`。图表包由 `web/scripts/theme-charts.mjs` 选择组件，通过 `npm --prefix web run build:theme-charts` 重建。许可证随共享包和导出 HTML 保留。运行时不需 npm、CDN 或联网。

图表标签先服务手机阅读：减少常驻标签，选中后给完整名称、单位和数值；给按钮和选择器可见提示；控制拖动与页面滚动冲突。在离屏、重绘和销毁时释放图表和观察器，返回页面时恢复状态。尊重 `prefers-reduced-motion`，为仅图形内容提供文本信息。

## 本机发布

```powershell
python tools/theme.py publish example
python tools/theme.py publish example --force
```

预览和检查默认读取已发布版，`--draft` 明确读取同名草稿。`publish` 始终读取工作区草稿，先运行静态检查，再对待安装的文件按已提供的默认版式重跑 `verify --editor --all-modules`。需要 Playwright，以及 Chromium 或本机 Chrome（可用 `--browser` 指定）。默认使用合成 Analysis；如果默认版式需要其他数据，可用 `--analysis` 指向当前快照。浏览器未通过时不会安装或替换现有主题，`--force` 只允许覆盖，不跳过验收。

发布只携带运行资源（清单、`entry`、`assets` 和可选封面 `preview.webp`）；开发记录、参考、测试数据不会进入正式目录。发布后应用的主题列表可选到它；新开发主题若要作为默认，明确设置 `default`，并保证正式主题中只有一个默认项。

个人入口还应检查：未上榜成员、并列、有效零、样本不足、隐藏号码、重名选择与其他成员浏览。关系网用超过默认样本规模的数据验证绘制上限和搜索，不只检查小群截图。

独立个人阅读页还要验证浏览器前进/后退、返回原群报告位置、页面标题、成员切换和局部图表清理。主体章节应覆盖丰富与稀疏样本；完整数据附录不能代替有主次的个人报告。


个人版式与上传验证：

```powershell
python tools/theme.py render standard --scope person --member 发布后的pid --out tools/out/my-personal.html
python tools/theme.py verify standard --scope person --all-modules --browser "C:/Program Files/Google/Chrome/Application/chrome.exe"
python tools/theme.py export standard --out tools/out/my-site.zip
```

`--member` 可省略，此时个人预览使用名单首位。`render / shoot / verify` 的 `--scope` 决定当前 Scene 集合；`verify --all-modules` 枚举该视角所有档位的模块。新增个人故事必须在清单声明 inputs、scope 和 personalPlan，复用屏编排器。starter 现在同时演示群聊/个人 Scene 和已格式化个人投影。

`export` 使用与产品按钮相同的打包器，返回解压总字节、文件数、最大文件和限制。先解压站点包，再分别用 file:// 和 HTTP 子目录验证 index.html、个人查询、头像、返回、缺失分片错误和隐私。ZIP 是传输容器，不能只把 ZIP 或 index.html 当作完整站点上传。


接口头像由报告 `<img>` 直接引用 `https://q1.qlogo.cn/g?b=qq&nk=QQ号&s=140`，不使用 fetch，不设置 crossOrigin，不要求接口 CORS。普通阅读不下载、保存接口图片，也不设置人数上限；报告打开时由浏览器按需加载。唯一例外是清单显式声明 rasterAvatars 的图片导出需求：平台交付层为允许发布的成员准备 96×96 WebP，供浏览器 Canvas 导出真实头像；模板不得自行下载或代理。编辑器只在点击生成海报时按需请求，静态导出随包提供。图片地址会包含 QQ 号，隐藏号码或匿名寻址时删除远程地址，禁止通过接口 URL 绕过隐私设置。接口失败/断网回退昵称首字，remote 头像不占站点上传体积（地址文本本身仍计入）。用主题工具的本机头像 ZIP 验证时，工具会压缩并随样张保存头像，便于离线阅读。舞台 `avatarUrl(pid)` 接受平台提供的受限远程地址，主题不能自行从匿名标识拼 QQ 号码。实例图形可以复用该地址，主题不要为它另建下载器或代理。图片采用 no-referrer，不发送报告所在页面地址。
