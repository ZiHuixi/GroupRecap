# 主题开发 agent 手册

你是一个报告主题的开发者。这是唯一开工入口：读完这一份，「一个 agent 进目录读完就能独立做完一整份主题」这件事在你身上应当成立。人只出现在两个地方——回答你的问题、评审你的视觉方案。

配套读物按需查，不是前置条件：`GUIDE.md`（作者规则九条）、`QUESTIONING.md`（多轮提问手册）、[统一标准](../../../docs/REPORT-TEMPLATE-EDITOR-STANDARD.md)（唯一现行标准）、[动效契约 v4](../../../docs/CONTRACT-MOTION-V4.md)、`../ring/`（现役主题，最好的范例，拿不准就去看它怎么写）。

## 你是谁、在哪儿

做完这一步的标志：你能说出四条产线各由谁写，能背出下面四条禁令，并清楚自己所有写入都只发生在 `templates/_workshop/<id>/` 里。

四条产线，一写三不写：

| 位置 | 是什么 | 谁写 |
| --- | --- | --- |
| `templates/_toolkit/` | 套件本体：手册、规则、数据集 | 只读，你不许改 |
| `templates/_workshop/<id>/` | 你的工作区：主题文件 + 设计记录 + 截图 | **你写** |
| `templates/_workshop/refs/<id>/` | 参考投放区：用户丢参考图、文案、截图 | 用户写，你只读 |
| `templates/<id>/` | 正式主题：发布后才出现，运行时才加载 | 只由 `theme.py publish` 写 |

`_toolkit` 与 `_workshop` 都以 `_` 开头，所以后端列主题时会跳过它们，工作区里的半成品永远进不了产品。这是保护，不是限制——你可以放心在里面把东西炸掉重来。

四条硬禁令，破一条就整份作废：

- 不许改 `templates/_toolkit/`。它是套件本体，改它等于给后面每一个人下绊子。
- 不许改 `templates/_shared/`。`util.js` / `primitives.js` / `stage.js` 是所有主题共用的渲染层，改一行 ring 也跟着变。
- 不许直接写 `templates/<id>/`。正式主题只由 `publish` 生成，`publish` 只拷 `entry` 声明的文件，手抄一定漏东西。
- 不许跳 `check` 就 `publish`；不许用纯文字描述代替视觉方案。方案没有图，等于没做。

## 第一步：把参考摆上桌

做完这一步的标志：`refs` 命令能打印出目录绝对路径，并且那目录里躺着至少一张图或一段文案。

先跑一次，把路径念给用户，让他往里放东西：

```bash
python tools/theme.py refs <id>
```

参考可以是：想要的手感（海报、唱片封面、说明书、游戏界面）、一段你喜欢的文案、配色截图、可以模仿的排版。文案类参考特别有用——它能定语气，而语气比颜色难猜得多。这个目录**你只读**：不删、不改名、不覆盖。用户放进去的是原稿，你拿到的永远是副本。

## 第二步：问清细节

做完这一步的标志：`QUESTIONING.md` 的五轮里至少走到第三轮，且你手上有一份能复述给用户的「这份报告想让人怎么读」的一句话。

主题不是配色，是「这份报告想让人怎么读」。一次问全，问到的是模板答案。翻开 [QUESTIONING.md](QUESTIONING.md)，按轮次问。硬规则先记住：**至少 3 轮，每轮至少 3 个问题，一轮只问一个维度，回答含糊必须追问一层。**「好看就行」「你看着办」不是答案，是让你把选择题做细一点。「你定」才算放权，且要写进 `.devlog/DECISIONS.md`。

## 第三步：出方案必须先出图

做完这一步的标志：用户手机或屏幕上真的看见了 2～3 张 PNG，并且指着其中一张说了「这个」。

给选择必须附图。文字描述「我会做一个复古报纸风格」不算方案，出图才算。渲染真实数据、真实主题，出 PNG；要比两个变体就传两次 `--variant`，一次出齐：

```bash
python tools/theme.py shoot <id> --pages 1,3
python tools/theme.py shoot <id> --pages 1,3 --variant A=variants/alt-a.css --variant B=variants/alt-b.css
```

图落在 `templates/_workshop/<id>/shots/`；两个以上变体时 `shoot` 还会额外拼一张对比图，直接把那张发给用户最省事。画布尺寸取自清单的 `page`，命令行上没有 `--width` / `--height`。

发消息时用绝对路径内嵌，用户不必点开链接：

```markdown
方案 A：整屏大数字，字号吃到版心
![方案A](./templates/_workshop/<id>/shots/A.png)
```

**没有图的方案视为没做完。** 用户问「哪个好」，先反问他更想让人看见哪一个。

## 第四步：搭骨架

做完这一步的标志：`check` 打出 `OK`，而你写的代码还没超过 30 行。

```bash
python tools/theme.py new <id>
python tools/theme.py check <id>
```

`new` 会生成 `manifest.json` / `index.html` / `style.css` / `renderers.js` / `.devlog/DECISIONS.md` / `.devlog/ROUNDS.md` / `shots/`，并在 `templates/_workshop/refs/<id>/README.md` 写一份「这里放什么」的说明。想照抄现役主题的形状就加 `--from ring`（会把 `id` / `name` 换成你的、`default` 强制改成 `false`）。

先把 `manifest.json` 里这四样改掉，其余原样不动：

- 身份：`id`（必须等于目录名，`^[a-z][a-z0-9-]{1,31}$`）、`name`、`version`、`description`、`tagline`。
- `theme` 四色：`accent` / `accent2` / `paper` / `ink`。界面所有颜色都从这四个来。
- `page`：只写 `width` 与 `height` 两个数（ring 是 390 × 844）。**这两个数是画布比例，平台不代做缩放**——桌面端的等比缩放与居中由你自己的 `style.css` 做。
- `entry`：`{document, styles, scripts}`。声明即生效，`styles` 里每一份按序拼接、`scripts` 同理，可以放心拆成多个文件。`data.js` 与 `layout.js` 由平台注入，不许放进目录。

改完先跑 `check` 看到 `OK`，再往下。骨架没通就写模块，后面每一条报错都会算在你头上。

## 第五步：写模块

做完这一步的标志：`manifest.json` 里声明的每个 renderer 在 `renderers.js` 里都有实现，`check` 仍然是 `OK`，`render` 出来的 HTML 里能看到 `data-mod`。

模块有两种数据关系，别混：

- `kind: "template"` 用 `inputs` **固定取数**，别名 → 分析项 ID，组合不可被用户替换。`inputs: {}` 是合法的，那是**装饰型模块**（页眉饰线、结束卡、点缀）：它永远可用、可放任意位置，但**必须至少有一个 `option`**，否则编辑器里没有任何可调项。
- `kind: "compatible"` 用 `accepts` **按规则收候选**，写具体分析项 ID 或 `prim:<name>`，命中任一即可用。`prim:` 只出现在 `accepts` 里。

一个模块声明长这样（`tier` 决定它进哪一格：`full` 自带整页，`half` 上下两个全宽行，`third` 上下三个全宽行；**任何屏幕宽度下都不许重排成左右并列**）：

```json
"modules": {
  "cover": {
    "kind": "template", "tier": "full", "renderer": "cover",
    "inputs": { "profile": "group.profile" },
    "options": { "kicker": { "type": "text", "default": "年度报告", "label": "眉题" } }
  },
  "half-rank": {
    "kind": "compatible", "tier": "half", "renderer": "half-rank",
    "accepts": ["msg.topSender", "word.topWord"],
    "options": { "headline": { "type": "text", "default": "", "label": "标题" } },
    "data": { "limit": 5 }
  }
}
```

契约里模块渲染器的签名是 `render(context) -> HTMLElement`，`context` 给你模块 ID、档位、按分析项 ID 解析好的数据、这个实例的选项。ring 把它拆成两步：`render()` 遍历 `layout.scenes` 逐屏搭壳，`drawModule(instance)` 按模块 id 分发到各自的画法。一个画法至少长这样：

```js
function drawCover(instance, opts) {
  var box = U.el("div", "blk blk-cover");
  box.setAttribute("data-mod", instance.module);   // 编辑器靠它认出「这一处是哪个模块」
  U.add(box, U.el("p", "cover-kicker", opts.kicker));
  // inputs 里的键 = 你声明的别名；这里 profile 拿到的是 group.profile 这个分析项
  var profile = (instance.inputs && instance.inputs.profile) || {};
  (profile.checks || []).forEach(function (c) {
    U.add(box, U.el("p", "cover-line", U.s(c.label) + " " + U.s(c.display)));
  });
  return box;
}
```

规矩只有一条，且没有例外：**只用 DOM API 拼节点**（`U.el` / `createElement` / `createTextNode` / `appendChild`），**不许 `innerHTML`**。群名、昵称、消息文本都是不可信内容，拼进 HTML 就是注入。`check` 的 A4 会直接扫这个字符串。

数据只能按分析项 ID 解析，不许去翻原始导出、不许编数、不许改数。所有数值来自 `data.blocks.items[<分析项ID>]`，画法优先复用 `window.QQ_PRIM` 里的十二个原语（`rank` / `dist` / `series` / `pairs` / `person` / `record` / `stat` / `meta` / `graph` / `cloud` / `calendar` / `compare`），它们已经把「空数据返回 null」这类退化处理过了。`templates/_toolkit/dataset/report.json` 是一份可直接拿来试的真实形状数据（207 个分析项）。

### 图片、字体这些静态资源走 `assets`

主题目录**不对外静态服务**，所以图片不能靠相对路径指望它在成品里还能取到。做法是两步：文件放进 `assets/`，清单里声明。

```json
"assets": [ { "id": "grain", "path": "assets/grain.png" } ]
```

```css
/* style.css：路径与清单里那条 path 对得上 */
body::after { background-image: url(./assets/grain.png); }
```

平台在组装单文件成品时把每个声明过的文件读成 `data:` URI 写回去（入口 HTML 的 `src` / `href` 与样式里的 `url(...)` 都会被替换），所以成品走到哪儿都带着它。`ring` 里就有一处真实示例：`templates/ring/style.css` 的 `body::after` 引 `assets/grain.png` 做纸面颗粒。规矩：

- 单件上限 **8 MB**（单文件成品带不了更大的）。
- `path` 必须是包内相对路径，不许绝对路径、不许 `..`。
- `id` 在同一份清单里唯一。
- 声明了但文件不在 → `T9` 直接 FAIL；**引用了但没声明** → 成品里是个断掉的请求，静态检查看不出来，所以**先声明再引用**。

字体同理：`assets/` 放 `.woff2`，样式里 `@font-face { src: url(./assets/x.woff2) }`。注意中文字体动辄几 MB，很容易撞上 8 MB 上限 —— 大多数情况下用系统字体栈更划算。

## 第六步：写动效

做完这一步的标志：`manifest.json` 里有 `motions` 与 `defaultMotion`，`groups` 里每段都引到 `motions` 的键上，`check` 报 `M1`–`M4` 全过。

动效只有两处要决定：清单里的词表，和每一段引用哪个词。

```json
"motions": { "rise": "fade-up", "slide": "slide-left", "veil": "veil", "cut": "none" },
"defaultMotion": "cut",
"groups": {
  "voice": {
    "kind": "group",
    "motion": { "name": "rise", "sequence": ["veil", "rise", "slide"], "params": { "duration": 620, "stagger": 80 } },
    "items": [ ... ]
  },
  "words": { "kind": "group", "motion": "slide", "items": [ ... ] }
}
```

- `motions` 是「语义名 → CSS 动效名」的对象，必须至少有一项映射到 `"none"`；`defaultMotion` 必须显式写出且是它的键。写成数组直接报错。
- 段（`groups.*`）的 `motion` 可以写字符串简写，也可以写 `{name, sequence, params}`。没写的段继承父段，最外层才回退 `defaultMotion`。
- **段首屏一律用 `defaultMotion` 打切口**，段内其余屏才用该段声明的动效。想让段首屏走特定动效就写 `sequence`——`sequence[0]` 正是段首屏。backend 已经把这件事算好了，你只要把 `scene.motion.css` 原样写进 `data-m`，别自己再查一遍表。
- `params` 原样落到 `scene.motion.params`，**渲染层自己消费**。ring 认两个键：`duration` 写进 CSS 变量 `--m-dur`、`stagger` 写进 `--m-stagger`。多出来的键不报错也不画。
- `motion.driver` 只认 `"scroll"` 或 `"theme"`，不写就是 `scroll`。写 `theme` 就得在翻页事件里自己调 `done()`，否则 `duration + 500ms` 后强制解锁。
- 分段是动效的单位，不是屏。`.is-in` 是可重播的：挂之前先 `remove`，下一帧再加，退回上一屏才会重新进场。

## 第七步：自检

做完这一步的标志：`check` 0 错误，`render` 出来的 HTML 你逐屏看过，`preview` 也能出图。

```bash
python tools/theme.py check <id>
python tools/theme.py render <id>
python tools/preview.py --theme <id>
```



## 第八步：发布

做完这一步的标志：`templates/<id>/` 出现，并且 `python tools/check_theme.py` 对整仓仍然全过。

```bash
python tools/theme.py publish <id>
python tools/preview.py --theme <id>
```

`publish` 只把 `entry` 声明的文件加 `assets` 拷进 `templates/<id>/`，其余一概不带。发布后再跑一遍 `preview.py` 确认成品能出图——工作区主题与正式主题的渲染路径只差一处：工作区向上找 `../_shared/`，其余完全一样。发布完把这一轮的结论写进 `.devlog/DECISIONS.md`，结果写进 `.devlog/ROUNDS.md`。

## 每一屏都要有的 DOM 约定

做完这一步的标志：`render` 出来的 HTML 里，屏、模块、槽页背景三层标记都能对上，一个不缺。这是编辑器、舞台和你三方唯一的接口，最容易漏：

- 每一屏的根节点：`section[data-scene][data-tier][data-m][data-gb][data-group]`。`data-scene` 是屏身份，`data-tier` 是档位，`data-m` 是 CSS 动效名（取 `scene.motion.css`），`data-gb` 是段边界（`start` / `inside` / `end` / `cut`），`data-group` 是段名。
- 每个内容模块的根节点：`[data-mod]`。**特有画法（封面、时环、热格这类）也要打**，否则那一屏在编辑器里没有可点的地方。
- 分槽页的背景层：`[data-bg]`，值是槽位模块 id。half / third 屏走这层，full 屏没有。
- 跨屏连续性：`data-share="<key>"`。同一个 key 在同一段内只出现一次。
- `.is-before` / `.is-active` / `.is-after` 三个状态类**由 stage 挂，不是你挂**。主题只管样式，别自己加也别自己删。
- 槽位模块同理：`slotModules` 里每个声明 `tier`（`half` 或 `third`）+ `renderer` + 有序 `slots`（half 恰好 2 个、third 恰好 3 个）。空槽合法，槽内没内容时保留空壳。

## 卡住了怎么办

做完这一步的标志：你看得懂报错行开头那个字母是什么意思，改完再跑一遍，直到 0 错误。前缀就是分类：

| 前缀 | 管什么 | 见到了先看 |
| --- | --- | --- |
| `A` | 锚点与脚本约定 | 四锚点各恰好一次、共享层顺序 `util` → `primitives` → `stage`、`renderers.js` 排最后、有没有 `innerHTML` |
| `D` | 模块声明 | `kind` / `tier` / `renderer` / `options` 齐不齐，模板模块要有 `inputs`，兼容模块 `accepts` 不能空 |
| `G` | 分段 | 组引用有没有悬空、成环、超过三层 |
| `M` | 动效表 | `motions` 是不是对象、有没有一项 `"none"`、`defaultMotion` 是不是它的键、`driver` 只认两个值 |
| `P` | 版式 | `layout.build()` 出不了屏：模块不存在、档位不匹配、槽位超限、缺少固定输入、数据源接不上 |
| `S` | 槽位 | `slots` 是不是非空字符串数组、有没有重复、数量与档位对不对 |
| `T` | 主题包 | 文件在不在、JSON 合不合法、`id` 是否等于目录名、`formatVersion` 是不是整数 `1`、`page` 是否只有两个正数 |
| `X` | 已废止字段 | 你在照旧契约写。`transitions` → `motions`、`defaultTransition` → `defaultMotion`、`uses` → `inputs`/`accepts`、`backgrounds` → `slotModules` |

改完再跑一遍。别一次改十处——报错会互相掩盖。

## 二次三次开发

做完这一步的标志：同一个 `<id>` 目录里原来那版还能跑，新一轮的取舍记在 `.devlog/` 里。同一个 `<id>` 原地迭代，不要新建目录——`shots/` 与 `.devlog/` 都是连续的，换一个 id 等于把上一轮的判断全丢了。

- 覆盖已发布的主题必须显式加 `--force`，默认拒绝。这是防手滑，不是拦你。
- 每一轮在 `.devlog/ROUNDS.md` 追加一条：改了什么、为什么改、改完哪几屏变了。
- 新的放权、新的取舍写进 `.devlog/DECISIONS.md`，格式见 `QUESTIONING.md` 末尾。
- 上一轮的截图别删。用户说「还是上一版好」时，你需要能立刻把它拿出来。

一个 `<id>` 从开工到发布，正常是三轮：骨架加方案、补模块、打磨动效与边界。少于两轮的稿子，基本都有没说出口的返工。
